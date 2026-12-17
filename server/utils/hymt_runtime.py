"""On-demand Hy-MT3 installation and bounded reuse of a loopback inference process."""
import errno
import hashlib
import http.client
import os
import platform
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.request
import zipfile
from contextlib import contextmanager, closing, ExitStack
from dataclasses import dataclass
from pathlib import Path

from utils.hymt_queue import Scheduler
from utils.logging_setup import console_text, get_logger
from utils.task_manager import TaskCancelledError, task_manager

logger = get_logger("hymt")
BUILD = "b13358"
SERVICE = "hymt-local"
MODEL_NAME = "Hy-MT3-1.8B-Q8_0.gguf"


@dataclass(frozen=True)
class Asset:
    name: str
    size: int
    digest: str
    urls: tuple


MODEL = Asset(MODEL_NAME, 1908528448, "03e246991a57d31fe01ac203331e032eabd327ffd0098e570411b811f6119af8", (
    "https://modelscope.cn/models/Tencent-Hunyuan/Hy-MT3-1.8B-GGUF/resolve/master/" + MODEL_NAME,
    "https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/main/" + MODEL_NAME,
))
# Pinned ggml-org/llama.cpp release assets. Never execute a moving latest build.
PACKAGES = {
    ("Darwin", "arm64"): ("macos-arm64.tar.gz", 17622588, "284cb96e84cfe0102c3d47f0f28fca7098fb5c35aa320a63e8f349e44d2a332f"),
    ("Windows", "x86_64"): ("win-cpu-x64.zip", 27351433, "ac4bc027dd63c53e43baf0f9eedaeeedafc0e4abe71e482c0443bbc22fc500c6"),
    ("Windows", "arm64"): ("win-cpu-arm64.zip", 15281225, "2ae89b88ed8dc5b41885d27dcbc32ee8b208f777073fa7f6022b0dadc4403088"),
    ("Linux", "x86_64"): ("ubuntu-x64.tar.gz", 24399188, "ac97406113e0873a4d74eca2281ec3915c3055c3de03502e292db72653173821"),
    ("Linux", "arm64"): ("ubuntu-arm64.tar.gz", 19857761, "0d8dc46615d34b7fbe45f9f7a328adcfc2d57d9aae74efd835b87e15520235e5"),
}


def inference_threads():
    # Keep the tested two-thread baseline unless explicitly tuning CPU inference.
    if platform.system() == "Darwin":
        return 2
    count = getattr(os, "process_cpu_count", os.cpu_count)() or 2
    try:
        requested = int(os.environ.get("ZOTERO_HY_THREADS", "2"))
    except ValueError:
        requested = 2
    return max(1, min(count, 6, requested if requested > 0 else 2))


VULKAN_PACKAGES = {
    ("Windows", "x86_64"): ("win-vulkan-x64.zip", 30596960, "08af870f7cb0737cbf145788b9729a9685e4712ef1579928b710ee9ca75af2b8"),
    ("Windows", "arm64"): ("win-vulkan-arm64.zip", 18883502, "dd674ec67cddf020352856c5881f11a47829a27af144fd39d8a59daa0ab2329c"),
}


def runner_asset(*, vulkan=False):
    arch = platform.machine().lower()
    packages = VULKAN_PACKAGES if vulkan else PACKAGES
    spec = packages.get((platform.system(), {"amd64": "x86_64", "aarch64": "arm64"}.get(arch, arch)))
    if not spec:
        return None
    suffix, size, digest = spec
    name = f"llama-{BUILD}-bin-{suffix}"
    official = f"https://github.com/ggml-org/llama.cpp/releases/download/{BUILD}/{name}"
    # Only public pinned binary downloads. The checksum is never fetched from the proxy.
    urls = (official,) if os.getenv("ZOTERO_HY_OFFICIAL_ONLY") == "1" else (official, "https://gh-proxy.com/" + official)
    return Asset(name, size, digest, urls)


MESSAGES = {
    "RUNTIME": ("混元的 llama.cpp 运行包下载失败。", "请检查 GitHub 连接，或用浏览器下载终端列出的运行包，原样放入 server/hymt-local/ 后重试，无需解压。"),
    "DEPENDENCY": ("混元无法检查系统内存。", "如果刚更新过，请关闭 Server 后重新双击启动器补齐 psutil 依赖。"),
    "DOWNLOAD": ("混元本地模型或运行包下载失败。", "请检查 Server 到 GitHub、ModelScope 或 Hugging Face 的网络后重试，已下载的部分会保留。"),
    "VERIFY": ("混元本地文件校验失败。", "未加载损坏的文件。请检查下载源和磁盘后重试。"),
    "STORAGE": ("无法在 server/hymt-local 保存混元模型或运行包。", "请确认目录可写，首次安装预留至少 2.2 GB 空间。"),
    "MEMORY": ("本机可用内存或系统提交余量不足，混元已停止。", "请先关闭占内存较多的程序，再单独翻译一篇 PDF。4 GiB 是启动最低要求，解析 PDF 还需要额外内存。"),
    "START": ("混元本地服务启动失败。", "请检查系统兼容性和可用内存，并查看本次任务的启动日志。"),
    "INFERENCE": ("混元本地推理失败或译文不完整。", "请检查本机内存和原文长度，尝试减少页数。未切换到在线服务。"),
    "LANGUAGE": ("混元暂不支持该目标语言。", "请选择其他目标语言或翻译服务。"),
}


class HyError(RuntimeError):
    def __init__(self, reason, detail="", *, memory=None):
        self.reason = reason
        self.memory = memory
        if memory is not None:
            detail = (detail + " " + _memory_report(memory)).strip()
        super().__init__(f"Hy-MT3 {reason}: {MESSAGES[reason][0]} {detail}")

    def diagnosis(self):
        message, hint = MESSAGES[self.reason]
        return dict(errorCode="HYMT_" + self.reason, userMessage=message, hint=hint)


def _valid(path, asset, check):
    if not path.is_file() or path.stat().st_size != asset.size:
        return False
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(2**20):
            check()
            sha.update(block)
    return sha.hexdigest() == asset.digest


def _fetch(url, path, asset, check, report):
    start = path.stat().st_size if path.exists() else 0
    req = urllib.request.Request(url, headers={"Range": f"bytes={start}-"} if start else {})
    with urllib.request.urlopen(req, timeout=25) as response:
        if response.status == 206:
            if response.headers.get("Content-Range") != f"bytes {start}-{asset.size-1}/{asset.size}":
                raise ValueError("unexpected content range")
        elif response.status == 200:
            start = 0  # A mirror may ignore Range. Never append a full response.
        else:
            raise ValueError(f"HTTP {response.status}")
        done = start
        bucket = -1
        with path.open("ab" if start else "wb") as stream:
            while True:
                check()
                block = response.read(256 * 1024)
                if not block:
                    break
                done += len(block)
                if done > asset.size:
                    raise ValueError("oversized download")
                stream.write(block)
                pct = done * 100 // asset.size
                if pct // 5 != bucket:
                    bucket = pct // 5
                    report(console_text(f"正在下载 {asset.name} · {pct}%", f"Downloading {asset.name} · {pct}%"))
        if done != asset.size:
            raise ValueError(f"short download {done}/{asset.size}")


def ensure_asset(root, asset, check, report):
    target = root / asset.name
    part = target.with_suffix(target.suffix + ".part")
    if target.is_symlink() or part.is_symlink():
        raise HyError("STORAGE", asset.name)
    if _valid(target, asset, check):
        return target
    if target.exists():
        logger.warning("Hy-MT3: replacing corrupted asset %s", asset.name)
        target.unlink()
    if part.exists() and part.stat().st_size >= asset.size:
        if _valid(part, asset, check):
            part.replace(target)
            return target
        part.unlink()
    if shutil.disk_usage(root).free < asset.size - (part.stat().st_size if part.exists() else 0) + 160_000_000:
        raise HyError("STORAGE", asset.name)
    reason = "DOWNLOAD"
    for url in asset.urls * 2:
        if url.startswith("https://gh-proxy.com/"):
            report(console_text("GitHub 下载失败，尝试 gh-proxy.com，完成后校验 SHA-256", "Trying gh-proxy.com with pinned SHA-256"))
        check()
        try:
            _fetch(url, part, asset, check, report)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            if isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EACCES, errno.EROFS):
                raise HyError("STORAGE", asset.name) from exc
            logger.warning("Hy-MT3 %s: %s", asset.name, exc)
            continue
        report(console_text("正在校验 ", "Verifying ") + asset.name)
        if _valid(part, asset, check):
            part.replace(target)
            return target
        part.unlink()
        reason = "VERIFY"
    if reason == "DOWNLOAD" and asset.name.startswith("llama-"):
        logger.warning("Hy-MT3 · %s %s → %s", console_text("手动下载，无需解压：", "Manual download, do not extract:"),
                       asset.urls[0], target)
        raise HyError("RUNTIME", asset.name)
    raise HyError(reason, asset.name)


def _unpack(archive, work):
    # Only the SHA-256 verified platform archive reaches this private directory.
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as package:
            package.extractall(work)
    else:
        with tarfile.open(archive, "r:gz") as package:
            package.extractall(work, filter="data")
    name = "llama-server.exe" if os.name == "nt" else "llama-server"
    binary = next(work.rglob(name), None)
    if not binary or not binary.is_file():
        raise HyError("START", name)
    return binary


def _stop(proc):
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        except ProcessLookupError:
            pass


class _MemoryMiB(int):
    """Carry both Windows counters with the exact sample used for admission."""

    def __new__(cls, physical, commit):
        result = super().__new__(cls, min(physical, commit))
        result.physical, result.commit = physical, commit
        return result


def _memory_report(available):
    if isinstance(available, _MemoryMiB):
        return (f"available RAM={available.physical} MiB · commit headroom={available.commit} MiB"
                f" · budget={int(available)} MiB")
    return f"available RAM={available} MiB"


def _windows_memory_mib():
    # PERFORMANCE_INFORMATION reports page counts, not bytes or graphics memory.
    import ctypes
    from ctypes import wintypes
    class Info(ctypes.Structure):
        _fields_ = ([("cb", wintypes.DWORD)] +
                    [(k, ctypes.c_size_t) for k in ("total", "limit", "peak", "physical", "free", "cache",
                                                     "kernel", "paged", "nonpaged", "page")] +
                    [(k, wintypes.DWORD) for k in ("handles", "processes", "threads")])
    info = Info()
    info.cb = ctypes.sizeof(info)
    if not ctypes.windll.psapi.GetPerformanceInfo(ctypes.byref(info), info.cb) or not info.page:
        raise OSError("GetPerformanceInfo failed")
    return _MemoryMiB(info.free * info.page // 1048576,
                      max(0, info.limit - info.total) * info.page // 1048576)


def _native_ram_mib():
    # 4.3.3 starts the first upgraded process in its own isolated Python.
    # No pip install, no writes to that runtime and no bypass of the memory guard.
    if platform.system() == "Darwin":
        stats = subprocess.check_output(["/usr/bin/vm_stat"], text=True, timeout=2,
                                        env={**os.environ, "LC_ALL": "C"})
        page = re.search(r"page size of (\d+) bytes", stats)
        pages = dict(re.findall(r"^Pages (free|inactive):\s+(\d+)", stats, re.M))
        if page and len(pages) == 2:
            return sum(map(int, pages.values())) * int(page[1]) // 1048576
    elif platform.system() == "Linux":
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    raise OSError("No available memory reading")


def _available_mib():
    try:
        if os.name == "nt":
            return _windows_memory_mib()
        try:
            import psutil
        except ImportError:
            return _native_ram_mib()
        return psutil.virtual_memory().available // 1048576
    except (OSError, RuntimeError, AttributeError, ValueError, subprocess.SubprocessError) as exc:
        raise HyError("DEPENDENCY", "Cannot read available system memory") from exc


def _capacity(available):
    # Conservative admission budget, not a measurement of model size.
    if available < 4096:
        raise HyError("MEMORY", "before model load", memory=available)
    return 1 + (available - 4096) // 1024


def _healthy(port, auth):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        conn.request("GET", "/v1/models", headers={"Authorization": "Bearer " + auth})
        response = conn.getresponse()
        if response.status == 200 and b"hymt3" in response.read(65536):
            return True
    except (OSError, http.client.HTTPException):
        pass
    finally:
        conn.close()
    return False


def _wait_ready(proc, port, auth, check):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        check()
        if proc.poll() is not None:
            raise HyError("START", f"llama-server exit={proc.returncode}")
        if _healthy(port, auth):
            return
        time.sleep(.15)
    raise HyError("START", "llama-server readiness timeout")


def _vulkan_device(exe, env, check):
    check()
    result = subprocess.run(
        [str(exe), "--list-devices"], cwd=exe.parent, env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=12, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    check()
    if result.returncode:
        raise HyError("START", f"Vulkan probe exit={result.returncode}")
    candidates = []
    for line in result.stdout.decode("utf-8", "replace").splitlines():
        match = re.fullmatch(r"\s*(Vulkan\d+): (.+) \((\d+) MiB, (\d+) MiB free\)\s*", line)
        if not match:
            continue
        device, name, _, free = match.groups()
        if re.search(r"llvmpipe|lavapipe|swiftshader|microsoft basic render", name, re.I):
            continue
        logger.info("Hy-MT3 · %s · %s · Vulkan budget=%s MiB (may share RAM)", device, name, free)
        # Reserve headroom for KV and compute buffers above the 1.78 GiB GGUF.
        if int(free) >= 3072:
            candidates.append((int(free), device))
    if not candidates:
        raise HyError("START", "No Vulkan GPU with >= 3072 MiB free")
    return max(candidates)


class LocalRuntime:
    def __init__(self, server):
        self.root = Path(server).resolve() / "hymt-local"
        self.closed = threading.Event()
        self.proc = None

        self._lock = threading.Lock()
        self.scheduler = None
        self.users = {}
        self._discard = False
        self._memory_stop = (None, False)
        self._resources = ExitStack()
        self._env = self._key = self._timer = None
        self.keep_seconds = 180
        value = os.getenv("ZOTERO_HY_KEEP_ALIVE", "")
        if re.fullmatch(r"[0-9]{1,6}", value):
            self.keep_seconds = min(600, int(value))

    def _drop(self):
        if self._timer:
            self._timer.cancel()
        self._env = self._key = self._timer = None
        if self.scheduler:
            self.scheduler.close()
            self.scheduler = None
        self._resources.close()
        self._discard = False
        self._memory_stop = (None, False)

    def close(self):
        self.closed.set()
        queue = self.scheduler
        if queue:
            queue.abort()
        if self._lock.acquire(False):
            try:
                if self.users:
                    _stop(self.proc)
                else:
                    self._drop()
            finally:
                self._lock.release()
        else:
            _stop(self.proc)

    def _idle(self, deadline):
        # The caller holds the lock. A cancelled timer may already be waiting.
        def tick():
            with self._lock:
                if self._timer is timer:
                    self._idle(deadline)
        remaining = deadline - time.monotonic()
        try:
            keep = (remaining > 0 and not self.closed.is_set() and
                    self.proc.poll() is None and _available_mib() >= 2048)
        except HyError:
            keep = False
        if not keep:
            self._drop()
            return
        timer = threading.Timer(min(5, remaining), tick)
        timer.daemon = True
        self._timer = timer
        timer.start()

    def _load(self, package, workers, check, report, optional):
        with ExitStack() as stack:
            stack.enter_context(closing(self._lease(check, report, optional=optional)))
            check()
            _capacity(_available_mib())
            try:
                model = ensure_asset(self.root, MODEL, check, report)
            except OSError as exc:
                raise HyError("STORAGE", str(exc)) from exc

            def launch(asset, vulkan, count):
                # The asset lease outlives both processes, but their contexts
                # must never coexist in RAM.
                with ExitStack() as process:
                    def start(n):
                        return process.enter_context(self._start(asset, model, check, report, vulkan, n))

                    try:
                        env = start(count)
                    except HyError as error:
                        if count <= 1 or error.reason != "START" or "llama-server exit=" not in str(error):
                            raise
                        check()
                        _capacity(_available_mib())
                        report(console_text("多路推理启动失败，降到单路重试", "Retrying model startup with one slot"))
                        env = start(1)
                    check()
                    available = _available_mib()
                    # Throttling the queue cannot release allocated contexts.
                    if (platform.system() == "Windows" and int(env["ZOTERO_HY_WORKERS"]) > 1
                            and available < 3072):
                        process.close()
                        check()
                        report(console_text("为 PDF 解析释放内存，改用单路重新加载混元",
                                            "Freeing memory for PDF layout, reloading Hy-MT3 with one slot")
                               + " · " + _memory_report(available))
                        env = start(1)
                        check()
                        available = _available_mib()
                    if available < 1536:
                        raise HyError("MEMORY", "after model load", memory=available)
                    report(console_text("本地模型已就绪", "Local model ready") + " · " + self.device
                           + " · " + _memory_report(available))
                    stack.enter_context(process.pop_all())
                return env

            gpu = runner_asset(vulkan=True) if platform.system() == "Windows" else None
            if gpu and os.getenv("ZOTERO_HY_DEVICE", "").lower() != "cpu":
                report(console_text("检测 Vulkan 显卡", "Checking Vulkan GPUs"))
                try:
                    env = launch(gpu, True, workers)
                except (HyError, OSError, subprocess.TimeoutExpired) as exc:
                    check()
                    if isinstance(exc, HyError) and exc.reason in ("MEMORY", "DEPENDENCY"):
                        raise
                    logger.warning("Hy-MT3 Vulkan: %s", exc)
                    report(console_text("显卡加速不可用，改用单并发 CPU", "GPU unavailable, switching to one CPU slot"))
                    env = launch(package, False, 1)
            else:
                env = launch(package, False, workers)
            self._resources = stack.pop_all()
            self._env = env

    def unload_idle(self):
        if not self._lock.acquire(False):
            return False
        try:
            if self.users:
                return False
            self._drop()
            return True
        finally:
            self._lock.release()

    def status(self):
        queue = self.scheduler
        return dict(queue.status(), device=self.device) if queue else {"jobs": 0, "slots": 0}

    def memory_stop(self):
        # Read while the job still owns its session, before _drop clears it.
        with self._lock:
            return self._memory_stop

    def _abort_model(self, proc, stopped, queue, reason, memory=None):
        with self._lock:
            if stopped.is_set() or self.scheduler is not queue or not self.users:
                return
            self._discard = reason
            # Publish the cause before waking blocked requests. A separate job
            # marker avoids cancelling other services in Hybrid Free.
            for marker in self.users.values():
                try:
                    (marker if reason == "MEMORY" else marker.with_name("stopped")).touch()
                except OSError:
                    logger.warning("Cannot record Hy-MT3 stop reason", exc_info=True)
            queue.abort()
            if reason == "MEMORY":
                # After abort no new admission can race this check. Never replay
                # inference, shared jobs, or an already single-slot attempt.
                retry = (platform.system() == "Windows" and len(self.users) == 1
                         and queue.slots > 1 and queue.peak == 0)
                self._memory_stop = (memory, retry)
                _stop(proc)

    def _monitor(self, proc, stopped, queue):
        low_samples = 0
        busy = 0
        while not stopped.wait(1):
            if proc.poll() is not None:
                self._abort_model(proc, stopped, queue, "INFERENCE")
                return
            try:
                free = _available_mib()
            except HyError:
                low_samples = 0
                queue.restrict(1)
                continue
            if stopped.is_set():
                return
            # PDF parsing can briefly compete with a shared-memory GPU.
            # Pause admissions first. Never wait out a critical shortage.
            low_samples = low_samples + 1 if free < 1024 else 0
            if free < 512 or low_samples >= 5:
                logger.warning("[HYMT_MEMORY] %s · %s · samples=%d",
                               console_text("系统内存或提交额度不足，已停止本地混元",
                                            "Low RAM or commit headroom, stopping local Hy-MT3"),
                               _memory_report(free), low_samples)
                self._abort_model(proc, stopped, queue, "MEMORY", free)
                return
            if low_samples == 1:
                logger.info("Hy-MT3 · %s · %s", console_text("暂停新请求，等待内存恢复",
                            "Pausing new requests until memory recovers"), _memory_report(free))
            limit = 0 if low_samples else 1 if free < 2048 else 2 if free < 3072 else queue.slots
            try:
                import psutil
                busy = min(5, busy + 1) if psutil.cpu_percent() >= 95 else max(0, busy - 1)
            except (ImportError, OSError, RuntimeError):
                busy = 0
            if busy >= 3:
                limit = min(limit, max(1, queue.slots // 2))
            elif 3072 <= free < 3328 and queue.pressure >= 2:
                limit = min(limit, queue.pressure)
            limit = min(limit, queue.slots)
            if limit != queue.pressure:
                logger.info("Hy-MT3 · %s · CPU busy samples=%d", _memory_report(free), busy)
            queue.restrict(limit)

    @contextmanager
    def session(self, task_id, glossary_path=None, *, optional=False, workers=1, qps=10, automatic=False):
        def check():
            if self.closed.is_set():
                raise TaskCancelledError("Hy-MT3 stopped")
            task_manager.check_cancelled(task_id)

        def report(message):
            logger.info("Hy-MT3 · %s", message)
            task_manager.report_stage("Hy-MT3 · " + message, task_id=task_id)

        package = runner_asset()
        if not package:
            raise HyError("START", platform.platform())
        check()
        report(console_text("检查本地模型和运行包", "Checking local model and runtime"))
        while not self._lock.acquire(timeout=.2):
            check()
            if optional:
                raise HyError("START", "local model is starting")
        token = None
        try:
            check()
            if self._timer:
                self._timer.cancel()
                self._timer = None
            # 0 is automatic. Reserve at most one slot per logical CPU in
            # this mode. Actual concurrency ramps from 1–2 by throughput.
            requested = workers
            if automatic and not workers:
                workers = os.cpu_count() or 2
            key = (workers, os.getenv("ZOTERO_HY_DEVICE"))
            if self.users:
                if self._discard:
                    raise HyError(self._discard, memory=self._memory_stop[0])
                if self.proc.poll() is not None:
                    raise HyError("START")
                available = _available_mib()
                if available < 2048:
                    raise HyError("MEMORY", "sharing model", memory=available)
                report(console_text("共享已加载的模型", "Sharing active model"))
            elif (self._env and key == self._key and self.proc.poll() is None
                  and _available_mib() >= 2048
                  and _healthy(int(self._env["ZOTERO_HY_PORT"]), self._env["ZOTERO_HY_AUTH"])):
                report(console_text("复用已加载的模型", "Reusing warm model"))
            else:
                self._drop()
                self._load(package, workers, check, report, optional)
                self._key = key
                self.scheduler = Scheduler(int(self._env["ZOTERO_HY_WORKERS"]))
            check()
            actual = min(workers, self.scheduler.slots)
            ticket = self.scheduler.register(actual, qps, automatic, lambda: task_manager.is_cancelled(task_id))
            token = ticket["ZOTERO_HY_TICKET"]
            folder = tempfile.TemporaryDirectory(dir=self.root, prefix="job-")
            failure = Path(folder.name) / "failure"
            pressure = Path(folder.name) / "memory"
            if not self.users:
                self._stopped = threading.Event()
                threading.Thread(target=self._monitor, args=(self.proc, self._stopped, self.scheduler), daemon=True).start()
            self.users[token] = pressure
            env = dict(self._env, **ticket, ZOTERO_HY_WORKERS=str(actual), ZOTERO_HY_CSV=str(glossary_path or ""),
                       ZOTERO_HY_FAILURE=str(failure), ZOTERO_HY_PRESSURE=str(pressure),
                       ZOTERO_HY_STOPPED=str(pressure.with_name("stopped")))
        except BaseException:
            if token:
                self.scheduler.remove(token)
                self.users.pop(token, None)
            if not self.users:
                self._drop()
            raise
        finally:
            self._lock.release()
        success = False
        try:
            report(f"requested={requested or 'auto'} · slots={actual} · shared={self.scheduler.slots} · "
                   f"limit={self.scheduler.budget()} · jobs={len(self.users)}")
            yield env
            check()
            success = not failure.exists() and not pressure.exists()
        finally:
            with self._lock:
                self.scheduler.remove(token)
                del self.users[token]
                if not self.users:
                    self._stopped.set()
                    if self._discard or not success or self.closed.is_set():
                        self._drop()
                    else:
                        self.scheduler.restrict(self.scheduler.slots)
                        self._idle(time.monotonic() + self.keep_seconds)
            folder.cleanup()

    @contextmanager
    def _start(self, package, model, check, report, vulkan, workers=1):
        try:
            archive = ensure_asset(self.root, package, check, report)
            tmp = tempfile.TemporaryDirectory(dir=self.root, prefix="run-")
        except OSError as exc:
            raise HyError("STORAGE", str(exc)) from exc
        with tmp as path, ExitStack() as cleanup:
            work = Path(path)
            env = {k: v for k, v in os.environ.items() if k.upper() in {
                "PATH", "HOME", "USERPROFILE", "TEMP", "TMPDIR", "TMP", "SYSTEMROOT",
                "WINDIR", "LOCALAPPDATA", "APPDATA", "LANG", "USER", "COMSPEC"}}
            report(console_text("启动本地翻译服务", "Starting local translation service"))
            key = work / "session.key"
            auth = secrets.token_hex(32)
            try:
                exe = _unpack(archive, work)
                key.write_text(auth + "\n", encoding="ascii")
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1", 0))
                    port = sock.getsockname()[1]
                threads = str(inference_threads())
                backend = "Metal" if platform.system() == "Darwin" else "CPU"
                target = workers
                gpu_limit = None
                if vulkan:
                    free, backend = _vulkan_device(exe, env, check)
                    # Integrated GPUs share RAM. Never add this budget to system RAM.
                    gpu_limit = 1 + (free - 3072) // 768
                    workers = min(workers, gpu_limit)
                available = _available_mib()
                # Rechecking a large cached GGUF can briefly lower available
                # memory. Only wait after the initial 4 GiB check passed.
                if 3072 <= available < 4096:
                    report(console_text("校验后可用内存略低于 4 GiB，最多等待 3 秒",
                                        "Below 4 GiB after verification, waiting up to 3 seconds"))
                    for _ in range(12):
                        time.sleep(.25)
                        check()
                        available = _available_mib()
                        if not 3072 <= available < 4096:
                            break
                ram_limit = _capacity(available)
                workers = min(workers, ram_limit)
                report(f"{_memory_report(available)} · RAM/commit slots={ram_limit}" +
                       (f" · Vulkan slots={gpu_limit}" if gpu_limit is not None else ""))
                if target > workers:
                    constraint = "RAM/commit" if workers == ram_limit else "Vulkan"
                    report(console_text(f"{constraint} 余量限制，本次并发从 {target} 降至 {workers}，设置不变",
                                        f"{constraint} limits slots to {workers} of {target} for this job only"))
                logger.info("Hy-MT3 · %s · threads=%s · slots=%d", backend, threads, workers)
                cmd = [str(exe), "-m", str(model), "-a", "hymt3", "-c", str(8192 * workers), "-np", str(workers),
                       "-t", threads, "-tb", threads, "--offline", "--host", "127.0.0.1",
                       "--port", str(port), "--api-key-file", str(key), "--no-ui", "--jinja",
                       "--cache-ram", "0", "--threads-http", str(workers + 1), "-lv", "2"]
                if vulkan:
                    cmd += ["-ngl", "all", "--device", backend]
                elif platform.system() == "Darwin":
                    cmd += ["-ngl", "all"]
                else:
                    cmd += ["-ngl", "0", "--device", "none"]
                check()
                self.proc = subprocess.Popen(cmd, cwd=exe.parent, env=env, stdin=subprocess.DEVNULL,
                                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                cleanup.callback(self._release)
                _wait_ready(self.proc, port, auth, check)
                self.device = backend
                key.unlink()
                yield_env = {"ZOTERO_HY_PORT": str(port), "ZOTERO_HY_AUTH": auth,
                             "ZOTERO_HY_WORKERS": str(workers)}
            except (OSError, tarfile.TarError, zipfile.BadZipFile) as exc:
                raise HyError("START", str(exc)) from exc
            yield yield_env

    def _release(self):
        _stop(self.proc)
        self.proc = None

    def _lease(self, check, report, *, optional=False):
        if (self.root.is_symlink() or getattr(self.root, "is_junction", lambda: False)()
                or (self.root / "runtime.lock").is_symlink()):
            raise HyError("STORAGE")
        try:
            self.root.mkdir(exist_ok=True)
            db = sqlite3.connect(self.root / "runtime.lock", timeout=.3, check_same_thread=False)
        except (sqlite3.Error, OSError) as exc:
            raise HyError("STORAGE", str(exc)) from exc
        try:
            waiting = False
            while True:
                check()
                try:
                    db.execute("BEGIN EXCLUSIVE")
                    return db
                except sqlite3.OperationalError as exc:
                    if exc.sqlite_errorcode not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                        raise HyError("STORAGE", str(exc)) from exc
                    if optional:
                        raise HyError("START", "another local translation is active") from exc
                    if not waiting:
                        report(console_text("等待上一个本地任务结束", "Waiting for the previous local job"))
                        waiting = True
        except BaseException:
            db.close()
            raise
