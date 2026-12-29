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
