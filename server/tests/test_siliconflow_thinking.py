"""Native SiliconFlow defaults must reach the API, even after an upgrade."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import toml

from utils.config import Config


ENABLE = 'siliconflow_enable_thinking'
SEND = 'siliconflow_send_enable_thinking_param'
MODEL = 'deepseek-ai/DeepSeek-V4-Flash'


class SiliconFlowThinkingTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.folder / 'config.toml'
        self.original = toml.dumps({
            'siliconflow_detail': {
                'siliconflow_api_key': 'offline-test',
                ENABLE: False, SEND: False,
            },
            'term_siliconflow': True,
            'term_siliconflow_detail': {
                'term_siliconflow_api_key': 'offline-test',
                'term_' + ENABLE: False, 'term_' + SEND: False,
            },
        })
        self.path.write_text(self.original, encoding='utf-8')

    def runtime(self, service='silicon', **api):
        config = Config({'engine': 'pdf2zh_next', 'next_service': service, 'llm_api': api})
        with config.runtime_config_file(self.path) as runtime:
            result = toml.load(runtime)
        self.assertEqual(self.path.read_text(encoding='utf-8'), self.original)
        return result

    def test_template_and_upgrade_send_false_for_translation_and_terms(self):
        template = toml.load(Path(__file__).resolve().parents[1] / 'config' / 'config.toml.example')
        for settings in (template, self.runtime(), self.runtime('siliconflow')):
            for prefix in ('', 'term_'):
                detail = settings[prefix + 'siliconflow_detail']
                self.assertIs(detail[prefix + ENABLE], False)
                self.assertIs(detail[prefix + SEND], True)
        self.assertEqual(self.runtime()['siliconflow_detail']['siliconflow_api_key'], 'offline-test')

    def test_explicit_opt_in_and_provider_default_are_request_scoped(self):
        for extra, enabled, send in (
            ({ENABLE: True}, True, True),
            ({ENABLE: 'true', SEND: 'true'}, True, True),
            ({ENABLE: 'false', SEND: 'false'}, False, False),
            ({ENABLE: '', SEND: ''}, False, True),
            ({}, False, True),
        ):
            with self.subTest(extra=extra):
                detail = self.runtime(configMode='replace', extraData=extra)['siliconflow_detail']
                self.assertIs(detail[ENABLE], enabled)
                self.assertIs(detail[SEND], send)

    def test_saved_opt_in_only_applies_to_legacy_partial_requests(self):
        self.original = toml.dumps({'siliconflow_detail': {ENABLE: True, SEND: True}})
        self.path.write_text(self.original, encoding='utf-8')
        self.assertIs(self.runtime()['siliconflow_detail'][ENABLE], True)
        self.assertIs(self.runtime(configMode='replace')['siliconflow_detail'][ENABLE], False)
        self.assertIs(self.runtime(extraData={ENABLE: 'false'})['siliconflow_detail'][ENABLE], False)

    def test_other_services_do_not_receive_siliconflow_fields(self):
        for service, section, api in (
            ('siliconflowfree', 'siliconflowfree_detail', {}),
            ('silicon', 'openaicompatible_detail', dict(
                apiType='openai-compatible', configMode='replace',
                apiUrl='https://example.test/v1', model=MODEL,
            )),
            ('deepseek', 'deepseek_detail', {}),
        ):
            settings = self.runtime(service, **api)
            self.assertNotIn(ENABLE, settings[section])
            self.assertNotIn(SEND, settings[section])
            self.assertIs(settings['siliconflow_detail'][SEND], False)

    @unittest.skipUnless(importlib.util.find_spec('pdf2zh_next'), 'requires pdf2zh_next')
    def test_wire_json_for_both_upstream_translation_methods(self):
        # Use the real adapter and OpenAI serializer. Intercept before network I/O.
        self.enterContext(patch.dict(os.environ, HOME=str(self.folder), USERPROFILE=str(self.folder)))
        from openai import _base_client
        from pdf2zh_next.config.cli_env_model import CLIEnvSettingsModel
        from pdf2zh_next.translator.translator_impl.siliconflow import SiliconFlowTranslator

        # OpenAI SDK versions use either httpx or httpx2.
        http = getattr(_base_client, 'httpx2', None) or _base_client.httpx
        requests = []

        def intercept(request, **kwargs):
            requests.append(json.loads(request.content))
            return http.Response(200, request=request, json={
                'choices': [{'message': {'role': 'assistant', 'content': 'translated'}}],
            })

        self.enterContext(patch('pdf2zh_next.translator.base_translator.TranslationCache'))
        for extra, expected in (({}, False), ({ENABLE: 'true'}, True), ({SEND: 'false'}, None)):
            with self.subTest(extra=extra):
                detail = self.runtime(
                    configMode='replace', model=MODEL, apiKey='offline-test',
                    apiUrl='https://example.test/v1', extraData=extra,
                )['siliconflow_detail']
                settings = CLIEnvSettingsModel(
                    siliconflow=True, siliconflow_detail=detail,
                ).to_settings_model()
                translator = SiliconFlowTranslator(settings, None)
                requests.clear()
                with translator.client, patch.object(translator.client._client, 'send', side_effect=intercept):
                    translator.do_translate('example')
                    translator.do_llm_translate('example')
                self.assertEqual(len(requests), 2)
                for body in requests:
                    self.assertEqual(body['model'], MODEL)
                    if expected is None:
                        self.assertNotIn('enable_thinking', body)
                    else:
                        self.assertIs(body['enable_thinking'], expected)
