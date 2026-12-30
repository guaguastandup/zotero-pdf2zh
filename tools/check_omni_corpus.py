"""Check real local arXiv source archives without a model or user cache writes.

Run with the Server Python and one or more local .src/.tar.gz/.zip paths.
The batch shares one empty macro-package tree. Only pinned package downloads
are requested by the native pipeline. No paper text is sent to a translator.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from omni_paper import pipeline
from omni_paper.paper_markdown import passages
from omni_paper.paper_native import NativeReply
from omni_paper.paper_source import import_paper, tex_files

MARKER = "论文排版测试"


def check(path):
    result = dict(source=path.name, stage="source")
    try:
        raw = path.read_bytes()
        paper = import_paper(dict(name="sample.tar.gz", content=base64.b64encode(raw).decode()))
        result.update(tex_files=len(tex_files(raw)), main=paper.main, stage="original")
        _, _, pdf, engine = pipeline._typeset_with_fallback(
            paper, [], "zh-CN", lambda: None, "check", preflight=True
        )
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            if not len(doc) or sum(len(page.get_text()) for page in doc) < 300:
                raise ValueError("empty_original")
            result.update(original_pages=len(doc), engine=engine)
        result["stage"] = "sample"
        replies = []
        for unit in passages(paper.markdown, slot_version=paper.slot_version):
            if unit.prompt:
                replies.append(NativeReply(unit, MARKER + unit.prompt))
                if len(replies) == 3:
                    break
        _, _, pdf, _ = pipeline._typeset_with_fallback(
            paper, replies, "zh-CN", lambda: None, "check", preferred_engine=engine
        )
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            if not any(MARKER in "".join(page.get_text().split()) for page in doc):
                raise ValueError("missing_marker")
            result.update(stage="ok", sample_pages=len(doc))
    except Exception as exc:
        result.update(error=str(exc)[:100], detail=getattr(exc, "detail", ""))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path)
    args = parser.parse_args()
    failed = False
    with tempfile.TemporaryDirectory() as root, patch.dict(
        os.environ, OMNI_TEXMF=str(Path(root) / "packages")
    ):
        for source in args.sources:
            row = check(source)
            print(json.dumps(row, ensure_ascii=False), flush=True)
            failed |= row["stage"] != "ok"
    sys.exit(int(failed))
