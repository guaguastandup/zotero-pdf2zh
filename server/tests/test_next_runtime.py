"""Interpreter ownership, Windows console handoff and translation preflight."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import server
from utils import deepseek_thinking, execute, next_runtime
from utils.config import Config
from utils.error_catalog import EngineSetupError
from utils.table_runtime import prepare_table_runtime_command
from utils.venv import VirtualEnvManager


class NextRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.scripts = self.root / "Scripts"
        self.scripts.mkdir()
        self.exe = self.scripts / "pdf2zh_next.exe"
        self.exe.touch()

    def test_managed_python_has_priority_over_existing_launcher(self):
        engine = "pdf2zh_next"
        manager = VirtualEnvManager(None, None, "uv")
        manager.ensured_env[engine] = ("uv", self.root)
        python = self.scripts / "python.exe"
        python.touch()
        manager.is_windows = True
        for prefix in ([engine], ["python", "-m", engine], ["python3.13", "-u", "-m", engine + ".main"]):
            with self.subTest(prefix=prefix), patch.object(manager, "ensure_env", return_value=True) as ensure, \
                    patch.object(manager, "_existing", return_value=("uv", self.root, python)):
                cmd, env = manager.get_command_and_env([*prefix, "paper.pdf", "--bing"])
                ensure.assert_called_once_with(engine)
                self.assertEqual(cmd, [str(python), "-u", "-m", "pdf2zh_next.main", "paper.pdf", "--bing"])
                native = prepare_table_runtime_command(cmd, native_console=True, env=env)
                self.assertEqual(native[0], str(python))
                self.assertEqual(native[3:], ["none", "paper.pdf", "--bing"])

    def test_windows_launcher_locations(self):
        # Simulated Windows layouts, including a pip user Scripts directory
        # with neither adjacent Python nor a Python in its parent.
        for relative in ("Scripts/python.exe", "python.exe", "other/python.exe"):
            with self.subTest(relative=relative):
                python = self.root / relative
                python.parent.mkdir(exist_ok=True)
                python.touch()
                self.addCleanup(python.unlink, missing_ok=True)
                report = json.dumps(dict(state="ok", version="2.10.2", module="engine",
                                         scripts=[str(self.scripts)]))
                with patch.object(sys, "executable", str(python)), \
                        patch.object(next_runtime.shutil, "which", return_value=str(self.exe)), \
                        patch.object(subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=report)) as probe:
                    cmd = prepare_table_runtime_command(
                        ["pdf2zh_next", "paper.pdf", "--openaicompatible"], native_console=True)
                self.assertEqual(cmd[0], str(python))
                self.assertEqual(Path(cmd[2]).name, "table_runner.py")
                self.assertEqual(cmd[3:], ["none", "paper.pdf", "--openaicompatible"])
                self.assertEqual(probe.call_args.args[0][0], cmd[0])
                python.unlink()

    def test_user_site_probe_and_actual_runner_without_adjacent_python(self):
        # Run real interpreter/metadata lookup and the shipped wrapper with a
        # tiny console_scripts fixture. No PDF, upstream API or local keys.
        env = dict(os.environ, PYTHONUSERBASE=str(self.root), PYTHONPATH=str(self.root))
        scheme = "nt_user" if os.name == "nt" else "posix_user"
        folder = Path(subprocess.check_output(
            [sys.executable, "-c", f'import sysconfig; print(sysconfig.get_path("scripts", "{scheme}"))'],
            env=env, text=True).strip())
        folder.mkdir(parents=True, exist_ok=True)
        launcher = folder / ("pdf2zh_next.exe" if os.name == "nt" else "pdf2zh_next")
        launcher.touch(mode=0o755)
        env["PATH"] = str(folder)
        module = self.root / "pdf2zh_next"
        module.mkdir()
        (module / "__init__.py").touch()
        (module / "main.py").write_text('def cli(): print("fixture was called")')
        dist = self.root / "pdf2zh_next-2.10.2.dist-info"
        dist.mkdir()
        (dist / "METADATA").write_text("Name: pdf2zh-next\nVersion: 2.10.2\n")
        (dist / "entry_points.txt").write_text("[console_scripts]\npdf2zh_next = pdf2zh_next.main:cli\n")
        cmd = prepare_table_runtime_command(["pdf2zh_next", "paper.pdf"], native_console=True, env=env)
        self.assertEqual(cmd[0], sys.executable)
        run = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("fixture was called", run.stdout)
        launcher.unlink()
        self.assertEqual(next_runtime.external_next_python(env=env), Path(sys.executable))
        (module / "main.py").unlink()
        with self.assertRaises(EngineSetupError) as err:
            next_runtime.external_next_python(env=env)
        self.assertEqual(err.exception.code, "NEXT_PROBE_FAILED")

    def test_missing_wrong_install_and_probe_failure_have_distinct_hints(self):
        translator = server.PDFTranslator.__new__(server.PDFTranslator)
        for launcher, result, expected in [
            (None, '{"state":"missing"}', "NEXT_ENGINE_MISSING"),
            (self.exe, '{"state":"missing"}', "NEXT_PYTHON_MISMATCH"),
            (self.exe, '{"state":"ok","scripts":["/unrelated"]}', "NEXT_PYTHON_MISMATCH"),
            (self.exe, 'bad output', "NEXT_PROBE_FAILED"),
        ]:
            with self.subTest(code=expected), patch.object(next_runtime.shutil, "which", return_value=launcher), \
                    patch.object(next_runtime, "_candidates", return_value=[Path(sys.executable)]), \
                    patch.object(subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=result)):
                with self.assertRaises(EngineSetupError) as err:
                    next_runtime.external_next_python()
                payload = translator._exception_payload(err.exception, context="/crop-compare")
                self.assertEqual(payload["errorCode"], expected)
                self.assertIn("Start-Server", payload["hint"])

    def test_windows_deepseek_probe_and_runner_share_python(self):
        cfg = self.root / "config.toml"
        cfg.write_text('[deepseek_detail]\ndeepseek_model="deepseek-flash"\n')
        python = self.root / "python3.13.exe"
        with patch.object(sys, "platform", "win32"), patch.object(sys, "stdout", io.StringIO()) as out, \
                patch.object(out, "isatty", return_value=True), \
                patch.object(execute, "_windows_visible_console_size", return_value=(120, 36)), \
                patch.object(execute, "external_next_python", return_value=python), \
                patch("utils.environment_lifecycle.runtime_supports_deepseek_thinking", return_value=True) as probe, \
                patch.object(execute, "execute_with_pipes") as launch:
            execute.execute_with_progress(
                ["pdf2zh_next", "paper.pdf", "--deepseek", "--config-file", str(cfg)],
                None, SimpleNamespace(enable_venv=False), None)
        cmd = launch.call_args.args[0]
        self.assertEqual(probe.call_args.args[0], python)
        self.assertEqual(cmd[0], str(python))
        self.assertTrue(launch.call_args.kwargs["native_console"])
        self.assertIn(deepseek_thinking.FLASH_PATCH_FLAG, cmd)
        self.assertEqual(cmd[cmd.index("--deepseek-thinking-mode") + 1], "disabled")

    def test_deepseek_probe_error_not_mistaken_for_old_version(self):
        cfg = self.root / "config.toml"
        cfg.write_text('[deepseek_detail]\ndeepseek_model="deepseek-v4-flash"\n')
        for reason, code in [("missing-fields-or-cli-mapping", "DEEPSEEK_THINKING_UNSUPPORTED"),
                             ("PackageNotFoundError", "NEXT_PROBE_FAILED")]:
            result = SimpleNamespace(returncode=0, stdout=json.dumps({"supported": False, "reason": reason}))
            with self.subTest(reason=reason), patch.object(subprocess, "run", return_value=result), \
                    self.assertRaises(EngineSetupError) as err:
                deepseek_thinking.prepare_deepseek_runtime_command(
                    [sys.executable, "-u", "-m", "pdf2zh_next.main", "--deepseek", "--config-file", str(cfg)])
            self.assertEqual(err.exception.code, code)

    def test_blank_replacement_model_and_extreme_qps(self):
        req = {"engine": "pdf2zh_next", "next_service": "openailiked", "qps": 1000,
               "llm_api": {"configMode": "replace", "model": " "}}
        with self.assertRaises(EngineSetupError) as err:
            Config(req)
        self.assertEqual(err.exception.code, "API_MODEL_REQUIRED")
        req["llm_api"]["model"] = "valid-id"
        config = Config(req)
        self.assertEqual(config.qps, 1000)
        self.assertIn("1000", config.warnings[0])
        self.assertFalse(Config(dict(req, qps=10)).warnings)
