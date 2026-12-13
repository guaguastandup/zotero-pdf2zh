import os
import codecs
import re
import select
import signal
import subprocess
import sys
import threading
from datetime import datetime

from utils.deepseek_thinking import prepare_deepseek_runtime_command
from utils.log_tee import log_raw_text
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

import collections
import threading as _threading

from utils.log_tee import sanitize_log_text

# 引擎输出的尾部行缓冲: 错误分类、无产物诊断与网页单任务日志抽屉的数据源。
# 采用有界 LRU OrderedDict 保留最近 60 个任务的尾部日志，既供运行中/结束后网页端随时查看，
# 又防止长期运行后内存随历史任务数无限增长。
_ENGINE_TAILS: "collections.OrderedDict[str, collections.deque]" = collections.OrderedDict()
_ENGINE_TAIL_LOCK = _threading.Lock()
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


def _record_engine_text(text, task_id=None):
    if not task_id:
        return
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    for line in raw.splitlines():
        cleaned = sanitize_log_text(redact_secrets(_clean_engine_line(line)))
        if not cleaned:
            continue
        with _ENGINE_TAIL_LOCK:
            tail = _ENGINE_TAILS.get(task_id)
            if tail is None:
                tail = collections.deque(maxlen=_TAIL_MAX_LINES)
                _ENGINE_TAILS[task_id] = tail
                while len(_ENGINE_TAILS) > _MAX_RETAINED_TASKS:
                    _ENGINE_TAILS.popitem(last=False)
            else:
                _ENGINE_TAILS.move_to_end(task_id)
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
            _record_engine_text(f"[{ts}] {ln}", task_id=task_id)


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
            _ENGINE_TAILS.popitem(last=False)


def engine_tail_for_error(max_lines: int = 5, task_id=None) -> str:
    """给用户看的引擎尾部: 只保留真正的错误行, 去掉进度条与转义码。"""
    with _ENGINE_TAIL_LOCK:
        items = list(_ENGINE_TAILS.get(task_id) or ())
    picked = []
    for raw in reversed(items):
        if len(picked) >= max_lines:
            break
        cleaned = _clean_engine_line(raw)
        if not cleaned:
            continue
        lower = cleaned.lower()
        is_progress = ("━" in cleaned or "█" in cleaned) and "error" not in lower
        if is_progress:
            continue
        if ("error" in lower or "traceback" in lower or
                "exception" in lower or "warning" in lower):
            picked.append(cleaned[:240])
    return "\n".join(reversed(picked))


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

WINDOWS_MONITOR_INTERVAL = 0.05
WINDOWS_CONSOLE_SCAN_ROWS = 220
# Floor only. Never report a fake wide terminal (e.g. 200): rich/tqdm will
# draw a line that wraps on the real console, and in-place updates turn into
# duplicated progress spam. Web progress parsing still works because the
# `translate x/y` token stays on one logical line when COLUMNS matches reality.

# DEBUG_PROGRESS_LOG_PATH = os.path.join(
#     os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
#     "_debug_progress.log",
# )
# _DEBUG_PROGRESS_LOG_LOCK = threading.Lock()


# def _debug_progress_log(stage, **fields):
#     try:
#         ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
#         parts = []
#         for key in sorted(fields.keys()):
#             value = str(fields[key]).replace("\r", "\\r").replace("\n", "\\n")
#             if len(value) > 260:
#                 value = value[:260] + "..."
#             parts.append(f"{key}={value}")
#         line = f"[{ts}] [{stage}] " + " ".join(parts)
#         with _DEBUG_PROGRESS_LOG_LOCK:
#             with open(DEBUG_PROGRESS_LOG_PATH, "a", encoding="utf-8", errors="replace") as fp:
#                 fp.write(line + "\n")
#     except Exception:
#         pass


def _windows_visible_console_size():
    """Visible window size, not the (often much wider) screen buffer."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class COORD(ctypes.Structure):
            _fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]

        class SMALL_RECT(ctypes.Structure):
            _fields_ = [
                ("Left", wintypes.SHORT),
                ("Top", wintypes.SHORT),
                ("Right", wintypes.SHORT),
                ("Bottom", wintypes.SHORT),
            ]

        class CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):
            _fields_ = [
                ("dwSize", COORD),
                ("dwCursorPosition", COORD),
                ("wAttributes", wintypes.WORD),
                ("srWindow", SMALL_RECT),
                ("dwMaximumWindowSize", COORD),
            ]

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        if handle in (None, 0, ctypes.c_void_p(-1).value):
            return None
        csbi = CONSOLE_SCREEN_BUFFER_INFO()
        if not kernel32.GetConsoleScreenBufferInfo(handle, ctypes.byref(csbi)):
            return None
        win = csbi.srWindow
        width = int(win.Right - win.Left + 1)
        height = int(win.Bottom - win.Top + 1)
        if width > 0 and height > 0:
            return width, height
    except Exception:
        return None
    return None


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
    return max(40, int(cols)), max(10, int(rows))


def _apply_terminal_size_env(env, cols, rows):
    env["COLUMNS"] = str(cols)
    env["LINES"] = str(rows)


def _child_terminal_size(cols, rows):
    # POSIX terminals wrap when a line uses every column. rich then emits
    # another update with \r, which only returns to the wrapped line, so
    # `translate` appears to reprint. Draw one column narrower than the
    # parent tty so in-place updates stay on one row.
    return max(40, int(cols) - 1), max(10, int(rows))


def _decode_pty_utf8(data, leftover):
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    text = decoder.decode(leftover + data, final=False)
    return text, decoder.getstate()[0]


def _write_pty_chunk(data, leftover, task_id):
    try:
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
    except Exception:
        text, leftover = _decode_pty_utf8(data, leftover)
        sys.stdout.write(text)
        sys.stdout.flush()
        _parse_progress(text, task_id)
        _record_engine_text(text, task_id)
        return leftover
    text, leftover = _decode_pty_utf8(data, leftover)
    log_raw_text(text)
    _parse_progress(text, task_id)
    _record_engine_text(text, task_id)
    return leftover


def execute_with_progress(cmd, task_id, args, env_manager, extra_env=None):
    """Execute translation command and update task progress in real time."""
    with task_manager.bind_current_task(task_id):
        final_cmd = cmd
        final_env = os.environ.copy()
        final_env["PYTHONUNBUFFERED"] = "1"
        final_env["FORCE_COLOR"] = "1"
        final_env["FORCE_TERMINAL"] = "1"
        final_env.pop("NO_COLOR", None)
        final_env["TERM"] = "xterm-256color"

        cols, rows = _detect_terminal_size()
        child_cols, child_rows = _child_terminal_size(cols, rows)
        _apply_terminal_size_env(final_env, child_cols, child_rows)

        if args.enable_venv and env_manager:
            venv_cmd, venv_env = env_manager.get_command_and_env(cmd)
            final_cmd = venv_cmd
            final_env.update(venv_env)
            final_env = managed_python_env(final_env)
            # venv env is copied from os.environ and would undo COLUMNS/LINES.
            _apply_terminal_size_env(final_env, child_cols, child_rows)

        if extra_env:
            final_env.update(extra_env)

        # DeepSeek V4 is special: the plugin stores the user's choice in generic
        # extraData, while pdf2zh_next 2.9+ exposes that choice as explicit CLI
        # flags. Validate the exact runtime that will be executed, then add those
        # flags before any translation/API request begins.
        delegated = (
            not args.enable_venv and cmd[0] == "pdf2zh_next"
            and final_env.get("ZOTERO_PDF2ZH_DELEGATED_NEXT") == "1"
        )
        if not delegated:
            final_cmd = prepare_deepseek_runtime_command(final_cmd, final_env)
            final_cmd = prepare_table_runtime_command(final_cmd)
        logger.info("🚀 [execute_with_progress] %s", redact_command(final_cmd))
        append_task_log(task_id, "[执行命令] " + redact_command(final_cmd))

        if task_id and task_manager.is_cancelled(task_id):
            raise TaskCancelledError("用户已取消此任务。")

        if task_id and (task_manager.get_task(task_id) or {}).get("progress", 0) == 0:
            task_manager.report_stage("翻译引擎已启动，正在解析 PDF 版面...", task_id=task_id)

        print(f"[execute_with_progress] {redact_command(final_cmd)}\n")

        if sys.platform != "win32":
            _execute_with_pty(final_cmd, final_env, task_id, child_cols, child_rows)
        else:
            _execute_with_inherit(final_cmd, final_env, task_id, cols)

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

    # 以下完全恢复成你的原始代码！
    # Main translation progress (preferred)
    match = MAIN_PROGRESS_RE.search(clean)
    if match:
        curr, total = int(match.group(1)), int(match.group(2))
        if total > 0:
            pct = min(94, int((curr / total) * 100))
            task_manager.update_task(task_id, {
                "progress": pct,
                "status": "running",
                "message": _engine_message(curr, total),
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
                "progress": min(94, int((curr / total) * 100)),
                "status": "running",
                "message": _engine_message(curr, total),
            })
            return

    # Legacy format
    match = LEGACY_PROGRESS_RE.search(clean)
    if match:
        curr, total = int(match.group(1)), int(match.group(2))
        if total > 0:
            pct = min(94, int((curr / total) * 100))
            task_manager.update_task(task_id, {
                "progress": pct,
                "status": "running",
            })
            # 【新增调试日志】记录 Legacy 正则是不是抓错了
            # _debug_progress_log("MATCH_LEGACY", curr=curr, total=total, pct=pct)
            return

    current_task = task_manager.get_task(task_id) or {}
    if current_task.get("progress", 0) == 0:
        if _ASSET_DOWNLOAD_RE.search(clean):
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


def _execute_with_pty(final_cmd, final_env, task_id, cols, rows):
    """macOS/Linux: run command in PTY and parse progress from stream."""
    import pty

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
    leftover = b""
    stopper = lambda: _terminate_process(process)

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
                    leftover = _write_pty_chunk(data, leftover, task_id)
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
                        leftover = _write_pty_chunk(data, leftover, task_id)
                except Exception:
                    pass
                break

        return_code = process.wait()
        append_task_log(task_id, f"[引擎退出] exitCode={return_code}")
        if task_id and task_manager.is_cancelled(task_id):
            raise TaskCancelledError("用户已取消此任务。")
        if return_code != 0:
            raise subprocess.CalledProcessError(
                return_code, final_cmd, stderr=recent_engine_output(task_id=task_id)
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
        if task_id:
            task_manager.clear_stopper(task_id, stopper)
        os.close(master_fd)


def _monitor_windows_console_translate_progress(task_id, stop_event):
    """
    Windows-only monitor:
    Read console buffer and parse only "translate ... x/y".
    This keeps native progress bars untouched while enabling SSE updates.
    """
    if task_id is None:
        return

    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        # _debug_progress_log("MONITOR_IMPORT_ERROR", task_id=task_id)
        return

    STD_OUTPUT_HANDLE = -11
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class COORD(ctypes.Structure):
        _fields_ = [
            ("X", wintypes.SHORT),
            ("Y", wintypes.SHORT),
        ]

    class SMALL_RECT(ctypes.Structure):
        _fields_ = [
            ("Left", wintypes.SHORT),
            ("Top", wintypes.SHORT),
            ("Right", wintypes.SHORT),
            ("Bottom", wintypes.SHORT),
        ]

    class CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):
        _fields_ = [
            ("dwSize", COORD),
            ("dwCursorPosition", COORD),
            ("wAttributes", wintypes.WORD),
            ("srWindow", SMALL_RECT),
            ("dwMaximumWindowSize", COORD),
        ]

    try:
        kernel32 = ctypes.windll.kernel32

        get_std_handle = kernel32.GetStdHandle
        get_std_handle.argtypes = [wintypes.DWORD]
        get_std_handle.restype = wintypes.HANDLE

        get_csbi = kernel32.GetConsoleScreenBufferInfo
        get_csbi.restype = wintypes.BOOL

        read_console = kernel32.ReadConsoleOutputCharacterW
        read_console.argtypes = [
            wintypes.HANDLE,
            wintypes.LPWSTR,
            wintypes.DWORD,
            COORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        read_console.restype = wintypes.BOOL
    except Exception as e:
        # _debug_progress_log("MONITOR_WINAPI_ERROR", task_id=task_id, error=str(e))
        return

    handle = get_std_handle(STD_OUTPUT_HANDLE)
    if handle in (None, 0, INVALID_HANDLE_VALUE):
        # _debug_progress_log("MONITOR_HANDLE_INVALID", task_id=task_id)
        return

    # _debug_progress_log("MONITOR_STARTED", task_id=task_id)

    locked_total = None
    last_curr = None
    last_row = None
    last_step = None
    idle_ticks = 0
    last_error = ""

    while not stop_event.is_set():
        try:
            csbi = CONSOLE_SCREEN_BUFFER_INFO()
            if not get_csbi(handle, ctypes.byref(csbi)):
                logger.warning("⚠️ 无法读取 Windows 控制台缓冲区（stdout 可能已重定向）；控制台进度监视已停止，翻译进程继续运行。")
                break

            width = max(int(csbi.dwSize.X), 1)
            buffer_rows = max(int(csbi.dwSize.Y), 1)
            cursor_y = int(csbi.dwCursorPosition.Y)

            start_row = max(0, cursor_y - WINDOWS_CONSOLE_SCAN_ROWS)
            end_row = min(buffer_rows - 1, cursor_y + 2)
            if end_row < start_row:
                start_row, end_row = 0, min(buffer_rows - 1, WINDOWS_CONSOLE_SCAN_ROWS)

            pair_candidates = []
            latest_step = None
            latest_step_row = -1
            translate_line_sample = None

            for row in range(start_row, end_row + 1):
                buf = ctypes.create_unicode_buffer(width)
                chars_read = wintypes.DWORD(0)
                ok = read_console(
                    handle,
                    buf,
                    width,
                    COORD(0, row),
                    ctypes.byref(chars_read),
                )
                if not ok or chars_read.value <= 0:
                    continue

                line = buf.value[: chars_read.value].strip()
                if not line:
                    continue

                if translate_line_sample is None and "translate" in line.lower():
                    translate_line_sample = line[:220]

                step_m = STEP_PROGRESS_RE.search(line)
                if step_m and row >= latest_step_row:
                    latest_step = step_m.group(1).strip()
                    latest_step_row = row
                elif locked_total is None and row >= latest_step_row:
                    if _ASSET_DOWNLOAD_RE.search(line):
                        latest_step = "正在下载首次翻译所需资源，耗时取决于网络。请保持 Server 窗口打开。"
                        latest_step_row = row
                    elif _GLOSSARY_EXTRACT_RE.search(line):
                        latest_step = "正在自动提取全文术语表..."
                        latest_step_row = row

                m = MAIN_PROGRESS_RE.search(line)
                if not m:
                    continue

                curr, total = int(m.group(1)), int(m.group(2))
                if total <= 0:
                    continue
                if locked_total is not None and total != locked_total:
                    continue

                pair_candidates.append((row, curr, total))

            if pair_candidates:
                idle_ticks = 0
                if locked_total is None:
                    max_total = max(c[2] for c in pair_candidates)
                    pair_candidates = [c for c in pair_candidates if c[2] == max_total]
                    pair_candidates.sort(key=lambda c: (abs(c[0] - cursor_y), -c[0], -c[1]))
                    row, curr, total = pair_candidates[0]
                    locked_total = total
                    # _debug_progress_log("LOCK_TOTAL", task_id=task_id, row=row, total=total)
                else:
                    def _rank(candidate):
                        row = candidate[0]
                        dist_prev = abs(row - last_row) if last_row is not None else abs(row - cursor_y)
                        dist_cursor = abs(row - cursor_y)
                        return (dist_prev, dist_cursor, -row)

                    pair_candidates.sort(key=_rank)
                    row, curr, total = pair_candidates[0]

                if last_curr is None or curr >= last_curr:
                    last_row = row
                    if last_curr is None or curr != last_curr:
                        last_curr = curr
                        # Keep 100% for final completion update only.
                        pct = min(94, int((curr / total) * 100))
                        progress_msg = _engine_message(curr, total)
                        task_manager.update_task(task_id, {
                            "progress": pct,
                            "status": "running",
                            "message": progress_msg,
                        })
                        append_task_log(task_id, f"{progress_msg} ({pct}%)")
                        log_raw_text(f"[win-console {task_id[:8]}] {progress_msg} ({pct}%)\n")
            else:
                idle_ticks += 1

            if latest_step and latest_step != last_step:
                last_step = latest_step
                task_manager.update_task(task_id, {
                    "status": "running",
                    "message": latest_step,
                })
                append_task_log(task_id, latest_step)
                log_raw_text(f"[win-console {task_id[:8]}] {latest_step}\n")
                # _debug_progress_log("PARSE_STEP", task_id=task_id, step=latest_step)
        except Exception as e:
            err_text = str(e)
            if err_text != last_error:
                last_error = err_text
                # _debug_progress_log("MONITOR_ERROR", task_id=task_id, error=err_text)

        stop_event.wait(WINDOWS_MONITOR_INTERVAL)


def _guard_windows_console_min_width(stop_event, min_cols):
    """
    Restore the window width we started with if the user shrinks it mid-run.
    Do not force a fake 160-column window: that only widens the buffer and
    makes rich wrap even harder on the visible area.
    """
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return

    STD_OUTPUT_HANDLE = -11
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class COORD(ctypes.Structure):
        _fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]

    class SMALL_RECT(ctypes.Structure):
        _fields_ = [
            ("Left", wintypes.SHORT),
            ("Top", wintypes.SHORT),
            ("Right", wintypes.SHORT),
            ("Bottom", wintypes.SHORT),
        ]

    class CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):
        _fields_ = [
            ("dwSize", COORD),
            ("dwCursorPosition", COORD),
            ("wAttributes", wintypes.WORD),
            ("srWindow", SMALL_RECT),
            ("dwMaximumWindowSize", COORD),
        ]

    try:
        kernel32 = ctypes.windll.kernel32

        get_std_handle = kernel32.GetStdHandle
        get_std_handle.argtypes = [wintypes.DWORD]
        get_std_handle.restype = wintypes.HANDLE

        get_csbi = kernel32.GetConsoleScreenBufferInfo
        get_csbi.restype = wintypes.BOOL

        set_buffer_size = kernel32.SetConsoleScreenBufferSize
        set_buffer_size.argtypes = [wintypes.HANDLE, COORD]
        set_buffer_size.restype = wintypes.BOOL

        set_window_info = kernel32.SetConsoleWindowInfo
        set_window_info.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(SMALL_RECT)]
        set_window_info.restype = wintypes.BOOL
    except Exception:
        return

    handle = get_std_handle(STD_OUTPUT_HANDLE)
    if handle in (None, 0, INVALID_HANDLE_VALUE):
        return

    while not stop_event.is_set():
        try:
            csbi = CONSOLE_SCREEN_BUFFER_INFO()
            if not get_csbi(handle, ctypes.byref(csbi)):
                break

            win = csbi.srWindow
            width = int(win.Right - win.Left + 1)
            height = int(win.Bottom - win.Top + 1)

            if width < min_cols:
                max_w = max(int(csbi.dwMaximumWindowSize.X) or min_cols, 1)
                target_width = min(int(min_cols), max_w)
                if width >= target_width:
                    stop_event.wait(0.08)
                    continue
                target_height = max(int(csbi.dwSize.Y), height)
                target_buffer_width = max(int(csbi.dwSize.X), target_width)

                set_buffer_size(handle, COORD(target_buffer_width, target_height))

                new_top = max(0, min(int(win.Top), target_height - height))
                new_rect = SMALL_RECT(
                    0,
                    new_top,
                    target_width - 1,
                    new_top + height - 1,
                )
                set_window_info(handle, True, ctypes.byref(new_rect))
        except Exception:
            pass

        stop_event.wait(0.08)


def _execute_with_inherit(final_cmd, final_env, task_id, cols):
    """
    Windows: inherit stdout/stderr so terminal keeps native multi-progress UI.
    Progress parsing is done by a side monitor reading console buffer.
    """
    # stdout 保持直通以保留原生进度条; stderr 捕获后原样转发终端,
    # 同时留一份尾部用于错误解读(引擎报错都走 stderr)。
    process = subprocess.Popen(
        final_cmd,
        stdout=None,
        stderr=subprocess.PIPE,
        env=final_env,
        bufsize=0,
        text=False,
    )
    stopper = lambda: _terminate_process(process)

    def _drain_stderr():
        try:
            for raw in iter(process.stderr.readline, b''):
                line = raw.decode('utf-8', errors='replace')
                sys.stderr.write(line)
                sys.stderr.flush()
                _record_engine_text(line, task_id)
        except Exception:
            pass

    stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
    stderr_thread.start()

    # _debug_progress_log("EXECUTE_START", task_id=task_id, cmd=" ".join(final_cmd))

    stop_event = threading.Event()
    monitor_thread = threading.Thread(
        target=_monitor_windows_console_translate_progress,
        args=(task_id, stop_event),
        daemon=True,
    )
    monitor_thread.start()

    width_guard_thread = threading.Thread(
        target=_guard_windows_console_min_width,
        args=(stop_event, cols),
        daemon=True,
    )
    width_guard_thread.start()

    return_code = None
    try:
        if task_id and not task_manager.set_stopper(task_id, stopper):
            raise TaskCancelledError("用户已取消此任务。")
        return_code = process.wait()
        append_task_log(task_id, f"[引擎退出] exitCode={return_code}")
    finally:
        if task_id:
            task_manager.clear_stopper(task_id, stopper)
        stop_event.set()
        monitor_thread.join(timeout=1.5)
        width_guard_thread.join(timeout=1.0)
        stderr_thread.join(timeout=2.0)

    # _debug_progress_log("EXECUTE_END", task_id=task_id, return_code=return_code)

    if task_id and task_manager.is_cancelled(task_id):
        raise TaskCancelledError("用户已取消此任务。")
    if return_code != 0:
        raise subprocess.CalledProcessError(
            return_code, final_cmd, stderr=recent_engine_output(task_id=task_id)
        )


def run_delegated_next():
    """Prepare policies inside the separate Docker engine environment."""
    command = prepare_deepseek_runtime_command(["pdf2zh_next", *sys.argv[1:]], os.environ)
    command = prepare_table_runtime_command(command)
    os.execvp(command[0], command)


if __name__ == "__main__":
    run_delegated_next()
