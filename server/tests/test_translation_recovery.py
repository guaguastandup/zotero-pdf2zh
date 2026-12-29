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
        attempts = iter(["print('httpx.ReadTimeout: timed out'); exit(1)", "print('ready')", "print('PDF2ZH_PROBE ready')"])
        with patch("utils.asset_warmup.subprocess.Popen",
                   side_effect=lambda *a, **kw: launch([sys.executable, '-c', next(attempts)], **kw)) as run, \
                patch.object(warmer, "_wait_retry", create=True) as wait:
            warmer.prepare(Path(sys.executable), os.environ.copy())
            warmer.prepare(Path(sys.executable), os.environ.copy())
        self.assertEqual(run.call_count, 3)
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

    def test_concurrent_workers_wait_for_active_probe_without_dropping(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        # Put Bilibili in long cooldown and Bing in an expired 1-failure state so
        # the first worker wins Bing's single recovery probe.
        t_idx, _ = self.gate.acquire(r.INDEX, 3, primary=True)
        self.gate.finish(r.INDEX, t_idx, "HTTP-429", retry_after=120)
        t_edge, _ = self.gate.acquire(r.EDGE, 2)
        self.gate.finish(r.EDGE, t_edge, "timeout")
        self.pool.failover = "HTTP-429"
        # Expire Bing cooldown while keeping failures=1 so next acquire starts a probe.
        from contextlib import closing
        import sqlite3
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE pool SET until=0 WHERE service=?", (r.EDGE,))

        probe_started = threading.Event()
        release_probe = threading.Event()
        calls = []

        def slow_edge(client, text):
            calls.append(text)
            if text == "first":
                probe_started.set()
                release_probe.wait(3)
            return "译:" + text

        with patch.object(r, "_index", side_effect=AssertionError("should not hit primary")) as primary, \
                patch.object(r.bing_edge, "translate", side_effect=slow_edge), \
                ThreadPoolExecutor(max_workers=3) as executor:
            f1 = executor.submit(self.pool.translate, self.client, "first")
            self.assertTrue(probe_started.wait(2))
            f2 = executor.submit(self.pool.translate, self.client, "second")
            f3 = executor.submit(self.pool.translate, self.client, "third")
            # Let siblings enter _wait_probe before releasing the probe.
            r.time.sleep(0.08)
            release_probe.set()
            results = [f1.result(timeout=4), f2.result(timeout=4), f3.result(timeout=4)]
        self.assertEqual(results, ["译:first", "译:second", "译:third"])
        self.assertEqual(self.pool.counts["unresolved"], 0)
        primary.assert_not_called()

    def test_concurrent_cooldown_uses_single_flight_recovery_budget(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        t_idx, _ = self.gate.acquire(r.INDEX, 3, primary=True)
        self.gate.finish(r.INDEX, t_idx, "timeout")
        t_edge, _ = self.gate.acquire(r.EDGE, 2)
        self.gate.finish(r.EDGE, t_edge, "timeout")
        # Shorten cooldowns to 0.25s for a fast real-time concurrency test.
        from contextlib import closing
        import sqlite3
        soon = r.time.time() + 0.25
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE pool SET until=? WHERE service IN (?, ?)", (soon, r.INDEX, r.EDGE))

        with patch.object(r, "_index", side_effect=lambda c, text, *a: "B:" + text), \
                patch.object(r.bing_edge, "translate", side_effect=TimeoutError()), \
                ThreadPoolExecutor(max_workers=3) as executor:
            futures = [executor.submit(self.pool.translate, self.client, f"p{i}") for i in range(3)]
            results = [f.result(timeout=4) for f in futures]
        self.assertEqual(results, ["B:p0", "B:p1", "B:p2"])
        self.assertEqual(self.pool.counts["unresolved"], 0)
        # Only one leader should have consumed a recovery attempt.
        self.assertEqual(self.pool.recovery_attempts, 5)

    def test_three_concurrent_workers_do_not_hit_bing_busy(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        self.pool.failover = "HTTP-429"
        barrier = threading.Barrier(3, timeout=3)

        def concurrent_edge(client, text):
            barrier.wait()
            return "必应:" + text

        with patch.object(r, "_index", side_effect=AssertionError("unexpected primary")), \
                patch.object(r.bing_edge, "translate", side_effect=concurrent_edge), \
                ThreadPoolExecutor(max_workers=3) as executor:
            futures = [executor.submit(self.pool.translate, self.client, f"p{i}") for i in range(3)]
            results = [f.result(timeout=4) for f in futures]
        self.assertEqual(results, ["必应:p0", "必应:p1", "必应:p2"])
        self.assertEqual(self.pool.counts["unresolved"], 0)
        self.assertEqual(self.pool.failover, "HTTP-429")

    def test_bing_timeout_aligned_and_sessions_isolated_by_service(self):
        class FakeSession:
            def __init__(self):
                self.posts = []
                self.closed = False

            def post(self, url, **kwargs):
                self.posts.append((url, kwargs))
                if "bilibili" in url:
                    raise TimeoutError()
                resp = Mock(status_code=200)
                resp.json.return_value = [{"translations": [{"text": "译文"}]}]
                return resp

            def close(self):
                self.closed = True

        created = []
        base_session = FakeSession()

        def make_session():
            s = FakeSession()
            created.append(s)
            return s

        client = NS(session=base_session, lang_in="en", lang_out="zh-Hans")
        with patch.dict(sys.modules, {"requests": NS(
            Session=FakeSession, Timeout=TimeoutError, ConnectionError=ConnectionError,
            HTTPError=type("HTTPError", (Exception,), {}),
        )}), patch.object(self.pool, "_borrow_session", side_effect=lambda t, s: make_session()):
            self.assertEqual(self.pool.translate(client, "short"), "译文")
        self.assertEqual(len(created), 2)
        self.assertEqual(base_session.posts, [])
        self.assertEqual(created[1].posts[0][1]["timeout"], (2, 8))
        self.pool.close()
        self.assertTrue(all(s.closed for s in created))

    def test_fallback_result_is_not_cached_in_primary_cache(self):
        class Base:
            def translate(self, text):
                result = self.do_translate(text)
                self.cache.set(text, result)
                return result

        class Bing(Base):
            name, lang_in, lang_out = "bing", "en", "zh-Hans"
            cache, do_translate = Mock(), Mock()

        marker = self.path.parent / "miss"
        with patch.dict(sys.modules, {"pdf2zh_next.translator.translator_impl.bing": NS(BingTranslator=Bing)}), \
                patch.dict(os.environ, {"ZOTERO_POOL_MISS": str(marker)}), \
                patch.object(r, "_shared_gate", return_value=self.gate), \
                patch.object(r, "_index", side_effect=TimeoutError()), \
                patch.object(r.bing_edge, "translate", return_value="必应译文"):
            restore = r.install(r.HYBRID)
            try:
                self.assertEqual(Bing().translate("Hello world"), "必应译文")
                self.assertFalse(marker.exists())
                Bing.cache.set.assert_not_called()
            finally:
                restore()

    def test_truncated_tpm_and_healthcheck_residual_cooldown_do_not_lock_pdf_out_of_primary(self):
        # 1) Single truncated paragraph (finish_reason=length) falls back to Bing, next paragraph still uses Bilibili.
        trunc = Mock(status_code=200)
        trunc.json.return_value = {"choices": [{"finish_reason": "length", "message": {"content": "截断"}}]}
        ok = Mock(status_code=200)
        ok.json.return_value = {"choices": [{"finish_reason": "stop", "message": {"content": "正常"}}]}
        self.client.session = Mock()
        self.client.session.post.side_effect = [trunc, ok]
        with patch.object(r.bing_edge, "translate", return_value="必应补译") as edge:
            self.assertEqual(self.pool.translate(self.client, "very long"), "必应补译")
            self.assertIsNone(self.pool.failover)
            self.assertEqual(self.pool.translate(self.client, "normal"), "正常")
            edge.assert_called_once()

        # 2) TPM falls back without setting permanent failover.
        tpm_gate = r.Gate(self.path.parent / "tpm.db")
        tpm_pool = r.Hybrid(tpm_gate)
        with patch.object(r.time, "time", return_value=2000) as clock, \
                patch.object(r, "_index", return_value="恢复B站") as primary, \
                patch.object(r.bing_edge, "translate", return_value="必应TPM"):
            tpm_gate.record_tokens(100001)
            self.assertEqual(tpm_pool.translate(self.client, "over tpm"), "必应TPM")
            self.assertIsNone(tpm_pool.failover)
            clock.return_value += 61
            self.assertEqual(tpm_pool.translate(self.client, "after window"), "恢复B站")
            primary.assert_called_once()

        # 3) Initial health check "Hello" hitting brief residual cooldown does not lock out primary.
        hc_gate = r.Gate(self.path.parent / "hc.db")
        fresh = r.Hybrid(hc_gate)
        with patch.object(r.time, "time", return_value=3000) as clock:
            ticket, _ = hc_gate.acquire(r.INDEX, 3, primary=True)
            hc_gate.finish(r.INDEX, ticket, "HTTP-429")
            clock.return_value += 3  # 2s left <= 8s
            with patch.object(r.bing_edge, "translate", return_value="你好"):
                self.assertEqual(fresh.translate(self.client, "Hello"), "你好")
            self.assertIsNone(fresh.failover)

    def test_failed_probe_releases_lease_without_resetting_failures(self):
        with patch.object(r.time, "time", return_value=5000) as clock:
            t1, _ = self.gate.acquire(r.INDEX, 3, primary=True)
            self.gate.finish(r.INDEX, t1, "timeout")  # failures=1, until=5008
            clock.return_value += 9
            probe, _, is_probe = self.gate.acquire_detail(r.INDEX, 3, primary=True)
            self.assertTrue(is_probe)
            self.assertGreater(self.gate.status(r.INDEX)[1], 0)
            # Non-cooldown error on probe must release lease but keep failures=1.
            self.gate.finish(r.INDEX, probe, succeeded=False)
            self.assertEqual(self.gate.status(r.INDEX)[1], 0)
            # Next failure should escalate to 15s (index 1), not reset to 8s (index 0).
            clock.return_value += 1
            t2, _ = self.gate.acquire(r.INDEX, 3, primary=True)
            self.gate.finish(r.INDEX, t2, "timeout")
            self.assertAlmostEqual(self.gate.remaining(r.INDEX), 15, delta=0.5)

    def test_warmup_retryable_handles_long_traceback_upstream_race_and_caps_retry_after(self):
        from utils.asset_warmup import retryable_warmup
        # Chained RetryError with HTTPStatusError (even without status code in tail).
        self.assertTrue(retryable_warmup("RuntimeError: asset coroutine failed: RetryError[<Future raised HTTPStatusError>]"))
        # Multi-mirror upstream race with 403 + CancelledError from one mirror.
        self.assertTrue(retryable_warmup("HTTP 403 Forbidden\nasyncio.CancelledError\nFailed to get fastest upstream"))
        # Standalone 404 or CancelledError alone remains non-retryable.
        self.assertFalse(retryable_warmup("HTTPStatusError: Client error '404 Not Found'"))
        self.assertFalse(retryable_warmup("asyncio.CancelledError"))

        # Real child with >20-line traceback still preserves earlier 503 status line.
        warmer = AssetWarmup()
        launch = subprocess.Popen
        noisy = "print('HTTPStatusError: 503 Service Unavailable'); " + "; ".join(["print('frame')"] * 30) + "; exit(1)"
        attempts = iter([noisy, "print('ready')", "print('PDF2ZH_PROBE ready')"])
        with patch("utils.asset_warmup.subprocess.Popen",
                   side_effect=lambda *a, **kw: launch([sys.executable, "-c", next(attempts)], **kw)) as run, \
                patch.object(warmer, "_wait_retry") as wait:
            warmer.prepare(Path(sys.executable), os.environ.copy())
        self.assertEqual(run.call_count, 3)
        self.assertEqual(wait.call_count, 1)

        # Excessive Retry-After (>60s) fails fast instead of hanging the task.
        warmer2 = AssetWarmup()
        with patch.object(warmer2, "_run", side_effect=AssetWarmupError("HTTP 429 Retry-After: 900")) as run2, \
                patch.object(warmer2, "_wait_retry") as wait2:
            with self.assertRaises(AssetWarmupError):
                warmer2.prepare(Path(sys.executable), {})
        self.assertEqual(run2.call_count, 1)
        wait2.assert_not_called()

    def test_warmup_forwards_retry_stage_to_waiting_task(self):
        import threading
        from utils.task_manager import task_manager
        warmer = AssetWarmup()
        entered = threading.Event()
        proceed = threading.Event()
        task_id = "waiting-warmup-task"
        task_manager.add_task(task_id, {"taskId": task_id, "progress": 0, "message": ""})
        self.addCleanup(lambda: task_manager.active_tasks.pop(task_id, None))

        calls = {"n": 0}

        def fake_run(python, env, tid, deadline):
            calls["n"] += 1
            if calls["n"] == 1:
                entered.set()
                proceed.wait(3)
                raise AssetWarmupError("httpx.ReadTimeout: timed out")

        with patch("utils.asset_warmup._runtime_key", return_value="same"), \
                patch.object(warmer, "_run", side_effect=fake_run), \
                patch.object(warmer, "_wait_retry", side_effect=lambda *a: None):
            bg = threading.Thread(target=warmer.prepare, args=(Path(sys.executable), {}))
            fg = threading.Thread(target=warmer.prepare, args=(Path(sys.executable), {}, task_id))
            bg.start()
            self.assertTrue(entered.wait(2))
            fg.start()
            r.time.sleep(0.08)
            proceed.set()
            bg.join(3)
            fg.join(3)
        self.assertIn("2/3", (task_manager.get_task(task_id) or {}).get("message", ""))

    def test_consecutive_403_fuses_primary_for_remaining_paragraphs(self):
        class HttpError(Exception):
            def __init__(self, code):
                self.response = NS(status_code=code, headers={})

        self.client.session = Mock()
        self.client.session.post.side_effect = HttpError(403)
        with patch.dict(sys.modules, {"requests": NS(
            Timeout=TimeoutError, ConnectionError=ConnectionError, HTTPError=HttpError,
        )}), patch.object(r.bing_edge, "translate", return_value="必应接管") as edge:
            for idx in range(3):
                with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
                    self.pool.translate(self.client, f"denied-{idx}")
            # Denied paragraphs themselves were never forwarded to Bing.
            edge.assert_not_called()
            self.assertEqual(self.client.session.post.call_count, 3)
            # Subsequent paragraphs switch cleanly to Bing without hammering Bilibili.
            self.assertEqual(self.pool.translate(self.client, "remaining"), "必应接管")
            edge.assert_called_once()
            self.assertEqual(self.client.session.post.call_count, 3)
