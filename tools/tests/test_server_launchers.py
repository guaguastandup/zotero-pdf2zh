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
            name = "Start-Server.cmd" if windows else "Start-Server.command"
            launcher = folder / name
            shutil.copy2(SERVER / name, launcher)
            (folder / "requirements.txt").touch()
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
