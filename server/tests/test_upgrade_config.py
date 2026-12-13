import json
from pathlib import Path
import shutil
import tempfile
import unittest

from utils.config_migration import prepare_config_files


class UpgradeConfigTest(unittest.TestCase):
    def test_upgrade_420_preserves_custom_packages_and_is_idempotent(self):
        template = Path(__file__).resolve().parents[1] / "config" / "venv.json.example"
        with tempfile.TemporaryDirectory() as directory:
            active = Path(directory) / "venv.json"
            shutil.copyfile(template, active.with_suffix(".json.example"))
            old = {
                tool: {"packages": ["babeldoc==0.7.1", "my-extra==1"], "custom": True}
                for tool in ("uv", "conda")
            }
            active.write_text(json.dumps({"pdf2zh_next": old}), encoding="utf-8")
            paths = {"venv": str(active)}
            prepare_config_files(paths)
            first = active.read_bytes()
            for tool in old:
                config = json.loads(first)["pdf2zh_next"][tool]
                self.assertTrue(config["custom"])
                packages = config["packages"]
                self.assertEqual(packages.count("my-extra==1"), 1)
                self.assertEqual(
                    [p for p in packages if p.lower().startswith("babeldoc==")],
                    ["BabelDOC==0.8.2"],
                )
            prepare_config_files(paths)
            self.assertEqual(active.read_bytes(), first)
