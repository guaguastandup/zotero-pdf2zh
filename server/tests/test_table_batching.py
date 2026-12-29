"""Table batches must not attach fields to BabelDOC's slotted page."""

import unittest
from dataclasses import dataclass
from types import SimpleNamespace

from utils.table_batching import process_page_in_table_batches


@dataclass(slots=True)
class _Paragraph:
    layout_label: str
    layout_id: int
    text: str


@dataclass(slots=True)
class _Page:
    pdf_paragraph: list


class TableBatchTests(unittest.TestCase):
    def test_slotted_page_splits_without_growing_attributes(self):
        page = _Page(
            [
                _Paragraph("body", 0, "intro"),
                _Paragraph("table_text", 7, "ByteNet"),
                _Paragraph("table_text", 7, "23.75"),
            ]
        )
        seen = []

        class Executor:
            def submit(self, function, batch, *args, **kwargs):
                seen.append(("pages", batch.pages))

        def native(translator, view, executor, *args, **kwargs):
            seen.append(("paragraphs", [item.text for item in view.pdf_paragraph]))
            executor.submit(
                None, SimpleNamespace(paragraphs=view.pdf_paragraph, pages=None)
            )

        process_page_in_table_batches(native, None, page, Executor())
        self.assertEqual(
            seen,
            [
                ("paragraphs", ["intro"]),
                ("pages", [page]),
                ("paragraphs", ["ByteNet", "23.75"]),
                ("pages", [page, page]),
            ],
        )
        self.assertEqual(
            [item.text for item in page.pdf_paragraph],
            ["intro", "ByteNet", "23.75"],
        )


if __name__ == "__main__":
    unittest.main()
