# Translate whole PDFs with Wenyi

[Wenyi](https://github.com/BigDawnGhost/wenyi) is an optional experimental engine for complete PDFs with selectable text. It supports translated and side-by-side bilingual PDFs. Use PDF2zh for page ranges, skipping pages, cropping, standalone comparisons or OCR. Switching engines preserves the PDF2zh settings.

## First translation

1. Install a matching [plugin and Server](./installation.md) with Wenyi support, introduced in 4.1.9. Check that `/health` lists `wenyi` under `engines`. Select **Wenyi** in Zotero.
2. Add and activate a **DeepSeek** configuration in the [LLM API editor](./configuration.md). Enter your key there. Wenyi uses `deepseek-flash` and takes only the DeepSeek key, thinking switch and reasoning effort from that configuration. The configured model name, Base URL and unrelated extra parameters have no effect. It does not fall back to Server credentials. Thinking defaults to off, with `high` as the default effort. Choose `low`, `high` or `max` when enabling it.
3. Start with a short, non-sensitive PDF. Right-click the original attachment and choose **PDF2zh → Translate PDF**. On first use, managed mode creates a separate Python 3.12 environment, `zotero-wenyi-venv`, installs Wenyi and starts a local PDF bridge. Allow time for package and asset downloads.

The key is passed to the CLI subprocess for this run. The Server keeps it out of task files and the bridge. Connect only to a trusted Server and use HTTPS for remote access.

## Choose stages and outputs

The plugin defaults to **Academic** prompts. Select **Literary** for literary texts. The choice is passed to the CLI using `--prompt-genre`. It leaves standalone CLI defaults unchanged.

Extra stages start disabled and can increase time and token usage. Enable them one at a time.

| Stage | Effect |
| --- | --- |
| Book understanding | Scans the document before translation to build context. |
| Three-draft synthesis | Combines three drafts and requires polishing. Turning it off restores the previous polish choice. |
| Polish | Revises the initial translation. |
| Review | Checks the whole translation and may revise it. |
| Annotation and link alignment | Tries to position annotations and links correctly. It does not set the page layout. |

Select at least one output. **Mono** is on by default. **Bilingual** is off by default and puts the translation on the left when enabled. Choose source first to reverse the order. Older CLI versions may always place the source first. Wenyi saves its output selection separately and shares the corresponding PDF2zh auto-open switches.

## Cancel or resume

The Server monitor shows progress for the current stage and lets you cancel a running Wenyi task. To resume, submit the same PDF with the same language pair and data directory. Each submission gets a new task ID and separate logs and outputs. Wenyi can reuse earlier checkpoints even if the file has been renamed. A changed file with the same name gets different state.

The content hash identifies the PDF. Explicit and automatic source languages have separate state, while `zh` and `zh-CN` share a target. Changing workflow or model settings alone does not force completed passages to be retranslated.

## Storage and backups

Set `--wenyi-data-dir` or `ZOTERO_WENYI_DATA_DIR` to override the default. Command-line options take priority. The plugin keeps its own data separate from standalone Wenyi installations.

| Platform | Default data directory |
| --- | --- |
| Linux | `$XDG_DATA_HOME/zotero-pdf2zh/wenyi` or `~/.local/share/zotero-pdf2zh/wenyi` |
| macOS | `~/Library/Application Support/zotero-pdf2zh/wenyi` |
| Windows | `%LOCALAPPDATA%\zotero-pdf2zh\wenyi`, falling back to `AppData\Local` under the user profile |

- **Back up `translations/` and `bridge/sessions/` together.** Checkpoints, source PDF copies and frozen layouts are needed to resume translation and export. A missing or incompatible session causes an explicit error.
- `tasks/` holds private input copies, receipts, configuration, logs and outputs per attempt. `runtime/` holds bridge diagnostics. Save any required results before cleaning completed attempts. Download copies are also published in `server/translated/`.
- `cache/` contains downloadable fonts, models and tokenizers. To move it, use `--wenyi-cache-dir` or `ZOTERO_WENYI_CACHE_DIR`. Keep it separate from all state and task directories. Missing resources will be downloaded again.

Stop the Server and bridge before cleaning any files. A new data directory starts separate state. Older task directories and standalone Wenyi data are not migrated automatically. Keep private files out of public bug reports.

## Advanced runtime settings

Use `--wenyi-python` to select a Python environment with `wenyi-cli` and `wenyi-core`, and `--wenyi-bridge-url` to select an external PDF bridge. Specifying the bridge alone keeps the managed CLI. With `--enable_venv=False`, the defaults are the Server's Python and `http://127.0.0.1:8765`. The default `--wenyi-timeout` is 10,800 seconds, excluding environment setup. See [Engine updates](./package-update.md).

Managed bridges use an available local port. The stored `zotero-wenyi://bridge` identifier is resolved by the launcher at runtime. It is not an HTTP endpoint. Use the plugin to resubmit jobs and keep `WENYI_BABELDOC_STATE_DIR` stable for an external bridge. If the Core runtime lacks `wenyi_core.pdf_bridge.connection`, update the environment or select a compatible interpreter.
