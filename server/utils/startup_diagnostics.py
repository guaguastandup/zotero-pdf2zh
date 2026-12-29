"""Bounded, passive startup diagnostics. Never interrupt a translation."""
from contextlib import contextmanager
import faulthandler
import os
from pathlib import Path
import re
import tempfile
import threading
import time

TRACE_ENV = "ZOTERO_NEXT_STARTUP_TRACE"
STALL_SECONDS = 120

STAGES = {
    "start": "正在启动翻译引擎",
    "assets": "正在检查首次翻译所需资源",
    "worker": "正在启动翻译子进程",
    "service": "正在检查翻译接口",
    "config": "正在准备排版环境和临时目录",
    "layout": "正在初始化版面分析模型",
    "parse": "正在解析 PDF 版面",
}


def stage_for_line(text, previous):
    text = text.lower()
    if "start to translate:" in text:
        return "parse"
    if "loading onnx model" in text or "available provider:" in text:
        return "layout"
    if previous in ("worker", "service") and "watermark output" in text:
        return "config"
    if "translator.utils:using" in text or re.search(r"using [\w-]+ translator\b", text):
        return "service"
    if "translate in subprocess" in text:
        return "worker"
    if "warmup babeldoc assets" in text or "downloading all assets" in text:
        return "assets"
    return None


@contextmanager
def worker_trace(high_level):
    """Limit the native watchdog to config creation, including blocked C imports."""
    path = os.environ.get(TRACE_ENV)
    original = getattr(high_level, "create_babeldoc_config", None)
    if not path or not original:
        yield
        return

    def traced(*args, **kwargs):
        try:
            output = open(path, "xb")
        except OSError:
            return original(*args, **kwargs)
        with output:
            already_enabled = faulthandler.is_enabled()
            try:
                if not already_enabled:
                    faulthandler.enable(file=output)
                faulthandler.dump_traceback_later(STALL_SECONDS - 5, file=output)
            except (OSError, RuntimeError, ValueError):
                if not already_enabled:
                    faulthandler.disable()
                return original(*args, **kwargs)
            try:
                return original(*args, **kwargs)
            finally:
                faulthandler.cancel_dump_traceback_later()
                if not already_enabled:
                    faulthandler.disable()

    high_level.create_babeldoc_config = traced
    try:
        yield
    finally:
        high_level.create_babeldoc_config = original


def trace_summary(path):
    # Keep module names and line numbers only. No source, locals or home paths.
    try:
        with path.open("rb") as source:
            data = source.read(32768).decode("utf-8", "replace")
    except OSError:
        return ""
    frames = re.findall(r'File "([^"]+)", line (\d+)', data)
    return " ".join(f"{Path(file).name}:{line}" for file, line in frames[:24])


def watch(task_id, path, stop, manager, record):
    previous, since = None, time.monotonic()
    while not stop.wait(1):
        task = manager.get_task(task_id) or {}
        stage = task.get("startupStage")
        if (not stage or stage == "parse" or task.get("progress") or task.get("finished")
                or manager.is_cancelled(task_id)):
            return
        if previous != stage:
            previous, since = stage, time.monotonic()
        elif time.monotonic() - since >= STALL_SECONDS:
            frames = trace_summary(path)
            if stop.is_set():
                return
            record(task_id, f"[startup] stage={stage} elapsed={int(time.monotonic()-since)}s frames={frames or 'unavailable'}")
            current = manager.get_task(task_id) or {}
            if current.get("startupStage") == stage and not current.get("progress"):
                hint = ("请检查接口地址和服务商请求记录" if stage == "service" else
                        "请检查网络和资源缓存" if stage == "assets" else
                        "请保留当前日志并检查版面自检结果")
                manager.report_stage(f"{STAGES[stage]}时间较长，{hint}，可复制本次日志排查。", task_id=task_id)
            return


@contextmanager
def monitor_startup(task_id, env, manager, record):
    with tempfile.TemporaryDirectory(prefix="pdf2zh-diagnostic-", ignore_cleanup_errors=True) as temp:
        path = Path(temp) / "startup.trace"
        env[TRACE_ENV] = str(path)
        stop = threading.Event()
        thread = threading.Thread(target=watch, args=(task_id, path, stop, manager, record), daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=2)
            env.pop(TRACE_ENV, None)
            frames = trace_summary(path)
            if frames and not manager.is_cancelled(task_id):
                record(task_id, "[startup] worker frames=" + frames)


class _TrackedProcess:
    """Expose the real Process, closing the parent's copy after handle transfer."""

    def __init__(self, process, sender):
        self._process = process
        self._sender = sender
        self._reported = False

    def __getattr__(self, name):
        return getattr(self._process, name)

    def start(self):
        self._process.start()
        # 2.10.2 waits for events for 30 min. An orphaned writer masks EOF on
        # native crashes. A normal child already writes a terminal event itself.
        self._sender.close()

    def join(self, *args, **kwargs):
        self._process.join(*args, **kwargs)
        code = self._process.exitcode
        if code and not self._reported:
            from utils.hook_report import emit_marker
            self._reported = True
            emit_marker(f"[ZOTERO:WORKER-EXIT] {code}")


class _ProgressIPC:
    """Module-local adapter; never change multiprocessing for other modules."""

    def __init__(self, module, target):
        self.module, self.target = module, target

    def __getattr__(self, name):
        return getattr(self.module, name)

    def Process(self, *args, **kwargs):
        process = self.module.Process(*args, **kwargs)
        params = kwargs.get("args", ())
        if kwargs.get("target") is self.target and len(params) == 5:
            sender = params[2]
            if getattr(sender, "writable", False) and not getattr(sender, "readable", True):
                return _TrackedProcess(process, sender)
        return process


def install_progress_ipc(version):
    if version != "2.10.2":
        return lambda: None
    try:
        from pdf2zh_next import high_level
    except ImportError:
        # Alternate CLI entry points need not ship the private worker module.
        return lambda: None
    if not hasattr(high_level, "multiprocessing") or not hasattr(high_level, "_translate_wrapper"):
        return lambda: None
    native = high_level.multiprocessing
    high_level.multiprocessing = _ProgressIPC(native, high_level._translate_wrapper)
    return lambda: setattr(high_level, "multiprocessing", native)
