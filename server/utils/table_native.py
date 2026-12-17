"""BabelDOC 0.7.1/0.8.2 table policy at the Python-to-Rust layout boundary.

Only detected cells with a complete text assignment are promoted to text layouts.
Ambiguous, rotated and cropped tables remain protected. Installed engines and
input PDFs are never modified. Rust owns translation and final typesetting.
"""
import copy
import logging
from utils.hook_report import record as report_effect
from types import SimpleNamespace

logger = logging.getLogger(__name__)


def cell_layouts(native, bounds):
    """Return disjoint cell boxes, or None if text cannot be assigned safely."""
    import pymupdf
    def preserve(reason):
        logger.info("Table preserved on page %s: %s", native.number + 1, reason)
        return None

    region = pymupdf.Rect(bounds)
    if any((region & pymupdf.Rect(image['bbox'])).get_area() > 0
           for image in native.get_image_info()):
        return preserve("overlapping image")
    for block in native.get_text('dict', clip=region).get('blocks', []):
        if any(tuple(line.get('dir', (1, 0))) != (1, 0) for line in block.get('lines', [])):
            return preserve("rotated text")
    # Invisible OCR/duplicate text must retain native paragraph classification.
    if any(span.get('type') == 3 and (pymupdf.Rect(span['bbox']) & region).get_area() > 0
           for span in native.get_texttrace()):
        return preserve("invisible text")
    finder = native.find_tables(clip=region, strategy="lines_strict")
    tables = list(finder.tables)
    inferred = not tables
    if not tables:
        # Restrict text inference to regions already identified as tables by the
        # layout model. Require multiple rows/columns; never promote prose blocks.
        finder = native.find_tables(clip=region, strategy="text", min_words_vertical=3)
        tables = [table for table in finder.tables if table.row_count >= 3 and table.col_count >= 2]
    cells = sorted(set(tuple(c) for table in tables for c in table.cells if c))
    if not cells:
        return preserve("no reliable grid")
    rectangles = [pymupdf.Rect(c) for c in cells]
    words = native.get_text("words", clip=region)
    if inferred:
        expanded = []
        for cell in rectangles:
            assigned = [pymupdf.Rect(w[:4]) for w in words
                        if cell.contains(pymupdf.Point((w[0]+w[2])/2, (w[1]+w[3])/2))]
            if not assigned:
                continue
            box = pymupdf.Rect(cell)
            for word in assigned:
                box |= word
            expanded.append(box)
        rectangles = expanded
    if any(not region.contains(r) for r in rectangles):
        return preserve("cell outside table")
    if any((a & b).get_area() > 0.1 for i, a in enumerate(rectangles) for b in rectangles[i+1:]):
        return preserve("overlapping cells")
    words = native.get_text("words", clip=region)
    for word in words:
        rect = pymupdf.Rect(word[:4])
        if sum((cell + (-0.01, -0.01, 0.01, 0.01)).contains(rect) for cell in rectangles) != 1:
            return preserve("ambiguous word placement")
    return [(tuple(cell), native.get_text("text", clip=cell).strip()) for cell in rectangles]


class NativeTableModel:
    def __init__(self, model, mode):
        self.model, self.mode = model, mode
        self.translated_cells = 0
        self.preserved_tables = 0

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "model"), name)

    @property
    def font_mapper(self):
        return self.model.font_mapper

    @font_mapper.setter
    def font_mapper(self, value):
        self.model.font_mapper = value

    def handle_document(self, pages, mupdf_doc, translate_config, save_debug_image):
        import numpy as np
        before = self.translated_cells, self.preserved_tables
        ocr = False
        for page, original in self.model.handle_document(pages, mupdf_doc, translate_config, save_debug_image):
            # Automatic OCR may become active only after scan detection.
            # Never split text cells using coordinates from an OCR overlay.
            if getattr(translate_config, "ocr_workaround", False):
                ocr = True
                yield page, original
                continue
            native = mupdf_doc[page.page_number]
            result = copy.copy(original)
            result.names = dict(original.names) if isinstance(original.names, dict) else dict(enumerate(original.names))
            plain, protected = max(result.names, default=-1) + 1, max(result.names, default=-1) + 2
            result.names.update({plain: 'plain text', protected: 'reference'})
            result.boxes = []
            for box in original.boxes:
                if original.names[box.cls] != 'table':
                    result.boxes.append(box)
                    continue
                bounds = tuple(float(v) for v in box.xyxy)
                cells = None
                if self.mode == 'fixed' and not native.rotation and native.cropbox == native.mediabox:
                    try:
                        cells = cell_layouts(native, bounds)
                    except Exception:
                        logger.warning('Could not identify table cells; preserving source table', exc_info=True)
                if not cells:
                    protected_box = copy.copy(box)
                    protected_box.cls = protected
                    result.boxes.append(protected_box)
                    self.preserved_tables += 1
                    continue
                for cell, text in cells:
                    # Keep quantities, identifiers with no prose, and blank cells untouched.
                    from utils.table_runtime import protected_run
                    translatable = not protected_run(text)
                    result.boxes.append(SimpleNamespace(xyxy=cell, cls=plain if translatable else protected,
                                                       conf=np.float64(1)))
                    self.translated_cells += int(translatable)
            yield page, result
        cells = self.translated_cells - before[0]
        kept = self.preserved_tables - before[1]
        report_effect("tables", "applied" if cells or kept else "ocr" if ocr else "none",
               count=cells, preserved=kept)
        if self.mode == 'fixed' and kept:
            logger.warning('表格适配：本次有 %s 个表格无法安全拆分，已保留这些表格的原文。', kept)
        logger.info('Native table policy %s: %s text cells, %s protected tables',
                    self.mode, self.translated_cells, self.preserved_tables)


def install_native_table_policy(mode):
    from pdf2zh_next import high_level
    from babeldoc import rust_layout_service
    native = high_level.create_babeldoc_config
    native_needs = rust_layout_service.needs_characters

    def needs(model):
        return native_needs(model.model if isinstance(model, NativeTableModel) else model)

    def create(*args, **kwargs):
        config = native(*args, **kwargs)
        ocr_mode = getattr(config, "resolved_ocr_mode", None)
        # 0.7.1 exposes two booleans. Auto detection is not forced OCR.
        ocr_blocked = ocr_mode == "on" if ocr_mode is not None else config.ocr_workaround
        if ocr_blocked:
            raise ValueError('Enhanced table modes cannot be combined with the OCR workaround')
        config.translate_table_text = False
        config.doc_layout_model = NativeTableModel(config.doc_layout_model, mode)
        return config

    high_level.create_babeldoc_config = create
    rust_layout_service.needs_characters = needs

    def restore():
        high_level.create_babeldoc_config = native
        rust_layout_service.needs_characters = native_needs
    return restore
