#!/usr/bin/env python3
"""Build the Zotero PDF2zh server into a pdf2zh_next WinEXE/PyStand bundle.

The upstream ``pdf2zh-*-with-assets-win64.zip`` contains a PyStand layout::

    pdf2zh/
        pdf2zh.exe
        _pystand_static.int
        runtime/
        site-packages/

This tool keeps the upstream runtime/assets, renames the original launcher
script, creates a second executable that starts our server, and installs the
Python package under ``site-packages/zotero_pdf2zh``.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'server'
LAUNCHER_NAME = 'zotero_pdf2zh_console.int'
LAUNCHER_EXE = 'zotero_pdf2zh_console.exe'
PACKAGE_NAME = 'zotero_pdf2zh'


def _find_engine(bundle_root):
    for name in ('pdf2zh.exe', 'pdf2zh_next.exe'):
        candidate = Path(bundle_root) / name
        if candidate.is_file():
            return candidate
    return None


def _find_bundle_root(source):
    """Return the directory that directly contains the upstream engine exe."""
    source = Path(source).resolve()
    direct = _find_engine(source)
    if direct:
        return source
    nested = _find_engine(source / 'pdf2zh')
    if nested:
        return nested.parent
    candidates = sorted(
        (path.parent for path in (*source.rglob('pdf2zh.exe'), *source.rglob('pdf2zh_next.exe'))),
        key=lambda path: len(path.relative_to(source).parts),
    )
    for candidate in candidates:
        if (candidate / 'runtime').is_dir() and (candidate / 'site-packages').is_dir():
            return candidate
    if candidates:
        return candidates[0]
    raise FileNotFoundError(f'在 {source} 中没有找到 pdf2zh.exe / pdf2zh_next.exe')


def _read_launcher(server_root):
    template = Path(server_root) / LAUNCHER_NAME
    if not template.is_file():
        raise FileNotFoundError(f'缺少启动模板: {template}')
    return template.read_text(encoding='utf-8')


def _copy_package(server_root, site_packages):
    """Install the server as ``site-packages/zotero_pdf2zh``."""
    server_root = Path(server_root)
    package = Path(site_packages) / PACKAGE_NAME
    utils = package / 'utils'
    package.mkdir(parents=True, exist_ok=True)
    utils.mkdir(parents=True, exist_ok=True)

    shutil.copy2(server_root / 'server.py', package / 'server.py')

    init_source = server_root / PACKAGE_NAME / '__init__.py'
    if init_source.is_file():
        shutil.copy2(init_source, package / '__init__.py')
    else:
        (package / '__init__.py').write_text(
            '"""Bundled Zotero PDF2zh server package."""\n', encoding='utf-8')

    # Refresh only Python sources; keep any unrelated runtime files untouched.
    current = {path.name for path in utils.glob('*.py')}
    wanted = set()
    for source in sorted((server_root / 'utils').glob('*.py')):
        shutil.copy2(source, utils / source.name)
        wanted.add(source.name)
    for stale in current - wanted:
        (utils / stale).unlink(missing_ok=True)
    (utils / '__init__.py').write_text(
        '"""Bundled Zotero PDF2zh server utilities."""\n', encoding='utf-8')
    return package


def _copy_dependencies(directories, site_packages):
    """Merge prebuilt dependency trees (flask/toml/pypdf/...) into site-packages."""
    for directory in directories or []:
        source = Path(directory)
        if not source.is_dir():
            raise FileNotFoundError(f'依赖目录不存在: {source}')
        shutil.copytree(source, site_packages, dirs_exist_ok=True)


def _install_requirements(server_root, site_packages):
    """Optionally install Server dependencies into the bundle via pip."""
    requirements = Path(server_root) / 'requirements.txt'
    subprocess.run(
        [sys.executable, '-m', 'pip', 'install', '--target', str(site_packages),
         '--upgrade', '-r', str(requirements)],
        check=True,
    )


def _prepare_launcher(bundle_root, server_root):
    bundle_root = Path(bundle_root)
    original_int = bundle_root / '_pystand_static.int'
    next_int = bundle_root / 'pdf2zh_next.int'
    if original_int.is_file():
        os.replace(original_int, next_int)

    original_exe = _find_engine(bundle_root)
    if original_exe is None:
        raise FileNotFoundError(f'缺少原始引擎: {bundle_root}/pdf2zh.exe')
    shutil.copy2(original_exe, bundle_root / LAUNCHER_EXE)

    launcher = bundle_root / LAUNCHER_NAME
    launcher.write_text(_read_launcher(server_root), encoding='utf-8', newline='\n')
    return launcher


def _write_zip(bundle_root, output):
    bundle_root = Path(bundle_root)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(suffix='.zip', dir=output.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(bundle_root.rglob('*')):
                if path.is_file():
                    archive.write(path, f'pdf2zh/{path.relative_to(bundle_root).as_posix()}')
        os.replace(temporary, output)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return output


def build(source, output=None, dependencies=None, server_root=SERVER, install_requirements=False):
    """Create the integrated bundle and, when requested, its distributable ZIP."""
    server_root = Path(server_root).resolve()
    source = Path(source).resolve()

    with tempfile.TemporaryDirectory(prefix='zotero-pdf2zh-winexe-') as directory:
        if source.is_file() and zipfile.is_zipfile(source):
            with zipfile.ZipFile(source) as archive:
                archive.extractall(directory)
            source = Path(directory)

        bundle_root = _find_bundle_root(source)
        site_packages = bundle_root / 'site-packages'
        site_packages.mkdir(parents=True, exist_ok=True)

        package = _copy_package(server_root, site_packages)
        _copy_dependencies(dependencies, site_packages)
        if install_requirements:
            _install_requirements(server_root, site_packages)
        launcher = _prepare_launcher(bundle_root, server_root)

        archive_path = None
        if output is not None:
            archive_path = _write_zip(bundle_root, output)

        return {
            'bundle': str(bundle_root),
            'package': str(package),
            'launcher': str(launcher),
            'archive': str(archive_path) if archive_path else None,
        }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='解压后的 pdf2zh WinEXE 目录或 with-assets zip')
    parser.add_argument('--output', type=Path, help='可选：生成整合后的 zip 路径')
    parser.add_argument('--dependencies', type=Path, action='append', default=[],
                        help='可选：预装依赖目录，内容合并到 site-packages')
    parser.add_argument('--install-requirements', action='store_true',
                        help='用 pip 把 server/requirements.txt 安装到整合包（需要网络）')
    args = parser.parse_args()
    result = build(
        args.source, output=args.output, dependencies=args.dependencies,
        install_requirements=args.install_requirements,
    )
    print(f"Bundle:  {result['bundle']}")
    print(f"Package: {result['package']}")
    print(f"Launcher:{result['launcher']}")
    if result['archive']:
        print(f"Archive: {result['archive']}")
