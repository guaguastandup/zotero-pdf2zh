"""Prepare BabelDOC resources in the same managed runtime as translation."""
from __future__ import annotations

import os
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

from utils.execute import TaskCancelledError, _parse_progress, _record_engine_text, _terminate_process
from utils.logging_setup import console_text, get_logger, redact_secrets
from utils.task_manager import task_manager

logger = get_logger("asset_warmup")


class AssetWarmupError(RuntimeError):
    """Resource preparation failed, independently of environment installation."""


def _runtime_key(python: Path, env: dict[str, str]) -> tuple:
    # Preserve the venv path even when its Python is a symlink to a shared base.
    python = Path(python).absolute()
    root = python.parent.parent if python.parent.name.lower() in {"bin", "scripts"} else python.parent
    metadata = []
    for site in [root / "Lib" / "site-packages", *root.glob("lib/python*/site-packages")]:
        for pattern in ("babeldoc-*.dist-info/METADATA", "BabelDOC-*.dist-info/METADATA", "pdf2zh_next-*.dist-info/METADATA"):
            for file in site.glob(pattern):
                stat = file.stat()
                metadata.append((str(file), stat.st_mtime_ns, stat.st_size))
    stat = python.stat()
    return (str(python), stat.st_mtime_ns, tuple(sorted(metadata)), tuple(
        env.get(name, "") for name in ("HOME", "USERPROFILE", "XDG_CACHE_HOME", "TIKTOKEN_CACHE_DIR")
    ))


class AssetWarmup:
    """Serialize startup/task warmups; remember only successful runtime checks."""

    def __init__(self, timeout: float = 1200):
        self.timeout = timeout
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._process = None
        self._closed = threading.Event()
        self._ready_key = None

    def close(self):
        self._closed.set()
        with self._state_lock:
            process = self._process
        _terminate_process(process)

    def prepare(self, python: Path, env: dict[str, str], task_id=None):
        if self._lock.locked() and task_id:
            task_manager.report_stage("正在下载首次翻译所需资源，耗时取决于网络。请保持 Server 窗口打开。", task_id=task_id)
        while not self._lock.acquire(timeout=0.2):
            self.check_cancelled(task_id)
        try:
            self.check_cancelled(task_id)
            key = _runtime_key(python, env)
            if self._ready_key == key:
                return
            task_manager.report_stage("正在检查首次翻译所需资源。请保持 Server 窗口打开。", task_id=task_id)
            logger.info(console_text("正在检查首次翻译所需资源。请保持 Server 窗口打开。",
                                     "Checking first-use resources. Keep the Server window open."))
            self._run(python, env, task_id)
            self._ready_key = key
            logger.info(console_text("BabelDOC 资源已就绪。", "BabelDOC resources are ready."))
        finally:
            self._lock.release()

    def check_cancelled(self, task_id):
        if self._closed.is_set() or (task_id and task_manager.is_cancelled(task_id)):
            raise TaskCancelledError("资源准备已取消。")

    def _run(self, python, env, task_id):
        # No PDF, provider configuration or API call is involved. Do not use the
        # system BabelDOC executable, since its version/cache may differ.
        command = [str(python), "-I", "-u", "-X", "utf8", "-m", "babeldoc.main", "--warmup"]
        child_env = dict(env)
        child_env["PYTHONIOENCODING"] = "utf-8"
        tail = deque(maxlen=20)
        with self._state_lock:
            self.check_cancelled(task_id)
            process = subprocess.Popen(
                command, env=child_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                start_new_session=os.name != "nt",
            )
            self._process = process

        def read_output():
            for line in process.stdout:
                text = redact_secrets(line.rstrip())
                if not text:
                    continue
                tail.append(text)
                logger.info("[BabelDOC warmup] %s", text)
                if task_id:
                    _record_engine_text(text, task_id)
                    _parse_progress(text, task_id)

        from utils.logging_setup import task_log_context

        def read_task_output():
            with task_log_context(task_id):
                read_output()

        reader = threading.Thread(target=read_task_output, daemon=True)
        reader.start()
        deadline = time.monotonic() + self.timeout
        try:
            while process.poll() is None:
                self.check_cancelled(task_id)
                if time.monotonic() >= deadline:
                    raise AssetWarmupError("BabelDOC assets 资源准备超时，请检查网络后重试。")
                time.sleep(0.1)
            reader.join(timeout=2)
            self.check_cancelled(task_id)
            if process.returncode:
                detail = "\n".join(tail)
                from utils.error_catalog import classify_error_blob
                info = classify_error_blob(detail)
                if info and info.get("errorCode") == "OPENAI_SDK_INCOMPLETE":
                    raise AssetWarmupError(detail + "\n" + console_text(
                        info["userMessage"] + info["hint"],
                        "OpenAI Python package import failed. Restart the Server to check the "
                        "managed environment. If it fails again, copy the installation log.",
                    ))
                if info and info.get("errorCode") == "PYMUPDF_IMPORT_FAILED":
                    raise AssetWarmupError(detail + "\n" + console_text(
                        "PyMuPDF 导入失败，请检查 pdf2zh_next 环境并重启 Server。\n",
                        "PyMuPDF import failed. Check the pdf2zh_next environment and restart the Server.\n",
                    ))
                raise AssetWarmupError(
                    detail + "\nBabelDOC assets 资源准备未完成，请检查本次任务日志后重试。"
                )
        finally:
            _terminate_process(process)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            reader.join(timeout=2)
            process.stdout.close()
            with self._state_lock:
                self._process = None
