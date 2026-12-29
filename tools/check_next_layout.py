"""Collect a small local report. No PDF, network or translation credentials needed."""
from importlib.metadata import version, PackageNotFoundError
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def windows_events():
    # Export no file paths, user names, event contents, documents or device IDs.
    command = r"""
    $sys = Join-Path $env:SystemRoot 'System32'
    $dll = Get-Item -LiteralPath (Join-Path $sys 'MSVCP140.dll') -ErrorAction SilentlyContinue
    if ($dll) {
        $v = $dll.VersionInfo
        'System32 MSVCP140.dll {0}.{1}.{2}.{3}' -f $v.FileMajorPart,$v.FileMinorPart,$v.FileBuildPart,$v.FilePrivatePart
    } else {
        'System32 MSVCP140.dll unavailable'
    }
    Get-WinEvent -FilterHashtable @{LogName='Application';Id=1000;StartTime=(Get-Date).AddDays(-2)} -MaxEvents 100 -ErrorAction SilentlyContinue |
    ForEach-Object {
        $values = @{}
        ([xml]$_.ToXml()).Event.EventData.Data | ForEach-Object { $values[$_.Name] = $_.'#text' }
        if ($values.AppName -match '^python(w)?\.exe$' -and $values.ExceptionCode -match '^(0x)?c0000005$') {
            $ver = $values.ModuleVersion
            if ($ver -notmatch '^\d+(\.\d+){1,3}$') { $ver = 'unknown' }
            $location = 'unknown'
            if ($values.ModulePath) {
                $location = 'other'
                if ($values.ModulePath -eq "$sys\$($values.ModuleName)") { $location = 'System32' }
                elseif ($values.ModulePath -match '\\site-packages\\') { $location = 'package' }
                elseif ($values.ModulePath -match '\\(Python[^\\]*|Scripts|Library\\bin)\\[^\\]+$') { $location = 'python' }
            }
            '{0} {1} {2} 0xC0000005 version={3} location={4}' -f $_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss'),$values.AppName,$values.ModuleName,$ver,$location
        }
    }"""
    try:
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
                                capture_output=True, timeout=12)
        for line in result.stdout.decode("ascii", "replace").splitlines():
            if re.fullmatch(r"System32 MSVCP140\.dll (?:unavailable|\d+(?:\.\d+){3})", line):
                yield line
            elif re.fullmatch(r"[0-9: -]{19} pythonw?\.exe [A-Za-z0-9._-]{1,120} 0xC0000005 "
                              r"version=(?:unknown|\d+(?:\.\d+){1,3}) location=(?:unknown|System32|other|python|package)", line, re.I):
                yield line
    except (OSError, subprocess.TimeoutExpired, KeyError):
        pass


def isolated_import(env):
    # Test import order in a second process only if the normal runtime import crashed.
    try:
        trial = subprocess.run(
            [sys.executable, "-I", "-B", "-u", "-X", "utf8", "-c", "import onnxruntime"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
        )
        code = trial.returncode
        return f"ort-alone exit={code} (0x{code & 0xffffffff:08X})"
    except subprocess.TimeoutExpired:
        return "ort-alone timeout=30s"
    except OSError:
        return "ort-alone unavailable"


def main():
    script = HERE / "layout_probe.py"
    if not script.exists():
        script = HERE.parent / "server/utils/layout_probe.py"
    lines = ["Layout check v2", f"Python {platform.python_version()} {sys.platform} {platform.machine()}"]
    for name in ("pdf2zh-next", "BabelDOC", "onnx", "onnxruntime", "numpy", "opencv-python", "opencv-python-headless"):
        try:
            lines.append(f"{name} {version(name)}")
        except PackageNotFoundError:
            pass
    env = {k: v for k, v in os.environ.items() if not re.search("KEY|TOKEN|SECRET|PASSWORD", k, re.I)}
    code = None
    try:
        run = subprocess.run([sys.executable, "-I", "-B", "-u", "-X", "utf8", str(script)],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        code = run.returncode
        raw = run.stdout
        status = f"exit={run.returncode} (0x{run.returncode & 0xffffffff:08X})"
    except subprocess.TimeoutExpired as exc:
        raw, status = exc.stdout or b"", "timeout=120s"
    stage = None
    for line in raw.decode("utf-8", "replace").splitlines():
        if re.fullmatch(r"(?:PDF2ZH_PROBE |failure=|cv2=)[a-zA-Z0-9_.+= -]{1,128}", line):
            lines.append(line)
            if line.startswith("PDF2ZH_PROBE "):
                stage = line.split()[-1]
        elif match := re.search(r'File "([^"]+)", line (\d+)', line):
            lines.append(f"{Path(match[1]).name}:{match[2]}")
    lines.append(status)
    if sys.platform == "win32":
        if stage == "runtime" and code in (3221225477, -1073741819):
            lines.append(isolated_import(env))
        history = list(windows_events())
        if history and history[0].startswith("System32 "):
            lines.append(history.pop(0))
        lines.append("Recent Python access violations (check the timestamp; may include other Python apps):")
        lines.extend(history[:6] or ["No matching record available."])
    text = "\n".join(lines)
    print(text)
    if "--save" in sys.argv:
        (HERE / "layout-report.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
