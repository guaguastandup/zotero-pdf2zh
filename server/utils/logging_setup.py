"""Centralized logging configuration, context correlation, and secret redaction."""

from contextlib import contextmanager
from contextvars import ContextVar
import locale
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import sys
import shlex
import shutil
import subprocess
from typing import Iterable, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROOT_LOGGER_NAME = "zotero_pdf2zh"
DEFAULT_LOG_MAX_BYTES = 5 * 1024 * 1024  # 5 MiB
DEFAULT_LOG_BACKUP_COUNT = 5

_current_task_id: ContextVar[str] = ContextVar("zotero_task_id", default="-")
_current_request_id: ContextVar[str] = ContextVar("zotero_request_id", default="-")

# Sensitive flag/key patterns
_SENSITIVE_KEY_TOKENS = (
    "key",
    "secret",
    "token",
    "password",
    "passwd",
    "auth",
    "credential",
)

# Inline patterns in free-form log messages
_INLINE_KV_RE = re.compile(
    r"(?i)((?:api[_-]?key|secret[_-]?(?:id|key)|authorization|token|secret|password|passwd)"
    r"""["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|(?:bearer\s+|basic\s+)?[^\s,;\]}&]+)"""
)
_BEARER_RE = re.compile(r"(?i)(\b(?:Bearer|Basic)\s+)([A-Za-z0-9._~\-+/=]+)")
_SK_TOKEN_RE = re.compile(r"\b((?:sk|pk)-(?:proj-|ant-)?[A-Za-z0-9_-]{12,})\b")
_URL_RE = re.compile(r"https?://[^\s'\"<>]+")


def console_text(zh: str, en: str) -> str:
    """Select first-party console prompts without changing the process or task locale."""
    language = os.getenv("LC_ALL") or os.getenv("LC_MESSAGES") or os.getenv("LANG")
    if not language:
        try:
            language = locale.getlocale()[0]
        except (ValueError, locale.Error):
            language = None
    return zh if (language or "").lower().startswith(("zh", "chinese")) else en


def _short_id(value: Optional[str]) -> str:
    if not value:
        return "-"
    text = str(value).strip()
    if not text:
        return "-"
    return text[:8]


def _mask_secret_value(value: str) -> str:
    if not value:
        return value
    if value.startswith("***") or value == "<redacted>":
        return value
    if len(value) <= 6:
        return "***"
    return f"{value[:2]}***{value[-4:]}"


def _redact_url(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    changed = False
    netloc = parts.netloc
    if "@" in netloc:
        userinfo, host = netloc.rsplit("@", 1)
        if ":" in userinfo:
            user, _ = userinfo.split(":", 1)
            netloc = f"{user}:***@{host}"
        else:
            netloc = f"***@{host}"
        changed = True

    query = parts.query
    if query:
        pairs = parse_qsl(query, keep_blank_values=True)
        new_pairs = []
        for k, v in pairs:
            if any(tok in k.lower() for tok in _SENSITIVE_KEY_TOKENS):
                new_pairs.append((k, "***"))
                changed = True
            else:
                new_pairs.append((k, v))
        if changed:
            query = urlencode(new_pairs, safe="*")

    if not changed:
        return url
    return urlunsplit((parts.scheme, netloc, parts.path, query, parts.fragment))


def redact_secrets(text: str) -> str:
    """Scrub API keys, tokens, secret IDs, and credentialed URLs from text."""
    if not text or not isinstance(text, str):
        return text

    result = _URL_RE.sub(lambda m: _redact_url(m.group(0)), text)
    result = _BEARER_RE.sub(lambda m: f"{m.group(1)}{_mask_secret_value(m.group(2))}", result)
    result = _INLINE_KV_RE.sub(r"\1****", result)
    result = _SK_TOKEN_RE.sub(lambda m: _mask_secret_value(m.group(1)), result)
    return result


def redact_command(cmd: Iterable[object]) -> str:
    """Format a subprocess command list with sensitive flags/values redacted."""
    tokens = [str(item) for item in cmd]
    safe = []
    redact_next = False
    for token in tokens:
        if redact_next:
            safe.append("***")
            redact_next = False
            continue
        if token.startswith("-"):
            if "=" in token:
                flag, val = token.split("=", 1)
                if any(k in flag.lower() for k in _SENSITIVE_KEY_TOKENS):
                    safe.append(f"{flag}=***")
                    continue
                safe.append(f"{flag}={redact_secrets(val)}")
                continue
            if any(k in token.lower() for k in _SENSITIVE_KEY_TOKENS):
                safe.append(token)
                redact_next = True
                continue
        safe.append(redact_secrets(token))
    # This is display only. Popen still receives the original argument list.
    if sys.platform == "win32":
        return subprocess.list2cmdline(safe)
    return " ".join(shlex.quote(arg) if not arg or any(c.isspace() for c in arg) else arg
                    for arg in safe)


def current_task_id():
    return _current_task_id.get()


@contextmanager
def task_log_context(task_id: Optional[str]):
    """Bind a task_id to all logs emitted inside the current context/thread."""
    token = _current_task_id.set(task_id or "-")
    try:
        yield
    finally:
        _current_task_id.reset(token)


@contextmanager
def request_log_context(request_id: Optional[str]):
    """Bind a request_id to all logs emitted inside the current context/thread."""
    token = _current_request_id.set(_short_id(request_id))
    try:
        yield
    finally:
        _current_request_id.reset(token)


def set_request_id(request_id: Optional[str]):
    return _current_request_id.set(_short_id(request_id))


def reset_request_id(token) -> None:
    _current_request_id.reset(token)


class ContextFilter(logging.Filter):
    """Inject task_id, request_id, and concise console tag into every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        task_id = _short_id(_current_task_id.get())
        request_id = _current_request_id.get()
        record.task_id = task_id
        record.request_id = request_id
        if task_id != "-":
            record.ctx = f" [task:{task_id}]"
        elif request_id != "-":
            record.ctx = f" [req:{request_id}]"
        else:
            record.ctx = ""
        return True


class SecretRedactingFilter(logging.Filter):
    """Ensure formatted log messages and exception text never leak secrets."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = redact_secrets(rendered)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
            if record.exc_text:
                record.exc_text = redact_secrets(record.exc_text)
        except Exception:
            pass
        return True


class _DynamicStdoutHandler(logging.StreamHandler):
    """StreamHandler that always resolves current sys.stdout (test/redirect safe)."""

    def __init__(self):
        super().__init__(stream=None)
        self._progress_width = 0

    @staticmethod
    def _progress_text(record):
        done, total = record.passage_progress
        percent = done * 100 // total
        label = f"OmniPaper [{record.task_id}] "
        count = f"{percent:3d}%  {done}/{total}"
        # Leave the final column free so narrow terminals don't auto-wrap.
        available = shutil.get_terminal_size().columns - 1
        width = min(28, available - len(label) - len(count) - 3)
        if width < 5:
            return label + count if len(label + count) <= available else count[:available]
        filled = width * done // total
        return f"{label}[{'#' * filled}{'-' * (width - filled)}] {count}"

    def emit(self, record: logging.LogRecord) -> None:
        stream = sys.stdout
        if stream is None:
            return
        try:
            # Handler.handle holds the lock across this write. Break the line
            # before warnings or stage changes so they cannot be overwritten.
            if getattr(record, "passage_progress", None) and getattr(stream, "isatty", lambda: False)():
                msg = self._progress_text(record)
                stream.write("\r" + msg.ljust(self._progress_width))
                self._progress_width = len(msg)
                stream.flush()
                return
            msg = self.format(record)
            if self._progress_width:
                msg = self.terminator + msg
                self._progress_width = 0
            try:
                stream.write(msg + self.terminator)
            except UnicodeEncodeError:
                encoding = getattr(stream, "encoding", None) or "utf-8"
                safe_msg = msg.encode(encoding, errors="replace").decode(encoding, errors="replace")
                stream.write(safe_msg + self.terminator)
            stream.flush()
        except Exception:
            self.handleError(record)


def _normalize_level(level) -> int:
    if isinstance(level, int):
        return level
    name = str(level or "INFO").strip().upper()
    return getattr(logging, name, logging.INFO)


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """Return a child logger under the zotero_pdf2zh namespace."""
    if not name or name == ROOT_LOGGER_NAME:
        return logging.getLogger(ROOT_LOGGER_NAME)
    if name.startswith(ROOT_LOGGER_NAME + "."):
        return logging.getLogger(name)
    return logging.getLogger(f"{ROOT_LOGGER_NAME}.{name}")


def setup_logging(
    log_dir: Optional[str] = None,
    level: str = "INFO",
    log_file: Optional[str] = None,
    enable_file: bool = True,
    max_bytes: int = DEFAULT_LOG_MAX_BYTES,
    backup_count: int = DEFAULT_LOG_BACKUP_COUNT,
) -> Optional[Path]:
    """Configure console + rotating file logging for the server (idempotent)."""
    numeric_level = _normalize_level(level)
    root = logging.getLogger(ROOT_LOGGER_NAME)
    # Root accepts DEBUG so file handler can always retain full diagnostics,
    # while console_handler enforces the user's --log-level.
    root.setLevel(min(numeric_level, logging.DEBUG))
    root.propagate = False

    # Close and replace existing managed handlers so re-calling setup_logging is clean
    for handler in list(root.handlers):
        root.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass

    ctx_filter = ContextFilter()
    secret_filter = SecretRedactingFilter()

    console_handler = _DynamicStdoutHandler()
    console_handler.setLevel(numeric_level)
    console_handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s [%(levelname)s]%(ctx)s %(message)s",
            datefmt="%H:%M:%S",
        )
    )
    console_handler.addFilter(ctx_filter)
    console_handler.addFilter(secret_filter)
    root.addHandler(console_handler)

    resolved_log_path: Optional[Path] = None
    if enable_file:
        try:
            if log_file:
                resolved_log_path = Path(log_file).expanduser().resolve()
                resolved_log_path.parent.mkdir(parents=True, exist_ok=True)
            else:
                base_dir = Path(log_dir) if log_dir else Path(__file__).resolve().parent.parent / "logs"
                base_dir.mkdir(parents=True, exist_ok=True)
                resolved_log_path = base_dir / "server.log"

            file_handler = RotatingFileHandler(
                str(resolved_log_path),
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding="utf-8",
            )
            file_handler.setLevel(logging.DEBUG)
            file_handler.setFormatter(
                logging.Formatter(
                    fmt="%(asctime)s [%(levelname)s] [%(name)s] [req=%(request_id)s task=%(task_id)s] %(message)s",
                    datefmt="%Y-%m-%d %H:%M:%S",
                )
            )
            file_handler.addFilter(ctx_filter)
            file_handler.addFilter(secret_filter)
            root.addHandler(file_handler)
        except OSError:
            resolved_log_path = None

    return resolved_log_path


def rotate_log_file_if_needed(
    path: Path,
    max_bytes: int = DEFAULT_LOG_MAX_BYTES,
    backup_count: int = 3,
) -> None:
    """Rotate a standalone append-only log file (e.g. wenyi bridge.log) on startup."""
    try:
        log_path = Path(path)
        if not log_path.is_file() or log_path.stat().st_size < max_bytes:
            return
        if backup_count <= 0:
            log_path.unlink(missing_ok=True)
            return
        oldest = log_path.with_name(f"{log_path.name}.{backup_count}")
        if oldest.exists():
            oldest.unlink()
        for idx in range(backup_count - 1, 0, -1):
            src = log_path.with_name(f"{log_path.name}.{idx}")
            dst = log_path.with_name(f"{log_path.name}.{idx + 1}")
            if src.exists():
                os.replace(src, dst)
        os.replace(log_path, log_path.with_name(f"{log_path.name}.1"))
    except OSError:
        pass
