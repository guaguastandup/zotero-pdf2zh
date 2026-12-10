"""Non-invasive stdout/stderr tee to a size-rotated log file.

Keeps all existing ``print()`` calls and terminal formatting untouched while
mirroring readable, ANSI-stripped, secret-redacted lines into ``logs/server.log``
so users can attach a single log file when reporting issues.
"""

from __future__ import annotations

import os
import re
import sys
import threading
from datetime import datetime
from typing import Optional

_ANSI_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_ANSI_CSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_ANSI_ESC_RE = re.compile(r"\x1b[@-Z\\-_]")

# Redact common API key patterns before writing to disk so users can safely
# share logs/server.log in support channels.
_SECRET_PATTERNS = (
    (re.compile(r"\b(sk-[A-Za-z0-9_-]{4})[A-Za-z0-9_-]{8,}\b"), r"\1****"),
    (re.compile(r"\b(AIza[0-9A-Za-z_-]{4})[0-9A-Za-z_-]{10,}\b"), r"\1****"),
    (
        re.compile(
            r"(?i)((?:api[_-]?key|token|secret|password)\s*[=:]\s*['\"]?)([^\s'\",;]{8,})"
        ),
        r"\1****",
    ),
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
    return cleaned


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
        self._line_buf = ""
        self._last_progress_line = ""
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
        cleaned = sanitize_log_text(text)
        if not cleaned:
            return
        with self._lock:
            lines_to_emit = []
            # Normalize CRLF first, then handle in-place CR refreshes by
            # keeping only the latest segment before a newline.
            normalized = cleaned.replace("\r\n", "\n")
            for ch in normalized:
                if ch == "\r":
                    self._line_buf = ""
                elif ch == "\n":
                    line = self._line_buf.rstrip()
                    self._line_buf = ""
                    if line:
                        # Avoid flooding log file with identical spinner lines.
                        is_bar = "━" in line or "█" in line
                        if is_bar and line == self._last_progress_line:
                            continue
                        if is_bar:
                            self._last_progress_line = line
                        lines_to_emit.append(line)
                else:
                    self._line_buf += ch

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


class TeeStream:
    """Transparent wrapper around sys.stdout / sys.stderr."""

    def __init__(self, wrapped, sink: _RotatingLogSink):
        self._wrapped = wrapped
        self._sink = sink

    def write(self, data):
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
