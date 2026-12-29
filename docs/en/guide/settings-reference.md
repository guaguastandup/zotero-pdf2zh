# Plugin settings reference

[Task details](./progress.md) in 4.3.0 show which reference, table and math options took effect.

Open **Zotero Settings → PDF2zh**. The fields change with the selected engine. Defaults below apply to a new installation. Existing preferences survive updates. See [Configuration](./configuration.md) for a first setup.

## Connection, languages and service

| Field | Default and effect |
| --- | --- |
| Server address (Python Server IP address in 4.2.0) | `http://localhost:8890`. Use the full base URL of the intended Server, including the actual port. For Docker, use the published host port. |
| Check Connection | Checks Server reachability and capabilities. A successful check leaves model credentials, quota and assets untested. |
| Source and target languages | `en` to `zh-CN`. Choose from the menus or enter language codes. |
| Translation engine | `pdf2zh_next` by default. `pdf2zh` is the legacy engine. `wenyi` is optional. |
| Translation service | The provider used by the engine. Next defaults to `siliconflowfree`, legacy to `bing`. Wenyi requires DeepSeek. Activate a matching API configuration when credentials are required. |
| Translation threads | Legacy engine only. Default 4. More parallel requests can hit provider limits. |
| Maximum QPS | Next defaults to 10 API requests per second. Reduce this if the provider rate-limits requests. |
| Maximum workers | Next defaults to 0, which follows QPS. A positive value limits concurrent workers. |
| Skip last pages | Default 0. Skipped pages can still appear in the output. |
| Show translation progress | On. Displays task progress in the lower-right corner of Zotero. |

## Attachment titles

**Rename attachment title after translation** is on by default. It changes what Zotero displays for the attachment. Zotero manages filenames separately.

| Title format | Result |
| --- | --- |
| Short title – service – type | Uses the parent item's short title. If missing, only service and type remain. |
| Prefer short title – service – type | Default. Falls back to the first words of the full title if the short title is missing. |
| Title prefix – year – service – type | Uses the first words of the title and adds the publication year. |
| Full title – service – type | Keeps the complete title. |
| Custom template | Combines fields and literal text in the template box. |

**Prefix word count** starts at 20. It appears in the two presets that can use a prefix. In a custom template, `{titlePrefix}[$5]` uses the first five words, while `{titlePrefix}` uses the saved count. Words are separated by whitespace. Unspaced titles stay whole.

Other fields include `{title}` (full title), `{shortTitle}`, `{author}` or `{firstCreator}` (Zotero creator summary), `{year}`, `{service}` and `{type}` (such as `mono` or `dual`). Missing fields expand to empty text and literal separators remain. See [Attachment naming](./attachment-naming.md).

## Legacy pdf2zh 1.x

| Setting | Effect |
| --- | --- |
| Enable BabelDOC | Off. Tries the experimental legacy BabelDOC path while keeping the legacy engine. |
| Skip font subsetting | Off. May help some rendering failures but can increase file size. |
| Upload or clear font | Select a custom font file or restore the default. No custom font is set initially. |

## PDF layout and content

| Setting | Default and effect |
| --- | --- |
| Font | `auto` lets Next choose a font family. |
| Dual display mode | Both PDF2zh engines default to side by side (`LR`). The other mode alternates original and translated pages. The Server may join or split pages to match this selection. |
| Translation first | Off. When enabled, the translation comes first or appears on the left. |
| Do not generate Dual / Mono | Both off. Each switch suppresses an engine output. Clear it if a file selected below needs that output. |
| Keep only translated pages | Off. Limits the result to translated pages when selecting a range or skipping pages. |
| Translate table text | Off. Tries to translate text inside detected cells. |
| Prettier tables | Off. Requires table translation and adds layout handling for reliably identified cells. |
| Math compatibility | Off. Tries to improve some radicals, variables and fraction bars. |
| Skip reference list translation | Off. Preserves detected reference lists while retaining in-text citations in the translation workflow. |

**Version limits.** Release 4.2.0 added a table adapter for BabelDOC 0.7.1. Version 4.3.0 also handles `pdf2zh_next 2.10.2` with [BabelDOC 0.8.2](./babeldoc-0.8.2.md). The 4.1.9 package lacks the new table adapter. Rotated, cropped, merged, image-heavy or ambiguous tables may retain the source. Compare a small sample with one experimental option enabled at a time.

## Glossary

| Control | Effect |
| --- | --- |
| Save automatically extracted glossary | Off. Available only when automatic extraction is enabled. |
| Disable automatic glossary extraction | Checked by default. Imported CSV glossaries still work. Clearing this option enables extraction and may increase API usage and cost. |
| Download template | Save an example CSV and follow its column structure. |
| Select glossary CSV | Import the contents into plugin settings. Reimport edits. Moving the original CSV has no effect. |
| Remove | Clear the imported copy while keeping the original file. |

## Scans, compatibility and cache

| Setting | Default and effect |
| --- | --- |
| Force OCR workaround | Off. Forces the engine's scan workaround and takes precedence over automatic mode. |
| Automatic OCR workaround | On. Lets the engine detect existing OCR layers. Image-only scans may need external OCR. |
| Enhanced compatibility | Off. Combines measures including skipping cleanup and disabling rich text. It can change bilingual order. |
| Skip cleanup | Off. Try this if the generated PDF has compatibility problems. |
| Disable rich text translation | Off. Reduces formatting work that can cause compatibility issues in some PDFs. |
| No watermark | On. A legacy compatibility option that may affect output names. It cannot remove a watermark already present in the input. |
| Ignore translation cache | Off. Resends text to the provider and may increase cost and time. |

In 4.3.0, automatic OCR works with math compatibility and enhanced tables on both BabelDOC 0.7.1 and 0.8.2. The engine may use its standard layout rules for OCR text layers or large scans. In 4.3.0, forced OCR pauses enhanced tables and math compatibility while retaining your preferences. Native table text translation remains available. In 4.3.0, explicitly turning off both OCR switches skips scanned page detection.

## Default files and automatic opening

| Output | Default | Contents |
| --- | --- | --- |
| Mono | On | Translation only |
| Dual | On | Source and translation |
| Single-column Mono | Off | Reformatted translation for a narrow screen |
| Single-column Dual | Off | Reformatted bilingual version |
| Crop and compare | Off | Vertically split pages joined side by side |
| Direct comparison | Off | Source and translation joined side by side without cropping |

Each **Open after generation** switch starts off. It opens that result only if generated. Check both output selection and the engine's Mono/Dual suppression switches.

## Wenyi workflow

[Wenyi](./wenyi.md) uses the active DeepSeek key for whole documents. Its output choices are saved separately.

| Field | Default and effect |
| --- | --- |
| Prompt genre | Academic. Choose Literary for literary texts. |
| Book understanding | Off. Analyzes the whole document for context before translation. |
| Three-draft synthesis | Off. Combines three drafts and requires polishing. |
| Polish | Off. Revises the first translation. Controlled by synthesis when enabled. |
| Review | Off. Checks the complete result and may revise it. |
| Annotation and link alignment | Off. Tries to preserve annotation and link positions. |
| Mono and bilingual outputs | Mono on, bilingual off. Select at least one. |
| Bilingual order | Translation first, on the left. Applies only to bilingual output. |

## LLM API manager and editor

| Control | How to use it |
| --- | --- |
| Service name | Select a built-in provider or choose **Custom** and enter a name for an OpenAI-compatible service. |
| Model name | Enter the provider's exact model ID. |
| API key | Enter your provider credential. A free model can still require a key. SiliconFlow Free works without one. |
| Base URL | Use the provider's API base address. A website or console URL will not work. |
| Activate this configuration | Only one active configuration per service. Select that service in the main settings as well. |
| Extra parameters / Add parameter | Pick a supported key or enter one manually. Blank fields generally inherit engine defaults. See [Extra parameters](./extra-params.md). |
| Fetch models | Queries the current address with the entered credentials. Test the selected model with one page. |
| View models / Get API key | Opens provider resources where available. The Zhipu editor links to key setup and identifies a free model. Check the provider's terms for other models. |
| Save / Cancel | Save edits or exit without applying them. |
| Delete next to an input | Removes the indicated saved service, model, URL or key history entry. Check the confirmation first. |
| Add / Edit / Delete | Manage saved API configurations. |
| Activate / Pin | Activate selects the configuration to use for a service. Pin only moves a row to the top. |

Keep keys out of screenshots and shared logs. For provider-specific reasoning and JSON options, see [Configuration](./configuration.md).
