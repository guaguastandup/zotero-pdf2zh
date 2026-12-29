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
