"""BabelDOC 0.7.1/0.8.2 table policy at the Python-to-Rust layout boundary.

Only detected cells with a complete text assignment are promoted to text layouts.
Ambiguous, rotated and cropped tables remain protected. Installed engines and
input PDFs are never modified. Rust owns translation and final typesetting.
"""
import copy
import json
import re
import logging
from utils.hook_report import record as report_effect
from types import SimpleNamespace

logger = logging.getLogger(__name__)


def _source_cells(native, region, blocks, recover_cells, images=(), name_boxes=None):
    """Expose native PDF glyphs to the same bottom-up geometry as Python IL."""
    import pymupdf
    from utils.table_geometry import bounds, numeric_column_centers, split_header_run
    from utils.table_structure import translation_characters

    def box(rect):
        x, top, right, bottom = rect
        return SimpleNamespace(x=x, y=-bottom, x2=right, y2=-top)

    def text(run):
        return "".join(c.char_unicode for c in translation_characters(run))

    chars = []
    for block in blocks:
        for line in block.get("lines", []):
            for span in line["spans"]:
                style = SimpleNamespace(font_id=span["font"], font_size=span["size"])
                for glyph in span["chars"]:
                    if glyph.get("synthetic") or not glyph["c"].strip():
                        continue
                    visual = box(glyph["bbox"])
                    chars.append(SimpleNamespace(
                        char_unicode=glyph["c"], pdf_style=style, xobj_id=0, source_line=id(line),
                        box=SimpleNamespace(x=visual.x, x2=visual.x2, y=-glyph["origin"][1]),
                        visual_bbox=SimpleNamespace(box=visual),
                    ))
    if not chars:
        return []
    curves = [SimpleNamespace(box=box(path["rect"])) for path in native.get_drawings()
              if path["rect"].width <= 0.5 or path["rect"].height <= 0.5]
    lines, _, spanning, units, _ = recover_cells(chars, box(region), curves, text)
    rows = [row for row in lines if len(row) >= 2]
    if len(rows) < 3:
        # A short table still has repeated columns or a dedicated image column.
        aligned = len(rows) == 2 and len(rows[0]) == len(rows[1]) >= 3 and all(
            max(a[0].box.x, b[0].box.x) < min(a[-1].box.x2, b[-1].box.x2)
            for a, b in zip(*rows)
        )
        if not aligned and not (len(images) >= 2 and rows and len(rows[0]) >= 3):
            return []
    # Leading identifiers spanning several data rows can shrink to illegible
    # single lines in Rust. Keep their original glyphs and line breaks.
    names = {frozenset(id(c) for run in unit for c in run) for unit in spanning}
    centers = numeric_column_centers(units, text)
    result = []
    for unit in units:
        groups = split_header_run(unit, units, curves, centers) or [unit]
        # A wide gutter between separate PDF lines is not a justified space.
        # Keep independent headers distinct even without numeric data rows.
        if len(unit) == 1 and len(groups) == 1:
            parts = [[]]
            for char in unit[0]:
                if parts[-1]:
                    prev = parts[-1][-1]
                    gap = char.box.x - prev.box.x2
                    if char.source_line != prev.source_line and gap > 2 * char.pdf_style.font_size:
                        parts.append([])
                parts[-1].append(char)
            groups = [[part] for part in parts]
        for group in groups:
            glyphs = [c for run in group for c in run]
            left, bottom, right, top = bounds(glyphs)
            cell = pymupdf.Rect(left, -top, right, -bottom)
            result.append(cell)
            if name_boxes is not None and names and frozenset(map(id, glyphs)) in names:
                name_boxes.add(tuple(cell))
    if not images and len(result) >= 3:
        rules = sorted({
            -c.box.y for c in curves
            if c.box.y2 - c.box.y <= 0.5 and region.y0 <= -c.box.y <= region.y1
            and min(region.x1, c.box.x2) - max(region.x0, c.box.x) >= .85 * region.width
        })
        if len(rules) >= 3:
            words = native.get_text("words", clip=region)
            grid = _compact_columns(result, words, rules)
            if grid is not result and _valid_cells(grid, words, region):
                return grid
    return result


def _paragraph_columns(boxes, words, labels, divider, size):
    """Split repeated multiline runs only at verified left-aligned starts."""
    import pymupdf
    from bisect import bisect_right
    from collections import defaultdict

    candidates = defaultdict(list)
    for box in boxes:
        if box.y0 < divider or box.height < 1.5 * size:
            continue
        starts = tuple(b.x0 for b in labels if box.x0 - 1 <= b.x0 < box.x1)
        if len(starts) < 2 or abs(starts[0] - box.x0) > 1:
            continue
        parts = [pymupdf.Rect() for _ in starts]
        for w in words:
            if (box + (-.01, -.01, .01, .01)).contains(pymupdf.Rect(w[:4])):
                col = bisect_right(starts, w[0] + 1) - 1
                parts[col] |= w[:4]
        if all(not p.is_empty and abs(p.x0 - x) <= 1 and abs(p.y0 - box.y0) <= size * .35
               for x, p in zip(starts, parts)) and all(
                   a.x1 + .2 * size <= b.x0 for a, b in zip(parts, parts[1:])):
            candidates[starts].append((id(box), parts))
    splits = {key: parts for group in candidates.values() if len(group) >= 2 for key, parts in group}
    return [p for b in boxes for p in splits.get(id(b), [b])] if splits else boxes


def _side_label_grid(native, region, blocks, words, vertical):
    """Isolate a vertical stub and verify a right-aligned numeric matrix."""
    import pymupdf
    from statistics import median

    edge = max(b.x1 for b in vertical)
    if edge > region.x0 + region.width * .2 or min(b.x1 for b in vertical) <= max(b.x0 for b in vertical):
        return None
    rules = sorted({d["rect"].y0 for d in native.get_drawings()
                    if region.y0 <= d["rect"].y0 <= region.y1 and d["rect"].height <= .5
                    and min(region.x1, d["rect"].x1) - max(region.x0, d["rect"].x0) >= .85 * region.width})
    if len(rules) < 3 or any(b.y0 < rules[1] for b in vertical):
        return None
    divider = rules[1]
    body = [w for w in words if w[1] >= divider and w[0] > edge]
    if not body:
        return None
    size = median(w[3]-w[1] for w in body)
    rows = []
    for w in sorted(body, key=lambda w: w[1]):
        if not rows or w[1] - rows[-1][0][1] > .35 * size:
            rows.append([])
        rows[-1].append(w)
    if len(rows) < 3:
        return None
    head = [pymupdf.Rect(w[:4]) for w in words if w[3] < divider]
    if not head:
        return None
    bottom = max(b.y1 for b in head)
    labels = sorted((b for b in head if bottom - b.y1 < .35 * size), key=lambda b: b.x0)
    numeric = []
    for label in reversed(labels):
        if not all(any(abs(w[2] - label.x1) < .15 * size and w[4].replace(".", "", 1).isdigit()
                       for w in row) for row in rows):
            break
        numeric.append(label)
    if len(numeric) < 2 or len(labels) != len(numeric) + 2:
        return None
    protected = list(vertical)
    for row in rows:
        row.sort(key=lambda w: w[0])
        name = pymupdf.Rect()
        for w in row[:-len(numeric)]:
            name |= w[:4]
        if name.is_empty or name.x1 > labels[2].x0:
            return None
        protected.append(name)
        protected.extend(pymupdf.Rect(w[:4]) for w in row[-len(numeric):])
    # Join the upper word of each two-line header, leaving spanning titles alone.
    titles = []
    for block in blocks:
        for line in block.get("lines", []):
            b = pymupdf.Rect(line["bbox"])
            if b.y1 > bottom - .5 * size:
                continue
            matches = [label for label in numeric if label.x0 <= b.x0 and b.x1 <= label.x1
                       and -.1 * size <= label.y0 - b.y1 <= .5 * size]
            if len(matches) == 1:
                matches[0].include_rect(b)
            else:
                titles.append(b)
    headers = titles + labels
    if _valid_cells(headers + protected, words, region):
        return _cell_text(native, headers) + [(tuple(b), "") for b in protected]
    return None




def _compact_columns(boxes, words, rules):
    """Recover narrow gutters shared by the header and every numeric row."""
    import pymupdf
    from bisect import bisect_right
    from itertools import pairwise
    from statistics import median

    if len(rules) < 3 or not boxes:
        return boxes
    divider = rules[1]
    body = [w for w in words if w[1] >= divider]
    header = [b for b in boxes if b.y1 <= divider]
    if not body or not header:
        return boxes
    size = median(w[3] - w[1] for w in body)
    bottom = max(b.y1 for b in header)
    labels = sorted((b for b in header if bottom - b.y1 < size * .35), key=lambda b: b.x0)
    if len(labels) < 3 or any(b.y0 < divider < b.y1 for b in boxes):
        return boxes

    paragraphs = _paragraph_columns(boxes, body, labels, divider, size)
    if paragraphs is not boxes:
        return paragraphs

    # Use only unambiguous whitespace inside adjacent header gaps. A space
    # within an interval or a model name is not itself a column boundary.
    spans = sorted((w[0], w[2]) for w in body)
    gaps = []
    edge = spans[0][1]
    for left, right in spans[1:]:
        if left - edge >= size * .25:
            gaps.append((edge, left))
        edge = max(edge, right)
    cuts = []
    for a, b in pairwise(labels):
        choices = [(x + y) / 2 for x, y in gaps if a.x1 <= (x + y) / 2 <= b.x0]
        if len(choices) != 1:
            return boxes
        cuts.append(choices[0])
    if not any(b.y0 >= divider and any(b.x0 < x < b.x1 for x in cuts) for b in boxes):
        return boxes

    rows = []
    for w in sorted(body, key=lambda w: w[1]):
        if not rows or w[1] - rows[-1][0] > size * .35:
            rows.append((w[1], [[] for _ in labels]))
        rows[-1][1][bisect_right(cuts, w[0])].append(w)
    if len(rows) < 3 or any(not col for _, row in rows for col in row):
        return boxes
    for _, row in rows:
        for col, label in zip(row[-2:], labels[-2:]):
            value = ''.join(w[4] for w in col)
            if any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
                return boxes
            if not any(w[0] < label.x1 and w[2] > label.x0 for w in col):
                return boxes
    grid = []
    for _, row in rows:
        cells = []
        for col in row:
            cell = pymupdf.Rect(col[0][:4])
            for word in col[1:]:
                cell |= word[:4]
            cells.append(cell)
        grid.append(cells)

    # Repeated pairs of rows bounded by rules can have one centered,
    # wrapped name in the first column. Do not join ordinary left-aligned rows.
    bands = [[row for row in grid if top < row[0].y0 and row[0].y1 < end]
             for top, end in pairwise(rules[1:])]
    if len(bands) >= 2 and all(len(band) == 2 for band in bands):
        pairs = [(a[0], b[0]) for a, b in bands]
        if all(abs(a.width - b.width) > size and
               abs(a.x0 + a.x1 - b.x0 - b.x1) < size * .4 for a, b in pairs):
            for a, b in bands:
                a[0] |= b.pop(0)
    return header + [cell for row in grid for cell in row]




def _image_rows(boxes, images):
    """Use a single column of separated thumbnails as row anchors."""
    images = sorted(images, key=lambda r: r.y0)
    if (len(images) < 2 or max(r.x0 for r in images) >= min(r.x1 for r in images)
            or any(a.y1 >= b.y0 for a, b in zip(images, images[1:]))):
        return []
    left, right = min(r.x0 for r in images), max(r.x1 for r in images)
    # Adjacent descriptions may extend into the gutter between thumbnails.
    edges = [images[0].y0] + [(a.y1 + b.y0) / 2 for a, b in zip(images, images[1:])] + [images[-1].y1]
    headers, rows = [], {}
    for box in boxes:
        if box.y1 <= images[0].y0:
            headers.append(box)
            continue
        if box.x0 < right and box.x1 > left:
            return []
        matches = [i for i in range(len(images)) if edges[i] <= (box.y0 + box.y1) / 2 < edges[i+1]]
        if len(matches) != 1:
            return []
        key = matches[0], box.x0 >= right
        rows[key] = rows[key] | box if key in rows else box
    if len(rows) != 2 * len(images):
        return []
    # Short labels beside renders are often product/model names.
    return headers + [rows[i, True] for i in range(len(images))], [
        rows[i, False] for i in range(len(images))
    ]


def _protect_conflicts(boxes):
    """Keep a local cluster of intersecting cells as one untranslated region."""
    clean, protected = [], []
    for box in boxes:
        conflict = False
        for group in (clean, protected):
            for other in group[:]:
                if (box & other).get_area() > 0.1:
                    group.remove(other)
                    box = box | other
                    conflict = True
        (protected if conflict else clean).append(box)
    return clean, protected


def _local_layout(native, region, words, boxes, fixed, images, names):
    """Close conflicts locally, then require unique coverage for every word."""
    clean, protected = _protect_conflicts(boxes)
    protected.extend(fixed)
    for box in clean[:]:
        if any(box.intersects(r) for r in images):
            clean.remove(box)
            protected.append(box)
    # A union may intersect another box. Repeat until the obstacle is closed.
    pending = list(protected)
    protected = []
    while pending:
        box = pending.pop()
        for group in (clean, protected):
            other = next((r for r in group if box.intersects(r)), None)
            if other is not None:
                group.remove(other)
                pending.append(box | other)
                break
        else:
            protected.append(box)
    if clean and _valid_cells(clean + protected, words, region):
        return _cell_text(native, clean, names) + [(tuple(r), "") for r in protected]
    return None


def _resolve_lines(native, region, boxes, words, translator):
    """Ask the existing semantic policy about vertically conflicting cells only."""
    import pymupdf
    from utils.table_semantics import group_table_semantics
    from utils.table_structure import join_wrapped_text

    conflicts = [(i, j) for i, a in enumerate(boxes) for j, b in enumerate(boxes[:i])
                 if (a & b).get_area() > .1]
    if not conflicts:
        return None
    rects = [pymupdf.Rect(b) for b in boxes]
    for i, j in conflicts:
        upper, lower = sorted((rects[i], rects[j]), key=lambda b: b.y0)
        if upper.y1 - lower.y0 > .12 * min(upper.height, lower.height):
            return None
        upper.y1 = lower.y0 = (upper.y1 + lower.y0) / 2
    # Recheck ownership against ink centers, excluding only font padding.
    inner = [(w[0], w[1]+.1*(w[3]-w[1]), w[2], w[3]-.1*(w[3]-w[1])) for w in words]
    if not _valid_cells(rects, inner, region):
        return None
    def il(r):
        return SimpleNamespace(x=r.x0, x2=r.x1, y=-r.y1, y2=-r.y0)
    units = []
    for i, r in enumerate(rects):
        owned = [w for w in words if r.contains(pymupdf.Point((w[0]+w[2])/2, (w[1]+w[3])/2))]
        if not owned:
            return None
        frag = SimpleNamespace(index=i, char_unicode=" ".join(w[4] for w in owned),
                               visual_bbox=SimpleNamespace(box=il(r)), box=il(r),
                               pdf_style=SimpleNamespace(font_size=owned[0][3]-owned[0][1]), xobj_id=0)
        units.append([[frag]])
    if not any(c.isalpha() for pair in conflicts for i in pair for c in units[i][0][0].char_unicode):
        return None
    status = {}
    curves = [SimpleNamespace(box=il(d["rect"])) for d in native.get_drawings()
              if min(d["rect"].width, d["rect"].height) <= .5]
    groups = group_table_semantics(units, il(region), curves, lambda run: run[0].char_unicode,
                                   translator, status=status)
    if not status.get("success") or status.get("preserve_ids") or status.get("retained_fragments"):
        return None
    resolved = []
    pairs = {frozenset(pair) for pair in conflicts}
    for group in groups:
        ids = [run[0].index for run in group]
        if any(frozenset((a, b)) not in pairs for a, b in zip(ids, ids[1:])):
            return None
        rect = pymupdf.Rect()
        for i in ids:
            rect |= rects[i]
        resolved.append((rect, join_wrapped_text([run[0].char_unicode for run in group])))
    if _valid_cells([r for r, _ in resolved], inner, region):
        return [(tuple(r), text) for r, text in resolved]
    return None


def cell_layouts(native, bounds, recover_cells=None, translator=None):
    """Return disjoint cell boxes, or None if text cannot be assigned safely."""
    import pymupdf
    def preserve(reason):
        logger.info("Table preserved on page %s: %s", native.number + 1, reason)
        return None

    region = pymupdf.Rect(bounds)
    images = [pymupdf.Rect(image['bbox']) for image in native.get_image_info()
              if region.intersects(pymupdf.Rect(image['bbox']))]
    blocks = native.get_text('rawdict', clip=region).get('blocks', [])
    vertical = []
    for block in blocks:
        for line in block.get("lines", []):
            direction = tuple(line.get("dir", (1, 0)))
            if direction in ((0, -1), (0, 1)):
                vertical.append(pymupdf.Rect(line["bbox"]))
            elif direction != (1, 0):
                return preserve("rotated text")
    # Invisible OCR/duplicate text must retain native paragraph classification.
    if any(span.get('type') == 3 and (pymupdf.Rect(span['bbox']) & region).get_area() > 0
           for span in native.get_texttrace()):
        return preserve("invisible text")
    words = native.get_text("words", clip=region)
    if recover_cells is None:
        from utils.table_runtime import recover_table_cells as recover_cells
    if vertical:
        if not images:
            matrix = _side_label_grid(native, region, blocks, words, vertical)
            if matrix:
                return matrix
        # Keep rotated labels at their source positions, wherever they occur.
        blocks = [dict(b, lines=[line for line in b.get("lines", [])
                                 if tuple(line.get("dir", (1, 0))) == (1, 0)])
                  for b in blocks]
        names = set()
        boxes = _source_cells(native, region, blocks, recover_cells, images, names)
        return _local_layout(native, region, words, boxes, vertical, images, names)
    finder = native.find_tables(clip=region, strategy="lines_strict")
    tables = list(finder.tables)
    if tables and not images:
        grid = [pymupdf.Rect(c) for table in tables for c in table.cells if c]
        if _valid_cells(grid, words, region):
            return _cell_text(native, grid)

    # Partial ruling may cover only the body. Recheck the entire region.
    name_boxes = set()
    boxes = _source_cells(native, region, blocks, recover_cells, images, name_boxes)
    if images:
        grouped = _image_rows(boxes, images)
        if not grouped:
            return _local_layout(native, region, words, boxes, [], images, name_boxes)
        clean, protected = grouped
    else:
        if boxes and _valid_cells(boxes, words, region):
            return _cell_text(native, boxes, name_boxes)
        if not tables:
            fallback = _text_grid(native, region, words)
            if fallback:
                return fallback
        if not name_boxes and callable(getattr(translator, "llm_translate", None)):
            resolved = _resolve_lines(native, region, boxes, words, translator)
            if resolved:
                return resolved
        clean, protected = _protect_conflicts(boxes)
    if clean and _valid_cells(clean + protected, words, region, blocks):
        return _cell_text(native, clean, name_boxes) + [(tuple(box), "") for box in protected]
    return preserve("no reliable cell layout")


def _text_grid(native, region, words):
    import pymupdf
    finder = native.find_tables(clip=region, strategy="text", min_words_vertical=3)
    tables = [table for table in finder.tables if table.row_count >= 3 and table.col_count >= 2]
    cells = sorted(set(tuple(c) for table in tables for c in table.cells if c))
    if not cells:
        return None
    rectangles = [pymupdf.Rect(c) for c in cells]
    expanded = []
    content_boxes = []
    for cell in rectangles:
        assigned = [pymupdf.Rect(w[:4]) for w in words
                    if cell.contains(pymupdf.Point((w[0]+w[2])/2, (w[1]+w[3])/2))]
        if not assigned:
            continue
        box = pymupdf.Rect(assigned[0])
        for word in assigned:
            box |= word
        expanded.append(cell | box)
        content_boxes.append(box)
    rectangles = expanded
    if _valid_cells(rectangles, words, region):
        return _cell_text(native, rectangles)
    if _valid_cells(content_boxes, words, region):
        return _cell_text(native, content_boxes)
    return None


def _valid_cells(rectangles, words, region, blocks=None):
    import pymupdf
    if not rectangles or not words or any(not region.contains(r) for r in rectangles):
        return False
    if any((a & b).get_area() > 0.1 for i, a in enumerate(rectangles) for b in rectangles[i+1:]):
        return False
    padded = [cell + (-0.01, -0.01, 0.01, 0.01) for cell in rectangles]
    for word in words:
        rect = pymupdf.Rect(word[:4])
        if sum(cell.contains(rect) for cell in padded) == 1:
            continue
        # Text extraction may fuse adjacent metric abbreviations into one word.
        from utils.table_runtime import protected_run
        if not blocks or not protected_run(word[4]) or not any(c.isupper() for c in word[4]):
            return False
        glyphs = [pymupdf.Rect(g["bbox"]) for block in blocks for line in block.get("lines", [])
                  for span in line["spans"] for g in span["chars"]
                  if g["c"].strip() and rect.contains(pymupdf.Rect(g["bbox"]))]
        if len(glyphs) != len(word[4]) or any(sum(cell.contains(g) for cell in padded) != 1 for g in glyphs):
            return False
    return True


def _cell_text(native, rectangles, protected=()):
    return [(tuple(cell), "" if tuple(cell) in protected else native.get_text("text", clip=cell).strip())
            for cell in rectangles]


_CELL_RULES = (
    "For the specified table cells only, translate descriptive wording concisely. "
    "Copy model and dataset names, metric identifiers, units, numbers, mathematical "
    "symbols, placeholders and tags exactly. Translate ordinary labels even when "
    "followed by a code, preserving the code and its parentheses. If no words need "
    "translation, copy the input character for character. Never normalize spaces, "
    "case, punctuation, parentheses, dashes or character width. Preserve the requested output format."
)


def _cell_key(text):
    return re.sub(r"\s+|</?b\d+>", "", text)


def _restore_typography(source, output):
    # Ignore only spacing and full-width ASCII punctuation for comparison.
    def key(text):
        return "".join(chr(ord(c) - 0xfee0) if "！" <= c <= "～" and not c.isalnum()
                       else c for c in text if not c.isspace())
    return source if isinstance(output, str) and key(source) == key(output) else output


def _translate_cells(call, prompt, keys):
    if not keys or not isinstance(prompt, str):
        return call(prompt)
    marker = "## Here is the input:"
    prefix, sep, payload = prompt.rpartition(marker)
    if not sep:
        prefix, sep, payload = prompt.rpartition("Now translate the following text:")
        if not sep or _cell_key(payload) not in keys:
            return call(prompt)
        return _restore_typography(payload.strip(), call(prefix + "\n" + _CELL_RULES + "\n" + sep + payload))
    try:
        items = json.loads(payload)
        sources = {str(it["id"]): it["input"] for it in items
                   if str(it["id"]).isdecimal() and _cell_key(it["input"]) in keys}
    except (ValueError, KeyError, TypeError):
        return call(prompt)
    if not sources:
        return call(prompt)
    instruction = "Table cell IDs: " + ", ".join(sources) + ". " + _CELL_RULES
    result = call(prefix + "\n" + instruction + "\n" + sep + payload)
    try:
        answers = json.loads(result)
        changed = False
        for item in answers:
            source = sources.get(str(item["id"]))
            if source is not None:
                restored = _restore_typography(source, item["output"])
                if restored != item["output"]:
                    item["output"] = restored
                    changed = True
        return json.dumps(answers, ensure_ascii=False) if changed else result
    except (ValueError, KeyError, TypeError):
        return result


class NativeTableModel:
    def __init__(self, model, mode, recover_cells=None):
        self.cell_keys = set()
        self.alignment_tables = {}
        self.recover_cells = recover_cells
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
        config = getattr(translate_config, "_config", translate_config)
        translator = getattr(config, "translator", None)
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
                        cells = cell_layouts(native, bounds, self.recover_cells, translator)
                    except Exception:
                        logger.warning('Could not identify table cells; preserving source table', exc_info=True)
                if not cells:
                    protected_box = copy.copy(box)
                    protected_box.cls = protected
                    result.boxes.append(protected_box)
                    self.preserved_tables += 1
                    continue
                self.alignment_tables.setdefault(page.page_number, []).append(cells)
                for cell, text in cells:
                    # Keep quantities, identifiers with no prose, and blank cells untouched.
                    from utils.table_runtime import protected_run
                    translatable = not protected_run(text)
                    if translatable and _cell_key(text):
                        self.cell_keys.add(_cell_key(text))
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


def install_native_table_policy(mode, recover_cells=None):
    from pdf2zh_next import high_level
    from babeldoc import rust_layout_service
    from utils.table_alignment import install_alignment
    restore_alignment = install_alignment() if mode == "fixed" else lambda: None
    from babeldoc.rust_translation_service import RustTranslatorService
    original_llm = RustTranslatorService.llm_translate

    def translate(service, prompt, *args, **kwargs):
        config = getattr(service, "translation_config", None)
        model = getattr(config, "doc_layout_model", None)
        keys = model.cell_keys if isinstance(model, NativeTableModel) else None
        return _translate_cells(lambda text: original_llm(service, text, *args, **kwargs), prompt, keys)

    if mode == "fixed":
        RustTranslatorService.llm_translate = translate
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
        config.doc_layout_model = NativeTableModel(config.doc_layout_model, mode, recover_cells)
        return config

    high_level.create_babeldoc_config = create
    rust_layout_service.needs_characters = needs

    def restore():
        if mode == "fixed":
            RustTranslatorService.llm_translate = original_llm
        restore_alignment()
        high_level.create_babeldoc_config = native
        rust_layout_service.needs_characters = native_needs
    return restore
