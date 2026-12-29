"""Exercise Windows path routing with temporary, isolated engine directories."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from utils import auto_update, environment_lifecycle as life
from utils.venv import VirtualEnvManager


class WindowsShortEnvTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / ("a" * 55) / ("b" * 55) / "server"
        self.engine = "pdf2zh_next"
        self.local = self.root / life.ENGINE_ENV_NAMES[self.engine]
        for context in (
            patch.object(life, "SERVER_ROOT", self.root),
            patch.object(life.platform, "system", return_value="Windows"),
            patch.dict(os.environ, LOCALAPPDATA=str(self.base / "user")),
            patch("utils.venv.maybe_prompt_existing_user_update"),
        ):
            context.start()
            self.addCleanup(context.stop)
        self.target = life._uv_install_path(self.engine)

    @staticmethod
    def make_env(path, version=None):
        python = path / "Scripts" / "python.exe"
        python.parent.mkdir(parents=True, exist_ok=True)
        python.touch()
        return python

    def test_routes_are_isolated_and_stable(self):
        self.assertTrue(life._fits_windows_venv(self.target))
        self.assertNotEqual(self.target, self.local)
        self.assertEqual(self.target, life._uv_install_path(self.engine))
        self.assertEqual(len({life._uv_install_path(e) for e in life.ENGINE_ENV_NAMES}), 3)
        with patch.object(life, "SERVER_ROOT", self.root / "copy"):
            self.assertNotEqual(self.target, life._uv_install_path(self.engine))
        with patch.object(life, "SERVER_ROOT", self.base):
            self.assertEqual(life._uv_install_path(self.engine), self.base / self.local.name)
        with patch.object(life.platform, "system", return_value="Darwin"):
            self.assertEqual(life._uv_install_path(self.engine), self.local)
        self.assertFalse(life._fits_windows_venv(Path("📁" * 82)))

    def test_old_environment_remains_active_until_validated(self):
        old = self.make_env(self.local)
        manager = VirtualEnvManager(None, None, "uv")
        with patch.object(manager, "_requirements_ok", return_value=True):
            self.assertEqual(manager.get_python_and_env(self.engine)[0], old)
        self.assertFalse(self.target.exists())
        with (
            patch.object(life, "_create_uv_environment", side_effect=self.make_env),
            patch.object(life, "read_versions", return_value={}),
            patch.object(life, "choose_install_sources", return_value=["fixture"]),
            patch.object(life, "_run_install", return_value=True) as install,
            patch.object(life, "validate_environment", side_effect=[False, True]),
        ):
            self.assertFalse(life.transactional_install_or_update(self.engine, env_tool="uv")[0])
            self.assertEqual(life.find_existing_environment(self.engine, "uv")[2], old)
            self.assertTrue(life.transactional_install_or_update(self.engine, env_tool="uv")[0])
            self.assertTrue(install.call_args.kwargs["reinstall"])
        self.assertTrue(old.exists())
        self.assertEqual(life.find_existing_environment(self.engine, "auto")[1], self.target)
        with patch.object(manager, "_requirements_ok", return_value=True):
            self.assertEqual(manager.get_python_and_env(self.engine)[0], self.target / "Scripts/python.exe")
            self.assertEqual(Path(manager.get_command_and_env([self.engine])[0][0]), self.target / "Scripts/python.exe")

    def test_first_install_and_restart(self):
        with (
            patch.object(life.shutil, "which", return_value="uv"),
            patch.object(life, "_create_uv_environment", side_effect=self.make_env),
            patch.object(life, "read_versions", return_value={}),
            patch.object(life, "choose_install_sources", return_value=["fixture"]),
            patch.object(life, "_run_install", return_value=True),
            patch.object(life, "validate_environment", return_value=True),
        ):
            result = life.transactional_install_or_update(self.engine, env_tool="uv")
        self.assertEqual(result, (True, "uv", self.target))
        self.assertFalse(self.local.exists())
        manager = VirtualEnvManager(None, None, "uv", skip_install=True)
        self.assertEqual(manager.get_python_and_env(self.engine)[0].parent.parent, self.target)

    def test_failed_source_write_cannot_truncate_existing_server(self):
        target = self.base / "server.py"
        target.write_bytes(b"original")

        def partial_copy(source, temporary):
            Path(temporary).write_bytes(b"incomplete")
            raise OSError("no space left")

        with patch.object(auto_update.shutil, "copy2", side_effect=partial_copy):
            with self.assertRaises(OSError):
                auto_update._replace_from("update", target)
        self.assertEqual(target.read_bytes(), b"original")
        self.assertEqual(list(self.base.iterdir()), [target])

    def test_broken_sdk_triggers_short_repair_not_old_env_mutation(self):
        old = self.make_env(self.local)
        manager = VirtualEnvManager(None, None, "uv")
        with (
            patch("utils.venv.managed_runtime_health", return_value=(False, "No module named 'openai.types.responses.foo'")),
            patch("utils.venv.subprocess.run") as probe,
            patch.object(life, "_create_uv_environment", side_effect=self.make_env),
            patch.object(life, "read_versions", return_value={}),
            patch.object(life, "choose_install_sources", return_value=["fixture"]),
            patch.object(life, "_run_install", return_value=True) as install,
            patch.object(life, "validate_environment", return_value=True),
        ):
            probe.return_value.returncode = 0
            selected, _ = manager.get_python_and_env(self.engine)
        self.assertEqual(selected, self.target / "Scripts/python.exe")
        self.assertEqual(install.call_args.args[1], selected)
        self.assertTrue(old.is_file())

    def test_update_rollback_and_config_preservation(self):
        import shutil
        import zipfile
        target = self.base / "live"
        (target / "config").mkdir(parents=True)
        (target / "config/config.toml").write_text("my settings")
        (target / "server.py").write_text("old version")
        (target / "other.py").write_text("old module")
        fixture = self.base / "test.zip"
        with zipfile.ZipFile(fixture, "w") as archive:
            archive.writestr("server/config/config.toml", "reset")
            archive.writestr("server/server.py", '__version__ = "9.9.9"')
            archive.writestr("server/other.py", "new module")
        original = auto_update._replace_from
        attempts = []

        def fail_second(source, dest):
            attempts.append(Path(dest).name)
            if len(attempts) == 2:
                raise PermissionError("locked by Windows")
            original(source, dest)

        with (
            patch.object(auto_update, "get_xpi_info_from_repo", return_value=([], None)),
            patch.object(auto_update, "_download_first", side_effect=lambda urls, dest, label: shutil.copyfile(fixture, dest)),
            patch.object(auto_update, "_replace_from", side_effect=fail_second),
            self.assertRaises(SystemExit) as stopped,
        ):
            auto_update.perform_update_optimized(str(target), "1.0.0", "9.9.9")
        self.assertEqual(stopped.exception.code, 1)
        self.assertEqual(len(attempts), 3)
        self.assertEqual((target / "server.py").read_text(), "old version")
        self.assertEqual((target / "other.py").read_text(), "old module")
        self.assertEqual((target / "config/config.toml").read_text(), "my settings")

    @unittest.skipUnless(os.name == "nt", "requires native Windows uv")
    def test_windows_real_uv_can_import_long_nested_file(self):
        import subprocess
        import sys
        # subprocess starts uv with cwd=SERVER_ROOT. The short venv lives
        # elsewhere, so creating its parent does not create the fixture's cwd.
        self.root.mkdir(parents=True, exist_ok=True)
        with patch.dict(os.environ, UV_OFFLINE="1", UV_NO_CACHE="1"):
            directory, python = life._ensure_canonical_environment(self.engine, "uv", sys.executable)
        self.assertEqual(directory, self.target)
        module = directory / life._LONG_MODULE
        module.parent.mkdir(parents=True, exist_ok=True)
        module.write_text("probe = 42")
        subprocess.run([str(python), "-I", "-c",
                        "from openai.types.responses.response_computer_tool_call_output_screenshot_param "
                        "import probe; assert probe == 42"], check=True, timeout=30)

    def test_lock_and_failed_upgrade_keep_active_interpreter(self):
        primary = self.target
        old = self.make_env(primary)
        (primary / "pyvenv.cfg").touch()
        (primary / ".pdf2zh-ready").touch()
        with life._installation_lock(self.root / "config"):
            with self.assertRaises(RuntimeError):
                with life._installation_lock(self.root / "config"):
                    self.fail("concurrent installer entered")
        def create(directory, version):
            executable = self.make_env(directory)
            (directory / "pyvenv.cfg").touch()
            return executable
        with (
            patch.object(life, "_create_uv_environment", side_effect=create),
            patch.object(life, "read_versions", return_value={}),
            patch.object(life, "choose_install_sources", return_value=["fixture"]),
            patch.object(life, "managed_runtime_health", return_value=(False, "incomplete")),
            patch.object(life, "_run_install", side_effect=[False, True, True]) as run,
            patch.object(life, "validate_environment", return_value=True),
        ):
            self.assertFalse(life.transactional_install_or_update(self.engine, env_tool="uv")[0])
            self.assertNotEqual(run.call_args.args[1], old)
            self.assertEqual(life.find_existing_environment(self.engine, "uv")[2], old)
            for expected in (life._alternate(primary), primary):
                self.assertTrue(life.transactional_install_or_update(self.engine, env_tool="uv")[0])
                self.assertTrue(run.call_args.kwargs["reinstall"])
                self.assertEqual(life.find_existing_environment(self.engine, "uv")[1], expected)

    def test_long_title_reserves_space_for_products(self):
        import server
        with patch.object(server.sys, "platform", "win32"), patch.object(server, "output_folder", self.base / ("x" * 83)):
            safe = server.PDFTranslator._safe_upload_filename
            a, b = [safe("标题" * 120 + i + ".LR_dual.pdf") for i in ("1", "2")]
            self.assertNotEqual(a, b)
            self.assertTrue(a.endswith(".LR_dual.pdf"))
            self.assertLess(len(str(server.output_folder / a).encode("utf-16-le")) // 2 + 78, 260)
