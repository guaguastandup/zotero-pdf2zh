# Quick Start

This guide will help you quickly install and configure Zotero PDF2zh plugin.

## Prerequisites

Before you begin, make sure you have:

- [Python 3.12](https://www.python.org/downloads/)
- [Zotero 7–11](https://www.zotero.org/download/)

::: tip Note
On Windows use a folder your account can write to. Open CMD or PowerShell there.
:::

---

## Quick Installation (Recommended)

### Step 1: Install uv

```shell
# macOS/Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows CMD or PowerShell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### Step 2: Download and Setup

On Windows, [download server.zip](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/server.zip), extract it, and open CMD or PowerShell in the folder containing `server.py` and `requirements.txt`. On macOS or Linux use the following commands.

```shell
# Create project folder
mkdir zotero-pdf2zh && cd zotero-pdf2zh

# Download and extract server from the latest Release
curl -L -o server.zip https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/server.zip
unzip server.zip

# Enter server folder
cd server

```

Start the Server from that folder on any of the three systems and keep the terminal open.

```text
uv run --python 3.12 --with-requirements requirements.txt server.py
```

### Step 3: Install Plugin

1. Download the latest plugin: [XPI release](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/zotero-pdf-2-zh.xpi)
2. In Zotero, open "Tools → Add-ons"
3. Drag the xpi file into the add-ons window
4. Restart Zotero if needed

### Step 4: Configure

1. Open Zotero Settings → Zotero PDF2zh
2. Select pdf2zh_next and SiliconFlowFree for a first translation without an API key
3. Set the Server address to `http://127.0.0.1:8890` for a local installation and click **Check Connection**. Right-click an original PDF, choose **PDF2zh → Translate PDF**, and open the resulting attachment

---

## Next Steps

- [Full Installation Guide](/en/guide/installation) - Detailed installation instructions
- [Configuration](/en/guide/configuration) - Plugin and service configuration
- [FAQ](/en/guide/faq/) - Having problems?
