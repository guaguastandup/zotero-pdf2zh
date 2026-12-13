startup-begin = Addon is loading
startup-finish = Addon is ready

prefs-title = PDF2zh

prefs-menu-translate = Translate PDF
prefs-menu-cut = Crop PDF
prefs-menu-crop-compare = Bilingual PDF (after cropping)
prefs-menu-compare = Bilingual PDF

operation-progress-title = PDF2zh
operation-progress-processing = Preparing request...
operation-progress-submitting = Submitting “{ $fileName }”...
operation-progress-accepted = Submitted. { $action } “{ $fileName }” now
operation-progress-running = { $action } “{ $fileName }”{ $suffix }
operation-progress-importing = Server finished. Importing attachments for “{ $fileName }”...
operation-progress-file-done = Imported “{ $fileName }”
operation-progress-file-cancelled = Cancelled “{ $fileName }”
operation-progress-file-failed = “{ $fileName }” failed: { $message }
operation-progress-waiting = Waiting to process “{ $fileName }”
operation-progress-reconnecting = Rechecking the Server connection; the task may still be running
operation-progress-summary = Processed { $done } of { $total } files
operation-action-translate = Translating
operation-action-crop = Cropping
operation-action-compare = Building bilingual PDF
operation-action-crop-compare = Building cropped bilingual PDF
operation-batch-progress = { $current }/{ $total }: { $text }
operation-error-translate = Select the original PDF or its parent item.
operation-error-crop = Select an original, translated-only, or bilingual PDF to crop.
operation-error-compare = Bilingual Compare needs an original or bilingual PDF. Select one of those attachments.
operation-error-crop-compare = Cropped Bilingual Compare needs an original, bilingual, or cropped bilingual PDF.
operation-error-crop-compare-terminal = This PDF is already a cropped bilingual comparison. Select the original or a bilingual PDF to run it again.
operation-error-compare-terminal = This PDF is already a bilingual comparison. Select the original or a bilingual PDF to run it again.

operation-error-no-selection = Select an item or PDF attachment first.
operation-error-wenyi-translate-only = Use Translate PDF with Wenyi. For a bilingual file, enable bilingual output in Wenyi settings.
operation-error-wenyi-key-required = Wenyi needs a DeepSeek API key. Add and activate a DeepSeek entry in Translation Service Configuration.
operation-error-unknown = The operation failed without an error message. Check the Server log.
operation-error-single-file = Could not process { $fileName }

    { $message }
operation-batch-started = Started { $count } file(s). Please wait.
operation-batch-completed =
    { $kind ->
        [cancelled] Finished. Succeeded: { $succeeded }, failed: { $failed }, cancelled: { $cancelled }
        [failed] Failed. { $failed } file(s) failed
        [mixed] Finished. Succeeded: { $succeeded }, failed: { $failed }
       *[success] All done. Succeeded: { $succeeded }
    }
operation-error-no-output-selected = Select at least one PDF under the output options in PDF2zh settings before translating.
operation-error-no-files = The Server returned no files to import. Check the task record and output folder first.
operation-error-completed-no-files = The Server marked the task complete but returned no files. Check the output folder before translating again.
operation-table-native-fallback = This Server does not support the selected enhanced table mode. Standard table translation is used for this task.
operation-error-partial-attachments = Imported { $attached } of { $total } attachments. Check the Server output folder for the remaining files.
operation-reference-native-fallback = This Server cannot skip references. References will be translated for this task.

operation-error-no-attachments = No attachments were imported into Zotero. Check the Server output folder and add the files manually if available.
operation-error-no-attachment = The selected item has no usable PDF attachment. Add a PDF or select a PDF attachment directly.
operation-error-not-pdf = This attachment format is unsupported. Select the PDF you want to process.
operation-error-source-missing = The source PDF is unavailable on this computer. Open it in Zotero to download it, or relink the local file.
operation-error-source-read = The source PDF could not be read. It was not submitted. Check that Zotero can open it.

    Technical details: { $detail }
operation-error-no-task-id = The Server accepted the request without a task ID. Check the Server task list before submitting again.
operation-error-task-missing = The Server no longer lists this task. It may have restarted. Check the task log and output folder before submitting again to avoid duplicate charges.
operation-error-wait-timeout = Timed out waiting for the result. The task may still be running. Check the Server task list first.
operation-error-task-pending = The task is still running. Check its progress on the Server.
operation-error-flash-server = This Server cannot control thinking for deepseek-flash. No translation was submitted. Use a Server that supports this feature and try again.
operation-error-result-empty = The Server returned an empty file for { $fileName }. Check the file in the Server output folder first.
operation-error-result-invalid = The Server returned an invalid PDF for { $fileName }. Open the file in the Server output folder to check it.

    Technical details: { $detail }
operation-error-import-no-item = Zotero did not create an attachment.
operation-error-import-file = Zotero could not import { $fileName }. Check that you can edit the library, or add the file manually from the Server output folder.

    Technical details: { $detail }
operation-error-detail-truncated = See the Zotero debug log for the full error.

server-error-missing-address-title = Set the PDF2zh Server address
server-error-missing-address-help = In Zotero Settings → PDF2zh, enter the address under “Server address”, for example http://localhost:8890.
server-error-invalid-address-title = Invalid PDF2zh Server address
server-error-invalid-address-help = Enter a Server address starting with http:// or https://, for example http://localhost:8890.
server-error-unreachable-title = Cannot connect to PDF2zh Server
server-error-unreachable-help = For a local Server, check that it is running. For a remote Server, verify the address and network. Then use “Check Connection” in PDF2zh settings.
server-error-timeout-title = PDF2zh Server did not respond in time
server-error-timeout-help = Check that the Server is still running. For a remote Server, also check the network connection.
server-error-unexpected-response-title = No valid response from PDF2zh Server
server-error-unexpected-response-help = Check that “Server address” points to PDF2zh Server. If the address is correct, check that the plugin and Server versions match.
server-error-access-denied-title = The Server denied access
server-error-access-denied-help = Check the permissions on the Server or proxy. For a shared Server, contact its administrator.
server-error-file-too-large-title = The PDF exceeded the upload limit
server-error-file-too-large-help = Use a smaller PDF, or ask the administrator to raise the upload limit on the Server or proxy.
server-error-file-missing-title = The result file is missing from the Server
server-error-file-missing-help = Check whether the file was moved or removed from the Server output folder. If you find it, add it to Zotero manually.
server-error-http-title = Server request failed (HTTP { $status })
server-error-http-help = Check the Server log. For a shared Server, send this message to its administrator.
server-error-phase-check = The file has not been submitted.
server-error-phase-submit = Submission could not be confirmed. Check the Server task list before trying again.
server-error-phase-poll = The task was submitted and may still be running. Check the task list after reconnecting.
server-error-phase-download = The task returned a result. Check the Server output folder before trying to import it again.
server-error-phase-rejected = The Server or proxy rejected the upload.
server-error-details = Technical details: { $detail }

glossary-no-file = No glossary selected
glossary-picker = Choose a custom glossary CSV
glossary-error-format = Select a nonempty glossary CSV.
glossary-error-read = Could not read the glossary. Select a UTF-8 CSV again in the plugin settings.
glossary-error-size = The glossary must be no larger than 1 MiB.
glossary-error-server = This Server cannot use a custom glossary. Connect to one that supports uploads, or clear the selected glossary.
operation-error-wenyi-server = This Server does not support Wenyi. Connect to one that supports Wenyi, or choose a different engine in the plugin settings.
glossary-template-saved = Template saved: {$path} — fill in your terms and upload it in the plugin settings.
glossary-template-failed = Failed to save template: {$error}

custom-service-server-required = This Server cannot use the custom model configuration. Update the Server or choose a built-in provider.

# Server progress and warnings
stage-start = Starting…
stage-queue = Queued. Tasks ahead { $count }
stage-install = Installing the translation engine. This may take a few minutes.
stage-repair = Repairing the translation environment…
stage-download = Downloading resources for the first translation. The time depends on your network. Keep the Server window open.
stage-check = Checking resources for the first translation. Keep the Server window open.
stage-parse = Analyzing the PDF layout…
stage-glossary = Extracting terms…
stage-layout = Converting the bilingual layout…
stage-crop = Cropping pages…
stage-compare = Assembling bilingual pages…
stage-running = Processing…
warning-saved-key = No key was sent for { $service }. The Server is using its saved key. Charges may apply. Check your API settings.

# Settings dialog
settings-invalidFont = Select a .ttf, .otf, .woff or .woff2 font.
settings-colService = Service
settings-colModel = Model
settings-colApiUrl = API URL
settings-colApiKey = API key
settings-colActivate = Active
settings-colExtraData = Extra parameters
settings-connectionTitle = Server connection
settings-checking = Checking connection…
settings-successLine = ✓ Connected to Server { $version }
settings-synced = Address updated automatically from { $url }

# LLM API editor
editor-windowTitle = LLM API editor
editor-serviceName = LLM service
editor-servicePlaceholder = Select or enter a service (e.g. deepseek)
editor-deleteCustomService = Delete custom service
editor-modelName = Model
editor-modelPlaceholder = Select or enter a model (e.g. deepseek-flash)
editor-deleteCustomModel = Delete custom model
editor-apiKey = API key
editor-showApiKey = Show API key
editor-hideApiKey = Hide API key
editor-deleteApiKey = Delete saved key
editor-baseUrl = Base URL
editor-deleteCustomUrl = Delete custom URL
editor-activate = Activate this configuration and disable others for the same service
editor-extraParams = Extra parameters
editor-addParam = + Add parameter
editor-zhipuFree = GLM-4.7-Flash is free. Enter a BigModel API key, activate and save. Other models may incur charges.
editor-getApiKey = Sign up / Get a BigModel API key
editor-customServiceChoice = Custom (enter a name)
editor-customServiceHint = Choose a name. Enter your OpenAI-compatible model, API key and Base URL. Additional parameters use the OpenAI-compatible format.
editor-modelList = Supported models
editor-cancel = Cancel
editor-save = Save
editor-editTitle = Edit LLM API configuration
editor-addTitle = Add LLM API configuration
editor-parameterName = Parameter name
editor-parameterValue = Parameter value
editor-selectPlaceholder = Select…
editor-openModelList = Open model list
editor-deleteRecord = Delete saved entry
editor-cannotDelete = Cannot delete
editor-confirmDeleteService = Delete the service history for { $value }?
editor-deepseekThinkingModeTitle = Thinking mode (off by default to limit costs)
editor-deepseekReasoningEffortTitle = Reasoning effort (only with thinking enabled)
editor-deprecatedDeepSeekModel = Choose a DeepSeek V4 model such as deepseek-flash. The old deepseek-chat and deepseek-reasoner names cannot be saved.
editor-deepseekNonFlashSpellingAlert = Cannot confirm thinking support. Check the model name, e.g. deepseek-flash or deepseek-v4-flash.
editor-deepseekThinkingCompatWarning = Cannot confirm the Server can control thinking for deepseek-flash. This may increase costs. Choose OK to save as deepseek-v4-flash or Cancel to edit.
editor-extraFieldsHint = Choose a parameter or enter your own. Leave blank for defaults. Supported fields include { $value }.
editor-customServiceModelRequired = Enter a model name for this service.
editor-customServiceUrlInvalid = Enter a URL starting with http:// or https://. Put the API key in its own field.
editor-extraFieldsHintEmpty = No preset fields. Enter your own if needed.
editor-extraFieldUnset = Default
editor-selectExtraField = Select a field…
editor-customExtraField = Custom…
editor-fetchModels = Fetch models
editor-fetching = Fetching models…
editor-fetched = Fetched { $value } models. Defaults remain available.
editor-noModels = No model list in the response
editor-baseUrlRequired = Enter a Base URL first
editor-apiKeyRequired = An API key is required
editor-modelRequired = Select or enter a model
editor-failed = Fetch failed. { $value }
editor-testConn = Test connection
editor-testingConn = Testing connection…
editor-testOk = ✓ Connected ({ $value } ms)
editor-testOkTrailingWarning = ✓ Connected ({ $value } ms). Remove /chat/completions from the Base URL.
editor-testSkipped = Save and check this service by translating a page
editor-testAuthFailed = Authentication failed (401). Check your API key and provider.
editor-testQuotaFailed = Insufficient balance or quota (402). Check your provider account.
editor-testRateLimit = Request limit reached (429). Check your quota or lower QPS.
editor-testModelNotFound = Model { $value } unavailable. Check its name and permissions.
editor-testOllamaMissingModel = Ollama is running. Install the model with ollama pull { $value }
editor-testOllamaOffline = Check that Ollama is running on the expected port.
editor-testHtmlEndpoint = The URL returned a web page. Enter the API endpoint, usually ending in /v1.
editor-testInvalidUrl = Base URL must start with http:// or https://
editor-testNetworkFailed = Test failed. You can still save. { $value }
editor-testAdvisoryHint = You can save regardless of the test result.
editor-legacyModel = Switched { $value } to deepseek-v4-flash. Thinking defaults to off unless already configured.
editor-unsupported = This provider may not support listing models. Built-in defaults are unchanged.
editor-disabled = Off
editor-enabled = On
editor-low = Low
editor-high = High
editor-max = Maximum
editor-timeout = Timeout (seconds)
editor-temperature = Temperature
editor-reasoning = Reasoning effort (only some models accept none)
editor-json = JSON mode (off by default)
editor-sendTemperature = Send temperature
editor-sendReasoning = Send reasoning effort
editor-maxTokens = Maximum predicted tokens
editor-apiVersion = API version
editor-thinking = Enable thinking
editor-sendThinking = Send thinking parameter
editor-thinkingMode = Thinking mode
editor-thinkingEffort = Reasoning effort
editor-domain = Domain hint

# Translation errors
engine-ASSET_PREPARATION_FAILED-title = Resources required for the first translation are not ready.
engine-ASSET_PREPARATION_FAILED-hint = Try again later. If it still fails, open this task's log to check the resource download.
engine-PDF_UNREADABLE_TEXT-title = Text could not be extracted from this PDF.
engine-PDF_UNREADABLE_TEXT-hint = Use a PDF with selectable text, or run OCR before translating.
engine-PDF_ALREADY_TRANSLATED-title = This PDF was already generated by translation and cannot be translated again as a source file.
engine-PDF_ALREADY_TRANSLATED-hint = Select the original untranslated PDF attachment in Zotero and try again.
engine-PDF_ENCRYPTED_OR_CORRUPTED-title = This PDF is password-protected or corrupted and could not be read.
engine-PDF_ENCRYPTED_OR_CORRUPTED-hint = Remove the password protection (or re-download/re-export a valid PDF) and try again.
engine-BITSTRING_INCOMPATIBLE-title = The translation engine could not load bitstring.
engine-BITSTRING_INCOMPATIBLE-hint = Run python manage_packages.py doctor in the Server folder to check the engine environment.
engine-API_QUOTA_EXCEEDED-title = Your translation provider account has insufficient balance or exhausted its quota.
engine-API_QUOTA_EXCEEDED-hint = Check your billing/quota in the provider console, or switch to another translation service in settings.
engine-API_RATE_LIMIT-title = The model provider limited this request (HTTP 429 / rate limit).
engine-API_RATE_LIMIT-hint = Check your provider quota first. If quota is available, lower QPS or parallel jobs and try again.
engine-API_KEY_MISSING-title = The translation engine did not receive an API key for the selected service.
engine-API_KEY_MISSING-hint = Open Zotero Settings → PDF2zh → LLM API Configuration, enter the key and activate the matching service. For OpenAI-compatible endpoints, use your actual provider's key, not necessarily an OpenAI key.
engine-API_CONFIG_MISSING-title = The selected translation service is missing required settings (such as an API key or local host URL).
engine-API_CONFIG_MISSING-hint = Fill in the required fields under LLM API Configuration in plugin preferences and make sure it is activated.
engine-API_AUTH_FAILED-title = The model provider rejected API authentication.
engine-API_AUTH_FAILED-hint = In Translation Service Configuration, check the active provider, API key, and access to the selected model.
engine-API_MODEL_NOT_FOUND-title = The configured model name does not exist or your account does not have access to it.
engine-API_MODEL_NOT_FOUND-hint = Check the model spelling in LLM API Configuration (use Fetch Model List or Test Connection to verify).
engine-API_ENDPOINT_INVALID-title = The configured API Base URL is invalid or returned an HTML webpage instead of an API response.
engine-API_ENDPOINT_INVALID-hint = Check Base URL in LLM API Configuration (usually ends with /v1; do not paste a web console page or append /chat/completions).
engine-API_CONTENT_FILTERED-title = Part of the document triggered the model provider's content safety filter.
engine-API_CONTENT_FILTERED-hint = Try switching to another translation service or model in plugin settings and translate again.
engine-LOCAL_SERVICE_UNREACHABLE-title = Could not connect to the local model service (e.g. Ollama or XInference is not running).
engine-LOCAL_SERVICE_UNREACHABLE-hint = Make sure your local model service is running and its port matches Base URL in LLM API Configuration.
engine-NETWORK_CONNECTION_FAILED-title = Network connection failed while contacting the provider or downloading assets (proxy / SSL / timeout).
engine-NETWORK_CONNECTION_FAILED-hint = If you use a system proxy or VPN, try adjusting or disabling it, and verify network access to the API endpoint.
engine-DISK_OR_FILE_LOCKED-title = Could not write the output file (disk full or the file is locked by another application).
engine-DISK_OR_FILE_LOCKED-hint = Close any external PDF viewer holding the target file, check free disk space, and try again.
engine-PDF_RESOURCE_LIMIT-title = This PDF's internal structure is too complex and exceeded the parser resource limit.
engine-PDF_RESOURCE_LIMIT-hint = Try re-printing/exporting it to a new PDF in a PDF viewer, or split it into smaller parts.
engine-ENGINE_SUBPROCESS_CRASHED-title = The translation engine subprocess crashed or lost IPC connection (often due to low memory or antivirus interference).
engine-ENGINE_SUBPROCESS_CRASHED-hint = Free up memory, check antivirus exclusions, or open the Web Monitor to inspect the task log.
engine-LEGACY_TENCENT_SDK_INCOMPATIBLE-title = The Tencent Cloud translation SDK is incompatible with legacy pdf2zh.
engine-LEGACY_TENCENT_SDK_INCOMPATIBLE-hint = Run python manage_packages.py doctor in the Server folder to check the legacy engine environment.
engine-detail = Technical details:
engine-fingerprint = Error fingerprint
engine-exit = The translation engine exited unexpectedly. Open Web Logs & Doctor and copy the failed task log.
engine-unknown = Translation failed. Check the task log or copy the error for support.
dialog-close = Close
dialog-copy = Copy Error
dialog-open = Open Web Logs & Doctor

stage-translating = Translating { $current }/{ $total }
progress-details = Details
progress-collapse = Hide details
progress-monitor = Open monitor
progress-cancel = Cancel current file
progress-cancelling = Waiting for cancellation…
progress-too-late = Already saving or finished. Too late to cancel.
progress-cancel-error = Cancellation unconfirmed. Check the monitor.
progress-elapsed = Elapsed { $time }
progress-wait = Waiting for engine updates
effect-references = References
effect-tables = Enhanced tables
effect-math = Math
effect-references-applied = Kept { $count } fragments
effect-tables-applied = Selected { $count } text cells, kept { $preserved } whole tables
effect-math-applied = Protected { $count } runs, adjusted { $rules } lines, added { $fonts } font patterns
effect-none = No matching content
effect-native = Used native processing
effect-ocr = OCR or scan detected, enhancement skipped
effect-fuse = Possible false match, skipping disabled
effect-rotated = Rotated or cropped page, skipping disabled
effect-unknown = No details from the engine
stage-output = Preparing translated files…
