#!/usr/bin/env python3
"""Build a Server archive from tracked, explicitly allowed files; never delete user data."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = {'server.py', 'requirements.txt', 'index.html', 'favicon.svg', 'bo.mp3',
              'notice.json', 'update_server.py', 'manage_packages.py', 'update_packages.py'}
UNIX_LAUNCHERS = {'Update-Server.command', 'Start-Server.command', 'Start-Server.desktop', 'Start-Server-macOS.command', 'Start-Server-Linux.desktop'}
LAUNCHERS = UNIX_LAUNCHERS | {'Update-Server.cmd', 'Start-Server-Windows.cmd'}
ROOT_FILES.update(LAUNCHERS)
EXAMPLES = {'config.json.example', 'config.toml.example', 'venv.json.example'}
REQUIRED = {
    'server/server.py', 'server/update_server.py', 'server/requirements.txt', 'server/index.html',
    'server/utils/bing_edge.py', 'server/utils/free_routes.py',
    'server/utils/uv_setup.py', 'server/warmup/install-with-uv.bat',
    'server/utils/chat_providers.py', 'server/utils/hymt_runtime.py', 'server/utils/hymt_queue.py', 'server/utils/hymt_translator.py',
    'server/utils/asset_warmup.py', 'server/utils/dependency_compat.py', 'server/utils/next_runtime.py',
    'server/utils/config_migration.py', 'server/utils/hook_report.py',
} | {
    'server/config/' + name for name in EXAMPLES} | {'server/' + name for name in LAUNCHERS}


def allowed(name):
    path = PurePosixPath(name)
    parts = path.parts
    if len(parts) < 2 or parts[0] != 'server':
        return False
    if any(part.startswith('.') or part == '__pycache__' for part in parts):
        return False
    if len(parts) == 2:
        return parts[1] in ROOT_FILES
    if parts[1] == 'config':
        return len(parts) == 3 and parts[2] in EXAMPLES
    if parts[1] == 'utils':
        return path.suffix == '.py'
    if parts[1] == 'warmup':
        return len(parts) == 3 and parts[2] in {
            'install-with-conda.bat', 'install-with-conda.sh',
            'install-with-uv.bat', 'install-with-uv.sh'}
    return False


def build(root, output):
    root, output = Path(root).resolve(), Path(output).resolve()
    names = subprocess.check_output(['git', 'ls-files', '-z', '--', 'server'], cwd=root).decode('utf-8').split('\0')
    files = sorted(name for name in names if name and allowed(name))
    if REQUIRED - set(files):
        raise ValueError('Missing required tracked files: ' + ', '.join(sorted(REQUIRED - set(files))))
    output.parent.mkdir(parents=True, exist_ok=True)
    entries = []
    # Atomic replacement: a failed build never replaces a previous valid ZIP.
    fd, temporary = tempfile.mkstemp(suffix='.zip', dir=output.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name in files:
                source = root / name
                if source.is_symlink() or any((root / parent).is_symlink() for parent in Path(name).parents if parent != Path(".")):
                    raise ValueError('Symlinks are not distributable: ' + name)
                data = source.read_bytes()
                if source.suffix in {'.cmd', '.bat'}:
                    # A ZIP built on Unix must also open correctly in Windows CMD.
                    data = data.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
                entry = zipfile.ZipInfo.from_file(source, arcname=name, strict_timestamps=False)
                entry.create_system = 3
                entry.external_attr = (0o100755 if source.name in UNIX_LAUNCHERS else 0o100644) << 16
                archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
                entries.append({'path': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
            # The already released 4.3.3 checks this exact name in every download.
            # Generate a hidden forwarding stub so all sources pass on the first try.
            name = 'server/Start-Server.cmd'
            data = b'@echo off\r\n"%~dp0Start-Server-Windows.cmd" %*\r\n'
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = (0o100644 << 16) | 0x02
            archive.writestr(entry, data)
            files.append(name)
            entries.append({'path': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
            # A local upgrade must never copy an extracted folder's credentials or runtime.
            name = 'server/upgrade-files.json'
            data = (json.dumps({e['path'][7:]: e['sha256'] for e in entries}, sort_keys=True, indent=2) + '\n').encode()
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
            files.append(name)
            entries.append({'path': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
        with zipfile.ZipFile(temporary) as archive:
            if archive.testzip() or set(archive.namelist()) != set(files):
                raise ValueError('Archive verification failed')
        os.replace(temporary, output)
    finally:
        Path(temporary).unlink(missing_ok=True)
    manifest = output.with_suffix('.manifest.json')
    manifest.write_text(json.dumps({'files': entries, 'sha256': hashlib.sha256(output.read_bytes()).hexdigest()}, indent=2) + '\n', encoding='utf-8')
    print(f'Built {output}: {len(files)} files. Manifest: {manifest}')
    return files


DOCKER_FILES = ('.dockerignore', 'docker/Dockerfile', 'docker/docker-compose.yaml',
                'docker/README.md', 'docker/update.sh', 'docker/update.ps1')


def _verify_copy(reference, candidate):
    """ZIP timestamps and compression vary between macOS and GitHub runners."""
    with zipfile.ZipFile(reference) as expected, zipfile.ZipFile(candidate) as actual:
        if sorted(expected.namelist()) != sorted(actual.namelist()):
            raise ValueError(f'{candidate} contents differ from the release build')
        for name in expected.namelist():
            if (expected.getinfo(name).external_attr != actual.getinfo(name).external_attr
                    or expected.read(name) != actual.read(name)):
                raise ValueError(f'{candidate} differs at {name}')


def repository_archives(root, server_zip, *, refresh=False):
    """Prepare or verify the two download paths used outside GitHub Releases."""
    root, server_zip = Path(root).resolve(), Path(server_zip).resolve()
    if server_zip in (root / 'server.zip', root / 'docker.zip'):
        raise ValueError('Build into dist/ before refreshing repository archives')
    with tempfile.TemporaryDirectory(dir=server_zip.parent) as tmp:
        docker_zip = Path(tmp) / 'docker.zip'
        # Compose builds from the parent directory. Include only the packaged
        # Server and the exact deployment inputs, never mounted runtime folders.
        with zipfile.ZipFile(docker_zip, 'w', zipfile.ZIP_DEFLATED) as out:
            with zipfile.ZipFile(server_zip) as server:
                for info in server.infolist():
                    out.writestr(info, server.read(info))
            for name in DOCKER_FILES:
                path = root / name
                if path.is_symlink() or path.parent.is_symlink():
                    raise ValueError('Symlinks are not distributable: ' + name)
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = (0o100755 if name.endswith('.sh') else 0o100644) << 16
                out.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
        for source, target in [(server_zip, root / 'server.zip'), (docker_zip, root / 'docker.zip')]:
            if refresh:
                with tempfile.NamedTemporaryFile(dir=root, delete=False) as f:
                    f.write(source.read_bytes())
                try:
                    os.chmod(f.name, 0o644)
                    os.replace(f.name, target)
                finally:
                    Path(f.name).unlink(missing_ok=True)
            _verify_copy(source, target)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist/server.zip')
    parser.add_argument('--refresh-mirrors', action='store_true',
                        help='Also refresh the repository server.zip and docker.zip from release inputs')
    args = parser.parse_args()
    if args.refresh_mirrors and args.output.resolve() != ROOT / 'dist/server.zip':
        parser.error('--refresh-mirrors uses the default dist/server.zip')
    build(ROOT, args.output.resolve())
    if args.refresh_mirrors:
        repository_archives(ROOT, args.output, refresh=True)
