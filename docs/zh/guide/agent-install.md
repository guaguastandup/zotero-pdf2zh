# 让 Agent 帮你安装 Zotero PDF2zh

把下面这句话复制给能操作你电脑的 AI Agent：

> 请帮我在这台电脑上安装 Zotero PDF2zh。先阅读官方 Agent 安装指南 https://zotero-pdf2zh.github.io/zh/guide/agent-install.html ，然后直接操作：安装 Zotero 插件和本地 Server，启动服务并在 Zotero 中检查连接。已有的安装和设置请尽量复用。只有遇到必须由我确认的步骤时再叫我；完成后告诉我从哪里开始翻译，以及下次开机怎么启动。

## 给执行安装的 Agent

目标是在用户日常使用的 Zotero 里看到已启用的 PDF2zh 插件，并能连接本机 Server。请在运行 Zotero 的那台电脑上操作。若你的终端实际位于云端、SSH 远端或容器，先核对是否能操作用户的桌面。

### 1. 先检查现有安装

- 确认操作系统、Zotero 桌面版及版本、可用的 uv 或 Conda。如果尚未安装 Zotero，从 [Zotero 官网](https://www.zotero.org/download/) 获取对应平台的桌面版。使用用户平时打开的 Zotero 配置；如果有多个配置且无法辨认，再问用户使用哪一个。
- 打开 Zotero 的“工具 → 插件”，查看是否已有 Zotero PDF2zh。在 Zotero 设置中查看 PDF2zh 已配置的 Server 地址。本地默认端口为 8890。若已安装、已启用且“检查连接”成功，直接进行第 4 步。已有自定义地址、引擎或 API 配置时先保留。
- 对已有的本地地址请求 `GET /health`。识别 PDF2zh 的响应后可以复用服务；如果默认端口被其他程序占用，给新 Server 选择一个空闲端口，并将同一个端口填入插件设置。

### 2. 下载配套文件

打开[项目正式发布页](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest)，从同一发行版下载 `zotero-pdf-2-zh.xpi` 和 `server.zip`。装有 GitHub CLI 时也可以用下面的命令，在新建的下载目录执行：

```text
gh release download --repo guaguastandup/zotero-pdf2zh --pattern "zotero-pdf-2-zh.xpi" --pattern "server.zip"
```

GitHub 的 Server 下载失败时可用 [Gitee 备用下载](https://gitee.com/guaguastandup/zotero-pdf2zh/raw/main/server.zip)。确认压缩包能正常打开，并核对 Server 版本。XPI 保留原扩展名，可读其中的 `manifest.json` 检查版本和插件 ID `pdf2zh@guaguastandup.com`。

把 Server 解压到当前用户可写、以后仍会保留的目录，定位同时含 `server.py` 与 `requirements.txt` 的那一层。已有安装需要更换版本时，先保留旧目录及配置，避免覆盖用户的翻译结果和已有环境。

### 3. 启动本地 Server

在上一步确定的目录中运行，按已有工具选一种方式。使用默认的本机监听地址。若改了端口，在启动命令的 `server.py` 后追加 `--port=实际端口`。

**uv**：若没有可复用的环境管理器，按 [uv 官方安装说明](https://docs.astral.sh/uv/getting-started/installation/) 安装，确认 `uv --version` 可以运行。

```text
uv run --python 3.12 --with-requirements requirements.txt server.py
```

**Conda**：在可使用 Conda 的终端执行下面三行。如果同名的 Server 环境已存在且使用 Python 3.12，跳过第一行。

```text
conda create -n zotero-pdf2zh-server python=3.12 -y
conda run -n zotero-pdf2zh-server python -m pip install -r requirements.txt
conda run --no-capture-output -n zotero-pdf2zh-server python server.py --env_tool=conda
```

等待启动日志给出监听地址，保持服务在可持续运行的本机终端或进程中。用实际地址访问 `http://127.0.0.1:8890/health`，确认返回 HTTP 200、JSON 中的 `status` 为 `ok`，并记录 `version`。首次准备依赖可能较慢。下载报错时，按[安装指南](./installation.md)中对应终端的镜像示例处理具体错误。

### 4. 在 Zotero 里验收

1. 在用户正在使用的 Zotero 中打开“工具 → 插件”。若需要安装或更新，将下载的 XPI 拖入该窗口，或在齿轮菜单中选择“从文件安装插件”。完成后核实插件名称、启用状态和版本。如果只能操作终端，就把 XPI 下载到用户容易找到的位置，并告知完整路径，只请用户完成界面中剩下的点击。[Zotero 官方插件安装说明](https://www.zotero.org/support/plugins)
2. 在 Zotero 设置中选择“Zotero PDF2zh”，填入刚才验证的 Server 地址，点击“检查连接”。如果单独访问 `/health` 成功而这里失败，请先核对地址和端口。需要重启 Zotero 时，先让用户保存正在编辑的内容。
3. 原文 PDF 的右键菜单中应有“PDF2zh → 翻译PDF”。全新配置可使用默认的 `pdf2zh_next` 和免 Key 服务 `siliconflowfree`。连接检查只验证插件与 Server 之间的连通性。若用户也希望试译，使用自制的无敏感内容短 PDF，或用户明确指定的文件；翻译会将待译内容送给所选服务，已有的付费配置可能产生用量。只有实际看到结果附件才报告“试译成功”。
4. 告诉用户插件和 Server 各自的版本、连接检查结果，以及**这台机器**下次启动的最短方式。给出含实际目录的命令，或已验证能打开的快捷脚本。如果只完成了 Server 检查，请写明 Zotero 里还差哪一步。
