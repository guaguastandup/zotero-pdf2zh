# 让 AI Agent 帮你安装、更新或排查 Zotero PDF2zh

> **给用户的说明**：将下方提示词复制发送给能操作本机的 AI Agent。**优先推荐使用免费开源、人人可直接下载安装的 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)**（[官方下载页](https://github.com/deepseek-ai/deepseek-harness/releases)）；如果电脑上已有 Claude Code、Codex、Cursor、Antigravity 等工具，也可直接发送。
> **给 AI Agent 的说明**：本页是**单页自包含操作手册**，已完整收录所有官方下载地址、启动/更新命令、API 服务参数与常见报错的排查方法。请直接按本页执行，**无需爬取或查阅其他文档页**。

```text
请先完整阅读这份面向 Agent 的自包含操作手册（已包含全部下载链接、启动命令、服务配置和排错步骤，无需查阅其他页面）：
https://zotero-pdf2zh.github.io/zh/guide/agent-install.html
（若文档站访问不便，直接读取 GitHub 原文：https://raw.githubusercontent.com/guaguastandup/zotero-pdf2zh/main/docs/zh/guide/agent-install.md）

请严格按手册帮我安装、更新或排查 Zotero PDF2zh：
1. 先检查本机已有安装，保留我原有的配置和译文，确保插件与 Server 来自同一官方版本。
2. 本机优先使用发布包自带的 Start-Server 启动器，核实监听地址并在 Zotero 中验证连接。
3. 带我选好翻译服务：日常使用请优先帮我配置自己的付费 API（Key 由我自己在 Zotero 中填写，不要发在聊天里）；若我只想先快速试译，选 pdf2zh_next + Hybrid Free。
4. 让我亲手用一页不含敏感信息的 PDF 试译，确认能在 Zotero 里正常打开译文，并帮我做好下次双击启动的桌面快捷方式。
```

---

## 用户指定 OmniPaper 时

确认插件和本机 Server 均为 4.4.0 或更高版本，使用 `127.0.0.1` 且关闭调试模式。请先核对 arXiv 编号及 LaTeX 源码是否可用。普通 PDF 使用 pdf2zh_next，无需安装 TeX。

优先复用本机 TeX。缺少环境时通过任务面板安装 TinyTeX，Linux 另需 bubblewrap。不要预先安装 Docker。在线翻译前确认用户选择的服务及费用。若译文已保存，修复排版环境后仅重试排版，避免重复计费。

## 1. Agent 必须遵守的硬性规则

1. **绝不触碰密钥**：不要让用户把 API Key 发在聊天里；不要在命令历史、日志、报告或截图中回显密钥。凡涉及登录、充值、填写 API Key 的步骤，全部交由用户在浏览器或 Zotero 界面自行输入。
2. **绝不改源码、不开 Debug**：只使用官方发布包和文档支持的参数。不要修改 `server.py`、启动脚本或 `pdf2zh_next` / `BabelDOC` 源码；安装和常规排障全程不要开启 `debug` 模式（否则会生成带彩框的 `.debug.` PDF）。
3. **保护已有数据**：检查现有安装时，保留用户原有的配置、译文和可用环境，绝不粗暴删除旧目录。
4. **插件与 Server 同版本**：更新插件不会自动更新 Server，务必确保两者来自同一个官方 Release。
5. **以真实译文验收**：不要在“检查连接成功”就宣告结束，必须带用户亲手发起一页 PDF 翻译，并在原 Zotero 条目下打开新增译文附件确认正常。

---

## 2. 核心事实速查（无需跳转其他页面）

| 项目 | 准确值 / 规则 |
| --- | --- |
| **适用 Zotero** | Zotero 7–11 桌面版（插件 ID：`pdf2zh@guaguastandup.com`） |
| **最新插件 (.xpi)** | `https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/zotero-pdf-2-zh.xpi`（无需解压） |
| **最新 Server (.zip)** | `https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/server.zip` |
| **CLI 同步下载** | `gh release download --repo guaguastandup/zotero-pdf2zh --pattern "zotero-pdf-2-zh.xpi" --pattern "server.zip"` |
| **国内备用镜像** | `https://gitee.com/guaguastandup/zotero-pdf2zh`（注意核对 Gitee 版本号是否与 GitHub 最新 Release 一致） |
| **目录校验标准** | 解压后定位同时包含 `server.py` 和 `requirements.txt` 的那一层（如出现 `server/server/` 则进入内层） |
| **官方一键启动器** | Windows：`Start-Server-Windows.cmd` ｜ macOS：`Start-Server-macOS.command` ｜ Linux：`Start-Server-Linux.desktop`（或 `sh ./Start-Server-macOS.command`） |
| **官方原地更新脚本** | `>= 4.3.4`：Windows `Update-Server.cmd` / macOS `Update-Server.command`；`4.3.3`：关闭旧窗口重开 `Start-Server` 输入 `Y` |
| **默认监听与端口发现** | 默认 `http://127.0.0.1:8890`；若 8890 被占用会自动顺延 `8890–8899`（或系统端口）并写入 `~/.zotero-pdf2zh/server-port.json`；自定义固定端口可在 `server.py` 同级新建 `launcher-port.txt`（仅写端口号） |
| **健康检查接口** | `GET http://127.0.0.1:<port>/health` → 返回 HTTP 200 且 JSON 中 `status == "ok"`，同时含 `version` |
| **任务日志位置** | 网页监控页 `http://127.0.0.1:<port>` 的「翻译任务 → 复制本次日志」，或磁盘文件 `server/logs/server.log` |
| **默认/推荐翻译配置** | 引擎：`pdf2zh_next`；`Pool Size = 0`（自动）；`禁用自动术语提取 = 勾选`；`自动 OCR 兼容 = 勾选`；`无水印 = 勾选` |
| **服务推荐策略** | **日常强烈推荐付费 API**（如 DeepSeek、硅基流动、智谱、阿里云等）；免费服务（`Hybrid Free` 等）仅用于首次快速试译，且必须告知用户免费服务易限流、可能出现段落漏译 |

---

## 3. 标准执行流程（Step 0 → Step 5）

> 排障或升级场景下，从 Step 0 定位“第一个未通过的环节”介入即可，已验证正常的步骤直接跳过。

### Step 0：盘点本机现有环境

1. 确认操作系统、架构（Windows x64 / macOS Apple Silicon 或 Intel / Linux）以及 Zotero 桌面版是否已安装。
2. 检查是否已有运行中的 Server 或已解压的 `server/` 目录：
   - 请求 `curl -s http://127.0.0.1:8890/health`（或检查 `~/.zotero-pdf2zh/server-port.json` 中记录的端口）。
   - 若需要确认端口由哪个进程监听：
     - macOS / Linux：`lsof -iTCP:8890 -sTCP:LISTEN -n -P`
     - Windows PowerShell：`Get-NetTCPConnection -LocalPort 8890 -State Listen | Select-Object LocalPort,OwningProcess; Get-Process -Id <PID>`
3. 判断属于哪种场景：
   - **全新安装** → 执行 Step 1A → Step 5。
   - **升级已有版本** → 执行 Step 1B → Step 5。
   - **排障** → 核实监听进程与版本后，直接对照 [第 4 节自包含排障表](#troubleshooting) 定位第一条真实报错。

### Step 1A：全新下载并安装

1. 选择一个**当前用户有写入权限、长期保留**的目录（如 `~/zotero-pdf2zh` 或 `D:\zotero-pdf2zh`，避免临时目录和系统受保护目录），确认该盘及用户缓存盘有至少 **3 GB** 剩余空间（若要用本地混元模型，需预留至少 **5 GB**）。
2. 从同一 Release 下载 `zotero-pdf-2-zh.xpi` 和 `server.zip`（见第 2 节链接或 `gh release download`）。
3. 完整解压 `server.zip`，确认内层目录同时存在 `server.py` 与 `requirements.txt`。
4. 安装插件：把 `zotero-pdf-2-zh.xpi` 放到用户易找到的位置（或直接指导用户），在 Zotero 打开 **工具 → 插件**，拖入 `.xpi`（或点击齿轮 →「从文件安装插件」），核实已启用且版本号与 Server 一致（必要时重启 Zotero）。

### Step 1B：从旧版本安全升级

先查看旧 Server 启动窗口顶部（或 `/health` 返回的 `version`）：

- **当前 Server ≥ 4.3.4**：等正在进行的翻译结束，关闭旧 Server，直接在原目录运行 `Update-Server.cmd`（Windows）或 `Update-Server.command`（macOS / Linux 用 `sh ./Update-Server.command`），按提示确认更新。
- **当前 Server = 4.3.3**：关闭旧 Server，照常双击 `Start-Server`，提示发现新版本时输入 `Y` 回车。
- **当前 Server ≤ 4.3.2（或自动更新失败）**：
  - 方案 1（最稳妥）：关闭旧 Server，保留旧文件夹不动（配置与译文都在里面），将新版 `server.zip` 解压到**新文件夹**启动。
  - 方案 2（原地升级）：保持旧 Server 窗口开着，把新版 `server.zip` 解压到临时文件夹，运行新版里的 `Update-Server.cmd` / `Update-Server.command`，核对它识别出的旧目录后，关闭旧 Server 窗口，再在新窗口输入 `Y` 回车。
- 最后务必在 Zotero 中同步安装同版本的 `zotero-pdf-2-zh.xpi`。

### Step 2：启动 Server 并验证健康状态

**优先使用发布包自带的一键启动器（不要自己另写启动脚本）：**

- Windows：在解压目录双击 `Start-Server-Windows.cmd`
- macOS：在解压目录双击 `Start-Server-macOS.command`（若终端报权限问题，先执行 `chmod +x Start-Server-macOS.command Start-Server.command`）
- Linux：打开 `Start-Server-Linux.desktop`（允许执行），或在解压目录运行 `sh ./Start-Server-macOS.command`

启动器会自动复用或下载本地 `uv` 到 `.launcher-tools`、准备 Python 3.12 与 Server 依赖，并在依赖失败时自动依次回退清华 / 中科大 / 官方 PyPI 源。

**仅当用户已有 Conda 环境或必须命令行启动时，使用下方备用命令：**

- **uv 手动启动**：
  ```sh
  # macOS / Linux
  UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple \
  uv run --no-project --python 3.12 --with-requirements requirements.txt server.py --reuse-running --update-mode=prompt
  ```
  ```powershell
  # Windows PowerShell（CMD 用 set "UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple"）
  $env:UV_DEFAULT_INDEX = "https://pypi.tuna.tsinghua.edu.cn/simple"
  uv run --no-project --python 3.12 --with-requirements requirements.txt server.py --reuse-running --update-mode=prompt
  ```
- **Conda 手动启动**：
  ```sh
  conda create -n zotero-pdf2zh-server python=3.12 -y
  conda activate zotero-pdf2zh-server
  python -m pip install -r requirements.txt
  python server.py --env_tool=conda
  ```

**验证 Server 就绪**：
1. 看到启动日志输出监听地址（默认 `http://127.0.0.1:8890`）后，保持窗口打开。
2. 请求 `GET <实际地址>/health`，确认 HTTP 200、`status: "ok"` 且 `version` 符合预期。
3. 如需进一步核对底层翻译环境（排障时使用），在含 `manage_packages.py` 的目录用启动 Server 的 Python 执行：
   ```sh
   python manage_packages.py status --engine pdf2zh_next
   python manage_packages.py doctor --engine pdf2zh_next
   ```

### Step 3：配置 Zotero 连接、选择服务与 QPS

1. **检查连接**：请用户打开 Zotero 的 **设置 → PDF2zh**，核对「Python Server IP」与实际监听地址一致，点击 **检查连接** 确认成功。
2. **确认引擎与默认选项**：引擎保持 `pdf2zh_next`；`Pool Size` 保持 `0`；`禁用自动术语提取`、`自动开启 OCR 临时方案`、`无水印输出` 等默认值已合理，保持默认即可。
3. **协助用户选择翻译服务**（向用户确认：希望直接配置自有付费 API 用于长期翻译，还是先使用免费服务试译一页）：

| 用户选择 | 具体配置参数（Agent 核对，Key 由用户在 Zotero 填写） |
| --- | --- |
| **DeepSeek 官方（强烈推荐）** | 服务：`deepseek` ｜ Base URL：`https://api.deepseek.com/v1` ｜ 推荐模型：`deepseek-flash`（保持关闭思考）｜ 创建 Key：`https://platform.deepseek.com/api_keys` ｜ 提示：除工作日 9:00–12:00 / 14:00–18:00 外（含周末及法定节假日全天）空闲时段半价 |
| **硅基流动 SiliconFlow（推荐）** | 服务：`silicon`（**勿选 `siliconflowfree`**）｜ Base URL：`https://api.siliconflow.cn/v1` ｜ 模型：从 `https://cloud.siliconflow.cn/open/models?types=chat` 复制（如 `Qwen/Qwen3-30B-A3B-Instruct-2507`，支持关闭思考的建议关闭）｜ 创建 Key：`https://cloud.siliconflow.cn/account/ak` |
| **智谱免费模型起步** | 服务：`zhipu` ｜ 模型：`glm-4.7-flash` ｜ 创建 Key：`https://bigmodel.cn/usercenter/proj-mgmt/apikeys` |
| **阿里云百炼** | 服务：`AliyunDashScope` ｜ 使用百炼平台 Key 与对应模型名 |
| **其他 OpenAI 兼容接口** | 服务：`openailiked` 或选「自定义（请自行输入名称）」｜ 填入服务商 Base URL（如火山引擎 `https://ark.cn-beijing.volces.com/api/v3`）、模型 ID 与 Key |
| **本地离线（数据不出本机）** | 服务：「腾讯混元 Hy-MT3（本地）」（无需 Key 或 Ollama；首次自动下载约 2 GB，需 4 GiB+ 可用内存；**QPS 和 Pool Size 先均设为 `1`**） |
| **仅快速免费试译** | 服务：`Hybrid Free`（免 Key，优先哔哩哔哩、失败 Bing 补译；QPS 建议 `2`～`3`）。**必须提醒用户**：免费服务易限流且可能出现部分段落漏翻译，日常使用建议改配付费 API；`SiliconFlow Free` 和 `Google` 近期异常较多暂不推荐 |

4. **自有 API 必做两步（切勿漏第二步！）**：
   - ① 在设置页下方 **「LLM API 配置管理」** 点 **新增** → 按**密钥来源**选服务、填 URL/模型，请用户亲自粘贴 Key → 勾选 **「激活此配置」** → 点 **测试连接** → 保存。
   - ② **回到设置页最顶部的「翻译服务」下拉框，选中刚才配置的同名服务！**
5. **QPS 建议**：按服务商 `RPM ÷ 60` 估算；免费服务设为 `2`～`3`；本地混元先设为 `1`。

### Step 4：一页 PDF 端到端试译验收

1. 选一份**无敏感信息、文字可选中**的 1 页英文 PDF（若用户 Zotero 库为空，Agent 可在本地临时生成一份简单的 1 页英文测试 PDF，让用户拖进 Zotero）。
2. 请用户在 Zotero 展开条目，右键原文 PDF 附件 → **PDF2zh → 翻译PDF**。
3. 观察 Server 终端与网页监控页（`http://127.0.0.1:<port>`）：
   - 首次翻译或启动后会自动预热 `pdf2zh_next` 环境及 BabelDOC 字体/版面模型（约 1–3 分钟），只要日志在推进或下载字节在增长就耐心等待，切勿重复提交。
4. 任务完成后，请用户在**原条目下方**打开新增的译文附件（`mono` 或 `dual`），确认：语言正确、排版正常、没有异常彩框（无 `.debug.`）。

### Step 5：做好并验证下次双击启动的快捷方式

- **不要移动原启动文件出 `server/` 目录**，必须创建指向它的快捷方式 / 替身 / 符号链接：
  - **Windows**：在桌面创建 `.lnk` 快捷方式指向 `<server目录>\Start-Server-Windows.cmd`（工作目录设为 `<server目录>`）。PowerShell 示例：
    ```powershell
    $ws = New-Object -ComObject WScript.Shell
    $sc = $ws.CreateShortcut("$env:USERPROFILE\Desktop\启动 Zotero PDF2zh.lnk")
    $sc.TargetPath = "D:\zotero-pdf2zh\server\Start-Server-Windows.cmd"
    $sc.WorkingDirectory = "D:\zotero-pdf2zh\server"
    $sc.Save()
    ```
  - **macOS**：在桌面创建指向 `Start-Server-macOS.command` 的替身（或符号链接 `ln -s "/path/to/server/Start-Server-macOS.command" "$HOME/Desktop/启动 Zotero PDF2zh.command"`）。
  - **Linux**：将 `Start-Server-Linux.desktop`（确保 `Exec` 和 `Path` 指向实际绝对路径、`Terminal=true`）复制到桌面或 `~/.local/share/applications/` 并赋予可执行权限。
- 若使用非 8890 固定端口，在 `server.py` 同级写入 `launcher-port.txt`（仅含端口号，如 `8891`）。
- 结束时给用户一句明确交付说明：当前已验证的引擎/服务/模型、实际监听地址、以及下次如何双击桌面图标启动（翻译期间保持窗口打开）。

---

<a id="troubleshooting"></a>

## 4. 常见报错自包含排障表（直接按第一条真实报错处理）

> 排障前先收集：操作系统、插件版本、Server 版本、本次任务完整日志（`server/logs/server.log` 或网页监控页「复制本次日志」）。一次只改一项，改完用同一页 PDF 复测。

| 现象 / 报错关键词 | 根本原因 | Agent 直接执行动作 |
| --- | --- | --- |
| Zotero 里没有 PDF2zh 设置页或右键菜单 | 插件未启用、安装后未重启，或未选中本机已下载的 PDF 附件 | 检查「工具 → 插件」启用状态，重启 Zotero；确认选中的是本地存在的原文 PDF 附件 |
| `NetworkError when attempting to fetch resource` 或「检查连接」失败 | Server 未运行、端口自动顺延、或 Zotero 地址与监听地址不一致 | ① 查看 Server 窗口实际监听端口或 `~/.zotero-pdf2zh/server-port.json`；② 用 `curl <地址>/health` 验证；③ 若刚改过启动方式却提示“已在运行”，先停止旧 PID 再重新启动；④ 把实际地址填回 Zotero 设置 |
| `No module named 'flask'` 或 `Cannot locate the Python interpreter beside pdf2zh_next` | 用了旧启动脚本/快捷方式，或连到了另一套未装依赖的系统 Python | 停掉旧窗口，核对 `server.zip` 已完整解压，直接改用当前目录自带的 `Start-Server-Windows.cmd`（无需卸载系统 Python/Conda）。若用户刻意用 `--enable_venv=False`，用 `where.exe python` / `python -m pip show pdf2zh-next` 确认在装有依赖的同一环境启动 |
| Windows 报错「动态链接库 (DLL) 初始化例程失败」 | 缺少 32/64 位 Visual C++ 运行库，或旧虚拟环境 `onnx` 异常 | 引导用户安装以下 3 个官方 VC++ 运行库：<br>1. `https://aka.ms/vs/17/release/vc_redist.x86.exe`<br>2. `https://aka.ms/vs/16/release/vc_redist.x64.exe`<br>3. `https://aka.ms/vs/17/release/vc_redist.x64.exe`<br>若报错明确指向 `onnx`，检查虚拟环境 `zotero-pdf2zh-venv` 或 `zotero-pdf2zh-next-venv` |
| `Failed to canonicalize script path` | 安装 `uv` 虚拟环境后移动或重命名了 `server` 文件夹 | 恢复原路径；或停止 Server，将报错对应的 uv 引擎虚拟环境目录改名备份（保留配置与译文），在新路径重启让 Server 重建 |
| 首次翻译停在 `10/100` 或 `assets download failed` | 正在下载 BabelDOC 字体/版面模型，或下载源被代理/网络中断 | ① 若日志/缓存文件仍在增长，继续等待；② 网络恢复后可在引擎环境执行 `babeldoc --warmup` 补齐资源，或直接重试（已下完整文件会复用）；③ Windows 持续下载失败时，从 `https://github.com/PDFMathTranslate/PDFMathTranslate-next/releases` 下载对应版本 `with-assets` 压缩包，运行其中 `pdf2zh.exe` 试译一页写入系统缓存后再回 Zotero |
| 本地混元（Hy-MT3）下载模型或 `llama.cpp` 失败 | 网络波动或内存不足（需 ≥ 4 GiB 可用内存、≥ 2.2 GB 磁盘） | 重试会校验复用已下文件；`llama.cpp` 失败可按终端链接手动下载压缩包，**保留原文件名、不解压**放入 `server/hymt-local/`；内存紧张时将混元 QPS 与 Pool Size 设为 `1` |
| API 报 `401` / `403` / 无效密钥 / 模型不存在 | Key 填错、未激活配置、未在顶部切换服务，或模型 ID/权限不匹配 | ① 核对「LLM API 配置管理」已勾选激活且顶部「翻译服务」选中同名服务；② 确认按密钥来源选服务（如硅基流动 Key 选 `silicon` 而非 `deepseek`）；③ 请用户在服务商控制台核对 Key 有效性与完整模型 ID |
| API 报 `429` 或余额不足 | 请求速率超过服务商 RPM 限制，或账号欠费/额度耗尽 | 余额不足请用户在控制台核对/充值；限流则调低 `QPS`（按 `RPM ÷ 60`）并保持 `Pool Size = 0` |
| 译文部分段落缺失（仍是英文 / 漏翻译） | 某段请求失败时引擎用原文兜底以防崩溃；免费服务极易触发 | ① 若在用免费服务，建议换为付费 API（如 DeepSeek / 硅基流动）；② 查终端有无 429 或超时；③ 在 `pdf2zh_next` 的 LLM 额外参数里试用 `*_enable_json_mode=true`（`*` 换为服务前缀） |
| `Scanned PDF detected` | 待译 PDF 是纯图片扫描件，插件本身不自带 OCR | 告知用户先用 Adobe Acrobat Pro / ABBYY FineReader 等工具做 OCR 生成文字层后再翻译；已有文字层的扫描件保持「自动开启 OCR 临时方案」开启即可 |
| 译文带异常彩色框或文件名含 `.debug.` | 之前排障误开启了调试模式 | 只读检查引擎配置（如 `config.toml` 中 `[basic] debug = true`），经用户同意恢复为 `false` 后重新翻译，不要把 `.debug.` 文件重命名当正式译文 |

若以上全部排查仍无法解决（或判断属于程序 Bug），请停止改动代码，整理：**操作系统与 Zotero 版本、插件/Server 版本、引擎与服务、最短复现步骤、已验证环节、脱敏后的完整日志**，交由用户提交至 [GitHub Issues](https://github.com/guaguastandup/zotero-pdf2zh/issues) 或反馈到 QQ 群。
