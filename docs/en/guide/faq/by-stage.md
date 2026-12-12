# Troubleshooting by stage

Find the first step that failed. Keep the same small PDF for each test and change one setting at a time. A successful connection checks the Server, while a completed translation also checks the engine, provider and attachment import.

## 1. Before installation

Use desktop Zotero and download the plugin XPI and `server.zip` from the [same release](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest). Check free space on both the install and user cache drives. The local launcher can prepare Python 3.12 and dependencies. See [Installation](../installation.md) or the [AI agent guide](../agent-install.md).

## 2. During installation

- **Download or extraction failed.** Verify the downloaded ZIP opens and extract the entire folder. Keep `server.py`, `requirements.txt` and the launchers together. See [Network issues](./network.md).
- **Python, uv or Conda missing.** Identify which interpreter the launcher uses. An installed Python elsewhere may have different packages. For an existing manual environment, see [Virtual environments](./virtual-env.md).
- **Access denied, missing module or DLL error.** Read the first error and identify the affected file or subprocess. Verify directory permissions and dependencies in that environment. See [Environment issues](./environment.md).

## 3. Starting the Server

Run `Start-Server-Windows.cmd`, `Start-Server-macOS.command` or `Start-Server-Linux.desktop`. Keep the window open. Check the listening URL in the log, then open that URL with `/health` appended. Expect `status` to be `ok`.

If port 8890 is occupied, compare the actual listening port with Zotero's address. If multiple instances are running, verify the intended one by its process and version before changing anything. Use the published port for [Docker](../docker.md) and the configured port for [Homebrew](../homebrew.md).

## 4. Installing the plugin

In **Tools → Plugins**, install `zotero-pdf-2-zh.xpi` and confirm it is enabled in the active Zotero profile. If the menu is missing, check version compatibility and right-click a locally available original PDF attachment. See [Plugin features](./plugin-features.md).

## 5. Configuring translation

In **Settings → PDF2zh**, click **Check Connection**. Select source and target languages. For a trial without a key, choose `pdf2zh_next` with `siliconflowfree`. For your own account, activate the API configuration and select the same provider in the service menu. See [Configuration](../configuration.md).

| Provider response | What to check |
| --- | --- |
| 401 or invalid key | Re-enter the key in the active configuration for the selected provider. |
| 403 or model unavailable | Check the requested model ID, Base URL and account access. |
| 429 | Read the provider's response. Wait and lower QPS for rate limits. Check remaining quota if the response mentions exhaustion. |
| Insufficient balance | Pause retries. Check the API account or switch to a service you can use. |
| DNS, proxy or TLS failure | Check connectivity on the machine that made the request. The plugin's model list and the Server's translation requests can take different routes. |

See [Translation services](./translation-service.md) for credential and quality issues.

## 6. Translating a PDF

Right-click a one-page original PDF with selectable text and choose **PDF2zh → Translate PDF**. Check that a new task appears in the Server monitor.

- **No task.** Recheck the selected attachment and Server URL.
- **Preparing the environment.** Check [engine status](../package-update.md). An unused engine may still be pending.
- **Downloading assets or retrying.** Watch log timestamps, bytes downloaded or cache growth. Keep the Server open while progress continues. The current source warms up BabelDOC in the background. Release 4.2.0 may download assets during the first task. If downloads fail, check network and cache access from the engine environment. See [BabelDOC compatibility](../babeldoc-0.8.2.md).
- **Scanned PDF.** Check for selectable text. An image-only file may require OCR before translation.
- **Completed but no attachment.** Compare the actual output and the requested Mono/Dual files, then check the Zotero import log and parent item. Review [output settings](../settings-reference.md).

## 7. Reporting an unresolved problem

Match the task ID or timestamp to the first specific error. From the Server monitor, copy the redacted task log. If the task log is unavailable or truncated, include the matching excerpt from `server/logs/server.log`. Keep debug mode off. Review the excerpt for keys, private filenames and paths before sharing.

Include your operating system, Zotero, plugin and Server versions, engine, service, steps and expected result. See [How to report an issue](./asking-questions.md).
