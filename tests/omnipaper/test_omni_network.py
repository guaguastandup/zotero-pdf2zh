import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from omni_paper.markdown_translator import MarkdownTranslateError, translate_markdown


class OmniNetworkTests(unittest.TestCase):
    def run_text(self, source="One.", **kw):
        return translate_markdown(source, llm_api={"model":"test", "apiUrl":"https://example.invalid"},
                                  source_lang="en", target_lang="zh", bilingual=True, **kw)

    @patch("omni_paper.markdown_translator.urllib.request.urlopen")
    def test_timeout_classified_separately_and_not_retried(self, send):
        for error in (TimeoutError(), urllib.error.URLError(TimeoutError())):
            send.reset_mock()
            send.side_effect = error
            with self.assertRaises(MarkdownTranslateError) as ctx:
                self.run_text(timeout_sec=600)
            self.assertEqual(ctx.exception.reason, "timeout")
            self.assertEqual(send.call_count, 1)
            self.assertEqual(send.call_args.kwargs["timeout"], 600)

    @patch("omni_paper.markdown_translator.urllib.request.urlopen")
    def test_upstream_http_code_without_raw_content(self, send):
        for code in (429, 499, 504):
            send.side_effect = urllib.error.HTTPError("x",code,"message",{},io.BytesIO(b"private"))
            with self.assertRaises(MarkdownTranslateError) as ctx:
                self.run_text()
            self.assertEqual(ctx.exception.status,code)
            self.assertNotIn("private", str(ctx.exception))
        self.assertEqual(send.call_count,3)

    @patch("omni_paper.markdown_translator.urllib.request.urlopen")
    def test_stream_only_complete_data_and_no_thinking(self, send):
        reply = send.return_value.__enter__.return_value
        reply.headers.get_content_type.return_value="text/event-stream"
        data=[{"choices":[{"delta":{"reasoning_content":"hidden"}}]},
              {"choices":[{"delta":{"content":"译"}}]},
              {"choices":[{"delta":{"content":"文"},"finish_reason":"stop"}]}]
        lines=[b"data: "+json.dumps(x).encode()+b"\n" for x in data]
        reply.__iter__.return_value=lines
        done=[]
        with self.assertRaises(MarkdownTranslateError) as ctx:
            self.run_text(stream=True, completed=done)
        self.assertEqual(ctx.exception.reason,"stream")
        self.assertFalse(done)
        reply.__iter__.return_value=lines+[b"data: [DONE]\n"]
        self.assertIn("译文", self.run_text(stream=True,completed=done))
        self.assertNotIn("hidden",done[0])

    @patch("omni_paper.markdown_translator.time.sleep")
    @patch("omni_paper.markdown_translator.time.monotonic")
    @patch("omni_paper.markdown_translator._chat_translate_chunk",return_value="译文")
    def test_qps_only_waits_for_remaining_interval(self, send, clock, sleep):
        clock.side_effect=[1,1,1.02,1.05,1.40,1.40]
        self.run_text("One.\n\nTwo.\n\nThree.",qps=20)
        self.assertEqual(send.call_count,3)
        self.assertEqual(sleep.call_count,1)
        self.assertAlmostEqual(sleep.call_args.args[0],0.03)
