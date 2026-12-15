"""Regression checks for per-task engine pipes on Windows and POSIX."""
import io
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from utils import execute
from utils.task_manager import TaskCancelledError, TaskManager


class EngineConsoleTests(unittest.TestCase):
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

    def test_panel_redraw_never_erases_diagnostics_or_logs_cursor_codes(self):
        from utils.log_tee import TeeStream
        from unittest.mock import Mock
        console, sink = io.StringIO(), Mock()
        with patch.object(execute.sys, "stdout", TeeStream(console, sink)), \
                patch.object(execute, "_windows_panel_available", return_value=True), \
                patch.object(execute, "_detect_terminal_size", return_value=(80, 24)), \
                patch.object(execute, "log_raw_text") as log:
            stream = execute._EngineStream(None)
            stream.feed(b"translate --- 77/100\rParse Page Layout (1/1) --- 8/8\r")
            stream.feed(b"translate --- 77/100\rWARNING: HTTP 429\r\ntranslate --- 78/100\r")
        before, after = console.getvalue().split("WARNING: HTTP 429")
        self.assertIn("\x1b[1A", before)
        self.assertNotIn("\x1b[2A", after)
        self.assertIn("78/100", after)
        self.assertEqual(log.call_count, 3)
        self.assertNotIn("\x1b", "".join(call.args[0] for call in log.call_args_list))
