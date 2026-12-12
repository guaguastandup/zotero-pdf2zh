"""Controlled races between cancellation, post-processing and result publication."""
import base64
import json
import os
import subprocess
import sys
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
from utils import cropper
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
