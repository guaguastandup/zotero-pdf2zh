# BabelDOC 0.8.2 compatibility

[Task details](./progress.md) in 4.3.0 show which reference, table and math options took effect.

The managed environment in 4.3.0 targets **Python 3.12 + pdf2zh_next 2.10.2 + BabelDOC 0.8.2 + PyMuPDF 1.28.2**. Version 4.2.0 uses BabelDOC 0.7.1; documentation updates do not change existing release files.

## Installation and updates

For a new installation, use `Start-Server-Windows.cmd`, `Start-Server-macOS.command`, or `Start-Server-Linux.desktop` in the fully extracted Server directory. Existing users should update the Server source first, then run these commands in that directory with the Python environment used to start the Server:

```sh
python update_packages.py --engine pdf2zh_next
python manage_packages.py status --engine pdf2zh_next
```

The plugin, Server source, and installed translation environment are separate. Updating only the plugin does not replace BabelDOC.

pdf2zh-next 2.10.2 still declares `BabelDOC<0.8.0`. To install this exact combination, the installer first resolves and installs the complete next 2.10.2 / BabelDOC 0.7.1 dependencies, then installs BabelDOC 0.8.2 with its dependencies. Validation allows only this known metadata conflict; other conflicts remain errors. This is not permission to force arbitrary versions or use global `--no-deps`.

Ordinary `pip check` may still report this upstream constraint. Check the actual versions and Server diagnostics before repeatedly reinstalling or downgrading. Standalone Windows executables and unmanaged installations are not upgraded by this process. Legacy pdf2zh and Wenyi keep separate environments.

## Asset warmup

After managed Server startup, the default pdf2zh_next environment is prepared and BabelDOC warmup runs in the background. The first task waits for that same preparation. Complete cached files are verified locally; only missing or damaged resources require downloads. Warmup needs no PDF or API key and makes no translation API calls.

> Downloading resources needed for the first translation. Duration depends on your network. Keep the Server window open.

The Server remains accessible if resource preparation fails. Inspect that error and submit a task again after restoring connectivity. Do not enable debug mode or repeatedly translate a whole paper to download assets. Python package mirrors and BabelDOC asset downloads are separate steps.

## Translation options

- **Reference-list preservation** uses the version-specific layout adapter and conservative region detection. Check a small sample.
- **Math compatibility** retains limited font, variable and short-rule handling. BabelDOC also improves its native math rules; neither guarantees every formula is repaired.
- **Table handling** uses the native-layout adapter. Safely assigned cells may be translated; complex merged cells, images and ambiguous regions may retain the source. This is not full parity with the legacy semantic grouping path.
- **OCR** defaults to automatic handling of existing OCR text layers in 0.8.2. Force takes precedence if both force and automatic legacy flags are enabled. In 4.3.0, explicitly turning off both OCR switches skips scanned page detection. Image-only scans still need an external OCR step.

In 4.3.0, automatic OCR works with math compatibility and enhanced tables on both BabelDOC 0.7.1 and 0.8.2. The engine may use its standard layout rules for OCR text layers or large scans. In 4.3.0, forced OCR pauses enhanced tables and math compatibility while retaining your preferences. Native table text translation remains available.

Other versions cannot be considered compatible merely by widening the version guard. Complete a one-page translation with defaults, then compare experimental options individually.

## Validation limits

Automated regressions, offline marker translations, and local mock endpoints verify configuration and PDF processing, not model translation quality or every Windows/Linux setup. Before release, check mono/dual output, references, tables, math, and startup with both an empty and a populated asset cache in Zotero.

See [Installation](./installation.md), [Environment updates](./package-update.md), [Translation options](./translation-options.md), and the [public BabelDOC release](https://github.com/funstory-ai/BabelDOC/releases/tag/v0.8.2).
