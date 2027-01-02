pref-title = Zotero PDF2zh
pref-help = { $name } Build { $version } { $time }

pref-config          = Zotero PDF2zh Configuration
pref-config-basic    = Translation settings
pref-serverip        = Server address
pref-engine          = Translation Engine
pref-engine-wenyi-note = Wenyi is an optional experimental engine, currently using DeepSeek. Extra workflow stages are off by default; enable only as needed. Long documents may use many tokens and take considerable time.
pref-wenyi-pipeline-title = Wenyi Workflow Configuration
pref-wenyi-service = Translation service (currently DeepSeek only)
pref-wenyi-prompt-genre = Translation style
pref-wenyi-prompt-genre-academic =
    .label = Academic
pref-wenyi-prompt-genre-literary =
    .label = Literary
pref-wenyi-book-understanding = Whole-document prescan
pref-wenyi-translation-mode = Three-draft precision
pref-wenyi-polish = Polish translation
pref-wenyi-review = Whole-document Review
pref-wenyi-annotation-alignment = Align annotation/link anchors
pref-wenyi-bilingual-order = Bilingual order (left to right)
pref-wenyi-target-first =
    .label = Translation first
pref-wenyi-source-first =
    .label = Original first
pref-service         = Translation Service
pref-threadNum       = Translation threads
pref-qps             = Max QPS (Requests Per Second)
pref-poolSize        = Max Concurrent Workers (0 = follow QPS)
pref-attachment-naming = Attachment naming
pref-rename          = Rename translated attachment titles
pref-rename-style    = Title format
pref-rename-style-short =
    .label = Short title - service - type
pref-rename-style-short-or-prefix =
    .label = Prefer short title - service - type
pref-rename-style-prefix =
    .label = Title prefix - year - service - type
pref-rename-style-full =
    .label = Full title - service - type
pref-rename-style-custom =
    .label = Custom template
pref-rename-example-shortTitle = Example: LLM Survey-service-type
pref-rename-example-shortTitleOrPrefix = Uses the short title when available; otherwise keeps the word count above. Example: { $prefix }-service-type
pref-rename-example-titlePrefix = Example: { $prefix }-2024-service-type
pref-rename-example-fullTitle = Example: Attention Is All You Need-service-type
pref-rename-example-custom = Example template: { $example }
pref-rename-prefix-length = Prefix words
pref-rename-template = Title template
pref-showProgress    = Show translation progress in the Zotero popup
pref-skipLastPages   = Number of pages to skip at the end

pref-sourceLang      = Source Language
pref-targetLang      = Target Language

# pdf1x
pref-babeldoc        = Enable Babeldoc (Experimental)
pref-skipSubsetFonts = Skip font subsetting (may fix rendering, creates larger files)
pref-fontFile        = Upload Font File
pref-clear =
    .label = Clear

# pdf2x
pref-ocr             = Force OCR workaround (experimental)
pref-autoOcr         = Automatically use the OCR workaround for scanned documents
pref-transFirst      = Put translation first in Dual output (left side in side-by-side mode)
pref-next-output = Layout and output files
pref-prefer-omni-paper = Prefer OmniPaper for arXiv papers with LaTeX source
pref-next-content = Tables, formulas and references
pref-next-glossary = Glossaries
pref-next-scans = Scanned pages and OCR
pref-next-advanced = Compatibility and cache
pref-noWatermark = Watermark-free output (legacy engines)
pref-fontFamily      = Choose Font
pref-dualMode        = Dual Mode
pref-pdf1x-config-title = pdf2zh 1.x Configuration
pref-pdf2x-config-title = pdf2zh 2.x Configuration
pref-dualMode-lr =
    .label = Left-Right
pref-dualMode-tb =
    .label = Top-Bottom (Alternating Pages)
pref-saveGlossary    = Save automatically extracted glossary
pref-disableGlossary = Disable automatic glossary extraction
pref-glossary-auto-help = Automatic extraction is off by default. Imported CSV glossaries still work. Clearing this checkbox enables extraction and may increase API usage and cost.

pref-glossary-file-choose = Choose CSV
pref-glossary-file-template = Download template
pref-glossary-file-clear = Remove
pref-glossary-file-help = Fill in the template and select “Choose CSV” to import it. The terms are saved in settings, so you can move or delete the file after importing.
pref-noDual          = Skip bilingual (Dual) output
pref-noMono          = Skip translated-only (Mono) output
pref-skipClean       = Skip cleanup (may improve compatibility)
pref-disableRichTextTranslate = Disable rich text translation (may improve compatibility)
pref-enhanceCompatibility = Enhance compatibility (enables skip clean / disable rich text and may force translation first)
pref-translateTableText = Translate table text (experimental)
pref-skipReferences = Skip reference list translation (experimental; keeps in-text citations)
pref-prettierTables = Prettier tables
pref-onlyIncludeTranslatedPage = Keep only translated pages when selecting or skipping pages

pref-gen = Default output files
pref-open = Open when ready
pref-mono = Mono (translation only)
pref-dual = Dual (original and translation)
pref-mono-cut = Single-column Mono (mobile)
pref-dual-cut = Single-column Dual (mobile)
pref-crop-compare = Side-by-side comparison (split pages first)
pref-compare = Side-by-side comparison (whole pages)

pref-llmapi-services  = Translation Service Configuration
pref-llmapi-add       = Add
pref-llmapi-remove    = Remove
pref-llmapi-edit      = Edit
pref-llmapi-activate  = Activate
pref-llmapi-totop     = Pin
pref-check-connection = Check Connection
pref-open-web-dashboard = Open Web Monitor
pref-ignoreCache      = Skip translation cache (re-requests the service, may cost extra; off by default)

pref-mathCompatibility = Math compatibility (experimental, improves some radicals, variables and fraction rules)

pref-wenyi-book-understanding-description = Analyze the document before translating. Adds model calls, token usage and waiting time. Off by default.
pref-wenyi-translation-mode-description = Generate multiple drafts and synthesize them; also enables polishing. Substantially increases token usage and runtime. Off by default.
pref-wenyi-polish-description = Polish the initial translation with extra model calls. Off by default.
pref-wenyi-review-description = Check the translated document and potentially revise it in multiple rounds. Long documents may take much longer. Off by default.
pref-wenyi-annotation-alignment-description = Attempt to align annotation and link anchors. Adds processing steps. Off by default.

pref-rename-template-fields = { $title } full title · { $prefix } title prefix · { $short } short title · { $author } author · { $year } year · { $service } service · { $type } output type. { $count } takes 5 words.

pref-configure-service = Configure API
pref-more-outputs = More output options
pref-request-settings = Request and processing settings
pref-omni-service-config-hint = Check and activate the selected service configuration.
pref-service-config-hint = Configure and activate an API key unless already set on the Server.
pref-dual-input-hint = Choose common values from the dropdown on the right. Type a special language code or custom service name in the box on the left.
pref-next-output-advanced = Advanced output toggles (keep defaults unless needed)
pref-llmapi-title = LLM API Configuration
pref-llmapi-desc = Add API keys for your translation services. Double-click a row to edit it, then activate it to use the service above.
pref-notice-title = Notes
pref-notice-server = 🌷 Start the Server before translating and keep its terminal open. Update the plugin and Server together.
pref-notice-github-label = 🌷 GitHub:
pref-notice-gitee-label = 🌷 Gitee:
pref-notice-docs-label = 🌷 Docs:
pref-notice-free = 🌷 This plugin is free and open source. Visit the repository for community links.

pref-ocrConflict = Forced OCR pauses enhanced tables and math compatibility. Your preferences are saved. Native table text translation remains available.

pref-openai-compatible =
    .label = OpenAI-compatible
pref-load-error = Some PDF2zh settings could not load. Close and reopen Settings. If the problem persists, check Help → Report Errors for details.

pref-hymt-local =
    .label = Tencent Hy-MT3 (Local)
pref-hymt-local-note = The first translation downloads about 1.93 GB to server/hymt-local/ on the Server computer. Later jobs reuse it. No API key or Ollama needed. CSV glossaries are supported. Automatic term extraction and cloud fallback are off.
pref-hybrid-free-note = Hybrid Free tries Bilibili, enabled GLM and Hy-MT3, then Bing. Text may go online. For offline use select Hy-MT3 alone.
pref-index-translate-note = Experimental. Extracted text goes to Bilibili. No key needed. Thinking is off. Try 3–5 QPS. If QPS or Pool Size exceeds 5, both use the lowest of 5 and the positive settings. Pool Size 0 follows QPS.

pref-opencode-go-note = Experimental. Go is intended for coding agents. Check that your plan allows document translation. Requires a Go key and uses quota.

pref-pool-local =
    .label = Include local Hy-MT3 (initial download of about 1.9 GB)
pref-pool-flash =
    .label = Include GLM-4.7-Flash (automatically uses the active Zhipu key)
pref-hymt-rate-note = QPS defaults to 10. Set Pool Size to 0 for automatic tuning or a positive number for a custom limit. PDFs share one model. Memory and device budgets limit concurrency. Hybrid Free allows up to 3 workers. The model unloads after 3 idle minutes.

pref-changelog = Release notes and Server updates
pref-update-both = Updating the plugin does not update the Server. Update both after your translations finish.
pref-changes-446 = 4.4.6 · One-click API setup pre-selects the active service and shows full HTTP 422 connection diagnostics. Decluttered menus, single-column crop for bilingual PDFs, hardened TinyTeX setup, and /paper drag-and-drop.
pref-changes-445 = 4.4.5 · Common output options appear first. Configure the selected translation service directly. All settings and features are preserved.
pref-changes-444 = 4.4.4 · OmniPaper respects attachment names, source language, concurrency and table settings. Skip references and confirm retries in Zotero.
pref-changes-443 = 4.4.3 · OmniPaper can export multiple PDF layouts at once. Manage request limits and cache in Zotero. Update the Server too. Improved TeX font setup and recovery of missing attachments.
pref-changes-442 = 4.4.2 · OmniPaper adds free services, more languages and a serif default for Chinese. Improved TeX setup and Windows layout checks.
pref-changes-441 = 4.4.1 · pdf2zh_next can now prefer OmniPaper for arXiv papers with LaTeX sources. Off by default.
pref-changes-440 = 4.4.0 · OmniPaper adds native arXiv typesetting and bilingual paragraphs. Update Server too.
pref-changes-436 = 4.3.6 · Hardened Hybrid Free failover and BabelDOC warmup retries, fixed native table overlap and preserve mode, and improved DeepSeek Flash support.
pref-changes-435 = 4.3.5 · Fixed Python detection on Windows and improved Hy-MT3 memory handling and configuration checks.
pref-changes-434 = 4.3.4 · Added local Hy-MT3 translation and optional Hy-MT3 and GLM-4.7-Flash support in Hybrid Free.
pref-changes-433 = 4.3.3 · Added Hybrid Free and fixed repeated progress bars on Windows.
pref-upgrade-guide = How to update
pref-all-releases = All releases

pref-omni-service = OmniPaper translation service

pref-omni-requests = Requests and cache
pref-omni-timeout = Timeout (s)
pref-omni-retries = Retries
pref-omni-rpm = RPM (0 = unlimited)
pref-omni-tpm = TPM (0 = unlimited)
pref-omni-stream = Stream responses
pref-omni-refresh = View cache
pref-omni-clear = Clear selected cache
pref-quick-shortcut-label = Quick setup shortcut
pref-quick-shortcut-reset = Reset default
pref-quick-shortcut-clear = Disable
pref-open-quick-config = Open quick setup
pref-quick-shortcut-note = Defaults to the 2-key shortcut Alt+P (Option+P on macOS). Click the field and press a 2-key shortcut (such as Alt+P or Ctrl+E) to customize, or press Backspace / Disable to turn off.
pref-omni-bilingual =
    .label = Bilingual paragraphs
pref-omni-font = Chinese font
pref-omni-sans =
    .label = Sans
pref-omni-serif =
    .label = Serif (default)
pref-omni-kai =
    .label = LXGW WenKai
