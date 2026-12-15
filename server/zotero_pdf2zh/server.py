"""Development shim for :mod:`zotero_pdf2zh.server`.

Release bundles replace this file with the real ``server/server.py``.  Loading
the source-tree implementation into this module keeps ``main`` importable and
patchable when running from a checkout (``PYTHONPATH=server``).
"""
from pathlib import Path as _Path

_impl = _Path(__file__).resolve().parents[1] / 'server.py'
if not _impl.is_file():
    _impl = _Path(__file__).resolve().with_name('_server_impl.py')
if not _impl.is_file():
    raise ImportError('找不到 zotero_pdf2zh server.py 实现，请重新安装整合包。')

# Execute the implementation in this module's namespace so it behaves exactly
# like a standalone ``zotero_pdf2zh.server`` module.
_globals = globals()
_globals['__file__'] = str(_impl)
exec(compile(_impl.read_bytes(), str(_impl), 'exec'), _globals)
