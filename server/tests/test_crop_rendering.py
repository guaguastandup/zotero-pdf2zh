import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf

from utils.cropper import Cropper
from utils.task_manager import TaskManager


class CropRenderingTests(unittest.TestCase):
    def test_both_columns_remain_visible_after_crop_compare(self):
        # Exercise actual PDF serialization and raster rendering, not just text
        # extraction: selectable text alone does not establish visibility.
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "sample.TB_dual.pdf"
            result = Path(tmp) / "sample.crop-compare.pdf"
            labels = (("ORIGINAL_LEFT", "ORIGINAL_RIGHT"), ("TRANSLATED_LEFT", "TRANSLATED_RIGHT"))
            with pymupdf.open() as document:
                for left, right in labels:
                    page = document.new_page(width=600, height=800)
                    page.insert_text((90, 180), left, fontsize=12, color=(0, 0, 0))
                    page.insert_text((370, 180), right, fontsize=12, color=(0, 0, 0))
                document.save(source)
            config = SimpleNamespace(pdf_w_offset=40, pdf_h_offset=20, pdf_offset_ratio=5)
            with contextlib.redirect_stdout(io.StringIO()):
                Cropper().crop_pdf(config, str(source), "dual", str(result), "crop-compare")
            with pymupdf.open(result) as document:
                self.assertEqual(len(document), 2)
                for index, page in enumerate(document):
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
                    matrix = page.rect.torect(pix.irect)
                    for pair in labels:
                        hits = page.search_for(pair[index])
                        self.assertEqual(len(hits), 1)
                        white_fraction, _ = pix.color_topusage(clip=hits[0] * matrix)
                        self.assertLess(white_fraction, 0.98, f"Invisible text: {pair[index]}")

    def test_crop_compare_warns_once_without_changing_the_selected_layout(self):
        manager = TaskManager()
        manager.add_task("crop", {"warnings": ["existing"]})
        config = SimpleNamespace(pdf_w_offset=40, pdf_h_offset=20, pdf_offset_ratio=5)
        with pymupdf.open() as source, pymupdf.open() as result:
            for i in range(4):
                page = source.new_page(width=600, height=800)
                page.insert_text((80, 120), "Left column")
                page.insert_text((360, 120), "Right column")
                if i >= 2:
                    page.insert_text((230, 160), "A heading across both columns", fontsize=16)
            with patch("utils.cropper.task_manager", manager), manager.bind_current_task("crop"):
                Cropper()._process_crop_compare(source, result, config)
            self.assertEqual(len(result), 4)
        warnings = manager.get_task("crop")["warnings"]
        self.assertEqual(len(warnings), 2)
        self.assertEqual(warnings[0], "existing")
        self.assertIn("第 3 页", warnings[1])

    def test_crop_compare_checks_the_overlap_and_images(self):
        config = SimpleNamespace(pdf_w_offset=40, pdf_h_offset=20, pdf_offset_ratio=5)
        for rect, expected in [((280, 200, 320, 240), True), ((294, 200, 306, 240), False)]:
            with self.subTest(rect=rect), pymupdf.open() as source, pymupdf.open() as result:
                page = source.new_page(width=600, height=800)
                image = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 8, 8), False)
                image.clear_with(80)
                page.insert_image(rect, pixmap=image, keep_proportion=False)
                manager = TaskManager()
                manager.add_task("crop", {"warnings": []})
                with patch("utils.cropper.task_manager", manager), manager.bind_current_task("crop"):
                    Cropper()._process_crop_compare(source, result, config)
                self.assertEqual(bool(manager.get_task("crop").get("warnings")), expected)


if __name__ == "__main__":
    unittest.main()
