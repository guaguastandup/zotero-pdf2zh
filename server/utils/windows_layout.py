"""Best-effort MSVC diagnostics. Never gate translation on a DLL version."""
import os
from pathlib import Path
import re
import subprocess
import time

ARCH = {"win-amd64": "x64", "win32": "x86", "win-arm64": "arm64"}
VERSION = r"[0-9]{1,5}(?:\.[0-9]{1,5}){3}"
# Read metadata only. Use the probe's real PID, not the venv redirector's PID.
# Paths, full event contents and unrelated Windows errors stay in PowerShell.
_QUERY = r"""
$sys = Join-Path $env:SystemRoot 'System32'
if ($env:PDF2ZH_ARCH -eq 'x86' -and [Environment]::Is64BitOperatingSystem) {
    $sys = Join-Path $env:SystemRoot 'SysWOW64'
}
$v = (Get-Item -LiteralPath (Join-Path $sys 'MSVCP140.dll') -ErrorAction SilentlyContinue).VersionInfo
if ($v) { 'system={0}.{1}.{2}.{3}' -f $v.FileMajorPart,$v.FileMinorPart,$v.FileBuildPart,$v.FilePrivatePart }
if (!$env:PDF2ZH_CRASH_PID) { exit }
$start = [DateTimeOffset]::FromUnixTimeMilliseconds([long]$env:PDF2ZH_START).LocalDateTime
foreach ($attempt in 1..3) {
    $events = Get-WinEvent -FilterHashtable @{LogName='Application';ProviderName='Application Error';Id=1000;StartTime=$start} -MaxEvents 40 -ErrorAction SilentlyContinue
    foreach ($e in $events) {
        $d = @{}
        ([xml]$e.ToXml()).Event.EventData.Data | ForEach-Object { $d[$_.Name] = $_.'#text' }
        if ($d.AppName -notmatch '^python(w)?\.exe$' -or $d.ExceptionCode -notmatch '^(0x)?c0000005$') { continue }
        if ($d.ProcessId -notmatch '^(0x[0-9a-f]{1,8}|[0-9]{1,10})$') { continue }
        $process = [long]$d.ProcessId
        if ($process -ne [long]$env:PDF2ZH_CRASH_PID) { continue }
        $stamp = ([DateTimeOffset]$e.TimeCreated).ToUnixTimeMilliseconds()
        $where = 'unknown'
        if ($d.ModulePath) {
            $where = 'other'
            if ($d.ModulePath -eq "$sys\$($d.ModuleName)") { $where = 'system' }
            elseif ($d.ModulePath -match '\\site-packages\\') { $where = 'package' }
        }
        $version = $d.ModuleVersion
        if (!$version) { $version = 'unknown' }
        'fault={0} {1} {2} {3} {4}' -f $stamp,$process,$d.ModuleName,$version,$where
        exit
    }
    Start-Sleep -Milliseconds 300
}
"""


def parse_report(output, arch, pid, started, now):
    result = {"arch": arch}
    for line in output.splitlines():
        if re.fullmatch(rf"system={VERSION}", line):
            result["systemVersion"] = line[7:]
        match = re.fullmatch(
            rf"fault=(\d{{1,16}}) (\d{{1,10}}) ([A-Za-z0-9_.-]{{1,96}}\.(?:dll|pyd|exe)) "
            rf"({VERSION}|unknown) (system|package|other|unknown)", line, re.I)
        if not match or not pid or int(match[2]) != pid or not started <= int(match[1]) <= now:
            continue
        result.update(module=match[3], version=match[4], location=match[5])
    return result


def inspect_runtime(arch, pid, started):
    try:
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        if not shell.is_absolute():
            return {}
        env = {k: v for k, v in os.environ.items() if not re.search("KEY|TOKEN|SECRET|PASSWORD", k, re.I)}
        env.update(PDF2ZH_ARCH=arch, PDF2ZH_CRASH_PID=str(pid or ""), PDF2ZH_START=str(started))
        proc = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", _QUERY],
                              env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=5)
        return parse_report(proc.stdout.decode("ascii", "replace"), arch, pid, started, time.time_ns() // 1000000)
    except (KeyError, OSError, ValueError, subprocess.TimeoutExpired):
        return {"arch": arch}


def repair_url(report):
    arch = report.get("arch")
    if arch in ARCH.values() and report.get("module", "").lower() == "msvcp140.dll" and report.get("location") == "system":
        return f"https://aka.ms/vc14/vc_redist.{arch}.exe"
    return ""
