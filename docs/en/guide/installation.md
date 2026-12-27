# Installation Guide

::: tip First installation
Use desktop Zotero 7–11 and a writable folder. The bundled launcher prepares uv, Python and dependencies. Follow [Quick start](./quick-start.md) to install and translate one page. The commands below are for manual setups and troubleshooting.
:::

Version 4.3.6 targets `pdf2zh_next 2.10.2 + BabelDOC 0.8.2 + PyMuPDF 1.28.2` on Python 3.12. Version **4.2.0** uses BabelDOC 0.7.1. Check the version you downloaded. Run `python manage_packages.py status` in the Server directory to inspect the actual environment. See [0.8.2 compatibility](./babeldoc-0.8.2.md).

This guide covers 4.3.6. For other versions, check the bundled configuration. Starting with v4.1.0, the Server source, Zotero plugin, and Python translation environment are maintained separately. Normal users do not need to choose exact `pdf2zh_next`, BabelDOC, or PyMuPDF versions manually.

::: warning Windows Conda users
Use **v4.1.1** or later. v4.1.0 looked for Conda Python at `<env>\\Scripts\\python.exe` and could treat a healthy environment as broken. The correct path is `<env>\\python.exe` at the environment root.
:::

By default, version 4.3.6 prepares the managed `pdf2zh_next` environment and checks its assets in the background after startup. The first translation with this engine waits for the assets. Warmup requires no PDF or translation API call. Keep the Server window open. The Server stays accessible if warmup fails.

## 1. Download the Server

Download `server.zip` from the same GitHub Release as the plugin. If the download fails, use the [4.3.6 fallback](https://raw.githubusercontent.com/guaguastandup/zotero-pdf2zh/v4.3.6/server.zip) for version 4.3.6. The Gitee mirror may lag behind GitHub. Check both versions before starting.

```text
https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/server.zip
```

After extracting, the layout should look like:

```text
zotero-pdf2zh/
└── server/
    ├── server.py
    ├── requirements.txt
    ├── update_packages.py
    ├── config/
    └── utils/
```

Enter the Server directory:

```shell
cd server
```

## 2. Runtime dependencies for manual setups

If you use the uv launch command in step 4, skip this step. Otherwise activate your Server environment first. This installs only the dependencies required to run the Server itself, such as Flask, TOML and PDF utilities. You do **not** need to install `pdf2zh_next` or BabelDOC manually:

```shell
python -m pip install -r requirements.txt
```

## 3. Install uv manually (optional)

If this machine does not already have a managed translation environment, install uv:

```shell
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows CMD or PowerShell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Verify:

```shell
uv --version
```

Existing conda users do not need to migrate to uv. The default `env_tool=auto` keeps an existing uv or conda project environment; only a fresh installation prefers uv.

## 4. Start the Server

If the extracted folder contains launchers, double-click `Start-Server-Windows.cmd` on Windows, `Start-Server-macOS.command` on macOS, or `Start-Server-Linux.desktop` on Linux. Keep the launcher beside `server.py`. For desktop access, create a Windows shortcut, a Finder alias, or a Linux symbolic link to the launcher. On Linux, allow launching if prompted, or run `sh ./Start-Server-macOS.command` in that folder.

The launcher uses an existing uv, or downloads it from Astral into the local `.launcher-tools` directory. If Astral is unreachable, it downloads the official uv program from the fallback mirror uv.agentsmirror.com without changing the shell profile or the default package index. It prepares Python 3.12 and the Server dependencies. Keep the terminal open, enter the displayed address in Zotero, and click **Check Connection**. The default is `http://127.0.0.1:8890`. A second launch recognizes an existing PDF2zh service on that port. If Zotero already uses a different port, create `launcher-port.txt` beside `server.py` and enter just that port number (for example, `8891`). Subsequent double-clicks will use that port.

The launcher first prepares the environment with the existing configuration. On failure, it automatically tries the Tsinghua, USTC, and official PyPI indexes, with no manual selection. Retries only apply to dependency preparation before startup; a Server failure does not restart the Server or change the translation API. Downloads of uv, the Python interpreter, and BabelDOC assets require separate troubleshooting.

For the published v4.1.8 archive, which predates these launchers, use the commands below.

With uv, run `uv run --python 3.12 --with-requirements requirements.txt server.py` from the extracted Server directory. If you installed the requirements into an activated Python environment in step 2, use:

```shell
python server.py
```

Default address:

```text
http://127.0.0.1:8890
```

The Server binds to `127.0.0.1` by default. Only expose it to other devices when you intentionally need remote access:

```shell
python server.py --host 0.0.0.0
```

::: warning Remote access
`--host 0.0.0.0` exposes the Server to other devices reachable on the current network. Use it only when you understand the firewall/network implications.
:::

### Optional: Start the Server from any directory on Windows

To launch the Server by typing `zotero-pdf2zh` in PowerShell or Command Prompt, create a shortcut script for the existing launcher.

1. Choose a personal scripts folder already on your user `Path`. If you don't have one, create `%USERPROFILE%\bin` and append it to your user `Path` under **Edit environment variables for your account**.
2. Create `zotero-pdf2zh.cmd` in that folder. Replace the example path below with the full path to your launcher, keeping the quotes. Save as UTF-8 without a BOM, using Windows line endings (CRLF).

```bat
@echo off
chcp 65001 >nul
"D:\My Apps\server\Start-Server-Windows.cmd"
```

Open a new terminal and run `zotero-pdf2zh`. Keep the terminal open during translation. If you move the Server, update the path in the script. To remove the shortcut, delete only the script you created.

## 5. What Happens on the First Translation?

New users do not need to run `pip install pdf2zh_next` first.

Version 4.2.0 may wait until the first translation to prepare the environment. The Server skips automatic warmup when using the standalone Windows EXE or when managed environments are disabled. For a new managed environment, the Server takes the following steps.

1. Selects the environment manager (uv for a fresh setup).
2. Finds or creates the managed environment.
3. Checks PyPI, USTC, TUNA, Aliyun and any custom index.
4. Installs the engine and dependencies specified by the Server package.
5. Validates dependencies and DeepSeek V4 thinking support. Version 4.3.4 also warms up BabelDOC assets.

If installation fails, retry later with `python update_packages.py`.

## 6. Upgrading from an older version

### Choose the steps for your current Server version

Check the version in the startup window. Finish active translations first. Settings, translations and logs stay in the original folder.

- **4.3.4 and later** — Run `Update-Server.cmd` on Windows, `Update-Server.command` on macOS or `sh ./Update-Server.command` on Linux from the current installation. Start-Server also checks for updates.
- **4.3.3** — Close the Server and reopen **Start-Server**. Enter **Y** when prompted. If asked for a folder path, close that window and use **Start-Server**. If the download fails, use the three steps below.
- **4.1.9, 4.2.x and 4.3.0–4.3.2** — These launchers only notify you. Follow the steps below once. You can skip intermediate releases.

1. **Keep the old Server running**. Download the latest `server.zip` from [Releases](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest) and extract it separately.
2. Run Update-Server or Start-Server from the **new** folder.
3. Verify the old version and folder displayed in the new window. Close the old Server window and type **Y** in the new one. If the folder is missing, check that the old Server is running locally.

Keep using your original shortcut. Update the plugin in **Zotero → Tools → Plugins** and use **Check connection** in its settings. For local Hy-MT3, select the Python version of `pdf2zh_next` and the local Hy-MT3 service.

### Recovering from an interruption

- A download or integrity check failure leaves the installed files untouched. If the new Server fails its startup check, the updater attempts to restore the backup. After a crash, reopen the original launcher first.
- Containers and noninteractive services do not wait for input. Continue using your container update process for Docker.

### Translation runtime

An interactive startup may prompt if the installed versions differ from the tested versions. Select `Y` to update dependencies or `N` to keep the current environment. Some features require newer dependencies.

Managed uv installations of pdf2zh_next prepare and validate an alternate environment before switching. Allow extra disk space and keep folders ending in `.alt`. Conda still updates in place. The updater checks the Server via `/health`. Engine and BabelDOC asset checks run at startup.

To retry later:

```shell
python update_packages.py
```

This command automatically detects an existing uv or conda environment; if no managed environment exists, it prefers uv.

## 7. conda Users

If your previous installation already uses conda, simply run:

```shell
python server.py
```

The default `auto` mode discovers and keeps the existing conda environment.

To force conda only:

```shell
python server.py --env_tool=conda
python update_packages.py --env-tool conda
```

An explicitly selected manager is strict: conda failure does not silently switch to uv, and vice versa.

On Windows, Conda Python is `<conda>\\envs\\zotero-pdf2zh-next-venv\\python.exe`. uv / venv use `Scripts\\python.exe`. v4.1.1 distinguishes these paths.

## 8. Without a Managed Virtual Environment (Advanced)

Only use this when you intentionally maintain the Python environment yourself:

```shell
python server.py --enable_venv=False
```

The Server will not update your system Python environment in this mode. Runtime capability checks such as DeepSeek V4 protection still apply.

## 9. Install the Zotero Plugin

Latest XPI:

```text
https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/zotero-pdf-2-zh.xpi
```

Steps:

1. Zotero → **Tools → Add-ons**;
2. drag the downloaded `.xpi` into the Add-ons window;
3. restart Zotero after installation;
4. open Zotero settings and select **Zotero PDF2zh**;
5. keep the Python Server URL at `http://127.0.0.1:8890` unless you intentionally changed it.

## 10. Default Server Arguments

| Parameter | Default | Description |
|---|---|---|
| `--host` | `127.0.0.1` | Localhost-only by default |
| `--port` | `8890` | Server port |
| `--enable_venv` | `True` | Enable managed translation environments |
| `--env_tool` | `auto` | Keep existing uv/conda; prefer uv for a fresh environment |
| `--check_update` | `True` | Check Server updates on startup |
| `--update_source` | `gitee` | Preferred update source; both GitHub and Gitee are tried |
| `--enable_mirror` | `True` | Enable package-download source optimization |
| `--skip_install` | `False` | Disable automatic environment creation/repair |

Examples:

```shell
# Change port
python server.py --port 9999

# Force uv
python server.py --env_tool=uv

# Force conda
python server.py --env_tool=conda

# Prefer GitHub for Server updates (Gitee is still tried if GitHub fails)
python server.py --update_source=github

# Allow LAN access (advanced)
python server.py --host 0.0.0.0
```

## 11. Windows Standalone exe (Advanced)

A Windows standalone `pdf2zh_next` executable can also be used:

```shell
python server.py --enable_winexe=True --winexe_path="<path-to-pdf2zh.exe>"
```

The standalone executable must be maintained separately. Both enabling and disabling DeepSeek V4 thinking require the executable to support the controls. An unsupported executable stops before an API call and shows an update message.

## Notes

- Keep `server.py` running while translating.
- Do not use `--no-deps` to force incompatible BabelDOC / PyMuPDF / pdf2zh_next combinations.
- Prefer the startup update prompt or `python update_packages.py` for translation-environment maintenance.
- Some malformed PDFs may still trigger upstream BabelDOC / PyMuPDF parser failures; Zotero PDF2zh does not automatically rewrite or rasterize every user PDF.

## Next Steps

- [Configuration](/en/guide/configuration)
- [Translation Options](/en/guide/translation-options)
- [Extra Parameters](/en/guide/extra-params)
- [Translation Environment Updates](/en/guide/package-update)
- [FAQ](/en/guide/faq/)

### Local port discovery

When the default port is occupied, Server tries ports 8890–8899, then an OS-assigned port recorded in `~/.zotero-pdf2zh/server-port.json`. Explicit ports are not changed. The plugin keeps a working configured address and only discovers alternatives before submission or during a connection check. Multiple matches require manual selection. Remote, HTTPS, credential-bearing and proxy-path addresses are not rewritten. If the discovery file is unreadable, pool scanning remains available; a port outside the pool must be entered manually. Running tasks are not moved between Servers.

### Windows startup and encoding diagnostics (4.2.0 fix)

`No module named 'flask'` means the Python process starting Server cannot import its dependencies; it is unrelated to API credentials. The updated `Start-Server-Windows.cmd` checks imports, prints the `Server Python` path, and isolates global Python package paths. Use the launcher from the same complete Server package and retain preparation errors and the Python path instead of installing Flask repeatedly into an unknown system environment.

When environment checks show both `UnicodeDecodeError` and `NoneType ... strip`, an older Server may have lost the original subprocess error while decoding output. Version 4.2.0 adds tolerant decoding and empty-output handling. Stop the old Server after updating, restart it, and inspect fresh task logs. This does not automatically repair an underlying dependency failure; enabling engine debug mode or disabling managed environments is unnecessary.

For first-time uv installation on Windows, the launcher uses `-ExecutionPolicy Bypass` only for the installer PowerShell process; it does not persistently change user or system policy. If policy restrictions remain, check organizational Group Policy or use another installation method from the uv documentation. Switching download mirrors cannot resolve execution-policy restrictions.
