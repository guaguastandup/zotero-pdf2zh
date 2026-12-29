"""Compile a small bilingual fixture or preflight cached arXiv sources without a model."""

import argparse
import base64
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))

from omni_paper import import_paper
from omni_paper.paper_native import project, compile_project, _compile_macos
from omni_paper.runtime import compile_local

SMOKE = rb"""\documentclass[twocolumn]{article}
\title{Local TeX}
\begin{document}
\maketitle
\section{Introduction}
""" + "中文试排。".encode() + rb"""
English text with $E=mc^2$.
\begin{tabular}{lr}
Sample & 42 \\
\end{tabular}
\end{document}
"""


def check(name, data, root, allow_docker):
    content = base64.b64encode(data).decode()
    paper = import_paper(dict(name=name, content=content, main=root))
    main, files = project(paper, [], "zh-CN", preflight=True)
    # Fail visibly when the local toolchain is missing, even on a Docker host.
    compile_fn = _compile_macos if sys.platform == "darwin" else compile_local
    if allow_docker:
        compile_fn = compile_project
    pdf = compile_fn(main, files, lambda: None)
    if not pdf.startswith(b"%PDF-") or b"%%EOF" not in pdf[-1024:]:
        raise RuntimeError("invalid_pdf")
    return len(pdf)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path, nargs="*")
    parser.add_argument("--main", help="Main TeX source for multi-root archives")
    parser.add_argument("--allow-docker", action="store_true", help="Allow local image fallback")
    parser.add_argument("--fixture-log", action="store_true", help="Show TeX diagnostics only for the built-in Linux fixture")
    args = parser.parse_args()
    if args.fixture_log:
        if args.sources or args.allow_docker or sys.platform != "linux":
            parser.error("--fixture-log is for the built-in local Linux fixture only")
        from omni_paper import runtime
        runtime.SCRIPT = runtime.SCRIPT.replace(">/dev/null 2>&1", ">&2").replace('        exit 20', '        tail -60 "$job.log" >&2 || true\n        exit 20')
        runtime.FIXTURE_LOG = True
    failed = False
    for source in args.sources or [None]:
        start = time.monotonic()
        name = source.name if source else "smoke.tex"
        try:
            size = check(name, source.read_bytes() if source else SMOKE, args.main, args.allow_docker)
            print(f"{name} OK {size} bytes {time.monotonic() - start:.1f}s", flush=True)
        except Exception as exc:
            print(f"{name} FAILED {exc} {getattr(exc, 'detail', '')}", file=sys.stderr, flush=True)
            failed = True
    sys.exit(int(failed))
