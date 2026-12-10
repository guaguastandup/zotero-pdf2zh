"""Server 运行时偏好持久化（如最大并行任务数），避免强制通过命令行参数配置。"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

_PREFS_LOCK = threading.Lock()
MIN_CONCURRENT_JOBS = 1
MAX_CONCURRENT_JOBS = 8


def clamp_max_concurrent_jobs(value: Any, default: int = 1) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(MIN_CONCURRENT_JOBS, min(MAX_CONCURRENT_JOBS, parsed))


def server_prefs_path(config_folder: str | os.PathLike[str]) -> Path:
    return Path(config_folder) / "server_prefs.json"


def load_server_prefs(config_folder: str | os.PathLike[str]) -> dict[str, Any]:
    path = server_prefs_path(config_folder)
    with _PREFS_LOCK:
        try:
            if not path.is_file():
                return {}
            loaded = json.loads(path.read_text(encoding="utf-8"))
            return loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            return {}


def save_server_prefs(
    config_folder: str | os.PathLike[str],
    updates: dict[str, Any],
) -> dict[str, Any]:
    path = server_prefs_path(config_folder)
    with _PREFS_LOCK:
        current: dict[str, Any] = {}
        try:
            if path.is_file():
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    current = loaded
        except (OSError, ValueError):
            current = {}
        current.update(updates or {})
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, path)
        except OSError:
            pass
        return current
