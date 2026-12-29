"""Stop only the descendants belonging to one piped translation."""
import logging
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path


class PipeTree:
    """A worker can outlive its parent and keep the stdout pipe open."""

    def __init__(self, process):
        self.process = process
        self.lock = threading.Lock()
        self.closed = False
        self.job = None
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
            kernel.CreateJobObjectW.restype = wintypes.HANDLE
            kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
            kernel.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
            kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
            self.kernel = kernel
            job = kernel.CreateJobObjectW(None, None)
            if job:
                if kernel.AssignProcessToJobObject(job, int(process._handle)):
                    self.job = job
                else:
                    kernel.CloseHandle(job)

    def stop(self):
        with self.lock:
            if self.closed:
                return
            if sys.platform != "win32":
                # Popen created a new session exclusively for this engine.
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                return
            if self.job and self.kernel.TerminateJobObject(self.job, 1):
                return
            # Some restricted launchers disallow nested Windows jobs.
            if self.process.poll() is None:
                try:
                    subprocess.run(
                        [str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"),
                         "/T", "/F", "/PID", str(self.process.pid)],
                        creationflags=subprocess.CREATE_NO_WINDOW, timeout=4,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
                    )
                except (OSError, subprocess.SubprocessError, KeyError):
                    logging.getLogger(__name__).warning("Cannot stop engine tree", exc_info=True)
                    self.process.kill()

    def close(self):
        with self.lock:
            self.closed = True
            if self.job:
                self.kernel.CloseHandle(self.job)
                self.job = None
