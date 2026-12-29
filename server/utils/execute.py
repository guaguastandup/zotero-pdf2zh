import os
import collections
import re
import select
import signal
import shutil
import subprocess
import sys
import threading
from datetime import datetime
from contextlib import nullcontext
from utils.startup_diagnostics import STAGES, monitor_startup, stage_for_line

from utils.deepseek_thinking import prepare_deepseek_runtime_command
from utils.engine_process import PipeTree
from utils.next_runtime import external_next_python
from utils.error_catalog import FREE_SERVICES, classify_error_message, worker_exit, access_violation
from utils.log_tee import log_raw_text, sanitize_log_text
from utils.logging_setup import get_logger, redact_command, redact_secrets
from utils.table_runtime import prepare_table_runtime_command
from utils.task_manager import TaskCancelledError, task_manager

logger = get_logger("execute")


def _terminate_process(process):
    """Gracefully terminate a subprocess (and its POSIX process group), escalating to kill if needed."""
    if process is None or process.poll() is not None:
        return
    try:
        if sys.platform != "win32":
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError, OSError):
                process.terminate()
        else:
            process.terminate()
    except Exception:
        pass

    def _escalate_kill():
        try:
            process.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            try:
                if sys.platform != "win32":
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError, OSError):
                        process.kill()
                else:
                    process.kill()
            except Exception:
                pass
        except Exception:
            pass

    threading.Thread(target=_escalate_kill, daemon=True).start()


# 引擎输出的尾部行缓冲: 错误分类、无产物诊断与网页单任务日志抽屉的数据源。
# 采用有界 LRU OrderedDict 保留最近 60 个任务的尾部日志，既供运行中/结束后网页端随时查看，
# 又防止长期运行后内存随历史任务数无限增长。
_ENGINE_TAILS: "collections.OrderedDict[str, collections.deque]" = collections.OrderedDict()
# Keep the last child separate from status messages, command lines and older
# attempts. It shares the task log's eviction policy and sanitized strings.
_ENGINE_STREAMS = {}
_ENGINE_TAIL_LOCK = threading.Lock()
_TAIL_MAX_LINES = 160
_MAX_RETAINED_TASKS = 60

# rich 的 ANSI 颜色/超链接/光标控制序列, 展示给用户前要清除。
_ANSI_CSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_ANSI_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_OSC_LEFTOVER_RE = re.compile(r"\]?8;;[^ ]*")


def _clean_engine_line(line: str) -> str:
    line = _ANSI_OSC_RE.sub("", line)
    line = _ANSI_CSI_RE.sub("", line)
    line = _CONTROL_RE.sub("", line)
    line = _OSC_LEFTOVER_RE.sub("", line)
    return " ".join(line.split()).strip()


def _record_engine_text(text, task_id=None, *, child=True):
    if not task_id:
        return
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    for line in raw.splitlines():
        cleaned = sanitize_log_text(_clean_engine_line(line))[:2048]
        if not cleaned:
            continue
        with _ENGINE_TAIL_LOCK:
            tail = _ENGINE_TAILS.get(task_id)
            if tail is None:
                tail = collections.deque(maxlen=_TAIL_MAX_LINES)
                _ENGINE_TAILS[task_id] = tail
                while len(_ENGINE_TAILS) > _MAX_RETAINED_TASKS:
                    expired, _ = _ENGINE_TAILS.popitem(last=False)
                    _ENGINE_STREAMS.pop(expired, None)
            else:
                _ENGINE_TAILS.move_to_end(task_id)
            if child:
                if task_id not in _ENGINE_STREAMS:
                    _ENGINE_STREAMS[task_id] = collections.deque(maxlen=40)
                stream = _ENGINE_STREAMS[task_id]
                if not stream or stream[-1] != cleaned:
                    stream.append(cleaned)
            if tail and tail[-1] == cleaned:
                continue
            tail.append(cleaned)


def append_task_log(task_id, text):
    """向单任务日志缓冲追加一条状态或引擎日志行（自动时间戳与脱敏）。"""
    if not task_id or not text:
        return
    ts = datetime.now().strftime("%H:%M:%S")
    for ln in str(text).splitlines():
        ln = ln.strip()
        if ln:
            _record_engine_text(f"[{ts}] {ln}", task_id=task_id, child=False)


def get_task_log_lines(task_id, max_lines=160):
    """返回指定任务的清洁日志行列表，供网页端单任务日志抽屉展示。"""
    if not task_id:
        return []
    with _ENGINE_TAIL_LOCK:
        items = list(_ENGINE_TAILS.get(task_id) or ())
    return items[-max(1, int(max_lines)):]


def recent_engine_output(n=40, task_id=None):
    """指定任务引擎输出的尾部行, 供错误解读与诊断。"""
    with _ENGINE_TAIL_LOCK:
        items = list(_ENGINE_TAILS.get(task_id) or ())
    return '\n'.join(items[-n:])


def clear_engine_tail(task_id):
    """裁剪超限的历史任务日志缓冲，保留最近任务的日志供网页端随时查阅。"""
    if not task_id:
        return
    with _ENGINE_TAIL_LOCK:
        while len(_ENGINE_TAILS) > _MAX_RETAINED_TASKS:
            expired, _ = _ENGINE_TAILS.popitem(last=False)
            _ENGINE_STREAMS.pop(expired, None)


def _begin_engine_run(task_id):
    if task_id:
        with _ENGINE_TAIL_LOCK:
            _ENGINE_STREAMS.pop(task_id, None)
        task_manager.update_task(task_id, {"engineExitCode": None, "workerExitCode": None, "engineEvidence": None, "retryNotice": None})


def last_child_output(task_id):
    with _ENGINE_TAIL_LOCK:
        return "\n".join(_ENGINE_STREAMS.get(task_id, ()))


def _record_engine_exit(task_id, code):
    if task_id:
        task_manager.update_task(task_id, {"engineExitCode": code})
        append_task_log(task_id, f"[引擎退出] exitCode={code}")
        logger.info("[engine] exitCode=%s", code)


from utils.environment_lifecycle import managed_python_env
task_manager.set_log_hook(append_task_log)

# 参考文献跳过状态标记(短 ASCII, 不受 rich 折行影响): table_runner 子进程
# 打印, 这里翻译成用户可读的任务消息——否则"开关没生效"只有终端日志可查,
# Zotero 里的用户完全不知道发生了什么。
_REF_SKIP_MARKER_RE = re.compile(r"\[ZOTERO:REF-SKIP\] (ok|fuse|native|rotated|none)(?::(\d+))?")

_REF_SKIP_MESSAGES = {
    "fuse": "参考文献跳过未生效：疑似误判保护触发（文献区域占比过高），本次按原生翻译",
    "native": "参考文献跳过未生效：当前 pdf2zh_next/BabelDOC 版本组合未经验证，本次按原生翻译",
    "rotated": "参考文献跳过未生效：检测到旋转或裁剪页，本次按原生翻译",
    "none": "参考文献跳过未生效：未识别到参考文献段落（本篇样式可能不匹配），本次按原生翻译",
}

# 增强表格降级标记(table_runner 子进程), 同样翻译成任务消息。
_TABLE_SKIP_MARKER_RE = re.compile(r"\[ZOTERO:TABLE-SKIP\] native")


def _report_reference_skip_status(task_id, marker):
    kind = marker.group(1)
    if kind == "ok":
        text = f"参考文献跳过生效：保留 {marker.group(2)} 个段落不翻译"
    else:
        text = _REF_SKIP_MESSAGES[kind]
    task = task_manager.get_task(task_id) or {}
    warnings = [w for w in (task.get("warnings") or []) if w != text]
    if kind != "ok":
        warnings.append(text)
    task_manager.update_task(task_id, {
        "status": "running",
        "message": text,
        "warnings": warnings,
    })


# Match lines like: "translate ... 10/100"
# MAIN_PROGRESS_RE = re.compile(r"\btranslate\b[^\r\n]*?(\d+)/(\d+)\b", re.IGNORECASE)

# pdf2zh_next
# 核心修改：在 translate 和 分数 之间，严禁出现英文字母 (a-z) 和括号
# 这样就能完美避开类似 "Translate Paragraphs (1/1)" 这种子任务。
MAIN_PROGRESS_RE = re.compile(
    r"\btranslate\s+[^a-z\(\)\r\n]*?(\d+)/(\d+)\b", 
    re.IGNORECASE
)

# Match step-like lines where only status message should be updated
STEP_PROGRESS_RE = re.compile(r"(.+?)\(\d+/\d+\)\s+.*?(\d+)/(\d+)")

# Legacy pdf2zh (1.x) progress format
LEGACY_PROGRESS_RE = re.compile(r"(?:translate|Running|Parse).*?(\d+)/(\d+)", re.IGNORECASE)

# Strip ANSI sequences before regex matching
ANSI_ESCAPE = re.compile(r"(?:\x1B[@-_]|[\x80-\x9F])[0-?]*[ -/]*[@-~]")


# 🌟 新增：专门针对 pdf2zh (tqdm) 进度条的精准捕获！
# 特征：匹配竖线 "|" 加上 " 3/17 [" 这样的格式
PDF2ZH_TQDM_RE = re.compile(r"\|\s*(\d+)/(\d+)\s+\[")

# 首次运行下载字体/排版模型资产及提取术语表阶段识别（当 progress 仍为 0 时提供清晰中文状态）
_ASSET_DOWNLOAD_RE = re.compile(
    r"(?:\bdownload(?:ing)?\b.*?(?:assets?|models?|fonts?|weights?|\.onnx|\.ttf|\.otf|huggingface|hf_hub))"
    r"|(?:babeldoc\.assets\b.*?\bdownload(?:ing)?\b)"
    r"|(?:\bfetching\s+\d+\s+files\b)"
    r"|(?:huggingface\.co|\.onnx\b|NotoSans|SourceHan|GoNoto)",
    re.IGNORECASE,
)
_GLOSSARY_EXTRACT_RE = re.compile(
    r"(?:auto[-\s_]?extract(?:ing)?\s+glossary|extract\s+glossary)",
    re.IGNORECASE,
)

def _windows_visible_console_size():
    """Visible window size, not the (often much wider) screen buffer."""
    if sys.platform != "win32":
        return None
    from utils.windows_console import visible_size
    return visible_size()


def _detect_terminal_size(default_cols=80, default_rows=24):
    """Size of the terminal the user actually sees."""
    cols, rows = default_cols, default_rows
    visible = _windows_visible_console_size()
    if visible:
        cols, rows = visible
    else:
        try:
            size = os.get_terminal_size()
            if size.columns > 0:
                cols = size.columns
            if size.lines > 0:
                rows = size.lines
        except (OSError, ValueError, AttributeError):
            pass
    return max(1, int(cols)), max(1, int(rows))


def _apply_terminal_size_env(env, cols, rows):
    env["COLUMNS"] = str(cols)
    env["LINES"] = str(rows)


def _child_terminal_size(cols, rows):
    # Windows can advance to the next row on writing the last cell. Rich
    # rewinds by logical lines, so even a single wrapped row accumulates.
    if sys.platform == "win32":
        return max(1, int(cols) - 1), max(1, int(rows))
    return max(40, int(cols) - 1), max(10, int(rows))


# Rich may wrap even the exception class across lines. Store only a code,
# never a provider response, in task metadata. No change to process lifetime.
_RETRY_STATUS = re.compile(r"retrying.{0,300}?in([0-9.]+)secondsasit(?:raised|raises)", re.I)
_HTTP_DENIED = re.compile(r"(?:httperror:|http|statuscode[:=]?|errorcode[:=]?)403\b|403(?:clienterror|forbidden)", re.I)


# Rich redraws the entire table even when only its clock has changed.
# Match complete progress rows only. A diagnostic containing a counter must
# always survive, including repeated warnings and text after the counter.
_RICH_ROW = re.compile(
    r"(?P<label>translate|(?!(?:warning|error|critical|exception|retrying)\b)[\w .&/+-]{1,120}\(\d+/\d+\))\s"
    r"[━─╸╺█▓▒░▉-▏=><.\-…\s]*?(?P<count>\d+/(?:\d+|…))"
    r"(?P<times>(?:\s+[0-9:…-]+){0,2})", re.I
)
_RICH_CURSOR = re.compile(r"\x1b\[(?:\?25[lh]|\d*[AK])")


class _EngineStream:
    """Process complete lines so a chunk boundary cannot split a secret or error."""
    LIMIT = 1024 * 1024

    def __init__(self, task_id, echo=True, *, compact=True):
        self.compact = compact
        self.counts = {}
        self.after_cr = False
        self.task_id = task_id
        self.echo = echo
        self.pending = bytearray()
        self.oversize = False
        self.fragments = ""
        task = task_manager.get_task(task_id) if task_id else None
        self.service = str((task or {}).get("service") or "").lower()

    def observe(self, text):
        if not self.task_id:
            return
        line = _clean_engine_line(text)
        if not line:
            return
        if self.service == "hybrid-free" and "[Hybrid Free]" in line:
            totals = re.search(r"\[Hybrid Free\] totals Bilibili=(\d{1,9}) Bing=(\d{1,9}) unresolved=(\d{1,9})(?: GLM=(\d{1,9}) HyMT=(\d{1,9}))?(?: repaired=(\d{1,9}))?", line)
            if totals:
                task = task_manager.get_task(self.task_id) or {}
                previous = task.get("hybridStats") or {}
                stats = dict(previous)
                for key, value in zip(("bilibili", "bing", "unresolved", "glm", "hymt", "repaired"), totals.groups()):
                    if value is not None:
                        stats[key] = stats.get(key, 0) + int(value)
                update = {"hybridStats": stats}
                if stats["unresolved"]:
                    warning = "Hybrid Free 有部分请求未取得有效译文，请检查文件中是否有段落保留原文。"
                    warnings = list(task.get("warnings") or [])
                    if warning not in warnings:
                        warnings.append(warning)
                    update["warnings"] = warnings
                task_manager.update_task(self.task_id, update)
                return
            event = re.search(r"\[Hybrid Free\] (Bilibili|unavailable) (.+)", line)
            if event:
                self.fragments = ""
                label, reason = event.groups()
                if label == "unavailable":
                    task_manager.update_task(self.task_id, {
                        "engineEvidence": "FREE_POOL_UNAVAILABLE", "hybridRoute": "unavailable",
                        "hybridReason": reason[:96]})
                else:
                    cause, _, fallback = reason.partition(" -> ")
                    route = {"Hy-MT3": "hymt-local", "GLM-4.7-Flash": "glm-flash", "Bilibili": "index-translate"}.get(fallback, "bing-edge" if fallback else "index-translate")
                    task_manager.update_task(self.task_id, {
                        "engineEvidence": None, "hybridRoute": route, "hybridReason": cause[:24]})
                return
        exit_code = worker_exit(line)
        if exit_code is not None:
            task_manager.update_task(self.task_id, {"workerExitCode": exit_code})
            if access_violation(exit_code):
                task_manager.update_task(self.task_id, {"engineEvidence": "ENGINE_ACCESS_VIOLATION"})
                return
        progress = MAIN_PROGRESS_RE.search(line)
        if progress:
            task = task_manager.get_task(self.task_id) or {}
            pct = int(progress[1]) * 100 // max(1, int(progress[2]))
            if pct > (task.get("progress") or 0):
                self.fragments = ""
                task_manager.update_task(self.task_id, {"engineEvidence": None, "retryNotice": None})
            return
        if line.startswith(("File ", "Traceback", "raise ")) or "translate file:" in line.lower():
            self.fragments = ""
            return
        self.fragments = (self.fragments + line)[-768:]
        compact = "".join(self.fragments.lower().split())
        retry = _RETRY_STATUS.search(compact)
        code = classify_error_message(line)["errorCode"]
        if code == "UNKNOWN_ERROR":
            if "ratelimiterror" in compact or "429clienterror" in compact or "rpmlimitexceeded" in compact:
                code = "API_RATE_LIMIT"
            elif re.search(r"[a-z*]{1,3}expected\d+operands?,got\d+\b", compact):
                code = "PDF_OPERATOR_INVALID"
            elif "translateprocessdidnotfinishintime" in compact:
                code = "ENGINE_STOP_TIMEOUT"
            elif "containsnoparagraph" in compact or "contentsnoparagraph" in compact:
                code = "PDF_NO_PARAGRAPHS"
            elif "insufficientbalance" in compact or "insufficient_quota" in compact:
                code = "API_QUOTA_EXCEEDED"
            elif "model_not_found" in compact:
                code = "API_MODEL_NOT_FOUND"
        label = FREE_SERVICES.get(self.service)
        if label and _HTTP_DENIED.search(compact):
            code = "FREE_FORBIDDEN"
        elif self.service == "opencode-go" and _HTTP_DENIED.search(compact):
            code = "API_GO_FORBIDDEN"
        elif label and code == "API_RATE_LIMIT":
            code = "FREE_RATE_LIMIT"
        if code == "UNKNOWN_ERROR":
            return
        self.fragments = ""
        if (retry or "retrying" in compact) and not code.startswith("FREE_"):
            return
        # A process stopped during teardown may report a secondary crash.
        # Do not let it replace the preceding rejection or parse failure.
        previous = (task_manager.get_task(self.task_id) or {}).get("engineEvidence")
        if previous and code in ("ENGINE_STOP_TIMEOUT", "ENGINE_SUBPROCESS_CRASHED"):
            return
        updates = {"engineEvidence": code, "retryNotice": None}
        if retry and label and code in ("FREE_FORBIDDEN", "FREE_RATE_LIMIT"):
            status = 429 if code == "FREE_RATE_LIMIT" else 403
            notice = f"{label} HTTP {status} · {retry[1]} s"
            updates.update(retryNotice=notice, message=f"{notice} 后自动重试，请勿重复提交。")
        task_manager.update_task(self.task_id, updates)

    def feed(self, chunk):
        for part in chunk.splitlines(keepends=True):
            if self.compact:
                # A CRLF pair may straddle two pipe reads.
                if self.after_cr and part == b"\n":
                    self.after_cr = False
                    continue
                self.after_cr = part.endswith(b"\r")
            if len(self.pending) + len(part) > self.LIMIT:
                self.oversize = True
            if not self.oversize:
                self.pending.extend(part)
            if part.endswith((b"\r", b"\n")):
                self.flush()

    def flush(self):
        if not self.pending and not self.oversize:
            return
        text = "[oversized engine line omitted]\n" if self.oversize else self.pending.decode("utf-8", errors="replace")
        self.pending.clear()
        self.oversize = False
        if not text.endswith(("\r", "\n")):
            text += "\n"
        clean = sanitize_log_text(text)
        row = None
        if self.compact:
            row = _RICH_ROW.fullmatch(clean.strip()) if len(clean) < 4096 else None
            if row:
                label, count, times = row.groups()
                # BabelDOC always uses 100 for its overall counter. Rich
                # truncates that denominator in narrow consoles (77/…).
                if label.lower() == "translate" and count.endswith("…"):
                    count = count[:-1] + "100"
                if self.counts.get(label) == count:
                    return
                if len(self.counts) >= 128 and label not in self.counts:
                    self.counts.clear()
                self.counts[label] = count
                text = clean = f"{label} {count}{times}\n"
            else:
                # Cursor-up and erase commands must not overwrite earlier logs.
                if not clean.strip() and (text.endswith("\r") or "\x1b" in text):
                    return
                text = _RICH_CURSOR.sub("", text).rstrip("\r\n") + "\n"
        _record_engine_text(text, self.task_id)
        self.observe(clean)
        _parse_progress(clean, self.task_id)
        # Preserve terminal colors and in-place updates. The parent's tee
        # mirrors stdout to server.log, so only silent mode needs a direct write.
        safe = redact_secrets(text)
        if self.echo and sys.stdout is not None:
            try:
                sys.stdout.write(safe.replace("\r\n", "\n"))
                sys.stdout.flush()
                return
            except (OSError, UnicodeError, ValueError):
                self.echo = False
        log_raw_text(safe)


def execute_with_progress(cmd, task_id, args, env_manager, extra_env=None):
    """Execute translation command and update task progress in real time."""
    with task_manager.bind_current_task(task_id):
        final_cmd = cmd
        final_env = os.environ.copy()
        final_env["PYTHONUNBUFFERED"] = "1"
        native = (sys.platform == "win32" and cmd[0] == "pdf2zh_next"
                  and getattr(sys.stdout, "isatty", lambda: False)())
        if not native:
            final_env["FORCE_COLOR"] = "1"
            final_env["FORCE_TERMINAL"] = "1"
            final_env.pop("NO_COLOR", None)
            final_env["TERM"] = "xterm-256color"

        cols, rows = _detect_terminal_size()
        child_cols, child_rows = _child_terminal_size(cols, rows)

        if args.enable_venv and env_manager:
            venv_cmd, venv_env = env_manager.get_command_and_env(cmd)
            final_cmd = venv_cmd
            final_env.update(venv_env)
            final_env = managed_python_env(final_env)
        if extra_env:
            final_env.update(extra_env)

        # Match the 4.1.8 window contract even on the native path. A stale
        # COLUMNS inherited from a launcher/venv can exceed the viewport.
        _apply_terminal_size_env(final_env, child_cols, child_rows)

        # DeepSeek V4 is special: the plugin stores the user's choice in generic
        # extraData, while pdf2zh_next 2.9+ exposes that choice as explicit CLI
        # flags. Validate the exact runtime that will be executed, then add those
        # flags before any translation/API request begins.
        delegated = (
            not args.enable_venv and cmd[0] == "pdf2zh_next"
            and final_env.get("ZOTERO_PDF2ZH_DELEGATED_NEXT") == "1"
        )
        if not delegated:
            # Preserve plain CLI wrappers where possible. DeepSeek must inspect
            # the same Python that will actually run the engine.
            if not args.enable_venv and cmd[0] == "pdf2zh_next" and (
                ("--deepseek" in cmd and "--config-file" in cmd)
                or not shutil.which(cmd[0], path=final_env.get("PATH"))
            ):
                python = external_next_python(cmd[0], final_env)
                final_cmd = [str(python), "-u", "-m", "pdf2zh_next.main", *cmd[1:]]
            final_cmd = prepare_deepseek_runtime_command(final_cmd, final_env)
            # Managed next jobs always use our local runner so a worker crash can
            # be detected even when the user disabled every optional policy.
            if args.enable_venv and cmd[0] == "pdf2zh_next":
                final_env["ZOTERO_NEXT_MANAGED"] = "1"
            final_cmd = prepare_table_runtime_command(final_cmd, native_console=native, env=final_env)
        logger.debug("[execute_with_progress] %s", redact_command(final_cmd))
        append_task_log(task_id, "[执行命令] " + redact_command(final_cmd))

        if task_id and task_manager.is_cancelled(task_id):
            raise TaskCancelledError("用户已取消此任务。")

        watch = task_id and cmd[0] == "pdf2zh_next" and not delegated
        if watch:
            task_manager.update_task(task_id, {"startupStage": "start"})
        if task_id and (task_manager.get_task(task_id) or {}).get("progress", 0) == 0:
            task_manager.report_stage(STAGES["start"], task_id=task_id)

        with monitor_startup(task_id, final_env, task_manager, append_task_log) if watch else nullcontext():
            if sys.platform != "win32":
                _execute_with_pty(final_cmd, final_env, task_id, child_cols, child_rows)
            else:
                execute_with_pipes(final_cmd, final_env, task_id, native_console=native and not delegated)

def _engine_message(curr, total):
    # Reserve 95-99 for layout, cropping, joining and finalization.
    return "正在生成译文文件..." if curr >= total else f"translate {curr}/{total}"


def _parse_progress(text, task_id):
    """Parse progress info from text and update task_manager."""
    if task_id is None:
        return

    clean = ANSI_ESCAPE.sub("", text)

    for marker in _REF_SKIP_MARKER_RE.finditer(clean):
        _report_reference_skip_status(task_id, marker)
    if _TABLE_SKIP_MARKER_RE.search(clean):
        text = "增强表格未生效：当前 BabelDOC 版本未验证，本次按原生表格翻译"
        task = task_manager.get_task(task_id) or {}
        warnings = [w for w in (task.get("warnings") or []) if w != text]
        warnings.append(text)
        task_manager.update_task(task_id, {
            "status": "running",
            "message": text,
            "warnings": warnings,
        })

    # 【新增调试日志】把每次 PTY 读取到的"大块头"文本极其原貌（包括 \r 和 \n）打出来
    # _debug_progress_log("MAC_PTY_READ", raw_chunk=repr(clean))

    task = task_manager.get_task(task_id) or {}
    previous = task.get("startupStage")
    if not task.get("progress") and not task.get("retryNotice"):
        stage = stage_for_line(clean, previous)
        if stage:
            if not previous or list(STAGES).index(stage) > list(STAGES).index(previous):
                task_manager.update_task(task_id, {"startupStage": stage})
                task_manager.report_stage(STAGES[stage], task_id=task_id)
            if not MAIN_PROGRESS_RE.search(clean):
                return

    # Main translation progress (preferred)
    match = MAIN_PROGRESS_RE.search(clean)
    if match:
        curr, total = int(match.group(1)), int(match.group(2))
        if total > 0:
            task = task_manager.get_task(task_id) or {}
            if not curr and (task.get("startupStage") or task.get("progress")):
                return
            pct = min(94, curr * 100 // total)
            task_manager.update_task(task_id, {
                "progress": pct,
                "status": "running",
                "message": task.get("message") if task.get("retryNotice") else _engine_message(curr, total),
            })
            # 【新增调试日志】记录 Main 正则抓到了什么
            # _debug_progress_log("MATCH_MAIN", curr=curr, total=total, pct=pct)
        return

    # Step status text (secondary)
    match = STEP_PROGRESS_RE.search(clean)
    if match:
        step_name = match.group(1).strip()
        task_manager.update_task(task_id, {
            "status": "running",
            "message": step_name,
        })
        # 【新增调试日志】
        # _debug_progress_log("MATCH_STEP", step=step_name)
        return

    # 🌟 3. 处理 pdf2zh 原生引擎的 tqdm 进度条
    tqdm_matches = PDF2ZH_TQDM_RE.findall(clean)
    if tqdm_matches:
        curr, total = int(tqdm_matches[-1][0]), int(tqdm_matches[-1][1])
        if total > 0:
            task_manager.update_task(task_id, {
                "progress": min(94, curr * 100 // total),
                "status": "running",
                "message": _engine_message(curr, total),
            })
            return

    # Legacy format
    match = LEGACY_PROGRESS_RE.search(clean)
    if match:
        curr, total = int(match.group(1)), int(match.group(2))
        if total > 0:
            pct = min(94, curr * 100 // total)
            task_manager.update_task(task_id, {
                "progress": pct,
                "status": "running",
            })
            # 【新增调试日志】记录 Legacy 正则是不是抓错了
            # _debug_progress_log("MATCH_LEGACY", curr=curr, total=total, pct=pct)
            return

    current_task = task_manager.get_task(task_id) or {}
    if current_task.get("progress", 0) == 0:
        if _ASSET_DOWNLOAD_RE.search(clean) and previous in (None, "start", "assets"):
            task_manager.report_stage(
                "正在下载首次翻译所需资源，耗时取决于网络。请保持 Server 窗口打开。",
                task_id=task_id,
            )
        elif _GLOSSARY_EXTRACT_RE.search(clean):
            task_manager.report_stage(
                "正在自动提取全文术语表...",
                task_id=task_id,
            )

# def _parse_progress(text, task_id):
#     """Parse progress info from text and update task_manager."""
#     if task_id is None:
#         return

#     clean = ANSI_ESCAPE.sub("", text)

#     # Main translation progress (preferred)
#     # 子步骤状态文本 (次要)
#     # 子步骤状态文本 (次要)
#     match = STEP_PROGRESS_RE.search(clean)
#     if match:
#         # 只提取当前正在做什么，比如 "Parse PDF and Create Intermediate Representation"
#         step_name = match.group(1).strip() 
        
#         # ⚠️ 绝对不要在这里计算和更新 progress！只更新 message！
#         task_manager.update_task(task_id, {
#             "status": "running",
#             "message": step_name,
#         })
#         return

#     # Step status text (secondary)
#     match = STEP_PROGRESS_RE.search(clean)
#     if match:
#         step_name = match.group(1).strip()
#         task_manager.update_task(task_id, {
#             "status": "running",
#             "message": step_name,
#         })
#         return

#     # Legacy format
#     match = LEGACY_PROGRESS_RE.search(clean)
#     if match:
#         curr, total = int(match.group(1)), int(match.group(2))
#         if total > 0:
#             pct = int((curr / total) * 100)
#             task_manager.update_task(task_id, {
#                 "progress": pct,
#                 "status": "running",
#             })


def _watch_local_model(env, stopper):
    """Stop a local-only engine even if the child is silent during layout.

    A task owns its marker directory. Never stop a Hybrid Free engine or
    treat an ordinary paragraph failure as a lost model. Once there are
    usable translations, let BabelDOC finish exporting the PDF.
    """
    memory = env.get("ZOTERO_HY_PRESSURE")
    stopped = env.get("ZOTERO_HY_STOPPED")
    if not memory or not stopped or env.get("ZOTERO_POOL_HY") == "1":
        return lambda: None
    done = threading.Event()
    translated = os.path.join(os.path.dirname(memory), "translated")

    def watch():
        while not done.is_set():
            if os.path.isfile(translated):
                return
            if os.path.isfile(memory) or os.path.isfile(stopped):
                if not done.is_set():
                    stopper()
                return
            done.wait(.15)

    thread = threading.Thread(target=watch, name="hymt-engine-guard", daemon=True)
    thread.start()

    def finish():
        done.set()
        thread.join()
    return finish


def _execute_with_pty(final_cmd, final_env, task_id, cols, rows):
    """macOS/Linux: run command in PTY and parse progress from stream."""
    import pty

    _begin_engine_run(task_id)
    master_fd, slave_fd = pty.openpty()

    try:
        import fcntl
        import termios
        import struct

        winsize = struct.pack("HHHH", int(rows), int(cols), 0, 0)
        fcntl.ioctl(master_fd, termios.TIOCSWINSZ, winsize)
    except Exception:
        pass

    process = None
    try:
        process = subprocess.Popen(
            final_cmd,
            stdout=slave_fd,
            stderr=slave_fd,
            env=final_env,
            bufsize=0,
            close_fds=True,
            start_new_session=True,
        )
    except BaseException:
        os.close(master_fd)
        raise
    finally:
        os.close(slave_fd)
    stream = _EngineStream(task_id, compact=not getattr(sys.stdout, "isatty", lambda: False)())
    stopper = lambda: _terminate_process(process)
    finish_watch = _watch_local_model(final_env, stopper)

    try:
        if task_id and not task_manager.set_stopper(task_id, stopper):
            raise TaskCancelledError("用户已取消此任务。")

        while True:
            readable, _, _ = select.select([master_fd], [], [], 0.1)
            if master_fd in readable:
                try:
                    data = os.read(master_fd, 4096)
                    if not data:
                        break
                    stream.feed(data)
                except OSError:
                    break

            if process.poll() is not None:
                try:
                    import fcntl as _fcntl

                    fl = _fcntl.fcntl(master_fd, _fcntl.F_GETFL)
                    _fcntl.fcntl(master_fd, _fcntl.F_SETFL, fl | os.O_NONBLOCK)
                    while True:
                        data = os.read(master_fd, 4096)
                        if not data:
                            break
                        stream.feed(data)
                except Exception:
                    pass
                break

        stream.flush()
        return_code = process.wait()
        _record_engine_exit(task_id, return_code)
        if task_id and task_manager.is_cancelled(task_id):
            raise TaskCancelledError("用户已取消此任务。")
        if return_code != 0:
            raise subprocess.CalledProcessError(
                return_code, final_cmd, stderr=last_child_output(task_id)
            )

    except Exception:
        if process.poll() is None:
            _terminate_process(process)
        try:
            process.wait(timeout=3.0)
        except Exception:
            if process.poll() is None:
                process.kill()
                process.wait()
        raise
    finally:
        finish_watch()
        if task_id:
            task_manager.clear_stopper(task_id, stopper)
        os.close(master_fd)


def execute_with_pipes(cmd, env, task_id, *, cwd=None, echo=True, creationflags=0, native_console=False):
    """Capture both channels of this child only, never the shared Windows console."""
    task_manager.check_cancelled(task_id)
    _begin_engine_run(task_id)
    child_env = {**env, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    if native_console:
        # Rich owns the real console. Only the diagnostic copy travels back.
        child_env["ZOTERO_NATIVE_CONSOLE"] = "1"
    else:
        child_env.pop("ZOTERO_NATIVE_CONSOLE", None)
    with subprocess.Popen(
        cmd, cwd=cwd, env=child_env, creationflags=creationflags,
        stdout=None if native_console else subprocess.PIPE,
        stderr=subprocess.PIPE if native_console else subprocess.STDOUT,
        start_new_session=sys.platform != "win32",
    ) as process:
        tree = PipeTree(process)
        stopper = tree.stop
        finish_watch = _watch_local_model(child_env, stopper)
        try:
            if task_id and not task_manager.set_stopper(task_id, stopper):
                raise TaskCancelledError("用户已取消此任务。")
            # Preserve CR progress updates, decode across pipe reads and drain
            # the final unterminated line before recording the exit status.
            stream = _EngineStream(task_id, echo=echo and not native_console)
            source = process.stderr if native_console else process.stdout
            while chunk := source.read1(4096):
                stream.feed(chunk)
            stream.flush()
            code = process.wait()
            _record_engine_exit(task_id, code)
        except BaseException:
            tree.stop()
            raise
        finally:
            finish_watch()
            tree.close()
            if task_id:
                task_manager.clear_stopper(task_id, stopper)
    task_manager.check_cancelled(task_id)
    if code:
        raise subprocess.CalledProcessError(code, cmd, stderr=last_child_output(task_id))


def run_delegated_next():
    """Prepare policies inside the separate Docker engine environment."""
    command = prepare_deepseek_runtime_command(["pdf2zh_next", *sys.argv[1:]], os.environ)
    command = prepare_table_runtime_command(command)
    os.execvp(command[0], command)


if __name__ == "__main__":
    run_delegated_next()
