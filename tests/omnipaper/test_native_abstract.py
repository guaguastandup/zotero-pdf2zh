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
