from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import unittest

import omni_local
import server
from omni_paper.paper_native import compile_project


class LocalPaperTests(unittest.TestCase):
    def test_memory_guard_keeps_measured_budget_without_logging_config(self):
        from omni_paper.pipeline import LocalModelError
        from utils.hymt_runtime import HyError
        from unittest.mock import Mock

        runtime = Mock(_env=None)
        runtime.session.side_effect = HyError("MEMORY", "private detail", memory=2940)
        with self.assertLogs("omni_paper.local", level="WARNING") as log:
            with self.assertRaisesRegex(LocalModelError, "hymt_memory"):
                with omni_local.local_session(runtime, "123456789", dict(concurrency=4, qps=5)):
                    self.fail("model should not start")
        self.assertIn("available RAM=2940 MiB", log.output[0])
        self.assertNotIn("private detail", log.output[0])

    def test_pairing_and_workbench_in_existing_server(self):
        with TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            translator = server.PDFTranslator(SimpleNamespace(enable_venv=False))
            app = translator.app
            app.config["OMNI_DATA_DIR"] = Path(tmp) / "data"
            with patch.object(omni_local, "HERE", Path(tmp)):
                close = omni_local.attach(app, 8811)
            try:
                client = app.test_client()
                url = "http://127.0.0.1:8811"
                self.assertEqual(client.get(url + "/paper").status_code, 200)
                self.assertEqual(client.get(url + "/paper", environ_base={"REMOTE_ADDR":"192.168.1.3"}).status_code, 403)
                session = url + "/api/omni-paper/session"
                self.assertEqual(client.get(session).status_code, 403)
                pair = app.config["OMNI_ZOTERO_PAIR"]
                headers = {"X-Omni-Client":"zotero-pdf2zh", "X-Omni-Session":pair["token"]}
                self.assertEqual(client.get(session, headers=headers).json["proof"], pair["proof"])
                self.assertEqual(client.get(url + "/api/omni-paper/status").json["busy"], False)
            finally:
                close()
                translator.wenyi.close()
                translator.hymt.close()
                translator.asset_warmup.close()
            self.assertFalse((Path(tmp) / ".zotero-pdf2zh/omni-active.json").exists())

    def test_local_first(self):
        for platform, method in [('linux','runtime.compile_local'),('win32','runtime.compile_local'),
                                 ('darwin','paper_native._compile_macos')]:
            with self.subTest(platform=platform), patch("sys.platform", platform), \
                    patch('omni_paper.'+method, return_value=b'ok') as native, \
                    patch('omni_paper.runtime.compile_container', return_value=b'fallback') as docker:
                args = ('main.tex', {}, lambda: None)
                self.assertEqual(compile_project(*args), b'ok')
                native.side_effect = RuntimeError('native_compile_failed')
                with self.assertRaisesRegex(RuntimeError, 'native_compile_failed'):
                    compile_project(*args)
                docker.assert_not_called()
                native.side_effect = RuntimeError('native_compiler_unavailable')
                self.assertEqual(compile_project(*args), b'fallback')

    def test_wrapper_not_sent_to_model(self):
        import base64
        from omni_paper import import_paper, SourceError
        tex = br"""\documentclass{article}
\usepackage{pdfpages}
\begin{document}
\includepdf[pages=1-last]{main.pdf}
\end{document}"""
        with self.assertRaisesRegex(SourceError, "paper_pdf_only"):
            import_paper(dict(name="main.tex", content=base64.b64encode(tex).decode()))

    def test_engine_compatibility_only_affects_generated_project(self):
        from omni_paper.paper_native import xelatex_compat
        src = r"""\documentclass{article}
\pdfoutput=1
\usepackage{breakurl}
\begin{document}
\includegraphics[width=56px]{x}
$y_\textrm{coord}$
\end{document}"""
        result = xelatex_compat(src, {})
        self.assertNotIn("pdfoutput", result)
        self.assertNotIn("usepackage{breakurl}", result)
        self.assertIn("width=56bp", result)
        self.assertIn(r"y_{\textrm{coord}}", result)

    def test_local_session_recovery_and_no_model_for_compile_or_cache(self):
        import base64
        from contextlib import contextmanager
        from omni_paper import Engine, import_paper
        from omni_paper.pipeline import LocalModelError

        src = br"\documentclass{article}\begin{document}Read this.\end{document}"
        paper = import_paper(dict(name="main.tex", content=base64.b64encode(src).decode()))
        api = dict(provider="hymt-local", model="hymt3", apiUrl="http://127.0.0.1/v1")
        sessions, calls = [], []

        @contextmanager
        def use_local(job, cfg):
            sessions.append(job)
            if len(sessions) == 1:
                raise LocalModelError("hymt_memory")
            async def send(client, body, stats):
                calls.append(body)
                return "译文"
            yield send

        def publish(result):
            return {"pdf": "out.pdf"} if "pdf" in result else {"zip": "out.zip"}

        missing = RuntimeError("native_compile_failed")
        missing.detail = "tool=xelatex exit=1 line=4 reason=missing truncate.sty"
        job = "1" * 40
        with TemporaryDirectory() as tmp, Engine(tmp, preflight=True) as engine, \
                patch("omni_paper.pipeline.compile_project") as build, \
                patch("omni_paper.pipeline.prepare_missing", return_value=True) as install, \
                patch("omni_paper.pipeline.send") as cloud:
            engine.local_session = use_local
            engine.create(paper, api, job)
            build.side_effect = [missing, missing]
            state = engine.run(job, api, publish)
            self.assertEqual(state["missingFile"], "truncate.sty")
            self.assertEqual(install.call_count, 1)
            self.assertEqual(sessions, [])
            engine.resume(job, api, state["revision"])
            build.side_effect = [missing, b"preflight"]
            state = engine.run(job, api, publish)
            self.assertEqual(state["error"], "hymt_memory")
            self.assertEqual(state["usage"]["requests"], 0)
            engine.resume(job, api, state["revision"])
            build.side_effect = [b"ok", RuntimeError("native_timeout")]
            state = engine.run(job, api, publish)
            self.assertEqual(state["state"], "compile_failed")
            self.assertIn("zip", state["files"])
            engine.resume(job, None, state["revision"])
            build.side_effect = None
            build.return_value = b"pdf"
            self.assertEqual(engine.run(job, None, publish)["state"], "complete")
            job = "2" * 40
            engine.create(paper, api, job)
            result = engine.run(job, api, publish)
            self.assertEqual(result["state"], "complete")
            self.assertEqual(result["usage"]["reused"], 1)
            self.assertEqual(len(calls), 1)
            self.assertEqual(len(sessions), 2)
            cloud.assert_not_called()

    def test_tex_prose_and_legacy_passage_alignment(self):
        from omni_paper.paper_native import plan, _replacement, NativeReply

        words = r"""\begin{document}
We use ``deep'' neural networks and ``layers'' with \bert{}.

{\bf Series title}\\More words

\bert is a model.
\end{document}"""
        pairs = [p for _, _, p in plan(words)]
        self.assertIn('“deep” neural networks and “layers”', pairs[0].prompt)
        self.assertIn("Series title", pairs[1].prompt)
        self.assertEqual(pairs[1].protected, ("{\\bf ", "}", "\\\\"))
        self.assertEqual(_replacement(pairs[2], NativeReply(pairs[2], "⟦KEEP_0⟧是模型。")),
                         r"\bert 是模型。")
        legacy = [p for _, _, p in plan(words, slot_version=2)]
        self.assertEqual(len(legacy), 2)
        self.assertNotIn("neural networks", legacy[0].prompt)

    def test_legacy_update_checks_bundle_and_preserves_local_edits(self):
        import hashlib
        import json
        import update_server as updater

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            table = root / updater.OMNI_TABLE
            table.parent.mkdir()
            data = {name: "data" for name in updater.OMNI_FILES}
            table.write_text("FILES = " + json.dumps(data))
            manifest = root / updater.MANIFEST
            manifest.write_text(json.dumps({updater.OMNI_TABLE: hashlib.sha256(table.read_bytes()).hexdigest()}))
            original = table.read_bytes()
            table.write_text("FILES = {}")
            with self.assertRaisesRegex(ValueError, "integrity"):
                updater.prepare_legacy_omni(root)
            self.assertFalse((root / "omni_local.py").exists())
            table.write_bytes(original)
            edited = root / "omni_local.py"
            edited.write_text("local edit")
            with self.assertRaisesRegex(ValueError, "differs"):
                updater.prepare_legacy_omni(root)
            self.assertEqual(edited.read_text(), "local edit")
            self.assertFalse((root / "omni_paper").exists())
            edited.write_text("data")
            updater.prepare_legacy_omni(root)
            updater.prepare_legacy_omni(root)
            for name in data:
                self.assertEqual((root / name).read_text(), "data")

    def test_size_declaration_uses_original_outer_braces(self):
        from omni_paper.paper_native import plan, _replacement, NativeReply

        tex = r"\begin{document}{\bf \large{Appendix for BERT}}\end{document}"
        start, end, pair = next(plan(tex))
        for reply in ("译文", "{译文}}"):
            body = _replacement(pair, NativeReply(pair, reply))
            self.assertEqual(tex[:start] + body + tex[end:],
                             r"\begin{document}{\bf \large{译文}}\end{document}")
        self.assertNotIn(r"\input", _replacement(pair, NativeReply(pair, r"{\input{file}}}")))

    def test_slot_v4_covers_footnotes_captions_tables_and_skips_noop_macros(self):
        import base64
        from omni_paper import import_paper
        from omni_paper.paper_native import NativeReply, plan, project
        from omni_paper.paper_source import expand, tex_files

        src = r"""\documentclass{article}
\newcommand{\eat}[1]{}
\title{A {\large \textbf{Unified $\mathcal{O}(n^{2})$}} Model}
\begin{document}
\abstract{Macro abstract text.}

Body text.\footnote{Prose footnote for $k=3$.}
URL ref.\footnote{https://example.org/repo}
\footnotetext{Table note with \cite{ref1}.}

\subparagraph{Details.}
{\color{blue} Highlighted sentence \cite{ref1}.}

\begin{description}
\item[Key Point:] Item body.
\end{description}

\begin{wrapfigure}{r}{0.4\textwidth}
\caption{Wrap caption.}
\end{wrapfigure}

\begin{figure}
\subfloat[Subfloat label]{X}
\caption{Figure caption.}
\end{figure}

\begin{table}
\begin{tabular}{lc}
\;\;\;Indented Row & 99.1 \\
\multirow{2}[2]{*}{Span Group} & 98.0 \\
\end{tabular}
\end{table}

\eat{Dead first paragraph.

Dead middle paragraph that must never be sent to LLM!

Dead final paragraph.}
\end{document}"""
        paper = import_paper(dict(name="main.tex", content=base64.b64encode(src.encode()).decode()))
        self.assertEqual(paper.slot_version, 5)
        tex = expand(tex_files(paper.archive), native=True, main=paper.main)
        pairs = [pair for _, _, pair in plan(tex, slot_version=4)]
        prompts = [p.prompt for p in pairs]
        self.assertTrue(any("Macro abstract text." in p for p in prompts))
        self.assertTrue(any("Prose footnote for" in p for p in prompts))
        self.assertTrue(any("Table note with" in p for p in prompts))
        self.assertTrue(any("Details." in p for p in prompts))
        self.assertTrue(any("Highlighted sentence" in p for p in prompts))
        self.assertTrue(any("Key Point:" in p for p in prompts))
        self.assertTrue(any("Wrap caption." in p for p in prompts))
        self.assertTrue(any("Subfloat label" in p for p in prompts))
        self.assertTrue(any("Indented Row" in p for p in prompts))
        self.assertTrue(any("Span Group" in p for p in prompts))
        self.assertFalse(any("Dead" in p for p in prompts))
        # Pure-URL footnote stays inline without its own translation request.
        self.assertFalse(any("example.org" in p for p in prompts))
        # Bracket-delimited slots escape literal brackets in model output.
        replies = [
            NativeReply(p, "译文 [含方括号] " + " ".join(f"⟦KEEP_{i}⟧" for i in range(len(p.protected))))
            for p in pairs
        ]
        main, files = project(paper, replies, "zh-CN", require_complete=True)
        generated = files[main].decode("utf-8")
        self.assertIn(r"\item[译文 {[}含方括号{]}]", generated)
        self.assertIn(r"\subfloat[译文 {[}含方括号{]}]{X}", generated)
        self.assertIn(r"\;\;\;译文 [含方括号]", generated)
        # Legacy slot_version=3 remains stable for resuming older saved jobs.
        v3_prompts = [p.prompt for _, _, p in plan(tex, slot_version=3)]
        self.assertNotEqual(len(v3_prompts), len(prompts))

    @patch.object(server, "task_manager", new_callable=type(server.task_manager))
    def test_server_web_monitor_sync_and_cancel(self, _tasks):
        import base64
        import secrets
        import threading
        import time
        from omni_paper import import_paper

        src = b"\\documentclass{article}\\begin{document}First.\\n\\nSecond.\\end{document}"
        doc = import_paper(dict(name="sync.tex", content=base64.b64encode(src).decode()))
        with TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            translator = server.PDFTranslator(SimpleNamespace(enable_venv=False))
            app = translator.app
            app.config["OMNI_DATA_DIR"] = Path(tmp) / "data"
            with patch.object(omni_local, "HERE", Path(tmp)):
                close = omni_local.attach(app, 8813)
            try:
                client = app.test_client()
                health = client.get("/health").json
                self.assertIn("omni_paper", health["engines"])
                self.assertTrue(health["omniPaper"])

                engine = app.extensions["omni_engine"]
                job = secrets.token_hex(20)
                api = {"model": "demo", "apiUrl": "http://127.0.0.1:9/v1", "apiKey": ""}
                engine.create(doc, api, job)

                active = client.get("/api/tasks").json["tasks"]
                self.assertEqual(len(active), 1)
                self.assertEqual(active[0]["taskId"], job)
                self.assertEqual(active[0]["engine"], "omni_paper")

                log_resp = client.get(f"/api/task/{job}/log")
                self.assertEqual(log_resp.status_code, 200)
                self.assertEqual(log_resp.json["taskId"], job)

                started = threading.Event()

                async def slow_send(*args):
                    started.set()
                    time.sleep(0.3)
                    return "译文"

                with patch("omni_paper.pipeline.compile_project", return_value=b"%PDF-1.5\n%%EOF\n"), \
                        patch("omni_paper.pipeline.send", side_effect=slow_send):
                    t = threading.Thread(target=engine.run, args=(job, api, lambda r: {}), daemon=True)
                    t.start()
                    self.assertTrue(started.wait(3))
                    cancel_resp = client.post("/api/task/cancel", json={"taskId": job})
                    self.assertEqual(cancel_resp.status_code, 200)
                    t.join(3)

                hist = client.get("/api/history").json["history"]
                matching = [h for h in hist if h.get("taskId") == job]
                self.assertEqual(len(matching), 1)
                self.assertEqual(matching[0]["status"], "cancelled")
            finally:
                close()
                translator.wenyi.close()
                translator.hymt.close()
                translator.asset_warmup.close()

    def test_real_paper_parser_and_source_edge_cases(self):
        import base64
        import gzip
        from omni_paper import SourceError, import_paper
        from omni_paper.paper_native import NativeReply, plan, project
        from omni_paper.paper_source import expand, tex_files

        # 1. Gzipped PDF-only and legacy Plain TeX submissions produce actionable source codes
        gz_pdf = gzip.compress(b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n")
        with self.assertRaisesRegex(SourceError, "paper_pdf_only"):
            import_paper({"name": "raw.gz", "content": base64.b64encode(gz_pdf).decode()})

        plain_tex = b"\\input harvmac\n\\Title{9711}{AdS CFT}\nHello world.\n\\bye\n"
        with self.assertRaisesRegex(SourceError, "paper_plain_tex"):
            import_paper({"name": "old.tex", "content": base64.b64encode(plain_tex).decode()})

        # 2. Delimited display-math macros (\def\bea#1\eea), adjacent $m$$\x$$m$,
        #    table rule macros (\gr), \shortstack trailing \\, and CJK after \item{\bf ...}
        src = r"""\documentclass{article}
\def\bea#1\eea{\begin{align}#1\end{align}}
\newcommand{\gr}{\rowcolor[gray]{.95}}
\begin{document}
We predict one $m$$\times$$m$ mask per class.
\bea
F(\theta) &= \mathbb{E}[x x^\top]
\eea
\begin{itemize} [leftmargin=5mm]
\item{\bf Spherical} vector norm.
\end{itemize}
\begin{tabular}{lc}
\shortstack{Time \\ (hours)} & 10 \\
\gr Model-T & 82.1 \\
\end{tabular}
\end{document}"""
        doc = import_paper({"name": "edge.tex", "content": base64.b64encode(src.encode()).decode()})
        tex = expand(tex_files(doc.archive), native=True, main=doc.main)
        planned = list(plan(tex, slot_version=4))
        prompts = [pr.prompt for _, _, pr in planned]
        # Delimited equation body must NOT be sent as prose
        self.assertFalse(any("F(\\theta)" in p or "mathbb" in p for p in prompts))
        # Adjacent $m$$\times$$m$ stays a single paragraph with 3 inline math markers
        self.assertTrue(any("⟦KEEP_0⟧⟦KEEP_1⟧⟦KEEP_2⟧" in p for p in prompts))
        # [leftmargin=5mm] and \gr must NOT appear in prose slots
        self.assertFalse(any("leftmargin" in p for p in prompts))
        self.assertFalse(any("\\gr" in p for p in prompts))

        replies = [
            NativeReply(pr, "中文译文 " + " ".join(f"⟦KEEP_{k}⟧" for k in range(len(pr.protected))))
            for _, _, pr in planned
        ]
        m_name, files = project(doc, replies, "zh-CN", require_complete=True)
        out = files[m_name].decode("utf-8")
        # Space inserted between \item and CJK character
        self.assertIn(r"\item 中文译文", out)
        self.assertNotIn(r"\item中文", out)
        # No dangling trailing \\ inside \shortstack{...}
        self.assertNotIn(r"\shortstack{中文译文 \\}", out)
        # Zero-arg \gr macro stays before cell text
        self.assertIn(r"\gr 中文译文", out)

    def test_xelatex_to_lualatex_fallback_and_directlua_rejection(self):
        import base64
        from omni_paper import Engine, import_paper
        from omni_paper.paper_native import project

        # 1. Untrusted \directlua is strictly blocked from LuaLaTeX compilation
        evil = b"\\documentclass{article}\\begin{document}Hi \\directlua{os.execute('id')}\\end{document}"
        evil_doc = import_paper({"name": "evil.tex", "content": base64.b64encode(evil).decode()})
        with self.assertRaisesRegex(RuntimeError, "native_lualatex_unsafe"):
            project(evil_doc, [], "zh-CN", preflight=True, engine="lualatex")

        # 2. Clean pdfTeX-style paper falls back from XeLaTeX -> LuaLaTeX in preflight and reuses LuaLaTeX for final PDF
        clean = b"\\documentclass{article}\\begin{document}Read this paragraph.\\end{document}"
        clean_doc = import_paper({"name": "clean.tex", "content": base64.b64encode(clean).decode()})
        lua_main, lua_files = project(clean_doc, [], "zh-CN", preflight=True, engine="lualatex")
        lua_tex = lua_files[lua_main].decode("utf-8")
        self.assertIn(r"\RequirePackage{luatex85}", lua_tex)
        self.assertIn(r"\usepackage{luatexja-fontspec}", lua_tex)

        engines_called = []

        def fake_compile(root, files, check, *, engine="xelatex", defer_missing=False):
            engines_called.append(engine)
            if engine == "xelatex":
                err = RuntimeError("native_compile_failed")
                err.detail = "tool=xelatex exit=1 line=12 reason=Undefined control sequence"
                raise err
            return b"%PDF-1.5\n%%EOF\n"

        api = {"model": "demo", "apiUrl": "http://127.0.0.1:9/v1", "apiKey": ""}
        async def fake_send(*args):
            return "中文译文。"

        with TemporaryDirectory() as tmp, Engine(tmp, preflight=True) as eng, \
                patch("omni_paper.pipeline.compile_project", side_effect=fake_compile), \
                patch("omni_paper.pipeline.send", side_effect=fake_send):
            job = "a" * 40
            eng.create(clean_doc, api, job)
            st = eng.run(job, api, lambda r: {"pdf": "out.pdf"})
            self.assertEqual(st["state"], "complete")
            self.assertEqual(st["texEngine"], "lualatex")
            # Preflight tried xelatex -> lualatex; final typesetting went straight to lualatex!
            self.assertEqual(engines_called, ["xelatex", "lualatex", "lualatex"])

    def test_glossary_csv_reuse_and_gemini_url_resolution(self):
        import base64
        from omni_paper import Engine, import_paper
        from omni_paper.markdown_translator import _resolve_chat_url, chat_body
        from omni_paper.pipeline import identity, parse_glossary_csv

        self.assertEqual(
            _resolve_chat_url("https://generativelanguage.googleapis.com/v1beta/openai"),
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        )
        csv_text = (
            "\ufeffsource,target,tgt_lng\n"
            "Transformer,变换器,zh_CN\n"
            "attention,注意力,zh-CN\n"
            "unused term,未使用术语,zh-CN\n"
            "french only,attention-fr,fr\n"
        )
        terms = parse_glossary_csv(csv_text, "zh-CN")
        self.assertEqual(
            terms,
            [["Transformer", "变换器"], ["attention", "注意力"], ["unused term", "未使用术语"]],
        )
        with self.assertRaises(ValueError):
            parse_glossary_csv("wrong,cols\na,b\n", "zh-CN")

        api = {"model": "demo", "apiUrl": "http://127.0.0.1:9/v1", "apiKey": ""}
        # Empty glossary preserves exact legacy profile digest
        self.assertEqual(identity(api, "en", "zh-CN"), identity(api, "en", "zh-CN", []))
        self.assertNotEqual(identity(api, "en", "zh-CN"), identity(api, "en", "zh-CN", terms))

        # Only terms appearing in the current passage are injected into prompt
        body = chat_body(
            "The Transformer uses multi-head attention.",
            "demo",
            "en",
            "zh-CN",
            True,
            False,
            {},
            glossary=terms,
        )
        sys_msg = body["messages"][0]["content"]
        self.assertIn("Transformer -> 变换器", sys_msg)
        self.assertIn("attention -> 注意力", sys_msg)
        self.assertNotIn("unused term", sys_msg)

        doc = import_paper(
            {
                "name": "g.tex",
                "content": base64.b64encode(
                    b"\\documentclass{article}\\begin{document}The Transformer uses $x$ attention.\\end{document}"
                ).decode(),
            }
        )
        seen_bodies = []

        async def fake_send(_client, _url, _key, req_body, _stats):
            seen_bodies.append(req_body)
            return "变换器使用 ⟦KEEP_0⟧ 注意力。"

        with TemporaryDirectory() as tmp, Engine(tmp, preflight=False) as eng, \
                patch("omni_paper.pipeline.compile_project", return_value=b"%PDF-1.5\n%%EOF\n"), \
                patch("omni_paper.pipeline.send", side_effect=fake_send):
            job = "b" * 40
            eng.create(doc, api, job, glossary=terms)
            st = eng.run(job, api, lambda r: {"pdf": "out.pdf"})
            self.assertEqual(st["state"], "complete")
            self.assertEqual(st.get("glossaryCount"), 3)
            self.assertNotIn("glossary", st)
            self.assertEqual(len(seen_bodies), 1)
            self.assertIn("Transformer -> 变换器", seen_bodies[0]["messages"][0]["content"])

    def test_legacy_update_crlf_permissions_exfat_fallback_and_user_data_safety(self):
        import errno
        import hashlib
        import json
        import os
        import update_server as updater

        payloads = {
            name: (
                "@echo off\r\nrem CRLF Windows check\r\nexit /b 0\r\n"
                if name.endswith(".cmd")
                else "#!/bin/sh\nexit 0\n"
                if name in updater.EXECUTABLES
                else f"# {name}\n"
            )
            for name in sorted(updater.OMNI_FILES)
        }
        for simulate_exfat in (False, True):
            with self.subTest(simulate_exfat=simulate_exfat), TemporaryDirectory() as tmp:
                root = Path(tmp)
                user_files = {
                    "config/config.toml": 'api_key = "keep-user-secret"\n',
                    "hymt-local/weights.gguf": "keep-gguf-weights",
                    ".omni-data/translations.sqlite3": "keep-omni-sqlite",
                    "translated/existing.pdf": "keep-translated-pdf",
                }
                for rel, content in user_files.items():
                    p = root / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(content, encoding="utf-8")

                table = root / updater.OMNI_TABLE
                table.parent.mkdir(parents=True, exist_ok=True)
                table.write_text(
                    "FILES = " + json.dumps(payloads, ensure_ascii=False, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
                (root / updater.MANIFEST).write_text(
                    json.dumps({updater.OMNI_TABLE: hashlib.sha256(table.read_bytes()).hexdigest()}),
                    encoding="utf-8",
                )

                ctx = (
                    patch("update_server.os.link", side_effect=OSError(errno.EPERM, "exFAT no hardlinks"))
                    if simulate_exfat
                    else patch("update_server.os.link", wraps=os.link)
                )
                with ctx:
                    updater.prepare_legacy_omni(root)
                    # Idempotent on subsequent server startups
                    updater.prepare_legacy_omni(root)

                cmd_bytes = (root / "Prepare-Omni-Paper-Windows.cmd").read_bytes()
                self.assertIn(b"\r\n", cmd_bytes)
                self.assertNotIn(b"\n", cmd_bytes.replace(b"\r\n", b""))
                if os.name != "nt":
                    for exe in ("Prepare-Omni-Paper-Linux.sh", "Prepare-Omni-Paper-macOS.command"):
                        self.assertEqual((root / exe).stat().st_mode & 0o777, 0o755)
                for rel, expected in user_files.items():
                    self.assertEqual((root / rel).read_text(encoding="utf-8"), expected)

    def test_workbench_csp_nonce_no_inline_handlers_and_i18n_completeness(self):
        from html.parser import HTMLParser
        import json
        import re

        class WorkbenchHTMLInspector(HTMLParser):
            def __init__(self):
                super().__init__()
                self.inline_handlers = []
                self.scripts = []
                self.placeholders = []
                self.effort_options = []
                self.text_nodes = []
                self._stack = []
                self._in_effort = False

            def handle_starttag(self, tag, attrs):
                attr_map = dict(attrs)
                for k in attr_map:
                    if k.lower().startswith("on"):
                        self.inline_handlers.append((tag, k))
                if tag == "script":
                    self.scripts.append(attr_map)
                if tag == "input" and "placeholder" in attr_map:
                    self.placeholders.append(attr_map["placeholder"])
                if tag == "select" and attr_map.get("id") == "effort":
                    self._in_effort = True
                self._stack.append((tag, attr_map))

            def handle_endtag(self, tag):
                if tag == "select" and self._in_effort:
                    self._in_effort = False
                if self._stack:
                    self._stack.pop()

            def handle_data(self, data):
                if not self._stack:
                    return
                tags = {t for t, _ in self._stack}
                if "script" in tags or "style" in tags or "title" in tags:
                    return
                cleaned = re.sub(r"\s+", " ", data.strip())
                if not cleaned:
                    return
                if self._in_effort and self._stack[-1][0] == "option":
                    val = self._stack[-1][1].get("value", cleaned)
                    self.effort_options.append(val)
                if any("\u4e00" <= ch <= "\u9fff" for ch in cleaned):
                    self.text_nodes.append(cleaned)

        with TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            translator = server.PDFTranslator(SimpleNamespace(enable_venv=False))
            app = translator.app
            app.config["OMNI_DATA_DIR"] = Path(tmp) / "data"
            with patch.object(omni_local, "HERE", Path(tmp)):
                close = omni_local.attach(app, 8815)
            try:
                resp = app.test_client().get("http://127.0.0.1:8815/paper")
                self.assertEqual(resp.status_code, 200)
                csp = resp.headers.get("Content-Security-Policy", "")
                nonce_match = re.search(r"script-src 'nonce-([^']+)'", csp)
                self.assertIsNotNone(nonce_match)
                nonce = nonce_match[1]
                self.assertIn("default-src 'self'", csp)
                self.assertIn("form-action 'none'", csp)
                self.assertIn("frame-ancestors 'none'", csp)

                html_text = resp.get_data(as_text=True)
                inspector = WorkbenchHTMLInspector()
                inspector.feed(html_text)
                self.assertEqual(inspector.inline_handlers, [])
                self.assertEqual(len(inspector.scripts), 1)
                self.assertEqual(inspector.scripts[0].get("nonce"), nonce)
                self.assertEqual(
                    set(inspector.effort_options),
                    {"", "none", "minimal", "low", "medium", "high", "xhigh", "max"},
                )
                for label in inspector.text_nodes + inspector.placeholders:
                    self.assertTrue(
                        f"{label}:" in html_text or json.dumps(label, ensure_ascii=False) + ":" in html_text,
                        f"Missing English UI translation entry in omni_local.html for: {label!r}",
                    )
            finally:
                close()
                translator.wenyi.close()
                translator.hymt.close()
                translator.asset_warmup.close()

    def test_privacy_no_secret_prompt_or_glossary_leak_in_logs_and_endpoints(self):
        import base64
        import httpx
        import json
        import re
        from omni_paper.network import send as real_send

        secret_key = "sk-audit-secret-key-9876543210abcdef"
        secret_prompt = "ConfidentialQuantumObservationAlpha"
        secret_translation = "机密量子观测阿尔法译文"
        secret_term_src = "QuantumSecretTerm"
        secret_term_tgt = "量子机密术语"
        tex = (
            "\\documentclass{article}\\begin{document}"
            + secret_prompt
            + " with "
            + secret_term_src
            + ".\\end{document}"
        ).encode("utf-8")

        with TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            tmp_path = Path(tmp)
            # Copy omni_local.html into isolated HERE so logs write to tmp/logs/omni-paper.log
            (tmp_path / "omni_local.html").write_text(
                (Path(omni_local.__file__).resolve().parent / "omni_local.html").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            translator = server.PDFTranslator(SimpleNamespace(enable_venv=False))
            app = translator.app
            app.config["OMNI_DATA_DIR"] = tmp_path / "data"
            app.config["OMNI_OUTPUT_DIR"] = tmp_path / "out"
            with patch.object(omni_local, "HERE", tmp_path):
                close = omni_local.attach(app, 8816)
                try:
                    client = app.test_client()
                    base = "http://127.0.0.1:8816"
                    page = client.get(base + "/paper").get_data(as_text=True)
                    token = re.search(r'nonce="([^"]+)"', page)[1]
                    headers = {"X-Paper": token, "Origin": base}

                    prev = client.post(
                        base + "/api/omni-paper/preview",
                        headers=headers,
                        json={"name": "priv.tex", "content": base64.b64encode(tex).decode()},
                    )
                    self.assertEqual(prev.status_code, 200)
                    ticket = prev.json["ticket"]

                    # Invalid glossary returns specific 'glossary' error code
                    bad_g = client.post(
                        base + "/api/omni-paper/translate",
                        headers=headers,
                        json={
                            "ticket": ticket,
                            "limit": 0,
                            "target": "zh-CN",
                            "glossaryCsv": "bad,header\na,b\n",
                            "api": {"apiUrl": "https://api.example.com/v1", "model": "demo", "apiKey": secret_key},
                        },
                    )
                    self.assertEqual(bad_g.status_code, 400)
                    self.assertEqual(bad_g.json["error"], "glossary")

                    calls = 0

                    async def mock_send(http_client, url, key, body, stats):
                        nonlocal calls
                        calls += 1
                        if calls == 1:
                            # Upstream error body echoing Bearer secret and prompt must never leak
                            echo_Client = httpx.AsyncClient(
                                transport=httpx.MockTransport(
                                    lambda req: httpx.Response(
                                        429,
                                        text=f"Rate limit for Bearer {secret_key} on {secret_prompt}",
                                        headers={"Retry-After": "0"},
                                    )
                                )
                            )
                            async with echo_Client as ec:
                                return await real_send(ec, url, key, body, stats)
                        return secret_translation

                    job = "c" * 40
                    with patch("omni_paper.pipeline.compile_project", return_value=b"%PDF-1.5\n%%EOF\n"), \
                            patch("omni_paper.pipeline.send", side_effect=mock_send):
                        tr_resp = client.post(
                            base + "/api/omni-paper/translate",
                            headers=headers,
                            json={
                                "job": job,
                                "ticket": ticket,
                                "limit": 0,
                                "target": "zh-CN",
                                "retries": 1,
                                "glossaryCsv": f"source,target\n{secret_term_src},{secret_term_tgt}\n",
                                "api": {
                                    "apiUrl": "https://api.example.com/v1",
                                    "model": "demo-safe-model",
                                    "apiKey": secret_key,
                                },
                            },
                        )
                    self.assertEqual(tr_resp.status_code, 200)
                    self.assertEqual(tr_resp.json["state"], "complete")
                    self.assertEqual(tr_resp.json.get("glossaryCount"), 1)
                    self.assertNotIn("glossary", tr_resp.json)

                    delivery = base + "/api/omni-paper/delivery"
                    receipt = {"job": job, "attachment": "ABC12345"}
                    self.assertEqual(client.post(delivery, headers=headers, json=receipt).status_code, 403)
                    paired = {"X-Omni-Client": "zotero-pdf2zh", "X-Omni-Session": app.config["OMNI_ZOTERO_PAIR"]["token"]}
                    self.assertEqual(client.post(delivery, headers=paired,
                        json=dict(receipt, attachment="file:///bad")).status_code, 400)
                    for _ in range(2):
                        self.assertEqual(client.post(delivery, headers=paired, json=receipt).status_code, 200)
                    self.assertEqual(client.post(base + "/api/omni-paper/result", headers=headers,
                        json={"job": job}).json["zoteroAttachment"], "ABC12345")
                    res_json = json.dumps(
                        client.post(base + "/api/omni-paper/result", headers=headers, json={"job": job}).json,
                        ensure_ascii=False,
                    )
                    tasks_json = json.dumps(client.get(base + "/api/tasks").json, ensure_ascii=False)
                    hist_json = json.dumps(client.get(base + "/api/history").json, ensure_ascii=False)
                    task_log_json = json.dumps(client.get(f"{base}/api/task/{job}/log").json, ensure_ascii=False)
                    log_file = tmp_path / "logs" / "omni-paper.log"
                    disk_log = log_file.read_text(encoding="utf-8") if log_file.exists() else ""

                    for forbidden in (
                        secret_key,
                        "Bearer",
                        secret_prompt,
                        secret_translation,
                        secret_term_src,
                        secret_term_tgt,
                    ):
                        self.assertNotIn(forbidden, res_json)
                        self.assertNotIn(forbidden, tasks_json)
                        self.assertNotIn(forbidden, hist_json)
                        self.assertNotIn(forbidden, task_log_json)
                        self.assertNotIn(forbidden, disk_log)
                finally:
                    close()
                    translator.wenyi.close()
                    translator.hymt.close()
                    translator.asset_warmup.close()

    def test_workbench_persists_non_secret_form_prefs_without_storing_api_key(self) -> None:
        html = (Path(__file__).resolve().parents[1] / "omni_local.html").read_text(encoding="utf-8")
        self.assertIn("omni.formPrefs", html)
        start = html.index("function saveFormPrefs()")
        end = html.index("function restoreFormPrefs()")
        save_block = html[start:end]
        for expected in ("preset", "url", "model", "target", "omniFont", "omniBilingual", "limit"):
            self.assertIn(expected, save_block)
        self.assertNotIn("apiKey", save_block)
        self.assertNotIn('$("key")', save_block)
