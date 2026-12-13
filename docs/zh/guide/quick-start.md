# 快速开始

准备好 [Zotero 桌面版](https://www.zotero.org/download/)，再安装配套的插件和 Server。启动器会自动准备 uv、Python 3.12 和 Server 依赖。也可以[让 AI Agent 协助安装](./agent-install.md)。

## 1. 安装插件，解压 Server

在[同一个发行版](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest)中下载 **zotero-pdf-2-zh.xpi** 和 **server.zip**。

- 打开 Zotero 的「工具 → 插件」，将 XPI 文件拖入插件窗口并确认安装。XPI 无需解压。
- 将 `server.zip` 完整解压到当前账号可写、以后会保留的位置，找到同时含有 `server.py` 和 `requirements.txt` 的目录。

## 2. 启动 Server

在解压后的目录打开对应系统的启动器，翻译期间请保持终端窗口打开。

| 系统 | 启动方式 |
| --- | --- |
| Windows | 双击 `Start-Server-Windows.cmd`。 |
| macOS | 双击 `Start-Server-macOS.command`。 |
| Linux | 打开 `Start-Server-Linux.desktop`，必要时允许执行。也可以在该目录运行 `sh ./Start-Server-macOS.command`。 |

下次想从桌面启动，可以给启动器创建快捷方式或替身。原文件留在 Server 目录中。旧包没有启动器或已经在用 Conda 时，见[安装指南](./installation.md)。

如果启动器提示已有 Server 在运行，说明这次没有新开服务。保留原窗口即可。刚换过版本或解压目录时，等任务结束后停止原服务，再从新目录启动。默认端口被其他软件占用时，启动器会尝试后续端口。

## 3. 检查连接，选择服务

打开 Zotero 的「设置 → PDF2zh」，点击「检查连接」，核对插件地址和终端里的监听地址。本机常用地址为 `http://127.0.0.1:8890`。当前版本支持本机自动寻址。如果自动发现失败，或使用远程 Server，请手动填写实际地址。

选好源语言和目标语言。首次试译可使用 **pdf2zh_next** 和 **SiliconFlow Free**（`siliconflowfree`），无需 API Key。想使用自己的账号时，先[配置并激活 API](./configuration.md)，再到翻译服务菜单选择对应服务。需要纯译文时选 **Mono**，需要双语对照时选 **Dual**，也可以同时生成两种文件。

## 4. 试译一页，打开译文

先找一份没有敏感信息、文字可选中的单页 PDF。在 Zotero 中右键原文 PDF 附件，选择「PDF2zh → 翻译PDF」。

首次使用时，BabelDOC 可能需要下载字体和模型。4.3.0 的托管模式会在启动后后台检查资源，4.2.0 可能在首次任务才开始下载。**请保持 Server 窗口打开。** 下载期间进度条可能暂时不动。

任务结束后，在原条目下打开新增的译文附件，核对语言和版式。遇到问题可按[使用阶段排查](./faq/by-stage.md)，或查看[设置字段说明](./settings-reference.md)。

4.3.0 可以在 Zotero 右下角[查看整批与单篇进度、取消当前文件](./progress.md)。关闭弹窗后翻译会继续。
