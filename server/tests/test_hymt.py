"""Offline checks for the on-demand local translator. Never fetch real weights."""
import hashlib
import threading
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import toml

from utils import hymt_runtime as rt, hymt_translator as tr
from utils.config import Config
from utils.task_manager import TaskCancelledError


def noop(*args):
    pass


def response(data, offset=0, total=6):
    stream = io.BytesIO(data)
    stream.status = 206 if offset else 200
    stream.headers = {"Content-Range": f"bytes {offset}-{total-1}/{total}"}
    return stream


class HyRuntimeTest(unittest.TestCase):
    def setUp(self):
        self.memory = self.enterContext(patch.object(rt, "_available_mib", return_value=8192))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.asset = rt.Asset("weights.gguf", 6, hashlib.sha256(b"abcdef").hexdigest(),
                              ("https://assets.invalid/weights",))
        self.part = self.root / "weights.gguf.part"
        self.target = self.root / self.asset.name
        self.get = self.enterContext(patch.object(rt.urllib.request, "urlopen"))

    def fetch(self, check=noop):
        return rt.ensure_asset(self.root, self.asset, check, noop)

    def test_resume_after_disconnect_and_reuse_offline(self):
        self.get.side_effect = [response(b"abc"), response(b"def", 3)]
        self.assertEqual(self.fetch().read_bytes(), b"abcdef")
        self.assertEqual(self.get.call_args.args[0].get_header("Range"), "bytes=3-")
        self.assertEqual(self.fetch(), self.target)
        self.assertEqual(self.get.call_count, 2)
        self.assertFalse(self.part.exists())

    def test_ignored_range_replaces_partial_instead_of_appending(self):
        self.part.write_bytes(b"abc")
        self.get.return_value = response(b"abcdef")
        self.assertEqual(self.fetch().read_bytes(), b"abcdef")

    def test_cancel_during_download_then_resume(self):
        self.get.side_effect = [response(b"abc"), response(b"def", 3)]
        with self.assertRaises(TaskCancelledError):
            self.fetch(Mock(side_effect=[None, None, TaskCancelledError()]))
        self.assertEqual(self.part.read_bytes(), b"abc")
        self.assertEqual(self.fetch(), self.target)

    def test_network_error_keeps_partial_and_rejects_wrong_range(self):
        self.part.write_bytes(b"abc")
        self.get.side_effect = [OSError("offline"), response(b"def", 2)]
        with self.assertRaisesRegex(rt.HyError, "DOWNLOAD"):
            self.fetch()
        self.assertEqual(self.part.read_bytes(), b"abc")
        self.assertFalse(self.target.exists())

    def test_bad_cache_and_invalid_download_are_never_loaded(self):
        self.target.write_bytes(b"broken")
        self.get.side_effect = [response(b"badbad"), response(b"badbad")]
        with self.assertRaisesRegex(rt.HyError, "VERIFY"):
            self.fetch()
        self.assertFalse(self.target.exists())
        self.assertFalse(self.part.exists())

    def test_runtime_offline_reports_download_and_uses_verified_manual_copy(self):
        data = b"runtime"
        asset = rt.Asset("llama-test.zip", len(data), hashlib.sha256(data).hexdigest(), ("https://example.test/runner",))
        with patch.object(rt, "_fetch", side_effect=TimeoutError) as fetch:
            with self.assertRaisesRegex(rt.HyError, "RUNTIME"), self.assertLogs(rt.logger, level="WARNING") as log:
                rt.ensure_asset(self.root, asset, Mock(), Mock())
            self.assertIn(asset.urls[0], str(log.output))
            target = self.root / asset.name
            target.write_bytes(data)
            self.assertEqual(rt.ensure_asset(self.root, asset, Mock(), Mock()), target)
            self.assertEqual(fetch.call_count, 2)

    def test_disk_full_prevents_network(self):
        with patch.object(rt.shutil, "disk_usage", return_value=SimpleNamespace(free=0)):
            with self.assertRaisesRegex(rt.HyError, "STORAGE"):
                self.fetch()
        self.get.assert_not_called()

    def test_platform_choice(self):
        for system, architecture, suffix in [
            ("Windows", "AMD64", "win-cpu-x64.zip"), ("Linux", "aarch64", "ubuntu-arm64.tar.gz"),
            ("Darwin", "arm64", "macos-arm64.tar.gz"), ("Darwin", "x86_64", None)
        ]:
            with patch.object(rt.platform, "system", return_value=system), \
                    patch.object(rt.platform, "machine", return_value=architecture):
                asset = rt.runner_asset()
                if suffix:
                    self.assertTrue(asset.name.endswith(suffix))
                else:
                    self.assertIsNone(asset)

    def test_lease_cannot_be_shared_and_wait_is_cancellable(self):
        runtime = rt.LocalRuntime(self.root)
        db = runtime._lease(noop, noop)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                with closing(sqlite3.connect(runtime.root / "runtime.lock", timeout=0)) as other:
                    other.execute("BEGIN EXCLUSIVE")
            with self.assertRaisesRegex(rt.HyError, "another local translation"):
                runtime._lease(noop, noop, optional=True)
            def stop(message):
                raise TaskCancelledError()
            with self.assertRaises(TaskCancelledError):
                runtime._lease(noop, stop)
        finally:
            db.close()
        runtime._lease(noop, noop).close()

    def test_cancel_during_startup_or_translation_terminates_worker(self):
        for phase in ("startup", "translation"):
            runtime = rt.LocalRuntime(self.root)
            self.assertFalse(runtime.proc)
            with patch.object(rt, "runner_asset", return_value=self.asset), \
                    patch.object(rt, "ensure_asset", return_value=self.target), \
                    patch.object(rt, "_unpack", return_value=self.root / "llama-server"), \
                    patch.object(rt, "_vulkan_device", return_value=(8192, "Vulkan0")), \
                    patch.object(rt, "_wait_ready") as ready, \
                    patch.object(rt.subprocess, "Popen") as launch:
                launch.return_value.poll.return_value = None
                if phase == "startup":
                    ready.side_effect = TaskCancelledError()
                with self.assertRaises(TaskCancelledError):
                    with runtime.session(None) as env:
                        self.assertNotIn(env["ZOTERO_HY_AUTH"], launch.call_args.args[0])
                        cmd = launch.call_args.args[0]
                        self.assertIn("127.0.0.1", cmd)
                        for flag in ("-t", "-tb"):
                            self.assertEqual(cmd[cmd.index(flag) + 1], str(rt.inference_threads()))
                        self.assertEqual(cmd[cmd.index("-np") + 1], "1")
                        self.assertFalse(list(runtime.root.rglob("session.key")))
                        raise TaskCancelledError()
                launch.return_value.terminate.assert_called_once()
                self.assertFalse(list(runtime.root.glob("run-*")))
                self.assertIsNone(runtime.proc)

    def test_cpu_thread_budget(self):
        with patch.object(rt.platform, "system", return_value="Windows"):
            for count, raw, expected in [(1, "2", 1), (8, "", 2), (12, "4", 4),
                                         (32, "9", 6), (None, "3", 2), (8, "-1", 2)]:
                with patch.object(rt.os, "process_cpu_count", return_value=count, create=True), \
                        patch.dict(os.environ, ZOTERO_HY_THREADS=raw):
                    self.assertEqual(rt.inference_threads(), expected)
        with patch.object(rt.platform, "system", return_value="Darwin"):
            self.assertEqual(rt.inference_threads(), 2)

    def test_local_job_ignores_all_saved_or_request_credentials(self):
        config = Config(dict(engine="pdf2zh_next", next_service="hymt-local", qps=5, poolSize=2,
                             disableGlossary=False, saveGlossary=True,
                             llm_api=dict(apiKey="request-secret", apiType="openai-compatible",
                                          apiUrl="https://example.invalid", model="cloud-model")))
        source = self.root / "config.toml"
        source.write_text('term_openai=true\n[openai_detail]\nopenai_api_key="saved-secret"\n')
        self.assertEqual((config.qps, config.pool_size, config.thread_num), (5, 2, 2))
        self.assertFalse(config.llm_api["apiKey"])
        with config.runtime_config_file(str(source)) as config_path:
            text = Path(config_path).read_text()
            data = toml.loads(text)
            self.assertNotRegex(text, "secret|example.invalid|term_openai|cloud-model")
            self.assertEqual(data["translation"]["qps"], 5)
            self.assertEqual(data["translation"]["pool_max_workers"], 2)
            self.assertTrue(data["translation"]["no_auto_extract_glossary"])
            self.assertFalse(data["translation"]["save_auto_extracted_glossary"])
            self.assertTrue(data["openai_detail"]["openai_base_url"].startswith("http://127.0.0.1:"))
        self.assertIn("saved-secret", source.read_text())

    def test_model_limits_and_pool_budget(self):
        for values, expected in [({}, (10, 1)), (dict(qps="", poolSize=-3), (10, 1)),
                                 (dict(poolSize=0), (10, 0)), (dict(poolSize=100), (10, 100)),
                                 (dict(qps=1, poolSize=8), (1, 8))]:
            cfg = Config(dict(engine="pdf2zh_next", next_service="hymt-local", **values))
            self.assertEqual((cfg.qps, cfg.hy_workers), expected)
        cfg = Config(dict(engine="pdf2zh_next", next_service="hybrid-free", qps=8, poolSize=6,
                          hybridPool=dict(hymt=True, qps=2, poolSize=4)))
        self.assertEqual((cfg.qps, cfg.pool_size, cfg.hy_qps, cfg.hy_workers), (3, 3, 2, 3))

        auto = Config(dict(engine="pdf2zh_next", next_service="hybrid-free", qps=8, poolSize=6,
                           hybridPool=dict(hymt=True, qps=10, poolSize=0)))
        self.assertTrue(auto.hy_auto)
        self.assertEqual((auto.pool_size, auto.hy_workers), (3, 3))

    def test_csv_target_filter_and_prompt(self):
        f = self.root / "terms.csv"
        f.write_text("source,target,tgt_lng\nqueue,队列,zh_CN\nqueue,file,fr\nmiss,未命中,\n", encoding="utf-8-sig")
        terms = tr.load_glossary(f, "zh-CN")
        self.assertEqual(terms, [("queue", "队列"), ("miss", "未命中")])
        prompt = tr.prompt("queue {v1}", "zh-CN", terms)
        self.assertIn("队列", prompt)
        self.assertNotIn("未命中", prompt)

    def test_inference_only_calls_loopback_and_preserves_placeholders(self):
        with patch.dict(os.environ, ZOTERO_HY_PORT="10001", ZOTERO_HY_AUTH="private"), \
                patch.object(tr.http.client, "HTTPConnection") as client:
            res = client.return_value.getresponse.return_value
            res.__enter__.return_value = res
            res.status = 200
            for output, reason, ok in [("{v2} 中 {v1}", "stop", True), ("{v2}", "stop", False),
                                       ("{v1} {v2}", "length", False), ("", "stop", False),
                                       ("{v2} {v1} {v1}", "stop", False)]:
                res.__iter__.return_value = [b"data: " + json.dumps({"choices": [
                    {"finish_reason": reason, "delta": {"content": output}}]}).encode()]
                call = lambda: tr.translate("{v1} in {v2}", "zh-CN", [])
                if ok:
                    self.assertEqual(call(), output)
                else:
                    self.assertRaises(ValueError, call)
            res.status = 302
            self.assertRaisesRegex(RuntimeError, "302", call)
            self.assertTrue(all(c.args == ("127.0.0.1", 10001) for c in client.call_args_list))


class StreamDeadlineTest(unittest.TestCase):
    def test_long_request_budget_and_stream(self):
        self.assertGreater(tr._generation_budget(3000), 180)
        self.assertLessEqual(tr._generation_budget(100000), 1200)
        for mode in ("success", "first", "idle", "total", "truncated"):
            with self.subTest(mode=mode):
                self.run_case(mode)

    def run_case(self, mode):
        disconnected = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if not payload["stream"]:
                    self.send_error(400)
                    return
                if mode != "first":
                    self.send_response(200)
                    self.end_headers()
                    for i in range(6):
                        chunk = {"delta": {"content": "译"}, "finish_reason": None}
                        if i == 5 and mode == "success":
                            chunk["finish_reason"] = "stop"
                        self.wfile.write(b"data: " + json.dumps({"choices":[chunk]}).encode() + b"\n\n")
                        if mode == "idle":
                            break
                        if mode == "truncated":
                            return
                        time.sleep(.03)
                    if mode == "success":
                        return
                self.connection.settimeout(2)
                if not self.connection.recv(1):
                    disconnected.set()

        with HTTPServer(("127.0.0.1", 0), Handler) as server, patch.dict(
                os.environ, ZOTERO_HY_PORT=str(server.server_port), ZOTERO_HY_AUTH="test"), patch.object(
                tr, "FIRST_TOKEN_SECONDS", .2), patch.object(tr, "IDLE_SECONDS", .12), patch.object(
                tr, "_generation_budget", return_value=.25 if mode == "total" else 2):
            thread = threading.Thread(target=server.handle_request,daemon=True)
            thread.start()
            if mode == "success":
                self.assertEqual(tr.translate("sample", "zh", []), "译"*6)
            elif mode == "truncated":
                with self.assertRaises(ValueError):
                    tr.translate("sample", "zh", [])
            else:
                with self.assertRaisesRegex(TimeoutError, "deadline" if mode == "total" else "stalled"):
                    tr.translate("sample", "zh", [])
                self.assertTrue(disconnected.wait(1))
            thread.join(2)


class WindowsAccelerationTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.runtime = rt.LocalRuntime(self.root)
        self.addCleanup(self.runtime.close)
        self.runtime.keep_seconds = 0
        self.memory = self.enterContext(patch.object(rt, "_available_mib", return_value=8192))
        self.enterContext(patch.dict(os.environ, ZOTERO_HY_DEVICE="auto"))
        self.enterContext(patch.object(rt.platform, "system", return_value="Windows"))
        self.enterContext(patch.object(rt.platform, "machine", return_value="AMD64"))
        self.assets = self.enterContext(patch.object(rt, "ensure_asset", return_value=self.root / "asset"))
        self.enterContext(patch.object(rt, "_unpack", return_value=self.root / "llama-server.exe"))
        self.probe = self.enterContext(patch.object(rt.subprocess, "run"))
        self.probe.return_value = SimpleNamespace(returncode=0, stdout=(
            b"Available devices:\r\n  Vulkan0: iGPU (4096 MiB, 2600 MiB free)\r\n"
            b"  Vulkan1: dGPU (8192 MiB, 7110 MiB free)\r\n"
            b"  Vulkan2: llvmpipe (16384 MiB, 9999 MiB free)\r\n"))
        self.launch = self.enterContext(patch.object(rt.subprocess, "Popen"))
        self.launch.return_value.poll.return_value = None
        self.ready = self.enterContext(patch.object(rt, "_wait_ready"))

    def test_low_ram_before_download_and_after_load(self):
        self.memory.return_value = 4095
        with self.assertRaisesRegex(rt.HyError, "MEMORY"), self.runtime.session(None):
            self.fail()
        self.assets.assert_not_called()
        self.memory.side_effect = [8192, 8192, 1400]
        with self.assertRaisesRegex(rt.HyError, "MEMORY"), self.runtime.session(None):
            self.fail()
        self.launch.return_value.terminate.assert_called_once()

    def test_windows_layout_reserve_releases_contexts_before_reloading(self):
        before = rt._MemoryMiB(9471, 8079)
        self.probe.return_value.stdout = b"Vulkan0: Intel Graphics (18000 MiB, 17579 MiB free)"
        self.memory.side_effect = [before, before, rt._MemoryMiB(4200, 2600), before, 3600]
        with self.runtime.session(None, workers=5, qps=10) as env:
            self.assertEqual(env["ZOTERO_HY_WORKERS"], "1")
            cmds = [call.args[0] for call in self.launch.call_args_list]
            self.assertEqual([cmd[cmd.index("-np")+1] for cmd in cmds], ["4", "1"])
            self.assertEqual([cmd[cmd.index("-c")+1] for cmd in cmds], ["32768", "8192"])
            self.assertTrue(all(cmd[-1] == "Vulkan0" for cmd in cmds))
            self.launch.return_value.terminate.assert_called_once()
            self.launch.return_value.wait.assert_called_once()
            self.assertEqual(self.runtime.status()["slots"], 1)

    def test_reload_never_bypasses_capacity_or_loops(self):
        self.memory.side_effect = [8079, 8079, 2400] + [3300] * 13
        with patch.object(rt.time, "sleep"), self.assertRaises(rt.HyError) as error, self.runtime.session(None, workers=5):
            self.fail()
        self.assertEqual(error.exception.reason, "MEMORY")
        self.assertEqual(error.exception.memory, 3300)
        self.launch.assert_called_once()
        self.assertIsNone(self.runtime.proc)

    def test_only_unstarted_unshared_multislot_inference_is_recoverable(self):
        sample = rt._MemoryMiB(4700, 410)
        for slots, admitted, jobs, expected in [(4, False, 1, True), (1, False, 1, False),
                                                 (4, True, 1, False), (4, False, 2, False)]:
            with self.subTest(slots=slots, admitted=admitted, jobs=jobs):
                with self.runtime.session(None, workers=slots) as env:
                    q = self.runtime.scheduler
                    if admitted:
                        with q.admit(env["ZOTERO_HY_TICKET"]):
                            pass
                    if jobs == 2:
                        self.runtime.users["other"] = self.root / "other"
                    try:
                        self.runtime._abort_model(self.runtime.proc, self.runtime._stopped, q, "MEMORY", sample)
                        self.assertEqual(self.runtime.memory_stop(), (sample, expected))
                    finally:
                        self.runtime.users.pop("other", None)
                self.assertEqual(self.runtime.memory_stop(), (None, False))

    def test_windows_budget_and_custom_parallelism(self):
        self.probe.return_value.stdout = b"Vulkan0: Intel Graphics (18000 MiB, 17579 MiB free)"
        for ram, commit, requested, expected in [(4841, 12000, 4, 1), (12000, 4841, 4, 1),
                                                 (24576, 26000, 16, 16), (24576, 26000, 0, 12)]:
            self.memory.return_value = rt._MemoryMiB(ram, commit)
            with patch.object(rt.os, "cpu_count", return_value=12), self.assertLogs(rt.logger) as capture:
                with self.runtime.session(None, workers=requested, automatic=not requested) as env:
                    self.assertEqual(env["ZOTERO_HY_WORKERS"], str(expected))
                    self.assertEqual(self.runtime.status()["limit"], expected if requested else 2)
                    cmd = self.launch.call_args.args[0]
                    self.assertEqual(int(cmd[cmd.index("-np") + 1]), expected)
            output = " ".join(capture.output)
            self.assertIn(f"available RAM={ram}", output)
            self.assertIn(f"commit headroom={commit}", output)

    def test_separate_ram_and_device_limits(self):
        for ram, free, slots in [(5120, 12000, 2), (8192, 3500, 1), (8192, 7110, 4), (16384, 12000, 8), (16384, 7000, 6)]:
            self.memory.return_value = ram
            self.probe.return_value.stdout = f"Vulkan0: Intel (18000 MiB, {free} MiB free)".encode()
            with self.runtime.session(None, workers=8 if ram > 8192 else 4) as env:
                self.assertEqual(env["ZOTERO_HY_WORKERS"], str(slots))
                cmd = self.launch.call_args.args[0]
                self.assertEqual(cmd[cmd.index("-c")+1], str(slots*8192))

    def test_brief_dip_after_verification_recovers_with_one_slot(self):
        self.memory.side_effect = [5200, 3772, 4006, 4100, 2500]
        with patch.object(rt.time, "sleep") as sleep, self.runtime.session(None, workers=5) as env:
            self.assertEqual(sleep.call_count, 2)
            self.assertEqual(env["ZOTERO_HY_WORKERS"], "1")
            self.launch.assert_called_once()

    def test_persistent_dip_never_starts_a_model_or_retries_on_cpu(self):
        self.memory.side_effect = [5200] + [4095] * 13
        with patch.object(rt.time, "sleep") as sleep, self.assertRaises(rt.HyError) as error:
            with self.runtime.session(None, workers=4):
                self.fail()
        self.assertEqual(error.exception.reason, "MEMORY")
        self.assertEqual(sleep.call_count, 12)
        self.launch.assert_not_called()

    @patch.object(rt, "_healthy", return_value=True)
    def test_reuse_isolated_and_pressure_release(self, health):
        self.runtime.keep_seconds = 180
        with self.runtime.session(None, "a.csv") as first:
            with self.runtime.session(None, optional=True) as concurrent:
                self.assertEqual(first["ZOTERO_HY_PORT"], concurrent["ZOTERO_HY_PORT"])
                self.assertNotEqual(first["ZOTERO_HY_TICKET"], concurrent["ZOTERO_HY_TICKET"])
                self.assertEqual(self.runtime.status()["jobs"], 2)
        with self.runtime.session(None) as second:
            self.assertEqual(second["ZOTERO_HY_CSV"], "")
            self.assertNotEqual(first["ZOTERO_HY_FAILURE"], second["ZOTERO_HY_FAILURE"])
            self.assertEqual(self.launch.call_count, 1)
            self.memory.return_value = 1900
        self.assertIsNone(self.runtime.proc)

    def test_idle_timeout_and_failure(self):
        self.runtime.keep_seconds = .05
        with self.runtime.session(None):
            pass
        # Windows can wake the first timer early and schedule another tick.
        deadline = time.monotonic() + 3
        while self.runtime.proc is not None and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertIsNone(self.runtime.proc)
        with self.runtime.session(None) as env:
            Path(env["ZOTERO_HY_FAILURE"]).touch()
        self.assertIsNone(self.runtime.proc)

    def test_only_sustained_pressure_stops_own_model(self):
        event = Mock()
        event.wait.side_effect = [False] * 8
        self.memory.side_effect = [900, 880, 2400, 950, 800, 880, 900, 890]
        marker = self.root / "pressure"
        event.is_set.return_value = False
        self.runtime.users["sample"] = marker
        self.runtime.scheduler = Mock(slots=4)
        self.runtime._monitor(self.launch.return_value, event, self.runtime.scheduler)
        self.runtime.users.clear()
        self.assertTrue(marker.exists())
        self.assertEqual(event.wait.call_count, 8)
        self.assertEqual([c.args[0] for c in self.runtime.scheduler.restrict.call_args_list][:3], [0, 0, 2])
        self.launch.return_value.terminate.assert_called_once()

    def test_critical_shortage_stops_without_waiting(self):
        event = Mock()
        event.wait.side_effect = [False, True]
        event.is_set.return_value = False
        self.memory.return_value = 400
        self.runtime.users = {key: self.root / key for key in ("doc1", "doc2")}
        self.runtime.scheduler = Mock(slots=2)
        self.runtime._monitor(self.launch.return_value, event, self.runtime.scheduler)
        self.assertTrue(all(marker.exists() for marker in self.runtime.users.values()))
        self.runtime.users.clear()
        self.launch.return_value.terminate.assert_called_once()

    def test_one_model_across_jobs_and_cancel_one(self):
        self.runtime.keep_seconds = 120
        with self.runtime.session(None, workers=4) as first:
            with self.assertRaises(TaskCancelledError), self.runtime.session(None, workers=8):
                with self.runtime.session(None, workers=2, optional=True) as third:
                    self.assertEqual(self.runtime.status()["jobs"], 3)
                    self.assertEqual(self.runtime.status()["slots"], 4)
                    self.assertEqual(third["ZOTERO_HY_WORKERS"], "2")
                    self.assertFalse(self.runtime.unload_idle())
                    raise TaskCancelledError()
            self.assertEqual(self.runtime.status()["jobs"], 1)
            self.launch.return_value.terminate.assert_not_called()
        self.assertTrue(self.runtime.unload_idle())
        self.launch.return_value.terminate.assert_called_once()
        self.assertEqual(self.launch.call_count, 1)

    def test_gpu(self):
        with self.runtime.session(None):
            self.assertEqual(self.launch.call_args.args[0][-4:], ["-ngl", "all", "--device", "Vulkan1"])
            self.assertIn("win-vulkan-x64.zip", self.assets.call_args.args[1].name)
        self.assertIsNone(self.runtime.proc)
        with patch.object(rt.platform, "machine", return_value="ARM64"):
            self.assertIn("win-vulkan-arm64.zip", rt.runner_asset(vulkan=True).name)

    def cpu(self):
        with self.runtime.session(None):
            self.assertEqual(self.launch.call_args.args[0][-4:], ["-ngl", "0", "--device", "none"])
            self.assertIn("win-cpu-x64.zip", self.assets.call_args.args[1].name)

    def test_no_gpu_or_low_memory(self):
        for data in (b"  (none)", b"  Vulkan0: low (2048 MiB, 1950 MiB free)"):
            self.probe.return_value.stdout = data
            self.cpu()

    def test_driver_timeout(self):
        self.probe.side_effect = rt.subprocess.TimeoutExpired("probe", 12)
        self.cpu()

    def test_download_error(self):
        self.assets.side_effect = [self.root / "model", rt.HyError("DOWNLOAD"), self.root / "cpu"]
        self.cpu()

    def test_failed_multi_slot_start_retries_one_slot_before_cpu(self):
        self.ready.side_effect = [rt.HyError("START", "llama-server exit=1"), None]
        with self.runtime.session(None, workers=4) as env:
            self.assertEqual(env["ZOTERO_HY_WORKERS"], "1")
            self.assertEqual(self.launch.call_args.args[0][-1], "Vulkan1")
        self.assertEqual(self.launch.call_count, 2)

    def test_load_error_releases_first_process(self):
        self.ready.side_effect = [rt.HyError("START"), None]
        self.cpu()
        self.assertEqual(self.launch.return_value.terminate.call_count, 2)

    def test_cancel_no_retry(self):
        self.ready.side_effect = TaskCancelledError()
        with self.assertRaises(TaskCancelledError), self.runtime.session(None):
            self.fail()
        self.assertEqual(self.launch.call_count, 1)

    def test_inference_error_no_replay(self):
        with self.assertRaises(OSError), self.runtime.session(None):
            raise OSError("job")
        self.assertEqual(self.launch.call_count, 1)

    def test_cpu_override(self):
        with patch.dict(os.environ, ZOTERO_HY_DEVICE="cpu"):
            self.cpu()
        self.probe.assert_not_called()


class HyRequestTest(unittest.TestCase):
    def setUp(self):
        import base64
        import pymupdf
        import server
        self.server = server
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(server, "output_folder", str(self.root)))
        self.enterContext(patch.object(server, "config_path", {server.pdf2zh_next: str(self.root / "unused")}))
        self.enterContext(patch.object(server, "runner_asset", return_value=True))
        self.enterContext(patch.dict(os.environ, ZOTERO_PDF2ZH_DELEGATED_NEXT="0"))
        self.worker = server.PDFTranslator(SimpleNamespace(
            enable_venv=False, wenyi_data_dir=str(self.root / "data"), wenyi_cache_dir=str(self.root / "cache")))
        self.client = self.worker.app.test_client()
        with pymupdf.open() as doc:
            doc.new_page()
            self.pdf = doc.tobytes()
        self.data = dict(fileName="test.pdf", engine="pdf2zh_next", next_service="hymt-local",
                         dual=False, mono=True, noDual=True, fileContent=base64.b64encode(self.pdf).decode())
        self.session = self.enterContext(patch.object(self.worker.hymt, "session"))

    def test_old_or_unsupported_runtime_does_not_download(self):
        self.assertIn("hymt-local", self.client.get("/health").json["chatProviders"])
        with patch.object(self.worker, "_uses_winexe", return_value=True):
            self.assertNotIn("hymt-local", self.client.get("/health").json["chatProviders"])
            result = self.client.post("/translate", json=self.data)
            self.assertEqual(result.json["errorCode"], "HYMT_START")
        result = self.client.post("/translate", json=dict(self.data, targetLang="xx"))
        self.assertEqual(result.json["errorCode"], "HYMT_LANGUAGE")
        self.session.assert_not_called()

    def test_install_errors_survive_request_handling(self):
        for reason in ("DOWNLOAD", "STORAGE", "VERIFY", "START", "MEMORY", "RUNTIME", "DEPENDENCY"):
            self.session.side_effect = rt.HyError(reason)
            result = self.client.post("/translate", json=self.data)
            self.assertEqual(result.json["errorCode"], "HYMT_" + reason)
            self.assertIn("混元", result.json["message"])

    def test_precheck_limits_engine_and_preserves_memory_error(self):
        from contextlib import nullcontext
        import toml
        marker = self.root / "pressure"
        self.session.return_value = nullcontext(dict(ZOTERO_HY_FAILURE=str(self.root / "failed"),
                                                     ZOTERO_HY_WORKERS="2", ZOTERO_HY_PRESSURE=str(marker)))
        def engine(cmd, task_id, args, manager, env):
            self.assertEqual(toml.load(cmd[cmd.index("--config-file")+1])["translation"]["pool_max_workers"], 2)
            marker.touch()
        with patch.object(self.server, "execute_with_progress", side_effect=engine):
            result = self.client.post("/translate", json=dict(self.data, poolSize=5, qps=10))
        self.assertEqual(self.session.call_args.kwargs["workers"], 5)
        self.assertEqual(result.json["errorCode"], "HYMT_MEMORY", result.json)

    def test_windows_layout_pressure_retries_once_with_one_real_slot(self):
        from contextlib import contextmanager
        commands = []
        @contextmanager
        def session(*args, workers, **kwargs):
            with tempfile.TemporaryDirectory() as folder:
                yield dict(ZOTERO_HY_FAILURE=folder+"/failure", ZOTERO_HY_PRESSURE=folder+"/memory",
                           ZOTERO_HY_WORKERS=str(min(workers, 4)))
        self.session.side_effect = session

        def engine(cmd, task_id, args, manager, env):
            settings = toml.load(cmd[cmd.index("--config-file")+1])
            commands.append(settings["translation"]["pool_max_workers"])
            if len(commands) == 1 or fail_again:
                Path(env["ZOTERO_HY_PRESSURE"]).touch()
                raise subprocess.CalledProcessError(1, cmd)
            Path(cmd[1]).with_suffix(".no_watermark.zh-CN.mono.pdf").write_bytes(self.pdf)

        for retry, fail_again in [(True, False), (True, True), (False, True)]:
            commands.clear()
            sample = rt._MemoryMiB(4222, 498)
            with patch.object(self.worker.hymt, "memory_stop", return_value=(sample, retry)), \
                    patch.object(self.server, "execute_with_progress", side_effect=engine):
                result = self.client.post("/translate", json=dict(self.data, poolSize=5, qps=10))
            self.assertEqual(commands, [4, 1] if retry else [4])
            if fail_again:
                self.assertEqual(result.json["errorCode"], "HYMT_MEMORY")
                self.assertEqual(result.json["memoryMiB"], {"ram": 4222, "commit": 498})
            else:
                self.assertEqual(result.json["status"], "success", result.json)

    def test_inference_errors_warn_with_pdf_and_fail_without_one(self):
        from contextlib import nullcontext
        marker = self.root / "failed"
        self.session.side_effect = lambda *args, **kwargs: nullcontext({"ZOTERO_HY_FAILURE": str(marker)})

        def engine(cmd, task_id, args, manager, env):
            Path(env["ZOTERO_HY_FAILURE"]).touch()
            if complete:
                src = Path(cmd[1])
                src.with_suffix(".no_watermark.zh-CN.mono.pdf").write_bytes(self.pdf)

        for complete in (True, False):
            with patch.object(self.server, "execute_with_progress", side_effect=engine):
                result = self.client.post("/translate", json=self.data)
            if complete:
                self.assertEqual(result.json["status"], "success", result.json)
                self.assertTrue(result.json["warnings"][0].startswith("[HYMT_PARTIAL]"))
                self.assertTrue((self.root / result.json["fileList"][0]).exists())
            else:
                self.assertEqual(result.json["errorCode"], "HYMT_INFERENCE", result.json)


class HyEngineStopTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = dict(os.environ, ZOTERO_HY_FAILURE=str(self.folder / "failure"),
                        ZOTERO_HY_PRESSURE=str(self.folder / "memory"),
                        ZOTERO_HY_STOPPED=str(self.folder / "stopped"))

    def test_loss_during_layout_stops_silent_child_in_both_console_modes(self):
        from utils import execute
        for mode in ("pipe", "native", "pty"):
            if mode == "pty" and sys.platform == "win32":
                continue
            with self.subTest(mode=mode):
                marker = self.folder / "memory"
                marker.unlink(missing_ok=True)
                cmd = [sys.executable, "-c", "import os,time,pathlib; "
                       "pathlib.Path(os.environ['ZOTERO_HY_PRESSURE']).touch();time.sleep(5)"]
                with self.assertRaises(subprocess.CalledProcessError):
                    if mode == "pty":
                        execute._execute_with_pty(cmd, self.env, None, 80, 25)
                    else:
                        execute.execute_with_pipes(cmd, self.env, None, native_console=mode == "native")
                self.assertTrue(marker.exists())

    def test_hybrid_and_export_are_not_interrupted(self):
        from utils import execute
        (self.folder / "memory").touch()
        for pooled in ("1", "0"):
            if pooled == "0":
                (self.folder / "translated").touch()
            stop = threading.Event()
            finish = execute._watch_local_model(dict(self.env, ZOTERO_POOL_HY=pooled), stop.set)
            try:
                self.assertFalse(stop.wait(.25))
            finally:
                finish()

    def test_closed_queue_logs_once_for_50_paragraphs(self):
        from concurrent.futures import ThreadPoolExecutor
        high = SimpleNamespace(get_translator=None, get_term_translator=None)
        class Base:
            def __init__(self, settings, limiter):
                self.lang_out = "zh-CN"
            def add_cache_impact_parameters(self, *args):
                pass

        modules = {"pdf2zh_next": SimpleNamespace(high_level=high),
                   "pdf2zh_next.translator.base_translator": SimpleNamespace(BaseTranslator=Base),
                   "pdf2zh_next.translator.utils": SimpleNamespace(get_rate_limiter=noop)}
        with patch.dict(sys.modules, modules), patch.dict(os.environ, self.env), patch.object(
                tr, "translate", side_effect=InterruptedError("Hy-MT3 queue closed")) as infer:
            restore = tr.install()
            try:
                settings = SimpleNamespace(translation=SimpleNamespace(qps=10))
                translator = high.get_translator(settings)
                def attempt(i):
                    with self.assertRaises(InterruptedError):
                        translator.do_translate(f"Paragraph {i}")
                with self.assertLogs(tr.__name__, "WARNING") as log, ThreadPoolExecutor(4) as pool:
                    list(pool.map(attempt, range(50)))
                self.assertEqual(len(log.output), 1)
                self.assertIn("HYMT_INFERENCE", log.output[0])
                self.assertLessEqual(infer.call_count, 4)
            finally:
                restore()
