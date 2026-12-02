startup-begin = Addon is loading
startup-finish = Addon is ready

prefs-title = PDF2zh

prefs-menu-translate = Translate PDF
prefs-menu-cut = Cut PDF
prefs-menu-crop-compare = Bilingual PDF(After Cropping)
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
operation-progress-summary = Processing { $done }/{ $total } file(s)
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
operation-error-babeldoc-compare = BabelDOC mode in pdf2zh 1.x cannot generate a direct side-by-side comparison. Turn off BabelDOC to generate that comparison, or choose another output such as a translated-only PDF.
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
server-error-missing-address-help = In Zotero Settings → PDF2zh, enter the address under “Python Server IP”, for example http://localhost:8890.
server-error-invalid-address-title = Invalid PDF2zh Server address
server-error-invalid-address-help = Enter a Server address starting with http:// or https://, for example http://localhost:8890.
server-error-unreachable-title = Cannot connect to PDF2zh Server
server-error-unreachable-help = For a local Server, check that it is running. For a remote Server, verify the address and network. Then use “Test Connection” in PDF2zh settings.
server-error-timeout-title = PDF2zh Server did not respond in time
server-error-timeout-help = Check that the Server is still running. For a remote Server, also check the network connection.
server-error-unexpected-response-title = No valid response from PDF2zh Server
server-error-unexpected-response-help = Check that “Python Server IP” points to PDF2zh Server. If the address is correct, check that the plugin and Server versions match.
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
