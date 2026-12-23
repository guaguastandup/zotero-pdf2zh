"""Regression cases from Hybrid Free omissions and interrupted BabelDOC downloads."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from utils import free_routes as r
from utils.free_routes import sentences
from utils.asset_warmup import AssetWarmup, AssetWarmupError, TaskCancelledError


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "gate.db"
        self.gate = r.Gate(self.path)
        self.pool = r.Hybrid(self.gate)
        self.client = NS(lang_in="en", lang_out="zh-Hans")
        requests = NS(Timeout=TimeoutError, ConnectionError=ConnectionError, HTTPError=type("HTTPError", (Exception,), {}))
        modules = patch.dict(sys.modules, {"requests": requests})
        modules.start()
        self.addCleanup(modules.stop)

    def test_equivalent_quantities_keep_the_first_translation(self):
        cases = [("4.5 million", "450 万"), ("36M", "3600万"), ("17M", "1700 万"),
                 ("40K", "4 万"), ("16K", "1.6万"), ("4.5 million", "4,500,000")]
        for source, target in cases:
            result = f"训练集包含{target}个句子对。"
            with self.subTest(source=source), patch.object(r, "_index", return_value=result), \
                    patch.object(r.bing_edge, "translate") as fallback:
                self.assertEqual(self.pool.translate(
                    self.client, f"The training set has {source} sentence pairs."), result)
                fallback.assert_not_called()
        self.assertEqual(self.pool.counts["unresolved"], 0)

    def test_mixed_response_is_cached_without_marking_task_incomplete(self):
        class Base:
            def translate(self, text):
                result = self.do_translate(text)
                self.cache.set(text, result)
                return result

        class Bing(Base):
            name, lang_in, lang_out = "bing", "en", "zh-Hans"
            cache, do_translate = Mock(), Mock()

        source = "We checked both readings. The water level increased during the observation period."
        partial = "我们检查了两个读数。 The water level increased during the observation period."
        marker = self.path.parent / "miss"
        with patch.dict(sys.modules, {"pdf2zh_next.translator.translator_impl.bing": NS(BingTranslator=Bing)}), \
                patch.dict(os.environ, {"ZOTERO_POOL_MISS": str(marker)}), \
                patch.object(r, "_shared_gate", return_value=self.gate), \
                patch.object(r.Hybrid, "_bounded", side_effect=[partial]):
            restore = r.install(r.HYBRID)
            try:
                self.assertEqual(Bing().translate(source), partial)
                self.assertFalse(marker.exists())
                Bing.cache.set.assert_called_once_with(source, partial)
            finally:
                restore()
            self.assertIs(Bing.translate, Base.translate)

    def test_unavailable_middle_chunk_keeps_neighbors(self):
        with patch.object(r, "chunks", return_value=["First.", "Second.", "Last."]), \
                patch.object(self.pool, "_translate_part", side_effect=["第一。", r._Unavailable("timeout"), "第三。"]):
            with self.assertRaises(r._Unavailable) as error:
                self.pool.translate(self.client, "x" * 1501)
        self.assertEqual(error.exception.partial, "第一。 Second. 第三。")
        self.assertEqual(self.pool.counts["unresolved"], 1)

    def test_short_and_merged_translations_do_not_trigger_retries(self):
        for source, result in [
            ("We checked both readings. The water level increased during the observation period. "
             "The temperature remained stable throughout the entire experiment.",
             "已核对两读数且观测期水位上升而全程恒温。"),
            ("This is an implementation of the attention mechanism for the translation task.",
             "注意力译法"),
            ("We used the state of the art package.", "采用 state of the art 软件包。"),
            ("natural language processing", "NLP"),
            ("state of the art", "state of the art"),
        ]:
            with self.subTest(result=result), patch.object(r, "_index", return_value=result) as first, \
                    patch.object(r.bing_edge, "translate") as edge:
                self.assertEqual(self.pool.translate(self.client, source), result)
                first.assert_called_once()
                edge.assert_not_called()
        self.assertEqual(self.pool.counts["unresolved"], 0)

    def test_style_spanning_sentences_not_cut(self):
        text = "<style id='1'>The method works well. The algorithm reduces costs.</style>"
        self.assertEqual(sentences(text), [text])

    def test_first_long_timeout_switches_following_short_requests(self):
        with patch.object(r, "_index", side_effect=[TimeoutError, "中文"]) as index, patch.object(
                r.bing_edge, "translate", return_value="译文" * 150):
            self.pool.translate(self.client, "The model works well " * 57)
            self.assertGreaterEqual(index.call_args.args[2][1], 20)
            with patch.object(r.time, "time", return_value=r.time.time() + 90):
                self.assertEqual(self.pool.translate(self.client, "test"), "译文" * 150)
            index.assert_called_once()

    def test_primary_and_standalone_share_one_cooldown(self):
        other = r.Gate(self.path)
        with patch.object(r.time, "time", return_value=1000) as clock, \
                patch.object(r.time, "sleep", side_effect=AssertionError("unexpected wait")):
            ticket, _ = self.gate.acquire(r.INDEX, 3, primary=True)
            self.gate.finish(r.INDEX, ticket, "HTTP-429")
            clock.return_value += 2
            self.assertIsNone(other.acquire(r.INDEX, 5)[0])
            self.assertIsNone(other.acquire(r.INDEX, 3, primary=True)[0])
            clock.return_value += 30
            probe, _ = other.acquire(r.INDEX, 5)
            self.assertIsNotNone(probe)
            self.assertIsNone(self.gate.acquire(r.INDEX, 3, primary=True)[0])

    def test_token_window_shared_by_jobs_and_expires(self):
        other = r.Gate(self.path)
        with patch.object(r.time, "time", return_value=1000) as clock:
            self.gate.record_tokens(100001)
            self.assertEqual(other.acquire(r.INDEX, 3, primary=True), (None, "TPM"))
            self.assertIsNotNone(other.acquire(r.EDGE, 2)[0])
            clock.return_value += 61
            self.assertIsNotNone(other.acquire(r.INDEX, 3, primary=True)[0])

    def test_recover_after_short_outage_once_per_input(self):
        with patch.object(r.time, "time", return_value=1000) as clock, \
                patch.object(r.time, "sleep", side_effect=lambda delay: setattr(clock, "return_value", clock.return_value + delay)), \
                patch.object(r, "_index", side_effect=[TimeoutError, "模型架构"]) as primary, \
                patch.object(r.bing_edge, "translate", side_effect=TimeoutError) as edge:
            self.assertEqual(self.pool.translate(self.client, "Model Architecture"), "模型架构")
            self.assertEqual((primary.call_count, edge.call_count), (2, 1))
            self.assertEqual(self.pool.counts["repaired"], 1)
            self.assertEqual(self.pool.recovery_wait, 12)

    def test_long_paragraph_groups_and_accounts_for_all_chunks(self):
        text = "We reviewed the accuracy of all test cases. " * 42
        response = Mock(status_code=200)
        response.json.return_value = {"usage": {"total_tokens": 50001},
                                      "choices": [{"message": {"content": "我们核对了所有测试的准确率。" * 20}}]}
        self.client.session = Mock()
        self.client.session.post.return_value = response
        with patch.object(r.bing_edge, "translate", return_value="我们核对了所有测试的准确率。" * 2) as bing:
            result = self.pool.translate(self.client, text)
        self.assertEqual(result.count("准确率"), 42)
        self.assertEqual(self.client.session.post.call_count, 2)
        self.assertEqual(bing.call_count, 1)

    def test_warmup_stops_after_three_rounds_and_honors_retry_after(self):
        warmer = AssetWarmup()
        with patch.object(warmer, "_run", side_effect=AssetWarmupError("HTTP 429 Retry-After: 12")) as run, \
                patch.object(warmer, "_wait_retry") as wait:
            with self.assertRaisesRegex(AssetWarmupError, "HTTP 429"):
                warmer.prepare(Path(sys.executable), {})
        self.assertIsNone(warmer._ready_key)
        self.assertEqual(run.call_count, 3)
        self.assertEqual([c.args[0] for c in wait.call_args_list], [12, 15])

    def test_warmup_resumes_after_real_child_timeout(self):
        warmer = AssetWarmup()
        launch = subprocess.Popen
        attempts = iter(["print('httpx.ReadTimeout: timed out'); exit(1)", "print('ready')"])
        with patch("utils.asset_warmup.subprocess.Popen",
                   side_effect=lambda *a, **kw: launch([sys.executable, '-c', next(attempts)], **kw)) as run, \
                patch.object(warmer, "_wait_retry", create=True) as wait:
            warmer.prepare(Path(sys.executable), os.environ.copy())
            warmer.prepare(Path(sys.executable), os.environ.copy())
        self.assertEqual(run.call_count, 2)
        self.assertEqual(wait.call_count, 1)

    def test_warmup_cancel_and_permanent_errors(self):
        warmer = AssetWarmup()
        for msg in ("PermissionError", "ModuleNotFoundError", "CERTIFICATE_VERIFY_FAILED", "No space left on device"):
            with patch.object(warmer, "_run", side_effect=AssetWarmupError("ReadTimeout\n" + msg)) as run:
                with self.assertRaises(AssetWarmupError):
                    warmer.prepare(Path(sys.executable), {})
                self.assertEqual(run.call_count, 1)
        with patch.object(warmer, "_run", side_effect=AssetWarmupError("HTTP 503")), \
                patch.object(warmer, "_wait_retry", side_effect=TaskCancelledError("stop"), create=True):
            with self.assertRaises(TaskCancelledError):
                warmer.prepare(Path(sys.executable), {})
        self.assertIsNone(warmer._ready_key)
