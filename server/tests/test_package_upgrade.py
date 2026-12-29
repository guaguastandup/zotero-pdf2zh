"""Exercise local upgrades without the network, user profiles or engine installers."""
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import update_server as upgrade
import server


class PackageUpgradeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.source, self.live = self.base / 'new', self.base / '旧版本 & test'
        for folder, version in [(self.source, '4.3.3'), (self.live, '4.1.8')]:
            (folder / 'utils').mkdir(parents=True)
            (folder / 'config').mkdir()
            (folder / 'server.py').write_text(f'__version__ = "{version}"')
            (folder / 'utils/auto_update.py').write_text('# zotero-pdf2zh')
            (folder / 'requirements.txt').write_text(version)
            (folder / 'Start-Server.command').write_text('same')
            (folder / 'Start-Server.command').chmod(0o644)
        for path in (upgrade.LAUNCHERS | {'Update-Server.cmd', 'Start-Server-Windows.cmd', 'update_server.py', 'utils/free_routes.py'}):
            (self.source / path).touch()
        for name in upgrade.CONFIGS:
            (self.source / (name + '.example')).write_text('mode = "safe"' if name.endswith('toml') else '{"default":true}')
        self.toml = self.live / 'config/config.toml'
        self.toml.write_text('model = "saved"')
        self.data = self.live / 'translated/old.pdf'
        self.data.parent.mkdir()
        self.data.write_text('old output')
        self.local_model = self.live / 'hymt-local/weights.gguf'
        self.local_model.parent.mkdir()
        self.local_model.write_bytes(b'keep local weights')
        (self.source / 'config/config.toml').write_text('model = "wrong"')
        self.files = {p.relative_to(self.source).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in self.source.rglob('*') if p.is_file() and p.name != 'config.toml'}
        (self.source / upgrade.MANIFEST).write_text(json.dumps(self.files))
        self.stopper = patch.object(server, 'local_server_version', return_value=None)
        self.running = self.stopper.start()
        self.addCleanup(self.stopper.stop)
        self.check = patch.object(upgrade, '_verify_health')
        self.health = self.check.start()
        self.addCleanup(self.check.stop)

    def test_omni_upgrade_is_atomic_and_keeps_cache(self):
        cache = self.live / ".omni-data/translations.sqlite3"
        cache.parent.mkdir()
        cache.write_bytes(b"private")
        manifest = self.source / upgrade.MANIFEST
        for name in sorted(upgrade.OMNI_FILES):
            path = self.source / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"engine")
            self.files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest.write_text(json.dumps({k:v for k,v in self.files.items() if k != "omni_paper/runtime.py"}))
        with self.assertRaises(ValueError):
            upgrade._load_files(self.source)
        manifest.write_text(json.dumps(self.files))
        self.run_update()
        self.assertEqual(cache.read_bytes(), b"private")
        self.assertEqual((self.live / "omni_paper/runtime.py").read_bytes(), b"engine")
        if os.name != "nt":
            self.assertTrue(os.access(self.live / "Prepare-Omni-Paper-Linux.sh", os.X_OK))

    def run_update(self):
        upgrade.apply_package(self.source, self.live)

    def assert_restored(self):
        self.assertIn('4.1.8', (self.live / 'server.py').read_text())
        self.assertEqual(self.toml.read_text(), 'model = "saved"')
        self.assertEqual(self.data.read_text(), 'old output')
        self.assertEqual(self.local_model.read_bytes(), b'keep local weights')
        self.assertFalse((self.live / 'utils/free_routes.py').exists())
        self.assertFalse((self.live / upgrade.PENDING).exists())
        if os.name != 'nt':
            self.assertFalse((self.live / 'Start-Server.command').stat().st_mode & 0o100)

    def test_click_updates_only_current_folder(self):
        with patch("utils.auto_update.check_for_updates", return_value=("4.1.8","4.3.3")), \
             patch("utils.update_interaction.source_update_requested", return_value=True), \
             patch.object(upgrade, "_wait_for_shutdown") as wait, \
             patch("utils.auto_update.download_and_start") as start, \
             patch.object(upgrade, "wait_for_server", return_value=0):
            self.assertEqual(upgrade.update_current(self.live, "4.1.8", "github", 8891, True), 0)
            wait.assert_called_once_with(8891)
            start.assert_called_once_with(self.live, "4.1.8", "4.3.3", "github", 8891)

    def test_click_skips_without_update_or_consent(self):
        with patch("utils.auto_update.check_for_updates", side_effect=[None, ("4.1.8","4.3.3")]), \
             patch("utils.update_interaction.source_update_requested", return_value=False) as ask, \
             patch.object(upgrade, "_wait_for_shutdown") as wait, \
             patch("utils.auto_update.download_and_start") as start:
            for _ in range(2):
                self.assertEqual(upgrade.update_current(self.live, "4.1.8", "github", 8891, True), 0)
            ask.assert_called_once()
            wait.assert_not_called()
            start.assert_not_called()

    def test_restart_does_not_reenter_updater(self):
        for flag in ("--update-current", "--upgrade-from-package", "--upgrade-from-package="):
            with patch.object(upgrade.sys, "argv", ["server.py", flag, "--port=8891"]):
                self.assertEqual(upgrade._restart_args(), ["--port=8891"])

    def test_update_buttons_use_current_folder(self):
        for name in ("Update-Server.cmd", "Update-Server.command"):
            script = Path(upgrade.__file__).with_name(name).read_text()
            self.assertIn("--update-current", script)
            self.assertNotIn("--upgrade-from-package", script)

    def test_migration_and_second_upgrade_keep_data_and_restore_execute_bits(self):
        for _ in range(2):
            self.run_update()
            self.assertIn('model = "saved"', self.toml.read_text())
            self.assertIn('mode = "safe"', self.toml.read_text())
            self.assertEqual(self.data.read_text(), 'old output')
            self.assertEqual(self.local_model.read_bytes(), b'keep local weights')
            self.assertFalse((self.live / upgrade.PENDING).exists())
            if os.name != 'nt':
                self.assertTrue(all(os.access(self.live / n, os.X_OK) for n in upgrade.LAUNCHERS))
        self.assertEqual(self.health.call_count, 2)

    def test_old_shortcut_redirect_is_transactional_and_custom_scripts_survive(self):
        legacy = self.live / upgrade.LEGACY_CMD
        legacy.write_bytes(b"custom")
        self.run_update()
        self.assertEqual(legacy.read_bytes(), b"custom")
        legacy.write_bytes(b"notify\r\n")
        with patch.object(upgrade, "LEGACY_DIGESTS", {hashlib.sha256(b"notify\n").hexdigest()}):
            self.health.side_effect = RuntimeError("failed startup")
            with self.assertRaises(RuntimeError):
                self.run_update()
            self.assertEqual(legacy.read_bytes(), b"notify\r\n")
            self.health.side_effect = None
            self.run_update()
            self.assertEqual(legacy.read_bytes(), upgrade.REDIRECT)

    def test_disk_space_and_running_server_are_checked_before_replacement(self):
        with patch.object(upgrade.shutil, 'disk_usage', return_value=SimpleNamespace(free=0)):
            with self.assertRaises(OSError):
                self.run_update()
        self.assert_restored()
        self.running.return_value = '4.1.8'
        with self.assertRaises(RuntimeError):
            self.run_update()
        self.assert_restored()

    def test_corruption_or_config_as_payload_stops_before_copy(self):
        (self.source / 'server.py').write_bytes(b'partial')
        with self.assertRaises(ValueError):
            self.run_update()
        with self.assertRaises(ValueError):
            upgrade._safe(self.live, "config/config.toml")
        with self.assertRaises(ValueError):
            upgrade._safe(self.live, "../server.py")
        self.assert_restored()

    def test_hymt_package_cannot_silently_reuse_stale_installed_modules(self):
        entry = self.source / 'server.py'
        entry.write_text('__version__ = "4.3.4"')
        self.files['server.py'] = upgrade._digest(entry)
        modules = ['utils/hymt_queue.py', 'utils/hymt_runtime.py', 'utils/hymt_translator.py']
        for name in modules:
            (self.live / name).write_text('old')
            (self.source / name).write_text('new')
        for omitted in [modules, *[[name] for name in modules]]:
            files = dict(self.files)
            files.update({n: upgrade._digest(self.source / n) for n in modules if n not in omitted})
            (self.source / upgrade.MANIFEST).write_text(json.dumps(files))
            with self.subTest(omitted=omitted), self.assertRaises(ValueError):
                self.run_update()
            self.assert_restored()
            self.assertTrue(all((self.live / n).read_text() == 'old' for n in modules))
        self.health.assert_not_called()

    def test_health_failure_rolls_back_even_settings_added_by_migration(self):
        self.health.side_effect = RuntimeError('new /health failed')
        with self.assertRaisesRegex(RuntimeError, 'health'):
            self.run_update()
        self.assert_restored()
        self.assertFalse((self.live / 'config/venv.json').exists())

    def test_disk_full_after_some_replacements(self):
        original = os.replace
        def fail(source, dest):
            if Path(dest) == self.live / 'server.py' and '.p2-stage-' in str(source):
                raise OSError(28, 'out of space')
            return original(source, dest)
        with patch.object(os, 'replace', side_effect=fail):
            with self.assertRaisesRegex(OSError, 'out of space'):
                self.run_update()
        self.assert_restored()

    def test_interruption_during_rollback_is_resumable(self):
        self.health.side_effect = RuntimeError('test')
        with patch.object(upgrade, '_rollback', side_effect=PermissionError('locked')):
            with self.assertRaises(PermissionError):
                self.run_update()
        self.assertTrue((self.live / upgrade.PENDING).exists())
        self.health.side_effect = None
        self.run_update()
        self.assertFalse((self.live / upgrade.PENDING).exists())
        self.assertIn('4.3.3', (self.live / 'server.py').read_text())

    def test_malformed_config_and_wrong_target_do_not_trigger_a_reset(self):
        self.toml.write_text('bad = "unterminated')
        with self.assertRaises(ValueError):
            self.run_update()
        self.assertEqual(self.toml.read_text(), 'bad = "unterminated')
        with self.assertRaises(ValueError):
            upgrade.apply_package(self.source, self.source)
        (self.live / 'server.py').write_text('__version__ = "5.0.0"')
        with self.assertRaisesRegex(ValueError, '5.0.0'):
            self.run_update()

    def test_failed_live_start_after_offline_health_restores_files(self):
        with patch.object(upgrade, "_start_trial", side_effect=RuntimeError("cannot bind")):
            with self.assertRaisesRegex(RuntimeError, "cannot bind"):
                upgrade.apply_package(self.source, self.live, start_port=8912)
        self.health.assert_called_once()
        self.assert_restored()

    def test_retry_another_mirror_before_a_single_live_start(self):
        from utils import auto_update
        import io
        import zipfile
        def archive(corrupt):
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, "w") as package:
                for name in [*self.files.keys(), upgrade.MANIFEST]:
                    content = (self.source / name).read_bytes()
                    if corrupt and name == "server.py":
                        content += b"# corrupted"
                    package.writestr("server/" + name, content)
            return stream.getvalue(), "application/zip"

        with patch.object(auto_update, "_http_get", side_effect=[archive(True), archive(False)]) as download, \
                patch.object(upgrade, "_start_trial", return_value=object()) as start:
            result = auto_update.download_and_start(self.live, "4.1.8", "4.3.3", "github", 8912)
        self.assertIs(result, start.return_value)
        self.assertEqual(download.call_count, 2)
        self.assertEqual(start.call_count, 1)
        self.assertEqual(start.call_args.args[:3], (self.live, "4.3.3", 8912))
        self.assertFalse((self.live / upgrade.PENDING).exists())
        self.assertIn("saved", self.toml.read_text())
        self.assertEqual(self.data.read_text(), "old output")

    def test_invalid_download_never_downgrades_to_unverified_copy(self):
        from utils import auto_update
        with patch.object(auto_update, "_http_get", return_value=(b"not a zip", "text/html")):
            with self.assertRaises(RuntimeError):
                auto_update.download_and_start(self.live, "4.1.8", "4.3.3", "github", 8912)
        self.health.assert_not_called()
        self.assert_restored()

    def test_ordinary_start_recovers_after_a_process_interruption(self):
        self.health.side_effect = RuntimeError("test")
        with patch.object(upgrade, "_rollback", side_effect=PermissionError("locked")):
            with self.assertRaises(PermissionError):
                self.run_update()
        pending = self.live / upgrade.PENDING
        token = json.loads(pending.read_text())["backup"]
        with patch.dict(os.environ, {upgrade.TRIAL: token}):
            self.assertTrue(upgrade.recover_on_start(self.live))
        self.assertTrue(pending.is_file())
        with patch.object(upgrade.subprocess, "call", return_value=0) as launch:
            with self.assertRaises(SystemExit) as result:
                upgrade.recover_on_start(self.live)
        self.assertEqual(result.exception.code, 0)
        self.assertEqual(launch.call_args.args[0][-1], "--update-mode=off")
        self.assert_restored()

    @unittest.skipUnless(os.name == "posix", "POSIX restart semantics")
    def test_port_after_server_closes_a_health_connection(self):
        import socket
        from utils.port_discovery import is_port_available
        with socket.socket() as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", 0))
            host, port = listener.getsockname()
            listener.listen()
            with socket.create_connection((host, port), timeout=2) as client:
                peer, _ = listener.accept()
                peer.close()
                self.assertEqual(client.recv(1), b"")
            self.assertFalse(is_port_available(host, port))
        self.assertTrue(is_port_available(host, port))

    def test_port_hint_needs_matching_live_local_server(self):
        hint = self.base / 'discovery.json'
        with patch.object(upgrade, "default_port_discovery_path", return_value=hint):
            for port, host in [(8890,"127.0.0.1"), ("9999","localhost"), (9999,"example.org"), (65536,"localhost")]:
                hint.write_text(json.dumps(dict(host=host,port=port,version="4.2.0")))
                self.assertIsNone(upgrade.discovered_installation(self.running))
            self.running.assert_not_called()
            hint.write_text(json.dumps(dict(host="127.0.0.1",port=9999,version="4.2.0")))
            self.running.return_value = "4.3.0"
            self.assertIsNone(upgrade.discovered_installation(self.running))
            self.running.return_value = "4.2.0"
            self.assertEqual(upgrade.discovered_installation(self.running), (9999, "4.2.0"))

    def test_old_server_still_running_leaves_files_intact(self):
        self.running.return_value = "4.1.8"
        with patch("utils.update_interaction.can_prompt_for_update", return_value=True), \
             patch("builtins.input", return_value="Y"), \
             patch.object(upgrade.time, "monotonic", side_effect=[0, 121]):
            with self.assertRaises(RuntimeError):
                upgrade.offer_running_upgrade(self.source, str(self.data.parent), "4.1.8", "4.3.3", 8912)
        self.assert_restored()

    def test_legacy_offer_requires_consent_and_matching_installed_version(self):
        with patch("utils.update_interaction.can_prompt_for_update", return_value=True), \
                patch("builtins.input", return_value="n") as choose, \
                patch.object(upgrade, "apply_package") as apply:
            for version in ("4.3.3", "4.1.9", "4.1.8"):
                upgrade.offer_running_upgrade(self.source, str(self.data.parent), version, "4.3.3", 8912)
            choose.assert_called_once()
            apply.assert_not_called()
            choose.return_value = "Y"
            upgrade.offer_running_upgrade(self.source, str(self.data.parent), "4.1.8", "4.3.3", 8912)
            apply.assert_called_once_with(self.source, self.live, start_port=8912, expected_previous="4.1.8")
        self.assert_restored()

    def test_trial_keeps_terminal_and_arguments_and_checks_output_directory(self):
        from unittest.mock import Mock
        child = Mock()
        child.poll.return_value = None
        def probe(port, observed):
            observed[port] = str(self.data.parent)
            return "4.3.3"
        self.running.side_effect = probe
        with patch.object(upgrade.sys, "argv", ["server.py", "--skip_install=True", "--reuse-running"]), \
                patch.object(upgrade.subprocess, "Popen", return_value=child) as start:
            self.assertIs(upgrade._start_trial(self.live, "4.3.3", 8912, "txn"), child)
        self.assertEqual(start.call_args.args[0][-4:], ["--skip_install=True", "--reuse-running", "--port=8912", "--update-mode=off"])
        self.assertTrue({"stdin", "stderr", "stdout"}.isdisjoint(start.call_args.kwargs))
        self.assertEqual(start.call_args.kwargs["env"][upgrade.TRIAL], "txn")


class StartupChecks(unittest.TestCase):
    def test_runtime_status_and_retry_are_not_coupled_to_server_availability(self):
        from utils.asset_warmup import AssetWarmupError
        app = server.PDFTranslator(SimpleNamespace(enable_venv=False))
        app._args = SimpleNamespace(enable_venv=True, skip_install=True)
        app.env_manager = SimpleNamespace(get_python_and_env=lambda _: (Path('python'), {}))
        app.next_runtime = {'state':'checking'}
        client = app.app.test_client()
        versions = {'pdf2zh-next':'2.10.2', 'BabelDOC':'0.8.2', 'PyMuPDF':'1.28.2'}
        with (patch.object(server, 'read_versions', return_value=versions),
              patch.object(server, 'managed_runtime_health', side_effect=[(False, 'bad module'),(True,'ok')]),
              patch.object(server.subprocess, 'run', return_value=SimpleNamespace(returncode=0)) as probe,
              patch.object(app.asset_warmup, 'prepare', side_effect=[AssetWarmupError('timeout'), None])):
            for state in ['environment-error', 'warmup-error', 'ready']:
                app._warmup_default_engine()
                reply = client.get('/health').json
                self.assertEqual(reply['status'], 'ok')
                self.assertEqual(reply['nextRuntime']['state'], state)
            self.assertEqual(reply['nextRuntime']['babeldoc'],'0.8.2')
            self.assertEqual(probe.call_count, 1)
