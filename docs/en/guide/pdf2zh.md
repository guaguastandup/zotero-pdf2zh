# PDF2ZH (Legacy 1.x Engine)

`PDF2ZH` (`pdf2zh` 1.x) wraps [Byaidu/PDFMathTranslate](https://github.com/Byaidu/PDFMathTranslate). Upstream development has moved to `PDFMathTranslate-next`; 1.x is no longer actively maintained and is kept for backward compatibility.

> Most users should choose [PDF2ZH Next](./pdf2zh-next.md) instead.

## When to Use Legacy PDF2ZH

- **Custom local fonts**: 1.x allows uploading a local `.ttf` / `.otf` font file directly in plugin settings (for remote servers, edit `NOTO_FONT_PATH` in `server/config/config.json`).
- **Legacy translation providers**: Certain traditional translation services are only available in 1.x.
- **Fallback for edge-case PDFs**: Useful as a comparison when an unusual PDF renders poorly in 2.x.

## Engine-Specific Settings

- **Thread count**: Controls concurrency (default `4`; set `<= 2` for rate-limited services like Bing).
- **Upload font file**: Choose a local `.ttf` or `.otf` font, or click Clear to restore default.
- **Skip font subsetting**: Off by default; try enabling only when characters go missing (produces larger PDFs).
- **Enable BabelDOC (experimental)**: Off by default; switch to [PDF2ZH Next](./pdf2zh-next.md) for full BabelDOC support.

## Environment Isolation

`pdf2zh==1.9.11` requires a different `PyMuPDF` version than `pdf2zh_next` and is automatically kept in its own managed environment (`zotero-pdf2zh-venv`). Do not mix 1.x and 2.x dependencies manually under `--enable_venv=False`.

## Related Guides

- [PDF2ZH Next (Recommended)](./pdf2zh-next.md)
- [Wenyi Engine](./wenyi.md)
- [Configuration](./configuration.md)
