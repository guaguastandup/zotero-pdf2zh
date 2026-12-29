import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

import toml

from utils.deepseek_thinking import strip_thinking_fields_from_config


class DeepSeekConfigRollbackTest(unittest.TestCase):
    def _strip(self, text: str) -> str:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.toml"
            path.write_bytes(text.encode("utf-8"))
            with redirect_stdout(StringIO()):
                strip_thinking_fields_from_config(str(path))
            return path.read_bytes().decode("utf-8")

    def test_removes_only_thinking_fields_and_preserves_comments(self):
        original = (
            "# Hand-maintained config\r\n"
            "\r\n"
            "[deepseek_detail]\r\n"
            "# Provider note\r\n"
            'deepseek_model = "deepseek-v4-flash"  # chosen model\r\n'
            'deepseek_api_key = "keep-secret"\r\n'
            'deepseek_thinking_mode = "enabled"  # opt-in\r\n'
            "deepseek_reasoning_effort = 'high'\r\n"
            "# trailing note\r\n"
            "\r\n"
            "[translation] # section comment\r\n"
            "qps = 10\r\n"
        )

        updated = self._strip(original)
        expected = (
            "# Hand-maintained config\r\n"
            "\r\n"
            "[deepseek_detail]\r\n"
            "# Provider note\r\n"
            'deepseek_model = "deepseek-v4-flash"  # chosen model\r\n'
            'deepseek_api_key = "keep-secret"\r\n'
            "# trailing note\r\n"
            "\r\n"
            "[translation] # section comment\r\n"
            "qps = 10\r\n"
        )

        self.assertEqual(updated, expected)
        data = toml.loads(updated)
        self.assertEqual(data["deepseek_detail"]["deepseek_model"], "deepseek-v4-flash")
        self.assertEqual(data["deepseek_detail"]["deepseek_api_key"], "keep-secret")
        self.assertEqual(data["translation"]["qps"], 10)

    def test_ignores_matching_keys_outside_the_deepseek_detail_table(self):
        original = (
            'deepseek_thinking_mode = "enabled"\n'
            "\n"
            "[deepseek_detail]\n"
            'deepseek_thinking_mode = "enabled"\n'
            'deepseek_reasoning_effort = "high"\n'
            "\n"
            "[deepseek_detail.extra]\n"
            'deepseek_reasoning_effort = "max"\n'
            "\n"
            '[other] # "deepseek_thinking_mode" = "x"\n'
            'deepseek_thinking_mode = "disabled"\n'
        )
        expected = (
            'deepseek_thinking_mode = "enabled"\n'
            "\n"
            "[deepseek_detail]\n"
            "\n"
            "[deepseek_detail.extra]\n"
            'deepseek_reasoning_effort = "max"\n'
            "\n"
            '[other] # "deepseek_thinking_mode" = "x"\n'
            'deepseek_thinking_mode = "disabled"\n'
        )

        self.assertEqual(self._strip(original), expected)

    def test_leaves_config_untouched_when_there_is_nothing_to_remove(self):
        original = (
            "# comment\n"
            "[deepseek_detail]\n"
            'deepseek_model = "deepseek-chat"\n'
        )
        self.assertEqual(self._strip(original), original)

    def test_falls_back_for_multiline_values(self):
        original = (
            "# multiline comment\n"
            "[deepseek_detail]\n"
            'deepseek_model = "deepseek-v4-flash"\n'
            'deepseek_thinking_mode = """enabled\n'
            'disabled"""\n'
            'deepseek_reasoning_effort = "high"\n'
        )
        updated = self._strip(original)
        data = toml.loads(updated)
        self.assertEqual(
            data["deepseek_detail"], {"deepseek_model": "deepseek-v4-flash"}
        )


if __name__ == "__main__":
    unittest.main()
