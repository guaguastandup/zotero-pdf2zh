import json
import os
import sys
import unittest
from unittest import mock

TEST_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER2_DIR = os.path.dirname(TEST_DIR)
if SERVER2_DIR not in sys.path:
    sys.path.insert(0, SERVER2_DIR)

from omni_paper.markdown_translator import (  # noqa: E402
    MarkdownTranslateError,
    _split_markdown_chunks,
    _extract_message_content,
    _resolve_chat_url,
    translate_markdown,
)


class MarkdownChunkTests(unittest.TestCase):
    def test_split_by_headings(self):
        text = "# Title\n\nPara one.\n\n## Section\n\nPara two."
        chunks = _split_markdown_chunks(text, max_chars=40)
        self.assertGreaterEqual(len(chunks), 2)
        joined = "\n\n".join(chunks)
        self.assertIn("Title", joined)
        self.assertIn("Section", joined)


class MarkdownTranslateTests(unittest.TestCase):
    def test_provider_usage_does_not_count_cache_twice_or_invent_missing_counts(self):
        usage = {}
        reports = [{"prompt_tokens": 10, "completion_tokens": 2, "prompt_cache_hit_tokens": 4},
                   {"prompt_tokens": 8, "completion_tokens": 3, "prompt_tokens_details": {"cached_tokens": 3}},
                   None]
        with mock.patch("omni_paper.markdown_translator.urllib.request.urlopen") as request:
            request.return_value.__enter__.return_value.read.side_effect = [
                json.dumps({"usage": meta, "choices": [{"message": {"content": "译文"}}]}).encode()
                for meta in reports]
            translate_markdown("One.\n\nTwo.\n\nThree.", bilingual=True, usage=usage,
                               source_lang="en", target_lang="zh",
                               llm_api={"model": "demo", "apiUrl": "https://llm.invalid"})
        self.assertEqual(usage, dict(passages=3, requests=3, reused=0, reportedRequests=2,
                                     cacheReportedRequests=2, promptTokens=18,
                                     completionTokens=5, cachedPromptTokens=7))

    def test_model_truncation_is_not_a_successful_translation(self):
        with mock.patch("omni_paper.markdown_translator.urllib.request.urlopen") as request:
            request.return_value.__enter__.return_value.read.return_value = json.dumps({
                "choices": [{"finish_reason": "length", "message": {"content": "partial"}}]
            }).encode()
            with self.assertRaisesRegex(MarkdownTranslateError, "max_tokens"):
                translate_markdown("Translate this.", bilingual=True, source_lang="en", target_lang="zh",
                                   llm_api={"model": "demo", "apiUrl": "https://llm.invalid"})

    def test_bilingual_preserves_source_order_and_skips_layout(self):
        from omni_paper.paper_markdown import blocks, outline
        layout = "$$\nx=y\n$$\n\n~~~py\nhello\n~~~\n\n![Plot](a.png)"
        src = "# Title\n\nWe test $x$ [12].\n\n" + layout
        self.assertEqual(list(outline(list(blocks(src)))), ["5 blocks", "1  # Title"])
        with mock.patch("omni_paper.markdown_translator._chat_translate_chunk",
                        side_effect=["标题", "我们验证 ⟦KEEP_0⟧ ⟦KEEP_1⟧。"]) as model:
            result = translate_markdown(src, bilingual=True, source_lang="en", target_lang="zh",
                                        llm_api={"model": "demo", "apiUrl": "https://llm.invalid"})
        self.assertEqual([call.args[0] for call in model.call_args_list],
                         ["Title", "We test ⟦KEEP_0⟧ ⟦KEEP_1⟧."])
        self.assertEqual(result, "# Title\n\n> 标题\n\nWe test $x$ [12].\n\n> 我们验证 $x$ [12]。\n\n" + layout + "\n")

    def test_bilingual_marker_variations_do_not_trigger_further_requests(self):
        for reply in ("缺失", "重复 ⟦KEEP_0⟧ ⟦KEEP_0⟧", "反序 ⟦KEEP_1⟧ ⟦KEEP_0⟧", "⟦KEEP_0⟧ ⟦KEEP_1⟧"):
            with self.subTest(reply=reply), mock.patch(
                    "omni_paper.markdown_translator._chat_translate_chunk", return_value=reply) as model:
                result = translate_markdown("Compare $x$ and $y$.", bilingual=True, source_lang="en",
                                            target_lang="zh", llm_api={"model":"demo","apiUrl":"https://llm.invalid"})
                self.assertEqual(model.call_count, 1)
                self.assertNotIn("KEEP_", result)
                self.assertEqual(result.count("$x$"), 2)
                self.assertEqual(result.count("$y$"), 2)

    def test_versioned_provider_url_and_legacy_proxy_prefix(self):
        self.assertEqual(_resolve_chat_url("https://llm.invalid/api/v3"), "https://llm.invalid/api/v3/chat/completions")
        self.assertEqual(_resolve_chat_url("https://llm.invalid/proxy"), "https://llm.invalid/proxy/v1/chat/completions")

    def test_large_paragraph_is_bounded_and_incomplete_response_is_not_success(self):
        chunks = _split_markdown_chunks("字" * 13000, max_chars=5000)
        self.assertEqual([len(c) for c in chunks], [5000, 5000, 3000])
        with self.assertRaisesRegex(MarkdownTranslateError, "截断"):
            _extract_message_content({"choices": [{"finish_reason": "length", "message": {"content": "partial"}}]})

    def test_cancellation_after_first_reply_does_not_send_the_next_chunk(self):
        def cancel():
            if model.called:
                raise RuntimeError("cancelled")
        progress = []
        with mock.patch("omni_paper.markdown_translator._chat_translate_chunk", return_value="part") as model:
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                translate_markdown("x" * 13000, llm_api={"model": "fixture", "apiUrl": "https://llm.invalid"},
                                   source_lang="en", target_lang="zh", check_cancel=cancel,
                                   on_progress=lambda done, total, msg: progress.append(done))
        self.assertEqual(model.call_count, 1)
        self.assertEqual(progress, [0])

    def test_translate_markdown_requires_model(self):
        with self.assertRaises(MarkdownTranslateError):
            translate_markdown(
                "# Hello",
                llm_api={"apiUrl": "https://example.com/v1", "apiKey": "k"},
                source_lang="en",
                target_lang="zh",
            )

    def test_translate_markdown_mock_http(self):
        captured = {}

        class FakeResponse:
            def __init__(self, payload):
                self._payload = payload

            def read(self):
                return json.dumps(self._payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout=180):
            captured["url"] = req.full_url
            body = json.loads(req.data.decode())
            captured["model"] = body.get("model")
            return FakeResponse(
                {"choices": [{"message": {"content": "# 标题\n\n译文段落。"}}]}
            )

        with mock.patch("omni_paper.markdown_translator.urllib.request.urlopen", fake_urlopen):
            result = translate_markdown(
                "# Title\n\nParagraph.",
                llm_api={
                    "apiUrl": "https://api.example.com",
                    "apiKey": "secret",
                    "model": "gpt-test",
                },
                source_lang="en",
                target_lang="zh-CN",
                qps=0,
            )

        self.assertIn("标题", result)
        self.assertTrue(captured["url"].endswith("/v1/chat/completions"))
        self.assertEqual(captured["model"], "gpt-test")


if __name__ == "__main__":
    unittest.main()
