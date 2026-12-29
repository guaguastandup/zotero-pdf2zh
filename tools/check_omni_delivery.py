"""Replay public arXiv papers through isolated OmniPaper jobs, without cloud keys.

Default: prefix source passages with a Chinese marker, preserving placeholders.
Use --hymt for real local inference (may download the model). The two modes
never share a translation cache. No listener, Zotero profile or user DB needed.
"""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import secrets
import sys
import time
from zipfile import ZipFile

from flask import Flask
import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import omni_local
from omni_paper.paper_native import LAYOUT_SKIP
from utils.hymt_runtime import LocalRuntime

MARKER = "模拟译文"


@contextmanager
def fixture(job, cfg):
    async def reply(client, body, stats):
        return MARKER + " " + body["messages"][-1]["content"]
    yield reply


def verify(folder, result, simulated):
    paths = {k: folder / v.split("/files/")[-1] for k, v in result["files"].items()}
    markdown = paths["markdown"].read_text(encoding="utf-8")
    if not markdown.strip():
        raise ValueError("empty Markdown")
    with ZipFile(paths["zip"]) as archive:
        if archive.testzip():
            raise ValueError("invalid project archive")
        if simulated:
            markers = sum(archive.read(k).count(MARKER.encode())
                          for k in archive.namelist() if k.endswith(".tex"))
            # Preserved layout slots count as done. Only exempt a verbatim
            # original/translation pair that matches the runtime's skip rule.
            lines = markdown.splitlines()
            preserved = sum(
                bool(LAYOUT_SKIP.fullmatch(src)) and sep == "" and dst == "> " + src
                for src, sep, dst in zip(lines, lines[1:], lines[2:])
            )
            expected = result["done"] - preserved
            if markers != expected:
                raise ValueError(f"TeX markers {markers}/{expected}")
    with pymupdf.open(paths["pdf"]) as pdf:
        pages = [p.get_text() for p in pdf]
        if not pages or any(not s.strip() for s in pages):
            raise ValueError("PDF contains a page without extractable text")
        if simulated and MARKER not in "".join(pages):
            raise ValueError("no Chinese marker in PDF")
        return len(pages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="+", help="arXiv ID, optionally ID=main.tex")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hymt", action="store_true")
    args = parser.parse_args()
    mode = "hymt" if args.hymt else "fixture"
    root = args.out.resolve() / mode
    root.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(24)
    app = Flask(__name__)
    runtime = LocalRuntime(omni_local.HERE)
    app.config.update(OMNI_HYMT=runtime, OMNI_DATA_DIR=root / "data",
                      OMNI_OUTPUT_DIR=root / "out", OMNI_ZOTERO_PAIR={"token": token})
    omni_local.register(app)
    engine = app.extensions["omni_engine"]
    if not args.hymt:
        engine.local_session = fixture
    client = app.test_client()

    def call(action, **data):
        response = client.post("http://127.0.0.1/api/omni-paper/" + action, json=data,
                               headers={"X-Omni-Client": "zotero-pdf2zh", "X-Omni-Session": token})
        if not response.is_json:
            raise ValueError(f"{action} HTTP {response.status_code}")
        return response.json

    failed = False
    try:
        for item in args.ids:
            identifier, _, entry = item.partition("=")
            row = dict(arxiv=identifier, mode=mode)
            start = time.monotonic()
            try:
                p = call("preview", arxiv=identifier)
                if "roots" in p and entry:
                    p = call("select", ticket=p["ticket"], main=entry)
                if "roots" in p:
                    raise ValueError(f"choose entry: {p['roots']}")
                if "ticket" not in p:
                    raise ValueError(p.get("error", "no preview"))
                r = call("translate", ticket=p["ticket"], api={"provider": "hymt-local"},
                         qps=5, concurrency=4, limit=0, target="zh-CN")
                row.update({k: r.get(k) for k in ("job", "state", "done", "full", "usage", "files")})
                if r.get("state") != "complete" or r["done"] != r["full"]:
                    raise ValueError(r.get("error") or "incomplete")
                row["pages"] = verify(root / "out", r, not args.hymt)
            except Exception as exc:
                failed = True
                row["error"] = str(exc)
            row["seconds"] = round(time.monotonic() - start, 2)
            line = json.dumps(row, ensure_ascii=False)
            with (root / "results.jsonl").open("a", encoding="utf-8") as output:
                print(line, file=output)
            print(line, flush=True)
    finally:
        runtime.close()
        engine.close()
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
