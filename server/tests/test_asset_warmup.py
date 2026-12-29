import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from types import SimpleNamespace

from utils.asset_warmup import AssetWarmup, AssetWarmupError
from utils.execute import TaskCancelledError, get_task_log_lines
from utils.task_manager import task_manager


class AssetWarmupTests(unittest.TestCase):
    def test_success_cache_is_scoped_to_runtime_and_failed_checks_are_retryable(self):
        warmer = AssetWarmup()
        with patch('utils.asset_warmup._runtime_key', side_effect=['old', 'old', 'old', 'new', 'new', 'new']), \
                patch.object(warmer, '_run', side_effect=[None, AssetWarmupError('unavailable'), None]) as run:
            warmer.prepare(Path(sys.executable), {})
            warmer.prepare(Path(sys.executable), {})
            with self.assertRaises(AssetWarmupError):
                warmer.prepare(Path(sys.executable), {})
            warmer.prepare(Path(sys.executable), {})
        self.assertEqual(run.call_count, 3)

    def test_startup_and_translation_share_one_warmup(self):
        warmer = AssetWarmup()
        started, release = threading.Event(), threading.Event()
        with patch('utils.asset_warmup._runtime_key', return_value='same'), \
                patch.object(warmer, '_run', side_effect=lambda *a: (started.set(), release.wait(3))) as run:
            first = threading.Thread(target=warmer.prepare, args=(Path(sys.executable), {}))
            second = threading.Thread(target=warmer.prepare, args=(Path(sys.executable), {}))
            first.start()
            self.assertTrue(started.wait(2))
            second.start()
            release.set()
            first.join(3)
            second.join(3)
        self.assertFalse(first.is_alive())
        self.assertFalse(second.is_alive())
        self.assertEqual(run.call_count, 1)

    def test_real_child_failure_records_logs_and_uses_exact_runtime(self):
        warmer = AssetWarmup()
        real_popen = subprocess.Popen
        captured = []

        def launch(command, **kwargs):
            captured.append((command, kwargs))
            return real_popen([sys.executable, '-c', "print('resource download failed'); raise SystemExit(2)"], **kwargs)

        task = 'warmup-failure-test'
        task_manager.add_task(task, {'taskId': task, 'progress': 0})
        self.addCleanup(lambda: task_manager.active_tasks.pop(task, None))
        with patch('utils.asset_warmup.subprocess.Popen', side_effect=launch):
            with self.assertRaisesRegex(AssetWarmupError, 'resource download failed'):
                warmer.prepare(Path(sys.executable), os.environ.copy(), task_id=task)
        self.assertEqual(captured[0][0], [sys.executable, '-I', '-u', '-X', 'utf8', '-m', 'babeldoc.main', '--warmup'])
        self.assertIn('resource download failed', '\n'.join(get_task_log_lines(task)))
        self.assertIsNone(warmer._ready_key)

    def test_warmup_failure_reaches_server_diagnosis(self):
        import server
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        real_popen = subprocess.Popen
        for script, expected in [
            ("print('httpx.ConnectTimeout: download failed'); exit(1)", "ASSET_NETWORK_FAILED"),
            ("print(\"cannot import name 'Document' from 'pymupdf'\"); exit(1)", "PYMUPDF_IMPORT_FAILED"),
            ("print(\"ModuleNotFoundError: No module named 'openai.types.responses.response_computer_tool_call_output_screenshot_param'\"); exit(1)", "OPENAI_SDK_INCOMPLETE"),
            ("import time; time.sleep(10)", "ASSET_TIMEOUT"),
            ("print('httpx.ConnectTimeout'); print('OSError: [Errno 28] No space left on device'); exit(1)", "ASSET_DISK_FULL"),
            ("print('PermissionError: [WinError 5] Access denied'); exit(1)", "ASSET_PERMISSION_DENIED"),
            ("print('unknown warmup issue'); exit(1)", "ASSET_PREPARATION_FAILED"),
        ]:
            with self.subTest(script=script):
                warmer = AssetWarmup(timeout=0.35 if "sleep" in script else 5)
                def launch(command, **kwargs):
                    return real_popen([sys.executable, '-c', script], **kwargs)
                with patch("utils.asset_warmup.subprocess.Popen", side_effect=launch):
                    with self.assertRaises(AssetWarmupError) as failed:
                        warmer.prepare(Path(sys.executable), os.environ.copy())
                with patch.object(server, "logger"):
                    result = translator._exception_payload(failed.exception)
                self.assertEqual(result["errorCode"], expected)
                self.assertIsNone(warmer._ready_key)

    def test_document_import_failure_is_not_a_download_error(self):
        from utils.error_catalog import classify_error_blob
        warmer = AssetWarmup()
        real_popen = subprocess.Popen
        error = "ImportError: cannot import name 'Document' from 'pymupdf' (unknown location)"

        def launch(command, **kwargs):
            return real_popen([sys.executable, "-c", f"raise SystemExit({error!r})"], **kwargs)

        with patch("utils.asset_warmup.subprocess.Popen", side_effect=launch):
            with self.assertRaisesRegex(AssetWarmupError, "PyMuPDF") as failure:
                warmer.prepare(Path(sys.executable), os.environ.copy())
        message = str(failure.exception)
        self.assertNotIn("BabelDOC assets", message)
        self.assertEqual(classify_error_blob(message)["errorCode"], "PYMUPDF_IMPORT_FAILED")
        self.assertIsNone(warmer._ready_key)

    def test_close_terminates_active_resource_process(self):
        warmer = AssetWarmup()
        real_popen = subprocess.Popen
        launched = threading.Event()
        children, errors = [], []

        def launch(command, **kwargs):
            child = real_popen([sys.executable, '-c', 'import time; time.sleep(30)'], **kwargs)
            children.append(child)
            launched.set()
            return child

        def run():
            try:
                warmer.prepare(Path(sys.executable), os.environ.copy())
            except Exception as exc:
                errors.append(exc)

        with patch('utils.asset_warmup.subprocess.Popen', side_effect=launch):
            thread = threading.Thread(target=run)
            thread.start()
            self.assertTrue(launched.wait(3))
            warmer.close()
            thread.join(6)
        self.assertFalse(thread.is_alive())
        self.assertIsNotNone(children[0].poll())
        self.assertIsInstance(errors[0], TaskCancelledError)
        self.assertIsNone(warmer._ready_key)

    def test_waiting_cancelled_task_does_not_terminate_startup_warmup(self):
        warmer = AssetWarmup()
        warmer._lock.acquire()
        self.addCleanup(warmer._lock.release)
        with patch.object(task_manager, 'is_cancelled', return_value=True):
            with self.assertRaises(TaskCancelledError):
                warmer.prepare(Path(sys.executable), {}, task_id='cancelled')
        self.assertFalse(warmer._closed.is_set())


class ServerAssetWarmupTests(unittest.TestCase):
    def test_preparation_uses_the_managed_next_python_and_environment(self):
        import server
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        translator._args = SimpleNamespace(enable_venv=True)
        translator.env_manager = Mock()
        translator.env_manager.get_python_and_env.return_value = (Path('managed/python'), {'cache': 'same'})
        translator.asset_warmup = Mock()
        translator._check_next_runtime = Mock()
        translator.next_runtime = {"state": "checking"}
        translator._prepare_next_assets('task')
        translator.env_manager.get_python_and_env.assert_called_once_with('pdf2zh_next')
        translator.asset_warmup.prepare.assert_called_once_with(Path('managed/python'), {'cache': 'same'}, task_id='task')
        translator._args.enable_venv = False
        translator._prepare_next_assets('task')
        self.assertEqual(translator.asset_warmup.prepare.call_count, 1)

    def test_startup_resource_failure_keeps_server_available(self):
        import server
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        translator._prepare_next_assets = Mock(side_effect=AssetWarmupError('offline'))
        translator._warmup_default_engine()
        translator._prepare_next_assets.assert_called_once_with()
