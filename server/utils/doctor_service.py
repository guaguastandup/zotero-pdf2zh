"""网页端一键环境自检与脱敏排障报告生成服务（只读、零副作用）。"""

from __future__ import annotations

import os
import platform
import re
import shutil
import sys
from datetime import datetime
from typing import Any

from packaging.specifiers import SpecifierSet

from utils.environment_lifecycle import (
    ENGINE_ENV_NAMES,
    find_existing_environment,
    managed_runtime_health,
    pdf2zh_next_meets_minimum,
    read_versions,
)
from utils.error_catalog import read_unknown_errors, sanitize_diagnostic_sample
from utils.log_tee import active_log_file
from utils.logging_setup import redact_secrets


def _tail_log_lines(log_path: str, max_lines: int = 30) -> list[str]:
    if not log_path or not os.path.isfile(log_path):
        return []
    try:
        # Bound IO and remove routine web polling before selecting useful lines.
        with open(log_path, "rb") as fp:
            fp.seek(max(0, os.path.getsize(log_path) - 256 * 1024))
            offset = fp.tell()
            raw = fp.read().decode("utf-8", errors="replace")
        lines = raw.splitlines()
        if offset:
            lines = lines[1:]
        lines = [ln for ln in lines if not re.search(
            r'(?:HTTP (?:GET|POST) .* -> [23]\d\d|"(?:GET|POST) .* HTTP/[\d.]+" [23]\d\d)', ln)]
        return [sanitize_diagnostic_sample(redact_secrets(ln)) for ln in lines[-max_lines:] if ln.strip()]
    except OSError:
        return []


def _labels(lang: str):
    """Choose per request. Do not mutate shared task data or translate raw engine logs."""
    if lang.lower().startswith("zh"):
        return lambda zh, en: zh
    return lambda zh, en: en


def task_diagnostic_report(item, lines, *, server_version="", log_path="", lang="zh"):
    """Export one task only. Never serialize API configuration or arbitrary metadata."""
    t = _labels(lang)
    clean = lambda value: sanitize_diagnostic_sample(redact_secrets(str(value if value is not None else "-")))
    status = clean(item.get('status'))
    model = clean(item.get('modelName'))
    if not lang.lower().startswith('zh'):
        status = {"完成": "success", "失败": "failed", "已取消": "cancelled", "排队中": "queued",
                  "开始处理": "starting", "开始翻译": "starting"}.get(status, status)
        model = {"siliconflowfree (免费服务)": "SiliconFlow Free", "Bing 翻译": "Bing Translate",
                 "Google 翻译": "Google Translate"}.get(model, model).replace(" (默认模型)", " (default model)")
    report = [
        t("=== PDF2zh 单任务脱敏日志 ===", "=== PDF2zh redacted task log ==="),
        f"Server: {clean(server_version)}",
        f"{t('任务 ID', 'Task ID')}: {clean(item.get('taskId'))}",
        f"{t('开始', 'Started')}: {clean(item.get('startTime'))} | {t('结束', 'Ended')}: {clean(item.get('endTime'))}",
        f"{t('文件', 'File')}: {clean(item.get('fileName'))}",
        f"{t('引擎', 'Engine')}: {clean(item.get('engine'))} | {t('服务', 'Service')}: {clean(item.get('service'))} | {t('模型', 'Model')}: {model}",
        f"{t('状态', 'Status')}: {status}",
        f"{t('错误摘要', 'Original message')}: {clean(item.get('error') or item.get('message'))}",
    ]
    cfg = item.get('config') or {}
    if isinstance(cfg, dict):
        for key in ('sourceLang', 'targetLang', 'outputTypes', 'dualMode', 'noWatermark', 'ocr',
                    'noDual', 'noMono', 'tableMode', 'mathCompatibility', 'skipReferences', 'translateTableText'):
            if key in cfg:
                report.append(f"{key}: {clean(cfg[key])}")
    result = item.get('result') or {}
    if isinstance(result, dict) and result.get('errorCode'):
        for field in ("userMessage", "hint"):
            if result.get(field) and result[field] != (item.get("error") or item.get("message")):
                report.append(clean(result[field]))
        report.append(f"{t('错误代码', 'Error code')}: {clean(result['errorCode'])}")
    if isinstance(result, dict) and result.get('exitCode') is not None:
        report.append(f"{t('引擎退出码', 'Engine exit code')}: {clean(result['exitCode'])}")
    if isinstance(result, dict) and result.get('workerExitCode') is not None:
        report.append(f"{t('翻译子进程退出码', 'Worker exit code')}: {clean(result['workerExitCode'])}")
    if item.get("pluginVersion"):
        report.append(f"Plugin: {clean(item['pluginVersion'])}")
    if item.get("endpoint"):
        report.append(f"Endpoint: {clean(item['endpoint'])}")
    if isinstance(result, dict):
        versions = result.get("engineVersions") or {}
        if versions:
            report.append(", ".join(f"{clean(k)}={clean(v)}" for k, v in versions.items()))
        if result.get("lastStage") or result.get("progress") is not None:
            progress = result.get("progress")
            pct = f" ({progress}%)" if isinstance(progress, (float, int)) else ""
            report.append(f"{t('最后阶段', 'Last stage')}: {clean(result.get('lastStage'))}{pct}")
        check = result.get("outputCheck")
        if check:
            for key, label in (("expected", t("预期译文", "Expected")),
                               ("observed", t("实际 PDF（不含原文，最多 20 个）", "Observed PDFs (excluding input, up to 20)")),
                               ("missing", t("缺失或不可用", "Missing or unusable"))):
                values = check.get(key)
                if values is not None:
                    report.append(f"{label}: " + (", ".join(map(clean, values)) or t("无", "None")))
    report.extend(["", t("[本次任务原始日志（已脱敏）]", "[Original task output, redacted]")])
    if lines:
        report.append(t("以下为内存中保留的最近最多 160 行；可能不包含任务开头或终端所有输出。", "Up to 160 recent lines are available. Earlier output may be missing."))
        report.extend(clean(line) for line in lines[-160:])
    else:
        report.append(t("本次任务原始日志已不可用（可能已重启或超出保留范围）。上面的错误摘要不是完整日志。", "The original log is unavailable after a restart or log rotation. Only the summary remains."))
    report.extend(["", f"{t('完整运行日志位置', 'Full server log')}: {clean(log_path)}",
                   t("请按任务时间核对运行日志；不要用其他任务的报错替代本次证据。", "Match the task timestamps when reviewing the server log. Other entries may belong to different tasks.")])
    return "\n".join(report)

def _check_directory(path: str, label: str, lang="zh") -> dict[str, Any]:
    t = _labels(lang)
    exists = os.path.isdir(path)
    writable = exists and os.access(path, os.W_OK)
    return {
        "name": label,
        "path": sanitize_diagnostic_sample(path),
        "status": "ok" if writable else "error",
        "detail": t("可读写", "Writable") if writable else (t("目录不存在", "Folder not found") if not exists else t("缺少写入权限", "Write access denied")),
    }


def _check_engine_env(engine: str, env_tool: str, lang="zh") -> dict[str, Any]:
    t = _labels(lang)
    existing = find_existing_environment(engine, env_tool)
    if not existing:
        return {
            "engine": engine,
            "installed": False,
            "status": "pending",
            "tool": "-",
            "envDir": "-",
            "versions": {},
            "detail": t("暂未检测到托管环境", "No managed environment detected yet"),
        }
    tool, env_dir, python_path = existing
    try:
        versions = read_versions(python_path, engine)
    except Exception as exc:
        return {
            "engine": engine,
            "installed": True,
            "status": "error",
            "tool": tool,
            "envDir": sanitize_diagnostic_sample(str(env_dir)),
            "versions": {},
            "detail": f"{t('无法读取包版本', 'Failed to read package versions')}: {sanitize_diagnostic_sample(str(exc))}",
        }

    issues: list[str] = []
    if engine == "pdf2zh_next":
        bs_ver = versions.get("bitstring")
        if not (bs_ver and SpecifierSet(">=4.3.0,<5").contains(bs_ver)):
            issues.append(f"bitstring={bs_ver or t('未安装', 'missing')} ({t('需', 'requires')} >=4.3.0,<5)")
        next_ver = versions.get("pdf2zh-next")
        if not pdf2zh_next_meets_minimum(next_ver):
            issues.append(f"pdf2zh-next={next_ver or t('未安装', 'missing')} ({t('建议', 'recommended')} >=2.9.0)")

    healthy, reason = managed_runtime_health(engine, python_path)
    if not healthy:
        issues.append(f"{t('运行时检查失败', 'Runtime check failed')}: {sanitize_diagnostic_sample(str(reason))}")

    return {
        "engine": engine,
        "installed": True,
        "status": "ok" if not issues else "warn",
        "tool": tool,
        "envDir": sanitize_diagnostic_sample(str(env_dir)),
        "versions": versions,
        "detail": t("运行环境正常", "Runtime check passed") if not issues else t("；", " · ").join(issues),
    }


def run_server_doctor(
    *,
    root_path: str,
    args: Any,
    server_version: str,
    output_folder: str,
    config_folder: str,
    recent_failures: list[dict[str, Any]] | None = None,
    task_log_reader=None,
    lang: str = "zh",
) -> dict[str, Any]:
    """执行只读环境自检并生成可直接复制发群/提 Issue 的脱敏排障报告。"""
    t = _labels(lang)
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    py_ver = sys.version.split()[0]
    os_summary = f"{platform.system()} {platform.release()} ({platform.machine()})"

    try:
        usage = shutil.disk_usage(root_path)
        free_gb = round(usage.free / (1024 ** 3), 2)
        disk_status = "ok" if free_gb >= 1.0 else ("warn" if free_gb >= 0.2 else "error")
    except OSError:
        free_gb = -1.0
        disk_status = "warn"

    dirs = [
        _check_directory(output_folder, t("翻译输出目录 (translated)", "Output folder (translated)"), lang),
        _check_directory(config_folder, t("配置文件目录 (config)", "Configuration folder (config)"), lang),
    ]

    enable_venv = bool(getattr(args, "enable_venv", True))
    env_tool = str(getattr(args, "env_tool", "auto") or "auto")
    engines = (
        [_check_engine_env(name, env_tool, lang) for name in ENGINE_ENV_NAMES]
        if enable_venv
        else []
    )

    log_path = active_log_file() or os.path.join(root_path, "logs", "server.log")
    log_dir = os.path.dirname(log_path)
    log_tail = _tail_log_lines(log_path, max_lines=25)
    unknown_errors = read_unknown_errors(log_dir=log_dir, limit=8)

    overall = "ok"
    if any(d["status"] == "error" for d in dirs) or disk_status == "error":
        overall = "error"
    elif any(e["status"] in {"error", "warn"} for e in engines) or disk_status == "warn":
        overall = "warn"

    # 组装一键复制脱敏纯文本报告
    report_lines = [
        t("=== Zotero-PDF2zh 脱敏排障报告 ===", "=== Zotero-PDF2zh redacted diagnostic report ==="),
        f"{t('生成时间', 'Generated')}: {now}",
        f"{t('Server 版本', 'Server version')}: {server_version} (port={getattr(args, 'port', 8890)}, max_concurrent={getattr(args, 'max_concurrent_jobs', 1)})",
        f"{t('操作系统', 'OS')}: {os_summary}",
        f"Server Python: {py_ver}",
        f"{t('环境模式', 'Environment')}: enable_venv={enable_venv}, env_tool={env_tool}, mirror={getattr(args, 'enable_mirror', True)}, winexe={getattr(args, 'enable_winexe', False)}",
        f"{t('磁盘剩余空间', 'Free disk space')}: {free_gb if free_gb >= 0 else t('未知', 'unknown')} GB",
        "",
        t("[目录检查]", "[Folder checks]"),
    ]
    for d in dirs:
        report_lines.append(f"- {d['name']}: {d['detail']} ({d['path']})")

    report_lines.append("")
    report_lines.append(t("[翻译引擎环境]", "[Engine environments]"))
    if not enable_venv:
        report_lines.append(t("- 已关闭托管虚拟环境 (enable_venv=False)", "- Managed environments disabled (enable_venv=False)"))
    else:
        for env in engines:
            ver_str = ", ".join(
                f"{k}={v or t('未安装', 'missing')}" for k, v in (env.get("versions") or {}).items()
            )
            extra = f" | {ver_str}" if ver_str else ""
            report_lines.append(
                f"- {env['engine']} [{env['status']}]: tool={env['tool']} | {env['detail']}{extra}"
            )

    if recent_failures:
        failure_reports = []
        for item in recent_failures[:3]:
            lines = task_log_reader(item.get('taskId')) if task_log_reader else []
            failure_reports.append(task_diagnostic_report(item, lines, server_version=server_version, log_path=log_path, lang=lang))
        report_lines = [t("[最近失败任务：按任务区分，不能合并推断根因]", "[Recent failed tasks. Review each task independently.]"), "", *failure_reports, "", *report_lines]

    if unknown_errors:
        report_lines.append("")
        report_lines.append(t("[未覆盖错误指纹统计 (本地脱敏样本)]", "[Unclassified error fingerprints from redacted local samples]"))
        for item in unknown_errors[:5]:
            report_lines.append(
                f"- #{item.get('fingerprint')} (x{item.get('count', 1)}, "
                f"{sanitize_diagnostic_sample(str(item.get('engine') or '-'))}/"
                f"{sanitize_diagnostic_sample(str(item.get('service') or '-'))})"
            )

    if log_tail:
        report_lines.append("")
        report_lines.append(t("[运行日志补充（已过滤正常网页请求；不保证属于上面的任务）]", "[Recent server logs may include unrelated tasks. Routine web requests omitted.]"))
        report_lines.extend(log_tail[-15:])

    return {
        "status": "success",
        "overall": overall,
        "generatedAt": now,
        "system": {
            "serverVersion": server_version,
            "os": os_summary,
            "python": py_ver,
            "freeDiskGb": free_gb,
            "diskStatus": disk_status,
            "enableVenv": enable_venv,
            "envTool": env_tool,
            "enableMirror": bool(getattr(args, "enable_mirror", True)),
            "enableWinexe": bool(getattr(args, "enable_winexe", False)),
            "maxConcurrentJobs": int(getattr(args, "max_concurrent_jobs", 1)),
            "logFile": sanitize_diagnostic_sample(log_path),
        },
        "directories": dirs,
        "engines": engines,
        "unknownErrors": unknown_errors,
        "logTail": log_tail,
        "reportText": "\n".join(report_lines),
    }
