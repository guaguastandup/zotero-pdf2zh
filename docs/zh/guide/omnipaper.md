# OmniPaper 使用说明

请使用 4.4.0 或更高版本的插件和本机 Server。[安装与更新](./installation.md)

OmniPaper 从 arXiv 获取 LaTeX 源码，按作者模板重新排版。只有 PDF 或扫描件时，请用 pdf2zh_next。其他引擎无需安装 TeX。

从插件 4.4.1 起，在 **pdf2zh_next** 设置中可勾选「arXiv 论文有 LaTeX 源码时优先使用 OmniPaper」。默认关闭。开启后逐篇判断，找不到可用源码或当前翻译服务不兼容时，仍用 pdf2zh_next。自动切换只使用当前服务，沿用 OmniPaper 的字体和双语设置。已提交的任务若失败，请在任务面板处理，插件不会自动再翻译一遍。

## 在 Zotero 中使用

1. 按原方式启动本机 Server。OmniPaper 仅在监听 `127.0.0.1` 且未开启调试时可用。
2. 在 PDF2zh 设置或按下 **`Alt+P`**（Windows / Linux）/ **`Option+P`**（macOS）打开「快速翻译配置」弹窗（支持在 Zotero 主界面、内置 PDF 阅读器标签页及独立阅读器窗口一键呼出，并支持录制自定义快捷键），将翻译引擎切换为 OmniPaper，选择翻译服务：
   - 免费服务可直接选择 Hybrid Free、哔哩哔哩或 Bing。不会自动使用付费 Key。另支持 DeepL、腾讯翻译、Azure、Azure OpenAI、AnythingLLM、Dify 和本机 Claude Code（需安装并登录）。请同时更新插件和 Server。
   - 选择「跟随 pdf2zh_next」时，使用该引擎当前选定的兼容服务。使用 DeepSeek 等服务时，模型以「LLM API 配置」中该服务已激活的配置为准。
   - 在 PDF2zh 设置中配置的 **CSV 术语表（Glossary）** 会自动按目标语言（`tgt_lng`）过滤，并仅在段落命中词条时注入系统提示词（在线兼容接口与本地混元 `Hy-MT3` 均生效）。
   - 在线模型会收到待译文本，可能产生费用。只想在本地离线翻译时，请明确选择「腾讯混元 Hy-MT3（本地）」，首次使用约需下载 2 GB 模型。
3. 右键论文条目或 PDF 附件，选择「用 OmniPaper 翻译 arXiv 论文」（或在快捷配置弹窗中点「保存并立即翻译」）。无法识别时可输入编号或链接。若存在多个主文件，请选择正文对应的文件（首项 `★` 为自动推荐入口）。
4. 译文会挂在原论文下。工作台显示「已导入 Zotero」后，可点击「在 Zotero 中查看」定位附件。若译文已生成但附件缺失，右键原论文，选择 **PDF2zh → 重新导入 OmniPaper 译文**，只补缺失文件，不会重新翻译。

打开 Server 终端显示的 `/paper` 工作台，可以快速切换模型预设、查看原文和译文、下载双语 Markdown 或 LaTeX 工程，也可以上传本地源码试译。

未识别到 arXiv 编号时，有本地附件的条目可保留输入框里的 PDF 并确定，改用 pdf2zh_next。批量选择时统一询问一次，不会修改默认引擎。

## 输出与缓存（插件和 Server 均需 4.4.3 或更高版本）

在 Zotero 的「默认生成文件」中，可同时选择 Mono、Dual、单栏、拼接和段落对照。所有文件共用同一份译文，分别设置是否自动打开。

Dual 可选左右对照或按页交替，也可让译文在前。页数不同时，4.4.4 会尝试根据共有插图调整配对位置。重新排版后内容可能错页。需要逐段阅读时，请选「段落双语对照」。

从 4.4.4 起，OmniPaper 共用源语言、并发、跳过参考文献和翻译表格文字设置。自定义 LaTeX 环境可能无法识别。

在「请求与缓存」中可设置超时、重试和限速，或查看、清除指定任务的段落缓存。清除缓存会保留已导出的文件。

## 排版环境

已有本地 TeX 的用户可以直接翻译。缺少环境时，在 Zotero 任务面板点击「安装 TinyTeX 并继续翻译」，或在 `/paper` 工作台安装后继续。首次下载约 150–270 MB，建议预留 2 GB 空间。安装仅对当前用户生效，无需 Docker，不改系统 PATH。Linux 还需安装 bubblewrap。下载中断后可直接重试，Server 会保留已下载的部分并尝试换源续传，校验通过后才启用。

勾选「段落双语对照」后，正文先排原文、再排译文。标题和图注只排一次，图片不重复。

4.4.2 支持从英语译为简体中文、繁体中文、日语、韩语、法语、德语、西班牙语、意大利语、葡萄牙语（含巴西葡萄牙语）、荷兰语和瑞典语，也可选择英语。具体语种取决于翻译服务。

「中文字体」默认使用宋体，也可选黑体或霞鹜文楷。日语自动使用 Zen Old Mincho，韩语使用 Noto Serif KR。自带字体采用 [SIL OFL 1.1](https://openfontlicense.org/ofl-faq/)，可商用并嵌入 PDF。导出 LaTeX 工程时请保留字体许可。已指定字体的论文模板可能沿用原字体，其授权需另行核实。

TinyTeX 优先从 GitHub 官方下载，失败后可通过 gh-proxy.com 获取同一公开安装包。设置 `OMNI_TEX_OFFICIAL_ONLY=1` 可关闭这一第三方中转。宏包优先使用清华、中科大 CTAN 镜像。下载请求不包含论文、译文或模型密钥。

整篇翻译会先试排原稿。缺少宏包时，Server 根据编译器报告的文件名查找随附的 TeX Live 索引，下载并校验对应宏包，再继续试排。间接依赖也按需补齐。已安装的文件保存在 `server/.cache/omni-texmf`，后续论文可以复用。设置 `OMNI_TEX_AUTO=0` 可关闭自动补包。

优先使用本地 XeLaTeX；当原稿因强绑定 pdfTeX 底层原语或图形驱动在 XeLaTeX 下试排失败时，会在具备文件系统沙箱隔离的环境（macOS `sandbox-exec`、Linux / WSL `bubblewrap` 或本地 Docker，且源码不含 `\directlua` 等原始脚本调用）下自动降级至 `LuaLaTeX + luatex85 + luatexja-fontspec` 重试。在编译环境不具备隔离条件时，OmniPaper 不会直接在宿主机执行下载的论文工程。

| 系统 | 本地方案 |
| --- | --- |
| macOS | 直接复用 BasicTeX、TinyTeX 或 MacTeX（使用 `sandbox-exec` 隔离网络与宿主机私有路径）。可运行 `Prepare-Omni-Paper-macOS.command`。EPS 插图在隔离沙箱内通过 Ghostscript 预转换为 PDF 并缓存。 |
| Linux | 直接复用本地 TeX Live / TinyTeX、xeCJK 和 `bubblewrap`（`--unshare-all` 无网络隔离，需允许非特权用户命名空间；Ubuntu 24.04+ 若受 AppArmor 限制会有明确提示）。Debian / Ubuntu / Fedora / Arch 可运行 `Prepare-Omni-Paper-Linux.sh` 检查或安装依赖。 |
| Windows | 优先直接复用本机已安装的 Windows 原生 TeX Live、TinyTeX 或 MiKTeX：通过 64 位 Win32 Job Object 内存/进程数硬限制、无窗口清洁环境变量、`openin_any=p` / `openout_any=p`、禁用 `write18` 与 MiKTeX 运行期自安装器进行多层隔离；自动维护隔离的持久化字体与配置缓存（`server/.cache/omni-win-profile`，避免每次编译重复扫描 `C:\Windows\Fonts` 耗时 30–90 秒），支持非 ASCII 路径 8.3 短路径兼容、按需拉取校验过的 CTAN 宏包与 Ghostscript EPS 预转换。若未安装原生 TeX，自动回退至已有的 WSL `bubblewrap` 环境，最后才回退至可选的本机 Docker 镜像。可运行 `Prepare-Omni-Paper-Windows.cmd` 一键自检并预热字体缓存。 |

Docker 可选。本地工具不可用时可使用已准备的本机镜像。Linux 和 Windows 脚本在用户确认后才会构建镜像。安装 TeX 或构建镜像可能需要数 GB 空间。

## 失败后继续

- 原稿试排失败时，本次不会发出模型请求。宏包下载中断可点「继续」。每轮最多补齐 32 个文件对应的宏包。镜像版本变更导致校验失败时不会安装。若作者自定义的模板或图片没有随源码提交，请补全工程后重新上传，或改用 pdf2zh_next 翻译 PDF。
- 试译 3 或 9 段只生成文字预览，不能代替整篇试排。
- 若 `natbib` 明确报告参考文献与作者年份引用格式不兼容，OmniPaper 会在排版副本中尝试数字引用，原始工程保持不变。
- 翻译中断后，可在 Zotero 中再次翻译同一篇论文，确认继续原任务。请保留原服务与模型设置。未收到回复的请求可能已经计费，重新提交前请核对。
- 如果译文排版失败（`compile_failed`），已完成译文、双语 Markdown 和 LaTeX 工程均已保存在本机并可直接下载。修复本地 TeX 环境后，在 Zotero 任务面板点「仅重试排版」，成功后自动挂回附件。也可在 `/paper` 点击「重试 PDF 排版」，**仅重新编译 PDF，不会再次请求模型或消耗 Token，也无需重新输入 API Key**。
- 原稿、分段缓存、译文和任务记录保存在本机。请勿公开上传 `server/.omni-data` 或私人论文工程。

## 开发验证

在仓库根目录使用 Server 的 Python 环境运行 `python tools/check_omni_tex.py`，用中英双栏样稿检查本地排版。也可追加本地源码包路径，多个主文件时用 `--main main.tex` 指定。该检查不调用模型，只有显式添加 `--allow-docker` 才允许使用本机 Docker 后备。

## Quick guide

Use matching versions of the plugin and local Server (4.4.0 or later) on `127.0.0.1` without debug mode. Press **`Alt+P`** (Windows/Linux) or **`Option+P`** (macOS) in the Zotero library or PDF Reader to open the Quick Translation Config dialog, select a compatible OpenAI-style preset (OpenAI, DeepSeek, Gemini `/v1beta/openai`, SiliconFlow, Zhipu, Aliyun DashScope, ModelScope, Grok, Groq, OpenRouter, OpenCode Go, or keyless local Ollama / Xinference) or explicitly opt into local `Hy-MT3`, and automatically reuse any configured PDF2zh CSV glossary. Right-click an arXiv item in Zotero or open `/paper` for local sources, provider presets, progress, and downloads. Full jobs preflight the original project before sending any model requests. Completed passages are saved; if final typesetting fails (`compile_failed`), download the exported Markdown/ZIP or retry PDF compilation alone with zero model requests and no API key required.

When TeX is missing, install TinyTeX from the task panel (150–270 MB download, 2 GB free space). Interrupted downloads can resume across mirrors. Set `OMNI_TEX_OFFICIAL_ONLY=1` to disable the gh-proxy.com fallback for public TinyTeX archives. Recompile failed output in Zotero to attach the PDF without another model call.

In Zotero, select OmniPaper and choose Serif (default), Sans or LXGW WenKai for Chinese. Keep the font licenses with exported projects. Templates with their own CJK setup may retain their own fonts and licensing terms.

With version 4.4.3 or later of both the plugin and Server, select multiple PDF outputs in Zotero. Dual pairs the recompiled original and the translation by page number. Choose parallel paragraphs for closer alignment. Configure the model in LLM API settings and manage requests and cache in the plugin.

macOS uses BasicTeX, TinyTeX, or MacTeX (`sandbox-exec`) and automatically fetches missing checksum-pinned CTAN packages into `server/.cache/omni-texmf`. Linux uses local TeX Live / TinyTeX with `bubblewrap` (`--unshare-all`). Windows prioritizes native local TeX Live, TinyTeX, or MiKTeX inside a 64-bit Win32 Job Object sandbox with an isolated persistent font/config cache (`server/.cache/omni-win-profile`, avoiding repeated `C:\Windows\Fonts` scans), 8.3 short-path normalization, Ghostscript EPS caching, and checksum-verified CTAN package fetching, falling back to WSL `bubblewrap` and optional local Docker. When a pdfTeX-specific template fails under XeLaTeX, filesystem-sandboxed environments automatically retry with `LuaLaTeX + luatex85` (rejecting raw `\directlua`). Keep `.omni-data` private.
