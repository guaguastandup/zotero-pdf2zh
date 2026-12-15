# Configuration

For the current build, see [settings by field](./settings-reference.md). Check [installation](./installation.md) for differences between source and release builds.

## Attachment title templates

Select **Custom template** under **Rename translated attachment titles**. For example, `{titlePrefix}[$5]-{year}-{service}-{type}` takes the first five words of the full title. Custom mode specifies the count in the template and hides the separate word-count input. Legacy templates without a count retain the previously saved count (initially 20); an explicit count such as `[$5]` is recommended. The count must be a positive integer and applies only to `titlePrefix`. Words are separated by whitespace; truncated text ends in an ellipsis. Titles without spaces are kept whole.

| Field | Meaning |
| --- | --- |
| `{title}` | Full Zotero item title |
| `{titlePrefix}` | First words of the full title |
| `{shortTitle}` | Zotero short title, empty if absent |
| `{author}` / `{firstCreator}` | Zotero firstCreator summary; multiple creators and organizations follow Zotero formatting; empty when unavailable |
| `{year}` | Four-digit year from the item date |
| `{service}` | Translation service name |
| `{type}` | Output type, such as mono or dual |

Missing fields become empty; template separators remain. The **Prefer short title - service - type** preset uses the title prefix when the short title is absent.


## Plugin Settings

Open **Tools → PDF2zh Preferences** in Zotero.

### Python Server IP

- Default: `http://127.0.0.1:8890`
- If you change `server.py --port`, update the plugin URL accordingly.
- v4.1.0 binds the Server to `127.0.0.1` by default. For intentional remote deployment, start it explicitly with:

```shell
python server.py --host 0.0.0.0
```

::: warning Remote access
`0.0.0.0` exposes the Server to other devices reachable on the current network. Configure firewall rules and enable it only when remote access is intended.
:::

### Translation Engine

| Feature | pdf2zh 1.x | pdf2zh_next 2.x |
|---|---|---|
| Status | Legacy compatibility | **Recommended** |
| Config | `config.json` | `config.toml` |
| Custom fonts | Supported | Primarily upstream font-family selection |
| Dual layouts | Basic | LR side-by-side / TB alternating pages |
| OCR / table / glossary features | Fewer | More complete |
| DeepSeek V4 Thinking | N/A | Supported in 2.9.0+ |

Use **pdf2zh_next** unless you specifically depend on a legacy feature.

### Wenyi engine (first version)

An optional whole-document engine for complete, text-layer PDFs, with monolingual
and optional side-by-side bilingual output. Cropping, separate comparison actions,
skipped pages and OCR are not supported.
Your PDF2zh settings are retained when switching back.

1. Use matching plugin and Server builds from main. The v4.1.8 release predates Wenyi. Check that `/health` lists `wenyi` in `engines`, then select **Wenyi** as the engine.
2. Add and activate **DeepSeek** in **LLM API Configuration Management**, supplying
   a key and choosing thinking mode and reasoning effort. The model is fixed to
   `deepseek-flash`; the configured model name, API URL and other extra parameters
   are ignored. There is no fallback to the Server's key environment variable.
   Missing thinking settings mean disabled / high.
3. Start the Server normally (`python server.py`) and translate a PDF. First use
   creates a dedicated Python 3.12 environment, `zotero-wenyi-venv`, installs the latest
   stable Wenyi packages from PyPI or a selected mirror and starts a local bridge.
   No manual installation is needed; initial setup and model-resource downloads can take time.

In **Wenyi Workflow Configuration**, the **Translation style** dropdown defaults
to **Academic** (`academic`); choose **Literary** (`literary`) for literary texts.
The choice is saved in the plugin and passed to the CLI as `--prompt-genre`
before the subcommand, not written into YAML. It does not change the CLI's own
default style.

Use the checkboxes to enable or disable each stage.
All optional stages default to unchecked. Wenyi is an optional experimental engine,
not the recommended default. Previously saved choices are preserved; uncheck these
options for the lowest additional cost. Three-draft precision
generates three drafts and combines them with polishing, locking polishing on
until disabled, then restoring your saved choice. These stages increase time and
usage; disabling them saves cost at the expense of context or quality checks.
Thinking controls appear only in the shared LLM configuration.

**Align annotation/link anchors** defaults to unchecked. It controls the CLI's
annotation/link placement stage (`pipeline.annotation_alignment`), not PDF page
geometry or side-by-side layout.

Under **Default Generated File**, monolingual output defaults to checked and
bilingual output to unchecked. Select either or both; at least one edition is
required. Each edition uses the same **Automatically Open After Generation**
preference as PDF2zh. Wenyi's edition choices are saved separately from PDF2zh's
generation settings.
Enabling bilingual output unlocks **Bilingual order (left to right)**:
**Translation first** (default) puts the translation on the left, and
**Original first** puts the original on the left. Disabling bilingual output
retains the selected order for next time. This requires a Wenyi CLI that applies
`output.bilingual_order` to PDF exports; older CLIs always put the original on
the left and must be updated to use this option.

The key is injected only into the task's CLI process, not task files or the bridge.
Use a trusted Server and HTTPS for remote connections. The CLI and AGPL BabelDOC
bridge remain separate processes communicating over HTTP.
See [engine-package updates](./package-update.md#dedicated-wenyi-environment) for maintenance.

For manual management, use `--wenyi-python /path/to/environment/python` to select
the Python containing `wenyi-cli` and `wenyi-core`, and `--wenyi-bridge-url` for an
external bridge. Setting only the latter keeps the managed CLI. With
`--enable_venv=False`, the Server's Python is used unless `--wenyi-python` is set,
and the external bridge defaults to `http://127.0.0.1:8765`.
`--wenyi-timeout` defaults to 10800 seconds, excluding environment setup.
The selected Wenyi installation must provide Core's runtime bridge connection API
(`wenyi_core.pdf_bridge.connection`); an incompatible installation fails with an
update/interpreter-selection message instead of falling back to another CLI or port.

#### Checkpoints and repeated submissions

Keep the Server running until completion. After an interruption, submit the same
PDF again with the same source/target languages and data root to continue from
Core's checkpoints. Each submission has a new task ID, progress/result receipts,
configuration, logs and outputs; it does not reopen an old task in the task list.
Progress percentages describe the current stage. There is no separate resume/cancel UI.

The plugin identifies PDFs by SHA256 and passes an unchanged copy named internally
`source.pdf` to Core. Renaming a PDF does not lose its checkpoints; different bytes,
even under the same filename, never share translation state. Explicit source
languages and automatic detection have separate state; `zh-CN` and `zh` normalize
to the same target, while different target languages use Core's separate target
directories and run locks. Only complete PDFs are supported: skipped pages, OCR
and page-selection requests are rejected before execution. Workflow/model changes
do not force already completed translations to be regenerated.

The Server starts the managed bridge on a new private port as needed. Its launcher
resolves extraction and export requests to the current address without changing
the saved source hash, session ID, paragraph IDs, pages or frozen layout snapshot.
The saved `zotero-wenyi://bridge` address is a non-network identity, not a service
URL; do not invoke generated task configs directly with a standalone CLI. Without
the launcher/resolver, this address cannot be used for HTTP. Standalone Wenyi CLI
behavior is unchanged. External bridges must keep their own persistent
`WENYI_BABELDOC_STATE_DIR` across restarts. A missing or incompatible session fails
explicitly; the plugin never silently re-extracts it to replace an old paragraph mapping.

#### Data root and disposable caches

Wenyi data belongs to this plugin alone, not the Server installation directory or
Wenyi Desktop/CLI/Web projects. Set `--wenyi-data-dir` or `ZOTERO_WENYI_DATA_DIR`;
the flag takes precedence. Defaults are:

- Linux: `$XDG_DATA_HOME/zotero-pdf2zh/wenyi`, or `~/.local/share/zotero-pdf2zh/wenyi`.
- macOS: `~/Library/Application Support/zotero-pdf2zh/wenyi`.
- Windows: `%LOCALAPPDATA%\zotero-pdf2zh\wenyi`, or the profile's `AppData\Local` equivalent.

| Within the data root | Purpose and retention |
|---|---|
| `translations/` | Persistent Core checkpoints, source artifacts, terminology and locks. Retain for continued translation. |
| `bridge/sessions/` | Persistent managed-bridge source PDFs and frozen layout/session snapshots. Required for resumed export; **not a disposable cache**. Back up together with `translations/`. |
| `tasks/<task-id>/` | Uploaded PDF, internal input copy, task config, receipts, logs and output PDFs. Completed attempts may be removed manually after all using tasks stop; a new submission supplies a fresh input copy. |
| `runtime/` | Managed-bridge diagnostic log. Not translation state. |
| `cache/` | Default location for downloadable fonts, models and tokenizer resources. May be cleared while stopped; missing resources are downloaded again. |

Override the cache with `--wenyi-cache-dir` or `ZOTERO_WENYI_CACHE_DIR` (flag first).
It must not overlap checkpoints, tasks, sessions or runtime directories, or contain
the data root. Cache settings affect only the Wenyi CLI/managed bridge child
processes, not PDF2zh or Server-global cache settings. An external bridge manages
its own asset cache. The dedicated Python environment remains installation-managed
(`server/zotero-wenyi-venv/`); published attachment copies remain in the Server's
existing `server/translated/` download directory.

No automatic cleanup, migration or discovery of old `server/wenyi-tasks/`,
`server/wenyi-runtime/` or Desktop/CLI/Web data occurs. Changing data roots selects
independent state; keep the same root for continuity. Do not point the cache at a
directory containing unrelated data. Only the owner should manually remove data,
with the Server/bridge stopped and a backup if continued translation/export is needed.
These directories contain private documents and logs; do not upload them wholesale.
Do not overwrite this adaptation with an upstream Server package that does not yet support Wenyi.

### Bing and Bing (Edge)

- Existing Bing settings keep their original route. Bing (Edge) is an experimental option requiring a matching plugin and local Python `pdf2zh_next` Server.
- This option sends text to `edge.microsoft.com`. Requests can still be refused or rate limited. Try a single non-sensitive page first.
- The routes never switch automatically. Changing the selection leaves saved API profiles intact.

## LLM API Configuration

Create or edit providers in **LLM API Configuration Management**.

**For DeepSeek via SiliconFlow**, select `pdf2zh_next` and the built-in **SiliconFlow (silicon)** provider. Starting in 4.3.1, **Thinking mode** defaults to **Off**. Check this setting if you previously enabled thinking or chose to omit the parameter. Try one page and review your SiliconFlow usage before translating a batch. [Compare the three modes](./extra-params.md#siliconflow).

| Field | Description |
|---|---|
| Service | Translation provider |
| Model | Model name |
| Base URL | API base endpoint |
| API Key | Credential |
| Extra Parameters | Service-specific `extraData` fields |

v4.1.0 can **fetch model lists** from supported providers. Fetched models are merged with built-in defaults and user history, then deduplicated. A failed fetch never removes the default list.

### Custom service names and configuration switching

Enter a custom service name in the LLM API editor, fill in the API URL, model and key,
and save it. Custom names use the OpenAI-compatible interface and appear in both
PDF2zh engines' service selectors. Built-in services retain their own adapters;
Wenyi continues to use its DeepSeek configuration.

Update the plugin and Server together. The selected LLM API replaces the service
settings for that task. Switching from five extra fields to two removes the other
three fields. An explicitly cleared key is not restored from the Server config.
Each task uses a separate temporary configuration that is deleted after execution;
the shared config file is not rewritten. Partial requests from older clients still
retain manually configured defaults.

### Secret logging

Plugin and Server logs mask API keys, tokens, secrets and password-like fields instead of printing plaintext credentials.

## Custom glossary

In Zotero Settings → PDF2zh, select `pdf2zh_next` and click **Choose CSV**. Use a UTF-8 CSV up to 1 MiB with `source` and `target` columns. For example:

```csv
source,target
domain adaptation,领域自适应
attention mechanism,注意力机制
```

An optional `tgt_lng` column limits an entry to a target language, such as `zh-CN`. The plugin stores the selected CSV content in its settings and sends it to the configured Server when translating. Moving or deleting the original file does not affect translation. Click **Remove** to stop using it. This requires a Server that supports glossary uploads. The selected file takes precedence over the Server's `glossaries` setting.

**Automatic glossary extraction is off by default starting in 4.3.1.** Leave **Disable automatic glossary extraction** checked to use only your CSV. To extract additional terms from the paper, clear that checkbox. You can then select **Save automatically extracted glossary**. Extraction may increase API usage and cost.

## Bilibili Index-Translate and OpenCode Go

Update both the plugin and Server. Select the local Python version of `pdf2zh_next` and try one non-sensitive page at 1 QPS.

- **Bilibili Index-Translate** sends extracted text to Bilibili. Select it directly in the service menu. No API key or separate proxy is needed. If rate limited, try again later.
- **OpenCode Go (experimental)** is intended for coding agents. [Check that your plan allows this use](https://opencode.ai/docs/console/go/#where-can-i-use-it). In LLM API settings, select OpenCode Go, enter a Go key, choose a Chat Completions model, save and activate the configuration. Loading the public model list does not validate your key. Translation may consume your quota.

Under OpenCode Go, DeepSeek V4 models request thinking off by default. Selecting an effort enables reasoning. “Use model default” sends no reasoning parameters. Fetch models to refresh the available levels. Some models only offer effort controls. The provider determines the actual behavior.

Under Extra parameters, add `temperature`, `top_p`, `top_k`, `max_tokens`, `frequency_penalty`, `presence_penalty`, `seed` or `stop` as needed. A stop sequence can be text or a JSON array of up to four strings. Support varies by model. Hidden options are omitted on save. The connection probe caps output separately from translation.

`openai_timeout` sets the engine request timeout in seconds. `openai_enable_json_mode` applies only to engine steps requesting JSON. Bilibili uses non-streaming translation with thinking off, temperature 0 and an output limit of 4096 tokens per request.

## DeepSeek

v4.1.0 exposes:

- `deepseek-v4-flash`
- `deepseek-v4-pro`

Deprecated `deepseek-chat` / `deepseek-reasoner` choices are removed from the UI. The old names are only used to identify saved configurations for migration. Configurations without an explicit thinking choice migrate as follows:

```text
deepseek-chat
→ deepseek-v4-flash + thinking=disabled

deepseek-reasoner
→ deepseek-v4-flash + thinking=disabled
```

An explicitly saved thinking choice is preserved. A retired model name never automatically enables thinking; migrated requests use the new model name.

### Thinking Mode

The cost-conscious PDF translation default is:

```text
Thinking Mode = Disabled
```

When enabled:

```text
Reasoning Effort = low / high / max
```

Thinking Control requires a compatible actual `pdf2zh_next` runtime. New configurations default to disabled, and saved choices are preserved. Both enabling and disabling must be sent explicitly to the provider; an unsupported runtime stops before an API request and shows an update message. See [Extra Parameters](/en/guide/extra-params) and [Translation Environment Updates](/en/guide/package-update).

## QPS and Pool Size

- **QPS** limits translation request rate.
- **Pool Size** limits concurrent workers.
- **Pool Size = 0 (recommended)** leaves `pool_max_workers` unset so `pdf2zh_next` follows its normal QPS-based behavior.

The old `pool size = qps × 10` guidance is obsolete. For the Bing and Google limitations on a single worker and translated pages, see [known issues](./faq/plugin-features.md#known-issues).

## Dual PDF Layouts

### Side by Side / LR

Original and translated content share one page side by side.

With the upstream default order, this normally means:

```text
Original | Translation
```

Enabling **Translation First** reverses the order.

### Alternating Pages / TB

Original and translated pages alternate.

::: info Historical label
Older UI/docs called TB “Top & Bottom”. In the current upstream behavior it means **Alternating Pages**, not a same-page vertical layout.
:::

## PDF Post-processing

v4.1.0 tracks PDF operation state to avoid invalid repeated processing:

```text
origin
→ mono / dual(LR/TB)
→ mono-cut / dual-cut / compare / crop-compare
```

`compare` and `crop-compare` are terminal results. Repeating the same operation on a terminal file is blocked before upload.

When Crop or Crop-Compare is requested for an LR dual PDF, the Server first normalizes the layout internally and then completes the real `dual-cut` / `crop-compare` operation. The internal LR→TB conversion is no longer mistaken for the final result.

See [Translation Options](/en/guide/translation-options).

## Other pdf2zh_next Options

### Keep Only Actually Translated Pages

Useful only when a page range is active, for example together with **Skip Last Pages**.

### OCR Workaround

This primarily improves compatibility with scanned/special PDFs that already contain a text layer; it is not a complete OCR engine. BabelDOC 0.8.2 defaults to automatic OCR-text handling. Force takes precedence when both legacy options are enabled. In 4.3.0, explicitly turning off both OCR switches skips scanned page detection. Image-only scans still need an external OCR step.

### Enhance Compatibility

Enable only when you encounter rendering or text-layer problems. The upstream compatibility path may also change ordering/layout behavior.

### Math Compatibility (Experimental)

Disabled by default. Try it for some radical, isolated variable and short fraction
bar recognition problems. It applies to the pdf2zh_next Python engine on validated
version combinations; other combinations fall back to native processing. This is
separate from Enhance Compatibility. Inspect the formulas and text layout after use.

### Watermark-free output (legacy engines)

Under **Compatibility and cache**, this option is on by default. On older BabelDOC engines it suppresses the first-page watermark. Starting with BabelDOC 0.7.0, neither setting adds that watermark. Engines that recognize the setting still use it to choose whether filenames include `.no_watermark`. If the engine ignores it, the Server checks both names in the current job. [BabelDOC release notes](https://github.com/funstory-ai/BabelDOC/blob/main/docs/release-notes/v0.7.0.md)

For Docker deployments with a separate engine container, update the Server image as well so its launcher passes this preference to the engine.

## Configuration Migration

v4.1.0 no longer overwrites user configuration from `.example` files on every startup.

The Server:

- preserves existing user values;
- preserves unknown custom fields;
- adds missing defaults;
- refreshes project-managed `venv.json` package constraints while keeping additional user packages;
- backs up an unparseable old config as `.invalid.bak`.

`config.toml.example` follows the `pdf2zh_next 2.9.0` schema while keeping Zotero PDF2zh product defaults such as DeepSeek V4, watermark-free output and `zh-CN`.

## Server Command-line Arguments

| Parameter | Default | Description |
|---|---|---|
| `--host` | `127.0.0.1` | Bind address |
| `--port` | `8890` | Server port |
| `--enable_venv` | `True` | Managed translation environments |
| `--env_tool` | `auto` | Keep existing uv/conda; prefer uv for a fresh environment |
| `--check_update` | `True` | Check Server updates on startup |
| `--update_source` | `gitee` | Preferred `gitee` / `github`; both are tried |
| `--enable_mirror` | `True` | Optimize package download sources |
| `--enable_winexe` | `False` | Windows standalone exe mode |
| `--skip_install` | `False` | Disable automatic environment creation/repair |

Examples:

```shell
# Normal use
python server.py

# Force conda
python server.py --env_tool=conda

# Force uv
python server.py --env_tool=uv

# Prefer GitHub for Server updates (Gitee is still tried if GitHub fails)
python server.py --update_source=github

# LAN access (advanced)
python server.py --host 0.0.0.0
```

## Next Steps

- [Installation](/en/guide/installation)
- [Translation Options](/en/guide/translation-options)
- [Extra Parameters](/en/guide/extra-params)
- [Translation Environment Updates](/en/guide/package-update)

Selecting a service that requires an API key shows a reminder if no active key is configured in the plugin. Keyless services such as SiliconFlow Free are exempt. Free Zhipu models still require a key. You can ignore the reminder if credentials are configured on the Server.

Template names are `{titlePrefix}` and `{shortTitle}`, not snake_case. These rules change attachment display titles, not disk filenames or Zotero global renaming preferences. See [Zotero renaming compatibility](./attachment-naming.md).

To add a named OpenAI-compatible service, choose **Custom (enter a name)** in the service menu, then enter your preferred name, model, API key and Base URL.
