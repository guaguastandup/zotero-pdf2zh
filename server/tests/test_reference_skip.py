"""Reference Skip tests: region decisions, hook cleanup and CLI forwarding."""

import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from utils import reference_skip, table_runtime
from utils.config import Config


def paragraph(text, label="text"):
    return SimpleNamespace(
        unicode=text, layout_label=label, debug_id=text,
    )


def document(*pages):
    return SimpleNamespace(
        page=[
            SimpleNamespace(page_number=i, pdf_paragraph=list(paragraphs))
            for i, paragraphs in enumerate(pages)
        ]
    )


class ReferenceRegionTests(unittest.TestCase):
    def test_initial_first_bibliography_with_wrapped_year(self):
        body = [paragraph("Body text") for _ in range(20)]
        refs = [paragraph("T. Author, M. Writer, and J. Editor. A study."),
                paragraph("arXiv preprint arXiv:2604.00000, 2026."),
                paragraph("Z. An, H. Bai, and Z. Liu. A second paper.")]
        appendix = [paragraph("Appendices", "title"), paragraph("A. Details", "title")]
        ids = reference_skip.find_reference_paragraph_ids(document(
            body + [paragraph("References", "title")] + refs, appendix))
        self.assertTrue(all(id(p) in ids for p in refs))
        self.assertFalse(any(id(p) in ids for p in body + appendix))
        self.assertFalse(reference_skip._entry_start("A. Example of a graph."))

    def test_preserve_bibliography_but_translate_appendix(self):
        doc = document(
            [paragraph("Introduction"), paragraph("Main text.")],
            [
                paragraph("References", "title"),
                paragraph("[1] Chen, Efficient Systems, 2024"),
                paragraph("[2] Li, Algorithms, 2023"),
            ],
            [
                paragraph("[3] Xu, More Algorithms, 2022"),
                paragraph("Appendix A", "title"),
                paragraph("Implementation details"),
            ],
        )
        ids = reference_skip.find_reference_paragraph_ids(doc)
        self.assertEqual(
            [_t.unicode for page in doc.page for _t in page.pdf_paragraph
             if id(_t) in ids],
            [
                "[1] Chen, Efficient Systems, 2024",
                "[2] Li, Algorithms, 2023",
                "[3] Xu, More Algorithms, 2022",
            ],
        )
        self.assertIs(reference_skip._plan_for(doc), reference_skip._plan_for(doc))
        self.assertNotIn(id(doc.page[2].pdf_paragraph[-1]), ids)

    def test_do_not_skip_table_of_contents_or_body_mentions(self):
        doc = document([
            paragraph("References", "title"),
            paragraph("1 Introduction"),
            paragraph("2 Methods"),
            paragraph("We cite several references in this paper."),
            paragraph("No bibliography here."),
        ])
        self.assertEqual(reference_skip.find_reference_paragraph_ids(doc), frozenset())

    def test_unnumbered_references_and_new_page_heading(self):
        doc = document(
            [paragraph("Introduction"), paragraph("Methods"),
             paragraph("Results"), paragraph("Discussion"),
             paragraph("Bibliography", "title"),
             paragraph("Smith, R. (2021) A paper about translation."),
             paragraph("Jones, A. (2023) Improved algorithms.")],
            [paragraph("References carry on", "header"),
             paragraph("404", "page number"),
             paragraph("Doe, J. (2024) Last paper.", "title")],
            [paragraph("Supplementary Material", "heading"),
             paragraph("Supplementary experiment.")],
        )
        ids = reference_skip.find_reference_paragraph_ids(doc)
        self.assertEqual(len(ids), 3)
        self.assertNotIn(id(doc.page[2].pdf_paragraph[0]), ids)

    def test_wrapped_entries_keep_bibliography_open(self):
        # 每条被切成 5 个碎片, 只有条目开头碎片是引用形态:
        # 页级密度会跌破 30%, 但两个引用形态的条目开头仍足以确认为文献页。
        doc = document(
            *[[paragraph("Body of the study with analysis text.")]
              for _ in range(10)],
            [paragraph("References", "title"),
             paragraph("[1] Q. Liu and S. Smith and T. Brown"),
             paragraph("Pollux co-adaptive cluster scheduling"),
             paragraph("for goodput optimized deep learning"),
             paragraph("workloads in large shared clusters"),
             paragraph("of gpu nodes, proceedings paper."),
             paragraph("[2] A. Peng and B. Shang and C. Doe"),
             paragraph("codifying character logic in"),
             paragraph("role playing language agents for"),
             paragraph("interactive systems and long"),
             paragraph("conversations, journal article.")],
            [paragraph("[3] C. Doe and D. Roe and E. Moe"),
             paragraph("cluster scheduling with elastic"),
             paragraph("resource allocation policies and"),
             paragraph("fairness constraints under"),
             paragraph("heterogeneous hardware.")],
        )
        ids = reference_skip.find_reference_paragraph_ids(doc)
        self.assertEqual(len(ids), 10)

    def test_author_contribution_prose_is_not_entry_evidence(self):
        # "Chen, L. designed ..." 与文献条目开头同形, 但不是引用形态:
        # 不计入条目开头证据, 密度不足时照常退出文献区。
        doc = document(
            [paragraph("References", "title"),
             paragraph("[1] Q. Liu, Pollux scheduling, doi 10.1145/1234"),
             paragraph("[2] A. Peng, Role-playing agents, arXiv:2606.17016")],
            [paragraph("Chen, L. designed the experiments and draft."),
             paragraph("Wang, M. analyzed the data and figures."),
             paragraph("The funders had no role in the study.")],
        )
        ids = reference_skip.find_reference_paragraph_ids(doc)
        for para in doc.page[1].pdf_paragraph:
            self.assertNotIn(id(para), ids)

    def test_unlabeled_enumerated_appendix_exits(self):
        # 无标题编号列表附录: 裸数字开头与编号文献同形, 但整组无年份/
        # doi/出处 -> 判为散文枚举页, 退出文献区(正文压比例防保险丝误发)。
        doc = document(
            *[[paragraph("Body of the study with analysis text.")]
              for _ in range(10)],
            [paragraph("References", "title"),
             paragraph("[1] Q. Liu, Pollux scheduling, doi 10.1145/1234"),
             paragraph("[2] A. Peng, Role-playing agents, arXiv:2606.17016"),
             paragraph("[3] B. Smith, Goodput optimization, 2021"),
             paragraph("[4] C. Doe, Cluster scheduling, 2020")],
            [paragraph("1. We first describe the algorithm steps."),
             paragraph("2. Then we prove the convergence properties."),
             paragraph("3. Finally we present ablation studies."),
             paragraph("The remaining discussion covers limitations.")],
            [paragraph("4. Additional hyperparameter tables are listed."),
             paragraph("5. More ablation results across seeds follow."),
             paragraph("Overall these results confirm the findings.")],
        )
        ids = reference_skip.find_reference_paragraph_ids(doc)
        self.assertEqual(len(ids), 4)
        for page in doc.page[11:]:
            for para in page.pdf_paragraph:
                self.assertNotIn(id(para), ids)

    def test_bare_numbered_bibliography_stays(self):
        # 裸数字编号(无方括号)的真文献条目带年份 -> 不算散文枚举页。
        doc = document(
            *[[paragraph("Body of the study with analysis text.")]
              for _ in range(10)],
            [paragraph("References", "title"),
             paragraph("1. Liu, Q. and Smith, S., Pollux scheduling, 2021."),
             paragraph("2. Peng, A. and Shang, B., Role-playing agents, 2025."),
             paragraph("3. Doe, C., Cluster scheduling, IEEE Trans., 2020.")],
            [paragraph("4. Roe, D., Serving systems, ICML, 2022."),
             paragraph("5. Moe, E., Mixed precision training, 2019.")],
        )
        ids = reference_skip.find_reference_paragraph_ids(doc)
        self.assertEqual(len(ids), 5)

    def test_numbered_section_heading_label_exits(self):
        # 同页文献续行 + "A.1 Further Ablation Results" 式编号小节(带
        # heading 标签): 密度不足以退出, 由段落级 A.1 规则救回附录。
        doc = document(
            *[[paragraph("Body of the study with analysis text.")]
              for _ in range(10)],
            [paragraph("References", "title"),
             paragraph("[1] Q. Liu, Pollux scheduling, 2024"),
             paragraph("[2] A. Peng, Role-playing agents, 2025")],
            [paragraph("[3] C. Doe, Cluster scheduling, 2023"),
             paragraph("[4] D. Roe, Serving systems, 2022"),
             paragraph("[5] E. Moe, Mixed precision training, 2019"),
             paragraph("A.1 Further Ablation Results", "section heading"),
             paragraph("We report additional ablation results here."),
             paragraph("Trends are consistent across all seeds.")],
        )
        ids = reference_skip.find_reference_paragraph_ids(doc)
        self.assertEqual(
            [_t.unicode for page in doc.page for _t in page.pdf_paragraph
             if id(_t) in ids],
            [
                "[1] Q. Liu, Pollux scheduling, 2024",
                "[2] A. Peng, Role-playing agents, 2025",
                "[3] C. Doe, Cluster scheduling, 2023",
                "[4] D. Roe, Serving systems, 2022",
                "[5] E. Moe, Mixed precision training, 2019",
            ],
        )

    def test_unknown_version_fails_closed(self):
        with patch.object(reference_skip, "version", return_value="0.6.2"):
            self.assertFalse(reference_skip.policy_supported())

    def test_reference_only_command_and_original_legacy_path(self):
        old = ["pdf2zh_next", "file.pdf"]
        self.assertIs(table_runtime.prepare_table_runtime_command(old), old)
        command = [
            sys.executable, "-m", "pdf2zh_next", "file.pdf",
            "--zotero-reference-skip",
        ]
        wrapped = table_runtime.prepare_table_runtime_command(command)
        self.assertEqual(wrapped[:3], [
            sys.executable, "-u", str(table_runtime.Path(
                table_runtime.__file__
            ).with_name("table_runner.py"))
        ])
        self.assertEqual(
            wrapped[3:],
            ["none", "--zotero-reference-skip", "file.pdf"],
        )
        both = table_runtime.prepare_table_runtime_command(
            command + ["--zotero-table-mode", "fixed"]
        )
        self.assertEqual(both[3:5], ["fixed", "--zotero-reference-skip"])

    def test_reference_pref_off_for_old_requests_and_legacy_engine(self):
        with patch("sys.stdout", new_callable=__import__("io").StringIO):
            self.assertFalse(Config({"engine": "pdf2zh_next"}).skip_references)
            self.assertFalse(Config({
                "engine": "pdf2zh", "skipReferences": "true"
            }).skip_references)
            self.assertTrue(Config({
                "engine": "pdf2zh_next", "skipReferences": "true"
            }).skip_references)


class HookLifecycleTests(unittest.TestCase):
    def test_translation_and_glossary_skip_and_restore(self):
        class Progress:
            def __init__(self):
                self.count = 0

            def advance(self, count):
                self.count += count

        class Executor:
            def __init__(self):
                self.batches = []

            def submit(self, task, batch, *args, **kwargs):
                self.batches.append(batch)

        class Main:
            def translate(self, docs):
                self.seen = []
                self.progress = Progress()
                self.executor = Executor()
                translated = set()
                for page in docs.page:
                    self.process_page(
                        page, self.executor, self.progress,
                        object(), object(), translated,
                    )
                return self.seen

            def _should_translate_paragraph(self, paragraph, *args, **kwargs):
                return True

            def process_page(
                self, page, executor, pbar=None, tracker=None,
                executor2=None, translated_ids=None,
            ):
                selected = [
                    item for item in page.pdf_paragraph
                    if self._should_translate_paragraph(item)
                ]
                self.seen.extend(selected)
                if selected:
                    batch = SimpleNamespace(
                        paragraphs=selected, pages=[page] * len(selected)
                    )
                    executor.submit(lambda x: x, batch)

        class Terms:
            def procress(self, docs):
                self.seen = []
                self.progress = Progress()
                for page in docs.page:
                    self.process_page(page, Executor(), self.progress, object())
                return self.seen

            def process_page(self, page, executor, pbar=None, tracker=None):
                self.seen.extend(page.pdf_paragraph)

        class Plain:
            def translate(self, docs):
                self.seen = []
                self.progress = Progress()
                self.executor = Executor()
                for page in docs.page:
                    self.process_page(
                        page, self.executor, self.progress, object()
                    )
                return self.seen

            def process_page(self, page, executor, pbar=None, tracker=None):
                self.seen.extend(page.pdf_paragraph)
                for item in page.pdf_paragraph:
                    executor.submit(lambda p: p, item, page)

        original_plain_translate = Plain.translate
        original_plain_page = Plain.process_page
        original_translate = Main.translate
        original_process = Main.process_page
        original_terms = Terms.procress
        names = [
            "babeldoc",
            "babeldoc.format",
            "babeldoc.format.pdf",
            "babeldoc.format.pdf.document_il",
            "babeldoc.format.pdf.document_il.midend",
        ]
        modules = {name: ModuleType(name) for name in names}
        for module in modules.values():
            module.__path__ = []
        main_key = (
            "babeldoc.format.pdf.document_il.midend.il_translator_llm_only"
        )
        term_key = (
            "babeldoc.format.pdf.document_il.midend.automatic_term_extractor"
        )
        modules[main_key] = ModuleType(main_key)
        modules[main_key].ILTranslatorLLMOnly = Main
        modules[term_key] = ModuleType(term_key)
        modules[term_key].AutomaticTermExtractor = Terms
        plain_key = "babeldoc.format.pdf.document_il.midend.il_translator"
        modules[plain_key] = ModuleType(plain_key)
        modules[plain_key].ILTranslator = Plain
        doc = document(
            [paragraph("References", "title"),
             paragraph("[1] Wang, Research, 2022"),
             paragraph("[2] Zhang, More Research, 2023")],
            [paragraph("Appendix A", "title"),
             paragraph("Extra proof")],
        )
        with (
            patch.dict(sys.modules, modules),
            patch.object(reference_skip, "policy_supported", return_value=True),
            patch.object(reference_skip, "version", return_value="0.6.4"),
        ):
            restore = reference_skip.install_reference_skip_policy()
            try:
                main = Main()
                visible = main.translate(doc)
                self.assertEqual(
                    [p.unicode for p in visible],
                    ["References", "Appendix A", "Extra proof"],
                )
                self.assertEqual(main.progress.count, 2)
                for batch in main.executor.batches:
                    expected_page = next(
                        page for page in doc.page
                        if any(
                            id(p) == id(q)
                            for p in batch.paragraphs
                            for q in page.pdf_paragraph
                        )
                    )
                    self.assertIs(batch.pages[0], expected_page)
                term = Terms()
                self.assertEqual(
                    [p.unicode for p in term.procress(doc)],
                    ["References", "Appendix A", "Extra proof"],
                )
                self.assertEqual(term.progress.count, 2)
                plain = Plain()
                self.assertEqual(
                    [p.unicode for p in plain.translate(doc)],
                    ["References", "Appendix A", "Extra proof"],
                )
                self.assertEqual(plain.progress.count, 2)
            finally:
                restore()
            self.assertIs(Main.translate, original_translate)
            self.assertIs(Main.process_page, original_process)
            self.assertIs(Terms.procress, original_terms)
            self.assertIs(Plain.translate, original_plain_translate)
            self.assertIs(Plain.process_page, original_plain_page)


if __name__ == "__main__":
    unittest.main()
