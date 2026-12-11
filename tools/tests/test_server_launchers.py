import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SERVER = Path(__file__).resolve().parents[2] / "server"


class LauncherTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("uv"), "requires uv and Python 3.12")
    def test_launch_from_another_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "中文 & PDF Server"
            folder.mkdir()
            windows = os.name == "nt"
            name = "Start-Server-Windows.cmd" if windows else "Start-Server-macOS.command"
            launcher = folder / name
            shutil.copy2(SERVER / name, launcher)
            for legacy in ("Start-Server.cmd", "Start-Server.command"):
                shutil.copy2(SERVER / legacy, folder / legacy)
            (folder / "requirements.txt").write_text((SERVER / "requirements.txt").read_text(encoding="utf-8") if windows else "", encoding="utf-8")
            (folder / "server.py").write_text(
                "import json, os, sys\n"
                "from pathlib import Path\n"
                "Path('probe.json').write_text(json.dumps([os.getcwd(), sys.argv[1:], list(sys.version_info[:2])]))\n"
                "sys.exit(7)\n",
                encoding="utf-8",
            )
            if windows:
                cmd = f'cmd.exe /d /s /c ""{launcher}" --port=8891"'
            else:
                cmd = ["/bin/sh", str(launcher), "--port=8891"]
            result = subprocess.run(
                cmd, cwd=tmp, env=dict(os.environ, UV_OFFLINE="true"),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, timeout=45,
            )
            self.assertEqual(result.returncode, 7, result.stdout.decode(errors="replace"))
            cwd, args, version = json.loads((folder / "probe.json").read_text())
            self.assertEqual(Path(cwd).resolve(), folder.resolve())
            self.assertEqual(args, ["--reuse-running", "--update-mode=notify", "--port=8891"])
            self.assertEqual(version, [3, 12])


@unittest.skipIf(os.name == "nt", "POSIX fake uv fixture")
class AutomaticMirrorTests(unittest.TestCase):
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
            uv = folder / "uv"
            uv.write_text("#!/bin/sh\n"
                          'printf "%s|%s\\n" "$UV_DEFAULT_INDEX" "$*" >> "$PROBE"\n'
                          'case "$*" in *server.py*) exit 7;; esac\n'
                          'if [ "$FAIL_ALL" = 1 ]; then exit 1; fi\n'
                          'case "$UV_DEFAULT_INDEX" in *ustc*) exit 0;; *) exit 1;; esac\n')
            uv.chmod(0o755)
            result = subprocess.run(["/bin/sh", str(folder / "Start-Server.command"), "--port=8891"],
                env=dict(os.environ, PATH=str(folder)+os.pathsep+os.environ["PATH"],
                         UV_DEFAULT_INDEX="https://custom.invalid/simple", PROBE=str(folder / "probe"),
                         FAIL_ALL="1" if fail_all else "0"),
                stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
            lines = (folder / "probe").read_text().splitlines()
            self.assertEqual(len(lines), 4)
            self.assertTrue(lines[0].startswith("https://custom.invalid/simple|"))
            self.assertIn("tuna.tsinghua", lines[1])
            self.assertIn("ustc.edu.cn", lines[2])
            if fail_all:
                self.assertEqual(result.returncode, 1)
                self.assertTrue(all("server.py" not in line for line in lines))
                self.assertIn("pypi.org", lines[3])
            else:
                self.assertEqual(result.returncode, 7)
                self.assertIn("--offline", lines[3])
                self.assertIn("server.py --reuse-running --update-mode=notify --port=8891", lines[3])
