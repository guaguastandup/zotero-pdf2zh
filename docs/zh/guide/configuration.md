# 配置说明

打开 Zotero 的 **设置 → PDF2zh** 即可看到全部配置项。逐项字段默认值可查阅 [设置字段说明](./settings-reference.md)。

> **核心原则**：插件的默认设置（`pdf2zh_next` 引擎、自动 OCR 兼容、关闭自动术语提取、LR 左右双语、无水印等）已经适合绝大多数论文。配好连接、选好服务和 QPS 即可直接使用；进阶功能按需开启即可。

![Zotero 设置核心选项说明](/images/preference-annotated.png)

---

## 1. 连接本地或远程 Server

- **Python Server IP**：本机默认 `http://127.0.0.1:8890`。填好后点击旁边的 **检查连接**。
- 如果修改了 Server 端口（如 `--port=9999` 或 `launcher-port.txt`），此处需同步修改。
- 远程部署时，Server 需显式使用 `python server.py --host 0.0.0.0` 启动，并自行配置防火墙。

---

## 2. 选择翻译引擎与 QPS

### 翻译引擎对比

| 对比项 | `pdf2zh`（旧版 1.x） | `pdf2zh_next`（主力推荐 2.x） | `Wenyi`（文译） |
| --- | --- | --- | --- |
| **维护状态** | 旧版兼容，不再活跃维护 | **持续更新，默认推荐** | 独立学术/文学精译引擎 |
| **配置文件** | `config.json` | `config.toml` | 独立配置（目前仅支持 DeepSeek） |
| **自定义字体** | 支持本地字体路径 | 使用上游默认字体 | 独立排版 |
| **特色能力** | 速度较快，支持传统机翻服务 | 左右双语、自定义术语表 CSV、表格翻译、跳过参考文献、公式兼容、免 Key 试译 | 多阶段长文精译（耗时和费用较高） |

> 除非明确依赖旧版自定义字体特性，统一推荐使用 **`pdf2zh_next`**。各引擎详细指南：[PDF2ZH Next（推荐）](./pdf2zh-next.md) · [PDF2ZH（旧版 1.x）](./pdf2zh.md) · [文译（Wenyi）](./wenyi.md)。

### QPS 与 Pool Size

- **QPS**：限制每秒发送的翻译请求数。如果服务商按 RPM（每分钟请求数）限速，可用 **`RPM ÷ 60`** 估算（例如 120 RPM 设 `2`）；遇到 `429` 限流时调低即可。
- **Pool Size**：限制并发 Worker 数，**推荐保持默认值 `0`**，由 `pdf2zh_next` 根据 QPS 自动管理（不要再沿用旧版的 `qps × 10`）。

---

<a id="配置自己的付费-api强烈推荐"></a>

## 3. 配置自己的付费 API（强烈推荐）

::: warning 为什么强烈推荐付费 API，而不是一直用免费服务？
免费服务（`Hybrid Free`、`Bilibili`、`Bing`、`SiliconFlow Free` 等）**仅适合首次安装后试译体验**。免费接口普遍存在限流、波动，以及**部分段落漏翻译（失败段落直接保留英文原文）**的问题。

自行配置官方 API（例如 DeepSeek）单篇常规论文调用成本极低，速度、翻译质量与稳定性均显著优于免费服务。
:::

### 两步完成 API 配置（缺一不可）

![DeepSeek LLM API 配置与关闭思考说明](/images/editor-deepseek-annotated.png)

1. **第一步：添加并激活配置**
   在设置页下方 **「LLM API 配置管理」** 点击 **新增**（或编辑已有项）：
   - **Service**：**按你的 API Key 来源选择**（⚠️ 例如用硅基流动的 Key 调 DeepSeek 模型，这里仍要选 **`SiliconFlow`**）。
   - **Base URL / Model / API Key**：填好接口地址、模型名称和密钥（支持点「获取模型列表」直接选）。
   - 勾选 **「激活此配置」**，点击 **测试连接** 通过后保存。
2. **第二步：回到顶部切换当前翻译服务**
   **回到设置页最顶部的「翻译服务」下拉框，选中同一个服务名称！** 只在下方新增配置不会生效。

> 插件和 Server 日志会自动对 API Key / token 等敏感字段脱敏。每次任务使用独立临时配置，不会覆盖你手工修改的配置文件，也不会互相残留多余参数。

### 主流推荐服务配置

#### 🌟 DeepSeek 官方（强烈推荐）
- [注册并创建 API Key](https://platform.deepseek.com/api_keys)（Base URL 保持预设 `https://api.deepseek.com/v1`）。
- 推荐模型：`deepseek-flash`（或 `deepseek-v4-flash` / `deepseek-v4-pro`；旧的 `deepseek-chat` / `deepseek-reasoner` 已自动迁移）。
- **思考模式（Thinking Mode）**：PDF 翻译默认 **关闭（Disabled）**，省钱且速度快；如需开启，可选 `low / high / max`（需要 `pdf2zh_next >= 2.9.0`）。
- **空闲时段半价**：除北京时间工作日（不含法定节假日）9:00–12:00、14:00–18:00 外，其余时间（含周末及节假日全天）费用减半，详见 [官方价格表](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)。

#### 🌟 硅基流动 SiliconFlow（推荐）
- [注册并创建 API Key（项目邀请链接）](https://cloud.siliconflow.cn/i/WLYnNanQ)。
- 服务选 **`silicon`**（⚠️ **不要选成 `siliconflowfree`**），Base URL 填 `https://api.siliconflow.cn/v1`。
- 模型名称从 [模型广场](https://cloud.siliconflow.cn/open/models?types=chat) 复制（例如非思考模型 `Qwen/Qwen3-30B-A3B-Instruct-2507`）。通过硅基流动调用 DeepSeek 时默认关闭思考，且按硅基流动计费，详见 [额外参数 · SiliconFlow](./extra-params.md#siliconflow)。

#### 🌟 智谱免费 API 起步（`zhipu`）
- 智谱官方提供免费模型 `glm-4.7-flash`（需注册 [BigModel 开放平台](https://bigmodel.cn/) 并创建自己的 Key，详见 [官方公告](https://www.zhipuai.cn/zh/news/148)）。
- 在「LLM API 配置管理」选 `zhipu`，填入 Key 与模型 `glm-4.7-flash`，激活保存后再在顶部下拉框选 `zhipu`。

#### 其他 OpenAI 兼容接口 / 自定义服务名称
- 可选 `openailiked`，或在编辑器服务下拉框选 **「自定义（请自行输入名称）」**，填入任意兼容 OpenAI 的中转站、官方厂商（如火山引擎 `https://ark.cn-beijing.volces.com/api/v3`）或本地模型网关。保存后该自定义名称会直接出现在顶部的「翻译服务」列表中。
- **OpenCode Go（实验性）**：面向订阅用户，使用前请先 [确认订阅允许文档翻译](https://opencode.ai/docs/console/go/#where-can-i-use-it)。

---

## 4. 免费服务与本地离线翻译

<a id="hybrid-free-免费池实验性"></a>

### Hybrid Free 免费池（实验性）

适合刚装好插件时的免 Key 快速试译（仅支持本地 Python 版 `pdf2zh_next`）：

- **默认顺序**：优先使用 **Bilibili Index-Translate**，失败时由 **Bing**（Edge 接口）补译，整体上限 3 QPS / 3 并发。
- **可选补译层**：可按需勾选 **智谱 GLM-4.7-Flash**（使用已激活的智谱 Key）和 **本地腾讯混元 Hy-MT3**，均开启时顺序为 `哔哩哔哩 → GLM-4.7-Flash → 本地混元 → Bing`。
- **注意漏译与隐私**：免费池遇到限流时仍可能出现漏翻译，且不使用自定义术语表；**即使勾选了本地混元，免费池仍会把原文段落发往在线服务**。如需纯本地不联网翻译，请单独选择「腾讯混元 Hy-MT3（本地）」。

### 腾讯混元 Hy-MT3（纯本地离线）

在 `pdf2zh_next` 顶部服务里直接选择 **「腾讯混元 Hy-MT3（本地）」** 即可，无需 API Key 或 Ollama：

- **首次准备**：Server 会自动下载模型与 `llama.cpp`，请预留至少 **2.2 GB 磁盘空间**和 **4 GiB 可用内存**（Windows 优先 Vulkan 加速，无独显自动用 CPU；支持 Apple Silicon Mac 与 Linux）。
- **并发与内存保护**：建议先将 QPS 和 Pool Size 均设为 **`1`** 试译一两页。多篇论文共享同一模型，默认空闲 3 分钟自动卸载释放内存（可通过环境变量 `ZOTERO_HY_KEEP_ALIVE` 调整秒数，或直接在网页监控页手动释放）。

### 单独使用 Bilibili / Bing / SiliconFlow Free / Google

- **Bilibili Index-Translate**：免 Key，建议使用 3–5 QPS（上限 5）。
- **Bing**：免 Key，走 `edge.microsoft.com`，易限流，建议并发不超过 `2`。
- **SiliconFlow Free / Google**：近期限流或连接异常较多，**暂不推荐**。

---

## 5. 进阶选项（按需开启）

<a id="自定义术语表"></a>

### 自定义术语表

- **自动术语提取已默认关闭**（`4.3.1` 起），避免额外 Token 消耗；如需要引擎自动从论文提取术语，可取消勾选「禁用自动术语提取」。
- **导入自己的 CSV 术语表**：在 Zotero 设置 → PDF2zh → 术语表里点击下载模板，按 UTF-8 编码填写 `source,target` 两列（可选 `tgt_lng` 列，最大 1 MiB）：
  ```csv
  source,target
  domain adaptation,领域自适应
  attention mechanism,注意力机制
  ```
  点击「选择 CSV」导入后内容会保存在插件设置中，移动或删除原文件不影响使用。

### 默认生成文件与双语 PDF 布局

- **默认生成文件与自动打开**：可在设置下方分别勾选默认生成 `mono`（纯译文）、`dual`（双语对照）、`mono-cut` / `dual-cut`（手机单栏裁剪）、`compare` / `crop-compare`（左右拼接），每项均可单独勾选「生成后自动打开」。
- **Side by Side / LR（默认）**：同一页左右并排，默认 `原文 | 译文`，勾选「译文在前」可互换左右顺序。
- **Alternating Pages / TB**：原文页与译文页交替翻页（历史界面曾写作“上下对照”，实际为交替页）。

### 参考文献、表格、公式与扫描件兼容

- **跳过参考文献列表翻译**：保留文末英文参考文献不翻，正文引用不受影响。
- **翻译表格文本 / 更美观的表格**：需要翻译表格内容时勾选；复杂合并单元格可能保留原文。
- **数学公式兼容（实验性）**：默认关闭。遇到根号、独立变量或短分数线错位时可尝试开启。
- **OCR 临时方案与增强兼容性**：本插件不自带 OCR，纯图片扫描件需先用专业 OCR 工具生成文字层。已有文字层的扫描件保持 **「自动开启 OCR 临时方案」** 开启即可；开启「强制开启 OCR 临时方案」期间会暂停增强表格与数学兼容。**「增强兼容性」**、**「跳过清理步骤」**、**「禁用富文本翻译」**会增大文件体积，仅在个别 PDF 渲染异常时尝试开启。
- **仅保留实际翻译页面**：配合「最后几页跳过翻译」等页码范围选项时生效。
- **无水印输出**：默认勾选，兼容 BabelDOC 0.7.0 以前的旧引擎去除首页水印（0.7.0+ 已默认无水印）。
- **跳过翻译缓存**：默认关闭。命中本地缓存的段落可直接复用、不重复扣费；如需强制重新请求模型，再勾选此项。

### 译文附件标题模板

在「翻译后重命名附件标题」里默认使用 **「短标题优先-服务-类型」**（无短标题时自动取完整标题前 20 个词）。也可以选 **「自定义模板」**，例如 `{titlePrefix}[$5]-{year}-{service}-{type}`：

| 占位符 | 含义 |
| --- | --- |
| `{title}` | Zotero 条目完整标题 |
| `{titlePrefix}` | 完整标题的前若干词（可用 `[$5]` 指定词数，按空格分词） |
| `{shortTitle}` | 条目短标题（缺失时为空） |
| `{author}` / `{firstCreator}` | 第一作者 / 作者摘要 |
| `{year}` | 四位年份 |
| `{service}` | 本次翻译服务名 |
| `{type}` | 输出类型（如 `mono`、`dual`） |

> 注意：占位符使用驼峰写法（如 `{titlePrefix}`、`{shortTitle}`）。此项**仅修改 Zotero 里的附件显示标题**，不改磁盘文件名，也不影响 Zotero 全局重命名规则，详见 [附件标题说明](./attachment-naming.md)。

---

## 下一步

- 📄 [翻译选项与 4 种右键模式](/zh/guide/translation-options)
- 🛠️ [额外参数（如 JSON 模式防漏译）](/zh/guide/extra-params)
- 📋 [全部设置字段速查表](/zh/guide/settings-reference)
- ❓ [常见问题与排障](/zh/guide/faq/)
