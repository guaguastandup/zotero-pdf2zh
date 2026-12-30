import io
import logging
import os
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout, contextmanager
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from utils.logging_setup import (
    console_text,
    get_logger,
    redact_command,
    redact_secrets,
    request_log_context,
    rotate_log_file_if_needed,
    setup_logging,
    task_log_context,
)


class LoggingSetupTests(unittest.TestCase):
    def test_console_uses_message_locale_and_english_fallback(self):
        with patch.dict(os.environ, {"LANG": "zh_CN.UTF-8", "LC_MESSAGES": "fr_FR", "LC_ALL": ""}):
            self.assertEqual(console_text("就绪", "Ready"), "Ready")
            os.environ["LC_ALL"] = "zh_TW.UTF-8"
            self.assertEqual(console_text("就绪", "Ready"), "就绪")
        with patch.dict(os.environ, {}, clear=True), patch("locale.getlocale", return_value=("Chinese_China", "936")):
            self.assertEqual(console_text("就绪", "Ready"), "就绪")

    @contextmanager
    def close_test_handlers(self):
        try:
            yield
        finally:
            # Windows cannot remove the temporary directory while its log is open.
            logger = logging.getLogger("zotero_pdf2zh")
            for handler in list(logger.handlers):
                logger.removeHandler(handler)
                handler.close()

    def test_redact_secrets_scrubs_keys_tokens_and_urls(self):
        raw = (
            "api_key=sk-1234567890abcdef123456 "  # gitleaks:allow
            "TENCENTCLOUD_SECRET_ID=AKIDsecret123456 "  # gitleaks:allow
            "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload "  # gitleaks:allow
            "url=https://user:superpass@api.example.com/v1?api_key=mysecret&model=deepseek"  # gitleaks:allow
        )
        redacted = redact_secrets(raw)
        self.assertNotIn("sk-1234567890abcdef123456", redacted)
        self.assertNotIn("AKIDsecret123456", redacted)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9.payload", redacted)
        self.assertNotIn("superpass", redacted)
        self.assertNotIn("mysecret", redacted)
        self.assertIn("model=deepseek", redacted)

    def test_log_tee_redacts_split_writes_and_quoted_values(self):
        from utils.log_tee import _RotatingLogSink

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "server.log"
            sink = _RotatingLogSink(str(path))
            for chunk in (
                'Authorization: Bea', 'rer private-value\r', '\n',
                '{"apiKey":"private-value", "localToken": "private value", "model":"demo"}\n',
                'OPENAI_API_KEY=', 'private-value\n',
                'proxy=https://user:private-value@example.com/test?token=private-value\n',
                'progress 25%\rprogress 50%\n',
            ):
                sink.write_text(chunk)
            content = path.read_text(encoding="utf-8")
            self.assertNotIn("private", content)
            self.assertIn("Authorization:", content)
            self.assertIn('"model":"demo"', content)
            self.assertNotIn("25%", content)
            self.assertIn("50%", content)

    def test_windows_command_quotes_paths_after_redaction(self):
        from unittest.mock import patch
        path = r"D:\Test Folder\中文 文献.pdf"
        args = ["python", path, "--api-key", "hidden value"]
        with patch("sys.platform", "win32"):
            self.assertEqual(redact_command(args), f'python "{path}" --api-key ***')
        self.assertEqual(args[1], path)

    def test_redact_command_handles_both_flag_styles(self):
        cmd = [
            "pdf2zh_next",
            "--openai-api-key",
            "sk-secret-value-999999999",  # gitleaks:allow
            "--deepseek-token=tok_abcdef123456",  # gitleaks:allow
            "--lang-out",
            "zh",
        ]
        safe = redact_command(cmd)
        self.assertNotIn("sk-secret-value-999999999", safe)
        self.assertNotIn("tok_abcdef123456", safe)
        self.assertIn("--openai-api-key ***", safe)
        self.assertIn("--deepseek-token=***", safe)
        self.assertIn("--lang-out zh", safe)

    def test_setup_logging_writes_console_and_rotating_file_with_context(self):
        with tempfile.TemporaryDirectory() as tmp, self.close_test_handlers():
            log_path = setup_logging(log_dir=tmp, level="DEBUG")
            self.assertIsNotNone(log_path)
            self.assertEqual(log_path, Path(tmp) / "server.log")

            logger = get_logger("test_case")
            buf = io.StringIO()
            with redirect_stdout(buf):
                with request_log_context("req123456789"):
                    with task_log_context("abcd1234-5678-9999"):
                        logger.info("hello api_key=sk-1234567890abcdef123456")  # gitleaks:allow

            console_out = buf.getvalue()
            self.assertIn("[task:abcd1234]", console_out)
            self.assertNotIn("sk-1234567890abcdef123456", console_out)

            file_out = log_path.read_text(encoding="utf-8")
            self.assertIn("[req=req12345 task=abcd1234]", file_out)
            self.assertNotIn("sk-1234567890abcdef123456", file_out)

            # Re-calling setup_logging should not duplicate handlers
            setup_logging(log_dir=tmp, level="INFO")
            root = logging.getLogger("zotero_pdf2zh")
            self.assertEqual(len(root.handlers), 2)

    def test_omni_console_progress_preserves_diagnostics(self):
        from omni_local import ForwardLog, _PassageProgress

        job = "6a048e4d" * 5
        with self.close_test_handlers(), redirect_stdout(io.StringIO()) as terminal:
            terminal.isatty = lambda: True
            setup_logging(enable_file=False)
            engine = logging.Logger("test.omni")
            detail = io.StringIO()
            engine.addHandler(logging.StreamHandler(detail))
            engine.addHandler(ForwardLog())
            progress = _PassageProgress(engine, job)
            with patch.dict(os.environ, COLUMNS="64"):
                for n in range(1, 146):
                    engine.info("task=%s passage=%d HTTP 200 · received=73 chars", job, n)
                    progress(n, 145, "OmniPaper")
                    if n == 70:
                        engine.warning("task=%s passage=71 reason=http http=429", job)
                engine.info("task=%s typesetting 145 passages", job)
            out = terminal.getvalue()
            self.assertEqual(detail.getvalue().count("HTTP 200"), 145)
            self.assertNotIn("HTTP 200", out)
            self.assertNotIn(job, out)
            self.assertIn("OmniPaper [6a048e4d]", out)
            self.assertIn("100%  145/145", out)
            self.assertIn("http=429", out)
            self.assertIn("typesetting", out)
            self.assertGreaterEqual(out.count("\r"), 5)
            self.assertEqual(out.count("\n"), 4)
            self.assertTrue(all(len(line) < 64 for line in out.splitlines() if line.startswith("OmniPaper")))

    def test_omni_waiting_before_first_passage_without_polling(self):
        from omni_local import _PassageProgress
        from unittest.mock import Mock
        import threading

        reported = threading.Event()
        engine, logger = Mock(), Mock()
        engine.status.return_value = dict(running=True, state="running", done=0,
                                          total=211, pending=[1])
        logger.info.side_effect = lambda *args: reported.set()
        with _PassageProgress(logger, "a"*40).watch(engine, interval=0.01):
            self.assertTrue(reported.wait(2))
        self.assertEqual(logger.info.call_args.args[2:], ("正在翻译", 0, 211, 1))

    def test_omni_redirected_progress_is_sparse_and_debug_opt_in(self):
        from omni_local import ForwardLog, _PassageProgress

        with self.close_test_handlers(), redirect_stdout(io.StringIO()) as output:
            setup_logging(enable_file=False)
            engine = logging.Logger("test.omni")
            engine.addHandler(ForwardLog())
            progress = _PassageProgress(engine, "a" * 40)
            for n in range(1, 1001):
                progress(n, 1000, "OmniPaper")
            self.assertEqual(output.getvalue().count("progress="), 5)
            self.assertIn("progress=1000/1000", output.getvalue())
            self.assertNotIn("\r", output.getvalue())
            setup_logging(enable_file=False, level="DEBUG")
            engine.info("task=%s passage=50 HTTP 200 · received=38 chars", "a" * 40)
            self.assertIn("passage=50 HTTP 200", output.getvalue())

    def test_context_isolation_across_threads(self):
        with tempfile.TemporaryDirectory() as tmp, self.close_test_handlers():
            log_path = setup_logging(log_dir=tmp, level="INFO")
            logger = get_logger("threads")

            def worker(tid):
                with task_log_context(tid):
                    logger.info("running %s", tid)

            t1 = threading.Thread(target=worker, args=("1111aaaa-0000",))
            t2 = threading.Thread(target=worker, args=("2222bbbb-0000",))
            t1.start()
            t2.start()
            t1.join()
            t2.join()

            content = log_path.read_text(encoding="utf-8")
            self.assertIn("task=1111aaaa] running 1111aaaa-0000", content)
            self.assertIn("task=2222bbbb] running 2222bbbb-0000", content)

    def test_rotate_log_file_if_needed(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / "bridge.log"
            log_file.write_bytes(b"x" * 2048)
            rotate_log_file_if_needed(log_file, max_bytes=1024, backup_count=2)
            self.assertFalse(log_file.exists())
            rotated_1 = Path(tmp) / "bridge.log.1"
            self.assertTrue(rotated_1.exists())
            self.assertEqual(rotated_1.stat().st_size, 2048)

            log_file.write_bytes(b"y" * 1500)
            rotate_log_file_if_needed(log_file, max_bytes=1024, backup_count=2)
            self.assertTrue((Path(tmp) / "bridge.log.1").exists())
            self.assertTrue((Path(tmp) / "bridge.log.2").exists())
            self.assertEqual((Path(tmp) / "bridge.log.1").stat().st_size, 1500)
            self.assertEqual((Path(tmp) / "bridge.log.2").stat().st_size, 2048)


if __name__ == "__main__":
    unittest.main()
