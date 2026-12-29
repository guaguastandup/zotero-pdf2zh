"""A table cell owns its box and its number tokens.

Once every glyph sits in exactly one non-overlapping box, later stages may
translate prose inside that box. They may not regroup the cells, and a
translation that drops or rewrites a number is discarded.
"""

from __future__ import annotations

import math
import re

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
# Touching rules are one boundary. A real overlap is larger than this.
_GAP = 0.5


def number_tokens(text: str) -> list[str]:
    return _NUMBER.findall(text or "")


def numbers_kept(source: str, translated: str) -> bool:
    """The number tokens stay in the same order. A swap is a different cell."""
    return number_tokens(source) == number_tokens(translated)


def _box(unit):
    glyphs = [char for run in unit for char in run]
    if not glyphs:
        return None
    boxes = [char.visual_bbox.box for char in glyphs]
    bounds = (
        min(box.x for box in boxes),
        min(box.y for box in boxes),
        max(box.x2 for box in boxes),
        max(box.y2 for box in boxes),
    )
    if not all(math.isfinite(value) for value in bounds):
        return None
    return bounds


def _separated(left, right) -> bool:
    return (
        left[2] <= right[0] + _GAP
        or right[2] <= left[0] + _GAP
        or left[3] <= right[1] + _GAP
        or right[3] <= left[1] + _GAP
    )


def grid_is_locked(units) -> bool:
    """True when each glyph belongs to one cell and the cells do not overlap."""
    if not units:
        return False
    boxes = []
    seen: list[int] = []
    for unit in units:
        glyphs = [char for run in unit for char in run]
        if not glyphs:
            return False
        ident = [id(char) for char in glyphs]
        if len(ident) != len(set(ident)):
            return False
        seen.extend(ident)
        bounds = _box(unit)
        if bounds is None:
            return False
        boxes.append(bounds)
    if len(seen) != len(set(seen)):
        return False
    for index, bounds in enumerate(boxes):
        if any(not _separated(bounds, other) for other in boxes[index + 1 :]):
            return False
    return True
