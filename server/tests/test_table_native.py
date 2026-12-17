"""Synthetic ruled-cell tests for the validated native layout adapter; no model/API calls."""
import unittest
from types import SimpleNamespace
import pymupdf
import numpy as np
from utils.table_native import NativeTableModel, cell_layouts

class NativeTableTests(unittest.TestCase):
    def setUp(self):
        self.doc = pymupdf.open()
        self.addCleanup(self.doc.close)
        self.page = self.doc.new_page()
        for x in (50, 200, 350):
            self.page.draw_line((x, 100), (x, 200))
        for y in (100, 150, 200):
            self.page.draw_line((50, y), (350, y))
        for x,y,text in ((60,125,'Treatment'),(210,125,'Outcome'),(60,175,'Control'),(210,175,'12.5')):
            self.page.insert_text((x,y),text)

    def run_model(self, mode, config=None):
        original = SimpleNamespace(names={0:'table'}, boxes=[SimpleNamespace(cls=0,xyxy=(50,100,350,200),conf=np.float64(1))])
        class Model:
            def handle_document(model, pages, *args):
                yield pages[0], original
        model = NativeTableModel(Model(),mode)
        result = list(model.handle_document([SimpleNamespace(page_number=0)],self.doc,config,None))[0][1]
        self.assertEqual(original.boxes[0].cls,0)
        return result

    def test_fixed_separates_cells_and_protects_numbers(self):
        self.assertEqual(len(cell_layouts(self.page,(50,100,350,200))),4)
        result=self.run_model('fixed')
        self.assertEqual([result.names[b.cls] for b in result.boxes].count('plain text'),3)
        self.assertEqual([result.names[b.cls] for b in result.boxes].count('reference'),1)

    def test_preserve_protects_whole_table(self):
        result=self.run_model('preserve')
        self.assertEqual([result.names[b.cls] for b in result.boxes],['reference'])

    def test_ambiguous_text_outside_cells_keeps_original(self):
        self.page.insert_text((51,95),'Unassigned')
        self.assertIsNone(cell_layouts(self.page,(45,70,360,205)))

    def test_invisible_ocr_text_keeps_table_native(self):
        self.page.insert_text((60, 140), 'Invisible OCR text', render_mode=3)
        self.assertIsNone(cell_layouts(self.page, (50, 100, 350, 200)))

    def test_auto_ocr_detected_late_keeps_native_boxes(self):
        result = self.run_model("fixed", SimpleNamespace(ocr_workaround=True))
        self.assertEqual([result.names[b.cls] for b in result.boxes], ["table"])

    def test_071_auto_ocr_flag_does_not_block_digital_tables(self):
        from unittest.mock import patch
        from pdf2zh_next import high_level
        from utils.table_native import install_native_table_policy
        for forced in (True, False):
            config = SimpleNamespace(doc_layout_model=SimpleNamespace(),
                                     ocr_workaround=forced, auto_enable_ocr_workaround=not forced)
            with patch.object(high_level, "create_babeldoc_config", return_value=config):
                restore = install_native_table_policy("fixed")
                try:
                    if forced:
                        with self.assertRaisesRegex(ValueError, "OCR workaround"):
                            high_level.create_babeldoc_config()
                    else:
                        self.assertIsInstance(high_level.create_babeldoc_config().doc_layout_model, NativeTableModel)
                finally:
                    restore()

    def test_082_real_ocr_config_defaults_and_forced_mode(self):
        from importlib.metadata import version
        from unittest.mock import patch
        if version('BabelDOC') != '0.8.2':
            self.skipTest('requires BabelDOC 0.8.2 OCR modes')
        import tempfile
        from pathlib import Path
        from pdf2zh_next import high_level
        from babeldoc.format.pdf.translation_config import TranslationConfig
        from utils.table_native import install_native_table_policy
        with tempfile.TemporaryDirectory() as tmp:
            for options, expected in [({}, 'auto'), ({'ocr_mode':'auto'}, 'auto'),
                                      ({'auto_enable_ocr_workaround':True}, 'auto'),
                                      ({'ocr_mode':'off'}, 'off'), ({'ocr_mode':'on'}, 'on'),
                                      ({'ocr_workaround':True,'auto_enable_ocr_workaround':True}, 'on')]:
                config = TranslationConfig(None, Path(tmp)/'sample.pdf', 'en', 'zh', SimpleNamespace(),
                                           working_dir=Path(tmp)/'work', output_dir=Path(tmp)/'out', **options)
                self.assertEqual(config.resolved_ocr_mode, expected)
                with patch.object(high_level, 'create_babeldoc_config', return_value=config):
                    restore = install_native_table_policy('fixed')
                    try:
                        if expected == 'on':
                            with self.assertRaises(ValueError):
                                high_level.create_babeldoc_config()
                        else:
                            self.assertIsInstance(high_level.create_babeldoc_config().doc_layout_model, NativeTableModel)
                    finally:
                        restore()

    def test_rotated_page_keeps_table(self):
        self.page.set_rotation(90)
        result=self.run_model('fixed')
        self.assertEqual([result.names[b.cls] for b in result.boxes],['reference'])

    def test_hook_installs_and_restores_with_reference_and_math(self):
        from unittest.mock import patch
        from pdf2zh_next import high_level
        from babeldoc import rust_layout_service
        from utils.table_process import _install_policies
        from utils.reference_layout import ReferenceLayoutModel
        native_needs = rust_layout_service.needs_characters
        def create():
            return SimpleNamespace(doc_layout_model=SimpleNamespace(), ocr_workaround=False,
                                   auto_enable_ocr_workaround=False)
        with patch.object(high_level, 'create_babeldoc_config', create), patch('utils.math_compat.prepare_input', return_value=(None,set(),{})):
            restore = _install_policies('fixed', True, math_compat=True)
            try:
                config = high_level.create_babeldoc_config()
                self.assertIsInstance(config.doc_layout_model, NativeTableModel)
                self.assertIsInstance(config.doc_layout_model.model, ReferenceLayoutModel)
                self.assertFalse(config.translate_table_text)
            finally:
                restore()
            self.assertIs(high_level.create_babeldoc_config, create)
            self.assertIs(rust_layout_service.needs_characters, native_needs)

    def test_fixed_installs_shared_geometry_for_borderless_tables(self):
        from unittest.mock import patch
        from pdf2zh_next import high_level
        from utils import table_runtime
        config = SimpleNamespace(doc_layout_model=SimpleNamespace(), ocr_workaround=False)
        with patch.object(high_level, "create_babeldoc_config", return_value=config), patch.object(
            table_runtime, "assemble_table_cells", wraps=table_runtime.assemble_table_cells
        ) as assemble:
            restore = table_runtime.install_table_policy("fixed")
            try:
                model = high_level.create_babeldoc_config().doc_layout_model
                self.assertIs(model.recover_cells, table_runtime.recover_table_cells)
                cells = self.compact_table(16, model.recover_cells)
                assemble.assert_called_once()
                self.assertEqual(len(cells), 8)
            finally:
                restore()

    def test_widely_spaced_source_headers_survive_coalescing(self):
        from utils.table_runtime import split_table_lines
        page = self.doc.new_page()
        for row in range(4):
            for col in range(3):
                page.insert_text((60 + 120 * col, 100 + 20 * row),
                                 f"Score {col}" if not row else "Example")

        def merged_header(chars, *args):
            lines = list(split_table_lines(chars))
            units = [[sum(lines[0], [])]] + [[run] for line in lines[1:] for run in line]
            return lines, [], [], units, []

        cells = cell_layouts(page, (45, 75, 400, 180), merged_header)
        self.assertEqual([t for _, t in cells[:3]], ["Score 0", "Score 1", "Score 2"])

    def test_borderless_table_uses_verified_word_assignment(self):
        doc=pymupdf.open()
        self.addCleanup(doc.close)
        page=doc.new_page()
        for row, (label,value) in enumerate(zip(['Group','Control','Treatment','Combined'],['Result','12.5','24.8','30.0'])):
            page.insert_text((60,120+35*row),label)
            page.insert_text((250,120+35*row),value)
        cells=cell_layouts(page,(50,90,400,250))
        self.assertIsNotNone(cells)
        self.assertEqual(len(cells),8)
        self.assertIn('12.5',[text for _,text in cells])

    def compact_table(self, spacing, recover_cells=None):
        page = self.doc.new_page()
        labels = ['Group', 'Control', 'Treatment', 'Combined']
        for row, label in enumerate(labels):
            page.insert_text((60, 120 + spacing * row), label)
            page.insert_text((250, 118 + spacing * row), str(100 + row))
        return cell_layouts(page, (50, 90, 400, 250), recover_cells)

    def test_compact_rows_retry_without_inferred_padding(self):
        cells = self.compact_table(16)
        self.assertIsNotNone(cells)
        self.assertCountEqual([text for _, text in cells], [
            'Group', 'Control', 'Treatment', 'Combined', '100', '101', '102', '103',
        ])

    def test_overlapping_word_boxes_still_protect_table(self):
        self.assertIsNone(self.compact_table(15))

    def test_partial_conflict_only_protects_affected_cells(self):
        from utils.table_native import _protect_conflicts
        header = pymupdf.Rect(0, 0, 50, 10)
        a, b = pymupdf.Rect(0, 20, 15, 31), pymupdf.Rect(0, 30, 15, 40)
        clean, protected = _protect_conflicts([header, a, b])
        self.assertEqual(clean, [header])
        self.assertEqual(protected, [a | b])

    def test_two_aligned_rows_can_use_source_geometry(self):
        from utils.table_native import _source_cells
        from utils.table_runtime import recover_table_cells
        page = self.doc.new_page()
        for row, texts in enumerate([("Score", "A", "B"), ("Value", "12", "34")]):
            for col, text in enumerate(texts):
                page.insert_text((60 + 80 * col, 100 + 20 * row), text)
        boxes = _source_cells(page, page.rect, page.get_text("rawdict")["blocks"], recover_table_cells)
        self.assertEqual(len(boxes), 6)

    def test_thumbnail_rows_keep_names_and_reject_text_over_image(self):
        from utils.table_native import _image_rows
        rect = pymupdf.Rect
        images = [rect(40, 20, 80, 60), rect(40, 70, 80, 110)]
        names = [rect(0, 30, 20, 40), rect(0, 80, 20, 90)]
        descriptions = [rect(90, 30, 180, 40), rect(90, 58, 180, 66), rect(90, 80, 180, 90)]
        clean, protected = _image_rows(names + descriptions, images)
        self.assertEqual(protected, names)
        self.assertEqual(clean, [descriptions[0] | descriptions[1], descriptions[2]])
        self.assertFalse(_image_rows(names + descriptions + [rect(30, 30, 50, 40)], images))

    def test_joined_metric_word_requires_complete_glyph_coverage(self):
        from utils.table_native import _valid_cells
        rect = pymupdf.Rect
        boxes = [rect(0, 0, 10, 10), rect(12, 0, 24, 10)]
        words = [(0, 0, 24, 10, "AB")]
        chars = [{"c": c, "bbox": tuple(b)} for c, b in zip("AB", boxes)]
        blocks = [{"lines": [{"spans": [{"chars": chars}]}]}]
        region = rect(0, 0, 24, 10)
        self.assertTrue(_valid_cells(boxes, words, region, blocks))
        self.assertFalse(_valid_cells(boxes[:1], words, region, blocks))
        self.assertFalse(_valid_cells(boxes, [(0, 0, 24, 10, "Ab")], region, blocks))

    def test_spanning_source_name_is_protected_from_single_line_reflow(self):
        from utils.table_runtime import split_table_lines
        page = self.doc.new_page()
        for row, label in enumerate(["First", "Second", "Third"]):
            page.insert_text((55, 105 + row * 20), label)
            page.insert_text((200, 105 + row * 20), str(row + 1))

        def grouped(chars, *args):
            lines = list(split_table_lines(chars))
            name = [line[0] for line in lines]
            return lines, [], [name], [name] + [[line[1]] for line in lines], []

        cells = cell_layouts(page, (40, 85, 240, 165), grouped)
        self.assertEqual([text for _, text in cells], ["", "1", "2", "3"])

    def test_compact_gutters_keep_intervals_and_comparisons_whole(self):
        from utils.table_native import _compact_columns
        rect = pymupdf.Rect
        headers = [rect(0, 3, 30, 13), rect(50, 3, 91, 13), rect(112, 3, 150, 13)]
        boxes = headers + [rect(0, y, 160, y + 10) for y in (20, 32, 44)]
        row = [(0, 16, "Model"), (18, 39, "−Other"), (42, 56, "+1"),
               (58, 99, "[0, 2]"), (102, 116, "+2"), (118, 160, "[1, 3]")]
        words = [(x, y, r, y + 10, t) for y in (20, 32, 44) for x, r, t in row]
        cuts = _compact_columns(boxes, words, [0, 16, 60])
        self.assertEqual(cuts[3:6], [rect(0, 20, 39, 30), rect(42, 20, 99, 30),
                                    rect(102, 20, 160, 30)])
        words[1] = (18, 20, 42, 30, "−Longer")
        self.assertIs(_compact_columns(boxes, words, [0, 16, 60]), boxes)

    def test_compact_rows_group_only_centered_names_in_repeated_bands(self):
        from utils.table_native import _compact_columns
        rect = pymupdf.Rect
        labels = [rect(x, 3, x + 20, 13) for x in (0, 43, 86, 115)]
        boxes = labels + [rect(0, y, 135, y + 10) for y in (20, 32, 48, 60)]
        words = []
        for i, y in enumerate((20, 32, 48, 60)):
            inset = 8 if i % 2 else 0
            words.extend([(inset, y, 40 - inset, y + 10, "Label"),
                          (43, y, 83, y + 10, "Input"),
                          (86, y, 112, y + 10, "0.47"),
                          (115, y, 135, y + 10, "0.56")])
        cells = _compact_columns(boxes, words, [0, 16, 45, 75])
        self.assertEqual(len(cells), 18)
        self.assertEqual(cells[4], rect(0, 20, 40, 42))
        self.assertEqual(cells[5], rect(43, 20, 83, 30))

    def test_local_conflict_does_not_discard_neighbor(self):
        from utils.table_native import _local_layout
        rect = pymupdf.Rect
        cells = _local_layout(self.page, self.page.rect,
            [(10, 10, 16, 20, "a"), (60, 115, 72, 124, "b")],
            [rect(10, 10, 20, 20), rect(55, 105, 150, 140)],
            [rect(18, 10, 24, 20)], [], set())
        self.assertEqual(len(cells), 2)
        self.assertIn("Treatment", cells[0][1])
        self.assertEqual(cells[1][1], "")

    def test_local_layout_rejects_missing_word(self):
        from utils.table_native import _local_layout
        self.assertIsNone(_local_layout(self.page, self.page.rect,
            [(150, 150, 160, 160, "lost")], [pymupdf.Rect(0, 0, 50, 50)], [], [], set()))

    def test_semantic_overlap_can_split_or_join_without_rewriting(self):
        from utils.table_native import _resolve_lines
        rect = pymupdf.Rect
        boxes = [rect(55, 100, 120, 110), rect(55, 109.8, 120, 120)]
        words = [(*tuple(b), t) for b, t in zip(boxes, ["Target", "quality"])]
        def resolve(response):
            return _resolve_lines(self.page, self.page.rect, boxes, words,
                                  SimpleNamespace(llm_translate=lambda prompt: response))
        separate = resolve('{"is_code":false,"merge_groups":[]}')
        self.assertEqual([t for _, t in separate], ["Target", "quality"])
        self.assertEqual(separate[0][0][3], separate[1][0][1])
        joined = resolve('{"is_code":false,"merge_groups":[[0,1]]}')
        self.assertEqual([t for _, t in joined], ["Target quality"])
        self.assertIsNone(resolve("invalid"))

    def test_rust_layout_config_passes_translator(self):
        from unittest.mock import patch
        translator = object()
        with patch("utils.table_native.cell_layouts", wraps=cell_layouts) as detect:
            self.run_model("fixed", SimpleNamespace(_config=SimpleNamespace(translator=translator)))
            self.assertIs(detect.call_args.args[-1], translator)

    def test_source_column_alignment_and_row_center(self):
        from utils.table_alignment import anchors
        for mode, factor in [('left', 0), ('center', .5), ('right', 1)]:
            cells = [((50-factor*w, y, 50+(1-factor)*w, y+8), 'Title')
                     for y, w in [(0, 20), (12, 30), (24, 40)]]
            cells.extend([((100, .4, 110, 8.4), '12'), ((120, .4, 130, 8.4), '22')])
            self.assertEqual(next(anchors(cells))[1:], (mode, 50, 4.4))

    def test_metric_range_preserves_source_font_without_blocking_prose(self):
        from utils.table_runtime import protected_run
        for label in ("H2RCore (0–100)", "mAP（0-100）", "F1 (0.0–1.0)"):
            self.assertTrue(protected_run(label))
        for text in ("Video Quality (M5)", "Score (0–100)", "Action (M2)"):
            self.assertFalse(protected_run(text))

    def test_table_prompt_scopes_rules_and_keeps_real_translations(self):
        import json
        from utils.table_native import _translate_cells, _cell_key
        marker = "## Here is the input:"
        texts = ["mAP (0–100)", "Video Quality (M5)", "Body text"]
        prompt = marker + json.dumps([dict(id=i, input=t) for i, t in enumerate(texts)])
        def call(p):
            self.assertIn("Table cell IDs: 0, 1.", p)
            self.assertTrue(p.endswith(prompt))
            return json.dumps([dict(id=0, output="mAP（0–100）"),
                               dict(id=1, output="视频质量 (M5)"),
                               dict(id=2, output="正文")])
        result = json.loads(_translate_cells(call, prompt, {_cell_key(t) for t in texts[:2]}))
        self.assertEqual([r["output"] for r in result], [texts[0], "视频质量 (M5)", "正文"])
        self.assertEqual(_translate_cells(str, prompt, {"unrelated"}), prompt)

    def test_table_prompt_tolerates_non_json_and_preserves_tags(self):
        from utils.table_native import _translate_cells
        prompt = "Now translate the following text: Model <b1>(v2)"
        result = _translate_cells(lambda p: "Model<b1>（v2）", prompt, {"Model(v2)"})
        self.assertEqual(result, "Model <b1>(v2)")
        self.assertEqual(_translate_cells(str, "## Here is the input: invalid", {"x"}),
                         "## Here is the input: invalid")

    def test_table_prompt_real_rust_callback_and_restore(self):
        from babeldoc.rust_translation_service import RustTranslatorService
        from utils.table_native import install_native_table_policy
        original = RustTranslatorService.llm_translate
        model = NativeTableModel(SimpleNamespace(), "fixed")
        model.cell_keys.add("mAP(v2)")
        seen = []
        def respond(prompt, **kwargs):
            seen.append(prompt)
            return "mAP（v2）"
        service = RustTranslatorService(SimpleNamespace(llm_translate=respond),
                                        SimpleNamespace(doc_layout_model=model))
        restore = install_native_table_policy("fixed")
        try:
            self.assertEqual(service.llm_translate("Now translate the following text: mAP (v2)"), "mAP (v2)")
            self.assertIn("character for character", seen[0])
        finally:
            restore()
        self.assertIs(RustTranslatorService.llm_translate, original)
