import base64
import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from flask import Flask

import omni_local
from utils.cropper import Cropper


def sample(*pages):
    with pymupdf.open() as doc:
        for text in pages:
            page = doc.new_page(width=600, height=800)
            for x in (80, 380):
                page.insert_text((x, 100), text)
        return doc.tobytes()


class OutputTests(unittest.TestCase):
    def test_pairing_order_padding_and_crops(self):
        for first in (True, False):
            for extra in (True, False):
                source, target = sample("A", "B"), sample("X")
                if extra:
                    source, target = target, source
                results = Cropper().omni_outputs(
                    dict(kinds=["mono", "dual", "compare", "mono-cut", "dual-cut", "crop-compare"],
                         dualMode="TB", transFirst=first),
                    source, target, lambda: None)
                self.assertEqual(results["pdf"], target)
                self.assertEqual(set(results), {"pdf", "TB_dual", "compare", "mono-cut", "dual-cut", "crop-compare"})
                with pymupdf.open(stream=results["TB_dual"], filetype="pdf") as doc:
                    expected = ["A", "X", "B", ""] if first == extra else ["X", "A", "", "B"]
                    self.assertEqual([p.get_text().strip()[:1] for p in doc], expected)
                for k, count in [("compare", 2), ("mono-cut", 4 if extra else 2),
                                 ("dual-cut", 8), ("crop-compare", 4)]:
                    with pymupdf.open(stream=results[k], filetype="pdf") as doc:
                        self.assertEqual(len(doc), count)
                        self.assertEqual(doc[0].get_text().strip()[0], "A" if
                            (extra if k == "mono-cut" else first == extra) else "X")

    def test_requested_files_reuse_preflight_and_translation(self):
        tex = br"\documentclass{article}\begin{document}This is a test paragraph with text.\end{document}"
        count = []
        async def send(*args):
            count.append(1)
            return "Translated paragraph."
        with tempfile.TemporaryDirectory() as tmp:
            app = Flask(__name__)
            app.config.update(OMNI_DATA_DIR=tmp, OMNI_OUTPUT_DIR=tmp, OMNI_ZOTERO_PAIR={"token": "test", "proof":"proof"})
            with patch.object(omni_local, "HERE", Path(tmp)):
                omni_local.register(app)
            engine = app.extensions["omni_engine"]
            try:
                client = app.test_client()
                base = "http://127.0.0.1:8811"
                headers = {"X-Omni-Client":"zotero-pdf2zh", "X-Omni-Session":"test"}
                def post(action, **data):
                    return client.post(base + "/api/omni-paper/" + action, json=data, headers=headers)
                ticket = post("preview", name="main.tex", content=base64.b64encode(tex).decode()).json["ticket"]
                data = dict(ticket=ticket, limit=0, api=dict(model="test", apiUrl="https://example.org/v1", apiKey="test"))
                for kinds in ([], ["../outside"], ["dual","dual"]):
                    self.assertEqual(post("translate", **data, pdfOutput=dict(kinds=kinds,dualMode="LR",transFirst=True)).status_code, 400)
                plan = dict(kinds=["dual", "bilingual", "mono"], dualMode="LR", transFirst=False, attachmentService="deepseek")
                with patch("omni_paper.pipeline.send", side_effect=send), patch(
                    "omni_paper.pipeline.compile_project", side_effect=[sample("SOURCE"), sample("TARGET"), sample("PARALLEL")]
                ) as compile_pdf:
                    response = post("translate", **data, pdfOutput=plan)
                self.assertEqual(response.status_code, 200, response.json)
                history = post("history").json["jobs"][0]
                self.assertEqual(history["attachmentService"], "deepseek")
                self.assertEqual(history["model"], "test")
                self.assertEqual(compile_pdf.call_count, 3)
                self.assertEqual(len(count), 1)
                files = response.json["files"]
                self.assertEqual(set(files), {"pdf", "bilingual", "LR_dual", "zip", "markdown"})
                for key, words in [("LR_dual", ["SOURCE","TARGET"]), ("pdf", ["TARGET"]), ("bilingual", ["PARALLEL"])]:
                    with client.get(base + files[key], headers=headers) as download:
                        with pymupdf.open(stream=download.data, filetype="pdf") as doc:
                            self.assertEqual(doc[0].get_text().split()[::2], words)
                # An export failure after translation can be retried without a key or another request.
                ticket = post("preview", name="main.tex", content=base64.b64encode(tex).decode()).json["ticket"]
                data.update(ticket=ticket, ignoreCache=True)
                with patch("omni_paper.pipeline.send", side_effect=send), patch(
                    "omni_paper.pipeline.compile_project", side_effect=[sample("SRC"), sample("DST")]
                ), patch.object(Cropper, "omni_outputs", side_effect=ValueError("export")):
                    failed = post("translate", **data, pdfOutput=plan).json
                self.assertEqual(failed["state"], "compile_failed")
                self.assertEqual(failed["done"], 1)
                with patch("omni_paper.pipeline.send") as unused, patch(
                    "omni_paper.pipeline.compile_project", side_effect=[sample("DST"), sample("SRC"), sample("PARALLEL")]
                ):
                    retry = post("resume", job=failed["job"], revision=failed["revision"], compileOnly=True)
                    unused.assert_not_called()
                self.assertEqual(retry.status_code, 200, retry.json)
                self.assertEqual(set(retry.json["files"]), set(files))
                self.assertEqual(retry.json["pdfOutput"], plan)
            finally:
                engine.close()
                for h in app.extensions["omni_log_handlers"]:
                    logging.getLogger("omni_paper.local").removeHandler(h)
                    h.close()

    def test_alignment_uses_shared_figure_before_padding(self):
        def illustrated(pages):
            with pymupdf.open(stream=sample(*pages), filetype="pdf") as doc:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 30, 30), False)
                pix.clear_with(128)
                doc[-2].insert_image(pymupdf.Rect(100, 200, 400, 500), pixmap=pix)
                return doc.tobytes()
        files = Cropper().omni_outputs(dict(kinds=["dual"], dualMode="TB", transFirst=False),
            illustrated("ABC"), illustrated("XYZW"), lambda: None)
        with pymupdf.open(stream=files["TB_dual"], filetype="pdf") as doc:
            self.assertEqual([p.get_text().strip()[:1] for p in doc], ["A","X","","Y","B","Z","C","W"])

    def test_skip_ranges_end_at_appendix(self):
        from omni_paper.paper_source import import_paper
        from omni_paper.paper_native import plan, preserved_slots, expand, tex_files
        tex = br"""\documentclass{article}
\begin{document}
We begin with ordinary prose.

\begin{tabular}{ll}Table item & Other item\\\end{tabular}
\section*{References}
An important citation.

\appendix
\section{Details}
More text follows here.
\end{document}"""
        paper = import_paper(dict(name="demo.tex",content=base64.b64encode(tex).decode()))
        slots = list(plan(expand(tex_files(paper.archive),native=True,main=paper.main)))
        def selection(ref,table):
            return " ".join(slots[i-1][2].prompt for i in preserved_slots(paper,ref,table))
        self.assertIn("Table item",selection(False,True))
        self.assertNotIn("citation",selection(False,True))
        self.assertIn("citation",selection(True,False))
        self.assertNotIn("Table item",selection(True,False))
        self.assertNotIn("More text",selection(True,True))
        self.assertEqual(selection(False,False),"")
