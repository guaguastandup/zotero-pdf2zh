import io
import unittest
import zipfile
from unittest.mock import patch

from omni_paper import paper_native as native


class ReaderFontTests(unittest.TestCase):
    def test_export_carries_matching_font_and_license_for_both_engines(self):
        for engine in ("xelatex", "lualatex"):
            for family in ("sans", "serif"):
                files = {}
                config = native._font_setup("src/main.tex", files, engine, family)
                name = "OmniPaper" + family.title() + "SC.ttf"
                self.assertEqual(config.count(name), 3)
                self.assertNotIn("IfFontExistsTF", config)
                with zipfile.ZipFile(io.BytesIO(native.project_zip(files))) as archive:
                    self.assertTrue(archive.read("src/" + name).startswith(b"\x00\x01\x00\x00"))
                    notice = archive.read("src/" + name + "-OFL.txt")
                    self.assertIn(b"SIL OPEN FONT LICENSE", notice.upper())

    def test_additional_fonts_keep_license_and_reject_missing_glyphs(self):
        from omni_paper.runtime import has_missing_cjk_glyph
        for family, name in (("kai", "Kai"), ("zen", "Zen"), ("korean", "Korean")):
            files = {}
            config = native._font_setup("main.tex", files, "xelatex", family)
            self.assertIn(name + ".ttf", config)
            self.assertIn(b"SIL OPEN FONT LICENSE", files[name + ".ttf-OFL.txt"].upper())
        for cp in (b"3042", b"AC00"):
            self.assertTrue(has_missing_cjk_glyph(b"Missing character: There is no ? (U+" + cp + b")"))

    def test_only_known_fonts_and_no_shadowing(self):
        for invalid in ("../font", "Songti SC", None, ["serif"]):
            with self.assertRaises(native.SourceError):
                native._font_setup("a.tex", {}, "xelatex", invalid)
        with self.assertRaises(native.SourceError):
            native._font_setup("a.tex", {"omnipapersanssc.ttf": b"existing"}, "xelatex", "sans")
        with patch("omni_paper.paper_native.lzma.open", side_effect=EOFError):
            with self.assertRaisesRegex(RuntimeError, "native_font_missing"):
                native._font_setup("a.tex", {}, "xelatex", "sans")

    def test_bundled_font_decompression_is_cached_across_calls(self):
        native._FONT_BYTES_CACHE.clear()
        real_open = native._ORIG_LZMA_OPEN
        open_calls = 0

        def counting_open(*args, **kwargs):
            nonlocal open_calls
            open_calls += 1
            return real_open(*args, **kwargs)

        with (
            patch.object(native, "_ORIG_LZMA_OPEN", counting_open),
            patch("omni_paper.paper_native.lzma.open", counting_open),
        ):
            native._font_setup("a.tex", {}, "xelatex", "serif")
            native._font_setup("b.tex", {}, "xelatex", "serif")
            native._font_setup("c.tex", {}, "lualatex", "serif")
            native._font_setup("d.tex", {}, "xelatex", "kai")
            native._font_setup("e.tex", {}, "xelatex", "kai")
        self.assertEqual(open_calls, 2)

    def test_grouped_names_and_body_titles(self):
        for command in ("icmltitle", "title"):
            tex = r"""\documentclass{article}
\begin{document}
\COMMAND{\bf {\tf}: A scalable system}
\begin{abstract}
{\tf} operates at scale. We evaluate {\tf} below.
\end{abstract}
\end{document}""".replace("COMMAND", command)
            pairs = [p for _, _, p in native.plan(tex)]
            self.assertEqual(len(pairs), 2)
            self.assertIn("scalable system", pairs[0].prompt)
            self.assertIn("operates at scale", pairs[1].prompt)
            self.assertEqual(pairs[1].protected.count(r"{\tf}"), 2)

class RunningTitleTests(unittest.TestCase):
    def test_only_legacy_icml_chinese_heading(self):
        assets = {"src/icml2020.sty": rb"\ifdim\ht\titrun>6.25pt"}
        pre = "\\usepackage[accepted]{icml2020}\n"
        body = r"\begin{document}\icmltitle{Model-X：中文标题}\end{document}"
        source = pre + body
        self.assertEqual(native._icml_running_title(source, assets),
                         pre + "\\icmltitlerunning{Model-X}\n" + body)
        for unchanged in (source.replace("中文标题", "English"),
                          source.replace("icml2020", "other"),
                          pre + r"\icmltitlerunning{Custom}" + body,
                          source.replace("Model-X：", r"\textit{X}")):
            self.assertEqual(native._icml_running_title(unchanged, assets), unchanged)
        self.assertEqual(native._icml_running_title(source, {}), source)
        long = source.replace("Model-X：", "测试" * 40)
        result = native._icml_running_title(long, assets)
        self.assertIn(r"\icmltitlerunning{\fontsize{7}{8}\selectfont ", result)
        self.assertTrue(result.endswith(long[len(pre):]))
