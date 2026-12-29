"""Cell boxes and number tokens stay put once a table grid is locked."""

import unittest
from types import SimpleNamespace

from utils.table_cells import grid_is_locked, numbers_kept
from utils.table_mode import resolve_table_mode, runnable_table_mode
from utils.table_runtime import resolve_table_units, split_unresolved_header


def cell(text, x, right, y=0, bottom=8):
    return [
        [
            SimpleNamespace(
                char_unicode=ch,
                visual_bbox=SimpleNamespace(
                    box=SimpleNamespace(x=x, x2=right, y=y, y2=bottom)
                ),
            )
            for ch in text
        ]
    ]


class TableCellTests(unittest.TestCase):
    def test_separated_cells_lock_and_skip_regrouping(self):
        units = [cell("ByteNet", 0, 40), cell("23.75", 80, 120)]
        self.assertTrue(grid_is_locked(units))

    def test_overlapping_cells_stay_unlocked(self):
        units = [cell("23.75", 0, 50), cell("39.2", 40, 90)]
        self.assertFalse(grid_is_locked(units))

    def test_a_glyph_shared_by_two_cells_stays_unlocked(self):
        shared = cell("23.75", 0, 40)[0]
        self.assertFalse(grid_is_locked([ [shared], [shared] ]))

    def test_changed_number_tokens_are_rejected(self):
        self.assertTrue(numbers_kept("BLEU 23.75", "BLEU 23.75"))
        self.assertFalse(numbers_kept("23.75", "39.2"))
        self.assertFalse(numbers_kept("23.75 39.2", "39.2 23.75"))
        self.assertFalse(numbers_kept("ByteNet [18]", "字节网"))

    def test_locked_grid_skips_structure_request_and_header_split(self):
        units = [cell("ByteNet", 0, 40), cell("23.75", 80, 120)]

        def analyze(current, status):
            raise AssertionError("structure request")

        out, analysis, status = resolve_table_units(units, analyze)
        self.assertIs(out, units)
        self.assertIs(analysis, units)
        self.assertEqual(status, {"success": True, "locked_grid": True})
        # Four centers would enter the splitter. A locked cell must return
        # before that, including when the glyphs have no font metrics.
        self.assertIsNone(
            split_unresolved_header(
                units[0],
                units,
                None,
                [10, 20, 30, 40],
                locked=True,
                key=frozenset(),
                policies={},
            )
        )

    def test_overlapping_cells_still_reach_structure_analysis(self):
        units = [cell("23.75", 0, 50), cell("39.2", 40, 90)]
        seen = {}

        def analyze(current, status):
            seen["called"] = True
            status["success"] = True
            return ["grouped"], current

        out, analysis, status = resolve_table_units(units, analyze)
        self.assertTrue(seen["called"])
        self.assertEqual(out, ["grouped"])
        self.assertIs(analysis, units)
        self.assertEqual(status, {"success": True})
        self.assertIsNone(
            split_unresolved_header(
                units[0],
                units,
                None,
                [10, 20, 30, 40],
                locked=False,
                key=frozenset({1}),
                policies={frozenset({1}): None},
            )
        )

    def test_table_translation_without_a_mode_stays_on_the_engine_path(self):
        mode, inferred = resolve_table_mode(
            None, translate_table_text=True, engine="pdf2zh_next"
        )
        self.assertEqual((mode, inferred), (None, False))
        mode, inferred = resolve_table_mode(
            None, translate_table_text=False, engine="pdf2zh_next"
        )
        self.assertEqual((mode, inferred), (None, False))
        mode, inferred = resolve_table_mode(
            "preserve", translate_table_text=True, engine="pdf2zh_next"
        )
        self.assertEqual((mode, inferred), ("preserve", False))

    def test_adapterless_preserve_stays_untranslated(self):
        self.assertEqual(
            runnable_table_mode(
                "preserve", translate_table_text=False, adapter_available=False
            ),
            (None, False),
        )
        self.assertEqual(
            runnable_table_mode(
                "preserve", translate_table_text=True, adapter_available=True
            ),
            ("preserve", True),
        )
        self.assertEqual(
            runnable_table_mode(
                "fixed", translate_table_text=False, adapter_available=False
            ),
            ("fixed", False),
        )


if __name__ == "__main__":
    unittest.main()
