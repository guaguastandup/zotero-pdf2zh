"""No-API tests for keeping names and titles on the first Flash result."""

import unittest
from types import SimpleNamespace

from utils.deepseek_echo import should_keep_source_echo
from utils.deepseek_echo import skip_source_echo_fallback


class SourceEchoTests(unittest.TestCase):
    def test_title_and_author_lines_stay_on_the_first_result(self):
        kept = (
            "Attention Is All You Need",
            "Llion Jones{v1}",
            "<style id='1'>Ashish Vaswani</style>{v3}Google Brain avaswani@google.com",
            "Jakob Uszkoreit{v1}<style id='2'>Google Research</style><style id='4'>usz@google.com</style>",
            "Google Brain",
            "Noam Shazeer∗",
        )
        for text in kept:
            self.assertTrue(should_keep_source_echo(text), text)

    def test_sentences_still_fall_back(self):
        retried = (
            "The dominant sequence transduction models are based on complex recurrent neural networks.",
            "We propose a new simple network architecture, the Transformer.",
            "this is a lowercase sentence without a period",
            "Model architecture is described below",
        )
        for text in retried:
            self.assertFalse(should_keep_source_echo(text), text)

    def test_skip_only_applies_to_the_fallback_translator(self):
        paragraph = SimpleNamespace(unicode="Attention Is All You Need")
        calls = []

        class Bar:
            def advance(self):
                calls.append("advance")

        self.assertFalse(
            skip_source_echo_fallback(SimpleNamespace(use_as_fallback=False), paragraph, Bar())
        )
        self.assertEqual(calls, [])
        self.assertTrue(
            skip_source_echo_fallback(SimpleNamespace(use_as_fallback=True), paragraph, Bar())
        )
        self.assertEqual(calls, ["advance"])
        body = SimpleNamespace(unicode="We propose a new simple network architecture, the Transformer.")
        self.assertFalse(
            skip_source_echo_fallback(SimpleNamespace(use_as_fallback=True), body, Bar())
        )
        self.assertEqual(calls, ["advance"])


if __name__ == "__main__":
    unittest.main()
