"""Offline provider contract. All credentials, papers and replies are synthetic."""
import json
import unittest
from unittest.mock import Mock
from utils import omni_next as bridge
from omni_paper.pipeline import identity


class NextRoutes(unittest.TestCase):
    def test_provider_errors_are_safe_and_actionable(self):
        err = RuntimeError("Bing HTTP 429 private-text")
        self.assertEqual(bridge.failure("bing", err), {"error": "model", "status": 429})
        self.assertEqual(bridge.failure("dify", err), {"error": "rate"})
        self.assertEqual(bridge.failure("bing", RuntimeError("Bing ReadTimeout")), {"error":"timeout"})

    def test_free_discards_all_secrets_and_isolates_caches(self):
        identities = set()
        for service in bridge.FREE - {"bing-edge"}:
            api = bridge.normalize(dict(service=service, apiUrl="https://private.invalid",
                                        apiKey="private", model="private", nextOptions={"key": "private"}))
            self.assertNotIn("private", json.dumps(api))
            identities.add(identity(api, "en", "zh-CN"))
        self.assertEqual(len(identities), len(bridge.FREE) - 1)

    def test_unsupported_routes_and_remote_plaintext_fail_closed(self):
        for service in ("cli", "unknown", "google", "siliconflowfree", None, [], "dify", "anythingllm"):
            with self.assertRaises(ValueError):
                bridge.normalize(dict(service=service, apiUrl="http://remote.invalid", apiKey="private"))
        cli = bridge.normalize(dict(service="claudecode", apiUrl="/tmp/unsafe", model="sonnet"))
        self.assertNotIn("unsafe", json.dumps(cli))

    def test_tencent_never_uses_secret_id_as_label(self):
        result = bridge.normalize(dict(service="tencent", secretId="secret-id", apiKey="private"))
        self.assertEqual(result.pop("credentials")["model"], "secret-id")
        self.assertNotIn("secret-id", json.dumps(result))

    def test_bing_batches_and_preserves_markers_and_spacing(self):
        client = Mock(lang_in="en", lang_out="zh-Hans")
        response = client.session.post.return_value
        response.json.return_value = [{"translations": [{"text": x}]} for x in ("甲", "乙")]
        prompt = "First ⟦KEEP_0⟧ 42 ⟦KEEP_1⟧Last"
        self.assertEqual(bridge.translate("bing", client, prompt), "甲 ⟦KEEP_0⟧ 42 ⟦KEEP_1⟧乙")
        self.assertEqual(client.session.post.call_args.kwargs["json"], ["First", "Last"])
        response.json.return_value.pop()
        with self.assertRaises(ValueError):
            bridge.translate("bing", client, prompt)

    def test_plain_text_only_and_no_quality_gate(self):
        client = Mock()
        client.translate.return_value = "Hello"
        self.assertEqual(bridge.translate("hybrid-free", client, "Hello⟦KEEP_0⟧"), "Hello⟦KEEP_0⟧")
        client.translate.assert_called_once_with("Hello", ignore_cache=True)
        client.translate.return_value = " "
        with self.assertRaises(ValueError):
            bridge.translate("deepl", client, "Hello")

    def test_out_of_order_worker_replies(self):
        import asyncio
        import os
        import sys
        from unittest.mock import patch

        spawn = asyncio.create_subprocess_exec

        async def synthetic(*args, **kwargs):
            return await spawn(sys.executable, "-u", "-c", """
import time
from utils import omni_next as bridge
bridge.make_translator = lambda **kw: object()
def reply(service, translator, text):
    if text == "slow":
        time.sleep(.25)
    return text.upper()
bridge.translate = reply
bridge.main()
""", **kwargs)

        async def run():
            cfg = dict(qps=5, concurrency=2)
            with patch.object(asyncio, "create_subprocess_exec", synthetic):
                async with bridge.session(lambda: (sys.executable, os.environ), bridge.normalize(
                        dict(service="bing")), "fr", "zh-CN", cfg) as send:
                    async def call(text):
                        return await send(None, {"messages": [{"content": text}]}, {})
                    slow = asyncio.create_task(call("slow"))
                    fast = asyncio.create_task(call("fast"))
                    self.assertEqual(await fast, "FAST")
                    self.assertFalse(slow.done())
                    self.assertEqual(await slow, "SLOW")

        asyncio.run(run())

    def test_hybrid_options_explicit_only(self):
        from utils.config import hybrid_limits
        off = hybrid_limits(dict(apiKey="unused"), 10, 0)
        self.assertEqual((off.pool_key, off.pool_local, off.qps, off.pool_size), ("", False, 3, 3))
        on = hybrid_limits(dict(glmFlash=True, apiKey="fixture"), 10, 5)
        self.assertEqual((on.pool_key, on.pool_size), ("fixture", 1))
        local = hybrid_limits(dict(hymt=True, qps=1, poolSize=2), 5, 4)
        self.assertEqual((local.hy_qps, local.pool_size), (1, 2))
