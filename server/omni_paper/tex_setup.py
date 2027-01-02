"""Opt-in, per-user TinyTeX. Never run a remote installer or change PATH."""

import hashlib
import http.client
import logging
import re
import urllib.parse
import os
import platform
import shutil
import sys
import tarfile
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

VERSION = "v2026.12.04"
BASE = "https://github.com/rstudio/tinytex-releases/releases/download/" + VERSION + "/"
ASSETS = {
    "darwin": (
        "TinyTeX-darwin-v2026.12.04.tar.xz",
        210202068,
        "c6b2be2473875aca88d46377b02747ec894e74622179c47c5211841be5be6e73",
    ),
    "linux-x86_64": (
        "TinyTeX-linux-x86_64-v2026.12.04.tar.xz",
        152130228,
        "4623bb08cc7f7e591005d057f926d88b037bc8693222eb577140122a5a6058ea",
    ),
    "linux-arm64": (
        "TinyTeX-linux-arm64-v2026.12.04.tar.xz",
        157235056,
        "7e86d7474410d6f412d2ad22484b422916eac71443c295bda30a176009fdb4e9",
    ),
    "win32": (
        "TinyTeX-v2026.12.04.zip",
        247208730,
        "9f9bcabca00fa0a776cb709c090176baf8cf1e210ec4cd23d13ead35ba24cf97",
    ),
}
_lock = threading.Lock()
_status = dict(stage="idle")


def _root():
    base = (
        Path(os.environ["LOCALAPPDATA"])
        if sys.platform == "win32" and os.getenv("LOCALAPPDATA")
        else Path.home()
    )
    return base / ".zotero-pdf2zh" / "tex" / VERSION


def managed_bin(root=None):
    suffix = ".exe" if sys.platform == "win32" else ""
    for folder in (root or _root()).glob("*/bin/*"):
        if all((folder / (exe + suffix)).is_file() for exe in ("xelatex", "xdvipdfmx")):
            return folder
    return None


def _asset():
    arch = platform.machine().lower()
    if sys.platform == "linux":
        return ASSETS.get("linux-" + ("arm64" if arch == "aarch64" else arch))
    if sys.platform == "darwin":
        return ASSETS.get("darwin")
    if sys.platform == "win32" and arch in ("amd64", "x86_64", "arm64", "aarch64"):
        return ASSETS.get("win32")


def _set(stage, **info):
    global _status
    with _lock:
        _status = dict(stage=stage, **info)


_RELAY = "https://gh-proxy.com/"
_ASSET_IDS = {
    "darwin": 831758823,
    "linux-arm64": 831758861,
    "linux-x86_64": 831758875,
    "win32": 831759346,
}
def _sources(name):
    primary = BASE + name
    urls = [primary]
    for key, asset in ASSETS.items():
        if name == asset[0]:
            urls.append(
                "https://api.github.com/repos/rstudio/tinytex-releases/releases/assets/"
                + str(_ASSET_IDS[key])
            )
            if os.getenv("OMNI_TEX_OFFICIAL_ONLY") != "1":
                urls.append(_RELAY + primary)
    return urls


def _verified(path, digest):
    with path.open("rb") as src:
        return (
            hashlib.file_digest(
                src, "sha512" if len(digest) == 128 else "sha256"
            ).hexdigest()
            == digest
        )


def _transfer(part, url, expected, limit, stage, check, context):
    offset = part.stat().st_size if part.exists() else 0
    headers = {
        "User-Agent": "ZoteroOmniTranslate/1.0",
        "Accept-Encoding": "identity",
        "Accept": "application/octet-stream",
    }
    if offset:
        headers["Range"] = f"bytes={offset}-"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(
        req, timeout=18 if stage else 12, context=context
    ) as stream:
        if not stream.geturl().startswith("https://"):
            raise ValueError("transport")
        size = stream.headers.get("Content-Length")
        length = int(size) if size is not None else None
        if stream.status == 206:
            match = re.fullmatch(
                r"bytes (\d+)-(\d+)/(\d+)", stream.headers.get("Content-Range", "")
            )
            if not match:
                raise ValueError("range")
            start, end, total = map(int, match.groups())
            if (
                start != offset
                or not start <= end < total
                or (length is not None and length != end - start + 1)
            ):
                raise ValueError("range")
        elif stream.status == 200:
            # A source may ignore Range. Never append a full response.
            total = length if length is not None else expected
        else:
            raise ValueError("status")
        if total is not None and (
            not 0 < total <= limit or (expected and total != expected)
        ):
            raise ValueError("size")
        if stream.status == 200 and offset:
            # Compare the repeated prefix first. A second outage must not
            # destroy a longer partial file saved by the previous mirror.
            with part.open("rb") as prefix:
                remaining = offset
                while remaining:
                    check()
                    data = stream.read(min(remaining, 128 * 1024))
                    if not data:
                        raise EOFError("short prefix")
                    if prefix.read(len(data)) != data:
                        raise ValueError("prefix")
                    remaining -= len(data)
        with part.open("ab" if offset else "wb") as out:
            while True:
                check()
                data = stream.read(128 * 1024)
                if not data:
                    break
                if out.tell() + len(data) > (total or limit):
                    raise ValueError("size")
                out.write(data)
                if stage:
                    _set(stage, percent=out.tell() * 100 // expected)
            if total and out.tell() != total:
                raise EOFError("short response")


def fetch_verified(
    folder, urls, digest, *, limit, expected=None, stage=None, check=lambda: None
):
    """Only verified bytes leave the private download cache. Keep interrupted transfers."""
    from .paper_native import _ssl_context

    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    part = folder / (digest + ".part")
    if part.is_symlink():
        raise ValueError("path")
    if part.exists():
        size = part.stat().st_size
        if (
            size <= limit
            and (not expected or size == expected)
            and _verified(part, digest)
        ):
            return part
        if size >= (expected or limit):
            part.unlink()
    ctx = _ssl_context()
    last = None
    for url in [*urls, urls[0]]:
        check()
        try:
            _transfer(part, url, expected, limit, stage, check, ctx)
            if not _verified(part, digest):
                part.unlink()
                raise ValueError("checksum")
            return part
        except (OSError, ValueError, EOFError, http.client.HTTPException) as exc:
            last = exc
            if getattr(exc, "code", None) == 416 or str(exc) == "prefix":
                part.unlink(missing_ok=True)
            logging.getLogger(__name__).info(
                "TeX download %s: %s",
                urllib.parse.urlsplit(url).hostname,
                type(exc).__name__,
            )
    raise last


def _download(folder, urls, size, digest, stage):
    return fetch_verified(folder, urls, digest, expected=size, limit=size, stage=stage)


def _install(asset):
    root = _root()
    root.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root.parent).free < 2 * 1024**3:
        return "disk"
    cache = root.parent / (VERSION + ".downloads")
    try:
        from utils.environment_lifecycle import _installation_lock
    except ImportError:
        from contextlib import nullcontext as _installation_lock

    with (
        _installation_lock(root.parent),
        tempfile.TemporaryDirectory(
            dir=root.parent, ignore_cleanup_errors=True
        ) as temp,
    ):
        if managed_bin():
            return "ready"
        tree = Path(temp) / "tree"
        name, size, digest = asset
        archive = _download(cache, _sources(name), size, digest, "download")
        _set("extract")
        if name.endswith(".zip"):
            with zipfile.ZipFile(archive) as z:
                z.extractall(tree)
        else:
            with tarfile.open(archive) as z:
                z.extractall(tree, filter="data")
        folder = managed_bin(tree)
        if not folder:
            return "layout"
        if not managed_bin():
            if root.is_symlink():
                raise ValueError("path")
            if root.exists():
                shutil.rmtree(root)
            tree.rename(root)
        (cache / (digest + ".part")).unlink(missing_ok=True)
    return "ready"


def _worker(asset):
    try:
        result = _install(asset)
        if result == "ready":
            # Reuse the same bounded, verified installer as paper preflight.
            # An optional archive outage must not invalidate working TinyTeX.
            folder = managed_bin()
            if folder is not None:
                _set("fonts")
                from .paper_native import prepare_declared
                try:
                    prepare_declared(
                        "base.tex",
                        {"base.tex": br"\usepackage{xeCJK,mathrsfs,dsfont,amsmath,amssymb,booktabs,multirow,algorithm,algorithmic,wrapfig}"},
                        lambda: None, texbin=folder,
                    )
                except (OSError, ValueError) as exc:
                    logging.getLogger(__name__).info("Optional TeX packages: %s", type(exc).__name__)
        _set(result)
    except Exception as exc:
        _set(
            "failed",
            reason=str(exc)
            if type(exc) is ValueError and str(exc) in ("size", "checksum")
            else type(exc).__name__,
        )


def setup(start=False):
    global _status
    with _lock:
        if _status["stage"] in ("download", "extract", "fonts"):
            return _status.copy()
        if managed_bin():
            return dict(stage="ready")
        asset = _asset()
        if not asset or os.getenv("OMNI_TEX_AUTO") == "0":
            return dict(stage="disabled")
        if sys.platform == "linux" and not shutil.which("bwrap"):
            return dict(stage="bubblewrap")
        if start:
            _status = dict(stage="download", percent=0)
            threading.Thread(target=_worker, args=(asset,), daemon=True).start()
        return _status.copy()
