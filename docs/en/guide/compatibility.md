# Features and languages

Choose **Zotero PDF2zh** to manage translation settings in Zotero. Choose **Omni Translate** to drop PDFs into a desktop window, check a batch before translation or browse previous results. Install the matching plugin and local service for your chosen project.

## Current source comparison

| Feature | Zotero PDF2zh | Omni Translate |
| --- | --- | --- |
| Start a translation | Zotero context menu | Desktop app or Zotero context menu |
| Languages, API and output | PDF2zh preferences in Zotero | Translation settings in the app, read by the plugin |
| PDF output | Mono, Dual, crop and comparison | Mono, Dual, crop and comparison |
| pdf2zh_next | CSV glossary, skip cache, translate tables, improve table layout, math compatibility and skip bibliography | Same options |
| DeepSeek thinking | Off, or low, high or max when enabled | Same options |
| Other workflows | Wenyi translation | Convert to Markdown with MinerU |
| `pdf2zh_next` runtime | Server-managed by default, with BabelDOC 0.8.2 | Bundled with the desktop app, pinned to BabelDOC 0.8.2 |

Both projects use `pdf2zh-next 2.10.2` in the current source and retain layout support for BabelDOC 0.7.1. The PDF2zh 4.2.0 release still uses 0.7.1. To update the engine in Omni, update the desktop app. Updating just the Zotero plugin leaves the bundled runtime unchanged.

Enable table text translation before improving table layout. Try experimental bibliography and formula handling on a representative page first.

Leave automatic OCR on for PDFs with selectable text. Turn off forced OCR before enabling enhanced tables. When scan detection activates OCR, the engine handles the table using its standard layout rules.

## Use a common attachment title

Enter `{author}-{year}-{titlePrefix}[$5]-{service}-{type}` in the custom title template. Both `{author}` and `{firstCreator}` use Zotero's creator summary. The suffix `[$5]` applies only to the preceding title prefix. It takes five whitespace-separated words and preserves titles without spaces. Omitting the count uses your saved preference, initially 20 words in PDF2zh and 6 in Omni. The service and bilingual type labels can differ by product and layout. These rules change the attachment title. Zotero manages the filename on disk.

## Interface and target languages

Both Zotero plugins and the Omni desktop translation interface include Simplified Chinese, English, French, Japanese and Korean. The PDF2zh Server monitor and the documentation are available in Chinese and English. The documentation home page uses your browser language on the first visit. Use the language menu to switch on the current page. Select the translation target separately in translation settings. Some diagnostics and third-party engine logs stay in their original language.

[Install](./installation.md) · [Translation options](./translation-options.md) · [Troubleshoot by stage](./faq/by-stage.md)
