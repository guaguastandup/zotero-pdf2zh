"""Final alignment for BabelDOC's horizontal CJK text runs."""
import logging
import re
from statistics import median
from types import SimpleNamespace as NS

from utils.table_layout import source_alignment

_TM = re.compile(rb"(?<!\S)1 0 0 1 ([-.\d]+) ([-.\d]+) Tm <([0-9A-Fa-f]+)> Tj")
_CJK = re.compile(r"[\u3400-\u9fff]")


def anchors(cells):
    from utils.table_runtime import protected_run
    peers = [[ [NS(char_unicode='x', pdf_style=NS(font_size=min(12, b[3]-b[1])),
                   visual_bbox=NS(box=NS(x=b[0], x2=b[2])))] ] for b, _ in cells]
    centers = [(b[1]+b[3])/2 for b, _ in cells]
    for i, (b, text) in enumerate(cells):
        if protected_run(text):
            continue
        kind, x = source_alignment(peers[i], peers)
        y = median(v for v in centers if abs(v-centers[i]) < 1)
        yield b, kind, x, y


def align_page(page, tables):
    import pymupdf
    streams = page.get_contents()
    if len(streams) != 1 or page.rotation or page.cropbox != page.mediabox:
        return 0
    data = page.read_contents()
    matches = {}
    def key(x, y):
        return round(x, 2), round(y, 2)
    for m in _TM.finditer(data):
        matches.setdefault(key(float(m[1]), page.rect.height-float(m[2])), []).append(m)
    runs = []
    fixed = []
    for span in page.get_texttrace():
        if span['dir'] != (1, 0) or span['type'] != 0:
            continue
        chars = span['chars']
        for i, (_, _, (x, y), _) in enumerate(chars):
            if chr(span['chars'][i][0]).isalnum() and not _CJK.search(chr(span['chars'][i][0])):
                fixed.append((x, y-.38*span['size']))
            ms = matches.get(key(x, y), ())
            if len(ms) != 1:
                continue
            m = ms[0]
            part = chars[i:i+len(m[3])//4]
            if not part or len(part)*4 != len(m[3]):
                continue
            text = ''.join(chr(c[0]) for c in part)
            if not _CJK.search(text) and text.strip(' /，。；、：（）()·-'):
                continue
            size = span['size']
            runs.append((m, x, y, part[-1][3][2], size, text))
    moves = {}
    for cells in tables:
        for box, kind, anchor, cy in anchors(cells):
            a, b, c, d = box
            if any(a-.6 <= x < c and b <= y <= d for x, y in fixed):
                continue
            selected = [r for r in runs if a-.6 <= r[1] < c and b <= r[2]-.38*r[4] <= d]
            if not selected or not any(_CJK.search(r[-1]) for r in selected):
                continue
            if any(r[3] > c+1 or r[0].start() in moves for r in selected):
                continue
            top = min(y-.85*s for _, _, y, _, s, _ in selected)
            bottom = max(y+.09*s for _, _, y, _, s, _ in selected)
            dy = cy-(top+bottom)/2
            if abs(dy) > .55*selected[0][4] or bottom-top > d-b+1:
                continue
            offsets = {}
            for baseline in set(round(r[2], 2) for r in selected):
                row = [r for r in selected if round(r[2], 2) == baseline]
                left, right = min(r[1] for r in row), max(r[3] for r in row)
                dx = anchor-{'left':left,'right':right,'center':(left+right)/2}[kind]
                if left+dx < a-.3 or right+dx > c+.3:
                    offsets.clear()
                    break
                for m, *_ in row:
                    offsets[m.start()] = (dx, dy)
            moves.update(offsets)
    if moves:
        def shift(m):
            if m.start() not in moves:
                return m[0]
            dx, dy = moves[m.start()]
            return b"1 0 0 1 %.6f %.6f Tm <%s> Tj" % (float(m[1])+dx, float(m[2])-dy, m[3])
        page.parent.update_stream(streams[0], _TM.sub(shift, data))
    return len(moves)


def install_alignment():
    from babeldoc.rust_writer_service import WriterFileService
    original = WriterFileService.subset_mono
    def subset(service):
        model = service.config.doc_layout_model
        count = 0
        for i, tables in getattr(model, "alignment_tables", {}).items():
            try:
                count += align_page(service.translated[i], tables)
            except Exception:
                logging.getLogger(__name__).warning("Skipped table alignment on page %s", i+1, exc_info=True)
        logging.getLogger(__name__).info("Aligned %s table text runs", count)
        return original(service)
    WriterFileService.subset_mono = subset
    def restore():
        WriterFileService.subset_mono = original
    return restore
