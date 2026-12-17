from __future__ import annotations

import contextvars
from contextlib import contextmanager
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Iterable

from utils.update_interaction import can_prompt_for_update
from utils.logging_setup import console_text, redact_secrets
from utils.package_network import print_probe_report
from utils.package_network import probe_indexes
from utils.package_network import usable_indexes


def _configure_windows_console_output() -> None:
    """Prevent diagnostic Unicode from crashing legacy Windows consoles.

    Keep the console's chosen encoding (for example GBK/CP936) and only make
    unrepresentable characters replaceable. This avoids UnicodeEncodeError
    from status symbols such as check marks without forcing UTF-8 on users.
    """
    if platform.system() != "Windows":
        return
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(errors="replace")
        except (OSError, ValueError, TypeError):
            pass


_configure_windows_console_output()

SERVER_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VENV_CONFIG = SERVER_ROOT / "config" / "venv.json.example"

ENGINE_ENV_NAMES = {
    "pdf2zh": "zotero-pdf2zh-venv",
    "pdf2zh_next": "zotero-pdf2zh-next-venv",
    "wenyi": "zotero-wenyi-venv",
}
PRIMARY_PACKAGES = {
    "pdf2zh": "pdf2zh",
    "pdf2zh_next": "pdf2zh-next",
    "wenyi": "wenyi-cli",
}
VERSION_PACKAGES = {
    "pdf2zh": ["pdf2zh", "BabelDOC", "PyMuPDF", "pypdf", "tencentcloud-sdk-python-tmt"],
    "pdf2zh_next": ["pdf2zh-next", "BabelDOC", "PyMuPDF", "pypdf", "bitstring"],
    "wenyi": ["wenyi-cli", "wenyi-core", "wenyi-babeldoc-bridge", "BabelDOC", "PyMuPDF"],
}
THINKING_FLAGS = (
    "--deepseek-thinking-mode",
    "--deepseek-reasoning-effort",
)
MIN_PDF2ZH_NEXT = "2.9.0"
# Tested release combination. The thinking capability minimum above remains
# separate: a healthy older runtime must not become unusable just because a
# newer release baseline is available.
PDF2ZH_NEXT_BASELINE = {
    "pdf2zh-next": "2.10.2",
    "BabelDOC": "0.8.2",
    "PyMuPDF": "1.28.2",
}


def pdf2zh_next_matches_baseline(versions: Mapping[str, str | None]) -> bool:
    return all(
        versions.get(name) == version
        for name, version in PDF2ZH_NEXT_BASELINE.items()
    )


def managed_python_env(
    source: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Return an environment isolated from ambient Python package paths.

    Managed uv/conda runtimes must resolve packages from their own prefix. A
    machine-wide PYTHONPATH or PYTHONHOME can otherwise make a venv CLI import
    pure-Python files from the system installation while loading compiled
    extensions from somewhere else. Keep every unrelated variable (PATH,
    proxies, CUDA settings, credentials, and terminal settings) unchanged.
    """
    env = dict(os.environ if source is None else source)
    blocked = {"PYTHONHOME", "PYTHONPATH", "PYTHONNOUSERSITE"}
    for key in tuple(env):
        if key.upper() in blocked:
            env.pop(key, None)
    env["PYTHONNOUSERSITE"] = "1"
    return env


def pdf2zh_next_meets_minimum(version: str | None) -> bool:
    """Return True when the runtime satisfies the DeepSeek V4 minimum."""
    from packaging.version import InvalidVersion, Version

    try:
        installed = Version(version or "")
    except InvalidVersion:
        return False
    return not installed.is_prerelease and installed >= Version(MIN_PDF2ZH_NEXT)


def environment_python_candidates(env_dir: Path) -> tuple[Path, ...]:
    """Return supported Python locations for a managed environment.

    On Windows, uv/venv puts Python in ``Scripts\\python.exe`` while Conda
    puts it at the environment root as ``<env>\\python.exe``.  The v4.1.0
    lifecycle originally assumed the uv layout for both managers, which made a
    healthy Windows Conda environment look broken immediately after creation.
    """
    env_dir = Path(env_dir)
    if platform.system() == "Windows":
        return (
            env_dir / "python.exe",
            env_dir / "python3.exe",
            env_dir / "Scripts" / "python.exe",
            env_dir / "Scripts" / "python3.exe",
        )
    return (env_dir / "bin" / "python", env_dir / "bin" / "python3")


def resolve_environment_python(env_dir: Path) -> Path:
    candidates = environment_python_candidates(env_dir)
    for candidate in candidates:
        if candidate.exists():
            return candidate
    # Callers still verify existence.  This fallback only gives diagnostics a
    # manager-appropriate expected path when environment creation is incomplete.
    env_dir = Path(env_dir)
    if platform.system() == "Windows" and (env_dir / "conda-meta").exists():
        return env_dir / "python.exe"
    return candidates[-1]


def resolve_environment_root(python_path: Path) -> Path:
    """Recover an environment root from either uv/venv or Conda Python."""
    python_path = Path(python_path)
    parent = python_path.parent
    if platform.system() == "Windows":
        return parent.parent if parent.name.lower() == "scripts" else parent
    return parent.parent if parent.name == "bin" else parent


def environment_path_entries(env_dir: Path, env_tool: str) -> list[Path]:
    """Return PATH entries needed to execute tools from a managed environment."""
    env_dir = Path(env_dir)
    if platform.system() != "Windows":
        candidates = [env_dir / "bin"]
    elif env_tool == "conda":
        # Important parts of a normal ``conda activate`` PATH on Windows.
        candidates = [
            env_dir,
            env_dir / "Library" / "mingw-w64" / "bin",
            env_dir / "Library" / "usr" / "bin",
            env_dir / "Library" / "bin",
            env_dir / "Scripts",
            env_dir / "bin",
        ]
    else:
        candidates = [env_dir / "Scripts"]

    result: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = os.path.normcase(os.path.abspath(str(candidate)))
        if candidate.exists() and key not in seen:
            seen.add(key)
            result.append(candidate)
    return result


def _python_in_env_dir(env_dir: Path) -> Path:
    # Compatibility alias for the lifecycle internals.
    return resolve_environment_python(env_dir)


def _bin_dir(env_dir: Path) -> Path:
    return env_dir / ("Scripts" if platform.system() == "Windows" else "bin")


def load_environment_config(config_path: str | os.PathLike[str] | None = None) -> dict:
    path = Path(config_path) if config_path else DEFAULT_VENV_CONFIG
    if not path.exists():
        path = DEFAULT_VENV_CONFIG
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_requirements(
    engine: str,
    env_tool: str,
    config_path: str | os.PathLike[str] | None = None,
) -> tuple[str, list[str]]:
    config = load_environment_config(config_path)
    engine_config = config.get(engine, {}).get(env_tool, {})
    packages = list(engine_config.get("packages", []))
    if packages and engine in {"pdf2zh", "pdf2zh_next"} and "bitstring>=4.3.0,<5" not in packages:
        packages.append("bitstring>=4.3.0,<5")
    # pdf2zh 1.9.11 imports TextTranslateRequest before parsing --help.
    if (
        packages and engine == "pdf2zh"
        and "tencentcloud-sdk-python-tmt<3.1" not in packages
    ):
        packages.append("tencentcloud-sdk-python-tmt<3.1")
    return (
        str(engine_config.get("python_version", "3.12")),
        packages,
    )


def _conda_info() -> dict | None:
    if not shutil.which("conda"):
        return None
    try:
        result = subprocess.run(
            ["conda", "info", "--json"],
            capture_output=True,
            text=True,
            errors="replace",
            check=True,
            env=managed_python_env(),
            timeout=60,
        )
        return json.loads(result.stdout)
    except Exception:
        return None


def find_conda_env_path(name: str) -> Path | None:
    info = _conda_info()
    if not info:
        return None
    for raw_path in info.get("envs", []):
        path = Path(raw_path)
        if path.name == name:
            return path
    for raw_dir in info.get("envs_dirs", []):
        path = Path(raw_dir) / name
        if path.exists():
            return path
    return None


def _query_conda_python(name: str) -> Path | None:
    """Ask conda which Python a named environment actually runs.

    Windows Conda layouts vary, and ``conda info --json`` can lag behind a
    freshly created environment. ``conda run -n ... python`` is the same
    lookup users get after ``conda activate``.
    """
    conda_path = shutil.which("conda")
    if not conda_path:
        return None
    command = [
        conda_path,
        "run",
        "-n",
        name,
        "python",
        "-c",
        "import sys; print(sys.executable)",
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            errors="replace",
            env=managed_python_env(),
            timeout=180,
        )
    except Exception:
        return None
    for line in reversed((result.stdout or "").splitlines()):
        candidate = Path(line.strip().strip('"'))
        if candidate.is_file():
            return candidate
    return None


def _resolve_named_conda_python(name: str, env_dir: Path | None = None) -> Path | None:
    env_dir = env_dir or find_conda_env_path(name)
    if env_dir:
        python_path = resolve_environment_python(env_dir)
        if python_path.exists():
            return python_path
    queried = _query_conda_python(name)
    if queried is not None and queried.exists():
        return queried
    return None


# Allow headroom for wheel metadata, bytecode and temporary install suffixes.
_LONG_MODULE = "Lib/site-packages/openai/types/responses/response_computer_tool_call_output_screenshot_param.py"


def _fits_windows_venv(path: Path) -> bool:
    # Windows counts UTF-16 code units, not Python code points.
    return len(str(path / _LONG_MODULE).encode("utf-16-le")) // 2 < 240


def _uv_install_path(engine: str) -> Path:
    local = SERVER_ROOT / ENGINE_ENV_NAMES[engine]
    if platform.system() != "Windows" or _fits_windows_venv(local):
        return local
    # Stable across in-place updates. Different installations must never
    # upgrade one another's dependencies or share a partially installed venv.
    key = hashlib.sha256(os.path.normcase(str(SERVER_ROOT)).encode("utf-8")).hexdigest()[:16]
    name = {"pdf2zh_next": "next", "pdf2zh": "legacy", "wenyi": "wenyi"}[engine]
    app_data = os.environ.get("LOCALAPPDATA")
    bases = [Path(app_data) / "PDF2zh" / "envs"] if app_data else []
    bases.append(Path.home() / ".pdf2zh" / "envs")
    for base in bases:
        if base.is_absolute() and _fits_windows_venv(base / key / name):
            return base / key / name
    return local


def _alternate(path):
    return path.with_name(path.name + ".alt")


def _active_uv_path(primary):
    alternate = _alternate(primary)
    if (primary.parent / (primary.name + ".use-alt")).is_file() and resolve_environment_python(alternate).is_file():
        return alternate
    return primary


@contextmanager
def _installation_lock(directory):
    # OS locks are released on process exit, including a crash.
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".pdf2zh-install.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError(console_text(
                "翻译环境正在由其他进程更新，请等待完成后重试。",
                "Another process is updating the engine. Retry when it finishes.",
            )) from exc
        yield


def _uv_existing_path(engine: str) -> Path:
    local = SERVER_ROOT / ENGINE_ENV_NAMES[engine]
    target = _uv_install_path(engine)
    if target != local:
        active = _active_uv_path(target)
        if (active / ".pdf2zh-ready").is_file() and resolve_environment_python(active).is_file():
            return active
    # Never let an interrupted installation mask an older usable environment.
    return _active_uv_path(local)


def find_existing_environment(
    engine: str,
    env_tool: str = "auto",
) -> tuple[str, Path, Path] | None:
    env_name = ENGINE_ENV_NAMES[engine]
    if env_tool in {"auto", "uv"}:
        env_dir = _uv_existing_path(engine)
        python_path = _python_in_env_dir(env_dir)
        if python_path.exists():
            return "uv", env_dir, python_path
    if env_tool in {"auto", "conda"}:
        env_dir = find_conda_env_path(env_name)
        python_path = _resolve_named_conda_python(env_name, env_dir)
        if python_path is not None and python_path.exists():
            return "conda", resolve_environment_root(python_path), python_path
    return None


def read_versions(python_path: Path, engine: str, *, timeout=60) -> dict[str, str | None]:
    names = VERSION_PACKAGES[engine]
    code = (
        "import json; "
        "from importlib.metadata import version, PackageNotFoundError; "
        f"names={names!r}; out={{}}; "
        "\nfor name in names:\n"
        "    try: out[name]=version(name)\n"
        "    except PackageNotFoundError: out[name]=None\n"
        "print(json.dumps(out))"
    )
    result = subprocess.run(
        [str(python_path), "-I", "-X", "utf8", "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=managed_python_env(),
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or "").strip() or "无法读取翻译环境版本")
    return json.loads(result.stdout)


def format_versions(versions: dict[str, str | None]) -> str:
    return ", ".join(
        f"{name}={value}" for name, value in versions.items() if value is not None
    )


def _runtime_command(python_path: Path, module: str) -> list[str]:
    env_dir = resolve_environment_root(python_path)
    executable = _bin_dir(env_dir) / (
        module + (".exe" if platform.system() == "Windows" else "")
    )
    if executable.exists():
        return [str(executable)]
    return [str(python_path), "-m", module]


def runtime_supports_deepseek_thinking(
    python_path: Path,
    *,
    env: Mapping[str, str] | None = None,
    isolated: bool = False,
    strict: bool = False,
) -> bool:
    """Check DeepSeek V4 capability without importing or starting pdf2zh_next.

    pdf2zh_next 2.9.0 imports BabelDOC/high-level modules before its CLI parser
    runs, so ``pdf2zh_next --help`` is not a safe health probe: on some Macs it
    can spend more than a minute in import/asset initialization.  We instead
    inspect the installed distribution files using importlib.metadata from the
    target interpreter.  This verifies both DeepSeek setting fields and the
    generic underscore-to-hyphen CLI argument generation used upstream.
    """
    code = (
        "import json; "
        "from importlib.metadata import distribution; "
        "from pathlib import Path; "
        "out={'supported': False, 'reason': ''}; "
        "\ntry:\n"
        "    dist=distribution('pdf2zh-next')\n"
        "    settings=Path(dist.locate_file('pdf2zh_next/config/translate_engine_model.py'))\n"
        "    cli=Path(dist.locate_file('pdf2zh_next/config/main.py'))\n"
        "    settings_text=settings.read_text(encoding='utf-8')\n"
        "    cli_text=cli.read_text(encoding='utf-8')\n"
        "    fields=('deepseek_thinking_mode','deepseek_reasoning_effort')\n"
        "    field_ok=all(field in settings_text for field in fields)\n"
        "    cli_ok='field_name.replace(\"_\", \"-\").lower()' in cli_text\n"
        "    out={'supported': bool(field_ok and cli_ok), 'reason': 'ok' if field_ok and cli_ok else 'missing-fields-or-cli-mapping'}\n"
        "except Exception as exc:\n"
        "    out={'supported': False, 'reason': type(exc).__name__ + ': ' + str(exc)}\n"
        "print(json.dumps(out))"
    )
    try:
        runtime_env = (
            managed_python_env(env)
            if isolated
            else dict(os.environ if env is None else env)
        )
        command = [str(python_path)]
        if isolated:
            command.append("-I")
        command.extend(["-X", "utf8", "-c", code])
        result = subprocess.run(
            command,
            cwd=SERVER_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=runtime_env,
            timeout=20,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or f"exit {result.returncode}")
        payload = json.loads(result.stdout.strip())
        if payload.get("reason") not in ("ok", "missing-fields-or-cli-mapping"):
            raise RuntimeError(payload.get("reason") or "Invalid capability report")
        return bool(payload.get("supported"))
    except Exception as exc:
        if strict:
            from utils.error_catalog import EngineSetupError
            raise EngineSetupError("NEXT_PROBE_FAILED") from exc
        return False


def _package_manager_env() -> dict[str, str]:
    env = managed_python_env()
    env.setdefault("UV_HTTP_CONNECT_TIMEOUT", "10")
    env.setdefault("UV_HTTP_TIMEOUT", "120")
    env.setdefault("UV_HTTP_RETRIES", "5")
    return env


def _build_install_command(
    env_tool: str,
    python_path: Path,
    requirements: Iterable[str],
    index_url: str,
    *,
    reinstall: bool = False,
    upgrade: bool = False,
) -> list[str] | None:
    requirements = list(requirements)
    if env_tool == "uv":
        uv_path = shutil.which("uv")
        if not uv_path:
            return None
        command = [uv_path, "pip", "install"]
        if upgrade:
            command.append("--upgrade")
        if reinstall:
            command.append("--reinstall")
        command.extend(
            ["--index-url", index_url, *requirements, "--python", str(python_path)]
        )
        return command
    command = [str(python_path), "-I", "-m", "pip", "install"]
    if upgrade:
        command.append("--upgrade")
    if reinstall:
        command.append("--force-reinstall")
    command.extend(["--index-url", index_url, *requirements])
    return command


def choose_install_sources(
    engine: str,
    env_tool: str,
    python_path: Path,
    requirements: list[str],
    preferred_index: str | None = None,
    network_timeout: float = 4.0,
) -> list[str]:
    results = probe_indexes(
        PRIMARY_PACKAGES[engine],
        preferred_index=preferred_index,
        timeout=network_timeout,
    )
    print_probe_report(results)
    # Full resolution belongs to the visible installer, which already retries
    # the next source on failure. Repeating it here can download every wheel
    # once per mirror before installation even begins.
    return [result.url for result in usable_indexes(results)]


def _remove_conda_env(name: str) -> None:
    if not shutil.which("conda") or not find_conda_env_path(name):
        return
    try:
        subprocess.run(
            ["conda", "env", "remove", "-n", name, "-y"],
            cwd=SERVER_ROOT,
            check=False,
            env=managed_python_env(),
            timeout=1200,
        )
    except Exception:
        pass


def _create_uv_environment(path: Path, python_version: str) -> Path:
    uv_path = shutil.which("uv")
    if not uv_path:
        raise RuntimeError("未找到 uv")
    existing = resolve_environment_python(path)
    if existing.exists():
        return existing
    # Never recursively delete an external directory. uv can create in
    # an empty directory or repair its own venv, and rejects unrelated data.
    if path.parent == SERVER_ROOT and path.name in ENGINE_ENV_NAMES.values() and (path / "pyvenv.cfg").is_file():
        shutil.rmtree(path, ignore_errors=True)
    subprocess.run(
        [uv_path, "venv", str(path), "--python", python_version],
        cwd=SERVER_ROOT,
        check=True,
        env=_package_manager_env(),
        timeout=1200,
    )
    python_path = resolve_environment_python(path)
    if not python_path.exists():
        raise RuntimeError(f"uv 环境没有生成 Python 可执行文件: {path}")
    return python_path


def _create_conda_environment(name: str, python_version: str) -> tuple[Path, Path]:
    conda_path = shutil.which("conda")
    if not conda_path:
        raise RuntimeError("未找到 conda")
    python_path = _resolve_named_conda_python(name)
    if python_path is not None:
        return resolve_environment_root(python_path), python_path
    subprocess.run(
        [
            conda_path,
            "create",
            "-n",
            name,
            f"python={python_version}",
            "pip",
            "-y",
        ],
        cwd=SERVER_ROOT,
        check=True,
        env=managed_python_env(),
        timeout=1200,
    )
    python_path = _resolve_named_conda_python(name)
    if python_path is None or not python_path.exists():
        raise RuntimeError(
            f"conda 环境 {name} 创建后仍找不到 Python 可执行文件。"
            "请在终端执行 `conda activate " + name + "` 后运行 `where python`（Windows）"
            "或 `which python` 确认环境是否可用。"
        )
    return resolve_environment_root(python_path), python_path


def _cleanup_legacy_sidecar_environments(engine: str, env_tool: str) -> None:
    # Wenyi has never used staging/backup environments. Do not remove user data
    # that happens to use those names.
    if engine == "wenyi":
        return
    env_name = ENGINE_ENV_NAMES[engine]
    if env_tool == "uv":
        shutil.rmtree(SERVER_ROOT / f"{env_name}.staging", ignore_errors=True)
        shutil.rmtree(SERVER_ROOT / f"{env_name}.backup", ignore_errors=True)
        return
    _remove_conda_env(f"{env_name}-staging")
    _remove_conda_env(f"{env_name}-backup")


def _ensure_canonical_environment(
    engine: str,
    env_tool: str,
    python_version: str,
) -> tuple[Path, Path]:
    env_name = ENGINE_ENV_NAMES[engine]
    if env_tool == "uv":
        env_dir = _uv_install_path(engine)
        if env_dir != SERVER_ROOT / env_name:
            print(console_text(
                f"Windows 安装路径较长，将使用短路径翻译环境：{env_dir}",
                f"Long Windows path. Using a shorter engine environment path: {env_dir}",
            ))
            env_dir.parent.mkdir(parents=True, exist_ok=True)
        python_path = _create_uv_environment(env_dir, python_version)
        return env_dir, python_path
    return _create_conda_environment(env_name, python_version)


def _run_installer(command, timeout):
    """Relay installer output through the task's normal Server log tee."""
    read_fd, write_fd = os.pipe()

    def relay():
        with os.fdopen(read_fd, encoding="utf-8", errors="replace") as lines:
            for line in lines:
                print(redact_secrets(line.rstrip("\r\n")), flush=True)

    reader = threading.Thread(target=contextvars.copy_context().run, args=(relay,), daemon=True)
    with os.fdopen(write_fd, "wb") as output:
        reader.start()
        try:
            env = _package_manager_env()
            env["PYTHONIOENCODING"] = "utf-8"
            subprocess.run(command, cwd=SERVER_ROOT, check=True, env=env, timeout=timeout,
                           stdout=output, stderr=subprocess.STDOUT)
        finally:
            output.close()
            reader.join(timeout=3)


def _run_install(
    env_tool: str,
    python_path: Path,
    requirements: list[str],
    sources: list[str],
    *,
    reinstall: bool = False,
    upgrade: bool = False,
) -> bool:
    from utils.dependency_compat import install_phases

    for position, index_url in enumerate(sources, start=1):
        print(redact_secrets(f"\n📦 使用下载源: {index_url}"))
        try:
            phases = install_phases(requirements)
            if len(phases) > 1:
                print("正在安装 pdf2zh-next 2.10.2 / BabelDOC 0.8.2 兼容组合（分两步安装依赖）。")
            for phase_index, phase in enumerate(phases):
                command = _build_install_command(
                    env_tool, python_path, phase, index_url,
                    # Shared dependencies were already refreshed in the first phase.
                    reinstall=reinstall and phase_index == 0, upgrade=upgrade,
                )
                if command is None:
                    return False
                _run_installer(command, timeout=1200)
            if len(phases) > 1:
                _run_installer(
                    [str(python_path), "-I", "-X", "utf8",
                     str(SERVER_ROOT / "utils" / "dependency_compat.py"), "check"],
                    timeout=90,
                )
            return True
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            print(redact_secrets(f"❌ 安装失败: {exc}"))
            if position < len(sources):
                print("↪ 自动切换到下一已验证下载源。")
    return False


def repair_uv_pymupdf(python_path: Path, config_path, preferred_index: str | None) -> bool | None:
    """Repair only a broken baseline wheel. None leaves other faults to normal repair."""
    engine = "pdf2zh_next"
    if (_uv_install_path(engine) != SERVER_ROOT / ENGINE_ENV_NAMES[engine]
            and resolve_environment_root(python_path) == SERVER_ROOT / ENGINE_ENV_NAMES[engine]):
        return None  # Full repair in the short path, never patch the long copy.
    healthy, reason = managed_runtime_health(engine, python_path)
    if healthy or not any(marker in reason.lower() for marker in (
        "pymupdf 没有可验证的文件路径", "cannot import name 'document' from 'pymupdf'",
        "no module named 'pymupdf'",
    )):
        return None
    version = PDF2ZH_NEXT_BASELINE["PyMuPDF"]
    pin = f"PyMuPDF=={version}"
    _, requirements = load_requirements(engine, "uv", config_path)
    if pin not in requirements or not (python_path.parent.parent / "pyvenv.cfg").is_file():
        return None
    # Do not switch versions or replace a custom installation during a health check.
    installed = read_versions(python_path, engine).get("PyMuPDF")
    if installed != version:
        return None
    print(f"🔧 {reason} — 仅重新安装 {pin}，保留当前 BabelDOC 版本。")
    results = probe_indexes("pymupdf", preferred_index=preferred_index)
    for source in usable_indexes(results):
        command = _build_install_command("uv", python_path, [pin], source.url, reinstall=True)
        if not command:
            return False
        command.extend(["--no-deps", "--no-cache"])
        try:
            _run_installer(command, timeout=300)
            return True  # Caller rechecks all requirements before caching this environment.
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            print("PyMuPDF 安装失败，将尝试其他可用源。")
    return False


def managed_runtime_health(
    engine: str,
    python_path: Path,
) -> tuple[bool, str]:
    """Verify PDF2zh Next native dependencies resolve inside its managed runtime.

    Metadata-only checks miss damaged binary wheels. In particular, Pydantic 2
    can leave importable Python wrappers while ``_pydantic_core`` is absent or
    is accidentally resolved from a global Python installation. Avoid the
    heavyweight pdf2zh_next CLI startup and import only its small critical
    native dependency chain. Also check BabelDOC's legacy BitStream API, which
    bitstring 5.x removed despite BabelDOC's open-ended dependency metadata.
    """
    if engine == "pdf2zh":
        # Probe only the exact legacy SDK import; no model/assets startup.
        check = (
            "import json; "
            "out={'ok': True, 'reason': 'ok'}; "
            "\ntry:\n"
            "    from tencentcloud.tmt.v20180321.models import TextTranslateRequest, TextTranslateResponse\n"
            "except Exception as exc:\n"
            "    out={'ok': False, 'reason': type(exc).__name__ + ': ' + str(exc)}\n"
            "print(json.dumps(out, ensure_ascii=False))"
        )
        try:
            result = subprocess.run(
                [str(python_path), "-I", "-X", "utf8", "-c", check],
                cwd=SERVER_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=managed_python_env(),
                timeout=30,
            )
            if result.returncode != 0:
                return False, (result.stderr or result.stdout or "unknown").strip()
            payload = json.loads((result.stdout or "").strip() or "{}")
            return bool(payload.get("ok")), str(payload.get("reason") or "unknown")
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"
    if engine != "pdf2zh_next":
        return True, "ok"

    modules = ["pydantic", "pydantic_core", "pydantic_core._pydantic_core", "bitstring", "pymupdf"]
    # Check nested SDK imports. Full engine startup also opens caches and must
    # stay separate: a locked cache must never trigger a package reinstall.
    modules.append("openai")
    code = (
        "import importlib, json, os, sys; "
        "root=os.path.normcase(os.path.realpath(sys.prefix)); "
        f"names={modules!r}; "
        "out={'ok': True, 'reason': 'ok', 'root': root}; "
        "\ntry:\n"
        "    for name in names:\n"
        "        module=importlib.import_module(name)\n"
        "        origin=getattr(module, '__file__', None)\n"
        "        if not origin:\n"
        "            raise RuntimeError(name + ' 没有可验证的文件路径')\n"
        "        origin=os.path.normcase(os.path.realpath(origin))\n"
        "        try:\n"
        "            inside=os.path.commonpath((root, origin)) == root\n"
        "        except ValueError:\n"
        "            inside=False\n"
        "        if not inside:\n"
        "            raise RuntimeError(name + ' 来自托管环境之外: ' + origin)\n"
        "    from bitstring import BitStream\n"
        "    BitStream()\n"
        # A partial wheel can be importable as an empty namespace package.
        "    from pymupdf import Document\n"
        "    with Document() as doc: pass\n"
        "except Exception as exc:\n"
        "    out={'ok': False, 'reason': type(exc).__name__ + ': ' + str(exc), 'root': root}\n"
        "print(json.dumps(out, ensure_ascii=False))"
    )
    try:
        result = subprocess.run(
            [str(python_path), "-I", "-X", "utf8", "-c", code],
            cwd=SERVER_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=managed_python_env(),
            timeout=30,
        )
        if result.returncode != 0:
            reason = (result.stderr or result.stdout or "unknown error").strip()
            return False, reason
        payload = json.loads((result.stdout or "").strip() or "{}")
        return bool(payload.get("ok")), str(payload.get("reason") or "unknown error")
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def validate_environment(
    engine: str,
    python_path: Path,
    requirements: list[str],
    *,
    require_deepseek_thinking: bool = False,
) -> bool:
    try:
        code = (
            "from packaging.requirements import Requirement; "
            "from importlib.metadata import version; "
            f"reqs={requirements!r}; "
            "\nfor raw in reqs:\n"
            "    req=Requirement(raw)\n"
            "    installed=version(req.name)\n"
            "    assert not req.specifier or req.specifier.contains(installed), (raw, installed)\n"
        )
        result = subprocess.run(
            [str(python_path), "-I", "-X", "utf8", "-c", code],
            cwd=SERVER_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=managed_python_env(),
            timeout=90,
        )
        if result.returncode != 0:
            print("❌ 环境依赖完整性检查失败:", (result.stderr or result.stdout or "子进程未返回诊断输出").strip())
            return False
        if engine == "wenyi":
            # The package manager owns dependency resolution; runtime errors belong to the CLI/bridge.
            return True
        healthy, reason = managed_runtime_health(engine, python_path)
        if not healthy:
            print(f"❌ {engine} 关键运行时依赖检查失败: {reason}")
            return False
        module = "pdf2zh_next" if engine == "pdf2zh_next" else "pdf2zh"
        env_dir = resolve_environment_root(python_path)
        suffix = ".exe" if platform.system() == "Windows" else ""
        cli_name = module + suffix
        executable = next(
            (
                candidate
                for candidate in (
                    _bin_dir(env_dir) / cli_name,
                    env_dir / cli_name,
                )
                if candidate.exists()
            ),
            None,
        )
        if executable is None:
            print(f"❌ {module} CLI 入口不存在: {_bin_dir(env_dir) / cli_name}")
            return False

        # Do not launch the heavyweight pdf2zh_next CLI help path here. Upstream imports
        # BabelDOC/high-level modules before CLI parsing, so --help can be a
        # heavyweight operation and is not a reliable installation probe.
        if require_deepseek_thinking and engine == "pdf2zh_next":
            if not runtime_supports_deepseek_thinking(
                python_path,
                env=managed_python_env(),
                isolated=True,
            ):
                print("❌ pdf2zh_next 缺少 DeepSeek V4 thinking capability")
                return False
        return True
    except Exception as exc:
        print(f"❌ 环境验证失败: {exc}")
        return False


def transactional_install_or_update(
    engine: str = "pdf2zh_next",
    *,
    env_tool: str = "auto",
    config_path: str | os.PathLike[str] | None = None,
    preferred_index: str | None = None,
    network_timeout: float = 4.0,
    require_deepseek_thinking: bool = False,
    force_reinstall: bool = False,
) -> tuple[bool, str | None, Path | None]:
    if engine not in ENGINE_ENV_NAMES:
        raise ValueError(f"Unknown engine: {engine}")
    try:
        with _installation_lock(SERVER_ROOT / "config"):
            return _install_locked(engine, env_tool, config_path, preferred_index, network_timeout,
                                   require_deepseek_thinking, force_reinstall)
    except (OSError, RuntimeError) as exc:
        print(redact_secrets(str(exc)))
        return False, None, None


def _install_locked(engine, env_tool, config_path, preferred_index, network_timeout,
                    require_deepseek_thinking, force_reinstall):
    existing = find_existing_environment(engine, env_tool)
    selected_tool = existing[0] if existing else None
    if selected_tool is None:
        candidates = [env_tool] if env_tool in {"uv", "conda"} else ["uv", "conda"]
        selected_tool = next((tool for tool in candidates if shutil.which(tool)), None)
    if selected_tool is None:
        print("❌ 未找到可用的 uv 或 conda，无法创建翻译环境。")
        return False, None, None
    python_version, requirements = load_requirements(engine, selected_tool, config_path)
    if not requirements:
        print(f"❌ {engine} 没有声明安装依赖。")
        return False, selected_tool, existing[1] if existing else None
    try:
        target = _uv_install_path(engine) if selected_tool == "uv" else None
        short_install = target is not None and target != SERVER_ROOT / ENGINE_ENV_NAMES[engine]
        staged = None
        if (target and engine == "pdf2zh_next" and existing
                and existing[1] in (target, _alternate(target))
                and (existing[1] / "pyvenv.cfg").is_file()):
            # Never rename a venv: launchers contain absolute interpreter paths.
            staged = _alternate(target) if existing[1] == target else target
        if short_install and not staged and existing and existing[1] != target:
            # Keep the original untouched until the short installation passes
            # all checks. A previously failed short install can be resumed.
            existing = None
        if short_install and not existing:
            force_reinstall = resolve_environment_python(target).exists()
        if not short_install:
            _cleanup_legacy_sidecar_environments(engine, selected_tool)
        if staged:
            print(console_text(f"保留现有环境，在独立目录验证更新：{staged}",
                               f"Keeping the current engine while validating the update in {staged}"))
            env_dir = staged
            if staged.exists() and not (staged / "pyvenv.cfg").is_file() and any(staged.iterdir()):
                raise RuntimeError(f"Cannot use occupied directory: {staged}")
            reuse_slot = resolve_environment_python(staged).exists()
            python_path = _create_uv_environment(staged, python_version)
            # An interrupted install can leave valid metadata but missing modules.
            force_reinstall = reuse_slot and not managed_runtime_health(engine, python_path)[0]
        elif existing:
            env_dir, python_path = existing[1], existing[2]
            print(f"   使用已有 {selected_tool} 环境: {env_dir}")
            print(f"   Python: {python_path}")
        else:
            print(f"   正在创建 {selected_tool} 环境: {ENGINE_ENV_NAMES[engine]}")
            env_dir, python_path = _ensure_canonical_environment(
                engine, selected_tool, python_version
            )
            print(f"   Python: {python_path}")
        if not python_path.exists():
            print(f"❌ 找不到 Python 可执行文件: {python_path}")
            return False, selected_tool, env_dir
        if existing and not staged and not force_reinstall and engine != "wenyi":
            healthy, reason = managed_runtime_health(engine, python_path)
            if not healthy:
                force_reinstall = True
                print(f"🔧 检测到 {engine} 关键依赖损坏，将重新安装完整依赖: {reason}")
        before_versions = None
        try:
            before_versions = read_versions(existing[2] if existing else python_path, engine)
        except Exception:
            pass
        sources = choose_install_sources(
            engine,
            selected_tool,
            python_path,
            requirements,
            preferred_index=preferred_index,
            network_timeout=network_timeout,
        )
        if not sources:
            print("❌ 没有可用的下载源，请检查网络或镜像设置。")
            return False, selected_tool, env_dir
        if not _run_install(
            selected_tool,
            python_path,
            requirements,
            sources,
            reinstall=force_reinstall,
            upgrade=(engine == "wenyi"),
        ):
            return False, selected_tool, env_dir
        if not validate_environment(
            engine,
            python_path,
            requirements,
            require_deepseek_thinking=require_deepseek_thinking,
        ):
            return False, selected_tool, env_dir
        after_versions = read_versions(python_path, engine)
        if short_install:
            (env_dir / ".pdf2zh-ready").touch()
        if staged:
            marker = target.parent / (target.name + ".use-alt")
            if staged == target:
                marker.unlink(missing_ok=True)
            else:
                marker.touch()
        print("\n✅ 翻译环境已更新。")
        if before_versions:
            print("   更新前:", format_versions(before_versions))
        print("   当前:", format_versions(after_versions))
        return True, selected_tool, env_dir
    except Exception as exc:
        print(f"\n⚠️ 翻译环境安装/更新失败: {exc}")
        restored = find_existing_environment(engine, selected_tool)
        if restored:
            print("   仍将尝试使用当前翻译环境。如果翻译异常，请重新运行 python update_packages.py。")
        else:
            print("   当前没有可用翻译环境；可以稍后重新尝试。")
        return False, selected_tool, restored[1] if restored else None


def server_version_from_source() -> str:
    try:
        text = (SERVER_ROOT / "server.py").read_text(encoding="utf-8")
        match = re.search(
            r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE
        )
        return match.group(1) if match else "unknown"
    except Exception:
        return "unknown"


def package_update_state_path() -> Path:
    return SERVER_ROOT / "config" / "package_update_state.json"


def read_package_update_state() -> dict:
    try:
        with package_update_state_path().open("r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def write_package_update_state(server_version: str, status: str) -> None:
    path = package_update_state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".json.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(
            {
                "server_version": server_version,
                "baseline": PDF2ZH_NEXT_BASELINE,
                "status": status,
            },
            handle,
            ensure_ascii=False,
            indent=2,
        )
    os.replace(temp, path)


def _server_cli_bool(name: str, default: bool = False) -> bool:
    flag = "--" + name
    args = sys.argv[1:]
    for index, value in enumerate(args):
        if value == flag and index + 1 < len(args):
            return str(args[index + 1]).strip().lower() in {"1", "true", "yes", "y"}
        prefix = flag + "="
        if value.startswith(prefix):
            return value[len(prefix):].strip().lower() in {"1", "true", "yes", "y"}
    return default


def maybe_prompt_existing_user_update(
    *,
    env_tool: str = "auto",
    config_path: str | os.PathLike[str] | None = None,
    preferred_index: str | None = None,
) -> None:
    if not can_prompt_for_update() or _server_cli_bool("enable_winexe"):
        return
    existing = find_existing_environment("pdf2zh_next", env_tool)
    if not existing:
        return
    server_version = server_version_from_source()
    state = read_package_update_state()
    if (
        state.get("server_version") == server_version
        and state.get("baseline") == PDF2ZH_NEXT_BASELINE
        and state.get("status") in {
            "success",
            "declined",
            "failed",
            "skipped",
        }
    ):
        return
    try:
        versions = read_versions(existing[2], "pdf2zh_next")
        current = versions.get("pdf2zh-next") or "unknown"
    except Exception:
        versions = {}
        current = "unknown"
    if pdf2zh_next_matches_baseline(versions):
        write_package_update_state(server_version, "skipped")
        print(
            console_text(
                f"✅ 当前翻译环境已匹配测试基线：{format_versions(PDF2ZH_NEXT_BASELINE)}，跳过更新。",
                f"✅ The installed versions already match the tested configuration: {format_versions(PDF2ZH_NEXT_BASELINE)}. Skipping the update.",
            )
        )
        return
    has_thinking = runtime_supports_deepseek_thinking(
        existing[2],
        env=managed_python_env(),
        isolated=True,
    )
    print("\n" + "─" * 60)
    print(console_text("🔄 检测到已有 Python 翻译环境", "🔄 Found an existing Python translation environment"))
    print(console_text(f"当前 pdf2zh_next: {current}", f"Installed pdf2zh_next: {current}"))
    print(console_text(
        f"当前依赖: {format_versions(versions) or '未知'}",
        f"Installed dependencies: {format_versions(versions) or 'unknown'}",
    ))
    print(console_text(
        f"推荐测试基线: {format_versions(PDF2ZH_NEXT_BASELINE)}",
        f"Tested versions: {format_versions(PDF2ZH_NEXT_BASELINE)}",
    ))
    print(console_text(
        "默认配置会安装上述固定版本；已有的更高版本也可能被调整到测试基线。",
        "The default update installs these exact versions. Newer packages may be downgraded.",
    ))
    if has_thinking:
        print(console_text(
            "当前环境已支持 DeepSeek V4 思考控制；仍可检查其他兼容依赖更新。",
            "DeepSeek V4 thinking controls are already available. Other dependencies may need updates.",
        ))
    else:
        print(console_text(
            f"Zotero PDF2zh v{server_version} 的 DeepSeek V4 思考控制需要新版运行时。",
            f"Zotero PDF2zh v{server_version} needs a newer runtime for DeepSeek V4 thinking controls.",
        ))
    if existing[0] == "uv":
        print(console_text(
            "托管 uv 环境会在备用目录验证新版，请预留磁盘空间，验证成功后切换。",
            "Managed uv updates verify a separate copy before switching. Allow extra disk space.",
        ))
    else:
        print(console_text(
            "Conda 将在现有环境中更新依赖，无法自动回滚这些包。",
            "Conda updates dependencies in place without automatic package rollback.",
        ))
    print(console_text("\n[Y] 检查并更新（推荐）", "\n[Y] Check and update (recommended)"))
    print(console_text("[N] 暂不更新", "[N] Skip this update"))
    try:
        answer = input(console_text("\n选择 [Y/n]: ", "\nChoose [Y/n] ")).strip().lower()
    except (EOFError, KeyboardInterrupt):
        answer = "n"
    if answer in {"", "y", "yes"}:
        success, _, _ = transactional_install_or_update(
            "pdf2zh_next",
            env_tool=existing[0],
            config_path=config_path,
            preferred_index=preferred_index,
            require_deepseek_thinking=True,
        )
        write_package_update_state(server_version, "success" if success else "failed")
        if not success:
            print(console_text(
                "⚠️ 本次更新未完成。本版本不会再次自动询问，可稍后运行 python update_packages.py 重试。",
                "⚠️ Update incomplete. This version will not ask again. Run python update_packages.py to retry.",
            ))
    else:
        write_package_update_state(server_version, "declined")
        print(console_text(
            "👌 已保留当前翻译环境；本 Server 版本不会再次询问。",
            "👌 Kept the current environment. This server version will not ask again.",
        ))
