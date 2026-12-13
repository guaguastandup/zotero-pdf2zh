# Quick start

Use [Zotero desktop](https://www.zotero.org/download/) and the matching plugin and Server. The launchers can prepare uv, Python 3.12 and Server dependencies for you. You can also [ask an AI agent to help](./agent-install.md).

## 1. Install the plugin and extract the Server

Download **zotero-pdf-2-zh.xpi** and **server.zip** from the [same release](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest).

- In Zotero, open **Tools → Plugins**. Drag the XPI into the window and confirm the installation. Keep the XPI intact.
- Fully extract `server.zip` into a permanent, writable folder. Find the folder containing both `server.py` and `requirements.txt`.

## 2. Start the Server

Open the launcher for your system in the extracted folder. Keep the terminal open throughout translation.

| System | Launcher |
| --- | --- |
| Windows | Double-click `Start-Server-Windows.cmd`. |
| macOS | Double-click `Start-Server-macOS.command`. |
| Linux | Open `Start-Server-Linux.desktop`. Allow launching if prompted, or run `sh ./Start-Server-macOS.command` from that folder. |

For next time, create a shortcut or alias to the launcher. Leave the original files together. Older packages without these launchers and existing Conda installations are covered in [Installation](./installation.md).

If the launcher reports a running Server, keep the original window open. To switch folders or versions, finish any running jobs, stop the original Server and start the new copy. When another application holds the default port, the launcher tries other ports.

## 3. Connect and choose a service

Open **Settings → PDF2zh** and click **Check Connection**. Compare the address with the one printed in the terminal. The usual local address is `http://127.0.0.1:8890`. Current local builds can find another available port. If discovery fails or you use a remote Server, enter the actual URL manually.

Choose the source and target languages. To try one page without an API key, select **pdf2zh_next** and **SiliconFlow Free** (`siliconflowfree`). For your own account, [configure and activate a provider](./configuration.md) and select it in the service menu. Choose **Mono** for a translated copy, **Dual** for a bilingual copy, or both.

## 4. Translate and open one page

Right-click a non-sensitive original PDF attachment with selectable text and choose **PDF2zh → Translate PDF**. Start with a one-page file.

The first run can take longer while BabelDOC downloads fonts and models. Version 4.3.0 in managed mode starts this check in the background. Release 4.2.0 may wait until the first task. **Keep the Server window open.** Progress can pause while downloads continue.

When the task finishes, open the new attachment under the original Zotero item and check the language and layout. If it fails, follow the [FAQ by stage](./faq/by-stage.md) or check the [settings reference](./settings-reference.md).

In 4.3.0, [check batch and file progress or cancel one file](./progress.md) in the lower-right popup. Closing it leaves the job running.
