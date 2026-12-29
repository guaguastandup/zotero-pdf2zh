import base64
import unittest

from omni_paper import import_paper
from omni_paper.paper_native import NativeReply, plan, project


class BilingualTests(unittest.TestCase):
    def test_prose_only_and_single_footnote(self):
        tex = r"""\documentclass{article}
\title{Original title}
\begin{document}
\maketitle
\begin{abstract}
Abstract text.
\end{abstract}
\section{Section heading}\label{intro}
First sentence\footnote{One note.} and its continuation.

Second paragraph.
\begin{figure}
\includegraphics{example}
\caption{Image caption.}
\end{figure}
\begin{equation}
a=b
\end{equation}
\end{document}"""
        paper = import_paper(dict(name="main.tex", content=base64.b64encode(tex.encode()).decode()))
        done = [NativeReply(pair, "译文") for _, _, pair in plan(tex)]
        for mode in (False, True):
            args = dict(bilingual=True) if mode else {}
            root, files = project(paper, done, "zh-CN", require_complete=True, **args)
            result = files[root].decode()
            for label in ("Original title", "Section heading", "Image caption.", "One note."):
                self.assertNotIn(label, result)
            for cmd in (r"\footnote{", r"\includegraphics{", r"\caption{", r"\section{", r"\label{intro}", "a=b"):
                self.assertEqual(result.count(cmd), 1, cmd)
            for body in ("Abstract text.", "First sentence and its continuation.", "Second paragraph."):
                self.assertEqual(result.count(body + r"\par\nobreak\noindent{}译文"), int(mode), result)
