"""用户可见错误分类：把引擎/上游的技术报错翻译成用户能看懂的提示。

规则移植自 zotero-omni-translate 的 error_catalog，并针对本项目的
BabelDOC / pdf2zh_next 报错补充规则（如扫描件、CID 字符）。
原始错误始终保留在日志与 message 字段中，这里只做附加解读。
"""

from __future__ import annotations

import re
from typing import Callable, Optional

MatchFn = Callable[[str, str], bool]


def _any(lower: str, *parts: str) -> bool:
    return any(part in lower for part in parts)


def _rule(code: str, user: str, hint: str, match: MatchFn) -> dict:
    return {"code": code, "user": user, "hint": hint, "match": match}


# 起步原则: 只收录经用户真实报错验证过的案例, 宁缺勿滥——
# 错误的解读比没有解读更糟。新规则需先拿到真实错误文本再添加。
ERROR_RULES: list[dict] = [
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
        "API_RATE_LIMIT",
        "模型服务商限制了这次请求（HTTP 429）。",
        "先检查服务商额度。额度充足时，降低 QPS 或并发数后再试。",
        lambda t, l: bool(
            re.search(r"\b(?:http|status(?:\s+code)?|error\s+code)\s*[:=]?\s*429\b", l)
            or "429 too many requests" in l
            or "rate_limit_exceeded" in l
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
        ),
    ),
    _rule(
        "PDF_UNREADABLE_TEXT",
        "这份 PDF 的文字无法提取。",
        "请换一份可选中文字的 PDF，或先做 OCR 再翻译。",
        lambda t, l: _any(
            l,
            "too many cid chars",
            "contains no graphs",
            "no extractable text",
            "scanned pdf",
            "no text layer",
            "without text layer",
            "没有可提取的文本",
        ),
    ),
]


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

    优先对含错误关键词的行逐行匹配，再退回对整段文本匹配。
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
        interesting.append(line)
    # 真正的报错通常在日志末尾，从最后一行往前匹配。
    for line in reversed(interesting):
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
    # 兜底：整段拼接再匹配一次（覆盖跨行错误文本）。
    return classify_error_message(" | ".join(interesting[-30:]))
