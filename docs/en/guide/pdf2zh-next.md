# PDF2ZH Next (Recommended Engine)

`PDF2ZH Next` (`pdf2zh_next`) is the default and recommended translation engine in Zotero PDF2zh, powered by [PDFMathTranslate-next](https://github.com/PDFMathTranslate/PDFMathTranslate-next) and BabelDOC.

> Unless you specifically need local custom font uploads from legacy `PDF2ZH 1.x`, use `PDF2ZH Next` for all regular academic papers.

## Key Capabilities

- **Layout & Formula Fidelity**: Preserves two-column academic layouts, figures, and mathematical formulas.
- **Native Side-by-Side Bilingual (LR)**: Places original and translated pages side by side by default, or alternates pages (TB).
- **Academic Enhancements**: Custom CSV glossaries, table text translation, skip-references mode, experimental math compatibility, and OCR workaround for text-layered scans.
- **Broad Service Support**: Works with DeepSeek (with Thinking Mode control), SiliconFlow, Zhipu, Aliyun DashScope, any OpenAI-compatible endpoint, local offline Tencent Hy-MT3, and free trial options (`Hybrid Free`).

## Recommended Presets by Scenario

| Scenario | Recommended Settings |
| --- | --- |
| **Daily Reading (Default)** | Keep defaults (`LR` dual, no watermark, auto OCR workaround, auto glossary disabled) and configure your own paid API (e.g. DeepSeek or SiliconFlow) for speed and reliability. |
| **Consistent Domain Terms** | Download the CSV template in Settings → Glossary, fill `source,target`, and import the CSV. Keep "Disable auto glossary extraction" checked to save tokens. |
| **Save Tokens on Long Papers** | Enable "Skip reference list translation" or set "Skip last N pages". |
| **Tables & Math Formulas** | Enable "Translate table text" (+ "Prettier tables" if desired); enable "Math formula compatibility" when radicals or short fraction bars misrender. |
| **Strict Local Privacy** | Run the Server locally and select local Tencent Hy-MT3 alone (no API key or Ollama needed; reserve ≥ 2.2 GB disk and ≥ 4 GiB free RAM; start with QPS = 1, Pool Size = 1). |

## Configuration & Environment

- **Config file**: `server/config/config.toml` (managed per task automatically; no manual edits required for normal use).
- **Isolated environment**: Managed in `zotero-pdf2zh-next-venv`. Run `python update_packages.py` to update engine dependencies or `python manage_packages.py status` to inspect versions.

## Related Guides

- [Configuration & Paid API Setup](./configuration.md)
- [Translation Options](./translation-options.md)
- [Legacy PDF2ZH (1.x)](./pdf2zh.md) · [Wenyi Engine](./wenyi.md)
