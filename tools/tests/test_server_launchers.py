import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SERVER = Path(__file__).resolve().parents[2] / "server"


class LauncherTests(unittest.TestCase):
    def test_interactive_launchers_always_offer_upgrades(self):
        self.assertEqual([p.name for p in SERVER.glob("Start-Server*.cmd")], ["Start-Server-Windows.cmd"])
        for name in ("Start-Server-Windows.cmd", "Start-Server.command"):
            script = (SERVER / name).read_text(encoding="utf-8")
            self.assertIn("server.py --reuse-running --update-mode=prompt", script)
            self.assertNotIn("--update-mode=notify", script)
        self.assertIn("Start-Server-Windows.cmd", (SERVER / "Update-Server.cmd").read_text(encoding="utf-8"))

    def test_incomplete_archive_stops_before_setup(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "server"
            folder.mkdir()
            for name in ("Start-Server-Windows.cmd", "Start-Server.command"):
                shutil.copy2(SERVER / name, folder)
            if os.name == "nt":
                # The failed launch must also restore the caller's directory.
                (Path(tmp) / "check.cmd").write_text(
                    '@echo off\n'
                    'call "server\\Start-Server-Windows.cmd"\n'
                    'set "result=%errorlevel%"\n'
                    'if not exist "check.cmd" exit /b 98\n'
                    'exit /b %result%\n', encoding="ascii",
                )
                cmd = ["cmd.exe", "/d", "/c", "check.cmd"]
            else:
                cmd = ["/bin/sh", "server/Start-Server.command"]
            result = subprocess.run(
                cmd, cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, timeout=10,
            )
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn(b"Extract all of server.zip", result.stdout)
            self.assertNotIn(b"Preparing Python", result.stdout)

    @unittest.skipUnless(shutil.which("uv"), "requires uv and Python 3.12")
    def test_launch_from_another_directory(self):
        self.run_launcher()

    @unittest.skipUnless(shutil.which("uv"), "requires uv and Python 3.12")
    def test_broken_dependency_prevents_server_start(self):
        self.run_launcher(broken_import=True)

    def run_launcher(self, broken_import=False):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "中文 & PDF Server! %TEST_MARK%"
            folder.mkdir()
            windows = os.name == "nt"
            name = "Start-Server-Windows.cmd" if windows else "Start-Server-macOS.command"
            launcher = folder / name
            shutil.copy2(SERVER / name, launcher)
            if not windows:
                shutil.copy2(SERVER / "Start-Server.command", folder)
            if windows:
                # Windows CI preloads the real wheels for this offline test.
                shutil.copy2(SERVER / "requirements.txt", folder)
            else:
                # Unix CI can have uv without any wheels cached. Exercise the
                # launcher and real interpreter with local import fixtures.
                (folder / "requirements.txt").touch()
                for module in ("flask", "toml", "pypdf", "pymupdf", "packaging"):
                    (folder / f"{module}.py").touch()
            if broken_import:
                (folder / "pymupdf.py").write_text("raise ImportError('broken test dependency')\n")
            (folder / "server.py").write_text(
                "import json, os, sys\n"
                "from pathlib import Path\n"
                "assert sys.flags.ignore_environment and sys.flags.no_user_site and sys.flags.utf8_mode\n"
                "assert 'PYTHONHOME' not in os.environ and 'PYTHONPATH' not in os.environ\n"
                "assert os.environ.get('PYTHONNOUSERSITE') == '1'\n"
                "Path('probe.json').write_text(json.dumps([os.getcwd(), sys.argv[1:], list(sys.version_info[:2])]))\n"
                "sys.exit(7)\n",
                encoding="utf-8",
            )
            if windows:
                cmd = 'cmd.exe /d /s /c ""%TEST_LAUNCHER%" --port=8891"'
            else:
                cmd = ["/bin/sh", str(launcher), "--port=8891"]
            result = subprocess.run(
                cmd, cwd=tmp, env=dict(os.environ, UV_OFFLINE="true",
                                      TEST_LAUNCHER=str(launcher), TEST_MARK="expanded",
                                      PYTHONHOME=str(folder / "wrong-home"),
                                      PYTHONPATH=str(folder / "wrong-path"), PYTHONNOUSERSITE="0"),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, timeout=45,
            )
            output = result.stdout.decode(errors="replace")
            if broken_import:
                self.assertEqual(result.returncode, 1, output)
                self.assertIn("broken test dependency", output)
                self.assertIn("Setup failed", output)
                self.assertFalse((folder / "probe.json").exists())
                return
            self.assertEqual(result.returncode, 7, output)
            self.assertEqual(output.count("Server Python:"), 1, output)
            cwd, args, version = json.loads((folder / "probe.json").read_text())
            self.assertEqual(Path(cwd).resolve(), folder.resolve())
            self.assertEqual(args, ["--reuse-running", "--update-mode=prompt", "--port=8891"])
            self.assertEqual(version, [3, 12])


@unittest.skipIf(os.name == "nt", "POSIX fake uv fixture")
class AutomaticMirrorTests(unittest.TestCase):
    def test_empty_installers_retry_once_and_stop_before_package_setup(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            launcher = folder / "Start-Server.command"
            shutil.copy2(SERVER / launcher.name, launcher)
            (folder / "server.py").touch()
            (folder / "requirements.txt").touch()
            # Hide any system uv. Model a proxy returning HTTP 200 with an
            # empty installer, which sh accepts without creating a binary.
            fixture = (
                'command() { return 1; }\n'
                'curl() { printf "%s\\n" "$*" >> downloads; }\n'
                'uv() { return 97; }\n'
                '. "$0"\n'
            )
            result = subprocess.run(
                ["/bin/sh", "-c", fixture, str(launcher)], cwd=tmp,
                env=dict(os.environ, HOME=tmp, TMPDIR=tmp, UV_OFFLINE="true"),
                stdin=subprocess.DEVNULL, capture_output=True, timeout=10,
            )
            self.assertEqual(result.returncode, 1, result.stderr)
            urls = (folder / "downloads").read_text().splitlines()
            self.assertEqual(len(urls), 2)
            self.assertIn("https://astral.sh/", urls[0])
            self.assertIn("https://uv.agentsmirror.com/", urls[1])
            self.assertIn(b"Check network access", result.stderr)
            self.assertNotIn(b"Preparing Python", result.stdout)

    def test_fallback_and_no_server_restart(self):
        self.run_case(False)

    def test_all_sources_fail_without_launching_server(self):
        self.run_case(True)

    def run_case(self, fail_all):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            shutil.copy2(SERVER / "Start-Server.command", folder)
            (folder / "server.py").touch()
            (folder / "requirements.txt").touch()
            # A desktop session may omit both Homebrew and ~/.local/bin.
            # Keep any system-wide uv out of this fixture as well.
            gui_bin = folder / "gui-bin"
            gui_bin.mkdir()
            (gui_bin / "dirname").symlink_to(shutil.which("dirname"))
            uv = folder / ".local" / "bin" / "uv"
            uv.parent.mkdir(parents=True)
            uv.write_text("#!/bin/sh\n"
                          'printf "%s|%s\\n" "$UV_DEFAULT_INDEX" "$*" >> "$PROBE"\n'
                          'case "$*" in *server.py*) exit 7;; esac\n'
                          'if [ "$FAIL_ALL" = 1 ]; then exit 1; fi\n'
                          'case "$UV_DEFAULT_INDEX" in *ustc*) exit 0;; *) exit 1;; esac\n')
            uv.chmod(0o755)
            result = subprocess.run(["/bin/sh", str(folder / "Start-Server.command"), "--port=8891"],
                env=dict(os.environ, HOME=tmp, PATH=str(gui_bin), UV_OFFLINE="true",
                         UV_DEFAULT_INDEX="https://custom.invalid/simple", PROBE=str(folder / "probe"),
                         FAIL_ALL="1" if fail_all else "0"),
                stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
            lines = (folder / "probe").read_text().splitlines()
            self.assertEqual(len(lines), 4)
            self.assertTrue(all("--isolated" in line and "python -E -s -X utf8" in line for line in lines))
            self.assertIn("import flask, toml, pypdf, pymupdf, packaging", lines[0])
            self.assertTrue(lines[0].startswith("https://custom.invalid/simple|"))
            self.assertIn("tuna.tsinghua", lines[1])
            self.assertIn("ustc.edu.cn", lines[2])
            if fail_all:
                self.assertEqual(result.returncode, 1)
                self.assertTrue(all("server.py" not in line for line in lines))
                self.assertIn("pypi.org", lines[3])
            else:
                self.assertEqual(result.returncode, 7)
                self.assertIn("ustc.edu.cn", lines[3])
                self.assertIn("--offline", lines[3])
                self.assertIn("server.py --reuse-running --update-mode=prompt --port=8891", lines[3])
