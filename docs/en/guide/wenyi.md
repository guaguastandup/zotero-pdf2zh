# Translate whole PDFs with Wenyi

::: tip What Wenyi is for
Wenyi reads the whole PDF before translating it section by section. It keeps the original layout
as far as possible and can produce a translated PDF and a side-by-side bilingual PDF.
It only handles **complete PDFs with a text layer**. For scans, selected pages or cropping,
keep using PDF2zh. The document text is sent to DeepSeek for translation.
:::

This page covers using Wenyi from the plugin. For the engine itself and its standalone apps,
see the [Wenyi project](https://github.com/BigDawnGhost/wenyi).

## Before you start

- The plugin and Server must both be version 4.1.9 or later. Open the Server's `/health` page and check that `engines` lists `wenyi`.
- Get a DeepSeek API key. Wenyi currently supports DeepSeek only and never uses keys configured on the Server.
- The key is passed to Wenyi only while translating and is not written to task files. If the Server runs on another machine, connect only to a Server you trust and use HTTPS.

## First translation

1. In the plugin settings, set **Translation Engine** to **Wenyi**. Your PDF2zh settings stay as they are when you switch back.
2. In **LLM API Configuration**, add a DeepSeek entry, enter the API key, activate it and save.
   The same entry has **Thinking mode** and **Reasoning effort**: thinking is off by default; when on, choose `low`, `high` (default) or `max`.
   Wenyi always uses the `deepseek-flash` model. The model name, API URL and other extra parameters in that entry have no effect.
3. Try a short, non-sensitive PDF first: right-click the PDF attachment in Zotero and choose **PDF2zh → Translate PDF**.
   This is the only operation Wenyi supports.
4. On first use, the Server prepares a dedicated Wenyi environment and downloads fonts and models. This can take several minutes.
   Later translations start without this wait.

When the translation finishes, the result is added to the Zotero item just like a PDF2zh result.

## Choose the workflow

Adjust these options under **Wenyi Workflow Configuration** in the plugin settings.

**Translation style** defaults to **Academic**, which suits papers and technical documents. Choose **Literary** for novels, essays and other literary texts.

All other options are off by default. Each one makes translation slower and uses more tokens, without guaranteeing a better result.
Translate one document with everything off first, then turn on options one at a time where you want improvement.

| Option | What it does | Extra cost |
| --- | --- | --- |
| Whole-document prescan | Reads the whole document before translating and summarizes each chapter to give the translation context. Upstream Wenyi calls this “book understanding”. | Roughly sends the full text to the model one extra time |
| Polish translation | Revises the first draft so it reads more naturally | About twice as many model requests for the main text |
| Three-draft precision | Translates each passage three times independently, then combines them against the source | About twice the requests of translation plus polishing |
| Whole-document Review | Checks the finished translation and fixes problems such as inconsistencies | May take several rounds; long documents get noticeably slower |
| Align annotation/link anchors | Places links and cross-references from the source on the matching words in the translation. Upstream Wenyi calls this “annotation/style alignment”. | Extra model requests for markers that need positioning |

- Three-draft precision requires polishing: turning it on checks and locks **Polish translation**, and turning it off restores your earlier choice.
- With anchor alignment off, markers whose position cannot be determined directly are left out of the export. This option does not change the page layout or the bilingual page pairing.
- Thinking mode and reasoning effort are set only in LLM API Configuration and are not repeated here.

## Output files

Under **Default output files**, choose at least one edition:

- **Mono** (on by default): the original layout with the text replaced by the translation.
- **Dual** (off by default): each source page and its translated page are placed side by side on one wider page. Text stays text, so you can still select and search it.

With Dual enabled, **Bilingual order (left to right)** is available: **Translation first** (default) puts the translation on the left and the source on the right; **Original first** reverses this.

**Open when ready** follows the PDF2zh setting for each file type. Wenyi saves its own output choices and leaves the PDF2zh settings unchanged.

## Supported languages

Every language in the plugin's list can be the source or the target. The two must be different. For a language that is not
listed, enter its code directly, such as `ar` or `sr-Latn`. Enter `auto` as the source to let the model detect it.

Simplified Chinese, Traditional Chinese (Hong Kong and Taiwan are both translated as Traditional Chinese), English, Japanese,
Korean, French, German, Spanish, Italian, Portuguese, Russian and Vietnamese have their own translation rules. Other languages use general rules.

## Layout and content limits

- **The PDF needs a text layer.** Scans whose pages are only images, with no selectable text, cannot be translated with Wenyi. Use PDF2zh with OCR instead.
- **Only complete documents are translated.** Page skipping, OCR, keeping only translated pages, cropping and separate comparison layouts are unavailable; the plugin turns these settings off for Wenyi.
- **Formulas are not rewritten by the model** and are kept as they are. In rare cases a formula loses its position during translation and is left out of the export, so check pages with formulas.
- Translated text differs in length and font from the source, so some places may look cramped or overflow.

## Progress, cancelling and resuming

- Follow progress on the **Tasks** tab of the Server monitor. The percentage shows the **current stage**, not the whole job. You can also cancel the selected Wenyi task there.
- Keep the Server running until translation finishes. Closing the Server window stops the translation.
- **To resume after an interruption**, run **Translate PDF** on the same PDF again with the same source and target languages. Finished parts are reused and not translated again.
  Each submission creates a new task; old tasks are not reopened.
- One task can run for up to 3 hours, not counting first-time environment setup. After a timeout, finished parts are kept; submit again to continue.
- Wenyi recognizes a PDF by its content: renaming it does not affect resuming, while a file with changed content counts as a new document and starts from scratch.
- A different target language is a separate translation; the two do not affect each other.
- Changing workflow options midway only affects parts not yet translated. Finished parts are not translated again.

## Data location, backups and cleanup

Wenyi data is stored on its own: outside the Server installation and separate from Wenyi Desktop, CLI and Web. Default locations:

| System | Default location |
| --- | --- |
| Linux | `~/.local/share/zotero-pdf2zh/wenyi`, or `$XDG_DATA_HOME/zotero-pdf2zh/wenyi` when `$XDG_DATA_HOME` is set |
| macOS | `~/Library/Application Support/zotero-pdf2zh/wenyi` |
| Windows | `%LOCALAPPDATA%\zotero-pdf2zh\wenyi` |

Start the Server with `--wenyi-data-dir` (or the `ZOTERO_WENYI_DATA_DIR` environment variable) to use another location; the command-line option takes priority.
A new location starts afresh: progress stored in the old location is not carried over.

| Folder | Contents | Safe to delete? |
| --- | --- | --- |
| `translations/` | Translation progress and terminology | **No**, resuming needs it. Back it up regularly |
| `bridge/sessions/` | Source and layout records for each PDF | **No**, producing PDFs needs it. Back it up together with `translations/` |
| `tasks/` | Input copies, logs and output files for each submission | Yes, once the task has finished |
| `runtime/` | Diagnostic logs from the background service | Yes |
| `cache/` | Fonts, models and other downloadable resources | Yes, missing resources are downloaded again |

To move the cache, use `--wenyi-cache-dir` (or `ZOTERO_WENYI_CACHE_DIR`). It must not overlap the other folders above, and should not point to a directory that holds other files.

Stop the Server before cleaning up. These folders contain your documents and logs, so do not upload them wholesale when asking for help.
The `server/wenyi-tasks/` and `server/wenyi-runtime/` folders left by older versions are not migrated or cleaned up automatically.
The Server manages Wenyi's environment (`zotero-wenyi-venv`); see [Engine updates](./package-update.md#dedicated-wenyi-environment) to update it.

## Troubleshooting

**“This Server does not support Wenyi”**

The Server is too old. Update it to 4.1.9 or later following the [installation guide](./installation.md).

**“Wenyi needs a DeepSeek API key”**

Add a DeepSeek entry in LLM API Configuration, enter the API key and activate it.

**The task fails because Wenyi needs a language code, the language is unsupported, or the source and target are the same**

Check the language codes you entered; see [Supported languages](#supported-languages). If a code is well formed but unknown to Wenyi, the details are in the task's `wenyi.log`.

**The task fails and the log mentions “saved layout” or “session not found”**

The layout records for this PDF (in `bridge/sessions/`) are missing or damaged, so the PDF cannot be produced.
Restore `bridge/sessions/` from a backup and submit again. Without a backup, this PDF can only be translated from scratch in a new data location.

**First use stays on environment setup, or installation fails**

This is usually a network or mirror problem. Install manually or switch the package index as described in [Engine updates](./package-update.md#dedicated-wenyi-environment).

**Other failures**

Each task's log is at `tasks/<task ID>/wenyi.log` in the data location; the Server error message gives the full path.
The background service logs to `runtime/bridge.log`.

## Advanced: manage the environment yourself

Most users do not need this. If you do, start the Server with these options:

| Option | Effect |
| --- | --- |
| `--wenyi-python <path>` | Use your own Python with `wenyi-cli` and `wenyi-core` 1.11.0 or later installed |
| `--wenyi-bridge-url <url>` | Use an external BabelDOC bridge; with only this option, the Server still manages Wenyi itself |
| `--wenyi-timeout <seconds>` | Time limit for one task, 10800 seconds (3 hours) by default, excluding environment setup |

With `--enable_venv=False` and no `--wenyi-python`, the Server's own Python is used and the external bridge defaults to `http://127.0.0.1:8765`.
If the Wenyi version in the selected environment is too old, the task stops with a message asking you to update it; it never falls back to another program or port.

When using an external bridge, give it a fixed `WENYI_BABELDOC_STATE_DIR`; otherwise resuming and producing PDFs fail after it restarts.
Task configurations generated by the plugin can only be run by the Server. Do not run them directly with the standalone Wenyi CLI.
