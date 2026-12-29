"""Job-local diagnostics and monotonic progress with no external model calls."""
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from utils import hook_report
from utils.config import Config
from utils.task_manager import TaskManager


class ProgressEffectsTest(unittest.TestCase):
    def config(self, **data):
        return Config(dict(engine="pdf2zh_next", next_service="openai", tableMode="fixed",
                           mathCompatibility=True, skipReferences=True, **data))

    def test_forced_ocr_keeps_table_text_and_auto_keeps_hooks(self):
        c = self.config(ocr=True)
        self.assertTrue(c.translate_table_text and c.skip_references)
        self.assertFalse(c.table_mode or c.math_compatibility)
        self.assertEqual(c.ocr_fallbacks, ["tables", "math"])
        auto = self.config(autoOcr=True)
        self.assertTrue(auto.math_compatibility)
        self.assertEqual(auto.table_mode, "fixed")
        kept = Config(dict(
            engine="pdf2zh_next", next_service="openai",
            tableMode="preserve", ocr=True,
        ))
        self.assertIsNone(kept.table_mode)
        self.assertFalse(kept.translate_table_text)
        self.assertEqual(kept.ocr_fallbacks, ["tables"])

    def test_aggregate_and_sanitize_then_clean(self):
        effects = {}
        with hook_report.job_report(self.config(), effects) as env, patch.dict(os.environ, env):
            folder = Path(env[hook_report.ENV])
            hook_report.record("tables", "applied", count=4, preserved=2, file="private")
            hook_report.record("tables", "applied", count=5)
            hook_report.record("references", "fuse")
            (folder / "math-bad.json").write_text('{"status":"private"}')
            (folder / "references-part.json").write_text("{")
        self.assertFalse(folder.exists())
        self.assertEqual(effects["tables"], dict(status="applied", count=9, preserved=2))
        self.assertEqual(effects["references"]["status"], "fuse")
        self.assertEqual(effects["math"], {"status": "unknown"})

    def test_progress_does_not_regress_and_only_finishes_on_success(self):
        manager = TaskManager()
        manager.add_task("id", {"progress": 0})
        for value, expected in [(80, 80), (0, 80), (None, 80), (100, 99), (95, 99)]:
            manager.update_task("id", dict(progress=value))
            self.assertEqual(manager.get_task("id")["progress"], expected)
        manager.update_task("id", {"effects": {"tables": {"status": "none"}}})
        manager.complete_task("id", "success")
        manager.update_task("id", {"progress": 0})
        self.assertEqual(manager.get_task("id")["progress"], 100)
        self.assertEqual(manager.get_history()[0]["effects"]["tables"]["status"], "none")
