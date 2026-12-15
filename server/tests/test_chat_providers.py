import json
from pathlib import Path
import toml
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch, Mock

from utils.config import Config
from utils.chat_providers import BASE, INDEX, GO, install_provider


class ProviderTest(unittest.TestCase):
    def test_provider_config_isolation(self):
        def config(service, **api):
            return Config(dict(engine="pdf2zh_next", next_service=service, qps=20, llm_api=api))
        free = config(INDEX, apiKey="unrelated", apiUrl="https://example.com")
        self.assertEqual(free.llm_api["apiKey"], "index")
        self.assertEqual(free.llm_api["apiUrl"], BASE[INDEX])
        self.assertEqual(free.qps, 1)
        with self.assertRaises(ValueError):
            config(GO)
        with self.assertRaises(ValueError):
            config(GO, apiKey="sample", model="glm-5.3", apiUrl="https://example.com")
        go = config(GO, apiKey="example", model="glm-5.3")
        self.assertEqual(go.llm_api["apiUrl"], BASE[GO])
        self.assertEqual(go.engine_service, "openai")
        self.assertEqual(config(INDEX, apiType="openai-compatible", configMode="replace",
            model="custom", apiUrl="https://example.com").engine_service, "openaicompatible")

    def test_headers_scoped_to_job(self):
        class Translator:
            def __init__(self, service):
                self.options = {}
                self.model = "deepseek-v4.1-flash"
                self.client = Mock(base_url=BASE[service])
                self.client.with_options.side_effect = lambda **kw: kw['default_headers']
            def add_cache_impact_parameters(self, *args):
                pass

        mod = SimpleNamespace(OpenAITranslator=Translator)
        with patch.dict(sys.modules, {"pdf2zh_next.translator.translator_impl.openai": mod}):
            original = Translator.__init__
            sessions = []
            for service in (GO, INDEX, GO):
                restore = install_provider(service)
                try:
                    t = Translator(service)
                    if service == GO:
                        self.assertIn("Zotero-PDF2zh", t.client["User-Agent"])
                        session = t.client["x-opencode-session"]
                        self.assertEqual(session, Translator(GO).client["x-opencode-session"])
                        self.assertEqual(t.options["extra_body"]["thinking"]["type"], "disabled")
                        sessions.append(session)
                    else:
                        self.assertNotIn("x-opencode-session", t.client)
                        self.assertEqual(t.options["temperature"], 0.0)
                        self.assertEqual(t.options["max_tokens"], 4096)
                        self.assertFalse(t.options["stream"])
                        self.assertFalse(t.options["extra_body"]["chat_template_kwargs"]["enable_thinking"])
                finally:
                    restore()
                self.assertIs(original, Translator.__init__)
            self.assertNotEqual(*sessions)

    def test_go_reasoning_through_runner(self):
        from utils.chat_providers import FLAG, parse_provider, go_options
        from utils.table_runtime import prepare_table_runtime_command
        for choice, expected in [
            ("provider", {}), ("disabled", {"thinking": {"type": "disabled"}}),
            ("max", {"thinking": {"type": "enabled"}, "reasoning_effort": "max"}),
        ]:
            config = Config(dict(engine="pdf2zh_next", next_service=GO, llm_api=dict(
                model="deepseek-v4-pro", apiKey="sample", extraData={"go_reasoning": choice})))
            cmd = prepare_table_runtime_command(["python", "-m", "pdf2zh_next", "--openai",
                                                 FLAG, config.chat_provider])
            service, actual = parse_provider(cmd[cmd.index(FLAG)+1])
            self.assertEqual(service, GO)
            self.assertEqual(go_options(config.llm_api["model"], actual), expected)
        self.assertEqual(go_options("glm-5.3", "low"), {"reasoning_effort": "low"})
        for invalid in ["opencode-go:bogus", "index-translate:high", "opencode-go:"]:
            with self.assertRaises(ValueError):
                parse_provider(invalid)

    def test_go_runtime_isolated_generation_options(self):
        from utils.chat_providers import generation_options
        extra = dict(temperature=0, top_p=0.7, top_k=30, presence_penalty=-0.1,
                     frequency_penalty=0.5, max_tokens=2048, seed=0, stop=["END", "DONE"])
        c = Config(dict(engine="pdf2zh_next", next_service=GO, llm_api=dict(
            model="deepseek-v4.1-flash", apiKey="example", extraData=dict(
                extra, openai_timeout="45", openai_enable_json_mode=False, go_reasoning="low"))))
        sample = Path(__file__).resolve().parents[1] / "config/config.toml.example"
        with c.runtime_config_file(str(sample)) as path:
            settings = toml.load(path)["openai_detail"]
            self.assertEqual(settings["openai_timeout"], "45.0")
            self.assertIs(settings["openai_enable_json_mode"], False)
            sidecar = Path(path).with_suffix(".go.json")
            self.assertEqual(json.loads(sidecar.read_text()), extra)
            self.assertNotIn("END", c.chat_provider)
        self.assertFalse(sidecar.exists())
        for invalid in [dict(model="other"), dict(top_p=2), dict(seed=1.5),
                        dict(stop=[]), dict(temperature="nan"), dict(max_tokens=-1)]:
            with self.assertRaises(ValueError):
                generation_options(invalid)
