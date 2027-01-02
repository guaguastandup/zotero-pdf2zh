import base64
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf

import server
from utils import execute as execute_mod
from utils.task_manager import TaskManager, task_manager
from utils.venv import VirtualEnvManager


class UxProgressAndCropTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(StringIO()))
        with task_manager.lock:
            task_manager.active_tasks.clear()
            task_manager.progress_history.clear()

    def _make_sample_pdf(self, name="paper.pdf", text="Hello PDF2zh") -> bytes:
        pdf_path = self.directory / name
        with pymupdf.open() as doc:
            page = doc.new_page(width=300, height=400)
            page.insert_text((40, 80), text, fontsize=12)
            doc.save(pdf_path)
        return pdf_path.read_bytes()

    def test_task_manager_thread_local_binding_and_stage_reporting(self):
        local_mgr = TaskManager()
        local_mgr.add_task("outer", {"taskId": "outer", "progress": 0, "status": "开始", "message": "init"})
        local_mgr.add_task("inner", {"taskId": "inner", "progress": 0, "status": "开始", "message": "init"})

        self.assertIsNone(local_mgr.current_task_id())
        with local_mgr.bind_current_task("outer"):
            self.assertEqual(local_mgr.current_task_id(), "outer")
            local_mgr.report_stage("外部阶段准备中")
            with local_mgr.bind_current_task("inner"):
                self.assertEqual(local_mgr.current_task_id(), "inner")
                local_mgr.report_stage("内部阶段执行中", progress=35)
            self.assertEqual(local_mgr.current_task_id(), "outer")
        self.assertIsNone(local_mgr.current_task_id())

        self.assertEqual(local_mgr.get_task("outer")["message"], "外部阶段准备中")
        self.assertEqual(local_mgr.get_task("outer")["progress"], 0)
        self.assertEqual(local_mgr.get_task("inner")["message"], "内部阶段执行中")
        self.assertEqual(local_mgr.get_task("inner")["progress"], 35)

    def test_venv_manager_reports_first_install_and_repair_stages_to_bound_task(self):
        venv_cfg = self.directory / "venv.json"
        venv_cfg.write_text("{}", encoding="utf-8")
        mgr = VirtualEnvManager(str(venv_cfg), None, "uv", skip_install=True)
        mgr.skip_install = False

        task_id = "task-venv-install"
        task_manager.add_task(task_id, {"taskId": task_id, "progress": 0, "status": "开始翻译", "message": "正在初始化..."})
        seen_messages = []

        def fake_install(engine, envtool, envname=None, force_reinstall=False):
            seen_messages.append(task_manager.get_task(task_id)["message"])
            mgr._remember_environment(engine, envtool, self.directory / "fake-env")
            return True

        with patch.object(mgr, "_existing", return_value=None), \
                patch.object(mgr, "check_envtool", return_value=True), \
                patch.object(mgr, "install_packages", side_effect=fake_install):
            with task_manager.bind_current_task(task_id):
                self.assertTrue(mgr.ensure_env("pdf2zh_next"))

        self.assertEqual(len(seen_messages), 1)
        self.assertIn("首次运行", seen_messages[0])
        self.assertIn("pdf2zh_next", seen_messages[0])

        # Repair flow
        mgr.ensured_env.clear()
        seen_messages.clear()
        fake_existing = ("uv", self.directory / "broken-env", self.directory / "broken-env" / "bin" / "python")
        with patch.object(mgr, "_existing", return_value=fake_existing), \
                patch.object(mgr, "_requirements_ok", return_value=False), \
                patch.object(mgr, "install_packages", side_effect=fake_install):
            with task_manager.bind_current_task(task_id):
                self.assertTrue(mgr.ensure_env("pdf2zh_next"))

        self.assertEqual(len(seen_messages), 1)
        self.assertIn("自动修复", seen_messages[0])

    def test_parse_progress_detects_first_run_asset_downloads_only_while_progress_is_zero(self):
        task_id = "task-assets"
        task_manager.add_task(task_id, {"taskId": task_id, "progress": 0, "status": "开始翻译", "message": "正在初始化..."})

        execute_mod._parse_progress("Downloading doclayout_yolo.onnx from huggingface.co...", task_id)
        self.assertEqual(task_manager.get_task(task_id)["message"], "正在下载首次翻译所需资源，耗时取决于网络。请保持 Server 窗口打开。")
        self.assertEqual(task_manager.get_task(task_id)["progress"], 0)

        execute_mod._parse_progress("Auto extracting glossary terms...", task_id)
        self.assertEqual(task_manager.get_task(task_id)["message"], "正在自动提取全文术语表...")

        execute_mod._parse_progress("WARNING:babeldoc.assets.assets:Download file failed, retrying in 1.0 seconds... (Attempt 1/3)", task_id)
        self.assertEqual(task_manager.get_task(task_id)["message"], "正在下载首次翻译所需资源，耗时取决于网络。请保持 Server 窗口打开。")
        self.assertEqual(task_manager.get_task(task_id)["progress"], 0)

        # Once real page translation starts, asset/glossary log noise does not overwrite progress
        execute_mod._parse_progress("translate 5/10", task_id)
        self.assertEqual(task_manager.get_task(task_id)["progress"], 50)
        self.assertEqual(task_manager.get_task(task_id)["message"], "translate 5/10")

        execute_mod._parse_progress("Downloading NotoSansSC-Regular.ttf...", task_id)
        self.assertEqual(task_manager.get_task(task_id)["progress"], 50)
        self.assertEqual(task_manager.get_task(task_id)["message"], "translate 5/10")

        execute_mod._parse_progress("translate 10/10", task_id)
        self.assertEqual(task_manager.get_task(task_id)["progress"], 94)
        self.assertIn("生成译文文件", task_manager.get_task(task_id)["message"])
        task_manager.report_stage("layout", task_id=task_id, progress=95)
        self.assertEqual(task_manager.get_task(task_id)["progress"], 95)

    def test_long_upload_names_preserve_layout_and_distinguish_matching_prefixes(self):
        safe_name = server.PDFTranslator._safe_upload_filename
        self.assertEqual(safe_name("论文.2026.pdf"), "论文.2026.pdf")
        prefix = "长标题📚" * 18
        names = [safe_name(f"{prefix}{n}.LR_dual.pdf") for n in (1, 2)]
        self.assertNotEqual(*names)
        self.assertEqual(names[0], safe_name(f"{prefix}1.LR_dual.pdf"))
        for name in names:
            self.assertTrue(name.endswith(".LR_dual.pdf"))
            self.assertNotIn("\ufffd", name)
            self.assertLessEqual(len((Path(name).stem + ".no_watermark.zh-CN.crop-compare.pdf").encode()), 255)
        with self.assertRaises(ValueError):
            safe_name(prefix + "/paper.pdf")

    def test_crop_handles_upload_near_filename_limit_before_publishing(self):
        out_dir = self.directory / "translated"
        args = SimpleNamespace(enable_venv=False, wenyi_data_dir=str(self.directory / "wenyi-data"),
                               wenyi_cache_dir=str(self.directory / "wenyi-cache"))
        encoded = base64.b64encode(self._make_sample_pdf()).decode("ascii")
        with patch.object(server, "output_folder", str(out_dir)), patch.object(server, "config_path", {}):
            client = server.PDFTranslator(args).app.test_client()
            response = client.post("/crop", json={
                "fileName": "A" * 249 + ".pdf", "fileContent": encoded, "engine": "pdf2zh_next",
            })
        self.assertEqual(response.status_code, 200, response.get_json())
        name, = response.get_json()["fileList"]
        self.assertTrue(name.endswith(".cut.pdf"))
        self.assertLessEqual(len(name.encode()), 255)
        self.assertTrue((out_dir / name).read_bytes().startswith(b"%PDF"))
        self.assertFalse(list(out_dir.glob(".job-*")))

    def test_crop_endpoint_supports_both_async_accepted_and_legacy_sync_clients(self):
        out_dir = self.directory / "translated"
        out_dir.mkdir()
        fake_args = SimpleNamespace(
            enable_venv=False,
            enable_winexe=False,
            port=8890,
            env_tool="uv",
            enable_mirror=True,
            mirror_source="-",
            skip_install=True,
            wenyi_python=None,
            wenyi_bridge_url=None,
            wenyi_data_dir=str(self.directory / "wenyi-data"),
            wenyi_cache_dir=str(self.directory / "wenyi-cache"),
            wenyi_timeout=60,
        )
        raw_pdf = self._make_sample_pdf("sample.pdf")
        encoded = base64.b64encode(raw_pdf).decode("ascii")

        with patch.object(server, "output_folder", str(out_dir)), \
                patch.object(server, "args", fake_args, create=True):
            translator = server.PDFTranslator(fake_args)
            client = translator.app.test_client()

            # 1. Legacy synchronous client (no X-PDF2zh-Protocol / asyncJob)
            sync_resp = client.post(
                "/crop",
                json={
                    "fileName": "sample.pdf",
                    "fileContent": encoded,
                    "engine": "pdf2zh_next",
                },
            )
            self.assertEqual(sync_resp.status_code, 200)
            sync_data = sync_resp.get_json()
            self.assertEqual(sync_data["status"], "success")
            self.assertEqual(sync_data["fileList"], ["sample.cut.pdf"])
            self.assertTrue((out_dir / "sample.cut.pdf").is_file())

            # 2. Modern async client (X-PDF2zh-Protocol: accepted)
            async_resp = client.post(
                "/crop",
                headers={"X-PDF2zh-Protocol": "accepted"},
                json={
                    "fileName": "sample.pdf",
                    "fileContent": encoded,
                    "engine": "pdf2zh_next",
                    "asyncJob": True,
                },
            )
            self.assertEqual(async_resp.status_code, 200)
            async_data = async_resp.get_json()
            self.assertEqual(async_data["status"], "accepted")
            crop_task_id = async_data["taskId"]
            self.assertTrue(crop_task_id)

            # Poll /api/tasks and /api/history until completed
            matched = None
            deadline = time.time() + 5.0
            while time.time() < deadline:
                history = client.get("/api/history").get_json()["history"]
                matched = next((item for item in history if item["taskId"] == crop_task_id), None)
                if matched:
                    break
                time.sleep(0.05)

            self.assertIsNotNone(matched)
            self.assertEqual(matched["status"], "success")
            self.assertEqual(matched["fileList"], ["sample.cut.pdf"])
            self.assertEqual(matched["config"]["outputTypes"], ["origin-cut"])

            # 3. Terminal cropped input is rejected synchronously with 400
            bad_resp = client.post(
                "/crop",
                headers={"X-PDF2zh-Protocol": "accepted"},
                json={
                    "fileName": "sample.cut.pdf",
                    "fileContent": encoded,
                    "engine": "pdf2zh_next",
                    "asyncJob": True,
                },
            )
            self.assertEqual(bad_resp.status_code, 400)
            self.assertEqual(bad_resp.get_json()["errorType"], "InvalidPDFOperation")

            # 4. Wenyi engine is rejected synchronously on /crop with 400
            wenyi_resp = client.post(
                "/crop",
                headers={"X-PDF2zh-Protocol": "accepted"},
                json={
                    "fileName": "sample.pdf",
                    "fileContent": encoded,
                    "engine": "wenyi",
                    "llm_api": {"service": "deepseek", "apiKey": "sk-test123456"},
                    "asyncJob": True,
                },
            )
            self.assertEqual(wenyi_resp.status_code, 400)
            self.assertIn("supports translation only", wenyi_resp.get_json()["message"])

            # 5. OmniPaper stacked .bilingual.pdf crops into single-column .mono-cut.pdf
            bi_resp = client.post(
                "/crop",
                json={
                    "fileName": "arXiv-1706.03762.zh-CN.bilingual.pdf",
                    "fileContent": encoded,
                    "engine": "pdf2zh_next",
                },
            )
            self.assertEqual(bi_resp.status_code, 200, bi_resp.get_json())
            self.assertEqual(
                bi_resp.get_json()["fileList"],
                ["arXiv-1706.03762.zh-CN.mono-cut.pdf"],
            )
            self.assertTrue(
                (out_dir / "arXiv-1706.03762.zh-CN.mono-cut.pdf").is_file()
            )

    def test_log_tee_sanitizes_ansi_and_secrets_and_rotates(self):
        from utils.log_tee import _RotatingLogSink, sanitize_log_text

        fake_openai = "sk-" + "proj" + "1234567890abcdef1234"
        fake_google = "AIza" + "SyAbCdEfGhIjKlMnOpQrStUvWx"
        raw = f"\x1b[32mINFO\x1b[0m key={fake_openai} g={fake_google} api_key=mysecretvalue123\n"
        cleaned = sanitize_log_text(raw)
        self.assertNotIn("\x1b[", cleaned)
        self.assertNotIn(fake_openai, cleaned)
        self.assertNotIn(fake_google, cleaned)
        self.assertNotIn("mysecretvalue123", cleaned)
        self.assertIn("sk-proj****", cleaned)
        self.assertIn("api_key=****", cleaned)

        log_path = self.directory / "server.log"
        sink = _RotatingLogSink(str(log_path), max_bytes=1024, backup_count=2)
        for i in range(12):
            sink.write_text(f"line-{i}-" + ("x" * 120) + "\n")

        self.assertTrue(log_path.is_file())
        self.assertTrue((self.directory / "server.log.1").is_file())

    def test_task_manager_preserves_model_name_and_handles_cancel_stopper_race(self):
        local_mgr = TaskManager()
        local_mgr.add_task(
            "t-model",
            {
                "taskId": "t-model",
                "fileName": "demo.pdf",
                "engine": "pdf2zh_next",
                "service": "deepseek",
                "modelName": "deepseek-chat",
                "progress": 0,
                "status": "开始翻译",
                "message": "init",
            },
        )
        local_mgr.complete_task("t-model", "success", file_list=["demo-dual.pdf"])
        history = local_mgr.get_history()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["modelName"], "deepseek-chat")

        # Cancel before stopper is registered -> set_stopper invokes stopper immediately and returns False
        stopped = []
        local_mgr.add_task(
            "t-race",
            {
                "taskId": "t-race",
                "fileName": "race.pdf",
                "engine": "pdf2zh_next",
                "progress": 10,
                "status": "翻译中",
                "message": "running",
            },
        )
        self.assertTrue(local_mgr.cancel_task("t-race"))
        self.assertTrue(local_mgr.is_cancelled("t-race"))
        registered = local_mgr.set_stopper("t-race", lambda: stopped.append("stopped"))
        self.assertFalse(registered)
        self.assertEqual(stopped, ["stopped"])

    def test_cancel_endpoint_accepts_pdf2zh_next_tasks_and_exposes_log_file_in_config(self):
        out_dir = self.directory / "translated"
        out_dir.mkdir()
        fake_args = SimpleNamespace(
            enable_venv=False,
            enable_winexe=False,
            port=8890,
            env_tool="uv",
            enable_mirror=True,
            mirror_source="-",
            skip_install=True,
            wenyi_python=None,
            wenyi_bridge_url=None,
            wenyi_data_dir=str(self.directory / "wenyi-data"),
            wenyi_cache_dir=str(self.directory / "wenyi-cache"),
            wenyi_timeout=60,
        )
        stopped = []
        with patch.object(server, "output_folder", str(out_dir)), \
                patch.object(server, "args", fake_args, create=True):
            translator = server.PDFTranslator(fake_args)
            client = translator.app.test_client()

            cfg_resp = client.get("/api/config")
            self.assertEqual(cfg_resp.status_code, 200)
            self.assertIn("log_file", cfg_resp.get_json()["config"])

            task_id = "cancel-pdf2zh-next"
            task_manager.add_task(
                task_id,
                {
                    "taskId": task_id,
                    "fileName": "paper.pdf",
                    "engine": "pdf2zh_next",
                    "progress": 42,
                    "status": "翻译中",
                    "message": "translate 4/10",
                },
            )
            task_manager.set_stopper(task_id, lambda: stopped.append(task_id))

            resp = client.post("/api/task/cancel", json={"taskId": task_id})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.get_json()["status"], "success")
            self.assertEqual(stopped, [task_id])

    def test_error_catalog_compound_rules_skip_retry_noise_and_record_unknown_fingerprints(self):
        from utils.error_catalog import (
            classify_error_blob,
            classify_error_message,
            read_unknown_errors,
            record_unknown_error,
        )

        # Compound matches vs zero false-positive checks
        self.assertEqual(
            classify_error_message(
                "RateLimitError: Error code: 429 - {'error': {'code': 'insufficient_quota'}}"
            )["errorCode"],
            "API_QUOTA_EXCEEDED",
        )
        self.assertEqual(
            classify_error_message(
                "Error code: 404 - {'error': {'code': 'model_not_found', 'message': 'The model `foo` does not exist'}}"
            )["errorCode"],
            "API_MODEL_NOT_FOUND",
        )
        self.assertEqual(
            classify_error_message(
                "FileNotFoundError: [Errno 2] File /tmp/missing.pdf does not exist"
            )["errorCode"],
            "UNKNOWN_ERROR",
        )

        # Tail-first classification ignores recovered tenacity retry lines earlier in the log
        multi_line_log = "\n".join([
            "WARNING: Retrying chat_completions due to 429 Too Many Requests in 2.0 seconds...",
            "translate 3/10",
            "Traceback (most recent call last):",
            '  File "/app/site-packages/pypdf/_reader.py", line 412, in _decrypt',
            "pypdf.errors.FileNotDecryptedError: File has not been decrypted",
        ])
        self.assertEqual(
            classify_error_blob(multi_line_log)["errorCode"],
            "PDF_ENCRYPTED_OR_CORRUPTED",
        )

        # Unknown error ledger deduplicates by normalized fingerprint and redacts secrets + user home paths
        log_dir = self.directory / "logs"
        fake_key = "sk-" + "live" + "9876543210abcdef1234"
        fp1 = record_unknown_error(
            f"Traceback:\n  File '/Users/alice/app/run.py', line 99\nCustomVendorError: token {fake_key} rejected at step 12",
            engine="pdf2zh_next",
            service="custom",
            error_type="CustomVendorError",
            exit_code=1,
            log_dir=str(log_dir),
        )
        fp2 = record_unknown_error(
            f"CustomVendorError: token {fake_key} rejected at step 87",
            engine="pdf2zh_next",
            service="custom",
            error_type="CustomVendorError",
            exit_code=1,
            log_dir=str(log_dir),
        )
        self.assertEqual(fp1, fp2)
        entries = read_unknown_errors(log_dir=str(log_dir))
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["count"], 2)
        self.assertNotIn(fake_key, entries[0]["sample"])
        self.assertNotIn("/Users/alice", entries[0]["sample"])

    def test_fifo_execution_slot_queues_excess_jobs_and_cancels_queued_tasks_instantly(self):
        import threading
        from utils.task_manager import TaskQueueCancelledError

        mgr = TaskManager(max_concurrent=1)
        for tid in ("t1", "t2", "t3"):
            mgr.add_task(tid, {"taskId": tid, "active": True, "finished": False, "status": "开始翻译", "message": "init"})

        t1_entered = threading.Event()
        release_t1 = threading.Event()
        t3_entered = threading.Event()
        t2_cancelled_exc = []

        def worker1():
            with mgr.execution_slot("t1"):
                t1_entered.set()
                release_t1.wait(timeout=5.0)
                mgr.complete_task("t1", "success")

        def worker2():
            try:
                with mgr.execution_slot("t2"):
                    pass
            except TaskQueueCancelledError as exc:
                t2_cancelled_exc.append(str(exc))

        def worker3():
            with mgr.execution_slot("t3"):
                t3_entered.set()
                mgr.complete_task("t3", "success")

        th1 = threading.Thread(target=worker1, daemon=True)
        th1.start()
        self.assertTrue(t1_entered.wait(timeout=2.0))

        th2 = threading.Thread(target=worker2, daemon=True)
        th3 = threading.Thread(target=worker3, daemon=True)
        th2.start()
        deadline = time.time() + 2.0
        while time.time() < deadline and mgr.get_task("t2")["status"] != "排队中":
            time.sleep(0.02)
        th3.start()
        deadline = time.time() + 2.0
        while time.time() < deadline and mgr.get_task("t3")["status"] != "排队中":
            time.sleep(0.02)

        self.assertEqual(mgr.get_task("t2")["queuePosition"], 1)
        self.assertEqual(mgr.get_task("t3")["queuePosition"], 2)

        # Cancel queued t2 -> wakes immediately without waiting for t1, and shifts t3 to queuePosition 1
        self.assertTrue(mgr.cancel_task("t2", message="用户取消排队"))
        th2.join(timeout=1.5)
        self.assertFalse(th2.is_alive())
        self.assertEqual(len(t2_cancelled_exc), 1)
        self.assertEqual(mgr.get_task("t3")["queuePosition"], 1)

        # Release t1 -> t3 acquires slot and completes
        release_t1.set()
        self.assertTrue(t3_entered.wait(timeout=2.0))
        th1.join(timeout=1.5)
        th3.join(timeout=1.5)

    def test_per_task_log_and_doctor_endpoints_return_sanitized_diagnostics(self):
        out_dir = self.directory / "translated"
        cfg_dir = self.directory / "config"
        log_dir = self.directory / "logs"
        out_dir.mkdir()
        cfg_dir.mkdir()
        log_dir.mkdir()
        fake_args = SimpleNamespace(
            enable_venv=False,
            enable_winexe=False,
            port=8890,
            env_tool="uv",
            enable_mirror=True,
            mirror_source="-",
            skip_install=True,
            max_concurrent_jobs=1,
            wenyi_python=None,
            wenyi_bridge_url=None,
            wenyi_data_dir=str(self.directory / "wenyi-data"),
            wenyi_cache_dir=str(self.directory / "wenyi-cache"),
            wenyi_timeout=60,
        )

        with patch.object(server, "root_path", str(self.directory)), \
                patch.object(server, "output_folder", str(out_dir)), \
                patch.object(server, "config_folder", str(cfg_dir)), \
                patch.object(server, "active_log_file", return_value=str(log_dir / "server.log")), \
                patch.object(server, "args", fake_args, create=True):
            translator = server.PDFTranslator(fake_args)
            client = translator.app.test_client()

            tid = "task-log-check"
            task_manager.add_task(
                tid,
                {
                    "taskId": tid,
                    "active": True,
                    "finished": False,
                    "fileName": "paper.pdf",
                    "engine": "pdf2zh_next",
                    "service": "deepseek",
                    "status": "running",
                    "progress": 50,
                },
            )
            fake_secret = "sk-" + "demo" + "1234567890abcdef1234"
            execute_mod.append_task_log(tid, f"translate 5/10 (key={fake_secret})")
            # Unclassified runtime failure attaches errorFingerprint and records into unknown_errors.json
            payload = translator._exception_payload(
                RuntimeError("BrandNewUnhandledCrash: unexpected layout tensor"),
                context="/translate",
                task_id=tid,
            )
            self.assertIn("errorFingerprint", payload)
            task_manager.complete_task(tid, "failed", payload["message"], error=payload["message"], result=payload)
            execute_mod.clear_engine_tail(tid)

            # Log endpoint retains sanitized task log even after task completion
            log_resp = client.get(f"/api/task/{tid}/log")
            self.assertEqual(log_resp.status_code, 200)
            log_json = log_resp.get_json()
            self.assertEqual(log_json["status"], "success")
            joined_lines = "\n".join(log_json["lines"])
            self.assertIn("translate 5/10", joined_lines)
            self.assertNotIn(fake_secret, joined_lines)
            self.assertIn("BrandNewUnhandledCrash", log_json["reportText"])
            self.assertNotIn(fake_secret, log_json["reportText"])

            # Doctor endpoint summarizes directories, unknown error fingerprints, and copyable reportText
            doc_resp = client.get("/api/doctor")
            self.assertEqual(doc_resp.status_code, 200)
            doc_json = doc_resp.get_json()
            self.assertEqual(doc_json["status"], "success")
            self.assertTrue(any(u["fingerprint"] == payload["errorFingerprint"] for u in doc_json["unknownErrors"]))
            self.assertIn("=== Zotero-PDF2zh 脱敏排障报告 ===", doc_json["reportText"])
            self.assertIn(f"#{payload['errorFingerprint']}", doc_json["reportText"])

            english_log = client.get(f"/api/task/{tid}/log?lang=en").get_json()
            self.assertEqual(english_log["lines"], log_json["lines"])
            self.assertIn(f"Task ID: {tid}", english_log["reportText"])
            english_doc = client.get("/api/doctor?lang=en").get_json()
            self.assertIn("Zotero-PDF2zh redacted diagnostic report", english_doc["reportText"])
            self.assertIn(f"#{payload['errorFingerprint']}", english_doc["reportText"])
            self.assertNotIn(fake_secret, english_doc["reportText"])


if __name__ == "__main__":
    unittest.main()

