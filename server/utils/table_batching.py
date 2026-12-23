"""Keep native LLM batching, with body/table boundaries added before batching."""

import copy
from itertools import groupby

# BabelDOC's Page is a slotted dataclass, so a view cannot grow an attribute.
# The map keeps the page workers must annotate when a view is translated.
_REAL_PAGES: dict[int, object] = {}


def paragraph_group(paragraph):
    if paragraph.layout_label == "table_text":
        # Layout IDs are page-local. The caller groups one page at a time.
        # Missing IDs must not accidentally combine unrelated table fragments.
        table_id = paragraph.layout_id
        return "table", table_id if table_id is not None else id(paragraph)
    return "body", None


def _real_page(page):
    return _REAL_PAGES.get(id(page), page)


class _PageExecutor:
    """Submit native batches with the real page, including for async fallback."""

    def __init__(self, executor, page):
        self.executor = executor
        self.page = _real_page(page)

    def submit(self, function, batch, *args, **kwargs):
        # A shallow page view only limits native batch construction. Workers
        # must see the original page so any fallback annotations are retained.
        batch.pages = [self.page] * len(batch.paragraphs)
        return self.executor.submit(function, batch, *args, **kwargs)


def process_page_in_table_batches(
    native_process_page, translator, page, executor, *args, **kwargs
):
    if not any(p.layout_label == "table_text" for p in page.pdf_paragraph):
        return native_process_page(translator, page, executor, *args, **kwargs)

    original = _real_page(page)
    for _, paragraphs in groupby(page.pdf_paragraph, key=paragraph_group):
        view = copy.copy(page)
        _REAL_PAGES[id(view)] = original
        view.pdf_paragraph = list(paragraphs)
        try:
            native_process_page(
                translator,
                view,
                _PageExecutor(executor, original),
                *args,
                **kwargs,
            )
        finally:
            _REAL_PAGES.pop(id(view), None)
