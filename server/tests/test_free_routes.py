"""No public endpoints or engine dependencies are required by these tests."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import toml
from utils import free_routes as routes
from utils.config import Config
from utils.chat_providers import FLAG
from utils.table_runtime import prepare_table_runtime_command


class HttpError(Exception):
    def __init__(self, code, after=""):
        self.response = NS(status_code=code, headers={"Retry-After": after})


class FreeRoutesTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.db = Path(d.name) / "state"
        self.pool = routes.Hybrid(routes.Gate(self.db))
        self.client = NS(session=Mock(), lang_in="en", lang_out="zh-Hans")
        self.modules = patch.dict(sys.modules, {
            'requests': NS(HTTPError=HttpError, Timeout=TimeoutError, ConnectionError=ConnectionError),
            'pdf2zh_next.translator.translator_impl.google': NS(remove_control_characters=str.strip),
        })
        self.modules.start()
        self.addCleanup(self.modules.stop)

    def test_job_config_is_keyless_and_isolated(self):
        sample = Path(__file__).resolve().parents[1] / "config/config.toml.example"
        cfg = Config(dict(engine="pdf2zh_next", next_service="hybrid-free", qps=99,
                          poolSize=99, disableGlossary=False, saveGlossary=True,
                          hybridUseGLM=True, llm_api=dict(service='zhipu', model='other', apiKey='private', apiUrl='http://localhost')))
        self.assertEqual((cfg.engine_service, cfg.qps, cfg.pool_size), ("bing", 3, 3))
        self.assertFalse(cfg.llm_api["apiKey"])
        with cfg.runtime_config_file(str(sample)) as path:
            data = toml.load(path)
            self.assertTrue(data["translation"]["no_auto_extract_glossary"])
            self.assertEqual(data["translation"]["pool_max_workers"], 3)
            self.assertEqual(data["translation"]["glossaries"], "null")
            self.assertFalse(any(v is True for k,v in data.items() if k.startswith("term_")))
        for route, engine in routes.ROUTES.items():
            cmd = ["python", "-m", "pdf2zh_next", "file.pdf", engine, FLAG, route]
            self.assertEqual(prepare_table_runtime_command(cmd)[-4:], [FLAG, route, "file.pdf", engine])
            with self.assertRaises(ValueError):
                prepare_table_runtime_command(cmd + [routes.bing_edge.FLAG])

    def test_429_shared_across_jobs_and_only_one_recovery_probe(self):
        gate = routes.Gate(self.db)
        with patch.object(routes.time, "time", return_value=1234) as clock:
            first, _ = gate.acquire("service", 1)
            clock.return_value += 2
            late, _ = gate.acquire("service", 1)
            gate.finish("service", first, "HTTP-429", 600)
            gate.finish("service", late)
            clock.return_value += 550
            self.assertEqual(self.pool.gate.acquire("service", 1), (None, "HTTP-429"))
            clock.return_value += 51
            probe, _ = gate.acquire("service", 1)
            self.assertIsNotNone(probe)
            self.assertIsNone(self.pool.gate.acquire("service", 1)[0])
            gate.finish("service", probe)
            clock.return_value += 2
            self.assertIsNotNone(gate.acquire("service", 1)[0])

    def test_fallback_sends_only_original_text_and_no_api_key(self):
        source = "The value {v1} is constant."
        response = Mock(status_code=200)
        response.json.return_value = [{"translations":[{"text":"数值 {v1} 为常量。"}]}]
        self.client.session.post.side_effect = [HttpError(429, "900"), response]
        self.assertIn("{v1}", self.pool.translate(self.client, source))
        a, b = self.client.session.post.call_args_list
        self.assertFalse(a.kwargs["json"]["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(b.kwargs["json"], [source])
        self.assertNotIn("headers", b.kwargs)
        self.assertEqual(self.pool.gate.acquire(routes.INDEX, 1), (None, "HTTP-429"))

    def test_timeout_and_two_failures_do_not_retry_forever(self):
        self.client.session.post.side_effect = [TimeoutError(), HttpError(503), TimeoutError()]
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, "HybridFreeUnavailable Bilibili=timeout Bing=HTTP-503"):
                self.pool.translate(self.client, "paper")
        self.assertEqual(self.client.session.post.call_count, 2)

    def test_timeout_cooldown_and_recovery(self):
        with patch.object(routes, "_index", side_effect=[TimeoutError(), "恢复"]) as primary, patch.object(
                routes.bing_edge, "translate", return_value="补译"):
            self.assertEqual(self.pool.translate(self.client, "first"), "补译")
            self.assertEqual(self.pool.translate(self.client, "second"), "补译")
            self.assertEqual(primary.call_count, 1)
            self.pool.cooldown.clear()
            self.assertEqual(self.pool.translate(self.client, "third"), "恢复")
            self.assertEqual(primary.call_args.args[2], (2, 8))

    def test_bare_429_skips_next_paragraph_without_sleeping(self):
        with patch.object(routes, "_index", side_effect=HttpError(429)) as primary, patch.object(
                routes.bing_edge, "translate", return_value="补译"):
            for text in ("one", "two"):
                self.assertEqual(self.pool.translate(self.client, text), "补译")
            self.assertEqual(primary.call_count, 1)

    def test_deadline_includes_stalled_connection(self):
        from threading import Event
        from time import monotonic
        stop = Event()
        try:
            with patch.object(routes, "REMOTE_LIMIT", .06), patch.object(
                    routes, "_index", side_effect=lambda *args: stop.wait(3)), patch.object(
                    routes.bing_edge, "translate", return_value="补译"):
                start = monotonic()
                self.assertEqual(self.pool.translate(self.client, "paper"), "补译")
                self.assertLess(monotonic() - start, .9)
        finally:
            stop.set()

    def test_stopped_local_model_is_skipped_before_admission(self):
        from utils import hymt_translator
        job = routes.Hybrid(self.pool.gate, local=True)
        marker = self.db.parent / "memory"
        marker.touch()
        with patch.dict("os.environ", ZOTERO_HY_PRESSURE=str(marker)), patch.object(
                routes, "_index", side_effect=TimeoutError()), patch.object(
                hymt_translator, "translate") as local, patch.object(job, "_edge", return_value="相关工作"):
            self.assertEqual(job.translate(self.client, "Related Work"), "相关工作")
            local.assert_not_called()
            self.assertEqual(job.counts[routes.EDGE], 1)

    def test_optional_services_and_model(self):
        from utils import hymt_translator
        job = routes.Hybrid(self.pool.gate, glm_key="fixture", local=True)
        response = Mock(status_code=200)
        response.json.return_value = {"choices":[{"message":{"content":"Related Work"}}]}
        with patch.object(routes, "_index", side_effect=TimeoutError()), patch.object(
                sys.modules["requests"], "post", return_value=response, create=True) as post, patch.object(
                hymt_translator, "translate", return_value="相关工作") as local:
            self.assertEqual(job.translate(self.client, "Related Work"), "相关工作")
            self.assertEqual(post.call_args.kwargs["json"]["model"], "glm-4.7-flash")
            self.assertEqual(post.call_args.kwargs["json"]["thinking"], {"type":"disabled"})
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
            local.assert_called_once_with("Related Work", "zh-Hans", [])
            self.client.session.post.assert_not_called()

    def test_reject_omissions(self):
        for text, result in [
                ("Model evaluation results", "Model evaluation results"),
                ("We tested the model. Accuracy increased by 5%.", "我们测试了模型。 Accuracy increased by 5%."),
                ("We tested the model. Accuracy increased by 5%.", "我们测试了模型。")]:
            with self.assertRaises(routes.InvalidResult):
                routes._validate(text, result, self.client)
        routes._validate("We tested the model. Accuracy increased by 5%.", "我们测试了模型。准确率提高了5%。", self.client)

    def test_invalid_result_is_not_cached_as_success(self):
        source = "The water level increased during the observation period."
        with patch.object(routes, "_index", return_value=source), \
                patch.object(routes.bing_edge, "translate", return_value=source):
            with self.assertRaisesRegex(RuntimeError, "Bilibili=invalid Bing=invalid"):
                self.pool.translate(self.client, source)
            self.assertEqual(self.pool.counts["unresolved"], 1)
        for item in ("NASA", "1234", "Alice Brown", "{v2}", "x = y"):
            self.assertEqual(routes._validate(item, item, self.client), item)

    def test_edge_mixed_language_recovered_by_sentence(self):
        source = "We checked both readings. The water level increased during the observation period."
        partial = "我们检查了两个读数。 The water level increased during the observation period."
        with patch.object(routes, "_index", side_effect=TimeoutError()), \
                patch.object(routes.bing_edge, "translate", side_effect=[partial, "我们检查了两个读数。", "观测期间水位上升。"]) as bing:
            self.assertEqual(self.pool.translate(self.client, source), "我们检查了两个读数。 观测期间水位上升。")
            self.assertEqual(bing.call_count, 3)

    def test_denied_not_forwarded(self):
        self.client.session.post.side_effect = HttpError(403)
        with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            self.pool.translate(self.client, "paper")
        self.assertEqual(self.client.session.post.call_count, 1)

    def test_placeholder_loss_rejected_on_both_routes(self):
        with patch.object(routes, '_index', return_value="bad"), \
                patch.object(routes.bing_edge, 'translate', return_value="also bad"):
            with self.assertRaisesRegex(RuntimeError, "Bilibili=invalid Bing=invalid"):
                self.pool.translate(self.client, "<style id='4'>text</style> {v1}")

    def test_standalone_index_shares_429_without_forwarding(self):
        client = Mock()
        create = client.chat.completions.create
        create.side_effect = HttpError(429, "660")
        with patch.dict(sys.modules, {"openai": NS(RateLimitError=HttpError)}), \
                patch.object(routes, "_shared_gate", return_value=self.pool.gate):
            routes.limit_index_client(client)
            with self.assertRaisesRegex(RuntimeError, "HTTP 429"):
                client.chat.completions.create(model="test")
            with self.assertRaisesRegex(RuntimeError, "cooldown: HTTP 429"):
                client.chat.completions.create(model="test")
            create.assert_called_once()
            with patch.object(routes.bing_edge, "translate", return_value="译文") as edge:
                self.assertEqual(self.pool.translate(self.client, "paper"), "译文")
                edge.assert_called_once()
            self.client.session.post.assert_not_called()

    def test_google_http_and_parse_failures(self):
        self.client.endpoint = "https://translate.google.com/m"
        self.client.headers = {}
        get = self.client.session.get
        get.return_value = NS(status_code=429)
        with self.assertRaisesRegex(RuntimeError, "Google HTTP 429"):
            routes._google(self.client, "test")
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.kwargs["timeout"], (6, 30))
        get.return_value = NS(status_code=200, text="<html>no translation</html>")
        with self.assertRaisesRegex(RuntimeError, "GoogleInvalidResponse"):
            routes._google(self.client, "test")
        get.return_value.text = '<div class="result-container">A &amp; B</div>'
        self.assertEqual(routes._google(self.client, "test"), "A & B")
