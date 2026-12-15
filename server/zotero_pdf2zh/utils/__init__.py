"""Expose the source-tree ``server/utils`` modules inside the bundled package."""
from pathlib import Path as _Path

_legacy = _Path(__file__).resolve().parents[2] / 'utils'
if _legacy.is_dir() and str(_legacy) not in __path__:
    __path__.append(str(_legacy))
