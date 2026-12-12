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
