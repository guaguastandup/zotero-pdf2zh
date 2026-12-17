# Quick start

Use [Zotero desktop](https://www.zotero.org/download/) and the matching plugin and Server. The launchers can prepare uv, Python 3.12 and Server dependencies for you. You can also [ask an AI agent to help](./agent-install.md).

## 1. Install the plugin and extract the Server

Download **zotero-pdf-2-zh.xpi** and **server.zip** from the [same release](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest).

- In Zotero, open **Tools → Plugins**. Drag the XPI into the window and confirm the installation. Keep the XPI intact.
- Extract the entire `server.zip` archive.

## 2. Start the Server

Open the launcher for your system in the extracted folder. Keep the terminal open throughout translation.

| System | Launcher |
| --- | --- |
| Windows | Double-click `Start-Server-Windows.cmd`. |
| macOS | Double-click `Start-Server-macOS.command`. |
| Linux | Open `Start-Server-Linux.desktop`. Allow launching if prompted, or run `sh ./Start-Server-macOS.command` from that folder. |

For next time, create a shortcut or alias to the launcher. Leave the original files together. Older packages without these launchers and existing Conda installations are covered in [Installation](./installation.md).

## 3. Connect and choose a service

Open **Settings → PDF2zh** and click **Check Connection**. For a remote Server, enter its address first. [Troubleshoot a failed connection](./faq/network.md).

Choose the source and target languages. To try one page without an API key, select **pdf2zh_next** and **Hybrid Free**. For your own account, [configure and activate a provider](./configuration.md) and select it in the service menu. Choose **Mono** for a translated copy, **Dual** for a bilingual copy, or both.

## 4. Translate and open one page

Right-click a non-sensitive original PDF attachment with selectable text and choose **PDF2zh → Translate PDF**. Start with a one-page file.

The first run can take longer while BabelDOC downloads fonts and models. **Keep the Server window open.** Progress can pause while downloads continue.

When the task finishes, open the new attachment under the original Zotero item and check the language and layout. If it fails, follow the [FAQ by stage](./faq/by-stage.md) or check the [settings reference](./settings-reference.md).

[Check batch and file progress or cancel one file](./progress.md) in the lower-right popup. Closing it leaves the job running.
