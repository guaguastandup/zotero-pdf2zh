import unittest

from omni_paper.paper_native import native_markdown, plan


class NativeAbstractTests(unittest.TestCase):
    def test_manual_abstract_adjacent_to_macro(self):
        tex = r"""\documentclass{article}
\begin{document}
\def\endrefer{\end{quotation}}
{\noindent\small{\bf Abstract:}
We investigate radiation pressure in massive stars over $10^5$ years.
}

\section{Introduction}
Here is the introduction.
\end{document}"""
        slots = list(plan(tex))
        abstracts = [(a, b, p) for a, b, p in slots if "We investigate" in p.prompt]
        self.assertEqual(len(abstracts), 1)
        a, b, pair = abstracts[0]
        self.assertTrue(tex[:a].endswith("\\end{quotation}}\n{"))
        self.assertTrue(tex[b:].lstrip().startswith("}"))
        self.assertNotIn("10^5", pair.prompt)
        self.assertIn("We investigate", native_markdown(tex))
        # Previously saved jobs must retain their original translation indices.
        legacy = list(plan(tex, slot_version=4))
        self.assertEqual([p.prompt for _, _, p in legacy],
                         [p.prompt for _, _, p in slots if p != pair])


class RootSelectionTests(unittest.TestCase):
    def test_only_auto_select_when_other_roots_have_missing_includes(self):
        from omni_paper.paper_source import RootChoice, SourceError, expand

        source = r"\documentclass{article}\begin{document}\input{%s}\end{document}"
        files = {"main.tex": source % "old/chapter", "current.tex": source % "chapter",
                 "chapter.tex": "Hello"}
        roots = []
        self.assertIn("Hello", expand(files, roots, native=True))
        self.assertEqual(roots, ["current.tex"])
        with self.assertRaisesRegex(SourceError, "paper_include"):
            expand(files, native=True, main="main.tex")
        files["old/chapter.tex"] = "Older text"
        with self.assertRaises(RootChoice):
            expand(files, native=True)
        del files["old/chapter.tex"], files["chapter.tex"]
        with self.assertRaises(RootChoice):
            expand(files, native=True)

    def test_tikz_library_survives_project_expansion(self):
        import io
        import zipfile
        from omni_paper.paper_source import tex_files
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, "w") as z:
            z.writestr("main.tex", r"\usetikzlibrary{bayesnet}")
            z.writestr("tikzlibrarybayesnet.code.tex", b"tikz")
            z.writestr("lib/pgflibrarytest.code.tex", b"pgf")
            z.writestr("chapter.tex", b"chapter")
        assets = {}
        tex_files(raw.getvalue(), assets)
        self.assertEqual(assets, {"tikzlibrarybayesnet.code.tex": b"tikz",
                                  "lib/pgflibrarytest.code.tex": b"pgf"})
