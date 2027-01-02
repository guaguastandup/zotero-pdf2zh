"""Opt-in, loopback-only OmniPaper extension to the local PDF2zh server."""

import asyncio
import atexit
from contextlib import contextmanager
import base64
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import secrets
import sys
import threading
import time
from urllib.parse import urlsplit

from flask import abort, request, send_file, jsonify

HERE = Path(__file__).resolve().parent
from omni_paper import Engine, RootChoice, SourceError, __version__, import_paper
from omni_paper.paper_source import download
from omni_paper.markdown_translator import MarkdownTranslateError, match_glossary_terms
from omni_paper.pipeline import parse_glossary_csv


from omni_paper.network import DEFAULTS, options
from omni_paper.paper_markdown import passages
import re
import sqlite3

SERVER_DEFAULTS = dict(DEFAULTS, qps=4, concurrency=4)

_MONITOR_LABELS = {
    "queued": "排队中",
    "running": "正在翻译",
    "pausing": "正在暂停",
    "paused": "已暂停",
    "stopping": "正在停止",
    "stopped": "已取消",
    "review": "部分请求待确认",
    "interrupted": "上次运行中断（可恢复）",
    "compiling": "正在排版编译 PDF",
    "complete": "已完成",
    "sample": "试译完成",
    "compile_failed": "译文已保存 · PDF 编译失败（可单独重试排版）",
    "failed": "运行失败",
}
_MONITOR_REASONS = {
    "auth": "API Key 无效或未授权",
    "quota": "账户余额或配额不足",
    "rate": "请求触发服务商限流（HTTP 429）",
    "timeout": "模型请求超时",
    "empty": "模型返回空内容",
    "stream": "流式响应中断",
    "length": "模型输出达到长度上限",
    "content_filter": "内容被模型服务拦截",
    "budget": "单段超出 TPM 预算",
    "connect": "无法连接模型服务",
    "connect_timeout": "连接模型服务超时",
    "dns": "无法解析模型服务域名",
    "tls": "TLS 握手失败",
    "tls_eof": "TLS 握手被中断",
    "certificate": "证书校验失败",
    "proxy": "代理连接失败",
    "refused": "模型端口拒绝连接",
    "network": "网络连接中断",
    "restart": "Server 重启中断，进度已保存",
    "storage": "磁盘写入失败",
    "transport_missing": "缺少 httpx 传输依赖",
    "hymt_memory": "本地混元可用内存不足",
    "hymt_unavailable": "本地混元未就绪",
    "hymt_runtime": "本地混元运行包下载失败",
    "hymt_dependency": "本地混元缺少系统内存检查依赖",
    "hymt_download": "本地混元模型或运行包下载失败",
    "hymt_verify": "本地混元文件校验失败",
    "hymt_storage": "本地混元存储空间不足或目录不可写",
    "hymt_start": "本地混元服务启动失败",
    "hymt_inference": "本地混元推理失败或输出不完整",
    "hymt_language": "本地混元暂不支持该目标语言",
    "hymt_stopped": "本地混元任务已停止",
    "native_compiler_unavailable": "未检测到本地 XeLaTeX 排版环境",
    "native_runtime_missing": "未检测到可用的本机 TeX 环境",
    "native_runtime_unavailable": "未检测到本机 TeX 环境",
    "native_runtime_remote": "仅支持本机 Docker 环境",
    "native_runtime_limit": "排版编译超出内存上限",
    "native_pdf_invalid": "编译未生成有效 PDF",
    "native_lualatex_unsafe": "源码包含非安全脚本，已阻止 LuaLaTeX 编译",
    "native_bwrap_userns": "Linux bubblewrap 用户命名空间受限",
    "native_cjk_missing": "缺少 xeCJK 中文排版宏包",
    "native_font_missing": "缺少所需字体",
    "native_eps_unavailable": "包含 EPS 插图，需安装 Ghostscript",
    "native_eps_failed": "EPS 插图转换失败",
    "native_biber_missing": "缺少 Biber 参考文献工具",
    "native_bibtex_missing": "缺少 BibTeX 参考文献工具",
    "native_bibliography_failed": "参考文献编译失败",
    "native_references_unresolved": "存在未解析的引用",
    "native_compile_failed": "LaTeX 编译失败",
    "native_timeout": "LaTeX 编译超时",
}


@contextmanager
def local_session(runtime, job, cfg):
    from omni_paper.network import send
    from omni_paper.pipeline import LocalModelError
    from utils.hymt_runtime import HyError
    from utils.hymt_translator import prompt
    from utils.task_manager import TaskCancelledError

    # Reuse an already-warm llama-server instance if it has >= requested slots,
    # avoiding a 1.9 GB model reload while pipeline.py still enforces cfg["concurrency"].
    req_workers = cfg["concurrency"]
    warm_key = getattr(runtime, "_key", None)
    if (
        getattr(runtime, "_env", None)
        and not getattr(runtime, "users", None)
        and isinstance(warm_key, tuple)
        and len(warm_key) >= 1
        and isinstance(warm_key[0], int)
        and warm_key[0] > req_workers
    ):
        req_workers = warm_key[0]

    try:
        with runtime.session(job, workers=req_workers, qps=cfg["qps"]) as env:
            scheduler = runtime.scheduler
            token = env["ZOTERO_HY_TICKET"]
            url = "http://127.0.0.1:" + env["ZOTERO_HY_PORT"] + "/v1/chat/completions"

            async def request(client, body, stats):
                # The scheduler is shared with pdf2zh_next. Never block the event loop
                # while another translation owns its slots.
                chunk = body["messages"][-1]["content"]
                terms = cfg.get("glossary") or []
                # Use the same marker convention as the local PDF translator. Do
                # not put a sample marker in the prompt: Hy-MT3 sometimes copies it.
                markers = "⟦KEEP_" in chunk and not re.search(r"\{v\d+\}", chunk)
                if markers:
                    matched = match_glossary_terms(chunk, terms)
                    term_prefix = (
                        "参考下面的翻译：\n"
                        + "\n".join(f"{s} 翻译成 {t}" for s, t in matched)
                        + "\n请严格采用所给术语。"
                        if matched
                        else ""
                    )
                    chunk = re.sub(r"⟦KEEP_(\d+)⟧", r"{v\1}", chunk)
                    instruction = (
                        term_prefix
                        + "请原样保留所有花括号及其中的编号。"
                        + prompt("", cfg["target"], [])
                        + chunk
                    )
                else:
                    instruction = prompt(chunk, cfg["target"], terms)
                body = dict(model="hymt3", messages=[dict(role="user", content=instruction)],
                            temperature=.7, top_p=.6, top_k=20, repeat_penalty=1.05,
                            max_tokens=4096, seed=433, stream=True)
                slot = scheduler.admit(token)
                pending = asyncio.create_task(asyncio.to_thread(slot.__enter__))
                try:
                    await asyncio.shield(pending)
                except asyncio.CancelledError:
                    def release(task):
                        if not task.cancelled() and task.exception() is None:
                            slot.__exit__(None, None, None)
                    pending.add_done_callback(release)
                    raise
                try:
                    reply = await send(client, url, env["ZOTERO_HY_AUTH"], body, stats)
                    if markers:
                        reply = re.sub(r"[{｛]\s*[vV]\s*(\d+)\s*[}｝]", r"⟦KEEP_\1⟧", reply)
                    scheduler.complete(len(reply))
                    return reply
                finally:
                    slot.__exit__(None, None, None)

            yield request
    except HyError as exc:
        if exc.reason == "MEMORY" and exc.memory is not None:
            from utils.hymt_runtime import _memory_report
            logging.getLogger("omni_paper.local").warning(
                "task=%s Hy-MT3 memory guard: %s", job[:8], _memory_report(exc.memory)
            )
        raise LocalModelError("hymt_" + exc.reason.lower()) from exc
    except (InterruptedError, TaskCancelledError) as exc:
        raise LocalModelError("hymt_stopped") from exc


PDF_EXPORTS = {
    "pdf": "translated.pdf", "bilingual": "bilingual.pdf",
    **{k: k + ".pdf" for k in ("LR_dual", "TB_dual", "mono-cut", "dual-cut", "compare", "crop-compare")},
}


def pdf_output(data):
    if "pdfOutput" not in data:
        return None  # Older clients and the standalone workbench request one PDF.
    plan = data["pdfOutput"]
    allowed = {"mono", "dual", "mono-cut", "dual-cut", "compare", "crop-compare", "bilingual"}
    kinds = plan.get("kinds") if isinstance(plan, dict) else None
    if (not isinstance(kinds, list) or not 1 <= len(kinds) <= len(allowed)
            or not all(isinstance(k, str) and k in allowed for k in kinds)
            or len(set(kinds)) != len(kinds) or plan.get("dualMode") not in ("LR", "TB")
            or type(plan.get("transFirst")) is not bool):
        raise ValueError("pdfOutput")
    output = dict(kinds=kinds, dualMode=plan["dualMode"], transFirst=plan["transFirst"])
    # Display metadata only. Never use this value for provider selection.
    service = plan.get("attachmentService")
    if isinstance(service, str) and re.fullmatch(r"[\w.+ -]{1,80}", service):
        output["attachmentService"] = service
    return output


def _local_tex_ready() -> bool:
    if sys.platform == "darwin":
        from omni_paper.paper_native import _discover_macos_tex

        return Path("/usr/bin/sandbox-exec").is_file() and _discover_macos_tex() is not None
    if sys.platform == "win32":
        from omni_paper.runtime import discover_windows_tex

        return discover_windows_tex() is not None
    if sys.platform.startswith("linux"):
        import shutil
        from omni_paper.runtime import _discover_linux_tex

        return bool(shutil.which("bwrap") and _discover_linux_tex()[0])
    return False


def register(app):
    root = Path(app.config.get("OMNI_DATA_DIR", HERE / ".omni-data"))
    engine = Engine(root, preflight=True)
    from utils import omni_next
    def resolve_next():
        if app.config.get("OMNI_NEXT_RUNTIME"):
            return app.config["OMNI_NEXT_RUNTIME"]()
        from utils.next_runtime import external_next_python
        return external_next_python(), os.environ.copy()

    engine.next_session = lambda *args: omni_next.session(resolve_next, *args, runtime=runtime)
    runtime = app.config.get("OMNI_HYMT")
    if runtime is not None:
        engine.local_session = lambda job, cfg: local_session(runtime, job, cfg)
    if app.config.get("OMNI_UPGRADE_TRIAL"):
        engine.trial_transport = _install_trial_transport
    app.extensions["omni_engine"] = engine
    store = engine.store
    app.extensions["omni_monitor"] = Monitor(engine)
    lock = threading.Lock()
    documents = {}
    # A restored job may never enter run(). Report it once per revision,
    # including after a Server restart, without logging every polling request.
    notice_lock = threading.Lock()
    announced = {}

    def report_checked(row):
        if not row.get("checkedOnly") or row["state"] != "paused":
            return False
        job = row["job"]
        with notice_lock:
            if announced.get(job) != row["revision"]:
                if len(announced) >= 128:
                    announced.pop(next(iter(announced)))
                announced[job] = row["revision"]
                log.info("task=%s 原文排版通过 · 已暂停 %d/%d · 请在 Zotero 中继续翻译",
                         job, row["done"], row["total"])
        return True

    settings = options(store.settings(), SERVER_DEFAULTS)
    outputs = Path(
        app.config.get("OMNI_OUTPUT_DIR", HERE / "translated" / "omni-paper")
    ).resolve()
    log = logging.getLogger("omni_paper.local")
    added_handlers = []
    if not log.handlers:
        try:
            (HERE / "logs").mkdir(exist_ok=True)
            sink = RotatingFileHandler(
                HERE / "logs" / "omni-paper.log",
                maxBytes=512_000,
                backupCount=2,
                encoding="utf-8",
                delay=True,
            )
        except OSError:
            sink = logging.StreamHandler()
        sink.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        try:
            from utils.logging_setup import SecretRedactingFilter

            sink.addFilter(SecretRedactingFilter())
        except ImportError:
            pass
        log.addHandler(sink)
        added_handlers.append(sink)
        if not app.config.get("OMNI_DATA_DIR"):
            fwd = ForwardLog()
            log.addHandler(fwd)
            added_handlers.append(fwd)
        log.propagate = False
        log.setLevel(logging.INFO)
    app.extensions["omni_log_handlers"] = added_handlers
    secret = secrets.token_urlsafe(32)

    # Pair only the current loopback listener. The plugin verifies proof before sending
    # any model credentials. Neither value is a model credential.
    pair = app.config.setdefault("OMNI_ZOTERO_PAIR", {})

    def local():
        client = request.headers.get("X-Omni-Client") == "zotero-pdf2zh"
        if client and (
            not pair
            or not secrets.compare_digest(
                request.headers.get("X-Omni-Session", "").encode(),
                pair["token"].encode(),
            )
        ):
            abort(403)
        if (
            request.remote_addr != "127.0.0.1"
            or request.host.split(":")[0] != "127.0.0.1"
            or (not client and request.headers.get("Sec-Fetch-Site") == "cross-site")
        ):
            abort(403)
        if client:
            if request.method == "POST" and not request.is_json:
                abort(403)
            request.max_content_length = 2 * 1024 * 1024
            return
        if request.method == "POST":
            if (
                request.headers.get("X-Paper") != secret
                or not request.is_json
                or request.headers.get("Origin", request.host_url.rstrip("/"))
                != request.host_url.rstrip("/")
            ):
                abort(403)
            request.max_content_length = 90 * 1024 * 1024

    @app.get("/api/omni-paper/session")
    def zotero_session():
        local()
        if not pair or request.headers.get("X-Omni-Client") != "zotero-pdf2zh":
            abort(403)
        response = jsonify(proof=pair["proof"], nextServices=True, pdfOutputs=True, paperPreferences=True)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/paper")
    def workbench():
        if (
            request.host.split(":")[0] == "localhost"
            and request.remote_addr == "127.0.0.1"
        ):
            from flask import redirect

            return redirect(
                "http://127.0.0.1:" + str(request.environ["SERVER_PORT"]) + "/paper"
            )
        local()
        response = app.response_class(
            (HERE / "omni_local.html")
            .read_text(encoding="utf-8")
            .replace("__SESSION__", secret),
            mimetype="text/html",
        )
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'self'; script-src 'nonce-"
                + secret
                + "'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
            }
        )
        return response

    @app.get("/api/omni-paper/status")
    def status():
        local()
        return jsonify(
            version=__version__,
            defaults=dict(settings),
            busy=bool(engine.active),
            active=engine.active,
        )

    def publish(result):
        key = secrets.token_hex(16)
        folder = outputs / key
        folder.mkdir(mode=0o700, parents=True)
        links = {}
        for kind, name in (
            ("markdown", "bilingual.md"),
            ("zip", "project.zip"),
            *PDF_EXPORTS.items(),
        ):
            if kind in result:
                body = result[kind]
                (folder / name).write_bytes(
                    body.encode() if isinstance(body, str) else body
                )
                links[kind] = "/paper/files/" + key + "/" + name
        log.info('输出已保存 · "%s"', folder)
        return links

    def run(job, api):
        start = time.monotonic()
        try:
            st = engine.status(job)
            log.info(
                "task=%s %s · %s · %d/%d 段 · timeout=%ds qps=%d concurrency=%d",
                job,
                "准备 TeX 环境" if st.get("installing") else "复检原文排版" if st.get("checkOnly")
                else "重新编译" if st.get("compileOnly") else "继续翻译" if st["revision"] else "开始任务",
                " ".join((str(st["name"]) + " · " + str(st["model"])).split())[:120],
                st["done"],
                st["total"],
                st["options"]["timeoutSec"],
                st["options"]["qps"],
                st["options"]["concurrency"],
            )

            from utils.cropper import Cropper
            progress = _PassageProgress(log, job)
            with progress.watch(engine):
                state = engine.run(job, api, publish, progress,
                                   render_outputs=Cropper().omni_outputs)
            if report_checked(state):
                return
            reason = state.get("error")
            log.log(
                logging.WARNING if reason else logging.INFO,
                "task=%s %s · %d/%d 段 · 本次请求 %d 次 · 用时 %.2fs",
                job,
                _MONITOR_LABELS.get(state["state"], state["state"]) +
                (" · " + _MONITOR_REASONS.get(reason, reason) if reason else ""),
                state["done"],
                state["total"],
                state["run"]["requests"],
                time.monotonic() - start,
            )
        except (OSError, sqlite3.Error):
            log.error("task=%s storage failure", job)

    def public(job):
        state = engine.status(job)
        if state.get("error") in (
            "native_compiler_unavailable", "native_runtime_missing", "native_runtime_unavailable", "native_setup_failed"
        ) and not state.get("running"):
            from omni_paper.tex_setup import setup
            stage = setup()["stage"]
            state["texSetup"] = (
                "ready"
                if stage not in ("download", "extract", "fonts") and _local_tex_ready()
                else stage
            )
        if state.get("installing"):
            from omni_paper.tex_setup import setup
            state["installation"] = setup()
        state["canRecheck"] = engine.can_recheck(state)
        state["canFallback"] = bool(state["canRecheck"] and state.get("allowPdfFallback"))
        state.pop("profile", None)
        terms = state.pop("glossary", None)
        if terms and "glossaryCount" not in state:
            state["glossaryCount"] = len(terms)
        return state

    def validate_api(api):
        if (
            not isinstance(api, dict)
            or any(
                not isinstance(api.get(k), str) for k in ("apiKey", "apiUrl", "model")
            )
            or not api["model"].strip()
        ):
            raise ValueError("api")
        url = urlsplit(api["apiUrl"])
        if (
            not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
            or not (
                url.scheme == "https"
                or (
                    url.scheme == "http"
                    and url.hostname in ("127.0.0.1", "localhost", "::1")
                )
            )
        ):
            raise ValueError("api")
        if url.scheme == "https" and not api["apiKey"].strip():
            raise ValueError("api")
        api["model"] = api["model"].strip()

    @app.post("/api/omni-paper/<action>")
    def handle(action):
        local()
        data = request.get_json()
        if not isinstance(data, dict):
            abort(400)
        job = data.get("job")
        if job is not None and (
            not isinstance(job, str) or not re.fullmatch("[a-f0-9]{40}", job)
        ):
            abort(400)
        try:
            if (
                action in ("clear", "pause", "stop", "passages", "resume", "result", "recheck", "pdf-fallback")
                and not job
            ):
                abort(400)
            if action in ("recheck", "pdf-fallback"):
                fallback = action == "pdf-fallback"
                engine.recover_original(job, data.get("revision"), fallback=fallback)
                if fallback:
                    return jsonify(public(job))
                threading.Thread(target=run, args=(job, None), daemon=True).start()
                return jsonify(job=job, revision=data["revision"] + 1, running=True), 202
            if action == "tex-setup":
                from omni_paper.tex_setup import setup
                if data.get("start") is True:
                    row = public(job) if job else {}
                    if not row.get("texSetup") or row["revision"] != data.get("revision"):
                        raise ValueError("stale")
                    if row["canRecheck"]:
                        engine.recover_original(job, data["revision"], install=True)
                        threading.Thread(target=run, args=(job, None), daemon=True).start()
                        return jsonify(job=job, revision=data["revision"] + 1, stage="checking"), 202
                    if row["state"] != "compile_failed" and not row.get("compileOnly"):
                        raise ValueError("stale")
                    if row["texSetup"] == "ready":
                        return jsonify(stage="ready")
                    return jsonify(setup(True))
                return jsonify(setup())
            if action == "delivery":
                if not job or request.headers.get("X-Omni-Client") != "zotero-pdf2zh":
                    abort(403)
                key = data.get("attachment")
                if not isinstance(key, str) or not re.fullmatch(r"(?:groups/[1-9][0-9]{0,15}/items/)?[A-Z0-9]{8}", key):
                    abort(400)
                with engine.lock:
                    row = store.get(job)
                    if row["state"] != "complete" or not row.get("files"):
                        abort(409)
                    if row.get("zoteroAttachment", "") != key:
                        row["zoteroAttachment"] = key
                        store.save(row)
                        log.info("task=%s 译文已回挂 Zotero", job)
                return jsonify(ok=True)
            if action == "result":
                row = public(job)
                report_checked(row)
                return jsonify(row)
            if action == "history":
                rows = []
                for saved in store.recent():
                    summary = {key: saved[key] for key in (
                        "job", "name", "model", "target", "done", "total", "state", "reference"
                    )}
                    service = ((saved.get("pdfOutput") or {}).get("attachmentService")
                               or saved.get("nextService")
                               or ("hymt-local" if saved.get("localModel") else None))
                    if service:
                        summary["attachmentService"] = service
                    rows.append(summary)
                for row in rows:
                    if row["state"] in (
                        "queued",
                        "running",
                        "pausing",
                        "stopping",
                        "compiling",
                    ):
                        row["state"] = engine.status(row["job"])["state"]
                return jsonify(jobs=rows, active=engine.active, cache=store.manage())
            if action == "clear" and job:
                return jsonify(cache=store.manage(job))
            if action == "passages":
                st = public(job)
                offset = data.get("offset", 0)
                if type(offset) is not int or offset < 0:
                    abort(400)
                if st["state"] == "sample":
                    return jsonify(text=st["preview"])
                paper = store.paper(st)
                done = store.completed(job)
                parts = []
                for n, pair in enumerate(
                    (p for p in passages(paper.markdown, slot_version=paper.slot_version) if p.prompt), 1
                ):
                    if n > min(offset + 10, st["total"]):
                        break
                    if n > offset:
                        text = (
                            pair.render(done[n][1]) if n in done else pair.block.source
                        )
                        parts.append(f"[{n}] {text}")
                return jsonify(text="\n\n".join(parts))
            if action in ("pause", "stop"):
                engine.control(job, action, data.get("revision"))
                return jsonify(public(job))
            if action == "settings":
                cfg = options(data, settings)
                store.settings(cfg)
                settings.update(cfg)
                return jsonify(defaults=cfg)
            if action not in ("translate", "resume", "preview", "select"):
                abort(404)
            with lock:
                return submit(action, data, job)
        except KeyError:
            return jsonify(error="missing"), 404
        except SourceError as exc:
            log.warning(
                "paper operation=%s source error=%s", action, type(exc).__name__
            )
            return jsonify(error=str(exc)), 409 if str(exc) == "paper_wait" else 400
        except (ValueError, MarkdownTranslateError) as exc:
            code = str(exc)
            return jsonify(
                error=code
                if code
                in (
                    "profile",
                    "stale",
                    "inactive",
                    "active",
                    "glossary",
                    "api",
                    "source",
                )
                else "settings"
            ), 400
        except (OSError, sqlite3.Error):
            return jsonify(error="storage"), 507

    def submit(action, data, job):
        if action in ("preview", "select"):
            for key, (expiry, _) in list(documents.items()):
                if expiry < time.monotonic() or (
                    action == "preview" and len(documents) >= 3
                ):
                    documents.pop(key)

            ticket = data.get("ticket", "")
            if not isinstance(ticket, str):
                abort(400)
            if action == "preview":
                if data.get("arxiv"):
                    from omni_paper.paper_source import arxiv_id

                    identifier = arxiv_id(str(data["arxiv"]))
                    log.info("正在获取 arXiv %s 的 LaTeX 源码", identifier)
                    data = dict(
                        name="arxiv-" + identifier.replace("/", "-") + ".zip",
                        content=base64.b64encode(download(identifier)).decode(),
                    )
                ticket = secrets.token_hex(20)
                log.info("正在解析 LaTeX 源码")
                documents[ticket] = time.monotonic() + 3600, data
            if ticket not in documents or documents[ticket][0] < time.monotonic():
                return jsonify(error="expired"), 410
            entry = documents[ticket][1]
            if action in ("preview", "select"):
                if action == "select":
                    if not isinstance(entry, dict) or not isinstance(
                        data.get("main"), str
                    ):
                        abort(400)
                    entry = dict(entry, main=data["main"])
                try:
                    paper = import_paper(entry)
                except RootChoice as choice:
                    return jsonify(ticket=ticket, roots=choice.roots)
                if not paper.archive:
                    return jsonify(error="paper_root"), 400
                documents[ticket] = time.monotonic() + 3600, paper
                return jsonify(ticket=ticket, main=paper.main, **paper.preview())
        api = data.get("api")
        if not isinstance(data.get("bilingual", False), bool):
            abort(400)
        if data.get("font", "serif") not in ("sans", "serif", "kai"):
            abort(400)
        previous = public(job) if action == "resume" else {}
        compile_only = previous.get("state") == "compile_failed" or previous.get("compileOnly")
        if data.get("compileOnly") and not compile_only:
            raise ValueError("stale")
        if compile_only:
            api = None
        else:
            if isinstance(api, dict) and api.get("provider") == "hymt-local":
                if runtime is None:
                    return jsonify(error="hymt_unavailable"), 503
                # Stable identity for the cache. The actual port and auth live only
                # inside local_session and are never supplied by the caller.
                api = dict(provider="hymt-local", apiUrl="http://127.0.0.1/omni-hymt",
                           apiKey="", model="Hy-MT3-1.8B-Q8_0", extraData={"temperature": .7, "top_p": .6})
            elif isinstance(api, dict) and api.get("provider") == "pdf2zh_next":
                if (action == "resume" and not previous.get("nextService")
                        and api.get("service") in ("opencode-go", "qwen-mt")):
                    # A previously started chat job must retain its original protocol.
                    api = dict(api, provider=None)
                    validate_api(api)
                else:
                    api = omni_next.normalize(api)
                    from utils.chat_providers import BASE
                    if api["service"] in BASE:
                        from utils.config import chat_limits
                        limits = options(data, settings)
                        qps, workers = chat_limits(api["service"], limits["qps"], limits["concurrency"])
                        data.update(qps=qps, concurrency=workers)
                    elif api["service"] == "hybrid-free":
                        from utils.config import hybrid_limits
                        limits = options(data, settings)
                        pool = hybrid_limits(data.get("hybridPool", {}), limits["qps"], limits["concurrency"])
                        if pool.pool_local and runtime is None:
                            raise SourceError("hymt_unavailable")
                        api["pool"] = pool
                        data.update(qps=pool.qps, concurrency=pool.pool_size)
            else:
                validate_api(api)
        if action == "translate":
            job = job or secrets.token_hex(20)
            try:
                existing = public(job)
            except KeyError:
                pass
            else:
                return jsonify(existing)
            ticket = data.get("ticket")
            if (
                not isinstance(ticket, str)
                or ticket not in documents
                or documents[ticket][0] < time.monotonic()
            ):
                return jsonify(error="expired"), 410
            entry = documents[ticket][1]
            if isinstance(entry, dict):
                abort(400)
            limit = data.get("limit", 3)
            target = data.get("target", "zh-CN")
            source = data.get("source", "en")
            if not isinstance(source, str) or not re.fullmatch(r"[a-zA-Z]{2,8}(?:[-_][a-zA-Z0-9]{1,8}){0,3}", source):
                abort(400)
            if (
                type(limit) is not int
                or limit not in (0, 3, 9)
                or target not in ("zh-CN", "zh-TW", "en", "fr", "de", "es", "ja", "ko", "it", "pt", "pt-BR", "nl", "sv")
            ):
                abort(400)
            raw_glossary = data.get("glossaryCsv")
            glossary = None
            if raw_glossary is not None:
                if not isinstance(raw_glossary, str):
                    abort(400)
                if raw_glossary.strip():
                    glossary = parse_glossary_csv(raw_glossary, target)
            if any(type(data[k]) is not bool for k in ("skipReferences", "translateTableText") if k in data):
                abort(400)
            engine.create(
                entry,
                api,
                job,
                target=target,
                source=source,
                skip_references=data.get("skipReferences") is True,
                skip_tables=data.get("translateTableText") is False,
                limit=limit,
                skip=data.get("ignoreCache") is True,
                cfg=options(data, settings),
                reference=entry.name,
                allow_pdf_fallback=data.get("allowPdfFallback") is True,
                pdf_output=pdf_output(data),
                glossary=glossary,
                font=data.get("font", "serif"),
                bilingual=data.get("bilingual", False),
            )
            # Release in-memory preview copy once persisted in SQLite.
            documents.pop(ticket, None)
        else:
            engine.resume(
                job, api, data.get("revision"), data.get("confirm") is True, data
            )
        if data.get("background") is True:
            threading.Thread(target=run, args=(job, api), daemon=True).start()
            return jsonify(job=job, running=True), 202
        run(job, api)
        state = public(job)
        return jsonify(state), 200 if state["state"] in ("sample", "complete") else 422

    @app.get("/paper/files/<key>/<name>")
    def output(key, name):
        local()
        if (
            len(key) != 32
            or any(c not in "0123456789abcdef" for c in key)
            or name not in ("bilingual.md", "project.zip", *PDF_EXPORTS.values())
        ):
            abort(404)
        path = outputs / key / name
        if (
            not path.is_file()
            or path.is_symlink()
            or path.resolve() != outputs.resolve() / key / name
        ):
            abort(404)
        return send_file(
            path, as_attachment=True, download_name="Omni-" + key[:6] + "-" + name
        )


class _PassageProgress:
    """Use committed passages (including cache hits), never HTTP request counts."""

    def __init__(self, log, job):
        self.log = log
        self.job = job
        self.last_bucket = -1
        self.next_refresh = 0.0
        self.last_update = time.monotonic()

    @contextmanager
    def watch(self, engine, interval=30):
        # Terminal feedback must not depend on a browser or plugin polling.
        finished = threading.Event()
        def monitor():
            while not finished.wait(interval):
                if time.monotonic() - self.last_update < interval:
                    continue
                try:
                    row = engine.status(self.job)
                except (KeyError, OSError, sqlite3.Error):
                    return
                if finished.is_set() or not row.get("running"):
                    return
                stage = ("准备 TeX 环境" if row.get("installing")
                         else "检查原文排版" if row.get("preflight") or row.get("checkOnly")
                         else _MONITOR_LABELS.get(row["state"], row["state"]))
                self.log.info("task=%s %s · %d/%d 段 · 等待返回 %d 段",
                              self.job, stage, row["done"], row["total"], len(row.get("pending", [])))
        worker = threading.Thread(target=monitor, daemon=True)
        worker.start()
        try:
            yield
        finally:
            finished.set()
            worker.join(timeout=1)

    def __call__(self, done, total, _stage):
        if total <= 0:
            return
        # A redirected terminal or a service log only needs milestones.
        bucket = done * 4 // total
        now = time.monotonic()
        if bucket == self.last_bucket and now < self.next_refresh:
            return
        self.last_update = now
        self.last_bucket = bucket
        self.next_refresh = now + (0.25 if getattr(sys.stdout, "isatty", lambda: False)() else 30)
        self.log.info("task=%s progress=%d/%d", self.job, done, total,
                      extra={"passage_progress": (done, total)})


class ForwardLog(logging.Handler):
    """Forward sanitized engine events through the same console/file logger as PDF2zh."""

    def emit(self, record):
        from utils.logging_setup import get_logger, task_log_context

        text = record.getMessage()
        match = re.search(r"\btask=([a-f0-9]{8}|[a-f0-9]{40})\b", text)
        # The original record (including the full job ID) stays in omni-paper.log.
        if match and match.start() == 0:
            text = text[match.end():].lstrip()
        text = {
            "checking original LaTeX before model requests": "正在检查原文排版（尚未请求翻译）",
            "preflight passed": "原文排版检查通过",
        }.get(text, text)
        if text.startswith("typesetting "):
            text = "正在编译译文 PDF · " + text
        level = record.levelno
        if level == logging.INFO and re.match(r"passage=\d+ HTTP 200\b", text):
            level = logging.DEBUG
        with task_log_context(match[1] if match else "-"):
            get_logger("omni_paper").log(
                level, "OmniPaper | %s", text,
                extra={"passage_progress": getattr(record, "passage_progress", None)},
            )


class Monitor:
    """Adapt the durable Omni journal to the existing monitor without copying source or credentials."""

    def __init__(self, engine):
        self.engine = engine
        self.store = engine.store

    def tasks(self, history=False):
        from datetime import datetime

        with self.store.lock:
            # The active list is polled once per second. Read only the recent rows.
            rows = self.store.db.execute(
                "SELECT meta, updated FROM jobs WHERE updated>=? ORDER BY updated DESC LIMIT 100",
                (0 if history else time.time() - 30,),
            ).fetchall()
            active = self.engine.active
            if active and not history:
                current = self.store.db.execute(
                    "SELECT meta,updated FROM jobs WHERE id=?", (active,)
                ).fetchone()
                if current and current not in rows:
                    rows.insert(0, current)

        def iso(ts):
            return datetime.fromtimestamp(ts).astimezone().isoformat()

        result = []
        for raw, updated in rows:
            row = json.loads(raw)
            job = row["job"]
            if row["state"] in (
                "queued",
                "running",
                "compiling",
                "pausing",
                "stopping",
            ):
                row = self.engine.status(job)
            running = row["state"] in (
                "queued",
                "running",
                "compiling",
                "pausing",
                "stopping",
            )
            if history and running:
                continue
            issue = next(iter(row["issues"].items()), (None, {}))
            status = {
                "complete": "success",
                "sample": "success",
                "compile_failed": "failed",
                "review": "failed",
                "interrupted": "failed",
                "stopped": "cancelled",
                "pdf_fallback": "cancelled",
                "stopping": "running",
                "pausing": "running",
                "compiling": "running",
            }.get(row["state"], row["state"])
            reason = issue[1].get("reason") or row["error"]
            fraction = f"{row['done']}/{row['total']}"
            stage_label = (
                "已选择 pdf2zh_next" if row["state"] == "pdf_fallback"
                else "正在准备排版环境" if row.get("installing")
                else "正在检查原文排版" if row.get("checkOnly")
                else "排版检查通过，等待继续翻译" if row.get("checkedOnly")
                else "正在试排原稿（未调用模型）"
                if row.get("preflight") and row["state"] == "running"
                else _MONITOR_LABELS.get(row["state"], row["state"])
            )
            message = f"OmniPaper · {fraction} · {stage_label}"
            if row.get("checkOnly") or row["state"] == "pdf_fallback":
                reason = None
            elif row.get("missingFile"):
                message += f" · 缺少宏包/文件 {row['missingFile']}"
            elif reason:
                message += f" · {_MONITOR_REASONS.get(reason, reason)}"
            if issue[0]:
                message += " · #" + issue[0]
            if issue[1].get("status"):
                message += " · HTTP " + str(issue[1]["status"])
            result.append(
                dict(
                    taskId=job,
                    engine="omni_paper",
                    service=row["model"],
                    model=row["model"],
                    fileName=row["name"],
                    startTime=iso(row.get("started", updated)),
                    endTime=None if running else iso(updated),
                    progress=min(
                        100 if status == "success" else 99,
                        int(100 * row["done"] / max(1, row["total"])),
                    ),
                    status=status,
                    active=running,
                    finished=not running,
                    message=message,
                    error=message if status == "failed" else None,
                    omniReason=reason,
                    omniState=row["state"],
                    omniRevision=row["revision"],
                )
            )
        return result

    def cancel(self, job):
        if not isinstance(job, str) or not re.fullmatch("[0-9a-f]{40}", job):
            return None
        try:
            self.engine.status(job)
        except KeyError:
            return None
        try:
            self.engine.control(job, "stop")
            return True
        except ValueError:
            return False

    def log(self, job):
        if not re.fullmatch("[0-9a-f]{40}", job):
            return None
        try:
            st = self.engine.status(job)
        except KeyError:
            return None
        lines = []
        for suffix in (".2", ".1", ""):
            try:
                with (HERE / "logs" / ("omni-paper.log" + suffix)).open(
                    encoding="utf-8", errors="replace"
                ) as fh:
                    lines.extend(
                        line.rstrip()
                        for line in fh
                        if "task=" + job + " " in line
                        or "task=" + job[:8] + " " in line
                    )
            except OSError:
                continue
        text = "\n".join(lines)
        report = (
            f"OmniPaper · {job[:8]} · {st['state']} · {st['done']}/{st['total']}\n"
            + text
        )
        return dict(
            status="success",
            taskId=job,
            active=st["running"],
            logText=text or report,
            reportText=report,
            lines=lines[-160:],
        )


def _install_trial_transport():
    """Older updaters launch the trial in the previous Python environment."""
    import importlib.util
    import shutil
    import subprocess
    import tempfile

    if importlib.util.find_spec("httpx") is not None:
        return None
    uv = shutil.which("uv")
    if not uv:
        raise ImportError("httpx")
    folder = tempfile.TemporaryDirectory(prefix="omni-http-", ignore_cleanup_errors=True)
    try:
        subprocess.run([uv, "pip", "install", "--python", sys.executable, "--target",
                        folder.name, "httpx>=0.27,<1"], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, timeout=45)
        sys.path.append(folder.name)
        return folder
    except (OSError, subprocess.SubprocessError):
        folder.cleanup()
        raise ImportError("httpx") from None


_WIN_CTRL_HANDLERS = []


def _configure_win32_console_kernel32(kernel32, handler_type):
    import ctypes

    kernel32.SetConsoleCtrlHandler.argtypes = [handler_type, ctypes.c_int]
    kernel32.SetConsoleCtrlHandler.restype = ctypes.c_int
    return kernel32


def _register_win_console_handler(on_close_callback):
    """Register a 64-bit ABI-safe Win32 SetConsoleCtrlHandler and return an unregister callable."""
    import ctypes

    handler_factory = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
    handler_type = handler_factory(ctypes.c_int, ctypes.c_uint32)
    dll = (
        ctypes.WinDLL("kernel32", use_last_error=True)
        if hasattr(ctypes, "WinDLL")
        else ctypes.windll.kernel32
    )
    kernel32 = _configure_win32_console_kernel32(dll, handler_type)

    @handler_type
    def _on_console_close(ctrl_type):
        # CTRL_CLOSE_EVENT (2), CTRL_LOGOFF_EVENT (5), CTRL_SHUTDOWN_EVENT (6)
        if ctrl_type in (2, 5, 6):
            on_close_callback()
        return 0

    if not kernel32.SetConsoleCtrlHandler(_on_console_close, 1):
        return lambda: None
    _WIN_CTRL_HANDLERS.append(_on_console_close)

    def _unregister():
        if _on_console_close in _WIN_CTRL_HANDLERS:
            try:
                if kernel32.SetConsoleCtrlHandler(_on_console_close, 0):
                    _WIN_CTRL_HANDLERS.remove(_on_console_close)
            except Exception:
                pass

    return _unregister


def _replace_pairing_file(temp: Path, pairing: Path) -> None:
    for attempt in range(8):
        try:
            temp.replace(pairing)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.05 * (attempt + 1))


def attach(app, port):
    """One local scheduler per journal. Never enable this extension for a LAN listener."""
    root = Path(app.config.get("OMNI_DATA_DIR", HERE / ".omni-data"))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    lease = sqlite3.connect(root / "owner.sqlite3", timeout=0, check_same_thread=False)
    lease.execute("BEGIN EXCLUSIVE")
    directory = Path.home() / ".zotero-pdf2zh"
    directory.mkdir(mode=0o700, exist_ok=True)
    pairing = directory / "omni-active.json"
    temp = directory / ("omni-" + secrets.token_hex(10) + ".tmp")
    pair = dict(
        port=port, token=secrets.token_urlsafe(32), proof=secrets.token_urlsafe(32)
    )
    try:
        with open(
            os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
            "w",
            encoding="utf-8",
        ) as out:
            json.dump(pair, out)
        app.config["OMNI_ZOTERO_PAIR"] = pair
        register(app)
        _replace_pairing_file(temp, pairing)
    except Exception:
        try:
            lease.rollback()
        except sqlite3.Error:
            pass
        lease.close()
        temp.unlink(missing_ok=True)
        raise

    closed = False
    unregister_ctrl = lambda: None

    def _unlink_own_pairing():
        try:
            if pairing.exists() and json.loads(pairing.read_text(encoding="utf-8")) == pair:
                pairing.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass

    def close():
        nonlocal closed
        if closed:
            return
        closed = True
        try:
            unregister_ctrl()
            _unlink_own_pairing()
        finally:
            for handler in app.extensions.pop("omni_log_handlers", ()):
                logging.getLogger("omni_paper.local").removeHandler(handler)
                try:
                    handler.close()
                except OSError:
                    pass
            engine = app.extensions["omni_engine"]
            if not engine.active:
                engine.close()
                folder = getattr(engine, "_transport", None)
                if folder:
                    if folder.name in sys.path:
                        sys.path.remove(folder.name)
                    folder.cleanup()
            try:
                lease.rollback()
            except sqlite3.Error:
                pass
            lease.close()

    atexit.register(_unlink_own_pairing)
    if os.name == "nt":
        try:
            unregister_ctrl = _register_win_console_handler(_unlink_own_pairing)
        except Exception:
            pass

    return close


if __name__ == "__main__":
    cmd = [
        sys.executable,
        "-B",
        str(HERE / "server.py"),
        "--reuse-running",
        "--update-mode=notify",
    ]
    if os.name == "nt":
        import subprocess

        raise SystemExit(subprocess.call(cmd))
    os.execv(sys.executable, cmd)
