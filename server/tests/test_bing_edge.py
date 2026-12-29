"""The opt-in Bing adapter has its own cache and must never rotate endpoints."""
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from utils.bing_edge import ENDPOINT, FLAG, install_bing_edge, translate
from utils.config import Config
from utils.table_runtime import prepare_table_runtime_command


class EdgeRouteTests(unittest.TestCase):
    def test_explicit_route_and_existing_ids(self):
        for service, mapped in (("bing", "bing"), ("bing-edge", "bing"), ("silicon", "siliconflow"),
                                ("openailiked", "openaicompatible")):
            cfg = Config({"engine": "pdf2zh_next", "next_service": service})
            self.assertEqual((cfg.service, cfg.engine_service), (service, mapped))
        cmd = ["python", "-m", "pdf2zh_next", "file.pdf", "--bing"]
        self.assertEqual(prepare_table_runtime_command(cmd), cmd)
        self.assertEqual(prepare_table_runtime_command(cmd + [FLAG])[-4:], ["none", FLAG, "file.pdf", "--bing"])

    def test_no_fallback_on_denial_or_empty_result(self):
        t = NS(session=Mock(), lang_in="en", lang_out="zh-Hans")
        res = t.session.post.return_value
        res.raise_for_status.side_effect = ValueError("403")
        with self.assertRaisesRegex(ValueError, "403"):
            translate(t, "test")
        t.session.post.assert_called_once_with(ENDPOINT, params={"from":"en", "to":"zh-Hans",
            "isEnterpriseClient":"false"}, json=["test"], timeout=(6, 30), allow_redirects=False)
        res.raise_for_status.side_effect = None
        res.status_code = 200
        res.json.return_value = []
        with self.assertRaisesRegex(RuntimeError, "BingEdgeInvalidResponse"):
            translate(t, "test")
        res.json.return_value = [{"translations":[{"text":"你好"}]}]
        self.assertEqual(translate(t, "a"*1100), "你好")
        self.assertEqual(t.session.post.call_args.kwargs["json"], ["a"*1100])

    def test_worker_restore(self):
        cls = NS(name="bing", do_translate="original")
        with patch.dict(sys.modules, {"pdf2zh_next.translator.translator_impl.bing": NS(BingTranslator=cls)}):
            restore = install_bing_edge()
            self.assertEqual((cls.name, cls.do_translate), ("bing-edge", translate))
            restore()
            self.assertEqual((cls.name, cls.do_translate), ("bing", "original"))
