"""网页端一键环境自检与脱敏排障报告生成服务（只读、零副作用）。"""

from __future__ import annotations

import os
import platform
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


def _tail_log_lines(log_path: str, max_lines: int = 30) -> list[str]:
    if not log_path or not os.path.isfile(log_path):
        return []
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as fp:
            lines = fp.readlines()
        tail = [sanitize_diagnostic_sample(ln) for ln in lines[-max_lines:]]
        return [ln for ln in tail if ln]
    except OSError:
        return []


def _check_directory(path: str, label: str) -> dict[str, Any]:
    exists = os.path.isdir(path)
    writable = exists and os.access(path, os.W_OK)
    return {
        "name": label,
        "path": sanitize_diagnostic_sample(path),
        "status": "ok" if writable else "error",
        "detail": "可读写" if writable else ("目录不存在" if not exists else "缺少写入权限"),
    }


def _check_engine_env(engine: str, env_tool: str) -> dict[str, Any]:
    existing = find_existing_environment(engine, env_tool)
    if not existing:
        return {
            "engine": engine,
            "installed": False,
            "status": "pending",
            "tool": "-",
            "envDir": "-",
            "versions": {},
            "detail": "尚未创建环境（首次使用该引擎时会自动安装）",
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
            "detail": f"无法读取包版本: {sanitize_diagnostic_sample(str(exc))}",
        }

    issues: list[str] = []
    if engine == "pdf2zh_next":
        bs_ver = versions.get("bitstring")
        if not (bs_ver and SpecifierSet(">=4.3.0,<5").contains(bs_ver)):
            issues.append(f"bitstring={bs_ver or '未安装'} (需 >=4.3.0,<5)")
        next_ver = versions.get("pdf2zh-next")
        if not pdf2zh_next_meets_minimum(next_ver):
            issues.append(f"pdf2zh-next={next_ver or '未安装'} (建议 >=2.9.0)")

    healthy, reason = managed_runtime_health(engine, python_path)
    if not healthy:
        issues.append(f"运行时检查失败: {sanitize_diagnostic_sample(str(reason))}")

    return {
        "engine": engine,
        "installed": True,
        "status": "ok" if not issues else "warn",
        "tool": tool,
        "envDir": sanitize_diagnostic_sample(str(env_dir)),
        "versions": versions,
        "detail": "运行环境正常" if not issues else "；".join(issues),
    }


def run_server_doctor(
    *,
    root_path: str,
    args: Any,
    server_version: str,
    output_folder: str,
    config_folder: str,
    recent_failures: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """执行只读环境自检并生成可直接复制发群/提 Issue 的脱敏排障报告。"""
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
        _check_directory(output_folder, "翻译输出目录 (translated)"),
        _check_directory(config_folder, "配置文件目录 (config)"),
    ]

    enable_venv = bool(getattr(args, "enable_venv", True))
    env_tool = str(getattr(args, "env_tool", "auto") or "auto")
    engines = (
        [_check_engine_env(name, env_tool) for name in ENGINE_ENV_NAMES]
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
        "=== Zotero-PDF2zh 脱敏排障报告 ===",
        f"生成时间: {now}",
        f"Server 版本: {server_version} (port={getattr(args, 'port', 8890)}, max_concurrent={getattr(args, 'max_concurrent_jobs', 1)})",
        f"操作系统: {os_summary}",
        f"Server Python: {py_ver}",
        f"环境模式: enable_venv={enable_venv}, env_tool={env_tool}, mirror={getattr(args, 'enable_mirror', True)}, winexe={getattr(args, 'enable_winexe', False)}",
        f"磁盘剩余空间: {free_gb if free_gb >= 0 else '未知'} GB",
        "",
        "[目录检查]",
    ]
    for d in dirs:
        report_lines.append(f"- {d['name']}: {d['detail']} ({d['path']})")

    report_lines.append("")
    report_lines.append("[翻译引擎环境]")
    if not enable_venv:
        report_lines.append("- 已关闭托管虚拟环境 (enable_venv=False)")
    else:
        for env in engines:
            ver_str = ", ".join(
                f"{k}={v or '未安装'}" for k, v in (env.get("versions") or {}).items()
            )
            extra = f" | {ver_str}" if ver_str else ""
            report_lines.append(
                f"- {env['engine']} [{env['status']}]: tool={env['tool']} | {env['detail']}{extra}"
            )

    if recent_failures:
        report_lines.append("")
        report_lines.append("[最近失败任务 (最多 3 条)]")
        for item in recent_failures[:3]:
            err_text = sanitize_diagnostic_sample(str(item.get("error") or item.get("message") or ""))
            err_compact = " / ".join(ln.strip() for ln in err_text.splitlines() if ln.strip())[:300]
            report_lines.append(
                f"- 文件={item.get('fileName') or '-'} | 引擎={item.get('engine') or '-'} | "
                f"服务={item.get('service') or '-'} | 模型={item.get('modelName') or '-'} | 错误={err_compact}"
            )

    if unknown_errors:
        report_lines.append("")
        report_lines.append("[未覆盖错误指纹统计 (本地脱敏样本)]")
        for item in unknown_errors[:5]:
            sample_one_line = " / ".join(
                ln.strip() for ln in str(item.get("sample") or "").splitlines() if ln.strip()
            )[:240]
            report_lines.append(
                f"- #{item.get('fingerprint')} (x{item.get('count', 1)}, "
                f"{item.get('engine') or '-'}/{item.get('service') or '-'}): {sample_one_line}"
            )

    if log_tail:
        report_lines.append("")
        report_lines.append("[运行日志尾部 (已脱敏)]")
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
