"""Prepare BabelDOC resources in the same managed runtime as translation."""
from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

from utils.error_catalog import access_violation, failure_diagnosis
from utils.execute import TaskCancelledError, _parse_progress, _record_engine_text, _terminate_process
from utils.logging_setup import console_text, get_logger, redact_secrets
from utils.task_manager import task_manager
from utils.windows_layout import ARCH, inspect_runtime, repair_url

logger = get_logger("asset_warmup")
MAX_RETRY_PAUSE = 60


class AssetWarmupError(RuntimeError):
    """Resource preparation failed, independently of environment installation."""


class LayoutProbeError(AssetWarmupError):
    def __init__(self, stage, timeout=False, returncode=None, report=None):
        self.report = report or {}
        if access_violation(returncode):
            self.code = "LAYOUT_ORT_CRASH" if stage == "runtime" else "ENGINE_ACCESS_VIOLATION"
        elif timeout:
            self.code = "LAYOUT_TIMEOUT"
        elif stage == "temp":
            self.code = "LAYOUT_TEMP"
        elif stage in ("start", "opencv", "onnx", "runtime", "babeldoc"):
            self.code = "LAYOUT_IMPORT"
        else:
            self.code = "LAYOUT_MODEL"
        info = failure_diagnosis(self.code)
        url = repair_url(self.report)
        hint = info["hint"]
        if url:
            hint = console_text("请更新或修复微软 Visual C++ v14 运行库，再重启 Server。", "Update or repair Microsoft Visual C++ v14 and restart Server.")
            hint += " " + url
        super().__init__(f"{info['userMessage']} [{stage}] {hint}")


_PROBE_STAGES = {
    "temp": "正在检查临时目录",
    "opencv": "正在检查版面分析依赖 OpenCV",
    "onnx": "正在检查版面分析依赖 ONNX",
    "runtime": "正在检查版面分析依赖 ONNX Runtime",
    "babeldoc": "正在检查版面分析依赖 BabelDOC",
    "model": "正在初始化版面分析模型",
    "predict": "正在测试版面分析模型",
    "ready": "版面分析自检通过",
}


def retryable_warmup(detail):
    # Earlier network warnings can precede a permanent failure in the same run.
    if re.search(r"PermissionError|access denied|permission denied|read-only file system|"
                 r"no space left|ENOSPC|WinError (?:5|112)\b|ModuleNotFoundError|ImportError|"
                 r"cannot import name|no module named|CERTIFICATE_VERIFY_FAILED|"
                 r"certificate verify failed|KeyboardInterrupt", detail, re.I):
        return False
    # Multi-mirror upstream races can log a 403/404 from one mirror while all
    # mirrors fail with "Failed to get fastest upstream"; still reject standalone 4xx.
    client_4xx = bool(re.search(
        r"(?:HTTP\S*|status|error)\s*[:=]?\s*['\"]?4(?!08|29)\d\d\b|\b4(?!08|29)\d\d Client Error",
        detail, re.I))
    upstream_race = bool(re.search(r"failed to get fastest upstream", detail, re.I))
    if client_4xx and not upstream_race:
        return False
    transient = bool(re.search(
        r"(?:Read|Connect|Write|Pool)Timeout|TimeoutError|timed out|ConnectionError|ConnectError|"
        r"ReadError|NetworkError|ProtocolError|ProxyError|LocalProtocolError|RemoteProtocolError|"
        r"ChunkedEncodingError|IncompleteRead|SSLEOFError|EOF occurred in violation of protocol|"
        r"connection (?:reset|aborted|refused)|"
        r"temporary failure in name resolution|getaddrinfo failed|name or service not known|"
        r"WinError (?:10054|10060|11001)|failed to get fastest upstream|"
        r"(?:HTTP\S*|status|error)\s*[:=]?\s*['\"]?(?:408|429|5\d\d)\b|"
        r"\b(?:408|429|5\d\d) (?:Client|Server) Error|HTTPStatusError|"
        r"file .+ is corrupted|failed to verify downloaded", detail, re.I))
    if not transient:
        return False
    # Sibling asyncio tasks cancelled during a network failure should not veto retries.
    return True


def _runtime_key(python: Path, env: dict[str, str]) -> tuple:
    # Preserve the venv path even when its Python is a symlink to a shared base.
    python = Path(python).absolute()
    root = python.parent.parent if python.parent.name.lower() in {"bin", "scripts"} else python.parent
    metadata = []
    for site in [root / "Lib" / "site-packages", *root.glob("lib/python*/site-packages")]:
        for pattern in ("babeldoc-*.dist-info/METADATA", "BabelDOC-*.dist-info/METADATA", "pdf2zh_next-*.dist-info/METADATA",
                        "onnx*-*.dist-info/METADATA", "opencv*-*.dist-info/METADATA", "numpy-*.dist-info/METADATA"):
            for file in site.glob(pattern):
                stat = file.stat()
                metadata.append((str(file), stat.st_mtime_ns, stat.st_size))
    home = Path(env.get("USERPROFILE" if os.name == "nt" else "HOME") or Path.home())
    model = home / ".cache" / "babeldoc" / "models" / "doclayout_yolo_docstructbench_imgsz1024.onnx"
    try:
        info = model.stat()
        metadata.append((str(model), info.st_mtime_ns, info.st_size))
    except OSError:
        pass
    stat = python.stat()
    return (str(python), stat.st_mtime_ns, tuple(sorted(metadata)), tuple(
        env.get(name, "") for name in ("HOME", "USERPROFILE", "XDG_CACHE_HOME", "TIKTOKEN_CACHE_DIR", "TEMP", "TMP", "TMPDIR")
    ))


class AssetWarmup:
    """Serialize startup/task warmups; remember only successful runtime checks."""

    def __init__(self, timeout: float = 1200):
        self.timeout = timeout
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._process = None
        self._closed = threading.Event()
        self.phase = None
        self._ready_key = None
        self.windows_runtime = {}
        self._waiters = set()

    def close(self):
        self._closed.set()
        with self._state_lock:
            process = self._process
        _terminate_process(process)

    def _report_stage(self, message, task_id):
        targets = set()
        if task_id:
            targets.add(task_id)
        with self._state_lock:
            targets.update(self._waiters)
        if not targets:
            task_manager.report_stage(message, task_id=None)
            return
        for target in targets:
            task_manager.report_stage(message, task_id=target)

    def prepare(self, python: Path, env: dict[str, str], task_id=None):
        if task_id:
            with self._state_lock:
                self._waiters.add(task_id)
        try:
            if self._lock.locked() and task_id:
                task_manager.report_stage("正在等待翻译环境自检完成。", task_id=task_id)
            while not self._lock.acquire(timeout=0.2):
                self.check_cancelled(task_id)
        finally:
            if task_id:
                with self._state_lock:
                    self._waiters.discard(task_id)
        try:
            self.check_cancelled(task_id)
            key = _runtime_key(python, env)
            if self._ready_key == key:
                return
            self._ready_key = None
            self.windows_runtime = {}
            self._report_stage("正在检查首次翻译所需资源。请保持 Server 窗口打开。", task_id)
            logger.info(console_text("正在检查首次翻译所需资源。请保持 Server 窗口打开。",
                                     "Checking first-use resources. Keep the Server window open."))
            deadline = time.monotonic() + self.timeout
            for attempt, pause in enumerate((5, 15, None), start=1):
                self.check_cancelled(task_id)
                try:
                    self._run(python, env, task_id, deadline)
                    break
                except LayoutProbeError:
                    raise
                except AssetWarmupError as exc:
                    detail = str(exc)
                    if pause is None or not retryable_warmup(detail):
                        raise
                    after = re.search(r"Retry-After\s*[:=]\s*(\d{1,12})\b", detail, re.I)
                    if after:
                        retry_after = int(after[1])
                        if retry_after > MAX_RETRY_PAUSE:
                            raise
                        pause = max(pause, retry_after)
                    if time.monotonic() + pause >= deadline:
                        raise
                    message = console_text(
                        f"BabelDOC 资源下载或校验失败，{pause} 秒后自动重试（{attempt+1}/3）。",
                        f"BabelDOC download or verification failed. Retrying in {pause}s ({attempt+1}/3).")
                    logger.warning("%s", message)
                    self._report_stage(message, task_id)
                    self._wait_retry(pause, task_id)
            self.check_cancelled(task_id)
            # A first download changes the model fingerprint during this check.
            self._ready_key = _runtime_key(python, env)
            logger.info(console_text("BabelDOC 资源已就绪。", "BabelDOC resources are ready."))
        finally:
            self.phase = None
            self._lock.release()

    def check_cancelled(self, task_id):
        if self._closed.is_set() or (task_id and task_manager.is_cancelled(task_id)):
            raise TaskCancelledError("资源准备已取消。")

    def _wait_retry(self, seconds, task_id):
        end = time.monotonic() + seconds
        while (remaining := end - time.monotonic()) > 0:
            self.check_cancelled(task_id)
            self._closed.wait(min(remaining, 0.2))

    def _run(self, python, env, task_id, deadline):
        self.phase = "assets"
        self._run_assets(python, env, task_id, deadline)
        self.phase = "layout"
        for attempt in range(2):
            try:
                self._probe(python, env, task_id, min(deadline, time.monotonic() + 120))
                return
            except LayoutProbeError as exc:
                if attempt or exc.code != "LAYOUT_TIMEOUT" or time.monotonic() + 120 > deadline:
                    raise
                logger.warning("Layout self-test timed out. Retrying in a fresh process.")
                self._report_stage("版面分析自检超时，正在重新检查（2/2）", task_id)

    def _probe(self, python, env, task_id, deadline):
        cmd = [str(python), "-I", "-B", "-u", "-X", "utf8", str(Path(__file__).resolve().with_name("layout_probe.py"))]
        started = time.time_ns() // 1000000
        probe_env = {k: v for k, v in env.items() if not re.search("KEY|TOKEN|SECRET|PASSWORD", k, re.I)}
        with self._state_lock:
            self.check_cancelled(task_id)
            process = self._process = subprocess.Popen(
                cmd, env=probe_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", start_new_session=os.name != "nt",
            )
        stage = "start"

        pid, arch = None, None

        def read_probe():
            nonlocal stage, pid, arch
            for line in process.stdout:
                token = line.strip().removeprefix("PDF2ZH_PROBE ")
                metadata = re.fullmatch(r"PDF2ZH_PROCESS ([0-9]{1,10}) ([a-z0-9-]+)", token)
                if metadata and os.name == "nt" and not pid:
                    pid, arch = int(metadata[1]), ARCH.get(metadata[2])
                    continue
                if token in _PROBE_STAGES:
                    stage = token
                    self._report_stage(_PROBE_STAGES[token], task_id)
                elif match := re.search(r'File "([^"]+)", line (\d+)', line):
                    token = f"{Path(match[1]).name}:{match[2]}"
                elif not re.fullmatch(r"(?:failure=|cv2=)[\w .+=-]{1,128}", token):
                    continue
                logger.info("[layout] %s", token)
                if task_id:
                    _record_engine_text("[layout] " + token, task_id)

        reader = threading.Thread(target=read_probe, daemon=True)
        reader.start()
        try:
            while process.poll() is None:
                self.check_cancelled(task_id)
                if time.monotonic() >= deadline:
                    raise LayoutProbeError(stage, timeout=True)
                time.sleep(0.1)
            reader.join(timeout=2)
            self.check_cancelled(task_id)
            report = {}
            if arch:
                crash_pid = pid if access_violation(process.returncode) else None
                report = inspect_runtime(arch, crash_pid, started)
                self.windows_runtime = report
                self.check_cancelled(task_id)
                message = f"[layout] MSVCP140.dll ({arch}) system={report.get('systemVersion', 'unknown')}"
                if report.get("module"):
                    message += f" fault={report['module']} version={report['version']} location={report['location']}"
                logger.info("%s", message)
                if task_id:
                    _record_engine_text(message, task_id)
            if process.returncode or stage != "ready":
                logger.warning("[layout] stage=%s exit=%s", stage, process.returncode)
                raise LayoutProbeError(stage, returncode=process.returncode, report=report)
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

    def _run_assets(self, python, env, task_id, deadline):
        # No PDF, provider configuration or API call is involved. Do not use the
        # system BabelDOC executable, since its version/cache may differ.
        command = [str(python), "-I", "-u", "-X", "utf8", "-m", "babeldoc.main", "--warmup"]
        child_env = dict(env)
        child_env["PYTHONIOENCODING"] = "utf-8"
        tail = deque(maxlen=120)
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
