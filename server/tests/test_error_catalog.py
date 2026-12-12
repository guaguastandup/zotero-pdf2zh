"""Real issue-derived error explanations and conservative non-matches."""

import subprocess
import unittest
from utils.error_catalog import classify_error_message, classify_error_blob


class ErrorCatalogTests(unittest.TestCase):
    def test_engine_stdout_and_exit_code_do_not_expose_command(self):
        from server import PDFTranslator

        translator = PDFTranslator.__new__(PDFTranslator)
        command = ["pdf2zh", "private-document.pdf"]
        error = subprocess.CalledProcessError(
            1, command, output=b"\xff\nKeyError: 'OPENAI_API_KEY'", stderr=b"worker exited"
        )
        self.assertEqual(translator._classify_exc(error)["errorCode"], "API_KEY_MISSING")
        empty = subprocess.CalledProcessError(7, command)
        self.assertEqual(translator._derive_error_info(empty)["message"], "Engine exit code 7")

    def test_resource_preparation_failure_is_distinct_from_retry_noise(self):
        for error in (
            "httpx.ConnectTimeout: timed out\nBabelDOC assets 资源准备未完成，请检查本次任务日志后重试。",
            "AssetWarmupError: BabelDOC assets 资源准备超时，请检查网络后重试。",
        ):
            self.assertEqual(classify_error_blob(error)["errorCode"], "ASSET_PREPARATION_FAILED")
        for progress in (
            "WARNING:babeldoc.assets.assets:Download file failed, retrying in 1.0 seconds... (Attempt 1/3)",
            "BabelDOC assets 资源准备已完成。",
            "BabelDOC assets download in progress",
        ):
            self.assertEqual(classify_error_blob(progress)["errorCode"], "UNKNOWN_ERROR")

    def test_missing_provider_key_is_not_authentication_failure(self):
        blob = "Traceback (most recent call last):\nKeyError: 'OPENAI_API_KEY'\nsubprocess.CalledProcessError: Command returned non-zero exit status 1."
        result = classify_error_blob(blob)
        self.assertEqual(result["errorCode"], "API_KEY_MISSING")
        self.assertIn("激活", result["hint"])
        for text in ("KeyError: 'title'", "OPENAI_API_KEY is configured", "KeyError: 'OPENAI_API_KEY_BACKUP'"):
            self.assertEqual(classify_error_blob(text)["errorCode"], "UNKNOWN_ERROR")

    def test_bitstring_5_import_regression_issue_366(self):
        result = classify_error_blob(
            'File ".../pdf_creater.py", line 16, in <module>\n'
            '    from bitstring import BitStream\n'
            "ImportError: cannot import name 'BitStream' from 'bitstring'\n"
        )
        self.assertEqual(result["errorCode"], "BITSTRING_INCOMPATIBLE")
        self.assertIn("doctor", result["hint"])

    def test_http_429_and_explicit_key_errors(self):
        self.assertEqual(
            classify_error_message("Error: status code 429 - Too Many Requests")[
                "errorCode"
            ], "API_RATE_LIMIT",
        )
        self.assertEqual(
            classify_error_message("AuthenticationError: invalid_api_key")[
                "errorCode"
            ], "API_AUTH_FAILED",
        )

    def test_unrelated_errors_remain_unknown(self):
        for message in (
            "BabelDOC raised an exception",
            "some text mentions bitstring",
            "There are 429 figures in the PDF",
            "Connection timed out",
        ):
            with self.subTest(message=message):
                self.assertEqual(
                    classify_error_message(message)["errorCode"], "UNKNOWN_ERROR"
                )


if __name__ == "__main__":
    unittest.main()
