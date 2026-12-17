"""Resolve a self-managed PDF2ZH Next launcher without running its CLI or importing BabelDOC."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from utils.error_catalog import EngineSetupError
from utils.logging_setup import get_logger

logger = get_logger("next_runtime")
NEXT_MODULES = ("pdf2zh_next", "pdf2zh_next.main")

# Run inside the candidate interpreter. Preserve the user's site packages, but
# don't let a module in the working directory masquerade as the installed engine.
_PROBE = """
import json, sys, sysconfig
from importlib.metadata import distribution, PackageNotFoundError
from importlib.util import find_spec
from pathlib import Path
sys.path[:] = [p for p in sys.path if p]
try:
    dist = distribution("pdf2zh-next")
except PackageNotFoundError:
    print(json.dumps({"state": "missing" if find_spec("pdf2zh_next") is None else "incomplete"}))
else:
    spec = find_spec("pdf2zh_next")
    entry = next((e for e in dist.entry_points if e.group == "console_scripts" and e.name == "pdf2zh_next"), None)
    paths = [sysconfig.get_path("scripts")]
    for scheme in ("nt_user", "posix_user", "osx_framework_user"):
        if scheme in sysconfig.get_scheme_names():
            paths.append(sysconfig.get_path("scripts", scheme))
    package = Path(dist.locate_file("pdf2zh_next/__init__.py"))
    valid = (spec and spec.origin and entry and entry.value.startswith("pdf2zh_next.main:")
             and (not package.is_file() or package.samefile(spec.origin))
             and Path(spec.origin).with_name("main.py").is_file())
    print(json.dumps(dict(state="ok" if valid else "incomplete", version=dist.version,
                          module=spec.origin if spec else None, scripts=paths)))
"""


def _candidates(launcher, env):
    if launcher:
        directory = launcher.parent
        if directory.name.lower() == "scripts":
            yield directory / "python.exe"
            yield directory.parent / "python.exe"  # Conda
        else:
            yield directory / "python"
            yield directory / "python3"
            yield directory / "python.exe"
    # pip install --user puts the launcher outside the Python installation.
    # Do not resolve symlinks here: venv Python needs its own pyvenv.cfg.
    if sys.executable:
        yield Path(sys.executable)
    if not launcher:
        # Without a CLI there is no evidence linking another PATH Python
        # to the selected installation. Only use the Server's own Python.
        return
    for name in ("python", "python3"):
        path = shutil.which(name, path=env.get("PATH"))
        if path and "windowsapps" not in Path(path).parent.name.lower():
            yield Path(path)


def external_next_python(command="pdf2zh_next", env=None):
    env = os.environ if env is None else env
    found = shutil.which(str(command), path=env.get("PATH"))
    launcher = Path(found).absolute() if found else None
    logger.info("pdf2zh_next | enable_venv=False | Server Python=%s | PATH launcher=%s",
                sys.executable, launcher or "(not found)")
    failed = False
    seen = set()
    for python in _candidates(launcher, env):
        if python in seen or not python.is_file():
            continue
        seen.add(python)
        try:
            result = subprocess.run(
                [str(python), "-B", "-X", "utf8", "-c", _PROBE],
                env=env, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=6,
            )
            if result.returncode:
                raise ValueError(result.stderr.strip() or f"exit {result.returncode}")
            info = json.loads(result.stdout.strip().splitlines()[-1])
            if info["state"] != "ok":
                logger.info("pdf2zh_next | Python=%s | %s", python, info["state"])
                failed |= info["state"] != "missing"
                continue
            # Never substitute an unrelated installation for a selected launcher.
            if launcher and launcher.parent not in {Path(p) for p in info["scripts"] if p}:
                logger.info("pdf2zh_next | Python=%s | scripts mismatch: %s", python, info["scripts"])
                continue
            logger.info("pdf2zh_next %s | Python=%s | module=%s", info["version"], python, info["module"])
            return python
        except (OSError, subprocess.TimeoutExpired, ValueError, IndexError, TypeError, KeyError) as exc:
            failed = True
            logger.warning("pdf2zh_next | Python=%s | probe failed: %s", python, exc)
    if failed:
        raise EngineSetupError("NEXT_PROBE_FAILED")
    raise EngineSetupError("NEXT_PYTHON_MISMATCH" if launcher else "NEXT_ENGINE_MISSING")
