"""Offline XeLaTeX worker. Host paths, credentials and networking stay outside."""
from __future__ import annotations

import base64
import ctypes
import hashlib
from io import BytesIO
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time

FIXTURE_LOG = False  # Only tools/check_omni_tex.py with the built-in fixture
IMAGE = "omni-paper-tex:1"
LIMIT = 96 * 1024**2
_EPS_CACHE: dict[str, bytes] = {}
_EPS_CACHE_MAX = 64

SCRIPT = r"""
umask 077
mkdir -p /tmp/home /tmp/src /tmp/texmf-var
export TEXMFVAR=/tmp/texmf-var
cd /tmp/src
tar -xf -
cd "./$(dirname -- "$1")"
main="./$(basename -- "$1")"
engine="${3:-xelatex}"
job=omni-result
find . -type f -iname '*.eps' > /tmp/omni-eps-list
while IFS= read -r eps; do
    pdf="${eps%.*}.pdf"
    if [ ! -f "$pdf" ]; then
        command -v gs >/dev/null 2>&1 || exit 25
        gs -dSAFER -dBATCH -dNOPAUSE -dEPSCrop -sDEVICE=pdfwrite -sOutputFile="$pdf" "$eps" </dev/null >/dev/null 2>&1 || exit 26
        rm -f "$eps"
    fi
done < /tmp/omni-eps-list
if [ -s "${main%.*}.bbl" ]; then
    cp "${main%.*}.bbl" "$job.bbl"
fi
nopdf="-no-pdf"
if [ "$engine" = "lualatex" ]; then
    nopdf=""
fi
prev_aux=""
for pass in 1 2 3 4; do
    if ! "$engine" $nopdf -no-shell-escape -no-parse-first-line -halt-on-error \
        -interaction=nonstopmode -jobname="$job" "$main" >/dev/null 2>&1; then
        if [ -f "$job.log" ]; then
            miss=$(sed -n "s/.*File \`\([A-Za-z0-9_.-]*\.[A-Za-z0-9]*\)' not found.*/\1/p" "$job.log" | head -n 1)
            if [ -z "$miss" ]; then
                miss=$(sed -nE 's/^.*Font [^=]+=([A-Za-z0-9_-]{1,60})( at [0-9.]+pt)? not loadable: Metric \(TFM\).*/\1.tfm/p' "$job.log" | head -n 1)
            fi
            if [ -n "$miss" ]; then
                printf 'tool=%s exit=1 line=- reason=missing %s\n' "$engine" "$miss" >&2
            elif grep -Fq 'Package natbib Error: Bibliography not compatible with author-year citations' "$job.log"; then
                printf 'tool=%s exit=1 line=- reason=natbib_numeric\n' "$engine" >&2
            elif grep -Eq 'fontspec error: "font-not-found"|Package fontspec Error:|The font .* cannot be|Font .* not loadable' "$job.log"; then
                printf 'tool=%s exit=1 line=- reason=font_not_found\n' "$engine" >&2
                exit 21
            fi
        fi
        exit 20
    fi
    if grep -Eq 'Missing character: There is no .* \(U\+(2E[8-9A-F][0-9A-F]|2F[0-9A-F]{2}|3[0-9A-F]{3}|[4-9][0-9A-F]{3}|F[9A][0-9A-F]{2}|FF[0-9A-E][0-9A-F]|2[0-9A-F]{4})\)' "$job.log"; then
        exit 21
    fi
    if [ "$pass" = 1 ] && [ "$2" = yes ] && [ ! -s "$job.bbl" ]; then
        if [ -s "$job.bcf" ]; then
            biber --noconf "$job" >/dev/null 2>&1 || exit 22
            continue
        elif [ -f "$job.aux" ] && grep -Fq '\bibdata{' "$job.aux" && grep -Fq '\bibstyle{' "$job.aux"; then
            bibtex "$job" >/dev/null 2>&1 || exit 22
            continue
        fi
    fi
    grep -Eq 'Rerun|undefined (references|citations)' "$job.log" || break
    if [ -f "$job.aux" ]; then
        cur_aux=$(cksum "$job.aux" 2>/dev/null || true)
        if [ -n "$cur_aux" ] && [ "$cur_aux" = "$prev_aux" ]; then
            break
        fi
        prev_aux="$cur_aux"
    fi
done
if [ "$engine" != "lualatex" ]; then
    set --
    for map in /tmp/texmf/fonts/map/dvips/newtx/newtx.map /tmp/texmf/fonts/map/dvips/rsfs/rsfs.map /tmp/texmf/fonts/map/dvips/doublestroke/dstroke.map /tmp/texmf/fonts/map/dvips/inconsolata/zi4.map; do
        if [ -f "$map" ]; then set -- "$@" -f "$map"; fi
    done
    xdvipdfmx "$@" -o "$job.pdf" "$job.xdv" >/dev/null 2>&1 || exit 20
fi
head -c 100663297 "$job.pdf"
"""

ERRORS = {
    21: "native_font_missing",
    22: "native_bibliography_failed",
    23: "native_references_unresolved",
    25: "native_eps_unavailable",
    26: "native_eps_failed",
    27: "native_bwrap_userns",
    125: "native_runtime_unavailable",
    137: "native_runtime_limit",
}


def font_map_args(packages: Path) -> list[str]:
    """Make privately installed Type 1 fonts visible without running updmap."""
    flags = []
    for rel in ("newtx/newtx.map", "rsfs/rsfs.map", "doublestroke/dstroke.map", "inconsolata/zi4.map"):
        path = packages / "fonts/map/dvips" / rel
        if path.is_file():
            flags.extend(["-f", path.name])
    return flags


def has_missing_cjk_glyph(log_bytes: bytes) -> bool:
    """Detect missing CJK glyphs without failing on an obscure bibliography symbol."""
    for match in re.finditer(rb"Missing character: There is no .*?\(U\+([0-9A-Fa-f]{4,6})\)", log_bytes):
        cp = int(match[1], 16)
        if (
            0x2E80 <= cp <= 0x30FF
            or 0xAC00 <= cp <= 0xD7A3
            or 0x3400 <= cp <= 0x4DBF
            or 0x4E00 <= cp <= 0x9FFF
            or 0xF900 <= cp <= 0xFAFF
            or 0xFF00 <= cp <= 0xFFEF
            or 0x20000 <= cp <= 0x2FA1F
        ):
            return True
    return False


def parse_compile_failure(details: bytes, tool_name: str, returncode: int, *, bibliography: bool = False) -> RuntimeError:
    # XeTeX reports missing TeX metrics differently from fontspec fonts.
    metric = re.search(
        rb"Font [^=\r\n]{1,100}=([A-Za-z0-9_-]{1,60})(?: at [0-9.]+pt)?\s+not loadable:\s+Metric \(TFM\)",
        details,
    )
    if metric and not bibliography:
        from .paper_native import package_for
        filename = metric[1].decode("ascii") + ".tfm"
        if package_for(filename):
            err = RuntimeError("native_compile_failed")
            err.detail = f"tool={tool_name} exit={returncode} line=- reason=missing {filename}"
            return err
    if not bibliography and re.search(
        rb'fontspec error: "font-not-found"|Package fontspec Error:|The font "[^"\n]*" cannot be|Font .* not loadable',
        details,
    ):
        err = RuntimeError("native_font_missing")
        err.detail = f"tool={tool_name} exit={returncode} line=- reason=font_not_found"
        return err
    line = re.search(rb"(?m)^l\.(\d+)", details)
    category = next(
        (
            k
            for k in (
                "Illegal unit of measure",
                "Undefined control sequence",
                "Missing $ inserted",
                "LaTeX Error",
                "File ended",
                "Extra }",
                "Runaway argument",
                "Emergency stop",
            )
            if k.encode() in details
        ),
        "compiler_exit",
    )
    missing = re.search(rb"File [`'\"]?([A-Za-z0-9_.-]{1,80}\.[A-Za-z0-9]{1,12})[`'\"]? not found", details)
    bad_pdf = re.search(rb"Unable to load picture or PDF file ['`]([A-Za-z0-9_./+-]{1,160}\.pdf)['`]", details, re.I)
    if missing:
        category = "missing " + missing[1].decode("ascii")
    elif b"Package natbib Error: Bibliography not compatible with author-year citations" in details:
        category = "natbib_numeric"
    elif bad_pdf:
        category = "badpdf " + bad_pdf[1].decode("ascii", "ignore")
    error = RuntimeError("native_bibliography_failed" if bibliography else "native_compile_failed")
    number = line[1].decode() if line else "-"
    error.detail = f"tool={tool_name} exit={returncode} line={number} reason={category}"
    return error


def cache_eps_get(eps_bytes: bytes) -> bytes | None:
    key = hashlib.sha256(eps_bytes).hexdigest()
    return _EPS_CACHE.get(key)


def cache_eps_put(eps_bytes: bytes, pdf_bytes: bytes) -> None:
    if len(pdf_bytes) <= 8 * 1024**2:
        if len(_EPS_CACHE) >= _EPS_CACHE_MAX:
            _EPS_CACHE.pop(next(iter(_EPS_CACHE)))
        _EPS_CACHE[hashlib.sha256(eps_bytes).hexdigest()] = pdf_bytes


def local_docker():
    exe = shutil.which("docker")
    if not exe:
        raise RuntimeError("native_runtime_unavailable")
    try:
        endpoint = os.environ.get("DOCKER_HOST")
        if not endpoint or os.environ.get("DOCKER_CONTEXT"):
            endpoint = subprocess.check_output(
                [exe, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                timeout=8,
                stderr=subprocess.DEVNULL,
                text=True,
            ).strip()
        if not endpoint.startswith(("unix:///", "npipe:////./pipe/")):
            raise RuntimeError("native_runtime_remote")
        cli = [exe, "--host", endpoint]
        if (
            subprocess.run(
                cli + ["info", "--format", "{{.OSType}}"],
                timeout=12,
                capture_output=True,
            ).stdout.strip()
            != b"linux"
        ):
            raise RuntimeError("native_runtime_unavailable")
        if subprocess.run(
            cli + ["image", "inspect", IMAGE],
            timeout=10,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode:
            raise RuntimeError("native_runtime_missing")
        return cli
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("native_runtime_unavailable") from exc


def archive(stream, root, files):
    if root not in files or not root.lower().endswith(".tex"):
        raise ValueError("invalid root")
    with tarfile.open(fileobj=stream, mode="w") as tar:
        for name, data in files.items():
            path = PurePosixPath(name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or not path.parts
                or str(path) != name
                or any(c in name for c in "\\:\0\r\n")
            ):
                raise ValueError("invalid path")
            item = tarfile.TarInfo(name)
            item.size = len(data)
            item.mode = 0o600
            tar.addfile(item, BytesIO(data))
    stream.seek(0)


# WSL and Linux use bubblewrap isolation. Do not mount personal home folders,
# Windows drives, or run downloaded sources in an unrestricted host process.
LOCAL = r"""
set -eu
extra_bin=$4
tex_root=$5
texmf_dir=$6
engine=${7:-xelatex}
export PATH="${extra_bin:+$extra_bin:}/usr/local/bin:/usr/bin:/bin"
req_tools="bwrap $engine kpsewhich tar"
if [ "$engine" != "lualatex" ]; then req_tools="$req_tools xdvipdfmx"; fi
for tool in $req_tools; do
    command -v "$tool" >/dev/null || exit 24
done
main=$1
bib=$2
body=$3
set -- --unshare-all --die-with-parent --new-session --clearenv \
    --setenv HOME /tmp/home --setenv PATH "$PATH" \
    --setenv openin_any p --setenv openout_any p --setenv shell_escape f \
    --setenv MKTEXTFM 0 --setenv MKTEXPK 0 --setenv MKTEXMF 0 \
    --ro-bind /usr /usr --dev /dev --proc /proc --size 536870912 --tmpfs /tmp --chdir /tmp
for dir in /bin /lib /lib64 /etc/fonts /etc/texmf /etc/alternatives /var/lib/texmf /var/cache/fontconfig /var/lib/tex-common /usr/local/texlive /opt/texlive; do
    if [ -d "$dir" ]; then set -- "$@" --ro-bind "$dir" "$dir"; fi
done
# libpaper 2 reads named dimensions (including a4) from /etc/paperspecs.
# Expose that file only, never the whole host /etc.
if [ -f /etc/paperspecs ]; then
    set -- "$@" --ro-bind /etc/paperspecs /etc/paperspecs
fi
if [ -n "$tex_root" ] && [ -d "$tex_root" ]; then
    set -- "$@" --ro-bind "$tex_root" "$tex_root"
fi
if [ -n "$texmf_dir" ] && [ -d "$texmf_dir" ]; then
    set -- "$@" --ro-bind "$texmf_dir" /tmp/texmf --setenv TEXMFHOME /tmp/texmf
fi
ulimit -t 180
ulimit -v 2097152
ulimit -f 196608
if ! err=$(bwrap "$@" /bin/sh -ec "command -v \"$engine\" >/dev/null && kpsewhich article.cls >/dev/null" </dev/null 2>&1); then
    case "$err" in
        *"Permission denied"*|*"Operation not permitted"*|*"namespace"*|*"uid map"*) exit 27 ;;
    esac
    exit 24
fi
exec bwrap "$@" /bin/sh -ec "$body" omni "$main" "$bib" "$engine"
"""


def _discover_linux_tex() -> tuple[str, str]:
    """Locate xelatex binary dir and isolated TeX root for upstream/TinyTeX installs."""
    candidates: list[Path] = []
    custom = os.environ.get("OMNI_TEXBIN", "").strip()
    if custom:
        candidates.append(Path(custom) / "xelatex")
    found = shutil.which("xelatex")
    if found:
        candidates.append(Path(found))
        if os.name != "nt":
            for base in (
                Path("/usr/local/texlive"),
                Path("/opt/texlive"),
                Path.home() / ".TinyTeX",
                Path.home() / "texlive",
            ):
                if base.is_dir():
                    candidates.extend(sorted(base.glob("**/bin/*/xelatex"), reverse=True))
    from .tex_setup import managed_bin
    managed = managed_bin()
    if managed:
        candidates.append(managed / "xelatex")
    for exe in candidates:
        try:
            real = exe.resolve()
        except OSError:
            continue
        if real.is_file() and (real.parent / "xdvipdfmx").is_file():
            bin_dir = str(real.parent)
            root_dir = ""
            # e.g. /home/user/.TinyTeX/bin/x86_64-linux/xelatex -> mount ONLY .TinyTeX
            if not bin_dir.startswith(("/usr/", "/bin")):
                ancestors = real.parents
                if len(ancestors) >= 3 and ancestors[1].name == "bin":
                    root_dir = str(ancestors[2])
                else:
                    root_dir = bin_dir
            return bin_dir, root_dir
    return "", ""


def _which(cmd: str) -> str | None:
    try:
        return shutil.which(cmd)
    except AttributeError:
        return None


_WIN_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
        "COM\xb9",
        "COM\xb2",
        "COM\xb3",
        "LPT\xb9",
        "LPT\xb2",
        "LPT\xb3",
    }
)


def _is_windows_reserved_relpath(rel_posix: str) -> bool:
    """Reject Windows DOS device names (e.g. CON.tex, aux/fig.pdf, NUL) in untrusted archives."""
    if PureWindowsPath(rel_posix).is_reserved():
        return True
    for part in rel_posix.replace("\\", "/").split("/"):
        stem = part.rstrip(" .").split(".", 1)[0].upper()
        if stem in _WIN_RESERVED_NAMES:
            return True
    return False


class _WIN32_IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class _WIN32_JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class _WIN32_JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _WIN32_JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", _WIN32_IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _WIN32_JOBOBJECT_BASIC_UI_RESTRICTIONS(ctypes.Structure):
    _fields_ = [("UIRestrictionsClass", ctypes.c_uint32)]


def _configure_win32_kernel32(kernel32):
    """Declare explicit 64-bit safe Win32 ABI argtypes/restype on every kernel32 entry point."""
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    kernel32.CreateJobObjectW.restype = ctypes.c_void_p
    kernel32.SetInformationJobObject.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
    ]
    kernel32.SetInformationJobObject.restype = ctypes.c_int
    kernel32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    kernel32.AssignProcessToJobObject.restype = ctypes.c_int
    kernel32.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel32.TerminateJobObject.restype = ctypes.c_int
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int
    kernel32.GetShortPathNameW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    kernel32.GetShortPathNameW.restype = ctypes.c_uint32
    return kernel32


_WIN32_KERNEL32 = None


def _get_win32_kernel32():
    global _WIN32_KERNEL32
    if _WIN32_KERNEL32 is None:
        dll = (
            ctypes.WinDLL("kernel32", use_last_error=True)
            if hasattr(ctypes, "WinDLL")
            else ctypes.windll.kernel32
        )
        _WIN32_KERNEL32 = _configure_win32_kernel32(dll)
    return _WIN32_KERNEL32


def discover_windows_tex() -> dict[str, Path | str] | None:
    """Discover native Windows TeX Live, TinyTeX, or MiKTeX toolchain."""
    candidates: list[Path] = []
    custom = os.environ.get("OMNI_TEXBIN", "").strip().strip('"')
    if custom:
        custom_path = Path(custom)
        candidates.append(custom_path.parent if custom_path.is_file() else custom_path)
    found = _which("xelatex.exe") or _which("xelatex")
    if found:
        candidates.append(Path(found).parent)
    # Only scan physical Windows installation folders on a real Windows host
    # when standard system lookup is active (keeps cross-platform unit mocks deterministic).
    if os.name == "nt" and (found or shutil.which("cmd.exe")):
        roots = []
        for env_key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA", "APPDATA", "USERPROFILE", "SystemDrive"):
            val = os.environ.get(env_key)
            if val:
                roots.append(Path(val))
        roots.append(Path("C:/"))
        seen_roots = set()
        for base in roots:
            if base in seen_roots or not base.exists():
                continue
            seen_roots.add(base)
            for pattern in (
                "texlive/*/bin/windows",
                "texlive/*/bin/win64",
                "texlive/*/bin/win32",
                "TinyTeX/bin/windows",
                "TinyTeX/bin/win32",
                "scoop/apps/tinytex/current/bin/windows",
                "scoop/apps/latex/current/texmfs/install/miktex/bin/x64",
                "Programs/MiKTeX*/miktex/bin/x64",
                "Programs/MiKTeX*/miktex/bin",
                "MiKTeX*/miktex/bin/x64",
                "MiKTeX*/miktex/bin",
            ):
                try:
                    candidates.extend(sorted(base.glob(pattern), reverse=True))
                except OSError:
                    continue

    from .tex_setup import managed_bin
    managed = managed_bin()
    if managed:
        candidates.append(managed)
    for folder in candidates:
        engine = folder / "xelatex.exe"
        driver = folder / "xdvipdfmx.exe"
        if not engine.is_file() or not driver.is_file():
            continue
        flavor = "miktex" if "miktex" in str(folder).lower() else "texlive"
        gs = None
        for gs_name in ("mgs.exe", "gswin64c.exe", "gswin32c.exe", "gs.exe"):
            cand = folder / gs_name
            if cand.is_file():
                gs = cand
                break
        if gs is None:
            # TeX Live on Windows bundles Ghostscript under tlpkg/tlgs/bin
            for ancestor in (folder.parent.parent, folder.parent):
                for gs_rel in ("tlpkg/tlgs/bin/gswin64c.exe", "tlpkg/tlgs/bin/gswin32c.exe"):
                    cand = ancestor / gs_rel
                    if cand.is_file():
                        gs = cand
                        break
                if gs is not None:
                    break
        if gs is None:
            for gs_cmd in ("gswin64c.exe", "gswin32c.exe", "mgs.exe"):
                which_gs = _which(gs_cmd)
                if which_gs:
                    gs = Path(which_gs)
                    break
        result: dict[str, Path | str] = {
            "bin": folder,
            "engine": engine,
            "driver": driver,
            "flavor": flavor,
        }
        if gs is not None:
            result["gs"] = gs
        for bib_tool in ("biber", "bibtex"):
            exe = folder / f"{bib_tool}.exe"
            if exe.is_file():
                result[bib_tool] = exe
        return result
    return None


class _WindowsJobSandbox:
    """Enforce Win32 Job Object memory, process-count, kill-on-close, and UI isolation."""

    def __init__(self, *, memory_mb: int = 1536, max_processes: int = 8):
        self.handle = None
        self._kernel32 = None
        self.memory_mb = memory_mb
        self.max_processes = max_processes

    def __enter__(self):
        if os.name != "nt":
            return self
        kernel32 = _get_win32_kernel32()
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            raise RuntimeError("native_compiler_unavailable")
        self.handle = job
        self._kernel32 = kernel32

        # ACTIVE_PROCESS (0x8) | PROCESS_MEMORY (0x100) | JOB_MEMORY (0x200)
        # | DIE_ON_UNHANDLED_EXCEPTION (0x400) | KILL_ON_JOB_CLOSE (0x2000)
        ext = _WIN32_JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        ext.BasicLimitInformation.LimitFlags = 0x00002708
        ext.BasicLimitInformation.ActiveProcessLimit = self.max_processes
        ext.ProcessMemoryLimit = min(1024, self.memory_mb) * 1024 * 1024
        ext.JobMemoryLimit = self.memory_mb * 1024 * 1024
        if not kernel32.SetInformationJobObject(job, 9, ctypes.byref(ext), ctypes.sizeof(ext)):
            kernel32.CloseHandle(job)
            self.handle = None
            self._kernel32 = None
            raise RuntimeError("native_compiler_unavailable")

        ui = _WIN32_JOBOBJECT_BASIC_UI_RESTRICTIONS(0x000000FF)
        kernel32.SetInformationJobObject(job, 4, ctypes.byref(ui), ctypes.sizeof(ui))
        return self

    def assign_and_resume(self, proc: subprocess.Popen) -> None:
        if os.name != "nt" or not self.handle or self._kernel32 is None:
            return
        proc_handle = int(proc._handle)
        if not self._kernel32.AssignProcessToJobObject(self.handle, proc_handle):
            # A process that exited before assignment returns ERROR_ACCESS_DENIED (5);
            # let _run_windows_sandboxed inspect its real exit code and log file.
            if proc.poll() is not None:
                return
            proc.kill()
            raise RuntimeError("native_compiler_unavailable")

    def terminate(self, exit_code: int = 1) -> None:
        if os.name == "nt" and self.handle and self._kernel32 is not None:
            self._kernel32.TerminateJobObject(self.handle, exit_code)

    def __exit__(self, *args):
        if os.name == "nt" and self.handle and self._kernel32 is not None:
            self._kernel32.CloseHandle(self.handle)
            self.handle = None
            self._kernel32 = None


def _run_windows_sandboxed(cmd: list[str], *, cwd: Path, env: dict[str, str], deadline: float, check_cancel) -> int:
    check_cancel()
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    with _WindowsJobSandbox() as sandbox:
        with subprocess.Popen(
            cmd,
            cwd=str(cwd),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        ) as child:
            try:
                sandbox.assign_and_resume(child)
                while child.poll() is None:
                    check_cancel()
                    if time.monotonic() > deadline:
                        raise TimeoutError("native_timeout")
                    try:
                        child.wait(timeout=0.2)
                    except subprocess.TimeoutExpired:
                        pass
                return child.returncode
            finally:
                if child.poll() is None:
                    sandbox.terminate()
                    child.kill()


def _strip_win_extended_prefix(raw: str) -> str:
    if raw.startswith("\\\\?\\UNC\\"):
        unc = "\\\\" + raw[8:]
        return unc if len(unc) < 248 else raw
    if raw.startswith("\\\\?\\") and len(raw) - 4 < 248:
        return raw[4:]
    return raw


def _win_safe_path(path: Path) -> Path:
    """Convert non-ASCII Windows paths to 8.3 short paths when available so 8-bit kpathsea/BibTeX tools succeed."""
    if os.name != "nt":
        return path
    raw = _strip_win_extended_prefix(str(path))
    path = Path(raw)
    if raw.isascii():
        return path
    try:
        kernel32 = _get_win32_kernel32()
        buf = ctypes.create_unicode_buffer(32768)
        # Walk up to the deepest existing ancestor if leaf directories have not been created yet.
        probe = path
        tail: list[str] = []
        while not probe.exists() and probe.parent != probe:
            tail.append(probe.name)
            probe = probe.parent
        length = kernel32.GetShortPathNameW(str(probe), buf, len(buf))
        if 0 < length < len(buf) and buf.value:
            short = Path(_strip_win_extended_prefix(buf.value))
            for part in reversed(tail):
                short = short / part
            return short
    except Exception:
        pass
    return path


def _prepare_windows_eps(root: str, files: dict[str, bytes], gs: Path | None, check_cancel) -> None:
    from .paper_source import SourceError

    eps = [name for name in list(files) if name.lower().endswith(".eps")]
    if not eps:
        return
    if len(eps) > 64:
        raise SourceError("paper_limit")
    existing_lower = {name.lower() for name in files}
    deadline = time.monotonic() + 45
    remaining = 48 * 1024**2
    generated: dict[str, bytes] = {}
    removed: list[str] = []
    for name in eps:
        check_cancel()
        pdf = name[:-4] + ".pdf"
        if pdf.lower() in existing_lower:
            removed.append(name)
            continue
        cached = cache_eps_get(files[name])
        if cached is not None:
            remaining -= len(cached)
            if remaining < 0:
                raise SourceError("paper_limit")
            generated[pdf] = cached
            existing_lower.add(pdf.lower())
            removed.append(name)
            continue
        if gs is None or not gs.is_file():
            raise RuntimeError("native_eps_unavailable")
        with tempfile.TemporaryDirectory(prefix="omni-figure-", ignore_cleanup_errors=True) as tmp:
            work = _win_safe_path(Path(tmp).resolve())
            (work / "input.eps").write_bytes(files[name])
            output = work / "output.pdf"
            sysroot = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR") or r"C:\Windows"
            gs_bin = _win_safe_path(gs.parent)
            env = {
                "SYSTEMROOT": sysroot,
                "WINDIR": sysroot,
                "PATH": f"{gs_bin};{Path(sysroot) / 'System32'}",
                "TEMP": str(work),
                "TMP": str(work),
                "USERPROFILE": str(work),
                "HOME": str(work),
            }
            # TeX Live ships a relocatable Ghostscript without the registry
            # entries used by the standalone Windows installer.
            if gs_bin.parent.name.lower() == "tlgs":
                base = gs_bin.parent
                env["GS_LIB"] = ";".join(str(base / rel) for rel in (
                    "Resource/Init", "lib", "Resource/Font", "fonts", "kanji", "iccprofiles"
                ))
            cmd = [
                str(_win_safe_path(gs)),
                "-dSAFER",
                "-dBATCH",
                "-dNOPAUSE",
                "-dEPSCrop",
                "-sDEVICE=pdfwrite",
                "-sOutputFile=output.pdf",
                "input.eps",
            ]
            rc = _run_windows_sandboxed(cmd, cwd=work, env=env, deadline=deadline, check_cancel=check_cancel)
            if rc or not output.is_file() or output.is_symlink():
                error = RuntimeError("native_eps_failed")
                error.detail = f"tool=gs exit={rc}"
                raise error
            size = output.stat().st_size
            remaining -= size
            if remaining < 0:
                raise SourceError("paper_limit")
            data = output.read_bytes()
            if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
                raise RuntimeError("native_eps_failed")
            cache_eps_put(files[name], data)
            generated[pdf] = data
            existing_lower.add(pdf.lower())
            removed.append(name)
    for name in removed:
        files.pop(name, None)
    files.update(generated)
    _rewrite_eps_paths(files)


def _rewrite_eps_paths(files):
    for name in files:
        if name.lower().endswith(".tex"):
            files[name] = _eps_to_pdf(files[name])


def _eps_to_pdf(content):
    content = re.sub(
        rb"(\\(?:includegraphics|plotone|epsffile|epsfbox)\*?(?:\[[^\]]*\])?\s*\{[^{}]+)\.eps\}",
        rb"\1.pdf}",
        content,
        flags=re.I,
    )
    content = re.sub(
        rb"(\\(?:epsfig|psfig)\s*\{[^{}]*?\b(?:file|figure)\s*=\s*[^{},\s]+)\.eps\b",
        rb"\1.pdf",
        content,
        flags=re.I,
    )
    return content


def _compile_windows_native(root: str, files: dict[str, bytes], check_cancel, toolchain: dict[str, Path | str]) -> bytes:
    from .paper_source import SourceError

    bin_dir = _win_safe_path(Path(toolchain["bin"]))
    engine = _win_safe_path(Path(toolchain["engine"]))
    driver = _win_safe_path(Path(toolchain["driver"]))
    flavor = str(toolchain["flavor"])
    gs = toolchain.get("gs")
    raw_packages = Path(
        os.environ.get("OMNI_TEXMF", Path(__file__).resolve().parents[1] / ".cache" / "omni-texmf")
    ).resolve()
    packages = _win_safe_path(raw_packages)
    # Persist an isolated fontconfig/MiKTeX/Biber cache directory outside the user's real %USERPROFILE%
    # so Windows XeLaTeX does not re-scan C:\Windows\Fonts (30-90s) on every compile pass.
    raw_profile = Path(os.environ.get("OMNI_WIN_PROFILE", raw_packages.parent / "omni-win-profile")).resolve()
    (raw_profile / "AppData" / "Roaming").mkdir(parents=True, exist_ok=True)
    (raw_profile / "AppData" / "Local").mkdir(parents=True, exist_ok=True)
    (raw_profile / "biber-cache").mkdir(parents=True, exist_ok=True)
    (raw_profile / "texmf-var").mkdir(parents=True, exist_ok=True)
    if flavor == "miktex":
        miktex_cfg = raw_profile / "AppData" / "Roaming" / "MiKTeX" / "miktex" / "config" / "miktex.ini"
        if not miktex_cfg.exists():
            miktex_cfg.parent.mkdir(parents=True, exist_ok=True)
            miktex_cfg.write_text("[MPM]\nAutoInstall=0\n", encoding="utf-8")
    profile_dir = _win_safe_path(raw_profile)
    _prepare_windows_eps(root, files, gs if isinstance(gs, Path) else None, check_cancel)

    with tempfile.TemporaryDirectory(prefix="omni-native-", ignore_cleanup_errors=True) as tmp:
        work = _win_safe_path(Path(tmp).resolve())
        work_resolved = work.resolve()
        temp_dir = work / ".omni-tmp"
        temp_dir.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            if _is_windows_reserved_relpath(name):
                raise SourceError("paper_invalid")
            dest = (work / name).resolve()
            if not dest.is_relative_to(work_resolved) or dest == work_resolved or dest.exists():
                raise SourceError("paper_invalid")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)

        main_in_work = work / root
        cwd = _win_safe_path(main_in_work.parent)
        main = cwd / main_in_work.name
        sysroot = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR") or r"C:\Windows"
        sysdrive = os.environ.get("SYSTEMDRIVE") or sysroot[:2] or "C:"
        # Clean environment: strip all user/API secrets and lock TeX file I/O to paranoid mode.
        env = {
            "SYSTEMDRIVE": sysdrive,
            "SYSTEMROOT": sysroot,
            "WINDIR": sysroot,
            "COMSPEC": os.environ.get("COMSPEC") or str(Path(sysroot) / "System32" / "cmd.exe"),
            "PATHEXT": os.environ.get("PATHEXT") or ".COM;.EXE;.BAT;.CMD",
            "PATH": f"{bin_dir};{Path(sysroot) / 'System32'}",
            "HOME": str(profile_dir),
            "USERPROFILE": str(profile_dir),
            "APPDATA": str(profile_dir / "AppData" / "Roaming"),
            "LOCALAPPDATA": str(profile_dir / "AppData" / "Local"),
            "PAR_GLOBAL_TEMP": str(profile_dir / "biber-cache"),
            "TEMP": str(temp_dir),
            "TMP": str(temp_dir),
            "TEXMFHOME": packages.as_posix(),
            "TEXMFVAR": (profile_dir / "texmf-var").as_posix(),
            "openin_any": "p",
            "openout_any": "p",
            "shell_escape": "f",
            "MIKTEX_ENABLEWRITE18": "n",
            "MIKTEX_ALLOWUNRESTRICTEDSUPERUSER": "false",
            "MKTEXTFM": "0",
            "MKTEXPK": "0",
            "MKTEXMF": "0",
        }
        for safe_sys_key in (
            "PROGRAMDATA",
            "ALLUSERSPROFILE",
            "PROGRAMFILES",
            "PROGRAMFILES(X86)",
            "COMMONPROGRAMFILES",
            "PROCESSOR_ARCHITECTURE",
            "NUMBER_OF_PROCESSORS",
        ):
            val = os.environ.get(safe_sys_key)
            if val:
                env[safe_sys_key] = val

        texmf_roots: list[Path] = []
        if packages.is_dir():
            texmf_roots.append(packages)
        if flavor == "miktex":
            # Discover packages installed via MiKTeX Console in per-user mode without exposing the rest of %APPDATA%.
            for env_key in ("APPDATA", "LOCALAPPDATA"):
                real_base = os.environ.get(env_key)
                if not real_base:
                    continue
                miktex_user_root = _win_safe_path((Path(real_base) / "MiKTeX").resolve())
                if miktex_user_root.is_dir() and any(
                    (miktex_user_root / sub).is_dir() for sub in ("tex", "fonts", "bibtex", "miktex")
                ):
                    if miktex_user_root not in texmf_roots:
                        texmf_roots.append(miktex_user_root)

        if texmf_roots:
            # Ensure both TeX Live and MiKTeX (including xdvipdfmx) discover auto-fetched & per-user packages/fonts.
            env["TEXINPUTS"] = ".;" + ";".join(f"{r.as_posix()}//" for r in texmf_roots) + ";"
            for env_var, rel_sub in (
                ("TFMFONTS", Path("fonts") / "tfm"),
                ("VFFONTS", Path("fonts") / "vf"),
                ("T1FONTS", Path("fonts") / "type1"),
                ("TTFONTS", Path("fonts") / "truetype"),
                ("OPENTYPEFONTS", Path("fonts") / "opentype"),
                ("TEXFONTMAPS", Path("fonts") / "map"),
                ("ENCFONTS", Path("fonts") / "enc"),
                ("BSTINPUTS", Path("bibtex") / "bst"),
                ("BIBINPUTS", Path("bibtex") / "bib"),
            ):
                dirs = [
                    f"{(r / rel_sub).as_posix()}//"
                    for r in texmf_roots
                    if (r / rel_sub).is_dir() or r == packages
                ]
                if dirs:
                    env[env_var] = ".;" + ";".join(dirs) + ";"

        deadline = time.monotonic() + 120
        job = "omni-result"

        def run_tool(exe: Path, *tool_args: str, bibliography: bool = False) -> None:
            rc = _run_windows_sandboxed(
                [str(exe), *tool_args], cwd=cwd, env=env, deadline=deadline, check_cancel=check_cancel
            )
            if rc:
                error_log = cwd / (job + (".blg" if bibliography else ".log"))
                details = error_log.read_bytes()[:4_000_000] if error_log.is_file() else b""
                raise parse_compile_failure(details, exe.name, rc, bibliography=bibliography)

        bbl = cwd / (job + ".bbl")
        supplied = main.with_suffix(".bbl")
        supplied_key = PurePosixPath(root).with_suffix(".bbl").as_posix()
        has_db = not (supplied.is_file() and supplied.stat().st_size) and any(
            name.lower().endswith(".bib") for name in files
        )
        if supplied.is_file() and not has_db and supplied != bbl:
            bbl.write_bytes(supplied.read_bytes())

        extra_flags = ["--disable-installer"] if flavor == "miktex" else []
        if flavor == "miktex":
            for r in texmf_roots:
                if any((r / sub).is_dir() for sub in ("tex", "fonts", "bibtex")):
                    extra_flags.append(f"--include-directory={r}")

        prev_aux = None
        for iteration in range(4):
            run_tool(
                engine,
                "-no-pdf",
                "-no-shell-escape",
                "-no-parse-first-line",
                "-halt-on-error",
                "-interaction=nonstopmode",
                *extra_flags,
                "-jobname=" + job,
                "./" + main.name,
            )
            log_path = cwd / (job + ".log")
            log = log_path.read_bytes()[:4_000_000] if log_path.is_file() else b""
            if has_missing_cjk_glyph(log):
                raise RuntimeError("native_font_missing")
            aux = cwd / (job + ".aux")
            aux_bytes = aux.read_bytes()[:4_000_000] if aux.is_file() else b""
            if iteration == 0 and has_db:
                backend = (
                    "biber"
                    if (cwd / (job + ".bcf")).is_file()
                    else "bibtex"
                    if b"\\bibdata{" in aux_bytes and b"\\bibstyle{" in aux_bytes
                    else None
                )
                if backend:
                    bib_exe = toolchain.get(backend)
                    if not isinstance(bib_exe, Path) or not bib_exe.is_file():
                        raise RuntimeError(f"native_{backend}_missing")
                    bib_exe = _win_safe_path(bib_exe)
                    bib_opts = ["--noconf"] if backend == "biber" else []
                    if flavor == "miktex" and backend == "bibtex":
                        bib_opts.append("--disable-installer")
                    run_tool(bib_exe, *bib_opts, job, bibliography=True)
                    if not bbl.is_file() or not bbl.stat().st_size:
                        raise RuntimeError("native_bibliography_failed")
                    continue
            if not any(hint in log for hint in (b"Rerun", b"undefined references", b"undefined citations")):
                break
            aux_hash = hashlib.sha256(aux_bytes).digest() if aux_bytes else None
            if aux_hash is not None and aux_hash == prev_aux:
                break
            prev_aux = aux_hash

        if bbl.is_file() and bbl.stat().st_size <= 4_000_000:
            files[supplied_key] = bbl.read_bytes()

        driver_flags: list[str] = []
        driver_flags.extend(font_map_args(packages))
        run_tool(driver, *driver_flags, "-o", job + ".pdf", job + ".xdv")
        pdf_path = cwd / (job + ".pdf")
        if not pdf_path.is_file():
            raise RuntimeError("native_pdf_invalid")
        if pdf_path.stat().st_size > LIMIT:
            raise SourceError("paper_limit")
        result = pdf_path.read_bytes()
        if not result.startswith(b"%PDF-") or b"%%EOF" not in result[-1024:]:
            raise RuntimeError("native_pdf_invalid")
        return result


def _prepare_windows_cli() -> int:
    """CLI entry point for Prepare-Omni-Paper-Windows.cmd (0=verified, 2=no native TeX, 1=smoke compile failed)."""
    from . import import_paper
    from .paper_native import prepare_missing, project

    toolchain = discover_windows_tex()
    if not toolchain:
        return 2
    print("Detected TeX:", toolchain["flavor"], "->", toolchain["engine"], flush=True)
    try:
        prepare_missing("xeCJK.sty", lambda: None)
        prepare_missing("ctex.sty", lambda: None)
        src = (
            b"\\documentclass{article}\\title{OmniPaper}\\begin{document}\\maketitle\\section{Intro}"
            + "\u4e2d\u6587\u8bd5\u6392 OK $E=mc^2$.".encode("utf-8")
            + b"\\end{document}"
        )
        paper = import_paper({"name": "smoke.tex", "content": base64.b64encode(src).decode("ascii")})
        started = time.monotonic()
        pdf = None
        for _ in range(4):
            main, files = project(paper, [], "zh-CN", preflight=True)
            try:
                pdf = compile_local(main, files, lambda: None)
                break
            except RuntimeError as exc:
                detail = getattr(exc, "detail", "")
                match = re.search(r"reason=missing ([A-Za-z0-9_.-]+)$", detail)
                if match and prepare_missing(match[1], lambda: None):
                    continue
                raise
        if not pdf:
            raise RuntimeError("native_pdf_invalid")
        print(
            f"Sandboxed Chinese PDF smoke test OK ({len(pdf)} bytes, {time.monotonic() - started:.1f}s)",
            flush=True,
        )
        return 0
    except Exception as exc:
        detail = getattr(exc, "detail", "")
        suffix = f" ({detail})" if detail else ""
        print(f"Windows TeX smoke test failed: {exc}{suffix}", file=sys.stderr, flush=True)
        return 1


def compile_local(root, files, check_cancel, *, engine="xelatex"):
    if engine not in ("xelatex", "lualatex"):
        raise ValueError("engine")
    packages = Path(
        os.environ.get("OMNI_TEXMF", Path(__file__).resolve().parents[1] / ".cache" / "omni-texmf")
    ).resolve()
    if sys.platform == "win32":
        # Native Windows Job Object sandbox runs XeLaTeX only (LuaTeX requires kernel filesystem isolation via WSL bwrap or Docker).
        if engine == "xelatex":
            toolchain = discover_windows_tex()
            if toolchain is not None:
                try:
                    return _compile_windows_native(root, files, check_cancel, toolchain)
                except RuntimeError as exc:
                    if str(exc) != "native_compiler_unavailable":
                        raise
        wsl = _which("wsl.exe")
        if not wsl:
            raise RuntimeError("native_compiler_unavailable")
        prefix = [wsl, "--exec", "/bin/sh"]
        extra_bin = tex_root = texmf_dir = ""
    elif sys.platform.startswith("linux") and shutil.which("bwrap"):
        prefix = ["/bin/sh"]
        extra_bin, tex_root = _discover_linux_tex()
        texmf_dir = str(packages) if packages.is_dir() else ""
    else:
        raise RuntimeError("native_compiler_unavailable")
    args = prefix + [
        "-c",
        LOCAL,
        "omni",
        root,
        "yes" if any(n.lower().endswith(".bib") for n in files) else "no",
        SCRIPT,
        extra_bin,
        tex_root,
        texmf_dir,
        *([engine] if engine != "xelatex" else []),
    ]
    return _worker(root, files, check_cancel, args)


def compile_container(root, files, check_cancel, *, engine="xelatex"):
    if engine not in ("xelatex", "lualatex"):
        raise ValueError("engine")
    check_cancel()
    cli = local_docker()
    name = "omni-" + secrets.token_hex(12)
    args = cli + [
        "run",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "-i",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--pids-limit=64",
        "--memory=1g",
        "--cpus=1",
        "--log-driver=none",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=512m,mode=1777",
        "--entrypoint",
        "/bin/sh",
        IMAGE,
        "-ec",
        SCRIPT,
        "omni",
        root,
        "yes" if any(n.lower().endswith(".bib") for n in files) else "no",
        *([engine] if engine != "xelatex" else []),
    ]
    return _worker(root, files, check_cancel, args, cli, name)


def _worker(root, files, check_cancel, args, cli=None, name=None):
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as err_out:
        if any(name.lower().endswith(".eps") for name in files):
            files = files.copy()
            _rewrite_eps_paths(files)
        archive(source, root, files)
        check_cancel()
        deadline = time.monotonic() + 240
        popen_kw = {}
        if os.name != "nt":
            popen_kw["start_new_session"] = True
        with subprocess.Popen(args, stdin=source, stdout=output, stderr=err_out, **popen_kw) as child:
            try:
                while child.poll() is None:
                    check_cancel()
                    if time.monotonic() > deadline:
                        raise TimeoutError("native_timeout")
                    time.sleep(0.2)
            finally:
                if child.poll() is None:
                    if os.name != "nt" and isinstance(getattr(child, "pid", None), int):
                        try:
                            os.killpg(child.pid, signal.SIGKILL)
                        except (ProcessLookupError, PermissionError, OSError):
                            child.kill()
                    else:
                        child.kill()
                    if cli:
                        try:
                            subprocess.run(
                                cli + ["rm", "-f", name],
                                timeout=10,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                            )
                        except (OSError, subprocess.SubprocessError):
                            pass
            err_out.seek(0)
            if FIXTURE_LOG and child.returncode:
                print(err_out.read(12000).decode("utf-8", "replace"))
                err_out.seek(0)
            diag_raw = err_out.read(512).decode("ascii", "ignore").strip()
            diag = ""
            if re.fullmatch(r"tool=[A-Za-z0-9_.-]+ exit=\d+ line=[0-9-]+ reason=[A-Za-z0-9_ .-]{1,96}", diag_raw):
                diag = diag_raw
            if not cli and child.returncode not in (0, 20, 21, 22, 23, 25, 26, 27):
                raise RuntimeError("native_compiler_unavailable")
            if child.returncode:
                error = RuntimeError(ERRORS.get(child.returncode, "native_compile_failed"))
                if diag:
                    error.detail = diag
                raise error
        output.seek(0)
        pdf = output.read(LIMIT + 1)
        if len(pdf) > LIMIT or not pdf.startswith(b"%PDF-") or b"%%EOF" not in pdf[-1024:]:
            raise RuntimeError("native_pdf_invalid")
        return pdf
