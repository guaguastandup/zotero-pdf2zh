"""Controlled races between cancellation, post-processing and result publication."""
import base64
import io
import json
import os
import subprocess
import sys
import re
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pymupdf

import server
from utils import cropper, execute
from utils.task_manager import task_manager
from utils.venv import VirtualEnvManager


class JobLifecycleTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output = self.root / 'translated'
        self.output.mkdir()
        self.enterContext(patch.object(server, 'output_folder', str(self.output)))
        self.enterContext(patch.object(server, 'root_path', str(self.root)))
        self.enterContext(patch.object(server, 'config_path', {}))
        self.translator = server.PDFTranslator(SimpleNamespace(
            enable_venv=False, wenyi_data_dir=str(self.root / 'wenyi-data'),
            wenyi_cache_dir=str(self.root / 'wenyi-cache'),
        ))
        self.client = self.translator.app.test_client()
        with pymupdf.open() as doc:
            for _ in range(3):
                doc.new_page(width=300, height=400)
            self.pdf = doc.tobytes()
        self.data = dict(fileName='paper.pdf', engine='pdf2zh_next',
                         fileContent=base64.b64encode(self.pdf).decode('ascii'))
        self.previous = self.output / 'paper.cut.pdf'
        self.previous.write_bytes(b'previous result')

    def test_successful_omni_poll_is_quiet_in_both_access_logs(self):
        for action in ("result", "history", "status"):
            path = "/api/omni-paper/" + action
            self.translator.app.add_url_rule(path, "omni_" + action, lambda: "", methods=["POST"])
        with patch.object(server.logger, "info") as log, \
                patch.object(server.WSGIRequestHandler, "log_request") as access:
            for action in ("result", "history", "status"):
                path = "/api/omni-paper/" + action
                self.assertEqual(self.client.post(path).status_code, 200)
                handler = object.__new__(server._QuietAccessHandler)
                handler.path = path + "?test=1"
                handler.log_request(200)
            log.assert_not_called()
            access.assert_not_called()
            self.assertEqual(self.client.get(path).status_code, 405)
            handler.log_request(405)
            log.assert_called_once()
            access.assert_called_once()
            handler.path = "/api/omni-paper/translate"
            handler.log_request(202)
            self.assertEqual(access.call_count, 2)

    def cancel_during(self, obj, method):
        entered = threading.Event()
        release = threading.Event()
        task_ids = []
        original = getattr(obj, method)

        def pause(*args, **kwargs):
            task_ids.append(task_manager.current_task_id())
            entered.set()
            if not release.wait(timeout=5):
                raise TimeoutError('test worker was not released')
            return original(*args, **kwargs)

        with patch.object(obj, method, side_effect=pause), ThreadPoolExecutor(1) as executor:
            request = executor.submit(self.translator.app.test_client().post, '/crop', json=self.data)
            try:
                self.assertTrue(entered.wait(timeout=5))
                cancelled = self.client.post('/api/task/cancel', json={'taskId': task_ids[0]})
            finally:
                release.set()
            result = request.result(timeout=5)
        history = [item for item in task_manager.get_history() if item['taskId'] == task_ids[0]]
        self.assertEqual(len(history), 1)
        self.assertFalse(list(self.output.glob('.job-*')))
        return cancelled, result, history[0], len(task_ids)

    def test_result_with_spaces_downloads_after_workspace_cleanup(self):
        from urllib.parse import quote
        name = "Example 等 - 2019 - Case report.pdf"
        with patch.object(server.logger, "info") as info:
            response = self.client.post("/crop", json={**self.data, "fileName": name})
        leaf = name[:-4] + ".cut.pdf"
        path = self.output.resolve() / leaf
        self.assertEqual(response.json["fileList"], [leaf])
        self.assertEqual(response.json["filePaths"], [str(path)])
        self.assertFalse(list(self.output.glob(".job-*")))
        self.assertTrue(any(server.redact_command([str(path)]) in str(c.args[-1]) for c in info.call_args_list))
        with self.client.get("/translatedFile/" + quote(leaf)) as result:
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.data, path.read_bytes())

    def test_cancel_after_crop_before_publish_leaves_previous_result_untouched(self):
        cancelled, result, history, _ = self.cancel_during(self.translator, '_complete_job_files')
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(history['status'], 'cancelled')
        self.assertEqual(self.previous.read_bytes(), b'previous result')
        self.assertEqual(result.status_code, 499)
        self.assertEqual(result.json['status'], 'cancelled')

    def test_cancel_during_crop_stops_processing_remaining_pages(self):
        cancelled, result, history, calls = self.cancel_during(cropper, '_paste_clipped_page')
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(history['status'], 'cancelled')
        self.assertLess(calls, 6)
        self.assertEqual(result.status_code, 499)
        self.assertEqual(self.previous.read_bytes(), b'previous result')

    def test_cancellation_after_publication_begins_is_rejected(self):
        cancelled, result, history, _ = self.cancel_during(os, 'replace')
        self.assertEqual(cancelled.status_code, 409)
        self.assertEqual(history['status'], 'success')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json['fileList'], [self.previous.name])
        with pymupdf.open(self.previous) as pdf:
            self.assertEqual(len(pdf), 6)

    def test_failed_job_recovers_pdf_without_overwriting_previous_or_exposing_upload(self):
        def fail_after_save(config, source, infile_type, destination, out_type):
            Path(destination).write_bytes(self.pdf)
            Path(source).with_name('empty.pdf').touch()
            raise RuntimeError('post-processing failed')

        with patch.object(self.translator.cropper, 'crop_pdf', side_effect=fail_after_save), \
                patch.object(server, 'logger'):
            response = self.client.post('/crop', json=self.data)
        self.assertEqual(response.status_code, 500)
        self.assertIn('post-processing failed', response.json['message'])
        self.assertEqual(self.previous.read_bytes(), b'previous result')
        self.assertFalse(list(self.output.glob('.job-*')))
        self.assertFalse((self.output / 'paper.pdf').exists())
        self.assertFalse((self.output / 'empty.pdf').exists())
        recovered, = [p for p in self.output.iterdir() if p != self.previous]
        self.assertEqual(recovered.read_bytes(), self.pdf)
        self.assertTrue(recovered.name.endswith(self.previous.name))

    def test_cancelled_async_job_discards_partial_files_even_when_engine_raises(self):
        entered, release, finished = threading.Event(), threading.Event(), threading.Event()

        def fail_after_save(config, source, infile_type, destination, out_type):
            Path(destination).write_bytes(self.pdf)
            entered.set()
            release.wait(timeout=5)
            raise RuntimeError('cancelled engine exited')

        with patch.object(self.translator.cropper, 'crop_pdf', side_effect=fail_after_save), \
                patch.object(server, 'clear_engine_tail', side_effect=lambda _: finished.set()):
            response = self.client.post('/crop', json={**self.data, 'asyncJob': True})
            self.assertEqual(response.json['status'], 'accepted')
            task_id = response.json['taskId']
            try:
                self.assertTrue(entered.wait(timeout=5))
                result = self.client.post('/api/task/cancel', json={'taskId': task_id})
                self.assertEqual(result.status_code, 200)
            finally:
                release.set()
            self.assertTrue(finished.wait(timeout=5))
        history = [item for item in task_manager.get_history() if item['taskId'] == task_id]
        self.assertEqual([entry['status'] for entry in history], ['cancelled'])
        self.assertEqual(list(self.output.iterdir()), [self.previous])
        self.assertEqual(self.previous.read_bytes(), b'previous result')

    def test_incomplete_batch_cannot_replace_any_previous_result(self):
        job = server._JobFiles(self.output, 'paper.pdf')
        candidate = job.directory / self.previous.name
        candidate.write_bytes(self.pdf)
        missing = job.directory / 'missing.pdf'
        with self.assertRaisesRegex(RuntimeError, 'missing.pdf'):
            self.translator._success_files_payload(
                [candidate, missing], SimpleNamespace(job_files=job))
        self.assertEqual(self.previous.read_bytes(), b'previous result')
        self.assertTrue(candidate.is_file())

    def test_same_name_overlapping_jobs_keep_distinct_downloads_and_local_paths(self):
        self.addCleanup(task_manager.configure_concurrency, task_manager.max_concurrent)
        task_manager.configure_concurrency(2)
        ready, release, finished = ([threading.Event(), threading.Event()] for _ in range(3))
        order = []
        complete = self.translator._complete_job_files

        def pause(task_id, *args, **kwargs):
            index = len(order)
            order.append(task_id)
            ready[index].set()
            if not release[index].wait(timeout=8):
                raise TimeoutError('test worker was not released')
            return complete(task_id, *args, **kwargs)

        def done(task_id):
            finished[order.index(task_id)].set()

        # Both real crop jobs have generated PDFs before either publishes.
        with patch.object(self.translator, '_complete_job_files', side_effect=pause), \
                patch.object(server, 'clear_engine_tail', side_effect=done):
            try:
                for i in range(2):
                    with pymupdf.open() as doc:
                        page = doc.new_page(width=320, height=400)
                        page.insert_text((50, 80), f'paper-{i}')
                        encoded = base64.b64encode(doc.tobytes()).decode('ascii')
                    response = self.client.post('/crop', json={
                        **self.data, 'asyncJob': True, 'fileContent': encoded,
                    })
                    self.assertTrue(ready[i].wait(timeout=3))
                    self.assertEqual(order[i], response.json['taskId'])
                for i in range(2):
                    release[i].set()
                    self.assertTrue(finished[i].wait(timeout=3))
            finally:
                for event in release:
                    event.set()

        # A later serial job still uses the stable product name. Even after
        # it finishes, both earlier tasks must download their own documents.
        serial = self.client.post('/crop', json=self.data)
        self.assertEqual(serial.json['fileList'], [self.previous.name])
        history = {item['taskId']: item for item in self.client.get('/api/history').json['history']}
        for i, task_id in enumerate(order):
            entry = history[task_id]
            self.assertEqual(entry['status'], 'success')
            name, = entry['fileList']
            self.assertEqual(entry['result']['fileList'], [name])
            self.assertEqual(entry['filePaths'], [str(self.output.resolve() / name)])
            with self.client.get('/translatedFile/' + name) as response:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data, Path(entry['filePaths'][0]).read_bytes())
                with pymupdf.open(stream=response.data, filetype='pdf') as pdf:
                    self.assertEqual(pdf[0].get_text().strip(), f'paper-{i}')
        listed = self.client.get('/translatedInfo?stem=paper').json['files']
        self.assertEqual(len(listed), 3)
        self.assertEqual(len(list(self.output.iterdir())), 3)

    def test_concurrent_long_names_keep_utf8_suffixes_within_filesystem_limit(self):
        name = '标题' * 31 + '.pdf'
        jobs = [server._JobFiles(self.output, name) for _ in range(2)]
        suffix = '.no_watermark.zh-CN.crop-compare.pdf'
        names = []
        for job in jobs:
            self.addCleanup(job.cleanup)
            path = job.directory / (Path(name).stem + suffix)
            path.write_bytes(self.pdf)
            published, = job.publish([path])
            leaf = Path(published).name
            self.assertLessEqual(len(leaf.encode('utf-8')), 255)
            self.assertTrue(leaf.endswith(suffix))
            self.assertNotIn('\ufffd', leaf)
            names.append(leaf)
        self.assertNotEqual(*names)

    def test_overlapping_different_inputs_cannot_reuse_an_already_returned_path(self):
        first = server._JobFiles(self.output, 'paper.LR_dual.pdf')
        second = server._JobFiles(self.output, 'paper.TB_dual.pdf')
        self.addCleanup(second.cleanup)
        leaf = 'paper.compare.pdf'
        one, two = first.directory / leaf, second.directory / leaf
        one.write_bytes(b'first')
        two.write_bytes(b'second')
        returned, = first.publish([one])
        first.cleanup()
        later, = second.publish([two])
        self.assertEqual(Path(returned).read_bytes(), b'first')
        self.assertEqual(Path(later).read_bytes(), b'second')
        self.assertNotEqual(returned, later)

    def test_different_titles_do_not_change_ordinary_product_names(self):
        jobs = [server._JobFiles(self.output, title + '.pdf') for title in ('first', 'second')]
        for job in jobs:
            self.addCleanup(job.cleanup)
            leaf = Path(job.input_name).stem + '.compare.pdf'
            path = job.directory / leaf
            path.write_bytes(self.pdf)
            self.assertEqual(job.publish([path]), [str(self.output.resolve() / leaf)])

    def test_results_skip_links_and_reject_nested_names(self):
        nested = self.client.get('/translatedFile/nested/' + self.previous.name)
        self.assertEqual(nested.status_code, 400)
        linked = self.output / 'linked.pdf'
        try:
            linked.symlink_to(self.previous)
        except OSError:
            self.skipTest('symbolic links not supported on this filesystem')
        self.assertEqual(self.client.get('/translatedFile/linked.pdf').status_code, 404)
        self.assertEqual([item['fileName'] for item in self.client.get('/translatedInfo').json['files']],
                         [self.previous.name])

    def test_failure_details_are_redacted_in_sync_response_and_history(self):
        secret = 'synthetic-credential'
        error = RuntimeError('engine failed: api_key=' + secret)
        with patch.object(self.translator.cropper, 'crop_pdf', side_effect=error), \
                patch.object(server, 'logger'):
            response = self.client.post('/crop', json=self.data)
        self.assertEqual(response.status_code, 500)
        self.assertIn('engine failed', response.json['message'])
        self.assertNotIn(secret, json.dumps(response.json))
        self.assertNotIn(secret, json.dumps(self.client.get('/api/history').json))
        self.assertNotIn(secret, json.dumps(self.client.get('/api/tasks').json))

    def run_compare(self, child, outputs=(), service='google', *, endpoint='/compare'):
        config_path = self.root / 'config.toml'
        config_path.write_text('')
        def launch(cmd, task_id, *args):
            self.assertIn('--no-mono', cmd)
            self.assertNotIn('--no-dual', cmd)
            directory = Path(cmd[cmd.index('--output') + 1])
            for name, data in outputs:
                (directory / name).write_bytes(data)
            execute.execute_with_pipes([sys.executable, '-c', child], os.environ, task_id, echo=False)

        with patch.object(server, 'config_path', {'pdf2zh_next': str(config_path)}), \
                patch.object(server, 'execute_with_progress', side_effect=launch) as run, \
                patch.object(server, 'logger'):
            response = self.client.post(endpoint, json={**self.data, 'next_service': service, 'targetLang': 'zh-CN'},
                                        headers={'X-PDF2zh-Plugin-Version': '4.3.1'})
        self.assertEqual(run.call_count, 1, response.json)
        return response.json

    def test_self_managed_crop_compare_preflight(self):
        from utils.error_catalog import EngineSetupError
        config_path = self.root / "config.toml"
        config_path.write_text("")
        data = dict(self.data, next_service="openailiked", qps=1000,
                    llm_api={"configMode": "replace", "model": "", "apiKey": "example-only"})
        with patch.dict(server.config_path, pdf2zh_next=str(config_path)), \
                patch.object(execute.shutil, "which", return_value=None), \
                patch.object(execute, "external_next_python", side_effect=EngineSetupError("NEXT_ENGINE_MISSING")) as probe, \
                patch.object(execute, "execute_with_pipes") as pipes, patch.object(execute, "_execute_with_pty") as pty:
            response = self.client.post("/crop-compare", json=data)
            self.assertEqual(response.json["errorCode"], "API_MODEL_REQUIRED")
            probe.assert_not_called()
            data["llm_api"]["model"] = "model-id"
            result = self.client.post("/crop-compare", json=data).json
            self.assertEqual(result["errorCode"], "NEXT_ENGINE_MISSING")
            self.assertIn("Start-Server", result["hint"])
            log = self.client.get('/api/task/' + result["taskId"] + '/log?full=1').json
            self.assertIn(result["errorCode"], log["logText"])
            self.assertNotIn("example-only", log["logText"])
            pipes.assert_not_called()
            pty.assert_not_called()

    def test_aliyun_stdout_before_zero_exit(self):
        from utils import log_tee
        self.data.update(mono=False, noMono=True, dual=True, llm_api={
            'model': 'qwen3-max', 'apiKey': 'example-only',
            'apiUrl': 'https://example.cn-beijing.maas.aliyuncs.com/compatible-mode/v1',
        })
        path = self.root / 'server.log'
        raw = 'Error code: 404 - ModelNotFound: Model can not be found.'
        with patch.object(log_tee, '_ACTIVE_SINK', log_tee._RotatingLogSink(str(path))):
            result = self.run_compare(
                f"print('translate 0/100'); print({raw!r}, end='')",
                service='AliyunDashScope', endpoint='/translate')
            self.assertEqual(result['exitCode'], 0)
            self.assertEqual(result['errorCode'], 'API_MODEL_NOT_FOUND')
            self.assertEqual(result['serviceLabel'], 'AliyunDashScope (qwen3-max)')
            report = self.client.get('/api/task/' + result['taskId'] + '/log?full=1').json
            for text in (report['logText'], path.read_text(encoding='utf-8')):
                self.assertIn(raw, text)
                self.assertNotIn('example-only', text)

    def test_translation_failure_matrix(self):
        # Real child pipes + HTTP route + missing output check + task log export.
        cases = [
            ("siliconflowfree", "Retrying SiliconFlowFreeTranslator.do_llm_translat\ne in 120 seconds as it raised\nRateLimitError: .", "FREE_RATE_LIMIT"),
            ("google", "HTTPError: 429 Client Error: Too Many Requests", "FREE_RATE_LIMIT"),
            ("bing", "HTTPError: 403 Client\nError: Forbidden", "FREE_FORBIDDEN"),
            ("deepseek", "Error code: 402 - Insufficient Balance", "API_QUOTA_EXCEEDED"),
            ("deepseek", "429 Too Many Requests: insufficient_quota", "API_QUOTA_EXCEEDED"),
            ("qwen-mt", "ModelNotFound", "API_MODEL_NOT_FOUND"),
            ("deepseek", "Error code: 404 - model_not_found", "API_MODEL_NOT_FOUND"),
            ("deepseek", "Error code: 401 - invalid_api_key", "API_AUTH_FAILED"),
            ("deepseek", "HTTP 429 Too Many Requests", "API_RATE_LIMIT"),
            ("deepseek", "KeyError: 'OPENAI_API_KEY'", "API_KEY_MISSING"),
            ("deepseek", "TranslateEngineSettingError: api key is required", "API_CONFIG_MISSING"),
            ("deepseek", "HTTP 405 Method Not Allowed", "API_ENDPOINT_INVALID"),
            ("deepseek", "ContentFilterError: content_filter", "API_CONTENT_FILTERED"),
            ("deepseek", "SSL: UNEXPECTED_EOF_WHILE_READING", "NETWORK_CONNECTION_FAILED"),
            ("deepseek", "httpx.ReadTimeout", "NETWORK_CONNECTION_FAILED"),
            ("deepseek", "Ollama 11434: connection refused", "LOCAL_SERVICE_UNREACHABLE"),
            ("google", "The document contains no paragraphs.", "PDF_NO_PARAGRAPHS"),
            ("google", "The document contents no para\ngraphs.", "PDF_NO_PARAGRAPHS"),
            ("google", "Scanned PDF detected.", "PDF_UNREADABLE_TEXT"),
            ("google", "InputFileGeneratedByBabelDOCError", "PDF_ALREADY_TRANSLATED"),
            ("google", "Babeldoc translation error: d expected 2 operands, got 1.", "PDF_OPERATOR_INVALID"),
            ("google", "Babeldoc translation error: d expected 2 oper\nands, got 1.", "PDF_OPERATOR_INVALID"),
            ("silicon", "KeyError: 'SILICON_API_KEY'", "API_KEY_MISSING"),
            ("google", "Google HTTP 429", "FREE_RATE_LIMIT"),
            ("google", "GoogleInvalidResponse: no translated text", "FREE_INVALID_RESPONSE"),
            ("hybrid-free", "HybridFreeUnavailable Bilibili=timeout Bing=HTTP-503", "FREE_POOL_UNAVAILABLE"),
            ("bing-edge", "BingEdgeInvalidResponse: no translated text", "FREE_INVALID_RESPONSE"),
            ("index-translate", "HTTP 429 Too Many Requests", "FREE_RATE_LIMIT"),
            ("opencode-go", "HTTP 401 Unauthorized", "API_AUTH_FAILED"),
            ("opencode-go", "HTTP 403 Forbidden", "API_GO_FORBIDDEN"),
            ("bing-edge", "HTTP 403 Forbidden", "FREE_FORBIDDEN"),
            ("google", "Translate process did not finish in time, terminate it\nSubprocessCrashError", "ENGINE_STOP_TIMEOUT"),
            ("google", "ParserResourceLimitError", "PDF_RESOURCE_LIMIT"),
            ("google", "FileNotDecryptedError", "PDF_ENCRYPTED_OR_CORRUPTED"),
            ("google", "WinError 32", "DISK_OR_FILE_LOCKED"),
            ("google", "No space left on device", "DISK_OR_FILE_LOCKED"),
            ("google", "SubprocessCrashError", "ENGINE_SUBPROCESS_CRASHED"),
            ("google", "cannot import name 'Document' from 'pymupdf'", "PYMUPDF_IMPORT_FAILED"),
            ("google", "cannot import name 'BitStream' from 'bitstring'", "BITSTRING_INCOMPATIBLE"),
            ("google", "cannot import name 'TextTranslateRequest' from 'tencentcloud'", "LEGACY_TENCENT_SDK_INCOMPATIBLE"),
        ]
        for service, output, expected in cases:
            with self.subTest(service=service, output=output):
                # The traceback after the root cause can fill the entire log buffer.
                child = f"print({output!r}); [print('stack frame', i) for i in range(180)]"
                with patch.dict(self.data, llm_api={"model": "glm-5.3", "apiKey": "test-only"} if service == "opencode-go" else {}):
                    result = self.run_compare(child, service=service)
                self.assertEqual(result.get("errorCode"), expected, result)
                if expected.startswith(("FREE_", "API_")):
                    if service in ("bing", "bing-edge"):
                        self.assertTrue(result["userMessage"].startswith("Bing · "))
                    else:
                        self.assertIn(service.replace("-", ""), re.sub(r"[ ()-]", "", result["userMessage"].lower()))
                data = self.client.get('/api/task/' + result["taskId"] + '/log').json
                for field in ("userMessage", "hint", "errorCode"):
                    self.assertIn(result[field], data["reportText"])
                    self.assertIn(result[field], data["lines"][-1])

    def test_bing_aliases_and_legacy_requests_cannot_select_the_web_translator(self):
        from utils.bing_edge import FLAG, LEGACY_FLAG
        from utils.table_runtime import prepare_table_runtime_command
        self.assertTrue(self.client.get("/health").json["bingEdgeLegacy"])
        for alias in ("bing", "bing-edge"):
            for key in ("service", "next_service"):
                config = server.Config({"engine": "pdf2zh_next", key: alias})
                with patch.object(server, "execute_with_progress", side_effect=InterruptedError) as run, \
                        patch.object(self.translator, "_supports_bing_edge", return_value=True):
                    with self.assertRaises(InterruptedError):
                        self.translator._translate_pdf_next("paper.pdf", config, None, None, "test.toml")
                    self.assertIn(FLAG, run.call_args.args[0])
                with patch.object(self.translator, "_supports_bing_edge", return_value=False):
                    with self.assertRaisesRegex(ValueError, "Bing"):
                        self.translator._translate_pdf_next("paper.pdf", config, None, None, "test.toml")
            config = server.Config({"engine": "pdf2zh", "service": alias, "ignoreCache": True})
            with patch.object(server, "execute_legacy_pdf_with_font_fallback", side_effect=InterruptedError) as run:
                with self.assertRaises(InterruptedError):
                    self.translator._translate_pdf("paper.pdf", config, None, "test.json")
                cmd = run.call_args.args[0]
                self.assertIn(LEGACY_FLAG, cmd)
                self.assertIn("--ignore-cache", cmd)
                resolved = prepare_table_runtime_command([sys.executable, "-u", "-m", *cmd])
                self.assertTrue(resolved[2].endswith("bing_edge.py"))
                self.assertEqual(resolved[resolved.index("--service") + 1], "bing")

    def test_bing_edge_capability_excludes_standalone_and_delegated_engines(self):
        with patch.object(self.translator, "_uses_winexe", return_value=True):
            self.assertFalse(self.client.get("/health").json["bingEdge"])
        with patch.dict(os.environ, ZOTERO_PDF2ZH_DELEGATED_NEXT="1"):
            self.assertFalse(self.client.get("/health").json["bingEdge"])
        with patch.dict(os.environ, ZOTERO_PDF2ZH_DELEGATED_NEXT="0"):
            self.assertTrue(self.client.get("/health").json["bingEdge"])

    def test_full_log_preserves_early_unknown_lines_repeats_and_job_boundaries(self):
        from utils import log_tee
        from utils.logging_setup import task_log_context
        sink = log_tee._RotatingLogSink(str(self.root / "server.log"), max_bytes=12000)
        with patch.object(log_tee, "_ACTIVE_SINK", sink):
            result = self.run_compare(
                'print("unfamiliar first error"); print("    " + "z"*3000); '
                'print("api_key=private-example"); [print("same warning") for _ in range(210)]')
            tid = result["taskId"]
            with task_log_context(tid[:8] + str(uuid4())[8:]):
                sink.write_text("private other task\n")
            self.assertTrue((self.root / "server.log.1").exists())
            url = f"/api/task/{tid}/log?full=1&lang=en"
            output = self.client.get(url).json["logText"]
            self.assertIn("unfamiliar first error", output)
            self.assertIn("    " + "z"*3000, output)
            self.assertEqual(output.count("same warning"), 210)
            self.assertNotIn("private", output)
            self.assertNotIn("Partial log", output)
            for _ in range(5):
                sink.write_text("x"*13000 + "\n")
            self.assertIn("Partial log", self.client.get(url).json["logText"])

    def test_warning_recovery_never_blocks_a_delivered_file(self):
        result = self.run_compare(
            'print("Retrying in 120 seconds as it raised RateLimitError: ."); '
            'print("ERROR: translation failed, falling back to original text"); print("translate 100/100")',
            [('paper.zh_cn.dual.pdf', self.pdf)], service="siliconflowfree")
        self.assertEqual(result["status"], "success", result)
        self.assertNotIn("errorCode", result)

    def test_throttling_is_running_until_exit_and_clears_on_progress(self):
        task_id = str(uuid4())
        task_manager.add_task(task_id, dict(taskId=task_id, service="siliconflowfree", progress=0))
        self.addCleanup(task_manager.complete_task, task_id, "failed")
        stream = execute._EngineStream(task_id, echo=False)
        stream.feed(b"Retrying SiliconFlowFreeTranslator.do_llm_translate in 120 seconds as it raised RateLimitError: .\ntranslate 0/100\r")
        task = task_manager.get_task(task_id)
        self.assertEqual(task["status"], "running")
        self.assertIn("120 s", task["message"])
        stream.feed(b"translate 10/100\r")
        self.assertIsNone(task_manager.get_task(task_id)["engineEvidence"])
        self.assertIsNone(task_manager.get_task(task_id)["retryNotice"])

    def test_zero_exit_without_dual_has_actionable_single_task_report(self):
        result = self.run_compare(
            'print("Downloading NotoSans.ttf"); print("translate 0/100", end="\\r")',
            [('paper.zh-CN.dual.pdf', b''), ('paper.fr.dual.pdf', self.pdf), ('paper.zh-CN.mono.pdf', self.pdf)],
        )
        self.assertEqual(result["errorCode"], "ENGINE_EXIT_WITHOUT_OUTPUT")
        self.assertEqual(result["lastStage"], "translate 0/100")
        self.assertEqual(result["exitCode"], 0)
        self.assertNotIn("请先查看 Server", result["message"])
        self.assertNotIn("paper.pdf", repr(result["outputCheck"]["observed"]))
        report = self.client.get('/api/task/' + result["taskId"] + '/log?lang=en').json['reportText']
        for text in ('Exit', 'paper.zh-CN.dual.pdf (0 B)', 'paper.fr.dual.pdf', 'Plugin: 4.3.1',
                     'Endpoint: /compare', 'Last stage: translate 0/100 (0%)', 'ENGINE_EXIT_WITHOUT_OUTPUT'):
            self.assertIn(text.lower(), report.lower())
        self.assertNotIn("Traceback", report)
        self.assertFalse(list(self.output.glob('.job-*')))

    def test_known_stdout_error_takes_priority_over_missing_files_and_retry_noise(self):
        result = self.run_compare(
            'import sys; print("HTTP 429 retrying in 1 seconds", file=sys.stderr); '
            'print("translate 0/100\\rKeyError: \'OPENAI_API_KEY\'", end="")'
        )
        self.assertEqual(result['errorCode'], 'API_KEY_MISSING')
        self.assertEqual(result['exitCode'], 0)
        self.assertEqual(result["outputCheck"]["observed"], [])
        self.assertIn('OPENAI_API_KEY', execute.last_child_output(result['taskId']))

    def test_failed_process_keeps_last_stderr_and_redacts_secret(self):
        secret = 'sk-' + 'j' * 26
        result = self.run_compare(
            f'import sys; print("token={secret}"); '
            'print("HTTP 401 Unauthorized", file=sys.stderr, end=""); sys.exit(9)'
        )
        self.assertEqual(result['exitCode'], 9)
        self.assertEqual(result['errorCode'], 'API_AUTH_FAILED')
        self.assertNotIn(secret, json.dumps(result))
        report = self.client.get('/api/task/' + result["taskId"] + '/log').json['reportText']
        self.assertIn('401 Unauthorized', report)
        self.assertNotIn(secret, report)
        self.assertNotIn('CalledProcessError: Command', report)

    def test_only_an_unambiguous_locale_variant_is_accepted(self):
        result = self.run_compare('pass', [('paper.zh_cn.dual.pdf', self.pdf)])
        self.assertEqual(result['status'], 'success', result)
        self.assertEqual(result['fileList'], ['paper.compare.pdf'])
        result = self.run_compare('pass', [('paper.zh_cn.dual.pdf', self.pdf),
                                           ('paper.no_watermark.zh_cn.dual.pdf', self.pdf)])
        self.assertEqual(result['errorCode'], 'ENGINE_EXIT_WITHOUT_OUTPUT')

    def test_unknown_exit_does_not_report_success_or_borrow_another_job(self):
        task_id = str(uuid4())
        execute._record_engine_text("HTTP 401 Unauthorized", "other-" + task_id)
        execute.append_task_log(task_id, 'HTTP 402 payment required.pdf')
        with self.assertRaises(server.OutputIncompleteError) as failure:
            self.translator._require_output_files([self.output / "HTTP 402 payment required.pdf"], task_id)
        payload = self.translator._exception_payload(failure.exception, task_id=task_id)
        self.assertEqual(payload['errorCode'], 'OUTPUT_INCOMPLETE')
        self.assertNotIn('exitCode', payload)
        self.assertIsNone(payload['outputCheck']['observed'])

    def test_hybrid_switch_recovery_and_exhaustion(self):
        task_id = str(uuid4())
        task_manager.add_task(task_id, dict(taskId=task_id, service="hybrid-free", progress=0))
        self.addCleanup(task_manager.complete_task, task_id, "failed")
        stream = execute._EngineStream(task_id)
        stream.observe("translate 50/100[Hybrid Free] Bilibili HTTP-429 -> Bing (Edge)")
        task = task_manager.get_task(task_id)
        self.assertEqual(task["hybridRoute"], "bing-edge")
        self.assertEqual(task["hybridReason"], "HTTP-429")
        self.assertIsNone(task["engineEvidence"])
        stream.observe("[Hybrid Free] Bilibili ready")
        self.assertEqual(task_manager.get_task(task_id)["hybridRoute"], "index-translate")
        stream.observe("[Hybrid Free] totals Bilibili=5 Bing=1 unresolved=0")
        self.assertEqual(task_manager.get_task(task_id)["hybridStats"],
                         {"bilibili": 5, "bing": 1, "unresolved": 0})
        stream.observe("[Hybrid Free] totals Bilibili=1 Bing=2 unresolved=1 GLM=0 HyMT=0 repaired=2")
        self.assertEqual(task_manager.get_task(task_id)["hybridStats"],
                         {"bilibili": 6, "bing": 3, "unresolved": 1, "glm": 0, "hymt": 0, "repaired": 2})
        self.assertTrue(task_manager.get_task(task_id)["warnings"])
        stream.observe("[Hybrid Free] unavailable Bilibili=timeout Bing=HTTP-503")
        self.assertEqual(task_manager.get_task(task_id)["engineEvidence"], "FREE_POOL_UNAVAILABLE")

    def test_rich_redraws_do_not_bury_errors_or_repeat_completed_steps(self):
        task_id = str(uuid4())
        task_manager.add_task(task_id, dict(taskId=task_id, service="siliconflowfree", progress=0))
        self.addCleanup(task_manager.complete_task, task_id, "failed")
        stream = execute._EngineStream(task_id)
        out = io.StringIO()
        with patch.object(execute.sys, "stdout", out):
            stream.feed(b"translate 77/100\r")
            for i in range(50):
                frame = (f"\x1b[2K\x1b[1Atranslate ━━╸ 77/… 0:00:{i:02} -:--:--\r\n"
                         "Parse PDF and Create Intermediate Representation (1/1) ━━━ 8/8 0:00:00\n"
                         "DetectScannedFile (1/1) --- 8/8 0:00:00\r")
                for byte in frame.encode():
                    stream.feed(bytes([byte]))
                if i == 1:
                    stream.feed(b"WARNING: translate 77/100 HTTP 429\n" * 2)
                    stream.feed(b"Retrying in 120 seconds as it raised RateLimitError: .\n")
            self.assertEqual(task_manager.get_task(task_id)["engineEvidence"], "FREE_RATE_LIMIT")
            self.assertIn("RateLimitError", execute.last_child_output(task_id))
            stream.feed(b"translate 78/100\r\nERROR: translate 78/100 failed")
            stream.flush()
        output = out.getvalue()
        self.assertEqual(output.count("DetectScannedFile"), 1)
        self.assertEqual(output.count("Parse PDF"), 1)
        self.assertEqual(output.count("WARNING:"), 2)
        self.assertEqual(output.count("\n"), 8)
        self.assertNotIn("\x1b", output)
        self.assertIn("ERROR: translate 78/100 failed", output)
        self.assertEqual(task_manager.get_task(task_id)["progress"], 78)
        self.assertEqual(sum("DetectScannedFile" in x for x in execute.get_task_log_lines(task_id)), 1)

    def test_pipe_progress_preserves_changes_and_resets_between_engines(self):
        out = io.StringIO()
        with patch.object(execute.sys, "stdout", out):
            for _ in range(2):
                execute.execute_with_pipes(
                    [sys.executable, "-c", "print('Parse Page Layout (1/1) ━ 1/2\\n' * 3 + 'Parse Page Layout (1/1) ━ 2/2')"],
                    os.environ, None)
        self.assertEqual(out.getvalue().splitlines(), ["Parse Page Layout (1/1) 1/2", "Parse Page Layout (1/1) 2/2"] * 2)

    def test_stream_preserves_chunked_errors_and_keeps_secrets_out_of_reports(self):
        task_id = str(uuid4())
        task_manager.add_task(task_id, {'taskId': task_id})
        stream = execute._EngineStream(task_id, echo=False)
        secret = 'private-synthetic-value'
        data = (f"token={secret}\ntranslate 3/10\r中文 KeyError: 'OPENAI_API_KEY'").encode()
        with patch.object(execute, 'log_raw_text') as log:
            for byte in data:
                stream.feed(bytes([byte]))
            stream.flush()
            self.assertNotIn(secret, str(log.call_args_list))
        self.assertEqual(task_manager.get_task(task_id)['progress'], 30)
        self.assertIn("中文 KeyError: 'OPENAI_API_KEY'", execute.last_child_output(task_id))
        self.assertNotIn(secret, self.client.get('/api/task/' + task_id + '/log').json['reportText'])
        task_manager.complete_task(task_id, 'failed')

    def test_child_scope_excludes_warmup_and_prior_retry(self):
        task_id = str(uuid4())
        task_manager.add_task(task_id, {'taskId': task_id})
        execute._record_engine_text("HTTP 401 Unauthorized", task_id)
        execute.execute_with_pipes([sys.executable, '-c', "print('HTTP 429 retrying in 1 seconds')"],
                                   os.environ, task_id, echo=False)
        self.assertNotIn("401", execute.last_child_output(task_id))
        self.assertIn("401", execute.recent_engine_output(task_id=task_id))
        with self.assertRaises(server.OutputIncompleteError) as failure:
            self.translator._require_output_files([self.output / "missing.dual.pdf"], task_id)
        payload = self.translator._exception_payload(failure.exception, task_id=task_id)
        self.assertEqual(payload['errorCode'], 'ENGINE_EXIT_WITHOUT_OUTPUT')
        self.assertIn("双语", payload["userMessage"])
        task_manager.complete_task(task_id, 'failed')

    def test_matching_never_substitutes_input_or_a_shared_directory_variant(self):
        folder = self.output
        source = folder / "paper.pdf"
        source.write_bytes(self.pdf)
        variant = folder / "paper.zh_cn.dual.pdf"
        variant.write_bytes(self.pdf)
        expected = folder / "paper.zh-CN.dual.pdf"
        self.assertEqual(server._next_output_path(folder, source, ('',), 'zh-CN', 'dual', False), expected)
        os.link(source, expected)
        with self.assertRaises(server.OutputIncompleteError):
            self.translator._require_output_files([expected], source=source)

    @unittest.skipIf(sys.platform == 'win32', 'POSIX PTY only')
    def test_pty_also_captures_zero_exit_and_unterminated_error(self):
        task_id = str(uuid4())
        task_manager.add_task(task_id, {'taskId': task_id})
        execute._execute_with_pty([sys.executable, '-c', 'print("HTTP 402", end="")'],
                                  os.environ, task_id, 90, 20)
        self.assertEqual(task_manager.get_task(task_id)['engineExitCode'], 0)
        self.assertIn("HTTP 402", execute.last_child_output(task_id))
        task_manager.complete_task(task_id, 'failed')

    def test_cancel_stops_real_child_in_both_standalone_executable_modes(self):
        for attach in (False, True):
            with self.subTest(attach_console=attach):
                self.translator._args = SimpleNamespace(
                    enable_venv=False, enable_winexe=True,
                    winexe_path=sys.executable, winexe_attach_console=attach,
                )
                task_id = str(uuid4())
                task_manager.add_task(task_id, {'taskId': task_id})
                config = server.Config(self.data)
                config.output_dir = str(self.output)
                popen = subprocess.Popen
                started = threading.Event()
                children = []

                def launch(command, **options):
                    child = popen([sys.executable, '-c', 'import time; time.sleep(15)'], **options)
                    children.append(child)
                    started.set()
                    return child

                with patch.object(subprocess, 'Popen', side_effect=launch), ThreadPoolExecutor(1) as executor:
                    worker = executor.submit(self.translator._translate_pdf_next,
                                             'paper.pdf', config, task_id, None, 'runtime.toml')
                    try:
                        self.assertTrue(started.wait(timeout=5))
                        self.assertTrue(task_manager.cancel_task(task_id))
                        with self.assertRaises(server.TaskCancelledError):
                            worker.result(timeout=5)
                        self.assertIsNotNone(children[0].poll())
                    finally:
                        for child in children:
                            if child.poll() is None:
                                child.kill()
                                child.wait()

    def test_cancel_releases_worker_waiting_for_environment_without_starting_install(self):
        manager = VirtualEnvManager('unused.json', None, 'uv', skip_install=True)
        task_id = str(uuid4())
        task_manager.add_task(task_id, {'taskId': task_id})
        entered = threading.Event()

        def prepare():
            with task_manager.bind_current_task(task_id):
                entered.set()
                manager.get_python_and_env('pdf2zh_next')

        with patch.object(manager, '_existing', return_value=None) as probe, ThreadPoolExecutor(1) as executor:
            with manager._environment_lock:
                worker = executor.submit(prepare)
                self.assertTrue(entered.wait(timeout=3))
                self.assertTrue(task_manager.cancel_task(task_id))
                with self.assertRaises(server.TaskCancelledError):
                    worker.result(timeout=2)
            probe.assert_not_called()
