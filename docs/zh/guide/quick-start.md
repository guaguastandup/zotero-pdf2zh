# 快速开始

安装与使用包含 3 个基本步骤：**配置环境 → 选择引擎与 QPS → 右键翻译**。默认选项已适用于常规使用，无需额外调整高级设置。

::: tip 使用 AI Agent 自动安装
如有能操作本机的 AI Agent，可打开 [让 Agent 帮你安装](./agent-install.md)，复制开头的提示词即可自动完成安装、配置和试译。
:::

## 第 1 步：安装插件，解压 Server

准备好 [Zotero 7–11 桌面版](https://www.zotero.org/download/)，从 [同一个官方发行版](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest) 下载以下两个文件：

1. **`zotero-pdf-2-zh.xpi`**：无需解压。打开 Zotero → **工具 → 插件**，直接把 `.xpi` 拖进插件窗口安装（必要时重启 Zotero）。
2. **`server.zip`**：完整解压到当前账号有写入权限、长期保留的目录。打开后应能直接看到 `server.py` 和 `requirements.txt`（如果出现 `server/server/` 两层嵌套，进入内层即可）。

## 第 2 步：双击启动本地 Server

在包含 `server.py` 的文件夹里，直接双击对应系统的启动文件（无需手动装 Python 或敲命令，首次会自动准备环境）：

| 系统 | 启动方式 |
| --- | --- |
| **Windows** | 双击 `Start-Server-Windows.cmd` |
| **macOS** | 双击 `Start-Server-macOS.command` |
| **Linux** | 双击 `Start-Server-Linux.desktop`（必要时允许执行），或在目录中运行 `sh ./Start-Server-macOS.command` |

::: warning 重要提示
看到终端输出监听地址（默认 `http://127.0.0.1:8890`）后，**翻译期间请保持这个终端窗口打开，不要关闭！**
想放到桌面方便以后启动，请给启动文件创建**快捷方式 / 替身**，不要把启动文件单独移出 `server` 文件夹。
:::

如果你更习惯用 `uv`、Conda、Docker 或 Homebrew 手动启动，见 [安装指南](./installation.md)。

## 第 3 步：检查连接、确认引擎与 QPS，右键试译

![Zotero 设置核心选项说明](/images/preference-annotated.png)

1. **检查连接**：打开 Zotero 的 **设置 → PDF2zh**，点击「Python Server IP」旁的 **检查连接**（默认 `http://127.0.0.1:8890`，本机端口被占时新版会自动顺延并发现）。连接失败请看 [网络排查](./faq/network.md)。
2. **选引擎与翻译服务**：
   - 翻译引擎保持默认的 **`pdf2zh_next`** 即可。
   - **首次免费试译**：在顶部「翻译服务」选 **`Hybrid Free`**（无需 API Key）。
   - **日常使用（强烈推荐）**：建议参考 [配置说明 · 配置自己的付费 API](./configuration.md#配置自己的付费-api强烈推荐) 配置 DeepSeek、硅基流动等官方 API。
3. **选 QPS**：使用免费服务或遇到限流时调低（如 `2`～`3`）；`Pool Size` 保持默认值 `0`（自动）。其他选项保持默认即可，默认会同时生成纯译文（`Mono`）与双语对照（`Dual`）。
4. **开始翻译**：在 Zotero 中找一份文字可选中的论文 PDF，右键点击论文条目或原文 PDF 附件 → **PDF2zh → 翻译PDF**。

<div align="center">
  <img src="/images/menu.png" alt="Zotero 右键菜单" width="420" />
</div>

::: tip 首次翻译等待说明
首次翻译通常需要 **1–3 分钟**，Server 会自动安装翻译引擎依赖并下载字体与版面模型，请保持窗口打开、不要重复提交。任务完成后，译文附件会自动挂在原条目下方。
:::

## 下一步（强烈推荐）

::: warning 不要长期依赖免费服务
免费服务（`Hybrid Free`、`Bilibili`、`Bing` 等）**仅适合首次体验**，普遍存在限流、波动以及**部分段落漏翻译（保留原文）**的问题。日常使用强烈推荐配置自己的付费 API（如 DeepSeek 官方，调用成本极低），稳定性与翻译质量显著更优。
:::

- 🔑 [配置自己的付费 API（两步法与服务推荐）](./configuration.md)
- 📄 [了解 4 种翻译模式与排版选项](./translation-options.md)
- 📊 [查看翻译进度、取消任务与网页监控页](./progress.md)
- ❓ [遇到报错？按阶段快速排查](./faq/by-stage.md)
