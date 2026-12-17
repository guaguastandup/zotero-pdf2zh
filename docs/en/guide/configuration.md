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

The plugin can translate complete PDFs with Wenyi. See the [Wenyi guide](./wenyi.md) for setup, outputs and task management.

### Bing

- Both saved Bing and Bing (Edge) selections now use the single Bing entry. Text is sent to `edge.microsoft.com`.
- Python `pdf2zh_next` needs a Server with Edge support. For `pdf2zh` 1.x, update the Server too. Standalone EXE builds are unsupported.
- Requests may be refused or rate limited. The old web endpoint is never used as a fallback.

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

## Hybrid Free (experimental)

Select **Hybrid Free** in the local Python version of `pdf2zh_next`. By default each paragraph goes to Bilibili first, then Bing on failure. No key is required.

- **Optional services.** Update both components. Both switches are off by default. Your selection applies to all future Hybrid Free jobs until you change it. With both enabled, the order is Bilibili → GLM-4.7-Flash → local Hy-MT3 → Bing. Hy-MT3 defaults to 10 QPS and a pool size of 0 (start with 1–2 workers and adjust by throughput). A positive Pool Size sets your own concurrency limit. Hybrid Free also applies the overall job limits of up to 3 QPS and 3 workers.
- **Setup.** GLM uses the active Zhipu key with thinking disabled. Hy-MT3 prepares the model before translation (about 1.9 GB on first use) and shares one model across PDFs unless still starting or low on memory. Select standalone Hy-MT3 for local-only translation.
- **Local memory checks.** A cold start requires 4 GiB of available RAM plus 1 GiB per extra slot. Windows checks commit headroom and Vulkan device budgets separately. The Server lowers concurrency if needed. If loading is unsafe, standalone translation reports an error and Hybrid skips Hy-MT3. PDF layout requires additional memory. Below 1 GiB of free RAM or commit headroom, new requests pause until recovery. Five consecutive one-second samples below 1 GiB or one below 512 MiB stop the model. Local-only jobs fail promptly if no translation has started. Check any partially translated PDF for missing passages. Set `ZOTERO_HY_KEEP_ALIVE` before launch to adjust idle time in seconds (default 180, maximum 600, 0 unloads immediately).
- **Timing.** Each remote call has a 10-second deadline and local Hy-MT3 (standalone or pooled) allows 120 seconds for the first text, 60 seconds between text chunks and 4–20 minutes overall depending on input length, excluding setup, queueing and layout. Timeouts, connection errors, 429 and server failures trigger fallback and at least 30 seconds of cooldown, respecting longer Retry-After values. Content filters and 403 stop forwarding.
- **Results.** Empty responses, damaged placeholders and some English-to-Chinese omissions trigger fallback. `--bing` is the engine adapter. `[Hybrid Free] totals` counts valid and unresolved requests, including probes but excluding cache hits. Check the PDF if `unresolved` is positive. Zero does not guarantee completeness.
- **Privacy.** Each fallback receives the original passage. Custom glossaries and automatic term extraction are disabled.

## Bilibili Index-Translate and OpenCode Go

Update both the plugin and Server. Select the local Python version of `pdf2zh_next` and try one non-sensitive page.

- **Bilibili Index-Translate** sends extracted text to Bilibili. Select it directly in the service menu. No API key or separate proxy is needed. If rate limited, try again later.
  - Try 3–5 QPS. Pool Size 0 follows QPS.
  - From 4.3.3, if either setting exceeds 5, the Server sets both to the lowest of 5, QPS and any nonzero Pool Size. Otherwise it keeps both settings.
  - For example, QPS 10 and Pool Size 3 become 3 and 3 for that job. Saved preferences stay unchanged.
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
