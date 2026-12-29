"""Regression checks for per-task engine pipes on Windows and POSIX."""
import io
import re
import subprocess
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from utils import execute
from utils.table_runner import _ConsoleMirror
from utils.task_manager import TaskCancelledError, TaskManager
from utils.windows_console import NativeFrames


class EngineConsoleTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "requires a Windows console host")
    def test_windows_console_buffer_does_not_accumulate_the_first_two_rows(self):
        # A private console gives the engine a real stdout even under CI's
        # redirected test runner. Only inspect the synthetic test output.
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        probe = r"""
import ctypes, os, sys, traceback
from pathlib import Path
from utils.table_runner import _ConsoleMirror
from utils.windows_console import _Screen, native_frames
try:
    screen = _Screen()
    kernel = ctypes.WinDLL("kernel32")
    handle = ctypes.c_void_p(screen.handle)
    mode = ctypes.c_uint32()
    assert kernel.GetConsoleMode(handle, ctypes.byref(mode))
    assert kernel.SetConsoleMode(handle, mode.value | 4)
    mirror = _ConsoleMirror(sys.stdout, None)
    mirror.frames = native_frames()
    mirror.rich_console = type("Size", (), {})()
    up = "\x1b[1A\x1b[2K"
    mirror.write("WARNING: preserved\n")
    for i in range(60):
        rows = [f"translate {58+i//15}/100", "Parse PDF (1/1) 42/42",
                "DetectScannedFile (1/1) 42/42", f"Translate Paragraphs (1/1) {i}/709"]
        if i in (10, 23, 47):
            # Simulate losing two cursor-up operations in the host.
            sys.stdout.write("\n\n")
        mirror.write(("\r\x1b[2K" + up * 3 if i else "") + "\n".join(rows))
        sys.stdout.flush()
    observed = screen.rows(8)
    assert observed == ["WARNING: preserved", *rows], observed
except Exception:
    Path(sys.argv[1]).write_text(traceback.format_exc(), encoding="utf-8")
    sys.exit(1)
"""
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "failure.txt"
            result = subprocess.run(
                [sys.executable, "-u", "-c", probe, str(report)],
                cwd=Path(execute.__file__).parents[1], startupinfo=startup,
                creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=15,
            )
            self.assertEqual(result.returncode, 0, report.read_text("utf-8") if report.exists() else "")

    def test_cancel_releases_inherited_pipe_and_starts_next_task(self):
        manager = TaskManager()
        for name in ("first", "next"):
            manager.add_task(name, {"taskId": name, "progress": 0})

        def run(name, script):
            with manager.execution_slot(name):
                execute.execute_with_pipes([sys.executable, "-c", script], os.environ, name)

        with tempfile.TemporaryDirectory() as tmp, patch.object(execute, "task_manager", manager), \
                ThreadPoolExecutor(max_workers=2) as pool:
            ready = Path(tmp) / "ready"
            # A worker inherits stdout from the engine, as in pdf2zh_next.
            worker = f"import time,pathlib;pathlib.Path({str(ready)!r}).touch();time.sleep(8)"
            engine = f"import sys,subprocess;subprocess.run([sys.executable,'-c',{worker!r}])"
            first = pool.submit(run, "first", engine)
            deadline = time.monotonic() + 6
            while not ready.exists() and time.monotonic() < deadline:
                time.sleep(.02)
            self.assertTrue(ready.exists())
            self.assertTrue(manager.cancel_task("first"))
            second = pool.submit(run, "next", "print('translate 78/100')")
            second.result(timeout=4)
            with self.assertRaises(TaskCancelledError):
                first.result(timeout=1)
            self.assertEqual(manager.get_task("next")["progress"], 78)
            self.assertFalse(manager._running_ids)

    def test_cancelled_slot_cleanup_is_not_a_phantom_task(self):
        manager = TaskManager()
        for name in ("first", "next"):
            manager.add_task(name, {"taskId": name})
        with ThreadPoolExecutor(max_workers=1) as pool:
            with manager.execution_slot("first"):
                manager.cancel_task("first")
                def wait():
                    with manager.execution_slot("next"):
                        return True
                future = pool.submit(wait)
                deadline = time.monotonic() + 2
                while not manager.get_task("next").get("queuePosition") and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertIn("正在结束", manager.get_task("next")["message"])
                self.assertFalse(future.done())
            self.assertTrue(future.result(timeout=1))

    def test_native_display_and_diagnostic_copy_are_separate(self):
        # Capture the entire Server process so even an accidental second echo
        # or a change to Rich's original cursor sequences fails the comparison.
        runner = Path(execute.__file__).with_name("table_runner.py")
        raw = "\x1b[?25ltranslate ━━━ 77/100 0:00:24 0:00:08\r\x1b[2K\x1b[1A"
        child = (
            f"import runpy,sys;runpy.run_path({str(runner)!r},run_name='__mp_main__');"
            f"sys.stdout.write({raw!r});sys.stderr.write('WARNING: 中文 HTTP 429');sys.exit(7)"
        )
        server = f"""
import os,sys,subprocess
from utils import execute
execute.task_manager.add_task('probe', {{'taskId':'probe', 'progress':0}})
try:
    execute.execute_with_pipes([sys.executable, '-c', {child!r}], os.environ, 'probe', native_console=True)
except subprocess.CalledProcessError as exc:
    assert exc.returncode == 7 and '中文 HTTP 429' in exc.stderr, exc
else:
    raise AssertionError('missing engine failure')
assert execute.task_manager.get_task('probe')['progress'] == 77
"""
        result = subprocess.run(
            [sys.executable, "-c", server], cwd=runner.parents[1],
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        self.assertEqual(result.stdout.decode(), raw + "WARNING: 中文 HTTP 429")

    def test_windows_next_matches_418_visible_width_even_after_venv_overlay(self):
        from types import SimpleNamespace
        with patch.object(execute.sys, "platform", "win32"), \
                patch.object(execute.sys, "stdout", io.StringIO()) as out, \
                patch.object(out, "isatty", return_value=True), \
                patch.object(execute, "_windows_visible_console_size", return_value=(119, 38)), \
                patch.object(execute, "execute_with_pipes") as launch, \
                patch.dict(os.environ, {"NO_COLOR": "1", "COLUMNS": "122"}):
            execute.execute_with_progress(
                ["pdf2zh_next", "sample.pdf"], None, SimpleNamespace(enable_venv=True),
                SimpleNamespace(get_command_and_env=lambda cmd: (
                    [sys.executable, "-u", "-m", *cmd], {"COLUMNS": "240", "LINES": "99"}
                )),
            )
        cmd, env, _ = launch.call_args.args
        self.assertTrue(launch.call_args.kwargs["native_console"])
        self.assertEqual(Path(cmd[2]).name, "table_runner.py")
        self.assertEqual(cmd[3:], ["none", "sample.pdf"])
        self.assertEqual(env["NO_COLOR"], "1")
        self.assertEqual((env["COLUMNS"], env["LINES"]), ("118", "38"))

    def test_window_resize_updates_rich_without_altering_its_output(self):
        from types import SimpleNamespace
        terminal, diagnostic = io.StringIO(), io.StringIO()
        rich = SimpleNamespace(size=None)
        mirror = _ConsoleMirror(terminal, diagnostic)
        with patch.object(terminal, "fileno", return_value=1), \
                patch("os.get_terminal_size", side_effect=[(160, 40), (81, 25), OSError(), (38, 8)]), \
                patch("utils.windows_console.native_frames", return_value=None):
            mirror.follow_window(rich)
            self.assertEqual(rich.size, (159, 40))
            for expected in ((80, 25), (80, 25), (37, 8)):
                mirror.write("abc")
                self.assertEqual(rich.size, expected)
        self.assertEqual(terminal.getvalue(), "abc" * 3)
        self.assertEqual(terminal.getvalue(), diagnostic.getvalue())

    def test_worker_markers_cannot_append_to_native_progress(self):
        from utils.free_routes import _route_notice
        from utils.hook_report import emit_marker
        terminal, diagnostic = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, ZOTERO_NATIVE_CONSOLE="1"), \
                patch.object(sys, "__stderr__", diagnostic), \
                patch.object(sys, "stdout", terminal), self.assertLogs("utils.free_routes", "INFO") as logs:
            _route_notice("Bilibili ready")
            emit_marker("[ZOTERO:REF-SKIP] none")
        self.assertEqual(terminal.getvalue(), "")
        self.assertIn("Bilibili ready", logs.output[0])
        self.assertIn("[ZOTERO:REF-SKIP] none", diagnostic.getvalue())
        manager = TaskManager()
        manager.add_task("probe", {"taskId": "probe", "service": "hybrid-free"})
        with patch.object(execute, "task_manager", manager):
            stream = execute._EngineStream("probe", echo=False)
            stream.feed(("translate 58/100" + diagnostic.getvalue()).encode())
            stream.flush()
        self.assertEqual(manager.get_task("probe")["hybridRoute"], "index-translate")
        self.assertEqual(manager.get_task("probe")["progress"], 58)

    def test_native_rewind_only_matches_two_known_frames_and_preserves_logs(self):
        def rows(pct):
            return [f"translate ━━━ {pct}/100 0:01:30 0:07:23",
                    "Parse PDF and Create Intermediate Representation (1/1) ━━━ 42/42",
                    "DetectScannedFile (1/1) ━━━ 42/42",
                    f"Translate Paragraphs (1/1) ━╸  {pct}/709"]

        def frame(pct):
            return "\r\x1b[2K" + "\x1b[1A\x1b[2K" * 3 + "\n".join(rows(pct)).replace(
                "━━━", "\x1b[32m━━━\x1b[0m")

        for screen, expected in [
            (rows(58)[:2] + rows(59), 2),
            (rows(58)[:1] + rows(59), 1),
            (rows(59), 0),
            (rows(57)[:2] + rows(59), 0),
            (rows(58)[:2] + ["WARNING HTTP 429"] + rows(59), 0),
            (rows(58)[:2] + rows(59)[:-1] + ["unrelated log"], 0),
            ([], 0),
        ]:
            with self.subTest(screen=screen):
                guard = NativeFrames(lambda n: screen[-n:])
                self.assertEqual(guard.rewind(frame(58)), "")
                self.assertEqual(guard.rewind(frame(59)), "")
                fix = guard.rewind(frame(60))
                self.assertEqual(fix.count("\x1b[1A"), expected)
                self.assertEqual(guard.rewind("WARNING HTTP 429\n"), "")
                self.assertEqual(guard.rewind(frame(61)), "")

    def test_multi_frame_progress_is_stationary_on_immediate_wrap_console(self):
        try:
            from rich.console import Console
            from rich.progress import (BarColumn, MofNCompleteColumn, Progress,
                                       TextColumn, TimeElapsedColumn, TimeRemainingColumn)
        except ImportError:
            self.skipTest("Requires the Next engine's Rich runtime")

        # Rich uses logical line counts for cursor-up. Windows can advance
        # another physical row as soon as a write fills the rightmost cell.
        for width in (80, 119, 168):
            out, copy = io.StringIO(), io.StringIO()
            mirror = _ConsoleMirror(out, copy)
            console = Console(file=mirror, force_terminal=True, force_interactive=True,
                              legacy_windows=False, width=width, height=36,
                              _environ={"TERM": "xterm-256color"})
            with patch.object(out, "fileno", return_value=1), \
                    patch("os.get_terminal_size", return_value=(width, 36)), \
                    patch("utils.windows_console.native_frames", return_value=None):
                mirror.follow_window(console)
                with Progress(TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(),
                              TimeElapsedColumn(), TimeRemainingColumn(), console=console,
                              auto_refresh=False) as progress:
                    total = progress.add_task("translate", total=100)
                    progress.add_task("Parse PDF and Create Intermediate Representation (1/1)",
                                      total=42, completed=42)
                    progress.add_task("Translate Paragraphs (1/1)", total=709, completed=223)
                    for i in range(60):
                        progress.update(total, completed=58+i//15, refresh=True)
                    raw = out.getvalue()
            self.assertEqual(out.getvalue(), copy.getvalue())
            self.assertGreaterEqual(raw.count("translate "), 60)
            self.assertIn("42/42" if width > 80 else "42/", raw)
            self.assertNotIn("[###", raw)
            controls = re.findall(r"\x1b\[(\d*)A", raw)
            self.assertEqual(raw.count("\n") - sum(int(n or 1) for n in controls), 2)
            plain = re.sub(r"\x1b\[[?\d;]*[A-Za-z]", "", raw)
            self.assertLess(max(map(len, plain.splitlines())), width)
