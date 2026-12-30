"""Read TeX as data only. Never extract files to disk or run TeX commands."""
from dataclasses import dataclass, field
import base64
import binascii
import gzip
import http.client
import io
import json
import os
from pathlib import Path
import posixpath
import re
import ssl
import tarfile
import threading
import time
from urllib.parse import urlsplit
import urllib.request
import zipfile
import zlib

from .paper_markdown import DISPLAY_ENVS, INLINE_TEX, blocks, passages

MB = 1024 * 1024
MAX_UPLOAD = 64 * MB
MAX_TEXT = 3 * MB
_ARXIV = re.compile(
    r"(?:(?:https?://)?(?:www\.|export\.)?arxiv\.org/(?:abs|pdf|html|src|e-print)/|arxiv:\s*)?"
    r"([0-9]{2}(?:0[1-9]|1[012])\.[0-9]{4,5}|[a-z][a-z.-]{0,31}/[0-9]{7})"
    r"(v[1-9][0-9]{0,4})?(?:\.pdf)?/?(?:[?#].*)?",
    re.I | re.ASCII,
)
_WIN_DEVICES = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}
_download_lock = threading.Lock()
_last_request = -4.0


class SourceError(ValueError):
    """Public, localizable error key."""


def _root_priority(name: str) -> tuple[int, int, str]:
    base = posixpath.basename(name).lower()
    depth = name.count("/")
    if base in ("main.tex", "ms.tex", "paper.tex", "article.tex", "manuscript.tex", "root.tex"):
        return (0, depth, name.lower())
    if base.startswith(
        (
            "supp",
            "appendix",
            "rebuttal",
            "response",
            "cover",
            "letter",
            "template",
            "sample",
            "example",
            "checklist",
            "old",
            "note",
            "draft",
            "backup",
            "unused",
        )
    ):
        return (2, depth, name.lower())
    return (1, depth, name.lower())


class RootChoice(SourceError):
    def __init__(self, roots, files=None):
        super().__init__("paper_root")
        if files:
            def key(name: str):
                tier, depth, low = _root_priority(name)
                body = files.get(name, "")
                has_bib = int(bool(re.search(r"\\(?:bibliography|addbibresource|begin\{thebibliography\})\b", body)))
                return (tier, depth, -has_bib, -len(body), low)
            self.roots = sorted(roots, key=key)
        else:
            self.roots = sorted(roots, key=_root_priority)


def arxiv_id(value):
    match = _ARXIV.fullmatch(value.strip())
    if not match:
        raise SourceError("paper_bad_id")
    return match[1] + (match[2] or "").lower()


class ArxivRedirect(urllib.request.HTTPRedirectHandler):
    """Allow HTTPS redirects only within official arxiv.org hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlsplit(newurl)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() not in (
            "arxiv.org",
            "www.arxiv.org",
            "export.arxiv.org",
        ):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


NoRedirect = ArxivRedirect


def _ssl_context():
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _arxiv_cache_dir() -> Path | None:
    raw = os.environ.get("OMNI_ARXIV_CACHE")
    if raw == "0":
        return None
    if raw:
        return Path(raw).resolve()
    return (Path(__file__).resolve().parents[1] / ".cache" / "omni-arxiv").resolve()


def download(identifier):
    global _last_request
    canon = arxiv_id(identifier)
    cache_key = canon.replace("/", "_") + ".src"
    cache_dir = _arxiv_cache_dir()
    if cache_dir is not None:
        cached_file = cache_dir / cache_key
        try:
            if cached_file.is_file() and not cached_file.is_symlink():
                size = cached_file.stat().st_size
                if 0 < size <= MAX_UPLOAD:
                    return cached_file.read_bytes()
        except OSError:
            pass

    with _download_lock:
        if cache_dir is not None:
            cached_file = cache_dir / cache_key
            try:
                if cached_file.is_file() and not cached_file.is_symlink():
                    size = cached_file.stat().st_size
                    if 0 < size <= MAX_UPLOAD:
                        return cached_file.read_bytes()
            except OSError:
                pass
        wait = 3.05 - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
        request = urllib.request.Request(
            "https://arxiv.org/src/" + canon,
            headers={"User-Agent": "OmniTranslate/1.0 (+https://github.com/guaguastandup/zotero-omni-translate)"},
        )
        opener = urllib.request.build_opener(
            ArxivRedirect(),
            urllib.request.HTTPSHandler(context=_ssl_context()),
        )
        try:
            with opener.open(request, timeout=40) as response:
                data = response.read(MAX_UPLOAD + 1)
        except (OSError, http.client.HTTPException):
            raise SourceError("paper_download_error") from None
    if not data or len(data) > MAX_UPLOAD:
        raise SourceError("paper_limit" if len(data) > MAX_UPLOAD else "paper_download_error")
    if cache_dir is not None:
        try:
            cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp_path = cache_dir / f".{cache_key}.{os.getpid()}.tmp"
            tmp_path.write_bytes(data)
            tmp_path.replace(cache_dir / cache_key)
            # Keep disk cache bounded (at most 150 source archives).
            entries = sorted(
                (p for p in cache_dir.glob("*.src") if p.is_file()),
                key=lambda p: p.stat().st_mtime,
            )
            for stale in entries[:-150]:
                stale.unlink(missing_ok=True)
        except OSError:
            pass
    return data


def clean_name(name):
    name = posixpath.normpath(name.replace("\\", "/"))
    if name.startswith(("/", "../")) or name == ".." or ":" in name or len(name) > 512:
        raise SourceError("paper_invalid")
    for part in name.split("/"):
        stem = part.split(".", 1)[0].lower()
        if stem in _WIN_DEVICES and part.lower() != "main.aux":
            # Guard Windows device names (CON, PRN, AUX, NUL, COM1..9, LPT1..9).
            if stem != "aux" or not part.lower().endswith(".aux"):
                raise SourceError("paper_invalid")
    return name


class TexFiles(dict):
    # Only the entry point is relevant. Never execute build instructions.
    manifest_seen = False

    def __init__(self):
        super().__init__()
        self.graphics = set()
        self.asset_names = set()
        self.entries = []
        self.excluded = set()

    def read_manifest(self, stream):
        if self.manifest_seen:
            raise SourceError("paper_invalid")
        self.manifest_seen = True
        raw = stream.read(65537)
        if len(raw) > 65536:
            raise SourceError("paper_limit")
        try:
            metadata = json.loads(raw.decode("utf-8-sig"))
        except (ValueError, RecursionError):
            raise SourceError("paper_invalid") from None
        entries = metadata.get("sources", []) if isinstance(metadata, dict) else None
        if not isinstance(entries, list):
            raise SourceError("paper_invalid")
        for item in entries:
            if not isinstance(item, dict):
                raise SourceError("paper_invalid")
            if item.get("usage", "toplevel") != "toplevel":
                if isinstance(item.get("filename"), str):
                    self.excluded.add(clean_name(item["filename"]))
                continue
            name = item.get("filename")
            if not isinstance(name, str) or not name.lower().endswith(".tex"):
                raise SourceError("paper_root")
            self.entries.append(clean_name(name))


def _decode_tex(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Older arXiv papers from the 1990s/2000s frequently use Latin-1 / CP1252 accents.
        return raw.decode("latin-1")


def tex_files(data, assets=None):
    if not data or len(data) > MAX_UPLOAD:
        raise SourceError("paper_limit")
    if data.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            data = stream.read(128 * MB + 1)
        if len(data) > 128 * MB:
            raise SourceError("paper_limit")
    lead = data.lstrip()[:32]
    if lead.startswith(b"%PDF"):
        raise SourceError("paper_pdf_only")
    if lead.startswith((b"<!DOCTYPE", b"<html", b"<HTML")):
        raise SourceError("paper_root")
    files = TexFiles()
    remaining = MAX_TEXT

    asset_budget = 128 * MB
    asset_exts = (
        ".png",
        ".jpg",
        ".jpeg",
        ".eps",
        ".ps",
        ".pdf",
        ".pdf_tex",
        ".pstex_t",
        ".cls",
        ".sty",
        ".bst",
        ".bib",
        ".bbl",
        ".clo",
        ".def",
        ".cfg",
        ".fd",
        ".bbx",
        ".cbx",
        ".lbx",
        ".tikz",
        ".pgf",
        ".py",
        ".pygstyle",
        ".pygtex",
        ".csv",
        ".dat",
        ".txt",
    )

    def wanted(name):
        low = name.lower()
        if low.endswith((".png", ".jpg", ".jpeg", ".eps", ".ps", ".pdf")):
            files.graphics.add(clean_name(name))
        if low.endswith(asset_exts):
            files.asset_names.add(clean_name(name))
        if name in ("00README.json", "./00README.json"):
            return True
        return low.endswith(".tex") or (assets is not None and low.endswith(asset_exts))

    def add(name, stream):
        nonlocal remaining, asset_budget
        name = clean_name(name)
        if name == "00README.json":
            files.read_manifest(stream)
            return
        # Finder adds binary resource forks even for ordinary .tex files.
        if "__MACOSX" in name.split("/") or posixpath.basename(name).startswith("._"):
            return
        if not name.lower().endswith(".tex") and assets is not None:
            if name in assets or any(part.startswith(".") for part in name.split("/")):
                raise SourceError("paper_invalid")
            raw = stream.read(asset_budget + 1)
            asset_budget -= len(raw)
            if asset_budget < 0:
                raise SourceError("paper_limit")
            assets[name] = raw
            return
        if name in files:
            raise SourceError("paper_invalid")
        raw = stream.read(remaining + 1)
        remaining -= len(raw)
        if remaining < 0:
            raise SourceError("paper_limit")
        if b"\x00" in raw:
            raise SourceError("paper_invalid")
        # TikZ/PGF use their own loader. These libraries are not inlined
        # by expand(), so retain the original bytes at the original path.
        if assets is not None and re.fullmatch(
            r"(?:tikz|pgf)library[\w.+-]+\.code\.tex", posixpath.basename(name)
        ) and not any(part.startswith(".") for part in name.split("/")):
            assets[name] = raw
        files[name] = _decode_tex(raw).replace("\r\n", "\n").replace("\r", "\n")

    if data.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if len(archive.filelist) > 2000:
                raise SourceError("paper_limit")
            for info in archive.infolist():
                if wanted(info.filename):
                    if info.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED) or info.flag_bits & 1:
                        raise SourceError("paper_invalid")
                    with archive.open(info) as stream:
                        add(info.filename, stream)
    else:
        try:
            archive = tarfile.open(fileobj=io.BytesIO(data), mode="r:")
        except tarfile.ReadError:
            add("main.tex", io.BytesIO(data))
        else:
            with archive:
                for index, info in enumerate(archive):
                    if index >= 2000:
                        raise SourceError("paper_limit")
                    if info.isfile() and wanted(info.name):
                        with archive.extractfile(info) as stream:
                            add(info.name, stream)
    return files


_INCLUDE = re.compile(
    r'(?<!\\)\\(?:(?:input|include|subfile)\s*\{([^{}]+)\}|input(?:\s*"([^"\n]+)"|\s+([^\s{}\\"]+)))'
)
_IMPORT = re.compile(r"(?<!\\)\\(sub)?(?:import|inputfrom)\*?\s*\{([^{}]*)\}\s*\{([^{}]+)\}")
_GRAPHIC = re.compile(r"(?<!\\)(\\includegraphics\*?\s*(?:\[[^\]]*\]\s*)?)\{([^{}]+)\}")
_BEGIN = re.compile(r"\\begin\s*\{document\}")
_END = re.compile(r"\\end\s*\{document\}")
_SUBFILE = re.compile(r"\\documentclass\s*(?:\[[^\]]*\]\s*)?\{subfiles\}")
_LITERAL_ENVS = r"verbatim\*?|lstlisting|minted|Verbatim"
_TEX_TOKEN = re.compile(
    r"\\begin\{("
    + _LITERAL_ENVS
    + r")\}.*?(?:\\end\{\1\}|\Z)"
    r"|\\verb\*?([^\sA-Za-z])[^\n]*?\2|\\[\\%]|%[^\n]*|\\endinput\b.*\Z",
    re.S,
)


_NATIVE_TOKEN = re.compile(_TEX_TOKEN.pattern.replace(r"%[^\n]*", r"%[^\n]*\n?"), re.S)


_PATH_DEF = re.compile(
    r"\\(?:(?:newcommand|renewcommand|providecommand)\*?\s*\{\\([A-Za-z]+)\}\s*(?:\[([12])\])?"
    r"|def\s*\\([A-Za-z]+)(#1(?:#2)?)?)\s*\{([\w ./+#\\-]{1,250})\}"
)
_PATH_CMD = re.compile(r"\\([A-Za-z]+)")
_PATH_USE = re.compile(
    r"(\\(?:input|include|subfile|includegraphics|addbibresource|bibliography|(?:sub)?import)"
    r"\*?\s*(?:\[[^\]]*\]\s*)?)\{((?:[^{}]|\{[^{}]*\})*)\}"
)
_PATH_COMPONENT = re.compile(r"\{([\w ./+-]{1,180})\}")


def resolve_paths(text, inherited):
    """Expand only literal path templates. Never run or interpret TeX."""
    definitions = dict(inherited)
    events = iter(_PATH_DEF.finditer(text))
    event = next(events, None)
    budget = MAX_TEXT

    def resolve(match):
        nonlocal event, budget
        while event and event.start() < match.start():
            name = event[1] or event[3]
            definitions[name] = (int(event[2] or len(event[4] or "") // 2), event[5])
            event = next(events, None)
        path = match[2]
        if "\\" not in path:
            return match[0]
        is_structural = bool(re.match(r"\\(?:input|include|subfile|(?:sub)?import)\b", match[1]))
        for _ in range(16):
            cmd = _PATH_CMD.search(path)
            if not cmd:
                break
            if cmd[1] not in definitions:
                if is_structural:
                    raise SourceError("paper_import_path")
                return match[0]
            arity, value = definitions[cmd[1]]
            pos = cmd.end()
            for arg in range(1, arity + 1):
                atom = _PATH_COMPONENT.match(path, pos)
                if not atom:
                    if is_structural:
                        raise SourceError("paper_import_path")
                    return match[0]
                value = value.replace("#" + str(arg), atom[1])
                pos = atom.end()
            path = path[: cmd.start()] + value + path[pos:]
            if len(path) > 512:
                raise SourceError("paper_limit")
        if not re.fullmatch(r"[\w ./,+-]+", path):
            if is_structural:
                raise SourceError("paper_import_path")
            return match[0]
        clean_name(path)
        budget -= len(path)
        if budget < 0:
            raise SourceError("paper_limit")
        return match[1] + "{" + path + "}"

    text = _PATH_USE.sub(resolve, text)
    return text, definitions


def _complete_root(roots, files, native):
    """Only disambiguate small projects with demonstrably missing includes."""
    if len(roots) > 4:
        return None
    selected = None
    for name in roots:
        try:
            expand(files, native=native, main=name)
        except SourceError as exc:
            if str(exc) == "paper_include":
                continue
            return None
        if selected is not None:
            return None
        selected = name
    return selected


def expand(files, root_out=None, *, native=False, main=None):
    # Never follow example commands in listings. NUL cannot occur in the
    # decoded source. Charge expansion against original sizes before masking.
    literals = []

    def mask(match):
        if match[0].startswith(("%", r"\endinput")):
            return ""
        if match[0] in (r"\%", r"\\"):
            return match[0]
        literals.append(match[0])
        return f"\x00{len(literals) - 1}\x00"

    # In native mode a comment consumes its line ending. Leaving it in an
    # alignment or author block may manufacture an illegal paragraph break.
    token = _NATIVE_TOKEN if native else _TEX_TOKEN
    sources = {name: token.sub(mask, text) for name, text in files.items()}
    roots = [name for name, text in sources.items() if _BEGIN.search(text)]
    declared = getattr(files, "entries", [])
    roots = [r for r in roots if r not in getattr(files, "excluded", set())]
    if declared:
        if any(r not in roots for r in declared):
            raise SourceError("paper_root")
        roots = list(dict.fromkeys(declared))
    elif len(roots) > 1:
        roots = [n for n in roots if not _SUBFILE.search(sources[n])] or roots
    if main is not None:
        if main not in roots:
            raise SourceError("paper_root")
        roots = [main]
    if len(roots) > 1:
        selected = None if declared else _complete_root(roots, files, native)
        if not selected:
            raise RootChoice(roots, files=files)
        roots = [selected]
    if not roots:
        if not files and any(g.lower().endswith(".pdf") for g in getattr(files, "graphics", set())):
            raise SourceError("paper_pdf_only")
        if any(
            re.search(r"\\(?:bye\b|input\s+(?:harvmac|phyzzx|amstex)\b|documentstyle\s*\{amsppt\})", text)
            for text in sources.values()
        ):
            raise SourceError("paper_plain_tex")
        raise SourceError("paper_root")
    root = roots[0]
    if root_out is not None:
        root_out.append(root)
    budget = MAX_TEXT
    calls = 0

    root_dir = posixpath.dirname(root)
    graphics = getattr(files, "graphics", set())
    known_assets = getattr(files, "asset_names", set())
    system_tex_inputs = {
        "epsf",
        "epsf.tex",
        "epsf.sty",
        "psfig",
        "psfig.tex",
        "psfig.sty",
        "xy",
        "xy.tex",
        "amssym",
        "amssym.def",
        "amssym.tex",
        "aas_macros",
        "aas_macros.sty",
        "binhex",
        "binhex.tex",
    }

    def literal_path(base, path):
        # These strings can be written back to the TeX program. Never expand
        # macros, absolute paths or dynamic arguments while resolving imports.
        if not re.fullmatch(r"[\w ./+-]+", path) or path.startswith("/"):
            raise SourceError("paper_import_path")
        return clean_name(posixpath.join(base, path))

    def read(name, stack, import_dir=None, inherited=()):
        nonlocal budget, calls
        calls += 1
        if name in stack or len(stack) >= 24 or calls > 500:
            raise SourceError("paper_limit")
        budget -= len(files[name])
        if budget < 0:
            raise SourceError("paper_limit")
        source = sources[name]
        begin = _BEGIN.search(source)
        if begin:
            end = _END.search(source, begin.end())
            if not end:
                raise SourceError("paper_invalid")
            # A subfiles project may have a standalone preamble per chapter.
            # Ignore stale commands after the closing document marker.
            source = source[begin.end() : end.start()] if stack else source[: end.end()]

        source, definitions = resolve_paths(source, inherited)

        def imported(match):
            base = import_dir if match[1] and import_dir is not None else root_dir
            folder = literal_path(base, match[2].strip() or ".")
            filename = match[3].strip()
            child = literal_path(folder, filename if filename.endswith(".tex") else filename + ".tex")
            if child not in files:
                raise SourceError("paper_import_path")
            return "\n\n" + read(child, stack + (name,), folder, definitions) + "\n\n"

        def graphic(match):
            nonlocal budget
            filename = match[2].strip()
            path = literal_path(import_dir, filename)
            if not any(path + ext in graphics for ext in ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps")):
                return match[0]  # Fall back to the original document's search path.
            rel = posixpath.relpath(path, root_dir or ".")
            if rel.startswith("../"):
                raise SourceError("paper_import_path")
            budget -= max(0, len(rel) - len(filename))
            if budget < 0:
                raise SourceError("paper_limit")
            return match[1] + "{" + rel + "}"

        def include(match):
            rel = (match[1] or match[2] or match[3]).strip().strip('"').replace("\\", "/")
            if not rel or rel.startswith("/") or ":" in rel:
                raise SourceError("paper_invalid")
            candidates = [rel] if rel.lower().endswith(".tex") else [rel + ".tex", rel]
            if import_dir is not None:
                for cand_rel in candidates:
                    child = literal_path(import_dir, cand_rel)
                    if child in files:
                        return "\n\n" + read(child, stack + (name,), import_dir, definitions) + "\n\n"
            for parent in (root, name):
                for cand_rel in candidates:
                    path = posixpath.normpath(posixpath.join(posixpath.dirname(parent), cand_rel))
                    if parent != name and path.startswith("../"):
                        continue
                    child = clean_name(path)
                    if child in files:
                        return "\n\n" + read(child, stack + (name,), inherited=definitions) + "\n\n"
                    if child in known_assets:
                        return match[0]
            if posixpath.basename(rel).lower() in system_tex_inputs:
                return match[0]
            raise SourceError("paper_include")

        if import_dir is not None:
            source = _GRAPHIC.sub(graphic, source)
        source = _IMPORT.sub(imported, source)
        return _INCLUDE.sub(include, source)

    body = read(root, ())
    # import changes the search path for nested input and graphics. Flattening
    # it like an input can silently lose entire chapters or link wrong images.
    if re.search(r"(?<!\\)\\(?:sub)?(?:import|inputfrom|includefrom)\*?\s*\{", body):
        raise SourceError("paper_import_path")
    return re.sub(r"\x00(\d+)\x00", lambda m: literals[int(m[1])], body)


# Keep environments outside translated prose. Do not interpret user macros.
_KEEP = re.compile(
    r"\\begin\{("
    + DISPLAY_ENVS
    + "|"
    + _LITERAL_ENVS
    + r"|figure\*?|table\*?|tabular\*?|tabularx|longtable|tikzpicture|algorithm\*?|algorithmic|thebibliography)\}"
    r".*?(?:\\end\{\1\}|\Z)|(?<!\\)\\\[.*?(?:\\\]|\Z)|(?<!\\)\$\$.*?(?:\$\$|\Z)",
    re.S,
)
_KEEP_V4 = re.compile(
    r"(?P<inline>(?<!\\)\$(?:\\.|[^$\\\n])+\$)"
    r"|\\begin\{("
    + DISPLAY_ENVS
    + "|"
    + _LITERAL_ENVS
    + r"|figure\*?|table\*?|wrapfigure\*?|wraptable\*?|sidewaysfigure\*?|sidewaystable\*?"
    r"|tabular\*?|tabularx|tabulary|longtable|supertabular"
    r"|tikzpicture|algorithm\*?|algorithm2e\*?|algocf\*?|algorithmic|thebibliography)\}"
    r".*?(?:\\end\{\2\}|\Z)|(?<!\\)\\\[.*?(?:\\\]|\Z)|(?<!\\)\$\$.*?(?:\$\$|\Z)",
    re.S,
)


def iter_keep_v4(tex: str, lo: int = 0, hi: int | None = None, pattern: re.Pattern[str] = _KEEP_V4):
    end = len(tex) if hi is None else hi
    for match in pattern.finditer(tex, lo, end):
        if match.groupdict().get("inline") is None:
            yield match
# Legacy 3-level nested group for slot_version <= 3, and 5-level for slot_version >= 4.
_GROUP_TEXT = r"(?:[^{}\\]|\\.)*"
for _ in range(3):
    _GROUP_TEXT = r"(?:[^{}\\]|\\.|\{" + _GROUP_TEXT + r"\})*"
_GROUP_TEXT_V4 = _GROUP_TEXT
for _ in range(2):
    _GROUP_TEXT_V4 = r"(?:[^{}\\]|\\.|\{" + _GROUP_TEXT_V4 + r"\})*"
_ARG = r"\*?(?:\[[^]]*\])?\s*\{(" + _GROUP_TEXT + r")\}"
_ARG_V4 = r"\*?(?:\[[^]]*\])?\s*\{(" + _GROUP_TEXT_V4 + r")\}"
_TITLE = re.compile(r"\\title" + _ARG)
_TITLE_V4 = re.compile(r"\\title" + _ARG_V4)
_HEADING = re.compile(r"\\(chapter|section|subsection|subsubsection|paragraph)" + _ARG)
_HEADING_V4 = re.compile(
    r"\\(part|chapter|section|subsection|subsubsection|paragraph|subparagraph)" + _ARG_V4
)
_EMPHASIS = re.compile(INLINE_TEX + r"|\\(?:textit|textbf|emph|texttt)\{(?P<plain>[^{}]*)\}")


def _strip_emphasis(text):
    return _EMPHASIS.sub(lambda m: m["plain"] if m["plain"] is not None else m[0], text)


def markdown(tex):
    head, body = _BEGIN.split(tex, maxsplit=1)
    end = re.search(r"\\end\s*\{document\}\s*\Z", body)
    if not end:
        raise SourceError("paper_invalid")
    body = body[: end.start()]
    title = _TITLE_V4.search(head)
    output = ["# " + " ".join(_strip_emphasis(title[1]).split())] if title else []

    def prose(text):
        text = re.sub(r"\\(?:maketitle|(?:begin|end)\{(?:abstract|itemize|enumerate|document)\})", "\n\n", text)
        text = re.sub(r"\\(?:pagebreak|newpage|clearpage|cleardoublepage)\b(?:\[[0-4]\])?", "\n\n", text)
        text = re.sub(r"\\item\b", "\n\n", text)
        # Presentation commands in front matter are not translation units.
        text = re.sub(r"\\(?:begin|end)\{center\}|\\color\{[a-zA-Z]+\}|\\(?:large|Large|normalsize|centering)\b", "", text)
        text = re.sub(r"\\(?:bibliography(?:style)?|maketitle)\{[^{}]*\}", "", text)
        text = _strip_emphasis(text)
        levels = ["part", "chapter", "section", "subsection", "subsubsection", "paragraph", "subparagraph"]
        text = _HEADING_V4.sub(
            lambda m: "\n\n" + "#" * min(6, levels.index(m[1]) + 2) + " " + m[2] + "\n\n",
            text,
        )
        output.extend(" ".join(p.split()) for p in re.split(r"\n\s*\n", text) if p.strip())

    cursor = 0
    for match in iter_keep_v4(body):
        prose(body[cursor : match.start()])
        raw = match[0]
        env_name = match[2]
        closing = r"\end{" + env_name + "}" if env_name else (r"\]" if raw.startswith(r"\[") else "$$")
        if len(raw) < 4 or not raw.endswith(closing):
            raise SourceError("paper_invalid")
        if env_name and not re.fullmatch(DISPLAY_ENVS, env_name):
            fence = "\x60" * (1 + max([2] + [len(s) for s in re.findall(r"\x60+", raw)]))
            raw = fence + "latex\n" + raw + "\n" + fence
        output.append(raw)
        cursor = match.end()
    prose(body[cursor:])
    return "\n\n".join(output)


@dataclass(frozen=True)
class Paper:
    name: str
    markdown: str
    archive: bytes = field(default=b"", repr=False)

    main: str | None = None
    slot_version: int = 5

    def excerpt(self, count):
        parts = []
        for passage in passages(self.markdown, slot_version=self.slot_version):
            if passage.prompt:
                if count == 0:
                    return Paper(self.name + "-sample", "\n\n".join(parts), self.archive, self.main, self.slot_version)
                count -= 1
            parts.append(passage.block.source)
        return self

    def preview(self):
        return {
            "name": self.name,
            "native": bool(self.archive),
            "preview": self.markdown[:4000],
            "passages": sum(bool(p.prompt) for p in passages(self.markdown, slot_version=self.slot_version)),
            "blocks": sum(1 for _ in blocks(self.markdown)),
            "length": len(self.markdown),
        }


def import_paper(body):
    if body.get("arxiv"):
        identifier = arxiv_id(str(body["arxiv"]))
        data = download(identifier)
        name = "arxiv-" + identifier.replace("/", "-")
    else:
        content = body.get("content")
        if not isinstance(content, str) or len(content) > MAX_UPLOAD * 4 // 3 + 4:
            raise SourceError("paper_limit")
        try:
            data = base64.b64decode(content, validate=True)
        except (ValueError, binascii.Error):
            raise SourceError("paper_invalid") from None
        name = re.sub(r"[^\w.-]", "_", str(body.get("name") or "paper"))[:48]
        name = "tex-" + re.sub(r"(?i)(\.tar\.gz|\.tex|\.zip|\.tgz|\.tar)$", "", name)
    lead = data.lstrip()[:32]
    if lead.startswith(b"%PDF"):
        raise SourceError("paper_pdf_only")
    if lead.startswith((b"<!DOCTYPE", b"<html", b"<HTML")):
        raise SourceError("paper_root")
    try:
        files = tex_files(data)
        root = []
        # Expand once in native mode first; fall back to non-native markdown only for documentclass-less fragments.
        original = expand(files, root, native=True, main=body.get("main"))
        native = bool(re.search(r"\\document(?:class|style)\b", original))
        if native:
            # Validate unclosed keep blocks before building native slots.
            head_end = _BEGIN.search(original)
            if not head_end:
                raise SourceError("paper_invalid")
            doc_end = re.search(r"\\end\s*\{document\}\s*\Z", original[head_end.end() :])
            if not doc_end:
                raise SourceError("paper_invalid")
            doc_body = original[head_end.end() : head_end.end() + doc_end.start()]
            for match in iter_keep_v4(doc_body):
                raw = match[0]
                env_name = match[2]
                closing = r"\end{" + env_name + "}" if env_name else (r"\]" if raw.startswith(r"\[") else "$$")
                if len(raw) < 4 or not raw.endswith(closing):
                    raise SourceError("paper_invalid")
            from .paper_native import native_markdown

            result = native_markdown(original)
            if r"\includepdf" in original and not any(p.prompt for p in passages(result)):
                raise SourceError("paper_pdf_only")
        else:
            tex = expand(files, main=root[0])
            result = markdown(tex)
    except SourceError:
        raise
    except (ValueError, OSError, EOFError, zipfile.BadZipFile, tarfile.TarError, zlib.error):
        raise SourceError("paper_invalid") from None
    if not result.strip() or len(result) > MAX_TEXT:
        raise SourceError("paper_invalid")
    return Paper(name, result, data if native else b"", root[0])
