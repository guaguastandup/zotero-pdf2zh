"""Non-invasive stdout/stderr tee to a size-rotated log file.

Keeps all existing ``print()`` calls and terminal formatting untouched while
mirroring readable, ANSI-stripped, secret-redacted lines into ``logs/server.log``
so users can attach a single log file when reporting issues.
"""

from __future__ import annotations

import os
from contextlib import ExitStack
import re
import sys
import threading
from datetime import datetime
from typing import Optional

from utils.logging_setup import current_task_id, redact_secrets

_ANSI_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_ANSI_CSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_ANSI_ESC_RE = re.compile(r"\x1b[@-Z\\-_]")

# Redact common API key patterns before writing to disk so users can safely
# share logs/server.log in support channels.
_SECRET_PATTERNS = (
    (re.compile(r"\b(sk-[A-Za-z0-9_-]{4})[A-Za-z0-9_-]{8,}\b"), r"\1****"),
    (re.compile(r"\b(AIza[0-9A-Za-z_-]{4})[0-9A-Za-z_-]{10,}\b"), r"\1****"),
)

_ACTIVE_SINK: Optional["_RotatingLogSink"] = None
_INSTALL_LOCK = threading.Lock()


def sanitize_log_text(text: str) -> str:
    """Strip ANSI control codes and redact obvious secret tokens."""
    if not text:
        return ""
    cleaned = _ANSI_OSC_RE.sub("", text)
    cleaned = _ANSI_CSI_RE.sub("", cleaned)
    cleaned = _ANSI_ESC_RE.sub("", cleaned)
    for pattern, replacement in _SECRET_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return redact_secrets(cleaned)


class _RotatingLogSink:
    def __init__(
        self,
        log_path: str,
        max_bytes: int = 5 * 1024 * 1024,
        backup_count: int = 3,
    ):
        self.log_path = os.path.abspath(log_path)
        self.max_bytes = max(1024, int(max_bytes))
        self.backup_count = max(1, int(backup_count))
        self._lock = threading.Lock()
        self._local = threading.local()
        os.makedirs(os.path.dirname(self.log_path), exist_ok=True)

    def _rotate_if_needed(self) -> None:
        try:
            if not os.path.exists(self.log_path):
                return
            if os.path.getsize(self.log_path) < self.max_bytes:
                return
            oldest = f"{self.log_path}.{self.backup_count}"
            if os.path.exists(oldest):
                os.remove(oldest)
            for idx in range(self.backup_count - 1, 0, -1):
                src = f"{self.log_path}.{idx}"
                dst = f"{self.log_path}.{idx + 1}"
                if os.path.exists(src):
                    os.replace(src, dst)
            os.replace(self.log_path, f"{self.log_path}.1")
        except OSError:
            pass

    def write_text(self, text: str) -> None:
        if not text:
            return
        with self._lock:
            lines_to_emit = []
            # Preserve job output. For general console progress keep only the latest refresh.
            # A token and its key may arrive in separate writes. Redact the
            # entire line once, including a CRLF split across two writes.
            # Never splice a progress update or partial credential from another job.
            task = current_task_id()
            prefix = f"[job:{task}] " if re.fullmatch(r"[0-9a-f-]{36}", task) else ""
            buf = getattr(self._local, "buf", "") if getattr(self._local, "task", None) == task else ""
            self._local.task = task
            if prefix:
                # Rich also writes lines terminated with CR only.
                text = text.replace("\r\n", "\n").replace("\r", "\n")
            parts = (buf + text).split("\n")
            self._local.buf = parts.pop()
            for part in parts:
                line = sanitize_log_text(part.removesuffix("\r").rsplit("\r", 1)[-1]).rstrip()
                if line or prefix:
                    lines_to_emit.append(prefix + line)

            if not lines_to_emit:
                return

            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            payload = "".join(f"[{ts}] {ln}\n" for ln in lines_to_emit)
            try:
                self._rotate_if_needed()
                with open(self.log_path, "a", encoding="utf-8", errors="replace") as fp:
                    fp.write(payload)
            except OSError:
                pass

    def task_output(self, task_id):
        """Snapshot the rotation chain, reading outside the writer lock."""
        if not re.fullmatch(r"[0-9a-f-]{36}", task_id):
            return ""
        marker = f"] [job:{task_id}] ".encode()
        with ExitStack() as stack:
            files = []
            with self._lock:
                for i in range(self.backup_count, -1, -1):
                    path = self.log_path + (f".{i}" if i else "")
                    try:
                        fp = stack.enter_context(open(path, "rb"))
                        files.append((fp, os.fstat(fp.fileno()).st_size))
                    except FileNotFoundError:
                        continue
            result = []
            # Search newest files first. Most tasks fit in the current file.
            for fp, size in reversed(files):
                matches = [line for line in fp.read(size).split(b"\n")
                           if line.startswith(marker, 20)]
                result[:0] = matches
                if matches and b"PDF2zh task start" in matches[0]:
                    break
            return b"\n".join(result).decode("utf-8", errors="replace")


def task_output(task_id):
    if _ACTIVE_SINK:
        try:
            return _ACTIVE_SINK.task_output(task_id)
        except OSError:
            pass
    return ""


# stdout and stderr share one physical console. Never move the cursor back
# over a diagnostic or a different task's output.
_console_lock = threading.RLock()
_last_panel = None


class TeeStream:
    """Transparent wrapper around sys.stdout / sys.stderr."""

    def __init__(self, wrapped, sink: _RotatingLogSink):
        self._wrapped = wrapped
        self._sink = sink

    def write(self, data):
        global _last_panel
        with _console_lock:
            _last_panel = None
            result = self._wrapped.write(data)
        try:
            if isinstance(data, bytes):
                text = data.decode(getattr(self._wrapped, "encoding", None) or "utf-8", errors="replace")
            else:
                text = str(data)
            self._sink.write_text(text)
        except Exception:
            pass
        return result

    def draw_progress(self, owner, lines, size):
        """Render a bounded VT panel without copying cursor commands to disk."""
        global _last_panel
        cols, rows = size
        with _console_lock:
            move = ""
            if _last_panel and _last_panel[:2] == (owner, size):
                move = f"\033[{_last_panel[2]}A"
            visible = lines[-min(10, rows - 2):]
            self._wrapped.write(move + "".join(
                "\r\033[2K" + line[:cols - 2] + "\n" for line in visible
            ))
            self._wrapped.flush()
            _last_panel = (owner, size, len(visible))

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        return self._wrapped.flush()

    def isatty(self):
        return self._wrapped.isatty()

    def fileno(self):
        return self._wrapped.fileno()

    @property
    def buffer(self):
        return getattr(self._wrapped, "buffer", None)

    @property
    def encoding(self):
        return getattr(self._wrapped, "encoding", "utf-8")

    @property
    def errors(self):
        return getattr(self._wrapped, "errors", "replace")

    def __getattr__(self, name):
        return getattr(self._wrapped, name)


def install_log_tee(
    log_dir: str,
    filename: str = "server.log",
    max_bytes: int = 5 * 1024 * 1024,
    backup_count: int = 3,
) -> Optional[str]:
    """Mirror sys.stdout and sys.stderr into a rotating log file.

    Returns the resolved log file path, or None if installation failed.
    Safe to call multiple times (idempotent).
    """
    global _ACTIVE_SINK
    with _INSTALL_LOCK:
        if _ACTIVE_SINK is not None:
            return _ACTIVE_SINK.log_path
        try:
            log_path = os.path.abspath(os.path.join(log_dir, filename))
            sink = _RotatingLogSink(
                log_path,
                max_bytes=max_bytes,
                backup_count=backup_count,
            )
            sys.stdout = TeeStream(sys.stdout, sink)
            sys.stderr = TeeStream(sys.stderr, sink)
            _ACTIVE_SINK = sink
            return log_path
        except Exception:
            return None


def log_raw_text(text: str) -> None:
    """Mirror raw PTY/subprocess text directly into the active log file."""
    sink = _ACTIVE_SINK
    if sink is not None and text:
        sink.write_text(text)


def active_log_file() -> Optional[str]:
    sink = _ACTIVE_SINK
    return sink.log_path if sink is not None else None
