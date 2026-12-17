## auto_update.py
## Server source update helpers
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import urllib.request
import zipfile

from packaging.version import InvalidVersion, Version
from utils.logging_setup import console_text


OWNER = "guaguastandup"
REPO = "zotero-pdf2zh"
USER_AGENT = "zotero-pdf2zh-server-updater"
NOTICE_RELATIVE_PATH = "server/notice.json"
NOTICE_TIMEOUT = 8


def _parse_version(value):
    try:
        return Version(str(value or "").strip())
    except InvalidVersion:
        return None


def _server_version_from_file(path):
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
    return match.group(1) if match else None


def _source_order(preferred):
    preferred = "gitee" if str(preferred).strip().lower() == "gitee" else "github"
    other = "github" if preferred == "gitee" else "gitee"
    return [preferred, other]


def _looks_like_zip(path):
    try:
        with open(path, "rb") as handle:
            magic = handle.read(4)
        if magic[:2] != b"PK":
            return False
        with zipfile.ZipFile(path, "r") as archive:
            archive.namelist()
        return True
    except Exception:
        return False


def _http_get(url, timeout=60):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(), response.headers.get("Content-Type", "")


def _payload_is_html(payload, content_type=""):
    if "html" in str(content_type).lower():
        return True
    head = payload[:200].lower()
    return b"<html" in head or b"<!doctype" in head


def _download_first(urls, destination, label, *, validate=None):
    last_error = None
    for url in urls:
        try:
            print(console_text(f"  - 尝试下载 {label}: {url}", f"  - Downloading {label}: {url}"))
            payload, content_type = _http_get(url)
            if _payload_is_html(payload, content_type):
                raise RuntimeError("下载内容是 HTML（可能是 Gitee 安全验证页）")
            with open(destination, "wb") as handle:
                handle.write(payload)
            if not _looks_like_zip(destination):
                raise RuntimeError("下载内容不是 zip")
            result = validate(destination) if validate else url
            print(console_text(f"  - ✅ {label} 下载完成", f"  - ✅ Downloaded {label}"))
            return result
        except Exception as exc:
            last_error = exc
            print(console_text(f"  - ⚠️ 下载失败，尝试下一来源: {exc}", f"  - ⚠️ Download failed. Trying the next source: {exc}"))
            if os.path.exists(destination):
                os.remove(destination)
    raise RuntimeError(console_text(f"无法下载或验证 {label}：{last_error}", f"Cannot download or verify {label}: {last_error}"))


def get_xpi_info_from_repo(owner, repo, branch="main", expected_version=None, update_source="github"):
    """Return versioned Release XPI URLs, preferred source first.

    Zotero already supports plugin self-update, so failure here never blocks the
    Server update.
    """
    if not expected_version:
        return [], None
    tag = f"v{expected_version}"
    target_filename = "zotero-pdf-2-zh.xpi"
    github_url = f"https://github.com/{owner}/{repo}/releases/download/{tag}/{target_filename}"
    gitee_url = f"https://gitee.com/{owner}/{repo}/releases/download/{tag}/{target_filename}"
    urls = [
        gitee_url if source == "gitee" else github_url
        for source in _source_order(update_source)
    ]
    return urls, target_filename


def _replace_from(source, target):
    """A failed copy (disk full, locked file) cannot truncate the live file."""
    fd, temporary = tempfile.mkstemp(dir=os.path.dirname(target), prefix=".p2-")
    os.close(fd)
    try:
        shutil.copy2(source, temporary)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def smart_file_sync(source_dir, target_dir, stats, backup_dir, updated_files, new_files, exclude_dirs=None):
    if exclude_dirs is None:
        exclude_dirs = []
    for root, dirs, files in os.walk(source_dir):
        dirs[:] = [d for d in dirs if d not in exclude_dirs]
        rel_dir = os.path.relpath(root, source_dir)
        target_root = os.path.join(target_dir, rel_dir) if rel_dir != "." else target_dir
        os.makedirs(target_root, exist_ok=True)
        for file in files:
            source_file = os.path.join(root, file)
            target_file = os.path.join(target_root, file)
            rel_file_path = os.path.join(rel_dir, file) if rel_dir != "." else file
            if rel_dir.split(os.sep)[0].lower() == "config" and not file.lower().endswith(".example"):
                stats["preserved"] += 1
                continue
            if os.path.exists(target_file):
                with open(source_file, "rb") as sf, open(target_file, "rb") as tf:
                    same = sf.read() == tf.read()
                if same:
                    stats["unchanged"] += 1
                    continue
                backup_file = os.path.join(backup_dir, rel_file_path)
                os.makedirs(os.path.dirname(backup_file), exist_ok=True)
                shutil.copy2(target_file, backup_file)
                _replace_from(source_file, target_file)
                stats["updated"] += 1
                updated_files.append(rel_file_path)
                print(console_text(f"    ✓ 更新: {rel_file_path}", f"    ✓ Updated: {rel_file_path}"))
            else:
                _replace_from(source_file, target_file)
                stats["new"] += 1
                new_files.append(rel_file_path)
                print(console_text(f"    + 新增: {rel_file_path}", f"    + Added: {rel_file_path}"))


def count_preserved_files(source_dir, target_dir, stats, exclude_dirs=None):
    if exclude_dirs is None:
        exclude_dirs = []
    for root, dirs, files in os.walk(target_dir):
        dirs[:] = [d for d in dirs if d not in exclude_dirs]
        rel_dir = os.path.relpath(root, target_dir)
        source_root = os.path.join(source_dir, rel_dir) if rel_dir != "." else source_dir
        for file in files:
            if not os.path.exists(os.path.join(source_root, file)):
                stats["preserved"] += 1


def _locate_server_source(temp_dir):
    candidates = []
    for root, _, files in os.walk(temp_dir):
        if "server.py" in files and os.path.basename(root) == "server":
            candidates.append(root)
    if not candidates:
        direct = os.path.join(temp_dir, "server.py")
        if os.path.exists(direct):
            return temp_dir
        raise RuntimeError("下载包中没有找到 server/server.py")
    return min(candidates, key=lambda path: len(os.path.relpath(path, temp_dir).split(os.sep)))


def _server_download_urls(owner, repo, expected_version, update_source):
    tag = f"v{expected_version}" if expected_version else None
    github_release = (
        f"https://github.com/{owner}/{repo}/releases/download/{tag}/server.zip"
        if tag
        else f"https://github.com/{owner}/{repo}/releases/latest/download/server.zip"
    )
    urls = []
    for source in _source_order(update_source):
        if source == "github":
            urls.append(github_release)
            if tag:
                urls.append(
                    f"https://raw.githubusercontent.com/{owner}/{repo}/{tag}/server.zip"
                )
            continue
        if tag:
            urls.append(
                f"https://gitee.com/{owner}/{repo}/releases/download/{tag}/server.zip"
            )
            urls.append(f"https://gitee.com/{owner}/{repo}/raw/{tag}/server.zip")
    seen = set()
    ordered = []
    for url in urls:
        if url not in seen:
            seen.add(url)
            ordered.append(url)
    return ordered


def download_and_start(root, current_version, version, source, port):
    """Interactive installs only accept a complete, versioned release with a manifest."""
    from update_server import _load_files, apply_package
    if not _parse_version(version) or _parse_version(version) <= _parse_version(current_version):
        raise ValueError(f"Unexpected release: {version}")
    # Never overwrite a user's archive or XPI. Zotero checks its own update feed.
    with tempfile.TemporaryDirectory(prefix="pdf2zh-release-", ignore_cleanup_errors=True) as temp:
        archive = Path(temp) / "server.zip"
        # A mirror may have a valid ZIP for the wrong release. Validate each
        # candidate in a separate directory before touching the installation.
        def check_package(path):
            unpacked = tempfile.mkdtemp(dir=temp)
            with zipfile.ZipFile(path) as package:
                package.extractall(unpacked)
            package_root = Path(_locate_server_source(unpacked))
            if _server_version_from_file(package_root / "server.py") != version:
                raise ValueError(console_text("下载包与目标版本不符。", "Unexpected version in the download."))
            _load_files(package_root)
            return package_root

        package_root = _download_first(_server_download_urls(OWNER, REPO, version, source),
                                       archive, "Server", validate=check_package)
        if _server_version_from_file(Path(root) / "server.py") != current_version:
            raise RuntimeError(console_text("本地 Server 文件已变化。", "Local Server files have changed."))
        return apply_package(package_root, root, start_port=port, expected_previous=current_version)


def perform_update_optimized(root_path, local_version, expected_version=None, update_source="github"):
    print(console_text("🚀 [自动更新] 开始安全同步 Server 源码...", "🚀 Updating Server files…"))
    owner, repo = OWNER, REPO
    project_root = os.path.dirname(root_path)
    exclude_directories = [
        "translated",
        "hymt-local",
        "logs",
        "zotero-pdf2zh-next-venv",
        "zotero-pdf2zh-next-venv.alt",
        "zotero-pdf2zh-venv",
        "zotero-pdf2zh-next-venv.staging",
        "zotero-pdf2zh-venv.staging",
        "zotero-pdf2zh-next-venv.backup",
        "zotero-pdf2zh-venv.backup",
        "zotero-wenyi-venv",
        "wenyi-runtime",
        "wenyi-tasks",
        "__pycache__",
    ]
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(project_root, f"server_backup_{timestamp}")
    os.makedirs(backup_path, exist_ok=True)
    archive_path = os.path.join(project_root, f"server_{expected_version or 'latest'}.zip")
    stats = {"updated": 0, "new": 0, "preserved": 0, "unchanged": 0}
    updated_files, new_files = [], []
    managed_update = False

    try:
        xpi_urls, xpi_filename = get_xpi_info_from_repo(
            owner, repo, expected_version=expected_version, update_source=update_source
        )
        if xpi_urls and xpi_filename:
            xpi_path = os.path.join(project_root, xpi_filename)
            try:
                _download_first(xpi_urls, xpi_path, "插件 XPI")
                print(console_text(f"  - 📦 插件文件已保存: {xpi_path}", f"  - 📦 Plugin saved to {xpi_path}"))
            except Exception as exc:
                print(console_text(f"  - ⚠️ 插件下载失败，不影响 Server 更新: {exc}", f"  - ⚠️ Plugin download failed. Continuing the Server update: {exc}"))

        _download_first(
            _server_download_urls(owner, repo, expected_version, update_source),
            archive_path,
            "Server 发布包",
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            with zipfile.ZipFile(archive_path, "r") as zip_ref:
                zip_ref.extractall(temp_dir)
            new_server_path = _locate_server_source(temp_dir)
            downloaded_version = _server_version_from_file(
                os.path.join(new_server_path, "server.py")
            )
            if expected_version and (
                not _parse_version(downloaded_version)
                or _parse_version(downloaded_version) != _parse_version(expected_version)
            ):
                raise RuntimeError(
                    f"下载的 Server 版本不匹配: expected={expected_version}, got={downloaded_version}"
                )
            print(console_text(f"  - ✅ 已验证 Server 版本: {downloaded_version or 'unknown'}", f"  - ✅ Verified Server version: {downloaded_version or 'unknown'}"))
            if (Path(new_server_path) / "upgrade-files.json").is_file():
                from update_server import apply_package
                managed_update = True
                apply_package(new_server_path, root_path)
                shutil.rmtree(backup_path, ignore_errors=True)
                raise SystemExit(0)
            # Support older packages that predate the upgrade manifest.
            from update_server import restore_launcher_permissions
            restore_launcher_permissions(new_server_path)
            smart_file_sync(
                new_server_path,
                root_path,
                stats,
                backup_path,
                updated_files,
                new_files,
                exclude_dirs=exclude_directories,
            )
            restore_launcher_permissions(root_path)
            count_preserved_files(
                new_server_path,
                root_path,
                stats,
                exclude_dirs=exclude_directories,
            )

        print(console_text("\n📊 同步统计:", "\n📊 Update summary:"), stats)
        shutil.rmtree(backup_path, ignore_errors=True)
        print(console_text("✅ Server 更新完成。请重新启动 server.py。", "✅ Update complete. Restart the Server."))
        raise SystemExit(0)
    except SystemExit:
        raise
    except Exception as exc:
        print(console_text(f"\n❌ 更新失败: {exc}", f"\n❌ Update failed: {exc}"))
        if managed_update:
            shutil.rmtree(backup_path, ignore_errors=True)
            raise SystemExit(1)
        print(console_text("  - 正在从备份回滚...", "  - Restoring the previous version from backup…"))
        try:
            for rel_path in updated_files:
                backup_file = os.path.join(backup_path, rel_path)
                target_file = os.path.join(root_path, rel_path)
                if os.path.exists(backup_file):
                    os.makedirs(os.path.dirname(target_file), exist_ok=True)
                    _replace_from(backup_file, target_file)
            for rel_path in new_files:
                target_file = os.path.join(root_path, rel_path)
                if os.path.exists(target_file):
                    os.remove(target_file)
            print(console_text("  - ✅ 已回滚到更新前状态。", "  - ✅ Previous version restored."))
        except Exception as rollback_error:
            print(console_text(f"  - ❌ 自动回滚失败: {rollback_error}", f"  - ❌ Could not restore the backup: {rollback_error}"))
            print(console_text(f"  - 💾 备份保留在: {backup_path}", f"  - 💾 Backup saved at {backup_path}"))
        raise SystemExit(1)
    finally:
        try:
            if os.path.exists(archive_path):
                os.remove(archive_path)
        except OSError as exc:
            print(console_text(f"无法清理更新包：{exc}", f"Could not remove the downloaded archive: {exc}"))


def _version_from_json_release(payload):
    if not isinstance(payload, dict) or payload.get("draft") or payload.get("prerelease"):
        return ""
    tag = str(payload.get("tag_name") or "").strip()
    version = _parse_version(tag)
    if version is None or version.is_prerelease or version.local is not None:
        return ""
    return tag.removeprefix("v")


def _latest_release_version(source):
    host, api = {
        "github": ("https://api.github.com", "repos"),
        "gitee": ("https://gitee.com", "api/v5/repos"),
    }[source]
    payload, content_type = _http_get(
        f"{host}/{api}/{OWNER}/{REPO}/releases/latest", timeout=30,
    )
    if _payload_is_html(payload, content_type):
        raise RuntimeError(f"{source} Release API 返回了 HTML")
    version = _version_from_json_release(json.loads(payload.decode("utf-8")))
    if not version:
        raise RuntimeError(f"{source} 未返回有效的正式发布版本")
    return version


def _notice_urls(update_source="gitee"):
    gitee_url = f"https://gitee.com/{OWNER}/{REPO}/raw/main/{NOTICE_RELATIVE_PATH}"
    github_url = f"https://raw.githubusercontent.com/{OWNER}/{REPO}/main/{NOTICE_RELATIVE_PATH}"
    return [
        gitee_url if source == "gitee" else github_url
        for source in _source_order(update_source)
    ]


def _notice_applies(notice, local_version):
    if not isinstance(notice, dict):
        return False
    if notice.get("enabled") is False:
        return False
    local = str(local_version or "").strip().lstrip("v")
    affects = notice.get("affects")
    if isinstance(affects, str):
        affects = [affects]
    if affects:
        normalized = [str(item).strip().lstrip("v") for item in affects if str(item).strip()]
        if normalized and "*" not in normalized and "all" not in normalized:
            if local not in normalized:
                return False
    local_release = _parse_version(local)
    minimum, maximum = notice.get("min_version"), notice.get("max_version")
    if minimum:
        bound = _parse_version(minimum)
        if bound is None or local_release is None or local_release < bound:
            return False
    if maximum:
        bound = _parse_version(maximum)
        if bound is None or local_release is None or local_release > bound:
            return False
    return True


def _select_notices(data, local_version):
    notices = data.get("notices") if isinstance(data, dict) else None
    if not isinstance(notices, list):
        return []
    return [notice for notice in notices if _notice_applies(notice, local_version)]


def _print_notices(notices):
    print(console_text("📢 项目通知", "📢 Project announcements"))
    for notice in notices:
        level = str(notice.get("level") or "info").strip().lower()
        prefix = {"error": "❌", "warn": "⚠️", "warning": "⚠️"}.get(level, "ℹ️")
        title = str(notice.get("title") or "").strip() or console_text("通知", "Announcement")
        title = console_text(title, notice.get("title_en") or title)
        message = notice.get("message") or ""
        message = console_text(message, notice.get("message_en") or message)
        if isinstance(message, list):
            message = "\n".join(str(line) for line in message)
        print(f"{prefix} {title}")
        for line in str(message).strip().splitlines():
            print(f"   {line}")
    print()


def _print_community(community):
    if not isinstance(community, dict) or not community:
        return False
    print(console_text("👥 交流", "👥 Community"))
    print(console_text("   QQ群号和入群口令请到 GitHub / Gitee 仓库主页查看",
                       "   See the project page on GitHub or Gitee for community links."))
    ask = console_text(community.get("ask"), community.get("ask_en")) or ""
    if ask:
        print(f"   {ask}")
    github = str(community.get("github") or "").strip()
    gitee = str(community.get("gitee") or "").strip()
    docs = console_text(community.get("docs"), community.get("docs_en") or community.get("docs"))
    if github:
        print(f"   GitHub: {github}")
    if gitee:
        print(f"   Gitee:  {gitee}")
    if docs:
        print(console_text(f"   文档:   {docs}", f"   Docs:   {docs}"))
    print()
    return True


def _local_notice_path():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "notice.json")


def _load_notice_payload(update_source="gitee"):
    for url in _notice_urls(update_source):
        try:
            payload_bytes, content_type = _http_get(url, timeout=NOTICE_TIMEOUT)
            if _payload_is_html(payload_bytes, content_type):
                continue
            payload = json.loads(payload_bytes.decode("utf-8"))
            if isinstance(payload, dict):
                return payload, url
        except Exception:
            continue
    local_path = _local_notice_path()
    try:
        with open(local_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if isinstance(payload, dict):
            return payload, local_path
    except Exception:
        pass
    return None, None


def fetch_and_show_notices(local_version, update_source="gitee"):
    """Fetch live notices from the repo. Network failures never block startup."""
    try:
        payload, _source = _load_notice_payload(update_source)
        if not isinstance(payload, dict):
            print(console_text("📢 项目通知暂时获取不到，已跳过。\n", "📢 Project announcements unavailable.\n"))
            return
        _print_community(payload.get("community"))
        notices = _select_notices(payload, local_version)
        if notices:
            _print_notices(notices)
    except Exception:
        print(console_text("📢 项目通知检查失败，已跳过。\n", "📢 Could not check for project announcements.\n"))


def check_for_updates(local_version, update_source="github"):
    print(console_text("   优先使用配置的更新源检查 GitHub 与 Gitee。", "   Checking GitHub and Gitee, preferred source first."))
    local_release = _parse_version(local_version)
    if local_release is None:
        print(console_text("⚠️ [自动更新] 当前 Server 版本无法解析，已跳过。", "⚠️ Cannot parse Server version. Skipping the update."))
        return None
    found = []
    for source in _source_order(update_source):
        try:
            version = _latest_release_version(source)
            print(f"  - {source}: {version}")
            found.append((source, version))
        except Exception as exc:
            print(console_text(f"  - ⚠️ {source} 检查失败: {exc}", f"  - ⚠️ Failed to check {source}: {exc}"))
    if not found:
        print(console_text("⚠️ [自动更新] 所有更新源都无法确定远程版本，已跳过。\n", "⚠️ No update source responded with a version.\n"))
        return None
    source, remote_version = max(found, key=lambda item: Version(item[1]))
    if Version(remote_version) > local_release:
        if source != _source_order(update_source)[0]:
            print(console_text(f"💡 配置源没有更新的版本，将使用 {source} 上的 {remote_version}。",
                               f"💡 A newer version ({remote_version}) is available from {source}."))
        return local_version, remote_version
    print(console_text("✅ [自动更新] 您的 Server 已是最新版本。\n", "✅ The server is up to date.\n"))
    return None
