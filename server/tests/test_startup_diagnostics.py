import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import server
from utils import execute
from utils.asset_warmup import AssetWarmup, LayoutProbeError
from utils.error_catalog import classify_error_blob
from utils.startup_diagnostics import STAGES, _ProgressIPC, watch, trace_summary
from utils.task_manager import task_manager


def _spawn_worker(crash, filename, sender, cancel, logs):
    if crash:
        os._exit(7)
    sender.send({"type": "finish"})
    sender.send(None)


class StartupDiagnosticsTests(unittest.TestCase):
    def test_spawned_worker_crash_unblocks_reader_and_reports_code(self):
        # Exercise Windows' spawn/handle transfer even on macOS and Linux.
        ipc = _ProgressIPC(multiprocessing.get_context("spawn"), _spawn_worker)
        for crash in (True, False):
            with self.subTest(crash=crash), patch("utils.hook_report.emit_marker") as marker:
                reader, writer = ipc.Pipe(duplex=False)
                with reader, writer:
                    proc = ipc.Process(target=_spawn_worker, args=(crash, None, writer, None, None))
                    proc.start()
                    try:
                        self.assertTrue(reader.poll(10), "reader still blocked on orphaned sender")
                        if crash:
                            with self.assertRaises(EOFError):
                                reader.recv()
                        else:
                            self.assertEqual(reader.recv(), {"type": "finish"})
                            self.assertIsNone(reader.recv())
                        proc.join(timeout=5)
                        self.assertEqual(proc.exitcode, 7 if crash else 0)
                        proc.join(timeout=0)
                        if crash:
                            marker.assert_called_once_with("[ZOTERO:WORKER-EXIT] 7")
                        else:
                            marker.assert_not_called()
                    finally:
                        if proc.is_alive():
                            proc.kill()
                            proc.join(timeout=5)
                        proc.close()

    def setUp(self):
        self.job = self.id()
        task_manager.add_task(self.job, {"taskId": self.job, "progress": 0, "startupStage": "start"})
        self.addCleanup(lambda: task_manager.active_tasks.pop(self.job, None))
        self.stream = execute._EngineStream(self.job, echo=False)

    def feed(self, line):
        self.stream.feed((line + "\r\n").encode())

    def test_stage_survives_zero_and_native_failure_survives_outer_success(self):
        for stage, line in (
            ("assets", "INFO:babeldoc.assets.assets:Downloading all assets..."),
            ("assets", "WARNING:Watermark output mode is deprecated"),
            ("worker", "INFO:pdf2zh_next.high_level:translate in subprocess"),
            ("service", "INFO:pdf2zh_next.translator.utils:Using Bing"),
            ("config", "WARNING:translation_config:Watermark output mode is deprecated"),
        ):
            self.feed(line)
            self.feed("translate ━━ 0/100 0:30:01")
            self.assertEqual(task_manager.get_task(self.job)["message"], STAGES[stage])
        self.feed("Log thread did not finish in time")
        self.feed("Translation subprocess crashed with exit code 3221225477")
        self.feed("Error type: SubprocessCrashError")
        execute._record_engine_exit(self.job, 0)
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        exc = server.OutputIncompleteError(["dual.pdf"], ["dual.pdf"], [])
        with patch.object(server, "logger"):
            result = translator._exception_payload(exc, task_id=self.job)
        self.assertEqual(result["errorCode"], "ENGINE_ACCESS_VIOLATION")
        self.assertEqual(result["exitCode"], 0)
        self.assertEqual(result["workerExitCode"], 3221225477)
        self.assertNotIn("安全软件", result["hint"])

    def test_wrapped_codes_generic_crash_and_network_are_distinct(self):
        for code in ("0xc0000005", "3221225477", "-1073741819"):
            blob = f"Translation subprocess crashed with exit code\n{code}\nSubprocessCrashError"
            self.assertEqual(classify_error_blob(blob)["errorCode"], "ENGINE_ACCESS_VIOLATION")
        info = classify_error_blob("IPCError")
        self.assertEqual(info["errorCode"], "ENGINE_SUBPROCESS_CRASHED")
        self.assertNotIn("内存", str(info))
        self.assertNotEqual(classify_error_blob("paper 3221225477.pdf")["errorCode"], "ENGINE_ACCESS_VIOLATION")
        self.assertNotEqual(classify_error_blob("httpx.ConnectTimeout")["errorCode"], "ENGINE_ACCESS_VIOLATION")
        self.feed("[ZOTERO:WORKER-EXIT] -1073741819")
        self.feed("Error type: IPCError")
        self.assertEqual(task_manager.get_task(self.job)["engineEvidence"], "ENGINE_ACCESS_VIOLATION")

    def test_timeout_is_limited_to_probe_retry_once(self):
        warmer = AssetWarmup()
        with patch.object(warmer, "_run_assets") as assets, patch.object(
            warmer, "_probe", side_effect=LayoutProbeError("runtime", timeout=True)
        ) as probe:
            with self.assertRaises(LayoutProbeError):
                warmer.prepare(Path(sys.executable), {})
            self.assertEqual(probe.call_count, 2)
            assets.assert_called_once()
            self.assertIsNone(warmer._ready_key)

    def test_windows_access_violation_is_specific_to_the_last_probe_stage(self):
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        for code in (3221225477, -1073741819):
            with patch.object(server, "logger"):
                payload = translator._exception_payload(LayoutProbeError("runtime", returncode=code), task_id=self.job)
            self.assertEqual(payload["errorCode"], "LAYOUT_ORT_CRASH")
            self.assertIn("MSVCP140.dll", payload["hint"])
            self.assertIn("ONNX Runtime", payload["userMessage"])
            self.assertEqual(LayoutProbeError("opencv", returncode=code).code, "ENGINE_ACCESS_VIOLATION")
            self.assertEqual(LayoutProbeError("predict", returncode=code).code, "ENGINE_ACCESS_VIOLATION")
        self.assertEqual(LayoutProbeError("runtime", returncode=1).code, "LAYOUT_IMPORT")

    def test_probe_child_does_not_get_keys_or_leak_diagnostics(self):
        original = subprocess.Popen
        warmer = AssetWarmup()
        for stage, code in [("temp", "LAYOUT_TEMP"), ("runtime", "LAYOUT_IMPORT"), ("predict", "LAYOUT_MODEL")]:
            def launch(cmd, **kwargs):
                self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
                self.assertEqual(Path(cmd[-1]).name, "layout_probe.py")
                script = f"print('PDF2ZH_PROBE {stage}'); print('private secret'); exit(1)"
                return original([sys.executable, "-c", script], **kwargs)

            with patch("utils.asset_warmup.subprocess.Popen", side_effect=launch), self.assertRaises(LayoutProbeError) as failure:
                warmer._probe(Path(sys.executable), dict(os.environ, OPENAI_API_KEY="secret"), self.job, time.monotonic()+5)
            self.assertEqual(failure.exception.code, code)
            self.assertNotIn("secret", str(execute.get_task_log_lines(self.job)))

    def test_stall_diagnostic_is_passive_and_does_not_fire_for_body(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"trace"
            path.write_text('  File "/private/user/requests.py", line 42, in api\nsecret')
            self.assertEqual(trace_summary(path), "requests.py:42")
            stop = Mock()
            stop.wait.side_effect = [False, False, True]
            stop.is_set.return_value = False
            record = Mock()
            with patch("utils.startup_diagnostics.STALL_SECONDS", 0):
                watch(self.job, path, stop, task_manager, record)
            record.assert_called_once()
            self.assertFalse(task_manager.is_cancelled(self.job))
            self.feed("Loading ONNX model...")
            self.feed("start to translate: file.pdf")
            self.feed("translate 0/100")
            self.assertEqual(task_manager.get_task(self.job)["message"], STAGES["parse"])
            self.feed("translate 20/100")
            self.feed("translate 0/100")
            stop.wait.side_effect = [False]
            watch(self.job, path, stop, task_manager, record)
            record.assert_called_once()
            self.assertEqual(task_manager.get_task(self.job)["progress"], 20)

class WindowsRuntimeTests(unittest.TestCase):
    def test_only_process_and_time_matched_system_fault_offers_repair(self):
        from utils.windows_layout import parse_report, repair_url
        output = ("system=14.52.37025.0\nfault=110 42 MSVCP140.dll 14.36.32532.0 system\n"
                  "fault=80 42 stale.dll 1.1.0.0 system\nfault=120 43 other.dll 1.1.0.0 system\n"
                  "fault=120 42 C:\\private\\file.dll 1.1.0.0 system\n")
        matched = parse_report(output, "x64", 42, 100, 120)
        self.assertEqual(matched["module"], "MSVCP140.dll")
        self.assertEqual(matched["version"], "14.36.32532.0")
        self.assertEqual(repair_url(matched), "https://aka.ms/vc14/vc_redist.x64.exe")
        for pid in (None, 44):
            self.assertEqual(parse_report(output, "x64", pid, 100, 120),
                             {"arch": "x64", "systemVersion": "14.52.37025.0"})
        for update in (dict(arch="bad"), dict(location="package"), dict(module="unrelated.dll")):
            self.assertFalse(repair_url(dict(matched, **update)))

    def test_diagnostics_are_optional_and_never_enforce_a_minimum_version(self):
        from utils.windows_layout import inspect_runtime, parse_report, repair_url
        report = parse_report("system=14.36.32532.0", "x64", None, 100, 120)
        self.assertFalse(repair_url(report))
        with patch.dict(os.environ, {"SystemRoot": tempfile.gettempdir()}), patch(
            "utils.windows_layout.subprocess.run", side_effect=subprocess.TimeoutExpired("powershell", 5)
        ):
            self.assertFalse(repair_url(inspect_runtime("x64", 33, 100)))

    def test_recovery_clears_fault_in_health(self):
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        translator._args = Mock(enable_venv=True)
        translator._uses_winexe = lambda: False
        translator.env_manager = Mock()
        translator.env_manager.get_python_and_env.return_value = (sys.executable, {})
        translator._check_next_runtime = Mock()
        translator.asset_warmup = Mock(windows_runtime={"arch": "x64", "systemVersion": "14.52.37025.0"})
        report = dict(arch="x64", module="MSVCP140.dll", location="system", version="14.36.32532.0")
        failure = LayoutProbeError("runtime", returncode=3221225477, report=report)
        for phase in ("assets", "layout"):
            translator.asset_warmup.phase = phase
            translator.next_runtime = {"state": "warmup-error", "errorCode": "STALE"}
            self.assertEqual(translator._next_status(), {"state": phase})
        translator.asset_warmup.phase = None
        for reason, code in (("WinError 112", "ASSET_DISK_FULL"), ("Permission denied", "ASSET_PERMISSION_DENIED"),
                             ("BabelDOC assets 资源准备超时", "ASSET_TIMEOUT")):
            translator.asset_warmup.prepare.side_effect = server.AssetWarmupError(reason)
            with self.assertRaises(server.AssetWarmupError):
                translator._prepare_next_assets()
            self.assertEqual(translator._next_status()["errorCode"], code)
            self.assertTrue(translator._next_status()["hint"])
        translator.asset_warmup.prepare.side_effect = (failure, None)
        translator.next_runtime = {"state": "checking"}
        with self.assertRaises(LayoutProbeError):
            translator._prepare_next_assets()
        self.assertEqual(translator.next_runtime["windowsRuntime"], report)
        self.assertIn("vc_redist.x64.exe", str(failure))
        translator._prepare_next_assets()
        self.assertEqual(translator.next_runtime["state"], "ready")
        self.assertNotIn("module", translator.next_runtime["windowsRuntime"])
        self.assertNotIn("errorCode", translator.next_runtime)
        self.assertNotIn("hint", translator.next_runtime)

    @unittest.skipUnless(sys.platform == "win32", "Windows PowerShell integration")
    def test_powershell_event_fields_and_hex_process_id(self):
        from utils import windows_layout
        # Exercise the actual XML parser with a synthetic event, without
        # intentionally crashing Python or writing to Windows event logs.
        event = r"""
function Get-WinEvent {
    $item = [pscustomobject]@{TimeCreated=Get-Date}
    $item | Add-Member -MemberType ScriptMethod -Name ToXml -Value {
        '<Event><EventData><Data Name="AppName">python.exe</Data><Data Name="ExceptionCode">c0000005</Data><Data Name="ProcessId">0x2a</Data><Data Name="ModuleName">MSVCP140.dll</Data><Data Name="ModuleVersion">14.36.32532.0</Data><Data Name="ModulePath">' + $env:SystemRoot + '\System32\MSVCP140.dll</Data></EventData></Event>'
    }
    return $item
}
"""
        with patch.object(windows_layout, "_QUERY", event + windows_layout._QUERY):
            report = windows_layout.inspect_runtime("x64", 42, time.time_ns() // 1000000 - 5000)
        self.assertEqual(report["module"], "MSVCP140.dll")
        self.assertEqual(report["location"], "system")
        self.assertEqual(report["version"], "14.36.32532.0")
