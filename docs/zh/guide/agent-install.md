# 让 Agent 帮你安装、配置和试译 Zotero PDF2zh

把下面这句话复制给能操作你电脑的 AI Agent：

> 请按官方指南 https://zotero-pdf2zh.github.io/zh/guide/agent-install.html 帮我配置 Zotero PDF2zh。先检查已有安装、目录和网络，试译时帮我判断卡在资源下载、API 认证还是额度，把缺的部分配好，带我选免费服务或自己的 API。请让我亲手检查连接、翻译一页并找到译文；如果要配 Key，让我自己输入。请按我的阅读习惯推荐设置。如果我用本地 Server，也帮我建一个下次能双击启动的图标，带我点一次。

## 给执行安装的 Agent

从用户这次想做的事开始。首次使用走第 1–6 步，本地部署再完成第 7 步；已经能翻译、只想换模型或调整阅读布局，直接看第 5 步；已有报错，先按文末索引定位。依赖安装、路径查找、日志排查由 Agent 处理。遇到以后还要做的操作，先替用户打开正确窗口，说清“点哪里、会看到什么”，把鼠标交给用户，等对方做完再继续。用户已经熟悉的动作可以跳过。只有终端权限时，仍可准备文件和检查后台状态，桌面步骤由用户点击并告诉你结果。请在运行 Zotero 的那台电脑上操作。若你的终端实际位于云端、SSH 远端或容器，先核对是否能操作用户的桌面。

### 1. 先检查现有安装

- 确认操作系统、Zotero 桌面版及版本、可用的 uv 或 Conda。如果尚未安装 Zotero，从 [Zotero 官网](https://www.zotero.org/download/) 获取对应平台的桌面版。使用用户平时打开的 Zotero 配置；如果有多个配置且无法辨认，再问用户使用哪一个。
- 打开 Zotero 的“工具 → 插件”，查看是否已有 Zotero PDF2zh。在 Zotero 设置中查看 PDF2zh 已配置的 Server 地址。本地默认端口为 8890。若已安装、已启用且“检查连接”成功，跳到第 4 步的引擎预检。已有自定义地址、引擎或 API 配置时先保留。
- 对已有的本地地址请求 `GET /health`。识别 PDF2zh 的响应后可以复用服务；如果默认端口被其他程序占用，给新 Server 选择一个空闲端口，并将同一个端口填入插件设置。

**首次安装先排除三个常见问题。** Agent 自己检查能看到的部分，只把需要选择或登录的步骤留给用户。

1. **安装目录和空间。** 确认压缩包已完整解压，能在同一层找到 `server.py` 和 `requirements.txt`。用平常启动 Server 的账号在该目录创建并删除一个临时文件，再检查安装盘和用户缓存所在盘的剩余空间。Windows 的 C 盘和 D 盘都可以；优先选长期保留、当前用户可写的目录。若只有桌面图标启动失败，对照图标的工作目录、带空格路径的引号和工具路径。换目录时记得更新图标。[权限问题](./faq/environment.md#权限问题)
2. **分段测网络。** 从 Zotero 所在电脑访问已配置的 Server；从实际下载文件的机器访问发行包地址，确认响应能作为 ZIP 打开。依赖安装失败时，在运行 Server 的环境里执行 `python manage_packages.py network` 检查 Python 包源。字体、模型和翻译 API 各有自己的地址，哪个阶段报错就测哪个地址。Docker 或远程部署要在对应容器或主机里复测；记录失败的域名、超时或 HTTP 状态即可。[网络 FAQ](./faq/network.md)
3. **按所选服务查账号。** 用 `pdf2zh_next + siliconflowfree` 可跳过密钥和余额检查。用自己的 Key 时，核对当前引擎的服务、已激活的配置、Base URL 和模型。请用户在服务商控制台确认该项目有可用额度、模型已开通，密钥由用户在插件内填写。模型列表能加载时，再按第 6 步用一页原文验证实际翻译。[服务配置](./configuration.md)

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

### 4. 验证插件连接并预检引擎

1. 在用户正在使用的 Zotero 中打开“工具 → 插件”。若需要安装或更新，将下载的 XPI 拖入该窗口，或在齿轮菜单中选择“从文件安装插件”。完成后核实插件名称、启用状态和版本。如果只能操作终端，就把 XPI 下载到用户容易找到的位置，并告知完整路径，只请用户完成界面中剩下的点击。[Zotero 官方插件安装说明](https://www.zotero.org/support/plugins)
2. 在 Zotero 设置中选择“Zotero PDF2zh”，填入刚才验证的 Server 地址。请用户亲手点一次“检查连接”，一起看返回的状态。告诉用户：下次点翻译没反应，可以先回这里检查。如果单独访问 `/health` 成功而这里失败，请先核对地址和端口。需要重启 Zotero 时，先让用户保存正在编辑的内容。
3. 核对插件中的源语言、目标语言、翻译引擎和该引擎下选中的服务。先记下要调整的旧值。对本机已有的完整 Server 安装，在含 `manage_packages.py` 的目录用启动 Server 的 Python 执行下列命令。先运行 `python manage_packages.py --help` 看当前安装包提供哪些检查。正式发布的 4.1.8 包提供 `status`；若帮助里另列有 `doctor`，再使用它检查依赖。示例检查 `pdf2zh_next`；按用户实际引擎替换。使用 Docker 时在运行服务的容器内检查，远程 Server 则在其主机上检查。首次启动可能显示“暂无托管环境，首次使用时将自动创建”。此时只要插件已连通，就继续第 6 步提交一页原文；从 Server 窗口观察它创建环境和安装依赖，完成后再回来看版本。

   ```text
   python manage_packages.py status --engine pdf2zh_next
   ```

   支持深度检查的版本可继续运行 `python manage_packages.py doctor --engine pdf2zh_next`。这些预检无需模型密钥。若安装包未提供某条命令，核对随包的 `--help` 和版本。依赖下载失败时再运行 `python manage_packages.py network` 检测软件包源。向用户分别说明“插件已连上 Server”“引擎检查通过”“用所选服务生成了译文”中哪些已经验证。[翻译环境与诊断](./package-update.md)

### 5. 带用户选服务、配置 API 和阅读方式

先从用户已说过的需求和现有设置判断。仍不清楚时，问一句就够：“你想先免费试一篇，还是用自己的账号长期翻译？平时更常在电脑上看双语，还是在小屏上读译文？”已有能用的账号优先复用。只想免费试用的用户可以直接去第 6 步。

| 用户想怎么用 | Agent 在 Zotero 里怎么做 |
| --- | --- |
| 先免费翻一篇 | 在「Zotero PDF2zh」设置选择引擎 `pdf2zh_next`，翻译服务选 `siliconflowfree`（SiliconFlow Free），保留默认请求速率，直接试一页。这个免 Key 服务仅供该引擎使用；遇到限流或漏译，再介绍自有 API。 |
| 用自己的 DeepSeek 账号 | 帮用户打开官方开放平台，请用户登录、创建 API Key，再在插件内填写。在编辑器选 `deepseek`，保留插件预设地址 `https://api.deepseek.com/v1`。先选账号当前可调用的 Flash 模型；普通翻译沿用默认关闭思考。模型 ID 和计费以平台当前说明为准。[创建 Key](https://platform.deepseek.com/api_keys) · [官方 API 说明](https://api-docs.deepseek.com/zh-cn/) |
| 用自己的硅基流动账号 | 帮用户打开官方 API 密钥页创建 Key。在编辑器选 `silicon`（SiliconFlow），Base URL 填 `https://api.siliconflow.cn/v1`，从账户可用的对话模型中选一个，保留完整模型 ID。翻译服务也选 `silicon`；若仍选 `siliconflowfree`，这次翻译就没有使用用户刚配的账号。[创建 Key](https://cloud.siliconflow.cn/account/ak) · [官方快速开始](https://docs.siliconflow.cn/docs/userguide/quickstart) |

**自有 API 的配置要做完两处。**

1. 打开 Zotero 设置 → Zotero PDF2zh →「LLM API 配置管理」。有对应配置就编辑，需要保留旧配置时点「新增」。Agent 填好服务和 Base URL，请用户直接在插件的 API Key 输入框粘贴密钥。聊天、命令历史、报告和截图中都不要出现 Key。遇到注册、验证码或充值，由用户在官方页面完成或选择跳过。
2. 在支持的服务上点「获取模型列表」，选择账号可用的模型。接口不提供列表时，可从服务商控制台复制模型 ID。勾选「激活此配置」并保存；同一服务原来的激活配置会被替换。带用户回到设置页顶部，请用户自己在**当前引擎**的「翻译服务」下拉框选中同名服务，这也是以后切换免费服务或自有账号的入口。再打开编辑器核对激活状态、服务和模型即可，无需回显密钥。
3. 用户已有机构网关或本地模型时，先询问服务地址和模型 ID。支持自定义服务的插件和 Server 可用自定义名称保存 OpenAI 兼容配置，再在翻译服务里选同名项。用户要求文档留在本机时，应先确认模型端点也在本机；本机 Server 仍可调用云端模型。[配置说明](./configuration.md) · [额外参数](./extra-params.md)

**按阅读习惯推荐。** 一次只推荐和当下任务有关的一两项，说明改完会得到什么。优先用同一篇短文对比，再决定要不要作为日常设置。

| 用户习惯 | 推荐设置或操作 |
| --- | --- |
| 只读译文，想少生成附件 | 选择单语译文（mono），关闭用不到的双语和派生输出；经常译完就读，可启用该输出的自动打开。 |
| 在电脑上逐句核对原文 | 用 `pdf2zh_next` 生成双语 PDF（dual），布局选 LR，原译文同页左右排列。喜欢整页切换，则选 TB，原文页和译文页交替。 |
| 用平板或小屏看双栏论文 | 在原文或已有 dual 附件上右键进入 PDF2zh。想把两栏拆开读，可试「裁剪」；想拆栏后再看原译文对照，可试「双语对照(裁剪后拼接)」。[输入和输出对照表](./translation-options.md) |
| 经常读同一领域，术语需要统一 | 用 `pdf2zh_next`，在设置中选 UTF-8 术语表 CSV，含 `source`、`target` 两列。先查 Server 的 `/health` 是否声明 `supportsGlossaryUpload`，再用含该术语的一页验证。[术语表配置](./configuration.md#自定义术语表) |
| 批量翻论文，或者常遇到限流 | 先用一个原文附件验证服务和输出，再在 Zotero 多选条目或附件执行同一操作。Next 的 QPS 控制请求速率，Pool Size 可先留 0；遇到 429 先降低 QPS 并稍后重试，记录哪些文件已成功。[翻译选项](./translation-options.md) |
| 扫描件、复杂表格或想用文译 | 扫描件先确认能否选中文字，再按 OCR 指南试一页；表格错位时按当前引擎支持的表格选项逐项对比。用户明确需要文译时再查独立指南，核对 Server 的 `engines` 是否含 `wenyi`。[功能 FAQ](./faq/plugin-features.md) · [配置说明](./configuration.md) · [文译指南](./wenyi.md) |

### 6. 用 Zotero 完成首次试译

用自制的一页无敏感文字 PDF，或用户指定的原文附件。云端翻译会向所选服务发送待译内容，自有 API 可能产生用量；用户只想做预检时，到第 4 步即可。若需要推荐付费服务，先让用户决定是否用该账号试译。

如果文献库还是空的，Agent 先准备一页含可选中文字的英文 PDF，建一个测试条目，把文件拖到条目上，确认展开条目能看到 PDF 子附件。把操作留给用户：请他在 Zotero 展开一篇论文，选中**原文 PDF 附件**，右键点「PDF2zh → 翻译PDF」。有进度但长时间未结束时，打开设置中实际 Server 地址的首页查看任务和当前阶段。完成后请用户在同一条目下找到新附件，亲手打开看一眼，核对译文语言和布局。这样下次换一篇论文，就知道从哪里开始、去哪里看结果。结束时告诉用户实际启用的引擎、服务、模型（如可选）、输出形式、验证结果，以及下次启动 Server 的实际命令或快捷方式。若只验证到连接或模型列表，就写清还差哪一步。

### 7. 给本地 Server 做一个双击启动图标

先看看用户平时从哪里启动。如果已有可用的桌面图标，就和用户一起点一次；如果每次都要敲命令，问一句“要把『启动 PDF2zh 服务』放到桌面吗？”用户同意后，由 Agent 创建并放好。远程 Server 由其他人维护时，可以为用户建一个“查看 PDF2zh 服务状态”的网页快捷方式，并说明谁负责启动。

**用这台电脑上已经跑通的方式制作。** 把启动脚本放在固定的 Server 安装目录，写入实际工作目录、工具的绝对路径、已验证的启动参数和端口。路径含空格时正确加引号。沿用用户的 uv、Conda 或 Docker Compose 部署。若 Homebrew 等已经在后台管理服务，沿用已有服务入口。启动图标不需要保存模型 API Key。

| 系统 | Agent 交付给用户的入口 |
| --- | --- |
| Windows | 在固定目录创建启动用的 `.cmd`，用 `cd /d` 切到 Server 目录；在该用户实际的桌面文件夹创建指向它的 `.lnk` 快捷方式。启动失败时保留窗口，让用户能看到报错。 |
| macOS | 创建带 shebang 和执行权限的 `.command` 启动文件，在 Finder 中为它制作桌面替身。用 Finder 双击验证，除了启动命令使用绝对路径，还要让脚本的 `PATH` 包含 uv 或 Conda 的实际目录：Server 首次创建引擎环境时也要调用它。 |
| Linux 桌面 | 创建可执行的启动脚本，在用户的应用菜单或实际桌面放置 `.desktop` 启动器。用 `Exec` 指向脚本；需要显示启动日志时设置 `Terminal=true`。若桌面要求“允许启动”，说明原因并带用户点一次。 |

**验收要从图标开始。** 启动脚本先请求配置地址的 `/health`。若返回 PDF2zh 的健康响应，提示“服务已运行，可以打开 Zotero”，直接结束；若端口被其他程序占用，显示地址和冲突原因。首次验证时，若服务正处理任务，等任务结束；若是本次安装临时启动的空闲服务，可正常停止它，再请用户双击图标。等服务就绪后，让用户在 Zotero 点“检查连接”。再点一次图标，确认会复用已运行的服务。若只能验证复用，请如实说明“从停止状态启动”尚待验证。

最后按这台机器的实际情况留一句话，例如：“下次开机，双击桌面的『启动 PDF2zh 服务』，等窗口显示服务地址，再去 Zotero 右键原文 PDF。翻译期间保持这个窗口打开。”如果是后台服务，则告诉用户可以关闭哪个窗口，以及到哪里看运行状态。

### 遇到问题，按失败的位置查

先记下操作系统、Zotero / 插件 / Server 版本、引擎和服务，以及**第一条具体报错**。菜单与文档不一致时，先核对当前安装版本及其发布说明。改变一个相关设置后，用同一个样本复测。

| 现象 | 先查什么 | 接着读哪里 |
| --- | --- | --- |
| Zotero 中没有插件或右键菜单 | 看「工具 → 插件」的启用状态；选一个已下载到本机的原文 PDF 附件重试。 | [安装指南](./installation.md) · [分阶段 FAQ](./faq/by-stage.md) |
| 插件「检查连接」失败 | 从 Zotero 所在电脑访问设置里同一地址的 `/health`，对照启动日志中的监听地址、端口和 Docker 端口映射。 | [网络 FAQ](./faq/network.md) · [Docker 指南](./docker.md) |
| Server 在线，任务却停在依赖下载或引擎启动 | 按第 4 步查看 `status`；支持 `doctor` 的版本再做依赖检查，分清 Server 自身的 Python 和实际翻译环境；下载失败再查包源。 | [环境维护](./package-update.md) · [虚拟环境 FAQ](./faq/virtual-env.md) |
| 首次翻译或预热停在 10/100，日志显示正在下载字体、模型或 BabelDOC assets | 看最新日志的文件名、下载字节或缓存文件大小是否还在增长。有进展就保留当前任务并等候；只凭进度条上的数字无法判断卡死。 | [首次翻译卡住](./faq/network.md#第一次翻译时进度条一直卡在某一处) |
| 出现 `assets download failed`、下载反复中断或校验失败 | 在实际运行引擎的环境中测试日志里的资源地址，核对缓存目录可写、所在盘空间充足。网络恢复后用同一环境内的 `babeldoc --warmup` 补齐资源，再试原来的一页。持续下不动时，Windows 可按 FAQ 选与当前引擎和 BabelDOC 匹配的上游 `with-assets` 包；用同一账号并确认缓存可复用。保留已下载的资源。 | [资源下载与离线办法](./faq/network.md) |
| Server 重启后进度停住，或仅部分设置失效 | 先查任务记录、结果目录及本次服务选项，再决定是否需要重试。 | [当前源码版已知问题](./faq/plugin-features.md#known-issues) |
| 获取模型或试译时，模型服务域名解析失败、连接超时或 TLS 报错 | 从报错的那一端检查 Base URL、域名、代理和证书。Zotero 编辑器获取模型列表和 Server 调用翻译 API 可能经过不同的网络；用出错的一端复测。 | [网络 FAQ](./faq/network.md) |
| API 返回 401、无效密钥，或 403、模型无权限 | 看服务商返回的错误正文。认证失败时，请用户在当前账号的官方控制台确认 Key 有效，并在正确的激活配置中重填；权限错误或模型不存在时，核对账号、模型完整 ID 和访问权限。 | [翻译服务 FAQ](./faq/translation-service.md) |
| API 明确提示余额不足、额度耗尽或欠费 | 让用户核对对应 API 账号或项目的余额、赠送额度有效期和用量限制。暂停批量重试。由用户选择充值、调整额度，或切到 `pdf2zh_next + siliconflowfree`；再用同一页验证。 | [服务选择与配置](./configuration.md) |
| 报 429，或免费服务偶尔漏译 | 先看返回正文。若是频率限制，按服务商给出的等待时间重试，降低 Next 的 QPS；若明确是额度耗尽，按上一行处理。若短文已译完但正文有漏译，用同一页对比用户选定的其他服务。 | [翻译服务 FAQ](./faq/translation-service.md) |
| 显示完成但找不到译文、布局不对、裁剪操作被拒 | 核对任务结果、勾选的输出、原条目下附件和实际输入类型。改语言或模型后重译要回到原文 PDF。 | [翻译选项](./translation-options.md) · [插件功能 FAQ](./faq/plugin-features.md) |

仍不能定位时，用错误关键词在[项目 Issues](https://github.com/guaguastandup/zotero-pdf2zh/issues)查同版本报告。为用户整理最短复现步骤、期望与实际结果、已经验证的环节，以及对应时段的脱敏日志。由用户决定是否提交。[反馈所需信息](./faq/asking-questions.md)
