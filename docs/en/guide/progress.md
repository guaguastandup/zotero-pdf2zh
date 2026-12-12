# Track and cancel translations

These controls require the **4.3.0 plugin and Server**. Enable **Show translation progress** under **Settings → PDF2zh** in Zotero. Dismissing the lower-right popup leaves the job running. Reopen the web monitor from settings at any time.

## Read the two indicators

**File progress** includes submission, translation, output generation and attachment import. The engine can finish translating while the Server is still writing files.

**Batch progress** gives each file equal weight. If the first of four files is 80% complete, the batch is at 20%. Failed and cancelled files count as processed. The final summary lists each outcome separately. Progress does not predict the time remaining.

For batches of four or more, the popup shows the batch and current file. Choose **Details** for the complete filenames, individual states and elapsed time. Choose **Open monitor** to inspect a task log. If your Zotero build lacks these buttons, use the monitor link in settings.

## When progress pauses

| Stage | Next step |
| --- | --- |
| Installing the engine or checking assets | Keep the Server window open. Allow automatic retries to finish |
| Queued | Check how many tasks are ahead. Submitting again creates an extra job |
| Translating or waiting for an engine update | Check the task log. A long paragraph, a complex page or a slow provider can delay the next update |
| Reconnecting | The plugin queries the existing job. Verify the Server is still running before resubmitting to avoid duplicate charges |
| Importing | Check the original Zotero item. If the result exists only in the monitor, save it before troubleshooting the import |

## Cancel one file

After the Server accepts the job, choose **Cancel current file** or cancel the matching job in the monitor. Wait for the cancelled state. The next file in the batch will still run. A job that is already saving or importing may finish before cancellation. Providers may still charge for requests they have received.

## Check which enhancements ran

For `pdf2zh_next`, open **Details** or the monitor history. Look for the options you requested.

| Option | What the report means |
| --- | --- |
| Skip references | Counts preserved layout fragments. One entry can span several fragments. Rotated or cropped pages and possible false matches can disable skipping |
| Enhanced tables | Counts text cells selected for translation and entire tables kept in the source language. Check the final wording in the PDF |
| Math compatibility | Counts protected runs, adjusted lines and added font patterns. Compare radicals, indices and fractions with the original |

“No matching content” means the adapter found nothing eligible. “Native processing” means the engine used its standard behavior. Missing details are inconclusive. Older Servers may omit these reports.

Forced OCR pauses enhanced tables and math compatibility while retaining your preferences. Native table text translation remains available. Check that scans have a usable text layer. [Version limits](./babeldoc-0.8.2.md) · [Troubleshoot by stage](./faq/by-stage.md)
