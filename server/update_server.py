"""Apply the new distribution to a stopped installation without using its updater."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

import toml

from utils.auto_update import _parse_version, _server_version_from_file
from utils.config_migration import migrate_config_file
from utils.environment_lifecycle import _installation_lock
from utils.logging_setup import console_text as tr
from utils.port_discovery import AUTO_PORT_POOL, default_port_discovery_path

MANIFEST = "upgrade-files.json"
PENDING = ".pdf2zh-upgrade.json"
CONFIGS = ("config/config.json", "config/config.toml", "config/venv.json")
LAUNCHERS = {"Start-Server.command", "Start-Server-macOS.command", "Start-Server.desktop",
             "Start-Server-Linux.desktop", "Update-Server.command"}
OMNI_FILES = {"omni_local.py", "omni_local.html", "Prepare-Omni-Paper-Windows.cmd",
              "Prepare-Omni-Paper-Linux.sh", "Prepare-Omni-Paper-macOS.command"} | {
    "omni_paper/" + name for name in (
        "__init__.py", "layout.py", "markdown_translator.py", "network.py",
        "paper_markdown.py", "paper_native.py", "paper_source.py", "pipeline.py",
        "repair.py", "runtime.py", "storage.py", "tex_setup.py", "Dockerfile", "VENDOR.json",
        "Sans.ttf.xz", "Serif.ttf.xz", "Sans-OFL.txt", "Serif-OFL.txt")
}
EXECUTABLES = LAUNCHERS | {"Prepare-Omni-Paper-Linux.sh", "Prepare-Omni-Paper-macOS.command"}
ROOT_FILES = OMNI_FILES | LAUNCHERS | {"server.py", "requirements.txt", "Start-Server.cmd", "Start-Server-Windows.cmd",
                          "Update-Server.cmd", "update_server.py", "manage_packages.py", "update_packages.py",
                          "bo.mp3", "favicon.svg", "index.html", "notice.json", MANIFEST}


def _digest(path):
    with path.open("rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _safe(root, name, active=False):
    if not (name in ROOT_FILES or (active and name in CONFIGS)
            or name in {n + ".example" for n in CONFIGS}
            or re.fullmatch(r"utils/[A-Za-z_0-9]+\.py|warmup/install-with-(uv|conda)\.(sh|bat)", name)):
        raise ValueError(f"Unexpected file in update: {name}")
    path = root / name
    for part in (path.parent, path):
        if part.is_symlink() or getattr(part, "is_junction", lambda: False)():
            raise ValueError(f"Linked update path: {part}")
    if path.exists() and not path.is_file():
        raise ValueError(f"Expected a regular file: {path}")
    return path


OMNI_TABLE = "utils/omni_resources.py"


def _resources(root, manifest):
    # Parse data only. Never import modules from an incoming distribution.
    path = _safe(root, OMNI_TABLE)
    if not path.is_file() or path.stat().st_size > 24 * 1024**2 or _digest(path) != manifest[OMNI_TABLE]:
        raise ValueError("OmniPaper resource integrity check failed")
    data = json.loads(path.read_text(encoding="utf-8").removeprefix("FILES = "))
    if not isinstance(data, dict) or data.keys() != OMNI_FILES or not all(isinstance(v, str) for v in data.values()):
        raise ValueError("Invalid OmniPaper resources")
    return {name: (base64.b64decode(value[7:], validate=True)
                   if name.endswith(".ttf.xz") and value.startswith("base64:") else value.encode("utf-8"))
            for name, value in data.items()}


def prepare_legacy_omni(root):
    """Finish an older updater's first installation. Never replace existing files."""
    root = Path(root)
    table = _safe(root, OMNI_TABLE)
    if not table.is_file():
        return
    manifest = json.loads(_safe(root, MANIFEST).read_text(encoding="utf-8"))
    if OMNI_TABLE not in manifest:
        return
    resources = _resources(root, manifest)
    missing = {}
    for name, data in resources.items():
        dest = _safe(root, name)
        if dest.exists():
            if dest.read_bytes() != data:
                raise ValueError(f"OmniPaper file differs from installation: {name}")
        else:
            missing[name] = data
    if not missing:
        return
    with tempfile.TemporaryDirectory(
        dir=root, prefix=".omni-stage-", ignore_cleanup_errors=True
    ) as tmp:
        for name, data in missing.items():
            path = Path(tmp) / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
            if os.name != "nt" and name in EXECUTABLES:
                path.chmod(0o755)
        for name in missing:
            dest = _safe(root, name)
            dest.parent.mkdir(exist_ok=True)
            # A concurrent startup or a user-created file must win the race.
            try:
                os.link(Path(tmp) / name, dest)
            except FileExistsError:
                if dest.read_bytes() != missing[name]:
                    raise
            except OSError:
                # Portable exFAT/FAT32 or shared-folder mounts lack hardlinks;
                # fall back to exclusive atomic creation without overwriting.
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
                mode = 0o755 if name in EXECUTABLES else 0o644
                try:
                    fd = os.open(dest, flags, mode)
                except FileExistsError:
                    if dest.read_bytes() != missing[name]:
                        raise
                else:
                    try:
                        with os.fdopen(fd, "wb") as handle:
                            handle.write(missing[name])
                        if os.name != "nt" and name in EXECUTABLES:
                            dest.chmod(0o755)
                    except BaseException:
                        dest.unlink(missing_ok=True)
                        raise


def _load_files(source):
    manifest = _safe(source, MANIFEST)
    if not manifest.is_file():
        raise ValueError(tr("更新包缺少文件校验清单，已停止安装。", "The update package has no integrity manifest."))
    files = json.loads(manifest.read_text(encoding="utf-8"))
    required = {"server.py", "requirements.txt", "utils/auto_update.py", "utils/free_routes.py",
                "Start-Server-Windows.cmd", "update_server.py", "Update-Server.cmd"} | LAUNCHERS
    # A stale module in the old installation must not hide an incomplete download.
    # Older packages predate Hy-MT3 and can still be used for offline migration.
    if isinstance(files, dict) and "server.py" in files:
        version = _parse_version(_server_version_from_file(_safe(source, "server.py")))
        if OMNI_TABLE in files:
            # The original updater validates the table hash. Newer updaters also
            # check all loose files and install them within the rollback journal.
            for name, data in _resources(source, files).items():
                files[name] = hashlib.sha256(data).hexdigest()
        if OMNI_FILES.intersection(files) or (version and version.release >= (4, 4, 0)):
            required.update(OMNI_FILES)
        hy_modules = {"utils/hymt_runtime.py", "utils/hymt_queue.py", "utils/hymt_translator.py"}
        if (version and version.release >= (4, 3, 4)) or hy_modules.intersection(files):
            required.update(hy_modules)
    required.update(n + ".example" for n in CONFIGS)
    if not isinstance(files, dict) or required - files.keys() or MANIFEST in files:
        raise ValueError(tr("新版 Server 文件清单不完整，请重新解压。", "Incomplete manifest. Extract the new package again."))
    for name, expected in files.items():
        path = _safe(source, name)
        if not path.is_file() or _digest(path) != expected:
            raise ValueError(tr(f"更新包中的文件缺失或校验失败：{name}", f"File integrity check failed: {name}"))
    return {**files, MANIFEST: _digest(manifest)}


# Only redirect unmodified distribution scripts. Old desktop shortcuts target
# this filename directly and otherwise keep running in notify-only mode.
LEGACY_CMD = "Start-Server.cmd"
REDIRECT = b'@echo off\r\n"%~dp0Start-Server-Windows.cmd" %*\r\n'
LEGACY_DIGESTS = {
    "21a34f2999e23ff71b9223b904cb3c5b84065d2148816859689043c2a227b1e2",
    "af266eb16449a4afa28b1feaf03ca9b7c50d68b5df9918c6615a21667acbf249",
    "a3b5e5d42000d450edd441499ca50f71220630b8b6a83f66aee67c49071d29c4",
    "310ccd366f2a3273c892ac233a50a716030745fdd6f9b44dd83ce2844b0bb245",
}


def _stage_legacy_redirect(root, staged, files):
    legacy = _safe(root, LEGACY_CMD)
    if legacy.is_file() and legacy.stat().st_size < 65536:
        digest = hashlib.sha256(legacy.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        if digest in LEGACY_DIGESTS:
            (staged / LEGACY_CMD).write_bytes(REDIRECT)
            files[LEGACY_CMD] = _digest(staged / LEGACY_CMD)


def restore_launcher_permissions(root):
    if os.name == "nt":
        # Keep existing Windows shortcuts valid without a second visible launcher.
        legacy = Path(root) / LEGACY_CMD
        if (legacy.is_file() and not legacy.is_symlink() and legacy.stat().st_size == len(REDIRECT)
                and legacy.read_bytes() == REDIRECT and not legacy.stat().st_file_attributes & 2):
            import ctypes
            if not ctypes.windll.kernel32.SetFileAttributesW(str(legacy), legacy.stat().st_file_attributes | 2):
                raise ctypes.WinError()
        return
    for name in EXECUTABLES:
        path = Path(root) / name
        if path.is_file() and not path.is_symlink() and not path.stat().st_mode & 0o100:
            path.chmod(path.stat().st_mode | 0o100)


def _check_stopped(root, extra_port=None):
    from server import local_server_version
    ports = set(AUTO_PORT_POOL)
    if extra_port:
        ports.add(int(extra_port))
    port_file = root / "launcher-port.txt"
    if port_file.exists():
        ports.add(int(port_file.read_text(encoding="utf-8-sig").strip()))
    try:
        ports.add(int(json.loads(default_port_discovery_path().read_text(encoding="utf-8"))["port"]))
    except (OSError, KeyError, ValueError, TypeError):
        pass
    for port in sorted(ports):
        observed = {}
        if 0 < port <= 65535 and local_server_version(port, observed):
            # Multiple extractions can run independently. Only skip a known different copy.
            folder = Path(observed.get(port, ""))
            if folder.is_absolute() and folder.name == "translated" and folder.resolve() != (root / "translated").resolve():
                continue
            raise RuntimeError(tr(f"检测到端口 {port} 上的 PDF2zh。请等待任务结束，关闭 Server 后再更新。",
                                  f"PDF2zh is running on port {port}. Finish jobs and stop the Server first."))


def _verify_health(root, version):
    # Load the installed code in a fresh process. Do not start the listener,
    # publish a discovery file, install engines or submit a translation.
    code = """
import os, sys
sys.path.insert(0, os.getcwd())
from types import SimpleNamespace
import server
from packaging.version import Version
if Version(sys.argv[1]).release >= (4, 3, 4):
    # Also exercise the normally lazy adapter. Do not download or start a model.
    from utils.hymt_translator import LANGUAGES, prompt
    if "zh-cn" not in LANGUAGES or not prompt("test", "zh-CN", []):
        raise RuntimeError("Hy-MT3 adapter not ready")
app = server.PDFTranslator(SimpleNamespace(enable_venv=False)).app
r = app.test_client().get('/health')
if r.status_code != 200 or r.json.get('status') != 'ok' or r.json.get('version') != sys.argv[1]:
    raise RuntimeError('Server /health failed')
"""
    result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", code, version],
                            cwd=root, capture_output=True, timeout=60)
    if result.returncode:
        reason = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError("Server /health: " + (reason[-1] if reason else str(result.returncode)))


def _rollback(root):
    journal = root / PENDING
    record = json.loads(journal.read_text(encoding="utf-8"))
    folder = record["backup"]
    if not re.fullmatch(r"\.p2-backup-[a-z0-9_]+", folder):
        raise ValueError("Invalid backup directory")
    backup = root / folder
    if backup.is_symlink() or getattr(backup, "is_junction", lambda: False)():
        raise ValueError("Linked backup directory")
    for name, before, after, mode in reversed(record["changes"]):
        dest = _safe(root, name, active=True)
        actual = _digest(dest) if dest.exists() else None
        if actual != before:
            if actual not in (None, after):
                raise RuntimeError(f"File modified since update: {name}")
            if before is None:
                dest.unlink(missing_ok=True)
            else:
                saved = _safe(backup, name, active=True)
                if _digest(saved) != before:
                    raise RuntimeError(f"Backup failed verification: {name}")
                os.replace(saved, dest)
        if before is not None:
            if os.name != "nt":
                dest.chmod(mode)
            if _digest(dest) != before:
                raise RuntimeError(f"Restoration failed: {name}")
    journal.unlink()
    # A previous process can have left settings backups. Remove only verified
    # copies from the recorded transaction, never an arbitrary directory.
    for name, before, _, _ in record["changes"]:
        saved = _safe(backup, name, active=True)
        if before and saved.exists() and _digest(saved) == before:
            saved.unlink()
    # Hard exits may leave empty backup directories. Never remove other files.
    for path in sorted({(backup / name).parent for name, *_ in record["changes"]} | {backup},
                       key=lambda entry: len(entry.parts), reverse=True):
        try:
            path.rmdir()
        except OSError:
            pass
    print(tr("已验证回滚，旧文件已恢复。", "Rollback verified. Previous files restored."))


def _prepare_config(root, staged, files):
    for name in CONFIGS:
        original = _safe(root, name, active=True)
        copy = staged / name
        if original.exists():
            shutil.copy2(original, copy)
            try:
                obj = toml.load(copy) if name.endswith(".toml") else json.loads(copy.read_text(encoding="utf-8"))
                if not isinstance(obj, dict):
                    raise ValueError
            except (ValueError, TypeError) as exc:
                raise ValueError(tr(f"旧配置 {name} 解析失败，已保留原文件。请修正格式后重试。",
                                    f"Cannot parse {name}. Original settings retained. Fix the format and retry.")) from exc
        migrate_config_file(copy)
        if copy.with_name(copy.name + ".invalid.bak").exists():
            raise ValueError(f"Cannot migrate settings: {name}")
        files[name] = _digest(copy)


def _install(source, root, files, version, start_port=None):
    total = 0
    for name in files:
        total += (source / name).stat().st_size
        old = _safe(root, name)
        if old.exists():
            total += old.stat().st_size
    for name in CONFIGS:
        path = _safe(root, name, active=True)
        if path.exists():
            total += 3 * path.stat().st_size
    free = shutil.disk_usage(root).free
    if free < total * 2 + 4 * 1024**2:
        raise OSError(tr("磁盘空间不足，未替换文件。", "Insufficient disk space. No files replaced."))

    journal = root / PENDING
    with tempfile.TemporaryDirectory(dir=root, prefix=".p2-stage-", ignore_cleanup_errors=True) as temp:
        staged = Path(temp)
        for name in files:
            path = staged / name
            path.parent.mkdir(exist_ok=True, parents=True)
            shutil.copy2(source / name, path)
            if os.name != "nt" and name in EXECUTABLES:
                path.chmod(0o755)
        _stage_legacy_redirect(root, staged, files)
        _prepare_config(root, staged, files)
        backup = Path(tempfile.mkdtemp(dir=root, prefix=".p2-backup-"))
        try:
            changes = []
            for name, after in files.items():
                path = _safe(root, name, active=True)
                if _digest(staged / name) != after:
                    raise ValueError(f"Staging failed: {name}")
                before = _digest(path) if path.exists() else None
                mode = path.stat().st_mode & 0o777 if before else None
                if before == after and (os.name == "nt" or name not in EXECUTABLES or mode & 0o100):
                    continue
                if before:
                    saved = backup / name
                    saved.parent.mkdir(exist_ok=True, parents=True)
                    shutil.copy2(path, saved)
                    if _digest(saved) != before:
                        raise OSError(f"Backup failed: {name}")
                changes.append((name, before, after, mode))
            # Install recovery code before the main entry point. Changing the
            # entry point last narrows the interruption window for legacy users.
            changes.sort(key=lambda change: change[0] == "server.py")
            _check_stopped(root, start_port)
            plan = staged / PENDING
            plan.write_text(json.dumps(dict(backup=backup.name, changes=changes)), encoding="utf-8")
            os.replace(plan, journal)
            trial = None
            try:
                for name, before, after, mode in changes:
                    dest = root / name
                    dest.parent.mkdir(exist_ok=True, parents=True)
                    if (_digest(dest) if dest.exists() else None) != before:
                        raise RuntimeError(f"File changed during update: {name}")
                    os.replace(staged / name, dest)
                for name, expected in files.items():
                    if _digest(root / name) != expected:
                        raise RuntimeError(f"Update verification failed: {name}")
                _verify_health(root, version)
                if start_port is not None:
                    trial = _start_trial(root, version, start_port, backup.name)
                journal.unlink()
                return trial
            except BaseException:
                if trial is not None:
                    _stop_trial(trial)
                if journal.exists():
                    _rollback(root)
                raise
        finally:
            if not journal.exists():
                shutil.rmtree(backup, ignore_errors=True)
            else:
                print(tr("恢复未完成，请保留备份并重新启动 Server：", "Recovery incomplete. Keep the backup and restart the Server: "), backup)


def apply_package(source, target, *, start_port=None, expected_previous=None):
    source, root = Path(source).resolve(), Path(target).expanduser().resolve()
    if (root / "server/server.py").is_file() and not (root / "server.py").exists():
        root = (root / "server").resolve()
    if source == root or source in root.parents or root in source.parents:
        raise ValueError(tr("请将新版解压到旧目录之外，再选择原来的 server 文件夹。", "Extract the new package outside the old installation. Select the old server folder."))
    files = _load_files(source)
    # 4.3.3 requires the legacy entry in the download. Preserve custom shortcuts on newer updaters.
    files.pop(LEGACY_CMD, None)
    pending = root / PENDING
    if not root.is_dir() or pending.is_symlink():
        raise ValueError(f"Invalid folder: {root}")
    if not pending.exists():
        marker = _safe(root, "utils/auto_update.py")
        if not marker.is_file() or b"zotero-pdf2zh" not in marker.read_bytes() or not _safe(root, "server.py").is_file():
            raise ValueError(tr("请选择旧版 PDF2zh 的 server 文件夹。", "Select an existing PDF2zh server folder."))
    _check_stopped(root, start_port)
    _safe(root, "config/venv.json", active=True)
    for path in (root / "config/.pdf2zh-install.lock", root / "translated", root / "logs"):
        if path.is_symlink() and path.name == ".pdf2zh-install.lock":
            raise ValueError(f"Linked installation lock: {path}")
        if path.name in ("translated", "logs") and path.exists():
            if not path.is_dir() or not os.access(path, os.W_OK):
                raise OSError(tr(f"目录无法写入：{path}", f"Directory not writable: {path}"))
    with _installation_lock(root / "config"):
        if pending.exists():
            _rollback(root)
        previous = _server_version_from_file(root / "server.py")
        version = _server_version_from_file(source / "server.py")
        if not _parse_version(version) or (previous and _parse_version(previous) and _parse_version(previous) > _parse_version(version)):
            raise ValueError(f"Unsupported update: {previous} -> {version}")
        print(f"PDF2zh {previous or '?'} -> {version}   {root}")
        if expected_previous is not None and previous != expected_previous:
            raise RuntimeError(tr("旧目录的版本已变化，已取消更新。", "The installed version changed. Update canceled."))
        trial = _install(source, root, files, version, start_port)
    if trial is not None:
        return trial
    print(tr("更新完成，已验证配置和 /health。请从原目录启动 Server，并在 Zotero 中安装新版 XPI。",
             "Update verified (settings and /health). Launch the original Server folder and install the new XPI in Zotero."))


TRIAL = "ZOTERO_PDF2ZH_UPDATE_TRIAL"


def _stop_trial(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def _restart_args():
    # Restart the service, never the one-shot updater.
    return [arg for arg in sys.argv[1:] if arg not in
            ("--update-current", "--upgrade-from-package", "--upgrade-from-package=")]


def _start_trial(root, version, port, transaction):
    from server import local_server_version
    # Inherit the terminal (including Windows console handles), never pipe Rich.
    # Use a fresh interpreter so no code from the previous release stays loaded.
    command = [sys.executable, "-E", "-s", "-B", "-X", "utf8", "server.py", *_restart_args(),
               f"--port={port}", "--update-mode=off"]
    child = subprocess.Popen(command, cwd=root, env={**os.environ, TRIAL: transaction})
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if child.poll() is not None:
                raise RuntimeError(tr(f"新版 Server 启动失败（退出码 {child.returncode}）。",
                                      f"New Server failed to start (exit {child.returncode})."))
            observed = {}
            if (local_server_version(port, observed) == version
                    and Path(observed.get(port, "")).resolve() == (root / "translated").resolve()
                    and child.poll() is None):
                return child
            time.sleep(0.15)
        raise RuntimeError(tr("新版 Server 未在预期端口就绪。", "New Server did not become ready on the expected port."))
    except BaseException:
        _stop_trial(child)
        raise


def wait_for_server(child, version):
    print(tr(f"✅ Server {version} 已在原目录启动。插件由 Zotero 单独更新。请保持本窗口打开。",
             f"✅ Server {version} started in place. Zotero updates the plugin separately. Keep this window open."))
    try:
        return child.wait()
    except KeyboardInterrupt:
        # Ctrl+C is also delivered to the child via the foreground console.
        try:
            return child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _stop_trial(child)
            return 130


def recover_on_start(root):
    """Only the trial launched under the installation lock may run pre-commit."""
    root = Path(root).resolve()
    pending = root / PENDING
    token = os.environ.pop(TRIAL, None)
    if pending.is_symlink():
        raise ValueError("Linked update journal")
    if not pending.exists():
        return False
    if token and json.loads(pending.read_text(encoding="utf-8"))["backup"] == token:
        return True
    with _installation_lock(root / "config"):
        if not pending.exists():
            raise RuntimeError(tr("另一进程刚刚完成更新，请重新启动。", "Another process just finished updating. Restart the Server."))
        _check_stopped(root)
        print(tr("检测到上次更新中断，正在恢复原版本…", "Interrupted update detected. Restoring the previous version…"))
        _rollback(root)
    # Restart after rollback without asking for the same update a second time.
    raise SystemExit(subprocess.call([sys.executable, "-E", "-s", "-B", "-X", "utf8",
                                      "server.py", *_restart_args(), "--update-mode=off"], cwd=root))


def discovered_installation(probe):
    """Only consider the published loopback port when the normal pool missed it."""
    try:
        data = json.loads(default_port_discovery_path().read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        port = data.get("port")
        version = data.get("version")
        if (type(port) is not int or not 0 < port <= 65535 or port in AUTO_PORT_POOL
                or data.get("host") not in ("127.0.0.1", "localhost")
                or not isinstance(version, str) or not _parse_version(version)):
            return None
        if probe(port) == version:
            return port, version
    except (ValueError, OSError):
        pass
    return None


def offer_running_upgrade(source, output, old, version, port):
    """One-time transition for old launchers that hardcoded notify-only."""
    from utils.update_interaction import can_prompt_for_update
    source = Path(source).resolve()
    if (not can_prompt_for_update() or not (source / MANIFEST).is_file()
            or not _parse_version(old) or _parse_version(old) >= _parse_version(version)):
        return None
    # Treat the path in /health as an untrusted suggestion. Only offer a
    # matching local distribution, after explicit confirmation of the path.
    if not output or not Path(output).is_absolute() or Path(output).name != "translated":
        return None
    if any(ord(ch) < 32 for ch in output) or output.startswith(("//", "\\")):
        return None
    root = Path(output).parent.resolve()
    if (source == root or (root.parent / ".git").exists()
            or not (root / "server.py").is_file() or not (root / "config").is_dir()
            or _server_version_from_file(_safe(root, "server.py")) != old):
        return None
    print(tr(f"发现旧版 Server {old}，可更新至 {version}。请核对原安装目录：",
             f"Server {old} can be updated to {version}. Check the original installation folder:"), root)
    print(tr("请核对上面的目录。等翻译结束，关闭原来的 Server 窗口，保留本窗口。输入 Y 并回车即可更新，设置和译文会保留。",
             "Finish jobs and close the old Server window. Only press Y if you trust that folder. Settings and translations are preserved."))
    try:
        answer = input(tr("原地更新并启动？[y/N] ", "Update in place and start? [y/N] "))
    except (EOFError, KeyboardInterrupt):
        return None
    if answer.strip().lower() not in ("y", "yes"):
        return None
    _wait_for_shutdown(port)
    return apply_package(source, root, start_port=port, expected_previous=old)


def _wait_for_shutdown(port):
    # Never stop the user's old process. A slow shutdown must not require a
    # second download or another confirmation.
    from server import local_server_version
    if local_server_version(port):
        print(tr("正在等待旧 Server 退出。请在原窗口关闭旧服务，勿关闭本窗口。",
                 "Waiting for the old Server to stop. Close the old window, keep this one open."))
        deadline = time.monotonic() + 120
        while local_server_version(port):
            if time.monotonic() >= deadline:
                raise RuntimeError(tr("旧服务仍在运行，未修改文件。", "The old Server is still running. No files changed."))
            time.sleep(0.5)


def update_current(root, version, source, port, running=False):
    """Update only the installation containing the launcher, never a discovered path."""
    from utils.auto_update import check_for_updates, download_and_start
    from utils.update_interaction import source_update_requested, update_mode
    if update_mode() == "off":
        return 0
    print(tr(f"正在检查 PDF2zh Server {version} 是否有新版本…",
             f"Checking for updates to PDF2zh Server {version}…"))
    info = check_for_updates(version, source)
    if not info:
        return 0
    old, new = info
    print(tr(f"发现新版 {new}。将在当前文件夹更新，保留你的设置和译文。",
             f"Version {new} is available. Your settings and translations will stay in this folder."))
    if not source_update_requested():
        return 0
    if running:
        _wait_for_shutdown(port)
    child = download_and_start(root, old, new, source, port)
    return wait_for_server(child, new)


def main(target=""):
    try:
        source = Path(__file__).resolve().parent
        if not target:
            return subprocess.call([sys.executable, "server.py", "--reuse-running", "--update-current"], cwd=source)
        apply_package(source, target)
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        print(tr("升级未完成：", "Update not completed: "), str(exc) or type(exc).__name__)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) == 2 else ""))
