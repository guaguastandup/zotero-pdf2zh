# 安装指南

::: tip 新用户首选
准备 **Zotero 7–11 桌面版** 和一个当前用户有写入权限的目录即可。使用发布包自带的一键启动器时，**无需提前安装 Python、uv 或任何依赖**。如需快速上手，请参阅 [3 步快速开始](./quick-start.md) 或 [让 AI Agent 帮你安装](./agent-install.md)。
:::

本页汇总完整安装方法、命令行启动（`uv` / `Conda`）、从旧版本升级、常用启动参数及进阶部署方式。

---

## 一、推荐方式：一键启动器安装（零命令）

### 1. 下载同一版本的插件与 Server

从 [GitHub Releases 最新版](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest) 同时下载：

- **Zotero 插件**：`https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/zotero-pdf-2-zh.xpi`
- **本地 Server**：`https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/server.zip`

> GitHub 下载慢时，可访问 [Gitee 镜像](https://gitee.com/guaguastandup/zotero-pdf2zh)（下载前请确认镜像版本号与插件一致）。

1. **安装插件**：在 Zotero 打开 **工具 → 插件**，直接把 `.xpi` 拖入窗口安装（无需解压），必要时重启 Zotero。
2. **解压 Server**：将 `server.zip` 完整解压到当前账号有写入权限、长期保留的目录，确认该层直接包含 `server.py` 和 `requirements.txt`：
   ```text
   zotero-pdf2zh/
   └── server/
       ├── server.py
       ├── requirements.txt
       ├── Start-Server-Windows.cmd
       ├── Start-Server-macOS.command
       └── Start-Server-Linux.desktop
   ```
   若解压后出现 `server/server/` 两层嵌套，进入内层目录即可。

### 2. 双击启动 Server

在包含 `server.py` 的目录双击对应系统的启动文件：

| 系统 | 双击启动文件 | 说明 |
| --- | --- | --- |
| **Windows** | `Start-Server-Windows.cmd` | 自动复用或本地下载 `uv`、Python 3.12 与依赖，国内自动换源 |
| **macOS** | `Start-Server-macOS.command` | Finder 双击自动在终端中准备环境并启动 |
| **Linux 桌面** | `Start-Server-Linux.desktop` | 文件管理器双击（如有提示选“允许启动”），或在终端运行 `sh ./Start-Server-macOS.command` |

- **翻译期间请保持终端窗口打开**。首次启动及首次翻译时，Server 会自动下载依赖、字体与版面模型（约 1–3 分钟），请耐心等待。
- **桌面快捷方式**：请给包内启动文件创建 Windows 快捷方式、macOS 替身或 Linux 符号链接，**不要把启动文件单独移出 `server` 目录**。
- **自定义固定端口**：在 `server.py` 同级新建 `launcher-port.txt`，只写端口号（如 `8891`），下次双击自动生效。
- **本机端口自动发现**：默认监听 `http://127.0.0.1:8890`。如果 8890 被其他软件占用，新版 Server 会自动尝试 `8890–8899`（并写入 `~/.zotero-pdf2zh/server-port.json`），插件点击「检查连接」时会自动发现。

#### 可选：在任意目录启动 Server（Windows）

想在 PowerShell 或 CMD 中直接输入 `zotero-pdf2zh` 启动服务，可以给现有启动器加一个快捷命令。

1. 选一个已在用户 `Path` 中的个人脚本目录。没有的话，创建 `%USERPROFILE%\bin`，在 Windows 的「编辑账户的环境变量」中将该目录追加到用户 `Path`。
2. 在该目录中新建 `zotero-pdf2zh.cmd`，将下方示例路径替换为实际启动器的完整路径，保留双引号。保存为 UTF-8（无 BOM），使用 Windows 换行符（CRLF）。

```bat
@echo off
chcp 65001 >nul
"D:\My Apps\server\Start-Server-Windows.cmd"
```

重新打开终端，运行 `zotero-pdf2zh`。翻译期间保持窗口打开。移动 Server 后请修改脚本中的路径。要撤销快捷命令，只需删除这个新建的脚本。

### 3. 在 Zotero 中检查连接并试译

1. 打开 Zotero **设置 → PDF2zh**，点击「Python Server IP」旁的 **检查连接**。
2. 翻译引擎保持默认 `pdf2zh_next`，`Pool Size` 保持 `0`；首次免费试译可选 `Hybrid Free`，日常使用强烈建议按 [配置说明](./configuration.md) 配置自己的付费 API。
3. 右键一篇原文 PDF → **PDF2zh → 翻译PDF**，完成后在条目下查看译文附件。

---

## 二、命令行手动启动（uv / Conda）

如需通过命令行手动启动，或已有自己的 `uv` / `Conda` 环境，可在包含 `server.py` 的目录执行下方命令。

### 方式 A：使用 `uv`（推荐）

尚未安装 `uv` 时先执行一次安装：

```shell
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows CMD / PowerShell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

在 `server` 目录启动（国内建议加上清华镜像环境变量）：

```shell
# macOS / Linux
UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple \
uv run --no-project --python 3.12 --with-requirements requirements.txt server.py --reuse-running --update-mode=prompt
```

```powershell
# Windows PowerShell（CMD 请用 set "UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple"）
$env:UV_DEFAULT_INDEX = "https://pypi.tuna.tsinghua.edu.cn/simple"
uv run --no-project --python 3.12 --with-requirements requirements.txt server.py --reuse-running --update-mode=prompt
```

> **提示**：`uv` 虚拟环境绑定安装路径，装好后请勿移动或重命名 `server` 文件夹。

### 方式 B：使用 `Conda`

已有 Conda 的老用户无需迁移到 `uv`，默认 `env_tool=auto` 会优先沿用已有环境。在 `server` 目录执行：

```shell
conda create -n zotero-pdf2zh-server python=3.12 -y
conda activate zotero-pdf2zh-server
python -m pip install -r requirements.txt
python server.py --env_tool=conda
```

下次启动只需先 `conda activate zotero-pdf2zh-server`，再运行 `python server.py --env_tool=conda`。Conda 环境独立存放于 Conda 目录，可以安全移动 `server` 文件夹。

---

<a id="从旧版本升级"></a>

## 三、从旧版本升级

<a id="根据当前-server-版本更新"></a>

### 根据当前 Server 版本更新

**更新 Zotero 插件不会自动更新本地 Server**。先在 Server 启动窗口顶部查看当前版本号，等翻译结束后再更新（原有配置、译文和日志都会保留）：

- **4.3.4 及以后**：关闭正在运行的 Server，在原文件夹双击 `Update-Server.cmd`（macOS 用 `Update-Server.command`，Linux 运行 `sh ./Update-Server.command`），或正常双击 `Start-Server` 按提示更新。
- **4.3.3**：关闭旧窗口，照常双击 `Start-Server`，提示发现新版本时输入 `Y` 并回车。
- **4.3.2 及以下（或自动更新失败）**：
  - **最稳妥做法**：关闭旧 Server，保留旧文件夹不动，下载新版 `server.zip` 完整解压到**新文件夹**并启动。
  - **原地更新做法**：保持旧 Server 窗口开着，把新版 `server.zip` 解压到临时目录，双击新版里的 `Update-Server.cmd` / `Update-Server.command`；核对它识别出的旧目录后，关闭旧 Server 窗口，再在新窗口输入 `Y` 回车。

Server 更新完后，同步把同版本的 `.xpi` 拖进 Zotero 的「工具 → 插件」，最后在插件设置里点击「检查连接」确认版本一致。

### 更新底层 Python 翻译引擎依赖

Server 启动时如果发现底层翻译环境与推荐版本不一致，会询问是否更新（直接回车选 `Y` 即可，选 `N` 可暂不更新）。之后想手动更新或排查环境，可在 `server` 目录运行：

```shell
python update_packages.py
python manage_packages.py status
```

详见 [包更新与依赖管理](./package-update.md)。

---

## 四、常用启动参数

在 `server.py` 后面直接追加参数即可（例如 `python server.py --port 9999`）：

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--host` | `127.0.0.1` | 监听地址。默认仅允许本机访问；确实需要局域网/远程访问时显式传 `0.0.0.0` 并注意防火墙 |
| `--port` | `8890` | Server 端口号 |
| `--enable_venv` | `True` | 是否启用托管翻译虚拟环境 |
| `--env_tool` | `auto` | 环境工具（`auto` 优先沿用已有环境，新环境优先 `uv`；也可显式指定 `uv` 或 `conda`） |
| `--check_update` | `True` | 启动时检查 Server 更新 |
| `--update_source` | `gitee` | 优先更新源（`gitee` / `github`，失败会自动切换另一个） |
| `--enable_mirror` | `True` | 启用 Python 包下载镜像加速 |
| `--enable_winexe` | `False` | 使用 Windows 独立 `pdf2zh.exe`（需配合 `--winexe_path`） |
| `--skip_install` | `False` | 禁止自动创建或修复翻译环境 |

::: warning 远程部署安全提示
使用 `--host 0.0.0.0` 会把服务暴露给当前网络中的其他设备，请仅在可信网络并配置好防火墙时使用。
:::

---

## 五、进阶部署方式

- **Docker 部署**：详见 [Docker 部署指南](./docker.md)
- **Homebrew / Linuxbrew（macOS / Linux）**：详见 [Homebrew 部署指南](./homebrew.md)
- **不使用托管虚拟环境（高级）**：仅适用于自行维护 Python 3.12 与 `pdf2zh_next` 依赖的用户，启动时追加 `--enable_venv=False`（Server 将不再自动升级翻译引擎依赖）。
- **Windows 独立 `pdf2zh.exe`（高级）**：从 [PDFMathTranslate-next Releases](https://github.com/PDFMathTranslate/PDFMathTranslate-next/releases) 下载 `with-assets` 的 win64 压缩包解压到 `server/` 下，运行：
  ```shell
  python server.py --enable_winexe=True --winexe_path="./pdf2zh-v2.x.x-BabelDOC-v0.x.x-win64/pdf2zh/pdf2zh.exe"
  ```
  如遇 DLL 报错请安装 [Visual C++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe)。

---

## 下一步

- 🔑 [配置说明（强烈推荐配置付费 API）](/zh/guide/configuration)
- 📄 [翻译选项与 4 种模式](/zh/guide/translation-options)
- 🛠️ [额外参数说明](/zh/guide/extra-params)
- ❓ [常见问题与排障](/zh/guide/faq/)
