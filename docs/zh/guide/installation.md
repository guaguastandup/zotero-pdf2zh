# 安装指南

::: tip 第一次安装
准备好 Zotero 7–11 桌面版和一个可写文件夹。使用自带启动器时，无需预装 Python、uv 或手动安装依赖。跟着[快速开始](./quick-start.md)即可完成安装和试译。下面的命令供手动部署和排障时使用。
:::

4.3.4 适配 `pdf2zh_next 2.10.2 + BabelDOC 0.8.2 + PyMuPDF 1.28.2`，使用 Python 3.12。旧版 **4.2.0** 安装包以 BabelDOC 0.7.1 为基线；请先核对下载版本。可在 Server 目录运行 `python manage_packages.py status` 查看实际环境。[0.8.2 适配说明](./babeldoc-0.8.2.md)。

本页适用于 4.3.4。其他版本请以随包配置为准。v4.1.0 起，Server 源码、Zotero 插件和 Python 翻译环境分别维护：普通用户不需要手工决定 `pdf2zh_next`、BabelDOC、PyMuPDF 的具体版本。

已有能操作本机的 AI Agent？打开[让 Agent 帮你安装](./agent-install.md)，把页面开头那句话发给它即可。

::: warning Windows Conda 用户
请使用 **v4.1.1** 及以后的 Server。v4.1.0 会把 Conda 的 Python 错找成 `<env>\\Scripts\\python.exe`，从而把健康环境当成损坏。正确路径是环境根目录的 `<env>\\python.exe`。
:::

4.3.4 默认在启动后后台准备托管的 `pdf2zh_next` 环境并预热资源。该引擎的首次翻译会等待准备完成。预热只校验和下载资源，不读取 PDF 或调用翻译 API。请保持 Server 窗口打开。即使预热失败，Server 仍可访问。

## 1. 下载 Server

优先从 GitHub Release 下载 `server.zip`。下载失败时可使用 [4.3.4 备用下载](https://raw.githubusercontent.com/guaguastandup/zotero-pdf2zh/v4.3.4/server.zip)。Gitee 镜像可能延迟，安装前请核对插件与 Server 版本。

```text
https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/server.zip
```

下载后解压，目录结构应为：

```text
zotero-pdf2zh/
└── server/
    ├── server.py
    ├── requirements.txt
    ├── update_packages.py
    ├── config/
    └── utils/
```

进入包含 `server.py` 和 `requirements.txt` 的目录。Windows 用户可以在这个文件夹的资源管理器地址栏输入 `cmd` 或 `powershell` 后回车。如果当前终端在解压目录的上一级，运行：

```shell
cd server
```

## 2. 手动部署时安装 Server 依赖

第 4 步使用 `uv run --with-requirements` 的用户可以跳过这一步。使用 Conda 时，请先激活准备运行 Server 的环境。

这一步只安装 Flask、TOML、PDF 基础库等 **Server 运行依赖**，不会要求您手工安装 `pdf2zh_next` / BabelDOC：

```shell
python -m pip install -r requirements.txt
```

## 3. 手动安装 uv（可选）

如果电脑里还没有本项目的翻译环境，推荐安装 uv：

```shell
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows CMD 或 PowerShell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

验证：

```shell
uv --version
```

已有 conda 用户不需要迁移到 uv。默认 `env_tool=auto` 会优先沿用已经存在的 uv / conda 项目环境；只有没有旧环境时才优先新建 uv 环境。

## 4. 启动 Server

完整解压后，在包含 `server.py` 的文件夹双击对应的启动文件：

| 系统 | 启动文件 |
|---|---|
| Windows | `Start-Server-Windows.cmd`（资源管理器） |
| macOS | `Start-Server-macOS.command`（Finder） |
| Linux 桌面 | `Start-Server-Linux.desktop`（文件管理器，如有提示请选择“允许启动”） |

启动器会打开终端，按自身所在目录启动服务。首次使用优先复用已有的 uv。找不到时先从 Astral 官网下载到当前目录的 `.launcher-tools`，失败后再从国内备用镜像 uv.agentsmirror.com 下载官方 uv 程序。随后用 uv 准备 Python 3.12 和 Server 依赖。首次准备需要联网。看到监听地址后，保持窗口打开，在 Zotero 设置里填入实际地址（默认 `http://127.0.0.1:8890`）并点“检查连接”。再次启动会识别同端口正在运行的 PDF2zh。

启动器会先按现有配置准备环境；失败时自动依次尝试清华、中科大和官方 PyPI 源，无需手动切换。自动换源仅用于启动前的 Python 依赖准备，不会因 Server 运行失败而重复启动，也不改变翻译服务 API。uv 工具、Python 解释器及 BabelDOC assets 下载失败需按对应错误排查。

想放到桌面时，请给包内入口创建 Windows 快捷方式、macOS 替身或 Linux 符号链接，保留启动文件在 Server 目录中。Linux 文件管理器若不执行桌面入口，可在解压目录打开终端运行 `sh ./Start-Server-macOS.command`。如果 Zotero 已配置其他端口，在 `server.py` 旁新建 `launcher-port.txt`，只写端口号（例如 `8891`）。以后双击就会使用该端口。

旧版 v4.1.8 安装包没有这些文件时，按下列命令启动。使用 Conda 管理 Server 自身环境的用户也可沿用已有方式。

**uv 用户**在 `server` 目录运行：

```text
uv run --python 3.12 --with-requirements requirements.txt server.py
```

如需使用清华 PyPI 镜像，先在同一终端执行与系统对应的一行，再运行上面的启动命令。

| 终端 | 设置当前终端的镜像 |
|---|---|
| Windows CMD | `set "UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple"` |
| Windows PowerShell | `$env:UV_DEFAULT_INDEX = "https://pypi.tuna.tsinghua.edu.cn/simple"` |
| macOS / Linux | `export UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple` |

如果已经按照第 2 步安装 Server 依赖，在同一个 Python 环境中也可以直接运行：

```shell
python server.py
```

默认地址：

```text
http://127.0.0.1:8890
```

Server 默认只监听 `127.0.0.1`。只有确定需要让其他设备访问时，才显式使用：

```shell
python server.py --host 0.0.0.0
```

::: warning 远程访问
使用 `--host 0.0.0.0` 会把服务暴露给当前网络中的其他设备。只有在您理解网络/防火墙设置时才这样做。
:::

## 5. 新用户第一次翻译时会发生什么？

新用户不需要预先执行 `pip install pdf2zh_next`。

4.2.0 可能到首次翻译时才开始准备环境。使用 Windows 独立 EXE 或关闭托管模式时，Server 不会自动预热。默认托管模式下，新环境的准备步骤如下。

1. 选择环境管理器（无旧环境时优先 uv）。
2. 找到或创建正式环境。
3. 测试 PyPI / USTC / TUNA / 阿里云等下载源。
4. 安装随 Server 配置的引擎和依赖。
5. 验证依赖和 DeepSeek V4 思考模式支持。4.3.4 还会预热 BabelDOC 资源。

如果安装失败，可稍后运行 `python update_packages.py` 重试。

## 6. 从旧版本升级

### 根据当前 Server 版本更新

版本号在 Server 启动窗口顶部。等翻译结束后再更新，已有配置、译文和日志留在原目录。

- **4.3.4 及以后**：在平时使用的文件夹里双击 `Update-Server.cmd`（macOS 用 `Update-Server.command`，Linux 运行 `sh ./Update-Server.command`）。正常启动时也会检查更新。
- **4.3.3**：关闭旧窗口，照常双击 **Start-Server**，发现新版后输入 **Y** 并回车。若看到要求粘贴路径的提示，关闭该窗口，改用 **Start-Server**。下载失败也可以用下面的方法。
- **4.1.9、4.2.x、4.3.0～4.3.2**：旧启动器只显示通知。按下面三步升级一次即可，无需逐个安装中间版本。

1. **保留旧 Server 窗口**。从 [发布页](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest) 下载新版 `server.zip`，完整解压到另一个文件夹。
2. 双击**新版**里的 `Update-Server.cmd` 或 `Update-Server.command`。新版的 Start-Server 也能识别正在运行的旧版。
3. 核对新窗口显示的旧版本和目录。关闭旧 Server 窗口，保留新窗口，在新窗口输入 **Y** 并回车。如果没有看到原目录，先确认旧 Server 正在本机运行。

以后继续用原来的启动入口。在 **Zotero → 工具 → 插件** 中同步更新插件，打开插件设置点击「检查连接」。使用本地混元时，选择 `pdf2zh_next` 的 Python 引擎和 `Hy-MT3` 本地服务。

### 更新中断怎么办？

- 下载失败、文件校验不通过时，原安装保持不变。原地更新时，如果新版启动检查失败，程序会尝试恢复备份。断电或意外退出后，先重新打开原来的启动文件。
- Docker 和后台服务不会停下来等待输入。Docker 用户沿用容器更新方式。

### 翻译环境更新

首次启动时，如果当前引擎依赖与推荐版本不同，交互式终端可能会询问是否更新。选择 `Y` 更新依赖，选择 `N` 保留现有环境。某些新功能需要新版依赖。

使用托管 uv 的 pdf2zh_next 时，新版会在独立目录安装并验证，再切换到新环境。请预留磁盘空间，保留带 `.alt` 的文件夹。Conda 仍在原环境更新。更新器的 `/health` 检查只验证 Server，启动后还会检查实际引擎和 BabelDOC 资源。

如果以后想主动重试更新：

```shell
python update_packages.py
```

该命令会自动识别已有 uv / conda；没有已有环境时优先 uv。

## 7. conda 用户

如果您以前已经使用 conda，正常运行：

```shell
python server.py
```

即可让 `auto` 模式发现并沿用已有 conda 环境。

如果希望强制只使用 conda：

```shell
python server.py --env_tool=conda
python update_packages.py --env-tool conda
```

显式选择 conda 后，失败不会自动切换成 uv；显式选择 uv 同理。

Windows 上 Conda 的 Python 可执行文件在环境根目录：`<conda>\\envs\\zotero-pdf2zh-next-venv\\python.exe`。uv / venv 才使用 `Scripts\\python.exe`。v4.1.1 已按此区分。

## 8. 不使用托管虚拟环境（高级）

只有明确知道自己在维护哪个 Python 环境时才建议：

```shell
python server.py --enable_venv=False
```

此模式下 Server 不负责升级您的系统 Python 环境。DeepSeek V4 等功能仍会检查实际 runtime capability。

## 9. 安装 Zotero 插件

最新 XPI：

```text
https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/zotero-pdf-2-zh.xpi
```

安装步骤：

1. Zotero →「工具」→「插件」；
2. 将下载的 `.xpi` 拖入插件窗口；
3. 安装后重启 Zotero；
4. 打开 Zotero 设置，选择「Zotero PDF2zh」；
5. Python Server IP 保持 `http://127.0.0.1:8890`（除非您自己修改过地址），点击“检查连接”。
6. 保持默认引擎 `pdf2zh_next` 和免 Key 服务 `siliconflowfree`，右键一份论文的原文 PDF，选择“PDF2zh → 翻译PDF”。完成后在论文条目下查看结果附件。

## 10. 默认启动参数

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--host` | `127.0.0.1` | 默认只允许本机访问 |
| `--port` | `8890` | Server 端口 |
| `--enable_venv` | `True` | 启用托管翻译环境 |
| `--env_tool` | `auto` | 沿用已有 uv/conda；新环境优先 uv |
| `--check_update` | `True` | 启动时检查 Server 更新 |
| `--update_source` | `gitee` | 优先更新源；GitHub 与 Gitee 都会尝试 |
| `--enable_mirror` | `True` | 启用 Python 包下载源优化 |
| `--skip_install` | `False` | 是否禁止自动创建/修复翻译环境 |

常见示例：

```shell
# 更换端口
python server.py --port 9999

# 强制使用 uv
python server.py --env_tool=uv

# 强制使用 conda
python server.py --env_tool=conda

# 优先用 GitHub 检查/下载 Server 更新（失败会自动试 Gitee）
python server.py --update_source=github

# 允许局域网访问（高级）
python server.py --host 0.0.0.0
```

## 11. Windows standalone exe（高级）

Windows 用户也可以使用 `pdf2zh_next` 上游提供的 standalone exe，并通过：

```shell
python server.py --enable_winexe=True --winexe_path="<pdf2zh.exe 路径>"
```

standalone exe 的版本需要自行维护。DeepSeek V4 的开启和关闭思考都需要 exe 支持相应参数；不支持时会在 API 调用前停止并提示更新。

## 注意事项

- 翻译期间需要保持 `server.py` 运行。
- 不要手工使用 `--no-deps` 强装 BabelDOC / PyMuPDF / pdf2zh_next。
- 新版翻译环境更新请优先使用 Server 启动提示或 `python update_packages.py`。
- 个别结构异常 PDF 仍可能触发上游 BabelDOC / PyMuPDF 解析问题；本项目不会默认重写或栅格化所有用户 PDF。

## 下一步

- [配置说明](/zh/guide/configuration)
- [翻译选项](/zh/guide/translation-options)
- [额外参数](/zh/guide/extra-params)
- [翻译环境更新](/zh/guide/package-update)
- [常见问题](/zh/guide/faq/)

### 本机端口自动发现

默认端口被占用时，Server 会尝试 8890–8899；候选端口全部占用时尝试系统分配的端口，并写入当前用户目录下的 `.zotero-pdf2zh/server-port.json`。显式指定的端口不会自动更换。插件优先连接已配置地址，失败后才尝试发现文件和候选端口。发现文件无法读取时仍可扫描候选端口；若 Server 使用池外端口，则需要手动填写地址。

已配置地址可用时保持连接；发现多个 Server 时请手动选择地址，避免误连。远程地址、本机 HTTPS、带路径或凭据的地址不会自动切换。自动发现仅用于连接检查和提交任务前，不会把正在执行的任务转移到其他 Server。

### Windows 启动与编码排障（4.2.0 修复）

如果启动时出现 `No module named 'flask'`，说明实际启动 Server 的 Python 没有加载所需依赖；这与 API Key 无关。新版 `Start-Server-Windows.cmd` 会先检查依赖并显示 `Server Python` 路径，同时隔离全局 Python 包路径。请使用同一份完整 Server 包内的启动器，保存准备阶段的错误与 Python 路径，不要向不确定的系统 Python 反复安装 Flask。

如果环境检查同时出现 `UnicodeDecodeError` 和 `NoneType ... strip`，旧版可能在读取子进程输出时丢失了原始错误。4.2.0 已增加编码容错与空输出处理；更新后退出旧 Server、重新启动，再查看新的任务日志。此修复并不代表原有依赖错误已自动解决，也无需开启引擎 debug 模式或关闭虚拟环境。

Windows 首次安装 uv 时，启动器只对本次 PowerShell 子进程使用 `-ExecutionPolicy Bypass`，不永久修改用户或系统执行策略。如果仍提示执行策略限制，请检查组织组策略，或按 uv 官方文档使用其他安装方式；更换下载镜像不能解决执行策略问题。
