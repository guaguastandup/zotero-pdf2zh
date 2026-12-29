"""用户可见错误分类与未识别报错样本沉淀。

设计原则：
1. 事后只读：仅在子进程非零退出或缺失产物后运行，绝不干预正在运行或自动重试中的任务。
2. 强组合锚点：只匹配明确的异常类名、标准 HTTP 状态码组合与官方结构化错误码，宁漏不误判。
3. 保留原文 + 本地样本闭环：未命中的错误统一归为 UNKNOWN_ERROR，并自动脱敏去重记录到
   logs/unknown_errors.json（纯本地离线，不上传任何服务器），方便在用户导出排障报告时持续收集真实样本。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from datetime import datetime
from typing import Callable, Optional

from utils.log_tee import sanitize_log_text

MatchFn = Callable[[str, str], bool]

_LEDGER_LOCK = threading.Lock()
_MAX_UNKNOWN_ENTRIES = 100

_RETRY_NOISE_RE = re.compile(
    r"(?:\bretrying\b.*?\bin\s+\d+(?:\.\d+)?\s*seconds\b)"
    r"|(?:\bbefore_sleep\b)"
    r"|(?:\bretry\s+attempt\b)"
    r"|(?:\bwill\s+retry\b)"
    r"|(?:\bbacking\s+off\b)",
    re.IGNORECASE,
)
_HOME_PATH_RE = re.compile(
    r"""(?:/(?:Users|home)/|[A-Za-z]:[\\/]+Users[\\/]+)[^\\/'":\r\n]+""", re.IGNORECASE
)
_HEX_OR_NUM_RE = re.compile(r"\b(?:0x[0-9a-fA-F]+|\d{2,})\b")


_WORKER_EXIT = re.compile(
    r"(?:\[ZOTERO:WORKER-EXIT\]|subprocess\s+crashed\s+with\s+exit\s+code|"
    r"\(exit\s+code:)\s*(-?\d{1,10}|0x[0-9a-f]{8})\b", re.I
)


def worker_exit(text):
    match = _WORKER_EXIT.search(text)
    if match:
        value = match[1]
        return int(value, 16 if value.lower().startswith("0x") else 10)
    return None


def access_violation(code):
    return code in (3221225477, -1073741819)


def _any(lower: str, *parts: str) -> bool:
    return any(part in lower for part in parts)


def _rule(code: str, user: str, hint: str, match: MatchFn) -> dict:
    return {"code": code, "user": user, "hint": hint, "match": match}


def sanitize_diagnostic_sample(text: str) -> str:
    """脱敏报错片段中的密钥与本地用户目录名。"""
    cleaned = sanitize_log_text(str(text or ""))
    cleaned = _HOME_PATH_RE.sub("~", cleaned)
    return cleaned.strip()


def compute_error_fingerprint(text: str) -> str:
    """对报错核心行做归一化指纹（8 位十六进制），用于去重统计未覆盖错误。"""
    sample = sanitize_diagnostic_sample(text)
    if not sample:
        return "00000000"
    lines = [
        ln.strip()
        for ln in sample.splitlines()
        if ln.strip()
        and not ln.strip().startswith(("Traceback", "File "))
        and not _RETRY_NOISE_RE.search(ln)
    ]
    anchor = (lines[-1] if lines else sample.splitlines()[-1]).lower()
    normalized = _HEX_OR_NUM_RE.sub("#", anchor)
    normalized = " ".join(normalized.split())[:240]
    return hashlib.sha256(normalized.encode("utf-8", errors="replace")).hexdigest()[:8]


# 规则顺序有讲究：
# - API_QUOTA_EXCEEDED 必须在 API_RATE_LIMIT 前（OpenAI 欠费会返回 HTTP 429 + insufficient_quota）
# - LOCAL_SERVICE_UNREACHABLE 必须在 NETWORK_CONNECTION_FAILED 前（区分本地 Ollama 未启动与外部网络代理问题）
ERROR_RULES: list[dict] = [
    _rule("NEXT_ENGINE_MISSING", "自管 Python 环境中找不到 pdf2zh_next 翻译引擎。",
          "请关闭 Server，用对应系统的 Start-Server 启动，或在装有 pdf2zh_next 的环境中启动 Server。",
          lambda t, l: False),
    _rule("NEXT_PYTHON_MISMATCH", "找到了 pdf2zh_next 启动程序，但无法确认它对应的 Python 环境。",
          "请关闭 Server，直接用 Start-Server 启动。若自行维护环境，请检查 Python 和 pdf2zh_next 的安装路径。",
          lambda t, l: "cannot locate the python interpreter beside pdf2zh_next" in l),
    _rule("NEXT_PROBE_FAILED", "无法完成 pdf2zh_next 环境检查，翻译尚未开始。",
          "请用 Start-Server 重启。若仍失败，请在终端检查 Python 路径及依赖错误。",
          lambda t, l: False),
    _rule("API_MODEL_REQUIRED", "OpenAI 兼容服务缺少模型名称，尚未调用 API。",
          "请在「LLM API 配置管理」中填写服务商提供的完整模型 ID，测试连接并保存。",
          lambda t, l: False),
    _rule("DEEPSEEK_THINKING_UNSUPPORTED", "当前 pdf2zh_next 缺少 DeepSeek 思考控制支持，已在调用 API 前停止。",
          "请用 Start-Server 启动并更新引擎（托管环境可运行 python update_packages.py）。自管环境请升级实际使用的 pdf2zh_next。",
          lambda t, l: False),
    # These diagnoses require task context, not a raw status code from any host.
    _rule("FREE_POOL_UNAVAILABLE", "免费池中本次可用的服务均未返回有效译文。",
          "请稍后重试或选择其他服务。无需填写 API Key。", lambda t, l: "hybridfreeunavailable" in l),
    _rule("FREE_RATE_LIMIT", "免费翻译请求受到限流（HTTP 429）。",
          "请稍后重试或切换翻译服务。无需填写 API Key 或重装插件。",
          lambda t, l: False),
    _rule("API_GO_FORBIDDEN", "请求被拒绝（HTTP 403）。", "请确认 Go 订阅是否允许文档翻译，或换用其他服务。", lambda t, l: False),
    _rule("FREE_FORBIDDEN", "免费翻译请求被拒绝（HTTP 403）。",
          "请稍后重试或切换翻译服务。无需重装插件。",
          lambda t, l: False),
    _rule("ASSET_DISK_FULL", "磁盘空间不足，BabelDOC 无法保存排版资源。",
          "请在存放资源缓存的磁盘上腾出空间后重试。正文尚未开始翻译。", lambda t, l: False),
    _rule("ASSET_PERMISSION_DENIED", "BabelDOC 准备排版资源时访问被拒绝。",
          "请检查当前账户能否读写日志中提示的缓存目录，再重试。", lambda t, l: False),
    _rule("LAYOUT_TEMP", "无法创建或写入临时目录。", "请检查 TEMP 目录的写入权限和可用空间，再重试自检。", lambda t, l: False),
    _rule("LAYOUT_ORT_CRASH", "Windows 在加载 ONNX Runtime 时发生访问违规（0xC0000005）。",
          "请查看 Windows 应用程序错误中的故障模块。若为 MSVCP140.dll，先使用微软官方安装程序更新或修复对应架构的 Visual C++ v14 运行库，再重启 Server。", lambda t, l: False),
    _rule("LAYOUT_IMPORT", "本地版面分析依赖加载失败。", "请检查 Server 日志中的 [layout]，确认 ONNX Runtime、OpenCV 和运行库可用。", lambda t, l: False),
    _rule("LAYOUT_MODEL", "本地版面模型加载或推理失败。", "请查看 [layout] 的失败阶段和退出码，确认模型文件完整。无需更换翻译服务。", lambda t, l: False),
    _rule("LAYOUT_TIMEOUT", "本地版面分析自检超时。", "请提供 [layout] 自检日志和最后的检查阶段。未提交翻译请求。", lambda t, l: False),
    _rule("ASSET_TIMEOUT", "BabelDOC 排版资源准备超时，正文尚未开始翻译。",
          "请检查网络后重试。已下载的资源会重新校验，无需删除缓存。", lambda t, l: False),
    _rule("PDF_OPERATOR_INVALID", "引擎无法解析这份 PDF 中的绘图指令，参数数量不符。",
          "请保留原件，用阅读器将文档重新导出为 PDF，再翻译新文件。", lambda t, l: bool(re.search(r"\b[a-z*]{1,3}\s+expected\s+\d+\s+operands?,\s*got\s+\d+\b", l))),
    _rule("ENGINE_STOP_TIMEOUT", "翻译进程未按时结束，引擎已尝试停止它。",
          "请先检查输出目录，避免重复计费。若一直停在同一页，可单独导出该页测试。", lambda t, l: "translate process did not finish in time" in l),
    _rule("FREE_INVALID_RESPONSE", "免费翻译接口没有返回可用的译文。",
          "请稍后重试或切换翻译服务，无需填写 API Key。", lambda t, l: "bingedgeinvalidresponse" in l or "googleinvalidresponse" in l),
    _rule("ASSET_NETWORK_FAILED", "下载 BabelDOC 排版资源时网络连接失败。",
          "请检查网络和代理设置后重试。此时还没有开始翻译正文。",
          lambda t, l: False),
    _rule(
        "PYMUPDF_IMPORT_FAILED",
        "翻译引擎无法加载 PyMuPDF。",
        "请检查翻译引擎环境中的 PyMuPDF 安装。使用托管环境时，先重启 Server 尝试自动修复。",
        lambda t, l: ("cannot import name 'document' from 'pymupdf'" in l
                      or "no module named 'pymupdf'" in l),
    ),
    _rule(
        "OPENAI_SDK_INCOMPLETE",
        "翻译环境无法加载 OpenAI Python 包的内部模块。",
        "请重启新版 Server，让它检查并修复托管环境。仍失败时请复制本次安装日志，无需更换 API Key。",
        lambda t, l: "no module named 'openai.types." in l,
    ),
    _rule(
        "ASSET_PREPARATION_FAILED",
        "首次翻译所需资源尚未准备完成。",
        "请保持 Server 窗口打开，确认网络和磁盘空间后重试。此时还没有开始翻译正文。",
        lambda t, l: bool(re.search(r"babeldoc assets 资源准备(?:未完成|超时)", l)),
    ),
    _rule(
        "API_KEY_MISSING",
        "翻译引擎未收到当前服务的 API Key。",
        "请打开 Zotero 设置 → PDF2zh → LLM API 配置，填写当前翻译服务的 API Key 并激活配置。若已填写，请确认选中了对应服务；OpenAI 兼容接口应填写实际服务商的 Key，无需申请 OpenAI 官方 Key。",
        lambda t, l: bool(re.search(r"\bKeyError:\s*['\"](?:OPENAI|DEEPSEEK|SILICON|SILICONFLOW|GEMINI|ZHIPU|AZURE_OPENAI)_API_KEY['\"]", t, re.IGNORECASE)),
    ),
    _rule(
        "LEGACY_TENCENT_SDK_INCOMPATIBLE",
        "旧版 pdf2zh 的腾讯云翻译 SDK 不兼容。",
        "在 Server 目录运行 python manage_packages.py doctor，检查旧版引擎环境。",
        lambda t, l: (
            "cannot import name 'texttranslaterequest'" in l
            and "tencentcloud" in l
        ),
    ),
    _rule(
        "BITSTRING_INCOMPATIBLE",
        "翻译引擎无法加载 bitstring。",
        "在 Server 目录运行 python manage_packages.py doctor，检查引擎环境。",
        lambda t, l: (
            ("cannot import name 'bitstream'" in l and "bitstring" in l)
            or ("no module named 'bitstring'" in l)
        ),
    ),
    _rule(
        "API_QUOTA_EXCEEDED",
        "当前翻译服务账户余额不足或免费额度已用尽。",
        "请前往对应模型服务商控制台检查账户余额/额度，或在插件设置中切换其他可用的翻译服务。",
        lambda t, l: bool(
            re.search(r"\b(?:http|status(?:\s+code)?|error\s+code)\s*[:=]?\s*402\b", l)
            or "402 payment required" in l
            or _any(
                l,
                "insufficient_quota",
                "insufficient_balance",
                "insufficient balance",
                "account_overdue",
                "accessdenied.arrearage",
                '"arrearage"',
                "'arrearage'",
                "账户余额不足",
                "账号已欠费",
            )
            or ("1113" in l and "余额" in l)
        ),
    ),
    _rule(
        "API_RATE_LIMIT",
        "模型服务商限制了这次请求（HTTP 429 / 限流）。",
        "先检查服务商额度。额度充足时，降低 QPS 或并行任务数后再试。",
        lambda t, l: bool(
            re.search(r"\b(?:http|status(?:\s+code)?|error\s+code)\s*[:=]?\s*429\b", l)
            or "429 too many requests" in l
            or "429 client error" in l
            or "rpm limit exceeded" in l
            or "rate_limit_exceeded" in l
            or "ratelimiterror" in l
        ),
    ),
    _rule(
        "API_CONFIG_MISSING",
        "当前所选翻译服务缺少必填配置（如 API Key 或本地服务地址）。",
        "请在 Zotero 插件设置的「LLM API 配置」中补全对应服务的 API Key / URL，并确认已勾选「激活」。",
        lambda t, l: _any(
            l,
            "translateenginesettingerror",
            "api key is required",
            "auth key is required",
            "host is required",
        ),
    ),
    _rule(
        "API_AUTH_FAILED",
        "模型服务商拒绝了 API 认证。",
        "在「翻译服务配置」中核对当前服务商、API Key 和所选模型的权限。",
        lambda t, l: (
            "invalid_api_key" in l
            or "invalid api key" in l
            or "incorrect api key provided" in l
            or "401 unauthorized" in l
            or bool(
                re.search(r"\b(?:http|status(?:\s+code)?|error\s+code)\s*[:=]?\s*401\b", l)
            )
            or ("authentication_error" in l and ("api" in l or "key" in l or "token" in l))
        ),
    ),
    _rule(
        "API_MODEL_NOT_FOUND",
        "模型不可用，可能已下线、名称有误或当前账号没有访问权限。",
        "请在服务商控制台确认当前地域可用的模型，在「LLM API 配置」中填写对应的模型 ID，再点「测试连接」。",
        lambda t, l: bool(
            _any(
                l,
                "model_not_found",
                "modelnotfound",
                "model can not be found",
                "model not exist",
                "does not exist or you do not have access to it",
                "not supported for generatecontent",
            )
            or re.search(r"\bthe model [`'\"]?[a-z0-9._:/-]+[`'\"]? does not exist\b", l)
            or re.search(r"\bmodel [`'\"]?[a-z0-9._:/-]+[`'\"]? is not (?:found|supported|available)\b", l)
        ),
    ),
    _rule(
        "API_ENDPOINT_INVALID",
        "翻译接口地址（Base URL）格式不正确或返回了非 API 网页。",
        "请检查「LLM API 配置」中的 Base URL（通常以 /v1 结尾，不要填写控制台网页链接，末尾也不要多加 /chat/completions）。",
        lambda t, l: bool(
            ("<!doctype html" in l or "<html" in l)
            and _any(l, "404", "405", "json", "openai", "httpx", "api")
            or ("405 method not allowed" in l and _any(l, "http", "openai", "api", "post"))
            or ("unsupportedprotocol" in l and _any(l, "http://", "https://"))
        ),
    ),
    _rule(
        "API_CONTENT_FILTERED",
        "文档中部分段落触发了模型服务商的内容安全审核。",
        "可尝试在插件设置中切换其他翻译服务或模型（如本地模型或其他服务商）后重新翻译。",
        lambda t, l: _any(
            l,
            "contentfiltererror",
            "content_filter",
            "data_inspection_failed",
            "包含不安全或敏感内容",
        ),
    ),
    _rule(
        "LOCAL_SERVICE_UNREACHABLE",
        "无法连接本地模型服务（如 Ollama / XInference 未启动）。",
        "请确认本地 Ollama 或推理服务已在后台启动，且端口与「LLM API 配置」中的 Base URL 一致。",
        lambda t, l: (
            _any(l, "11434", "ollama", "9997", "xinference")
            and _any(
                l,
                "connection refused",
                "connecterror",
                "failed to establish a new connection",
                "winerror 10061",
                "actively refused",
            )
        ),
    ),
    _rule(
        "NETWORK_CONNECTION_FAILED",
        "连接翻译服务或下载资源时网络中断（代理 / SSL / 连接超时）。",
        "若开启了系统代理或 VPN，请尝试切换规则或关闭代理后重试；国内首次运行建议保持镜像加速开启。",
        lambda t, l: _any(
            l,
            "sslerror",
            "sslcertverificationerror",
            "certificate_verify_failed",
            "proxyerror",
            "connecttimeout",
            "readtimeout",
            "apiconnectionerror",
            "apitimeouterror",
            "connection reset by peer",
            "remotedisconnected",
            "unexpected_eof_while_reading",
            "nameresolutionerror",
            "temporary failure in name resolution",
            "servernotavailableerror",
        ),
    ),
    _rule(
        "PDF_ALREADY_TRANSLATED",
        "这份 PDF 已经是翻译生成的文档，不能再次作为原文直接翻译。",
        "请在 Zotero 中选中原始外文 PDF 附件后再执行翻译。",
        lambda t, l: _any(
            l,
            "inputfilegeneratedbybabeldocerror",
            "input file must be an original pdf",
            "generated by babeldoc",
        ),
    ),
    _rule(
        "PDF_RESOURCE_LIMIT",
        "这份 PDF 内部对象或页面结构过于复杂，超出了引擎解析资源上限。",
        "建议先用 PDF 阅读器「打印为新 PDF」重新保存，或拆分为较短分卷后再翻译。",
        lambda t, l: "parserresourcelimiterror" in l,
    ),
    _rule(
        "PDF_ENCRYPTED_OR_CORRUPTED",
        "这份 PDF 受密码保护、文件结构已损坏或包含引擎不支持的语法。",
        "请先解除 PDF 密码限制，或用阅读器重新打印/导出为标准 PDF 文件后再试。",
        lambda t, l: _any(
            l,
            "filenotdecryptederror",
            "file has not been decrypted",
            "pdfreaderror",
            "emptyfileerror",
            "filedataerror",
            "cannot open broken document",
            "eof marker not found",
            "unsupportedoperatorerror",
            "tokenizererror",
            "pdftypeerror",
            "pdfexception",
        ),
    ),
    _rule(
        "PDF_NO_PARAGRAPHS",
        "所选页面没有识别出可翻译的正文段落。",
        "请检查页码是否只选了封面、空白页或图片。若正文无法选中复制，请先做 OCR。",
        lambda t, l: _any(l, "contains no paragraph", "contents no paragraph",
                          "no paragraphs found", "no paragraphs detected"),
    ),
    _rule(
        "PDF_UNREADABLE_TEXT",
        "这份 PDF 的文字无法提取。",
        "可能是扫描件或所选页没有正文。请尝试选中并复制正文，无法复制时先做 OCR，或换用带文字层的 PDF。",
        lambda t, l: _any(
            l,
            "scannedpdferror",
            "extracttexterror",
            "too many cid chars",
            "contains no graphs",
            "no extractable text",
            "scanned pdf",
            "no text layer",
            "without text layer",
            "没有可提取的文本",
        ),
    ),
    _rule(
        "DISK_OR_FILE_LOCKED",
        "无法写入翻译结果文件（磁盘空间不足或文件正被其他程序占用）。",
        "请先关闭外部 PDF 阅读器中打开的同名文件，并检查磁盘剩余空间后重试。",
        lambda t, l: _any(
            l,
            "no space left on device",
            "enospc",
            "winerror 32",
            "另一个程序正在使用此文件",
            "being used by another process",
        ),
    ),
    _rule("ENGINE_ACCESS_VIOLATION", "Windows 翻译进程发生访问违规（0xC0000005）。",
          "请复制本次日志，查看 Windows 应用程序错误中的故障模块名称。仅凭此退出码无法判断内存是否不足。",
          lambda t, l: access_violation(worker_exit(t))),
    _rule(
        "ENGINE_SUBPROCESS_CRASHED",
        "翻译引擎子进程异常退出或通信中断。",
        "请复制本次日志，保留最后的处理阶段和子进程退出码，以便定位原因。",
        lambda t, l: _any(
            l,
            "subprocesscrasherror", "translation subprocess crashed", "[zotero:worker-exit]",
            "ipcerror",
        ),
    ),
    _rule(
        "ENGINE_EXIT_WITHOUT_OUTPUT",
        "翻译引擎已结束，但未找到全部所需的译文 PDF。",
        "引擎没有返回明确原因。请先检查输出目录，避免重复计费。反馈时可用「复制本次日志」。",
        lambda t, l: t == "ENGINE_EXIT_WITHOUT_OUTPUT",
    ),
    _rule(
        "OUTPUT_INCOMPLETE",
        "所需的译文 PDF 缺失或为空。",
        "引擎没有返回明确原因。请先检查输出目录，避免重复计费。反馈时可用「复制本次日志」。",
        lambda t, l: t == "OUTPUT_INCOMPLETE" or t.startswith("翻译结果不完整。"),
    ),
]


FREE_SERVICES = {"hybrid-free": "Hybrid Free", "index-translate": "Bilibili Index-Translate", "siliconflowfree": "SiliconFlow Free", "bing-edge": "Bing", "bing": "Bing", "google": "Google"}


def failure_diagnosis(code):
    for rule in ERROR_RULES:
        if rule["code"] == code:
            return dict(errorCode=code, userMessage=rule["user"], hint=rule["hint"])
    return classify_error_message(None)


class EngineSetupError(ValueError):
    """A preflight failure with a known remedy, before any engine request."""

    def __init__(self, code):
        self.code = code
        info = failure_diagnosis(code)
        super().__init__(info["userMessage"] + " " + info["hint"])


def classify_error_message(message: Optional[str]) -> dict:
    text = str(message or "").strip()
    lower = text.lower()
    info = {
        "errorCode": "UNKNOWN_ERROR",
        "userMessage": "",
        "hint": "",
    }
    if not text:
        return info
    for rule in ERROR_RULES:
        try:
            matched = rule["match"](text, lower)
        except Exception:
            matched = False
        if matched:
            info["errorCode"] = rule["code"]
            info["userMessage"] = rule["user"]
            info["hint"] = rule["hint"]
            return info
    return info


def classify_error_blob(blob: Optional[str]) -> dict:
    """从多行引擎日志中提取最相关的一条用户提示。

    优先从最后几行真实错误往前匹配，自动跳过中间已恢复的 tenacity 重试日志，
    避免前半段临时 429 重试干扰最终死因判断。
    """
    if not blob:
        return classify_error_message(None)
    interesting = []
    for raw in str(blob).splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(("File ", "Traceback", "return ", "raise ")):
            continue
        if "site-packages" in line and ".py" in line:
            continue
        if _RETRY_NOISE_RE.search(line):
            continue
        if ("━" in line or "█" in line) and "error" not in line.lower():
            continue
        interesting.append(line)

    # 真正的致命错误在日志末尾，从最后一行往前匹配（最多看末尾 25 行）。
    tail_lines = interesting[-25:]
    # Rich wraps the exit code and prints a generic error type on the next line.
    # Do not let that generic trailer hide the native status.
    if access_violation(worker_exit(" ".join(tail_lines))):
        return failure_diagnosis("ENGINE_ACCESS_VIOLATION")
    for line in reversed(tail_lines):
        lowered = line.lower()
        for rule in ERROR_RULES:
            try:
                matched = rule["match"](line, lowered)
            except Exception:
                matched = False
            if matched:
                return {
                    "errorCode": rule["code"],
                    "userMessage": rule["user"],
                    "hint": rule["hint"],
                }
    # 兜底：对末尾行合并再匹配一次（覆盖跨行错误文本）。
    return classify_error_message(" | ".join(tail_lines))


def _default_unknown_ledger_path(log_dir: Optional[str] = None) -> str:
    if log_dir:
        base = os.path.abspath(log_dir)
    else:
        server_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        base = os.path.join(server_root, "logs")
    return os.path.join(base, "unknown_errors.json")


def record_unknown_error(
    blob: Optional[str],
    *,
    engine: str = "",
    service: str = "",
    error_type: str = "",
    exit_code: Optional[int] = None,
    log_dir: Optional[str] = None,
) -> str:
    """将未命中的 UNKNOWN_ERROR 脱敏去重后记录到本地 logs/unknown_errors.json。

    不发起任何外部网络请求；用户在网页端导出「排障报告」时会附带高频未知错误指纹，
    从而无需盲猜即可按真实样本持续扩充规则库。
    """
    cleaned = sanitize_diagnostic_sample(blob or "")
    if not cleaned:
        return "00000000"
    fingerprint = compute_error_fingerprint(cleaned)
    lines = [
        ln.strip()
        for ln in cleaned.splitlines()
        if ln.strip() and not ln.strip().startswith(("Traceback", "File "))
    ]
    sample = "\n".join(lines[-5:])[:600]
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    ledger_path = _default_unknown_ledger_path(log_dir)

    with _LEDGER_LOCK:
        entries: list[dict] = []
        try:
            if os.path.isfile(ledger_path):
                with open(ledger_path, "r", encoding="utf-8") as fp:
                    loaded = json.load(fp)
                    if isinstance(loaded, list):
                        entries = [item for item in loaded if isinstance(item, dict)]
        except Exception:
            entries = []

        matched = next(
            (item for item in entries if item.get("fingerprint") == fingerprint),
            None,
        )
        if matched is not None:
            matched["count"] = int(matched.get("count") or 1) + 1
            matched["lastSeen"] = now
            if engine:
                matched["engine"] = engine
            if service:
                matched["service"] = service
            if error_type:
                matched["errorType"] = error_type
            if exit_code is not None:
                matched["exitCode"] = exit_code
            matched["sample"] = sample
        else:
            entries.insert(
                0,
                {
                    "fingerprint": fingerprint,
                    "count": 1,
                    "firstSeen": now,
                    "lastSeen": now,
                    "engine": engine,
                    "service": service,
                    "errorType": error_type,
                    "exitCode": exit_code,
                    "sample": sample,
                },
            )

        entries.sort(
            key=lambda item: (int(item.get("count") or 0), str(item.get("lastSeen") or "")),
            reverse=True,
        )
        entries = entries[:_MAX_UNKNOWN_ENTRIES]

        try:
            os.makedirs(os.path.dirname(ledger_path), exist_ok=True)
            tmp_path = f"{ledger_path}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as fp:
                json.dump(entries, fp, ensure_ascii=False, indent=2)
            os.replace(tmp_path, ledger_path)
        except OSError:
            pass

    return fingerprint


def read_unknown_errors(log_dir: Optional[str] = None, limit: int = 15) -> list[dict]:
    """读取本地沉淀的未分类报错样本摘要（已脱敏）。"""
    ledger_path = _default_unknown_ledger_path(log_dir)
    with _LEDGER_LOCK:
        try:
            if not os.path.isfile(ledger_path):
                return []
            with open(ledger_path, "r", encoding="utf-8") as fp:
                loaded = json.load(fp)
            if not isinstance(loaded, list):
                return []
            return [item for item in loaded if isinstance(item, dict)][: max(1, int(limit))]
        except Exception:
            return []
