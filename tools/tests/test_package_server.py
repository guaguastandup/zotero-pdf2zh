import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location('package_server', Path(__file__).resolve().parents[1] / 'package_server.py')
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


class PackageTests(unittest.TestCase):
    def test_private_files_are_excluded_even_if_tracked_and_local_data_is_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            private = ['server/.omni-data/translations.sqlite3', 'server/omni_paper/private.py', 'server/.env', 'server/.env.production', 'server/config/config.json',
                       'server/config/config.toml', 'server/translated/private.pdf',
                       'server/utils/__pycache__/cache.pyc', 'server/wenyi-tasks/key.json',
                       'server/hymt-local/weights.gguf', 'server/hymt-local/run-1/session.key',
                       'server/custom-config.yaml', 'server/tests/private.pdf',
                       'server/zotero-pdf2zh-next-venv/lib/private.py']
            public = sorted(package.REQUIRED | {'server/utils/helper.py'})
            extra = [f"server/omni_fonts/{face}{ext}" for face in ("Kai", "Zen", "Korean")
                     for ext in (".ttf.xz", "-OFL.txt")]
            for name in private + public + extra:
                p = root / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text('fixture-content')
            import json, hashlib
            vendor = root / "server/omni_paper/VENDOR.json"
            vendor.write_text(json.dumps({"files": {
                Path(name).name: hashlib.sha256((root / "server" / name).read_bytes()).hexdigest()
                for name in package.OMNI_FILES if name.startswith("omni_paper/") and not name.endswith(".json")
            }}))
            (root / 'server/Start-Server-Windows.cmd').write_bytes(b'@echo off\nexit /b 0\n')
            subprocess.run(['git', '-C', str(root), 'add', '.'], check=True)
            untracked = root / 'server/utils/local.py'
            untracked.write_text('private-untracked')
            output = root / 'dist/server.zip'
            package.build(root, output)
            with zipfile.ZipFile(output) as archive:
                public.extend(f"server/utils/omni_font_{face}.py" for face in ("kai", "zen", "korean"))
                public.extend(['server/Start-Server.cmd', 'server/utils/omni_resources.py'])
                self.assertEqual(archive.read('server/Start-Server.cmd'),
                                 b'@echo off\r\n"%~dp0Start-Server-Windows.cmd" %*\r\n')
                self.assertTrue(archive.getinfo('server/Start-Server.cmd').external_attr & 2)
                self.assertEqual(set(archive.namelist()), set(public) | {'server/upgrade-files.json'})
                self.assertEqual(archive.read('server/Start-Server-Windows.cmd'), b'@echo off\r\nexit /b 0\r\n')
                import json, hashlib
                hashes = json.loads(archive.read('server/upgrade-files.json'))
                self.assertEqual(hashes, {n[7:]: hashlib.sha256(archive.read(n)).hexdigest() for n in public if n[7:] not in package.OMNI_FILES})
                contents = json.loads(archive.read("server/utils/omni_resources.py").decode().removeprefix("FILES = "))
                self.assertEqual(set(contents), package.OMNI_FILES)
                for name, text in contents.items():
                    import base64
                    body = base64.b64decode(text[7:], validate=True) if name.endswith(".ttf.xz") else text.encode()
                    self.assertEqual(body, archive.read("server/" + name))
                for name in ('Start-Server.command', 'Start-Server.desktop', 'Update-Server.command'):
                    info = archive.getinfo('server/' + name)
                    self.assertEqual(info.create_system, 3)
                    self.assertEqual(info.external_attr >> 16, 0o100755)
            for name in private:
                self.assertEqual((root / name).read_text(), 'fixture-content')
            self.assertTrue(untracked.exists())
            (root / "server/omni_paper/runtime.py").write_text("drift")
            with self.assertRaisesRegex(ValueError, "snapshot"):
                package.build(root, output)

    def test_missing_required_file_fails_without_overwriting_existing_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            output = root / 'server.zip'
            output.write_bytes(b'old-archive')
            with self.assertRaises(ValueError):
                package.build(root, output)
            self.assertEqual(output.read_bytes(), b'old-archive')

    def test_hidden_nested_files_are_never_allowed(self):
        for name in ['server/utils/.secret.py', 'server/utils/.cache/helper.py',
                     'server/utils/__pycache__/helper.py', 'server/config/.env.example']:
            self.assertFalse(package.allowed(name), name)

    def test_mirrors_exclude_mounts_and_detect_stale_or_modified_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'dist/server.zip'
            output.parent.mkdir()
            with zipfile.ZipFile(output, 'w') as server:
                server.writestr('server/server.py', 'public')
            for name in (*package.DOCKER_FILES, 'docker/config/key.json', 'docker/translated/private.pdf'):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('fixture')
            package.repository_archives(root, output, refresh=True)
            package.repository_archives(root, output)
            with zipfile.ZipFile(root / 'docker.zip') as docker:
                self.assertEqual(set(docker.namelist()), {'server/server.py', *package.DOCKER_FILES})
                self.assertEqual(docker.read('server/server.py'), b'public')
            (root / 'docker/Dockerfile').write_text('new build')
            with self.assertRaisesRegex(ValueError, 'Dockerfile'):
                package.repository_archives(root, output)
            with zipfile.ZipFile(root / 'server.zip', 'a') as server:
                server.writestr('server/config/config.json', 'private')
            with self.assertRaisesRegex(ValueError, 'contents differ'):
                package.repository_archives(root, output)
