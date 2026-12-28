"""Small synthetic sources only. No real model, user papers, or account settings."""

import asyncio
import base64
import json
from pathlib import Path
import secrets
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import httpx
from omni_paper import Engine, import_paper
from omni_paper.markdown_translator import MarkdownTranslateError
from omni_paper.network import Quota, options, parameters, send
from omni_paper.storage import usage


def paper(n=4, before=""):
    tex = "\\documentclass{article}\n\\begin{document}\n" + before
    tex += "\n\n".join(f"Paragraph {i}." for i in range(1, n + 1)) + "\n\\end{document}"
    return import_paper(
        dict(name="test.tex", content=base64.b64encode(tex.encode()).decode())
    )


API = dict(model="fake", apiUrl="http://localhost:12345/v1", apiKey="never-store-me")
CFG = options(dict(qps=20, concurrency=3))


class TestJobs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = tmp.name
        self.reopen()
        self.model = patch("omni_paper.pipeline.send", side_effect=self.reply)
        self.send = self.model.start()
        self.addCleanup(self.model.stop)
        build = patch("omni_paper.pipeline.compile_project", return_value=b"%PDF-")
        self.compile = build.start()
        self.addCleanup(build.stop)
        self.job = secrets.token_hex(20)
        self.calls = []

    def reopen(self):
        self.engine = Engine(self.path)
        self.addCleanup(self.engine.store.db.close)

    async def reply(self, c, url, key, body, stats):
        text = body["messages"][1]["content"]
        self.calls.append(text)
        return "译文" + text

    def run_job(self, api=API):
        return self.engine.run(self.job, api, lambda result: {})

    def test_single_pass_reordered_and_lost_markers_cache_and_native_tex(self):
        content = ("Choose $k$ blocks for $t$.\n\nUse \\textit{this} $x$.\n\n"
                   "\\vskip 0.3in\n\n")
        self.engine.create(paper(1, content), API, self.job, cfg=dict(CFG, concurrency=1))
        self.send.side_effect = [r"为每个⟦KEEP_1⟧选⟦ KEEP\_0 ⟧个块。",
                                 r"使用⟦KEEP_0⟧它。", r"标题⟦KEEP_99⟧ 50% \input{evil}"]
        state = self.run_job()
        self.assertEqual((state["state"], state["done"], state["issues"]), ("complete", 4, {}))
        self.assertEqual(self.send.call_count, 3)
        main, files, _ = self.compile.call_args.args
        tex = files[main].decode()
        self.assertIn("为每个$t$选$k$个块。", tex)
        self.assertIn("使用它。 $x$", tex)
        self.assertIn(r"\vskip 0.3in", tex)
        self.assertNotIn(r"\input{evil}", tex)
        self.assertNotIn("KEEP_", tex)
        self.reopen()
        r = self.engine.translate(paper(1, content), llm_api=API)
        self.assertEqual((r["state"], r["usage"]["requests"]), ("complete", 0))

    def test_legacy_review_resumes_as_plain_text(self):
        st = self.engine.create(paper(1), API, self.job)
        st.update(state="review", issues={"1":dict(reason="format", uncertain=True)}, repair=[1])
        self.engine.store.save(st)
        self.reopen()
        self.engine.resume(self.job, API, 0, confirm=True)
        self.assertEqual(self.run_job()["state"], "complete")
        self.assertEqual(self.calls, ["Paragraph 1."])

    def test_out_of_order_unknown_and_confirm_once(self):
        async def issue(*args):
            text = await self.reply(*args)
            if text.endswith("1."):
                await asyncio.sleep(0.12)
                raise MarkdownTranslateError("499", reason="http", status=499)
            return text

        self.send.side_effect = issue
        self.engine.create(paper(), API, self.job, cfg=CFG)
        result = self.run_job()
        self.assertEqual((result["state"], result["done"]), ("review", 3))
        self.assertTrue(result["issues"]["1"]["uncertain"])
        self.compile.assert_not_called()
        self.reopen()
        self.send.side_effect = self.reply
        self.engine.resume(self.job, API, 0, confirm=True)
        self.assertEqual(self.run_job()["done"], 4)
        self.assertEqual(
            self.calls,
            [
                "Paragraph 1.",
                "Paragraph 2.",
                "Paragraph 3.",
                "Paragraph 4.",
                "Paragraph 1.",
            ],
        )
        self.assertEqual(self.compile.call_count, 1)
        with self.assertRaises(ValueError):
            self.engine.resume(self.job, API, 0, confirm=True)
        self.assertNotIn(
            b"never-store-me",
            b"".join(p.read_bytes() for p in Path(self.path).iterdir()),
        )

    def test_preview_restart_insertion_and_model_switch(self):
        for n in range(5):
            self.engine.translate(
                paper(4), llm_api=dict(API, model=str(n)), limit=3, **{"qps": 20}
            )
        self.compile.assert_not_called()
        self.reopen()
        model = dict(API, model="0", extraData={"max_tokens": 1024})
        r = self.engine.translate(paper(4), llm_api=model, qps=20)
        self.assertEqual(r["usage"]["reused"], 3)
        r = self.engine.translate(paper(4, "Inserted.\n\n"), llm_api=model, qps=20)
        self.assertEqual(r["usage"]["requests"], 1)
        self.assertEqual(r["usage"]["reused"], 4)

    def test_stop_and_pause(self):
        for action in ["pause", "stop"]:
            self.job = secrets.token_hex(20)
            started = threading.Event()

            async def slow(*args):
                started.set()
                await asyncio.sleep(0.2 if action == "pause" else 300)
                return "译文"

            self.send.side_effect = slow
            self.engine.create(paper(), API, self.job, skip=True)
            worker = threading.Thread(target=self.run_job, daemon=True)
            worker.start()
            self.assertTrue(started.wait(3))
            self.engine.control(self.job, action)
            worker.join(2)
            self.assertFalse(worker.is_alive())
            state = self.engine.status(self.job)
            if action == "pause":
                self.assertEqual((state["state"], state["done"]), ("paused", 1))
            else:
                self.assertEqual(state["state"], "stopped")
                self.assertTrue(state["issues"]["1"]["uncertain"])
        self.compile.assert_not_called()

    def test_preflight_blocks_billing_then_resumes(self):
        self.engine.preflight = True
        self.engine.create(paper(1), API, self.job, cfg=CFG)
        self.compile.side_effect = RuntimeError("native_runtime_missing")
        state = self.run_job()
        self.send.assert_not_called()
        self.assertEqual(state["error"], "native_runtime_missing")
        self.engine.resume(self.job, API, state["revision"])
        self.compile.side_effect = None
        self.assertEqual(self.run_job()["state"], "complete")
        self.assertEqual(self.compile.call_count, 3)

    def test_compile_only(self):
        self.compile.side_effect = RuntimeError("native_timeout")
        self.engine.create(paper(1), API, self.job)
        self.assertEqual(self.run_job()["state"], "compile_failed")
        self.reopen()
        self.compile.side_effect = None
        self.engine.resume(self.job, None, 0, cfg={"bilingual": True})
        self.assertTrue(self.engine.status(self.job)["bilingual"])
        self.assertEqual(self.run_job(None)["state"], "complete")
        main, files = self.compile.call_args.args[:2]
        self.assertIn(rb"Paragraph 1.\par", files[main])
        self.assertEqual(len(self.calls), 1)

    def test_429_retry(self):
        self.send.side_effect = [
            MarkdownTranslateError("limit", reason="http", status=429),
            "译文",
        ]
        self.engine.create(paper(1), API, self.job)
        usage_data = self.run_job()["usage"]
        self.assertEqual((usage_data["requests"], usage_data["retries"]), (2, 1))

    def test_crash_recovery(self):
        state = self.engine.create(paper(2), API, self.job)
        state["pending"] = [1]
        self.engine.store.save(state)
        self.reopen()
        self.engine.resume(self.job, API, 0)
        self.assertEqual(self.run_job()["state"], "review")
        self.assertEqual(self.calls, ["Paragraph 2."])

    def test_quota_and_limits(self):
        q = Quota()
        q.window.append([1, 99])
        self.assertAlmostEqual(q.delay(1, CFG, 5), 0.05)
        self.assertEqual(q.delay(3, dict(CFG, rpm=1), 5), 58)
        self.assertEqual(q.delay(3, dict(CFG, tpm=100), 5), 58)
        self.assertEqual(q.delay(61, dict(CFG, rpm=1), 5), 0)
        with self.assertRaises(MarkdownTranslateError):
            q.delay(1, dict(CFG, tpm=10), 11)
        with self.assertRaises(ValueError):
            parameters({"max_completion_tokens": 5, "max_tokens": 5})
        self.assertEqual(
            parameters({"thinking": "disabled", "reasoning_effort": "low"}),
            {"thinking": {"type": "disabled"}},
        )

    def test_stream_and_truncation_usage(self):
        async def exercise():
            stats = usage()
            data = {
                "choices": [
                    {"message": {"content": "half"}, "finish_reason": "length"}
                ],
                "usage": {
                    "prompt_tokens": 20,
                    "completion_tokens": 8,
                    "completion_tokens_details": {"reasoning_tokens": 5},
                    "prompt_tokens_details": {"cached_tokens": 10},
                },
            }
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, json=data)
                )
            ) as c:
                with self.assertRaises(MarkdownTranslateError):
                    await send(c, "http://localhost", "", {}, stats)
            self.assertEqual(
                (
                    stats["promptTokens"],
                    stats["completionTokens"],
                    stats["reasoningTokens"],
                    stats["cachedPromptTokens"],
                ),
                (20, 8, 5, 10),
            )
            data["choices"] = [{"delta": {"content": "译文"}, "finish_reason": "stop"}]
            for end in ("", "data: [DONE]\n"):
                event = "data: " + json.dumps(data) + "\n" + end
                async with httpx.AsyncClient(
                    transport=httpx.MockTransport(
                        lambda req: httpx.Response(
                            200,
                            text=event,
                            headers={"Content-Type": "text/event-stream"},
                        )
                    )
                ) as c:
                    if end:
                        self.assertEqual(
                            await send(c, "http://localhost", "", {}, stats), "译文"
                        )
                    else:
                        with self.assertRaises(MarkdownTranslateError):
                            await send(c, "http://localhost", "", {}, stats)

        asyncio.run(exercise())

    @patch("omni_paper.network.Quota.reserve")
    def test_large_review_restart_and_revisions(self, reserve):
        # Skip real time pacing only. The journal and passage validation are real.
        reserve.return_value = [0, 0]

        async def fail_six(*args):
            text = await self.reply(*args)
            if text.endswith(" 6."):
                raise MarkdownTranslateError("timeout", reason="timeout")
            return text

        doc = paper(424)
        with patch("omni_paper.storage.time.time", return_value=time.time() - 7200):
            sample = self.engine.translate(doc, llm_api=API, limit=9)
        self.assertEqual(sample["usage"]["requests"], 9)
        self.compile.assert_not_called()
        self.reopen()
        self.engine.create(doc, API, self.job)
        self.assertEqual(self.run_job()["usage"]["requests"], 415)
        self.compile.reset_mock()
        self.reopen()
        self.job = secrets.token_hex(20)
        self.engine.create(doc, API, self.job, cfg=CFG, skip=True)
        self.send.side_effect = fail_six
        r = self.run_job()
        self.assertEqual(
            (r["state"], r["done"], list(r["issues"])), ("review", 423, ["6"])
        )
        self.compile.assert_not_called()
        self.reopen()
        with self.assertRaises(ValueError):
            self.engine.resume(self.job, API, 0)
        self.engine.resume(self.job, API, 0, confirm=True)
        with self.assertRaises(Exception) as already_active:
            self.engine.resume(self.job, API, 0, confirm=True)
        self.assertEqual(str(already_active.exception), "paper_wait")
        self.calls.clear()
        self.send.side_effect = self.reply
        self.assertEqual(self.run_job()["state"], "complete")
        # A forced retranslation must not fall back to the old shared cache.
        self.assertEqual(self.calls, ["Paragraph 6."])
        self.compile.assert_called_once()
        r = self.engine.translate(paper(424, "Inserted.\n\n"), llm_api=API)
        self.assertEqual((r["usage"]["requests"], r["usage"]["reused"]), (1, 424))

    @patch("omni_paper.network.Quota.reserve")
    def test_large_pause_stop(self, reserve):
        reserve.return_value = [0, 0]
        for action, expected in (("pause", 205), ("stop", 200)):
            self.job = secrets.token_hex(20)
            self.calls.clear()

            async def barrier(*args):
                text = await self.reply(*args)
                if len(self.calls) > 200:
                    if len(self.calls) == 205:
                        self.engine.control(self.job, action)
                    await asyncio.sleep(0.15 if action == "pause" else 300)
                return text

            self.send.side_effect = barrier
            self.engine.create(
                paper(424), API, self.job, cfg=dict(CFG, concurrency=5), skip=True
            )
            r = self.run_job()
            self.assertEqual(
                (len(self.calls), r["done"], len(r["issues"])),
                (205, expected, 205 - expected),
            )
            self.compile.assert_not_called()
            self.engine.resume(self.job, API, 0)
            self.send.side_effect = self.reply
            r = self.run_job()
            self.assertEqual(r["run"]["requests"], 219)
            self.assertEqual(r["state"], "complete" if action == "pause" else "review")
            self.compile.reset_mock()

    def test_long_request_budget(self):
        # Advance a private asyncio loop by 181 s after the request is dispatched.
        async def slow(*args):
            loop = asyncio.get_running_loop()
            clock = loop.time
            loop.time = lambda: clock() + 181
            await asyncio.sleep(0.001)
            return await self.reply(*args)

        self.send.side_effect = slow
        self.engine.create(paper(1), API, self.job)
        self.assertEqual(self.run_job()["state"], "complete")
        self.job = secrets.token_hex(20)
        self.engine.create(paper(1), API, self.job, skip=True, cfg={"timeoutSec": 180})
        self.assertEqual(self.run_job()["issues"]["1"]["reason"], "timeout")

    def test_storage_failure_blocks_more_requests(self):
        import sqlite3

        self.engine.create(paper(3), API, self.job)
        save = self.engine.store.save

        def full(*args, **kwargs):
            if "slot" in kwargs:
                raise sqlite3.OperationalError("disk full")
            return save(*args, **kwargs)

        with patch.object(self.engine.store, "save", side_effect=full):
            with self.assertRaises(sqlite3.OperationalError):
                self.run_job()
        r = self.engine.status(self.job)
        self.assertEqual((r["error"], len(self.calls)), ("storage", 1))
        self.assertTrue(r["issues"]["1"]["uncertain"])
        self.compile.assert_not_called()

    def test_tls_eof_is_identified_before_send_and_no_credentials_logged(self):
        import ssl
        def fail(_):
            try:
                raise ssl.SSLEOFError("UNEXPECTED_EOF_WHILE_READING")
            except ssl.SSLEOFError as cause:
                raise httpx.ConnectError("secret details") from cause
        async def connect(*args):
            async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as c:
                return await send(c,*args[1:])
        self.send.side_effect=connect
        self.engine.create(paper(2),API,self.job,cfg={"retries":0})
        with self.assertLogs("omni_paper.local",level="WARNING") as logs:
            state=self.run_job()
        self.assertEqual(state["error"],"connect")
        self.assertEqual(state["issues"]["1"],dict(reason="tls_eof",status=None,uncertain=False))
        self.assertNotIn("secret details", str(logs.output))
        self.assertEqual(state["done"],0)
        self.compile.assert_not_called()

    def test_auth_and_quota_429_stop_immediately_without_retries_and_preserve_progress(self):
        for status, payload, expected in (
            (401, {"error": {"message": "Invalid API key"}}, "auth"),
            (402, {"error": {"message": "Insufficient balance"}}, "quota"),
            (429, {"error": {"code": "insufficient_quota", "message": "Quota exceeded"}}, "quota"),
        ):
            with self.subTest(status=status, expected=expected):
                self.job = secrets.token_hex(20)
                calls = 0

                async def handler(c, url, key, body, stats):
                    nonlocal calls
                    calls += 1
                    if calls == 1:
                        return "第一段译文"
                    async with httpx.AsyncClient(
                        transport=httpx.MockTransport(lambda req: httpx.Response(status, json=payload))
                    ) as mock_client:
                        return await send(mock_client, url, key, body, stats)

                self.send.side_effect = handler
                self.engine.create(paper(5), API, self.job, cfg=dict(CFG, concurrency=1, retries=3), skip=True)
                st = self.run_job()
                self.assertEqual(st["state"], "failed")
                self.assertEqual(st["error"], expected)
                self.assertEqual(st["done"], 1)
                self.assertEqual(calls, 2)
                self.assertFalse(st["issues"]["2"]["uncertain"])

    def test_thinking_tags_stripped_and_circuit_breaker_stops_broken_endpoint(self):
        from omni_paper.markdown_translator import _extract_message_content

        self.assertEqual(
            _extract_message_content({"choices": [{"message": {"content": "<think>plan</think>纯译文"}}]}),
            "纯译文",
        )
        with self.assertRaises(MarkdownTranslateError) as ctx:
            _extract_message_content({"choices": [{"message": {"content": "<think>unclosed"}}]})
        self.assertEqual(ctx.exception.reason, "empty")

        self.job = secrets.token_hex(20)
        calls = 0

        async def broken(*args):
            nonlocal calls
            calls += 1
            raise MarkdownTranslateError("empty", reason="empty")

        self.send.side_effect = broken
        self.engine.create(paper(20), API, self.job, cfg=dict(CFG, concurrency=1), skip=True)
        st = self.run_job()
        self.assertEqual(calls, 4)
        self.assertEqual(st["state"], "review")

    def test_resumed_job_skips_duplicate_preflight(self):
        self.engine.preflight = True
        self.job = secrets.token_hex(20)
        calls = 0

        async def pause_midway(c, url, key, body, stats):
            nonlocal calls
            calls += 1
            if calls == 1:
                self.engine.control(self.job, "pause")
            return "译文"

        self.send.side_effect = pause_midway
        self.engine.create(paper(3), API, self.job, cfg=dict(CFG, concurrency=1), skip=True)
        st = self.run_job()
        self.assertEqual(st["state"], "paused")
        self.assertEqual(self.compile.call_count, 1)  # 1 preflight
        self.send.side_effect = self.reply
        self.engine.resume(self.job, API, st["revision"])
        st2 = self.run_job()
        self.assertEqual(st2["state"], "complete")
        self.assertEqual(self.compile.call_count, 2)  # +1 final compile, 0 duplicate preflight!
