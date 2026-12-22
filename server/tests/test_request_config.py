"""Provider switches must not inherit fields or credentials from another job."""
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch

import toml
from utils.config import Config
from utils.config_migration import migrate_config_file


class RequestConfigTest(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(redirect_stdout(StringIO()))

    def config(self, engine='pdf2zh_next', name='Research Gateway', extra=None, **kwargs):
        api = dict(apiType='openai-compatible', configMode='replace', apiUrl='https://example.test/v1',
                   apiKey='test-key', model='test-model', extraData=extra or {})
        api.update(kwargs)
        return Config(dict(engine=engine, service=name, next_service=name, llm_api=api))

    def source(self, engine):
        path = Path(self.directory) / ('settings.json' if engine == 'pdf2zh' else 'settings.toml')
        if engine == 'pdf2zh':
            data = {'translators': [{'name': 'openailiked', 'envs': {'OPENAILIKED_API_KEY': 'old-secret', 'old_field': 3}}]}
            path.write_text(json.dumps(data))
        else:
            path.write_text(toml.dumps({'openaicompatible_detail': {
                'openai_compatible_api_key': 'old-secret', 'openai_compatible_timeout': 99,
                'openai_compatible_enable_json_mode': True, 'old_field': 3}}))
        return path

    def provider(self, path, engine):
        if engine == 'pdf2zh':
            return json.loads(Path(path).read_text())['translators'][0]['envs']
        return toml.load(path)['openaicompatible_detail']

    def test_keyless_services_keep_worker_and_output_settings(self):
        for service in ("bing", "google"):
            with self.subTest(service=service):
                config = Config(dict(engine="pdf2zh_next", next_service=service,
                                     poolSize=2, translateTableText=True))
                with config.runtime_config_file(self.source("pdf2zh_next")) as path:
                    data = toml.load(path)
                    self.assertEqual(data["translation"]["pool_max_workers"], 2)
                    self.assertFalse(data["pdf"]["translate_table_text"])
                    self.assertEqual(config.table_mode, "fixed")
                    self.assertTrue(config.table_mode_inferred)
                    self.assertEqual(config.pool_size, 0)

    def test_five_extra_fields_then_two_and_then_empty(self):
        for engine in ('pdf2zh', 'pdf2zh_next'):
            with self.subTest(engine=engine):
                path = self.source(engine)
                first = {f'field{i}': i for i in range(5)}
                self.config(engine, extra=first).update_config_file(path)
                self.config(engine, extra={'field0': False, 'field1': 0}).update_config_file(path)
                detail = self.provider(path, engine)
                self.assertIs(detail['field0'], False)
                self.assertEqual(detail['field1'], 0)
                for key in ('field2', 'field3', 'field4', 'old_field', 'openai_compatible_timeout', 'openai_compatible_enable_json_mode'):
                    self.assertNotIn(key, detail)
                self.config(engine, extra={}).update_config_file(path)
                self.assertFalse(any(key.startswith('field') for key in self.provider(path, engine)))

    def test_empty_key_does_not_reuse_saved_credential(self):
        for engine in ('pdf2zh', 'pdf2zh_next'):
            path = self.source(engine)
            key = 'OPENAILIKED_API_KEY' if engine == 'pdf2zh' else 'openai_compatible_api_key'
            config = self.config(engine, apiKey='')
            self.assertIsNone(config.detect_saved_credential_reuse(path))
            with config.runtime_config_file(path) as runtime:
                self.assertEqual(self.provider(runtime, engine)[key], '')

    def test_builtin_provider_replaces_optional_fields_too(self):
        path = Path(self.directory) / 'openai.toml'
        path.write_text(toml.dumps({'openai_detail': {'openai_api_key': 'old-secret',
            'openai_temperature': 0.8, 'openai_send_temprature': True, 'openai_enable_json_mode': True}}))
        config = Config({'engine': 'pdf2zh_next', 'next_service': 'openai', 'llm_api': {
            'configMode': 'replace', 'apiKey': 'new-key', 'model': 'model', 'extraData': {}}})
        config.update_config_file(path)
        self.assertEqual(toml.load(path)['openai_detail'], {'openai_api_key': 'new-key', 'openai_model': 'model', 'openai_base_url': ''})

    def test_openai_defaults_only_apply_to_new_settings(self):
        path = Path(self.directory) / "config.toml"
        template = Path(__file__).resolve().parents[1] / "config/config.toml.example"
        path.with_name("config.toml.example").write_bytes(template.read_bytes())
        fields = ("openai", "term_openai")
        migrate_config_file(path)
        data = toml.load(path)
        for prefix in fields:
            self.assertEqual(data[prefix + "_detail"][prefix + "_model"], "gpt-6-luna")
        old = {prefix + "_detail": {prefix + "_model": "gpt-4o-mini"} for prefix in fields}
        path.write_text(toml.dumps(old))
        migrate_config_file(path)
        updated = toml.load(path)
        for prefix in fields:
            self.assertEqual(updated[prefix + "_detail"][prefix + "_model"], "gpt-4o-mini")

    def test_luna_runtime_temperature(self):
        path = Path(self.directory) / "openai.toml"
        path.write_text(toml.dumps({"term_openai_detail": {
            "term_openai_model": "gpt-6-luna", "term_openai_send_temprature": True,
            "term_openai_temperature": "0.3"}}))
        original = path.read_bytes()
        for url, send in [("https://api.openai.com/v1", False), ("https://example.test/v1", True)]:
            config = Config({"engine": "pdf2zh_next", "next_service": "openai", "llm_api": {
                "configMode": "replace", "apiKey": "fake", "apiUrl": url, "model": "gpt-6-luna",
                "extraData": {"openai_temperature": "0.3", "openai_send_temperature": True}}})
            with config.runtime_config_file(path) as tmp:
                data = toml.load(tmp)
                self.assertEqual(data["openai_detail"]["openai_send_temprature"], send)
                self.assertFalse(data["term_openai_detail"]["term_openai_send_temprature"])
            self.assertEqual(original, path.read_bytes())

    def test_parallel_jobs_keep_independent_settings_and_cleanup(self):
        for engine in ('pdf2zh', 'pdf2zh_next'):
            path = self.source(engine)
            before = path.read_bytes()
            barrier = Barrier(2)
            def job(name):
                config = self.config(engine, name=name, apiKey=name)
                with config.runtime_config_file(path) as runtime:
                    barrier.wait(timeout=5)
                    contents = Path(runtime).read_text()
                    self.assertIn(name, contents)
                    other = 'secret-b' if name == 'secret-a' else 'secret-a'
                    self.assertNotIn(other, contents)
                    return runtime
            with ThreadPoolExecutor(max_workers=2) as executor:
                paths = list(executor.map(job, ['secret-a', 'secret-b']))
            self.assertNotEqual(*paths)
            self.assertTrue(all(not Path(p).exists() for p in paths))
            self.assertEqual(path.read_bytes(), before)

    def test_failed_engine_still_cleans_private_config(self):
        path = self.source('pdf2zh_next')
        with self.assertRaises(RuntimeError):
            with self.config().runtime_config_file(path) as runtime:
                raise RuntimeError('engine failure')
        self.assertFalse(Path(runtime).exists())

    def test_legacy_partial_request_preserves_manually_saved_defaults(self):
        path = self.source('pdf2zh_next')
        config = Config({'engine': 'pdf2zh_next', 'next_service': 'openailiked'})
        with config.runtime_config_file(path) as runtime:
            self.assertEqual(self.provider(runtime, 'pdf2zh_next')['openai_compatible_api_key'], 'old-secret')
            self.assertEqual(self.provider(runtime, 'pdf2zh_next')['openai_compatible_timeout'], 99)

    def test_unknown_name_requires_explicit_interface(self):
        with self.assertRaises(ValueError):
            Config({'engine': 'pdf2zh_next', 'next_service': 'misspelled-service'})
        self.assertEqual(self.config().engine_service, 'openaicompatible')
        self.assertEqual(self.config('pdf2zh').engine_service, 'openailiked')

    def test_runtime_settings_are_accepted_by_real_next_engine(self):
        try:
            from pdf2zh_next.config.translate_engine_model import OpenAICompatibleSettings
        except ImportError:
            self.skipTest("pdf2zh-next integration runtime is not installed")
        path = self.source('pdf2zh_next')
        config = self.config(extra={'openai_compatible_enable_json_mode': False})
        with config.runtime_config_file(path) as runtime:
            settings = OpenAICompatibleSettings(**self.provider(runtime, 'pdf2zh_next'))
            settings.validate_settings()
            self.assertEqual(settings.openai_compatible_api_key, 'test-key')
            self.assertEqual(settings.openai_compatible_model, 'test-model')
            self.assertIs(settings.openai_compatible_enable_json_mode, False)
            self.assertIsNone(settings.openai_compatible_timeout)

    def test_null_credentials_are_cleared_and_invalid_field_types_fail_early(self):
        path = self.source('pdf2zh_next')
        with self.config(apiKey=None).runtime_config_file(path) as runtime:
            self.assertEqual(self.provider(runtime, 'pdf2zh_next')['openai_compatible_api_key'], '')
        with self.assertRaisesRegex(ValueError, 'apiKey'):
            self.config(apiKey=123)

    def test_both_engines_write_a_side_by_side_pdf(self):
        import pymupdf
        import server
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        translator.cropper = server.Cropper()
        folder = Path(self.directory)
        alternating = folder / 'paper-dual.pdf'
        with pymupdf.open() as document:
            for label in ('ORIGINAL', 'TRANSLATED'):
                page = document.new_page(width=200, height=100)
                page.insert_text((20, 50), label, fontsize=12)
            document.save(alternating)
        legacy = SimpleNamespace(
            engine='pdf2zh', babeldoc=False, trans_first=False,
            dual_source_trans_first=False, dual_mode='LR',
        )
        stitched = Path(translator._write_side_by_side(str(alternating), legacy, 'pdf2zh', 'TB'))
        with pymupdf.open(stitched) as document:
            self.assertEqual(len(document), 1)
            original = document[0].search_for('ORIGINAL')[0]
            translated = document[0].search_for('TRANSLATED')[0]
            self.assertLess(original.x0, translated.x0)

        side_by_side = folder / 'paper.zh.dual.pdf'
        with pymupdf.open() as document:
            page = document.new_page(width=400, height=100)
            page.insert_text((20, 50), 'SIDE', fontsize=12)
            document.save(side_by_side)
        babeldoc = SimpleNamespace(
            engine='pdf2zh', babeldoc=True, trans_first=False, dual_mode='TB',
        )
        self.assertEqual(server.PDFTranslator._default_dual_mode(babeldoc), 'LR')
        copied = Path(translator._write_side_by_side(str(side_by_side), babeldoc, 'pdf2zh'))
        self.assertEqual(copied.name, 'paper.zh.compare.pdf')
        self.assertEqual(copied.read_bytes(), side_by_side.read_bytes())

        newer = SimpleNamespace(engine='pdf2zh_next', babeldoc=False, dual_mode='LR')
        self.assertEqual(server.PDFTranslator._default_dual_mode(newer), 'LR')

        wide = folder / 'wide.LR_dual.pdf'
        with pymupdf.open() as document:
            page = document.new_page(width=400, height=100)
            page.insert_text((20, 50), 'LEFT', fontsize=12)
            page.insert_text((220, 50), 'RIGHT', fontsize=12)
            document.save(wide)
        split = Path(translator._ensure_dual_layout(str(wide), babeldoc, 'TB', 'LR'))
        with pymupdf.open(split) as document:
            self.assertEqual(len(document), 2)
            self.assertEqual(len(document[0].search_for('LEFT')), 1)
            self.assertEqual(document[0].search_for('RIGHT'), [])
            self.assertEqual(len(document[1].search_for('RIGHT')), 1)
        stitched_back = Path(translator._ensure_dual_layout(str(alternating), legacy, 'LR', 'TB'))
        with pymupdf.open(stitched_back) as document:
            self.assertEqual(len(document), 1)
            self.assertLess(
                document[0].search_for('ORIGINAL')[0].x0,
                document[0].search_for('TRANSLATED')[0].x0,
            )

    def test_published_results_keep_their_names_and_replace_older_copies(self):
        import server
        output = Path(self.directory) / 'translated'
        output.mkdir()
        previous = output / 'paper.zh-CN.mono.pdf'
        previous.write_bytes(b'old')
        workspace = server._JobFiles(output, 'paper.pdf')
        produced = workspace.directory / 'paper.zh-CN.mono.pdf'
        produced.write_bytes(b'new')
        published = workspace.publish([produced])
        self.assertEqual(published, [str(previous.resolve())])
        self.assertEqual(previous.read_bytes(), b'new')
        self.assertFalse(any(path.name.startswith('job-') for path in output.iterdir() if path.is_file()))
        self.assertTrue(workspace.directory.is_dir())

    def test_legacy_translation_uses_instance_settings_when_server_is_imported(self):
        import server
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        translator._args = SimpleNamespace(enable_venv=True)
        translator.env_manager = object()
        config = self.config('pdf2zh')
        config.output_dir = self.directory
        path = self.source('pdf2zh')
        outputs = [Path(self.directory, f'paper-{kind}.pdf') for kind in ('mono', 'dual')]

        def execute(command, runner, task_id, options, manager):
            self.assertIs(options, translator._args)
            self.assertIs(manager, translator.env_manager)
            for output in outputs:
                output.write_bytes(b'%PDF-test')

        with patch.object(server, 'config_path', {'pdf2zh': str(path)}), \
                patch.object(server, 'execute_legacy_pdf_with_font_fallback', side_effect=execute):
            result = translator.translate_pdf('paper.pdf', config)
        self.assertEqual(result, [str(output) for output in outputs])

    def test_automatic_terms_are_opt_in_and_independent_of_csv_upload(self):
        import server
        source = self.source('pdf2zh_next')
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        translator._args = SimpleNamespace(enable_venv=False)
        template = Path(__file__).resolve().parents[1] / 'config' / 'config.toml.example'
        self.assertIs(toml.load(template)['translation']['no_auto_extract_glossary'], True)
        for value, disabled in [(None, True), ('', True), ('true', True), (True, True),
                                ('false', False), (False, False)]:
            with self.subTest(disableGlossary=value):
                # Simulate a saved configuration with the opposite choice.
                source.write_text(toml.dumps({
                    'term_openai': True,
                    'translation': {'no_auto_extract_glossary': not disabled,
                                    'save_auto_extracted_glossary': True, 'term_qps': 9},
                }))
                original = source.read_bytes()
                service = 'google' if isinstance(value, bool) else 'openai'
                data = dict(engine='pdf2zh_next', next_service=service, noDual=True,
                            qps=3, saveGlossary=True)
                if value is not None:
                    data['disableGlossary'] = value
                config = Config(data)
                config.glossary_csv = 'source,target\nattention,注意力\n'
                config.output_dir = self.directory

                def execute(command, *_):
                    self.assertEqual('--no-auto-extract-glossary' in command, disabled)
                    self.assertEqual('--save-auto-extracted-glossary' in command, not disabled)
                    csv = Path(command[command.index('--glossaries') + 1])
                    self.assertEqual(csv.read_text(encoding='utf-8-sig'), config.glossary_csv)
                    runtime = toml.load(command[command.index('--config-file') + 1])
                    options = runtime['translation']
                    self.assertIs(options['no_auto_extract_glossary'], disabled)
                    self.assertIs(options['save_auto_extracted_glossary'], not disabled)
                    self.assertIs(runtime['term_openai'], not disabled)
                    self.assertEqual(options['term_qps'], 3 if disabled else 9)
                    Path(self.directory, 'paper.no_watermark.zh-CN.mono.pdf').write_bytes(b'%PDF-test')

                with patch.object(server, 'config_path', {'pdf2zh_next': str(source)}), \
                        patch.object(server, 'execute_with_progress', side_effect=execute) as run:
                    translator.translate_pdf_next('paper.pdf', config)
                run.assert_called_once()
                self.assertEqual(source.read_bytes(), original)

    def test_next_ocr_mode_is_unambiguous_and_preserves_saved_settings(self):
        import server
        source = self.source('pdf2zh_next')
        saved = {'ocr_workaround': False, 'auto_enable_ocr_workaround': True,
                 'skip_scanned_detection': False}
        source.write_text(toml.dumps({'pdf': saved}))
        original = source.read_bytes()
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        translator._args = SimpleNamespace(enable_venv=False)
        for request, flag in [
            ({'ocr': 'true', 'autoOcr': 'true'}, '--ocr-workaround'),
            ({'autoOcr': True}, '--auto-enable-ocr-workaround'),
            ({'autoOcr': 'false'}, '--skip-scanned-detection'),
            ({'ocr': True, 'autoOcr': False}, '--ocr-workaround'),
            ({}, None),
        ]:
            with self.subTest(request=request):
                config = Config(dict(engine='pdf2zh_next', service='google', next_service='google',
                                     noDual=True, **request))
                config.output_dir = self.directory
                def execute(command, *_):
                    flags = [s for s in command if s in ('--ocr-workaround',
                             '--auto-enable-ocr-workaround', '--skip-scanned-detection')]
                    self.assertEqual(flags, [flag] if flag else [])
                    runtime = toml.load(command[command.index('--config-file') + 1])['pdf']
                    expected = {k: flag == '--' + k.replace('_', '-') for k in saved} if flag else saved
                    self.assertEqual({k: runtime[k] for k in saved}, expected)
                    Path(self.directory, 'paper.no_watermark.zh-CN.mono.pdf').write_bytes(b'%PDF-test')
                with patch.object(server, 'config_path', {'pdf2zh_next': str(source)}), \
                        patch.object(server, 'execute_with_progress', side_effect=execute):
                    translator.translate_pdf_next('paper.pdf', config)
                self.assertEqual(source.read_bytes(), original)

    def test_normal_translation_entry_uses_private_config_until_engine_returns(self):
        import server
        path = self.source('pdf2zh_next')
        config = self.config()
        config.no_dual = True
        captured = []
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        translator._args = SimpleNamespace(enable_venv=False)
        def execute(command, task_id, options, manager, child_env):
            self.assertIs(options, translator._args)
            self.assertIsNone(manager)
            self.assertNotIn("--watermark-output-mode", command)
            self.assertEqual(child_env["PDF2ZH_WATERMARK_OUTPUT_MODE"], "no_watermark")
            runtime = command[command.index('--config-file') + 1]
            captured.append(runtime)
            self.assertTrue(Path(runtime).is_file())
            self.assertIn('--openaicompatible', command)
            Path(self.directory, 'paper.no_watermark.zh-CN.mono.pdf').write_bytes(b'%PDF-test')
        with patch.object(server, 'config_path', {'pdf2zh_next': str(path)}), \
                patch.object(server, 'output_folder', self.directory), \
                patch.object(server, 'execute_with_progress', side_effect=execute):
            result = translator.translate_pdf_next('paper.pdf', config)
        self.assertTrue(result)
        self.assertEqual(len(captured), 1)
        self.assertFalse(Path(captured[0]).exists())

    def test_watermark_preference_can_be_ignored_without_losing_job_outputs(self):
        import server
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        translator._args = SimpleNamespace(enable_winexe=False, enable_venv=False)
        source = self.source('pdf2zh_next')
        with source.open('a') as stream:
            stream.write('\n[pdf]\nwatermark_output_mode = "both"\n')
        original = source.read_bytes()
        for selected in (False, True):
            with self.subTest(selected=selected), tempfile.TemporaryDirectory() as job:
                config = self.config()
                config.output_dir = job
                config.no_watermark = selected
                marker = '' if selected else '.no_watermark'
                names = [f'paper{marker}.zh-CN.{kind}.pdf' for kind in ('mono', 'dual')]
                def execute(command, task_id, options, manager, child_env):
                    self.assertEqual(child_env, {'PDF2ZH_WATERMARK_OUTPUT_MODE':
                                     'no_watermark' if selected else 'watermarked'})
                    self.assertNotIn('--watermark-output-mode', command)
                    runtime = toml.load(command[command.index('--config-file') + 1])
                    self.assertNotIn('watermark_output_mode', runtime['pdf'])
                    for name in names:
                        Path(job, name).write_bytes(b'%PDF-test')
                with patch.object(server, 'config_path', {'pdf2zh_next': str(source)}), \
                        patch.object(server, 'execute_with_progress', side_effect=execute) as run:
                    result = translator.translate_pdf_next('paper.pdf', config)
                self.assertEqual(result, [str(Path(job, name)) for name in names])
                run.assert_called_once()
                self.assertEqual(source.read_bytes(), original)
