"""Bundled Zotero PDF2zh server for pdf2zh_next WinEXE / PyStand releases.

The package mirrors the upstream ``site-packages/zotero_pdf2zh`` layout so the
``zotero_pdf2zh_console.int`` launcher can simply call
``asyncio.run(zotero_pdf2zh.server.main())``.
"""
import os

# A package import only happens inside the WinEXE bundle.  Opt the server into
# embedded defaults without requiring extra command-line arguments in the .int.
os.environ.setdefault('ZOTERO_PDF2ZH_EMBEDDED', '1')

__all__ = ['server']
