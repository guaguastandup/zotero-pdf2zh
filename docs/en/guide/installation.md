# Installation Guide

The published **v4.1.8** package allows `pdf2zh_next>=2.9.0,<3.0.0`. The current source is **4.1.9** and pins `pdf2zh_next 2.10.2 + BabelDOC 0.7.1 + PyMuPDF 1.28.2`. Run `python manage_packages.py status` in the Server directory to see the installed versions.

This guide applies to Zotero PDF2zh **v4.1.9**. Starting with v4.1.0, the Server source, Zotero plugin, and Python translation environment are maintained separately. Normal users do not need to choose exact `pdf2zh_next`, BabelDOC, or PyMuPDF versions manually.

::: tip Before You Begin
Recommended:
- **Python 3.12**
- **Zotero 7–11**
- **uv** for new installations, or an existing conda setup
:::

::: warning Windows Conda users
Use **v4.1.1** or later. v4.1.0 looked for Conda Python at `<env>\\Scripts\\python.exe` and could treat a healthy environment as broken. The correct path is `<env>\\python.exe` at the environment root.
:::

## 1. Download the Server

Download `server.zip` from the latest GitHub Release. Do not use a static zip from the repository `main` branch:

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

## 2. Install Server Runtime Dependencies

If you use the uv launch command in step 4, skip this step. Otherwise activate your Server environment first. This installs only the dependencies required to run the Server itself, such as Flask, TOML and PDF utilities. You do **not** need to install `pdf2zh_next` or BabelDOC manually:

```shell
python -m pip install -r requirements.txt
```

## 3. Recommended: Install uv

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

If the extracted folder contains launchers, double-click `Start-Server.cmd` on Windows, `Start-Server.command` on macOS, or `Start-Server.desktop` on Linux. Keep the launcher beside `server.py`. For desktop access, create a Windows shortcut, a Finder alias, or a Linux symbolic link to the launcher. On Linux, allow launching if prompted, or run `sh ./Start-Server.command` in that folder.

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

## 5. What Happens on the First Translation?

New users do not need to run `pip install pdf2zh_next` first.

On the first real `pdf2zh_next` translation, the Server automatically:

1. chooses the environment manager (uv for a fresh setup);
2. probes PyPI, USTC, TUNA, Aliyun and optional custom indexes;
3. finds or creates the canonical environment;
4. installs the configured engine baseline (pdf2zh_next 2.10.2, BabelDOC 0.7.1 and PyMuPDF 1.28.2 on main);
5. validates dependencies and DeepSeek V4 capability.

If installation fails, retry later with `python update_packages.py`.

## 6. Existing Users Upgrading to v4.1.0 / v4.1.1

If an existing uv or conda translation environment is found, the new Server asks once whether to perform a safe refresh:

```text
Existing Python translation environment detected
Current pdf2zh_next: ...

[Y] Check and update (recommended)
[N] Keep current environment

Choose [Y/n]:
```

Press Enter to select `Y`.

The update path is:

```text
install in the current conda/uv environment
→ validation
```

Staging / backup environments are no longer created. If you choose `N`, other supported capabilities continue to work. Both enabling and disabling DeepSeek V4 thinking require a capable runtime. The Server checks before an API request and asks you to update if the controls are unsupported.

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
