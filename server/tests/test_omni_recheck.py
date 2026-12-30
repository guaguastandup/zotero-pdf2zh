import base64
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from flask import Flask
import omni_local
from omni_paper import import_paper


class RecheckTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        app = Flask(__name__)
        app.config.update(OMNI_DATA_DIR=temp.name, OMNI_ZOTERO_PAIR={"token":"test"})
        with patch.object(omni_local, "HERE", Path(temp.name)):
            omni_local.register(app)
        self.engine = app.extensions["omni_engine"]
        self.addCleanup(self.engine.close)
        for handler in app.extensions["omni_log_handlers"]:
            self.addCleanup(handler.close)
            self.addCleanup(omni_local.logging.getLogger("omni_paper.local").removeHandler, handler)
        self.client = app.test_client()
        raw = br"\documentclass{article}\begin{document}Hello world.\end{document}"
        self.paper = import_paper(dict(name="main.tex", content=base64.b64encode(raw).decode()))
        self.api = dict(model="test", apiUrl="https://example.com/v1")
        self.job = "a"*40
        self.mock = patch.object(self.engine, "_translate", side_effect=AssertionError("model called"))
        self.translate = self.mock.start()
        self.addCleanup(self.mock.stop)
        self.addCleanup(self.translate.assert_not_called)

    def post(self, action, job=None, **kw):
        return self.client.post("http://127.0.0.1:8811/api/omni-paper/"+action,
            json=dict(job=job or self.job, **kw), headers={"X-Omni-Client":"zotero-pdf2zh","X-Omni-Session":"test"})

    def fail_job(self, job, auto=True):
        self.engine.create(self.paper, self.api, job, allow_pdf_fallback=auto)
        with patch("omni_paper.pipeline._typeset_with_fallback", side_effect=RuntimeError("native_compiler_unavailable")):
            self.engine.run(job, self.api, None)

    def finished(self):
        end = time.monotonic()+5
        while self.engine.active and time.monotonic() < end:
            time.sleep(0.01)
        self.assertIsNone(self.engine.active)
        return self.post("result").json

    def test_restored_check_is_reported_once_without_new_work(self):
        self.fail_job(self.job)
        state = self.engine.status(self.job)
        state.update(state="paused", checkedOnly=True, preflightPassed=True, error=None)
        self.engine.store.save(state)
        with self.assertLogs("omni_paper.local", level="INFO") as logs:
            for _ in range(3):
                self.assertEqual(self.post("result").json["state"], "paused")
        self.assertEqual(len(logs.output), 1)
        self.assertIn("请在 Zotero 中继续翻译", logs.output[0])

    def test_install_is_bound_to_revision_without_browser_polling(self):
        other = "b"*40
        self.fail_job(self.job)
        self.fail_job(other)
        gate = threading.Event()
        def setup(start=False):
            if start:
                gate.wait(3)
            return dict(stage="ready" if gate.is_set() else "idle")
        with patch("omni_paper.tex_setup.setup", side_effect=setup), patch(
            "omni_paper.pipeline._typeset_with_fallback", return_value=("main",{},b"pdf","xelatex")
        ) as build:
            self.assertEqual(self.post("tex-setup", revision=0, start=True).status_code, 202)
            self.assertNotEqual(self.post("tex-setup", revision=0, start=True).status_code, 202)
            self.assertEqual(self.post("pdf-fallback", revision=0).status_code, 409)
            self.assertEqual(self.post("result",other).json["revision"],0)
            gate.set()
            r = self.finished()
            self.assertEqual((r["state"], r["revision"], r["usage"]["requests"]), ("paused",1,0))
            self.assertTrue(r["checkedOnly"] and r["checkedAt"] and r["canFallback"])
            self.assertIsNone(r["error"])
            self.post("result")
            self.post("history")
            self.assertEqual(self.post("recheck", revision=0).status_code,400)
            build.assert_called_once()
            self.assertTrue(build.call_args.kwargs["preflight"])
            self.assertEqual(self.post("pdf-fallback", revision=1).json["state"], "pdf_fallback")
            self.assertEqual(self.post("pdf-fallback", revision=1).status_code,400)
            with self.assertRaises(ValueError):
                self.engine.resume(self.job, self.api, 2)

    def test_recheck_reports_new_failure_and_does_not_bypass_billing_guard(self):
        self.fail_job(self.job)
        missing = RuntimeError("native_compile_failed")
        missing.detail = "reason=missing paralist.sty"
        with patch("omni_paper.pipeline._typeset_with_fallback", side_effect=missing):
            self.assertEqual(self.post("recheck", revision=0).status_code,202)
            r = self.finished()
        self.assertEqual(r["missingFile"],"paralist.sty")
        self.assertFalse(r["preflightPassed"])
        for update in (dict(pending=[1]),dict(issues={"1":{"uncertain":True}}),dict(usage={"requests":1}),dict(allowPdfFallback=False)):
            state = self.engine.store.get(self.job)
            self.engine.store.save(dict(state, **update))
            self.assertEqual(self.post("pdf-fallback",revision=1).status_code,400)
            self.engine.store.save(state)

    def test_new_job_joins_install_once_and_waits_for_confirmation(self):
        self.engine.create(self.paper, self.api, self.job)
        with patch("omni_paper.tex_setup.setup", side_effect=[dict(stage="download"), dict(stage="ready")]) as setup, patch(
            "omni_paper.pipeline._typeset_with_fallback", return_value=("main",{},b"pdf","xelatex")
        ) as build:
            self.engine.run(self.job, self.api, None)
        self.assertEqual([c.args for c in setup.call_args_list], [(), ()])
        build.assert_called_once()
        row = self.finished()
        self.assertEqual(row["state"], "paused")
        self.assertTrue(row["checkedOnly"])
        self.assertFalse(row["installing"])

    def test_stop_during_install_does_not_restart(self):
        self.fail_job(self.job)
        gate = threading.Event()
        def setup(start=False):
            if start:
                gate.wait(3)
            return dict(stage="ready")
        with patch("omni_paper.tex_setup.setup",side_effect=setup), patch("omni_paper.pipeline._typeset_with_fallback") as build:
            self.assertEqual(self.post("tex-setup", revision=0, start=True).status_code,202)
            self.assertEqual(self.post("stop",revision=1).status_code,200)
            gate.set()
            self.assertEqual(self.finished()["state"],"stopped")
            build.assert_not_called()
