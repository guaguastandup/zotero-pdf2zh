"""CI: exercise the production first-use installer with an empty per-user tree."""

import base64
import io
import os
import zipfile
import pymupdf
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from check_omni_tex import SMOKE, import_paper
from omni_paper import pipeline, tex_setup


def verify_layouts():
    """Use the managed runtime and bundled fonts, without a model or Docker."""
    from omni_paper.paper_markdown import passages
    from omni_paper.paper_native import NativeReply

    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("main.tex", r"""\documentclass[twocolumn]{article}
\usepackage{mathrsfs,dsfont}

\begin{document}
\input{section}
\[\mathscr{A} = \mathds{1}\]
\end{document}
""")
        archive.writestr("section.tex", r"""\section{Introduction}
The experiment produced reliable results.
""")
    paper = import_paper(dict(name="sample.zip", content=base64.b64encode(data.getvalue()).decode()))
    pipeline._typeset_with_fallback(
        paper, [], "zh-CN", lambda: None, "setup", preflight=True,
    )
    replies = [
        NativeReply(unit, "实验结果可靠。" if "experiment" in unit.prompt else "引言")
        for unit in passages(paper.markdown, slot_version=paper.slot_version) if unit.prompt
    ]
    for bilingual, font in [(False, "sans"), (True, "serif")]:
        _, _, pdf, _ = pipeline._typeset_with_fallback(
            paper, replies, "zh-CN", lambda: None, "setup", require_complete=True,
            font=font, bilingual=bilingual,
        )
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            text = "".join("".join(page.get_text().split()) for page in doc)
            if (text.count("实验结果可靠") != 1 or text.count("引言") != 1
                    or "Introduction" in text or text.count("experiment") != int(bilingual)
                    or (bilingual and text.index("experiment") > text.index("实验结果可靠"))):
                raise RuntimeError(f"Unexpected {font} PDF content: {text!r}")
        print("Managed multi-file layout passed:", font, bilingual)


def verify():
    with (
        TemporaryDirectory() as tmp,
        patch.object(tex_setup, "_root", return_value=Path(tmp) / "tex"),
    ):
        status = tex_setup.setup(True)
        while status["stage"] in ("download", "extract", "fonts"):
            time.sleep(1)
            status = tex_setup.setup()
        if status["stage"] != "ready" or tex_setup.setup(True)["stage"] != "ready":
            raise RuntimeError(status)
        folder = tex_setup.managed_bin()
        os.environ["OMNI_TEXBIN"] = str(folder)
        os.environ["OMNI_TEXMF"] = str(Path(tmp) / "packages")
        paper = import_paper(
            dict(name="smoke.tex", content=base64.b64encode(SMOKE).decode())
        )
        with patch(
            "omni_paper.runtime.compile_container",
            side_effect=AssertionError("unexpected Docker fallback"),
        ):
            try:
                pipeline._typeset_with_fallback(
                    paper, [], "zh-CN", lambda: None, "setup", preflight=True
                )
                verify_layouts()
            except RuntimeError as exc:
                print(getattr(exc, "detail", ""))
                raise
        print("Managed TeX preflight passed:", folder.name)


if __name__ == "__main__":
    verify()
