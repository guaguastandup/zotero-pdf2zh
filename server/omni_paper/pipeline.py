"""Durable native translation. One active document, bounded concurrent passages."""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import nullcontext, AsyncExitStack
import csv
import io
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time

from .markdown_translator import MarkdownTranslateError, _resolve_chat_url, chat_body
from .network import CONNECT_FAILURES, Quota, options, parameters, send
from .paper_markdown import passages
from .paper_native import (
    LAYOUT_SKIP,
    preserved_slots,
    NativeReply,
    compile_project,
    package_for,
    prepare_declared,
    prepare_missing,
    project,
    project_zip,
)
from .paper_source import SourceError
from .storage import Store, digest, usage

log = logging.getLogger(__package__ + ".local")
ACTIVE = ("queued", "running", "pausing", "compiling", "stopping")


def missing_file(exc):
    match = re.search(r"reason=missing ([A-Za-z0-9_.-]{1,90})$", getattr(exc, "detail", ""))
    return match[1] if match else None


def _repair_pdf_asset(files: dict[str, bytes], rel_path: str) -> bool:
    """Rebuild malformed xref/trailer tables in legacy embedded PDF figures on demand."""
    import io
    import posixpath

    norm = posixpath.normpath(rel_path.lstrip("./"))
    candidates = [k for k in files if k == norm or k.endswith("/" + norm) or posixpath.basename(k) == posixpath.basename(norm)]
    if not candidates:
        return False
    repaired = False
    try:
        import pypdf
    except ImportError:
        return False
    for key in candidates:
        raw = files.get(key)
        if not raw or not raw.lstrip().startswith(b"%PDF"):
            continue
        try:
            reader = pypdf.PdfReader(io.BytesIO(raw), strict=False)
            if reader.is_encrypted or not reader.pages:
                continue
            writer = pypdf.PdfWriter()
            for page in reader.pages:
                writer.add_page(page)
            out = io.BytesIO()
            writer.write(out)
            data = out.getvalue()
            if data.startswith(b"%PDF-") and data != raw:
                files[key] = data
                repaired = True
        except Exception:
            continue
    return repaired


def _compile_with_packages(main, files, check, job_tag, *, engine="xelatex"):
    attempted = set()
    repaired_pdfs = set()
    numeric = b"\\PassOptionsToPackage{numbers}{natbib}\n"
    kw = {"engine": engine} if engine != "xelatex" else {}
    while True:
        try:
            return compile_project(main, files, check, defer_missing=True, **kw)
        except RuntimeError as failure:
            detail = getattr(failure, "detail", "")
            # natbib explicitly asks to continue in numeric mode when a
            # supplied numeric .bbl cannot support author-year citations.
            if detail.endswith("reason=natbib_numeric") and not files[main].startswith(numeric):
                files[main] = numeric + files[main]
                log.info("task=%s retrying incompatible natbib bibliography with numeric citations", job_tag)
                check()
                continue
            bad_pdf = re.search(r"reason=badpdf ([A-Za-z0-9_./+-]{1,160}\.pdf)$", detail, re.I)
            if bad_pdf and bad_pdf[1] not in repaired_pdfs and len(repaired_pdfs) < 16:
                repaired_pdfs.add(bad_pdf[1])
                if _repair_pdf_asset(files, bad_pdf[1]):
                    log.info("task=%s repaired malformed PDF figure %s, retrying compilation", job_tag, bad_pdf[1])
                    check()
                    continue
            missing = missing_file(failure)
            if not missing:
                raise
            if missing in attempted:
                reason = "unresolved"
            elif len(attempted) >= 32:
                reason = "limit"
            elif os.getenv("OMNI_TEX_AUTO") == "0":
                reason = "disabled"
            elif not package_for(missing):
                reason = "unknown"
            elif not prepare_missing(missing, check):
                reason = "install_failed"
            else:
                reason = None
            if reason:
                failure.package_issue = reason
                if getattr(failure, "deferred_container", False):
                    check()
                    try:
                        return compile_project(main, files, check, **kw)
                    except RuntimeError as fallback:
                        if missing_file(fallback) == missing:
                            fallback.package_issue = reason
                        raise
                raise
            attempted.add(missing)
            log.info("task=%s prepared %s, retrying compilation", job_tag, missing)
            check()


def _typeset_with_fallback(
    paper,
    completed,
    target: str,
    check,
    job_tag: str,
    *,
    preflight: bool = False,
    require_complete: bool = False,
    preferred_engine: str = "xelatex",
    font: str = "serif",
    bilingual: bool = False,
    initial_project: tuple[str, dict[str, bytes]] | None = None,
) -> tuple[str, dict[str, bytes], bytes, str]:
    """Compile with primary engine (XeLaTeX) first; automatically fall back to sandboxed LuaLaTeX + luatex85 on template incompatibility."""
    primary = preferred_engine if preferred_engine in ("xelatex", "lualatex") else "xelatex"
    if initial_project is not None:
        main, files = initial_project
    else:
        main, files = project(
            paper,
            completed,
            target,
            require_complete=require_complete,
            preflight=preflight,
            font=font,
            bilingual=bilingual,
            engine=primary,
        )
    check()
    if preflight:
        prepare_declared(main, files, check)
    try:
        pdf = _compile_with_packages(main, files, check, job_tag, engine=primary)
        return main, files, pdf, primary
    except RuntimeError as primary_exc:
        # Only fall back to LuaLaTeX when XeLaTeX failed due to template/driver incompatibility
        # (never when a package file/font/runtime is missing or compilation timed out).
        if (
            primary != "xelatex"
            or os.getenv("OMNI_LUALATEX_FALLBACK") == "0"
            or str(primary_exc) != "native_compile_failed"
            or missing_file(primary_exc) is not None
        ):
            raise
        check()
        log.info("task=%s XeLaTeX failed (%s), retrying with sandboxed LuaLaTeX + luatex85", job_tag, getattr(primary_exc, "detail", "compile_failed"))
        try:
            lua_main, lua_files = project(
                paper,
                completed,
                target,
                require_complete=require_complete,
                preflight=preflight,
                font=font,
                bilingual=bilingual,
                engine="lualatex",
            )
            check()
            pdf = _compile_with_packages(lua_main, lua_files, check, job_tag, engine="lualatex")
            log.info("task=%s LuaLaTeX fallback succeeded", job_tag)
            return lua_main, lua_files, pdf, "lualatex"
        except (RuntimeError, TimeoutError, OSError) as lua_exc:
            if str(lua_exc) in ("native_compiler_unavailable", "native_lualatex_unsafe") or str(lua_exc).startswith("native_runtime_"):
                raise primary_exc from None
            # Keep the exported files from XeLaTeX while preserving the primary failure if LuaLaTeX also failed.
            raise primary_exc from lua_exc


class LocalModelError(Exception):
    """An actionable failure from the local runtime, without credentials."""


class Halt(Exception):
    pass


def parse_glossary_csv(content: str, target: str) -> list[list[str]]:
    if not isinstance(content, str) or not content.strip() or "\0" in content:
        raise ValueError("glossary")
    try:
        size = len(content.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise ValueError("glossary") from exc
    if size > 1024 * 1024:
        raise ValueError("glossary")
    cleaned = content.removeprefix("\ufeff")
    norm_target = str(target or "").strip().lower().replace("_", "-")
    pairs: list[list[str]] = []
    seen: set[tuple[str, str]] = set()
    try:
        reader = csv.DictReader(io.StringIO(cleaned, newline=""), strict=True)
        header = reader.fieldnames or []
        if not {"source", "target"}.issubset(header) or len(header) != len(set(header)):
            raise ValueError("glossary")
        has_rows = False
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError("glossary")
            src = row["source"].strip()
            tgt = row["target"].strip()
            if not src or not tgt:
                raise ValueError("glossary")
            has_rows = True
            row_lang = (row.get("tgt_lng") or "").strip().lower().replace("_", "-")
            if row_lang and norm_target and row_lang != norm_target:
                continue
            key = (src, tgt)
            if key not in seen:
                seen.add(key)
                pairs.append([src, tgt])
    except csv.Error as exc:
        raise ValueError("glossary") from exc
    if not has_rows:
        raise ValueError("glossary")
    return pairs


def identity(api, source, target, glossary=None):
    if api.get("provider") == "pdf2zh_next":
        fields = api["credentials"]
        return digest("next-v1", api["service"], source, target, api["model"],
                      fields.get("apiUrl"), fields.get("extraData"), glossary or [])
    extra = parameters(api.get("extraData", {}))
    # A higher output allowance cannot change an already validated, complete reply.
    style = {
        "temperature": 0.2,
        **{k: v for k, v in extra.items() if not k.startswith("max")},
    }
    prompt = chat_body("", "", source, target, True, False, {})["messages"][0]["content"]
    terms = [[str(s), str(t)] for s, t in (glossary or []) if str(s).strip() and str(t).strip()]
    base_fields = (
        "hymt-v1" if api.get("provider") == "hymt-local" else "native-v2",
        prompt,
        source,
        target,
        _resolve_chat_url(api["apiUrl"]),
        api["model"].strip(),
        style,
    )
    return digest(*base_fields, terms) if terms else digest(*base_fields)


def accumulate(dst, counts):
    for name, value in counts.items():
        dst[name] = dst.get(name, 0) + value


class Engine:
    def __init__(self, directory=None, *, preflight=False):
        self.local_session = None
        self.preflight = preflight
        self.store = Store(directory or Path.home() / ".omni-paper")
        self.lock = threading.RLock()
        self.active = None
        self.signal = None
        self.quotas = {}
        self.fault = None

    def status(self, job):
        with self.lock:
            state = self.store.get(job)
            if state["state"] in ACTIVE and job != self.active:
                state.update(
                    state="interrupted",
                    error="storage" if job == self.fault else "restart",
                )
                self._recover(state)
                state.update(checkOnly=False, installing=False, preflight=False)
                if job != self.fault:
                    try:
                        self.store.save(state)
                    except sqlite3.Error:
                        pass
            elif job == self.active and self.signal and state["state"] in ACTIVE:
                state["state"] = "stopping" if self.signal == "stop" else "pausing"
            state["running"] = state["state"] in ACTIVE
            return state

    @staticmethod
    def _recover(state):
        uncertain = not state.get("localModel", False)
        for n in state["pending"]:
            state["issues"][str(n)] = dict(reason="unknown", uncertain=uncertain)
        state["pending"] = []

    def control(self, job, action, revision=None):
        with self.lock:
            if action not in ("stop", "pause") or self.active != job:
                raise ValueError("inactive")
            if revision is not None and self.store.get(job)["revision"] != revision:
                raise ValueError("stale")
            if action == "pause" and (self.store.get(job)["state"] == "compiling" or self.store.get(job).get("checkOnly")):
                raise ValueError("inactive")
            if self.signal != "stop":
                self.signal = action

    def create(
        self,
        paper,
        api,
        job,
        target="zh-CN",
        source="en",
        limit=0,
        skip=False,
        cfg=None,
        reference="",
        partial_project=False,
        glossary=None,
        font="serif",
        bilingual=False,
        allow_pdf_fallback=False,
        pdf_output=None,
        skip_references=False,
        skip_tables=False,
    ):
        with self.lock:
            if self.active:
                raise SourceError("paper_wait")
            if not paper.archive or type(limit) is not int or limit < 0:
                raise SourceError("paper_invalid")
            count = paper.preview()["passages"]
            if not count:
                raise SourceError("paper_invalid")
            terms = [
                [str(s).strip(), str(t).strip()]
                for s, t in (glossary or [])
                if str(s).strip() and str(t).strip()
            ]
            state = dict(
                job=job,
                started=time.time(),
                name=paper.name,
                main=paper.main,
                target=target,
                source=source,
                limit=limit,
                total=min(count, limit or count),
                full=count,
                model=api["model"],
                nextService=api.get("service") if api.get("provider") == "pdf2zh_next" else None,
                localModel=api.get("provider") == "hymt-local",
                reference=reference,
                partialProject=partial_project,
                allowPdfFallback=allow_pdf_fallback,
                font=font,
                pdfOutput=pdf_output,
                bilingual=pdf_output["kinds"] == ["bilingual"] if pdf_output else bilingual,
                slotVersion=paper.slot_version,
                preserve=preserved_slots(paper, skip_references, skip_tables),
                profile=identity(api, source, target, terms),
                parameters=parameters(api.get("extraData", {})),
                options=options(cfg or {}),
                skip=skip,
                state="queued",
                done=0,
                pending=[],
                issues={},
                files={},
                usage=usage(),
                run=usage(),
                revision=0,
                error=None,
            )
            if terms:
                state["glossary"] = terms
                state["glossaryCount"] = len(terms)
            self.store.save(state, paper=paper)
            self.active, self.signal, self.fault = job, None, None
            return state

    @staticmethod
    def can_recheck(state):
        # Old jobs only recorded the native error, without a preflight flag.
        return (
            not state.get("running") and not state.get("limit")
            and not state.get("compileOnly") and not state["done"]
            and state["usage"].get("requests") == 0
            and not state["issues"] and not state["pending"] and not state["files"]
            and (
                (state["state"] == "failed" and (state.get("error") or "").startswith("native_"))
                or (state["state"] == "paused" and state.get("checkedOnly") is True)
            )
        )

    def recover_original(self, job, revision, *, install=False, fallback=False):
        """Claim this revision before starting any external work, even setup."""
        with self.lock:
            if self.active:
                raise SourceError("paper_wait")
            state = self.status(job)
            if (type(revision) is not int or state["revision"] != revision
                    or not self.can_recheck(state) or self.store.completed(job)):
                raise ValueError("stale")
            state.pop("running", None)
            if fallback:
                if not state.get("allowPdfFallback"):
                    raise ValueError("stale")
                state.update(state="pdf_fallback", revision=revision + 1)
                self.store.save(state)
                return
            state.update(state="queued", revision=revision + 1, checkOnly=True,
                         installing=install, checkedOnly=False, preflightPassed=False,
                         run=usage())
            self.store.save(state)
            self.active, self.signal, self.fault = job, None, None

    def resume(self, job, api, revision, confirm=False, cfg=None):
        with self.lock:
            if self.active:
                raise SourceError("paper_wait")
            state = self.status(job)
            if state["revision"] != revision or state["state"] in (
                "complete",
                "sample",
                "pdf_fallback",
            ):
                raise ValueError("stale")
            if state["state"] == "review" and not confirm:
                raise ValueError("stale")
            if state["state"] == "compile_failed" or state.get("compileOnly"):
                state["compileOnly"] = True
            else:
                if not api or state["profile"] != identity(
                    api, state["source"], state["target"], state.get("glossary")
                ):
                    raise ValueError("profile")
                state["parameters"] = parameters(api.get("extraData", {}))
            if confirm:
                if state["state"] != "review":
                    raise ValueError("stale")
                state.pop("repair", None)
                state["issues"].clear()
            else:
                state["issues"] = {
                    k: v for k, v in state["issues"].items() if v["uncertain"]
                }
            state.update(
                checkOnly=False, checkedOnly=False, installing=False,
                missingFile=None,
                packageIssue=None,
                revision=revision + 1,
                font=(cfg or {}).get("font", state.get("font", "serif")),
                bilingual=(state["bilingual"] if state.get("pdfOutput") else
                           (cfg or {}).get("bilingual", state.get("bilingual", False))),
                state="queued",
                error=None,
                run=usage(),
                options=options(cfg or {}, state["options"]),
            )
            self.store.save(state)
            self.active, self.signal, self.fault = job, None, None

    def run(self, job, api, publish, progress=None, cancel=lambda: None, *, render_outputs=None):
        state = None
        try:
            state = self.store.get(job)
            paper = self.store.paper(state)

            def check():
                cancel()
                if self.signal == "stop":
                    raise Halt()

            # Join an already authorized installation. Never initiate a download
            # on startup, and never turn a layout check into a paid translation.
            active_setup = ("download", "extract", "fonts")
            joining = False
            if self.preflight and not state["limit"] and not state["done"] and not state.get("installing") and not state.get("compileOnly"):
                from .tex_setup import setup
                status = setup()
                if status["stage"] in active_setup:
                    joining = True
                    state.update(installing=True, checkOnly=True, checkedOnly=False)
                    self.store.save(state)
            if state.get("checkOnly"):
                check()
                if state.get("installing"):
                    from .tex_setup import setup
                    deadline = time.monotonic() + 1800
                    if not joining:
                        status = setup(True)
                    while status["stage"] in active_setup:
                        check()
                        if self.signal:
                            raise Halt()
                        if time.monotonic() >= deadline:
                            break
                        time.sleep(0.5)
                        status = setup()
                    check()
                    if status["stage"] != "ready":
                        state.update(state="failed", error="native_setup_failed")
                        return state
                    state["installing"] = False
                state.update(error=None, missingFile=None, packageIssue=None)
            state["state"] = "running"
            state["preflight"] = state.get("checkOnly", False) or (
                self.preflight
                and not state["limit"]
                and not state.get("compileOnly")
                and not (state.get("preflightPassed") and state["done"] > 0)
            )
            self.store.save(state)
            plan = state.get("pdfOutput")
            kinds = set(plan["kinds"]) if plan else set()
            needs_original = bool(kinds & {"dual", "dual-cut", "compare", "crop-compare"})
            original = None
            if state["preflight"]:
                log.info("task=%s checking original LaTeX before model requests", job[:8])
                try:
                    check()
                    _, files, original, chosen_engine = _typeset_with_fallback(
                        paper,
                        [],
                        state["target"],
                        check,
                        job[:8],
                        preflight=True,
                        font=state.get("font", "serif"), bilingual=state.get("bilingual", False),
                        preferred_engine=state.get("texEngine", "xelatex"),
                    )
                    del files
                    if not needs_original:
                        original = None
                    check()
                    state["preflightPassed"] = True
                    state["texEngine"] = chosen_engine
                except (OSError, RuntimeError) as exc:
                    code = str(exc)
                    code = code if code.startswith("native_") else "native_compile_failed"
                    log.warning(
                        "task=%s preflight failed: %s %s",
                        job[:8],
                        code,
                        getattr(exc, "detail", ""),
                    )
                    check()
                    state.update(state="failed", preflightPassed=False, error=code, missingFile=missing_file(exc),
                                 packageIssue=getattr(exc, "package_issue", None))
                    return state
                finally:
                    state["preflight"] = False
                    state["checkedAt"] = time.time()
                self.store.save(state)
                check()
                if self.signal:
                    raise Halt()
                log.info("task=%s preflight passed", job[:8])
            if state.get("checkOnly"):
                state.update(state="paused", checkedOnly=True)
                return state
            markdown, done = asyncio.run(
                self._translate(state, paper, api, progress, check)
            )
            check()
            if self.signal:
                raise Halt()
            if state["error"]:
                state["state"] = "failed"
            elif state["issues"]:
                state["state"] = "review"
            elif state["limit"]:
                state.update(state="sample", preview=markdown)
            else:
                if len(done) != state["full"]:
                    raise SourceError("paper_invalid")
                state["state"] = "compiling"
                self.store.save(state)
                preferred_eng = state.get("texEngine", "xelatex")
                if preferred_eng not in ("xelatex", "lualatex"):
                    preferred_eng = "xelatex"
                log.info("task=%s typesetting %d passages (engine=%s)", job[:8], len(done), preferred_eng)
                req_complete = not state.get("partialProject")
                main, files = project(
                    paper, done, state["target"], require_complete=req_complete, engine=preferred_eng, font=state.get("font", "serif"), bilingual=state.get("bilingual", False)
                )
                check()
                if self.signal:
                    raise Halt()
                result = {"markdown": markdown, "main": main}
                try:
                    main, files, pdf_bytes, chosen_engine = _typeset_with_fallback(
                        paper,
                        done,
                        state["target"],
                        check,
                        job[:8],
                        require_complete=req_complete,
                        font=state.get("font", "serif"),
                        bilingual=state.get("bilingual", False),
                        preferred_engine=preferred_eng,
                        initial_project=(main, files),
                    )
                    result["main"] = main
                    state["texEngine"] = chosen_engine
                    if not plan:
                        result["pdf"] = pdf_bytes
                    elif state["bilingual"]:
                        result["bilingual"] = pdf_bytes
                    else:
                        if needs_original and original is None:
                            # A resumed job no longer has its in-memory preflight PDF.
                            _, _, original, _ = _typeset_with_fallback(
                                paper, [], state["target"], check, job[:8], preflight=True,
                                preferred_engine=chosen_engine, font=state.get("font", "serif"),
                            )
                        check()
                        try:
                            result.update(render_outputs(plan, original, pdf_bytes, check))
                        except Halt:
                            raise
                        except Exception as exc:
                            log.warning("task=%s export failed: %s", job[:8], type(exc).__name__)
                            raise RuntimeError("native_export_failed") from exc
                        if "bilingual" in kinds:
                            check()
                            _, _, result["bilingual"], _ = _typeset_with_fallback(
                                paper, done, state["target"], check, job[:8], require_complete=req_complete,
                                preferred_engine=chosen_engine, font=state.get("font", "serif"), bilingual=True,
                            )
                except (OSError, RuntimeError, TimeoutError) as exc:
                    code = str(exc)
                    log.warning(
                        "task=%s typesetting failed: %s %s",
                        job,
                        code if code.startswith("native_") else type(exc).__name__,
                        getattr(exc, "detail", ""),
                    )
                    state["missingFile"] = missing_file(exc)
                    state["packageIssue"] = getattr(exc, "package_issue", None)
                    state["error"] = (
                        code if code.startswith("native_") else "native_compile_failed"
                    )
                with self.lock:
                    check()
                    result["zip"] = project_zip(files)
                    state["files"] = publish(result)
                    state["state"] = "compile_failed" if state["error"] else "complete"
        except Halt:
            self._recover(state)
            state["state"] = "stopped" if self.signal == "stop" else "paused"
        except Exception as exc:
            log.error("task=%s failure=%s", job[:8], type(exc).__name__)
            if state is None or isinstance(exc, (sqlite3.Error, OSError)):
                self.fault = job
                raise
            self._recover(state)
            state.update(
                state="failed",
                error=(
                    str(exc)
                    if isinstance(exc, LocalModelError)
                    else "source"
                    if isinstance(exc, SourceError)
                    else "internal"
                ),
            )
        finally:
            with self.lock:
                try:
                    if state and self.fault != job:
                        if state.get("checkOnly"):
                            state.update(checkOnly=False, installing=False)
                            if self.signal:
                                state.update(state="stopped", checkedOnly=False)
                        done_terminal = state["state"] in ("complete", "sample")
                        if done_terminal:
                            state.pop("glossary", None)
                        self.store.save(state, release=done_terminal)
                except sqlite3.Error:
                    self.fault = job
                    raise
                finally:
                    self.active = self.signal = None
        return state

    async def _translate(self, state, paper, api, progress, check):
        job = state["job"]
        cfg = state["options"]
        local_model = bool(state.get("localModel") or (api and api.get("provider") == "hymt-local"))
        pairs = list(passages(paper.markdown, slot_version=paper.slot_version))
        units = [p for p in pairs if p.prompt][: state["total"]]
        old = self.store.completed(job)
        rendered = {}
        waiting = deque()
        keys = {}
        groups = {}

        def count(**values):
            for stats in (state["usage"], state["run"]):
                accumulate(stats, values)

        def commit(n, text, reused=False, tokens=0):
            rendered[n] = NativeReply(units[n - 1], text)
            state["done"] = len(rendered)
            state["issues"].pop(str(n), None)
            if reused:
                count(reused=1, savedTokens=tokens)
            self.store.save(
                state,
                slot=(n, keys[n], text),
                cache=None if reused else (keys[n], text, tokens),
            )
            if progress:
                progress(state["done"], state["total"], "OmniPaper")

        preserved = set(state.get("preserve", ()))
        reused_slots = []
        for n, pair in enumerate(units, 1):
            check()
            key = keys[n] = digest(
                state["profile"], pair.block.kind, pair.prompt, pair.protected
            )
            if n in preserved or LAYOUT_SKIP.fullmatch(pair.block.source):
                rendered[n] = NativeReply(pair, pair.prompt, preserve=n in preserved)
                state["issues"].pop(str(n), None)
                continue
            if n in old and old[n][0] == key:
                rendered[n] = NativeReply(pair, old[n][1])
                continue
            if state.get("compileOnly"):
                raise SourceError("paper_invalid")
            cached = None if state["skip"] else self.store.lookup(key)
            if cached:
                rendered[n] = NativeReply(pair, cached[0])
                state["issues"].pop(str(n), None)
                count(reused=1, savedTokens=cached[1])
                reused_slots.append((n, key, cached[0]))
                continue
            if key not in groups:
                waiting.append(n)
                groups[key] = []
            groups[key].append(n)
        state["done"] = len(rendered)
        self.store.save(state, slots=reused_slots or None)
        if state["done"] and progress:
            progress(state["done"], state["total"], "OmniPaper")

        initial_done = state["done"]
        consecutive_failures = 0
        circuit_tripped = False

        def admission():
            check()
            if self.signal or state["error"] or circuit_tripped:
                raise Halt()

        dispatch = asyncio.Lock()

        async def translate_group(n):
            nonlocal consecutive_failures, circuit_tripped
            group = groups[keys[n]]
            if any(str(i) in state["issues"] for i in group):
                return
            pair = units[n - 1]
            body = chat_body(
                pair.prompt,
                api["model"],
                state["source"],
                state["target"],
                True,
                cfg["stream"],
                extra,
                glossary=state.get("glossary"),
            )
            for attempt in range(cfg["retries"] + 1):
                try:
                    async with dispatch:
                        entry = await quota.reserve(cfg, body, admission)
                except MarkdownTranslateError:
                    state["error"] = "budget"
                    return
                with self.lock:
                    admission()
                    state["pending"].append(n)
                    count(requests=1, retries=int(attempt > 0))
                    self.store.save(state)
                stats = usage()
                start = time.monotonic()
                issue = None
                try:
                    text = await asyncio.wait_for(
                        local_send(client, body, stats)
                        if local_send
                        else send(client, url, api.get("apiKey", ""), body, stats),
                        timeout=cfg["timeoutSec"],
                    )
                    log.info(
                        "task=%s passage=%d HTTP 200 · received=%d chars · %.2fs · tokens=%s",
                        job,
                        n,
                        len(text),
                        time.monotonic() - start,
                        stats.get("promptTokens", 0) + stats.get("completionTokens", 0)
                        if stats["reportedRequests"]
                        else "-",
                    )
                except asyncio.TimeoutError:
                    issue = MarkdownTranslateError("timeout", reason="timeout")
                    if state.get("nextService"):
                        # A timed-out worker is discarded, never read a late
                        # response as the translation of the next paragraph.
                        state["error"] = "timeout"
                except MarkdownTranslateError as exc:
                    issue = exc
                check()
                state["pending"].remove(n)
                count(**stats)
                if attempt and stats["reportedRequests"]:
                    count(
                        retryReportedRequests=stats["reportedRequests"],
                        retryTokens=stats.get("promptTokens", 0)
                        + stats.get("completionTokens", 0),
                    )
                tokens = stats.get("promptTokens", 0) + stats.get("completionTokens", 0)
                if stats["reportedRequests"]:
                    entry[1] = tokens
                if issue is None:
                    consecutive_failures = 0
                    for i in group:
                        commit(i, text, reused=i != n, tokens=tokens)
                    return
                reason, code = issue.reason, issue.status
                log.warning(
                    "task=%s passage=%d reason=%s http=%s elapsed=%.2fs attempt=%d",
                    job,
                    n,
                    reason,
                    code,
                    time.monotonic() - start,
                    attempt + 1,
                )
                if reason in ("auth", "quota", "rate"):
                    state["error"] = reason
                elif reason == "certificate":
                    state["error"] = "connect"
                elif code == 429 or reason in CONNECT_FAILURES:
                    delay = max(2**attempt, getattr(issue, "retry_after", 0))
                    quota.cooldown = max(quota.cooldown, time.monotonic() + delay)
                    self.store.save(state)
                    if attempt < cfg["retries"]:
                        continue
                    state["error"] = "rate" if code == 429 else "connect"
                elif code in (400, 401, 402, 403, 404, 422):
                    state["error"] = (
                        "auth"
                        if code in (401, 403)
                        else "quota"
                        if code == 402
                        else "http"
                    )
                unknown = (
                    not local_model
                    and reason not in ("auth", "quota")
                    and code not in (400, 401, 402, 403, 404, 422, 429)
                    and reason not in CONNECT_FAILURES
                )
                state["issues"][str(n)] = dict(
                    reason=reason, status=code, uncertain=unknown
                )
                consecutive_failures += 1
                if (
                    consecutive_failures >= 4 and state["done"] == initial_done
                ) or len(state["issues"]) >= 8:
                    circuit_tripped = True
                    if not state["error"] and local_model:
                        state["error"] = reason or "model"
                self.store.save(state)
                return

        async def worker():
            while waiting:
                try:
                    admission()
                    await translate_group(waiting.popleft())
                except Halt:
                    return

        if waiting:
            try:
                if getattr(self, "trial_transport", None) and not getattr(self, "_transport", None):
                    self._transport = self.trial_transport()
                import httpx
            except ImportError:
                state["error"] = "transport_missing"
                return "", []
            check()
            url = _resolve_chat_url(api["apiUrl"])
            extra = parameters(api.get("extraData", {}))
            quota = self.quotas.setdefault(digest(url), Quota())
            local = api.get("provider") == "hymt-local"
            if local and not self.local_session:
                raise LocalModelError("hymt_unavailable")
            # Do not load a model for preflight, cache hits or compilation-only retries.
            session = (
                self.local_session(
                    job,
                    {
                        **cfg,
                        "target": state["target"],
                        "glossary": state.get("glossary") or [],
                    },
                )
                if local
                else nullcontext()
            )
            async with AsyncExitStack() as stack:
                local_send = stack.enter_context(session)
                if state.get("nextService"):
                    if not getattr(self, "next_session", None):
                        raise LocalModelError("next_environment")
                    local_send = await stack.enter_async_context(
                        self.next_session(api, state["source"], state["target"], dict(cfg, job=job))
                    )
                async with httpx.AsyncClient(
                    timeout=cfg["timeoutSec"], follow_redirects=False, trust_env=not local
                ) as client:
                    tasks = [
                        asyncio.create_task(worker())
                        for _ in range(min(cfg["concurrency"], len(waiting)))
                    ]
                    try:
                        pending = set(tasks)
                        while pending:
                            check()
                            finished, pending = await asyncio.wait(
                                pending, timeout=0.1, return_when=asyncio.FIRST_COMPLETED
                            )
                            for task in finished:
                                task.result()
                    finally:
                        for task in tasks:
                            task.cancel()
                        await asyncio.gather(*tasks, return_exceptions=True)
        if state["error"] or state["issues"] or self.signal:
            return "", []
        ordered = [rendered[i] for i in range(1, len(units) + 1)]
        rows, i = [], 0
        for pair in pairs:
            if pair.prompt:
                if i >= len(ordered):
                    break
                rows.append(pair.block.source if ordered[i].preserve else pair.render(ordered[i].text))
                i += 1
            else:
                rows.append(pair.block.source)
        return "\n\n".join(rows) + "\n", ordered

    def close(self):
        self.store.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def translate(
        self,
        paper,
        *,
        llm_api,
        target="zh-CN",
        source="en",
        limit=0,
        ignore_cache=False,
        progress=None,
        cancel=lambda: None,
        qps=2,
        timeout_sec=600,
        stream=False,
        partial_project=False,
        **network,
    ):
        """Synchronous package interface. Incomplete work stays recoverable by job ID."""
        job = secrets.token_hex(20)
        cfg = options(dict(network, qps=qps, timeoutSec=timeout_sec, stream=stream))
        self.create(paper, llm_api, job, target, source, limit, ignore_cache, cfg, partial_project=partial_project)
        output = {}
        state = self.run(
            job, llm_api, lambda result: output.update(result) or {}, progress, cancel
        )
        if state["state"] == "sample":
            output["markdown"] = state["preview"]
        return dict(
            output,
            job=job,
            state=state["state"],
            issues=state["issues"],
            warning=state["error"],
            usage=dict(state["usage"], passages=state["total"]),
        )
