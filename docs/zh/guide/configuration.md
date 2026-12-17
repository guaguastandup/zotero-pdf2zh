# 配置说明

逐项查阅设置及默认值，请看[插件设置字段说明](./settings-reference.md)。

完整说明见[设置字段说明](./settings-reference.md)。源码版新增功能请以实际安装的插件选项和 Server 的 `/health` 能力为准，详见[安装指南](./installation.md)。

## 附件标题模板

在「翻译后重命名附件标题」下选择「自定义模板」。例如 `{titlePrefix}[$5]-{year}-{service}-{type}` 使用完整标题的前 5 个词。自定义模式直接在模板中指定词数，不显示单独的词数输入框。旧模板省略数量时仍使用之前保存的词数（初始值为 20），建议显式填写 `[$5]`。数量须为正整数，仅适用于 `titlePrefix`。按空白分词，截断时追加省略号；没有空格的中文标题完整保留。

| 字段 | 含义 |
| --- | --- |
| `{title}` | Zotero 条目的完整标题 |
| `{titlePrefix}` | 完整标题的前若干词 |
| `{shortTitle}` | Zotero 条目的短标题，缺失时为空 |
| `{author}` / `{firstCreator}` | Zotero 的作者摘要（firstCreator）；多人作者及机构名称沿用 Zotero 的显示方式，缺失时为空 |
| `{year}` | 条目日期中的四位年份 |
| `{service}` | 本次翻译服务名称 |
| `{type}` | 输出类型，如 mono、dual |

缺失字段替换为空，模板中的分隔符保留。「短标题优先-服务-类型」可直接选择；它会在短标题缺失时使用完整标题的前若干词。


## 插件设置

打开 Zotero 设置，选择「Zotero PDF2zh」。

### Python Server IP

- 默认：`http://127.0.0.1:8890`
- 如果修改了 `server.py --port`，同步修改端口。
- Server v4.1.0 默认只监听 `127.0.0.1`。远程部署时需要显式启动：

```shell
python server.py --host 0.0.0.0
```

::: warning 远程访问
`0.0.0.0` 会允许网络中的其他设备访问 Server。请同时配置防火墙，并只在明确需要时启用。
:::

### 翻译引擎

| 对比项 | pdf2zh 1.x | pdf2zh_next 2.x |
|---|---|---|
| 状态 | 旧版兼容 | **推荐** |
| 配置文件 | `config.json` | `config.toml` |
| 自定义字体 | 支持 | 主要使用上游字体选择 |
| Dual 模式 | 基础支持 | LR 同页左右 / TB 交替页 |
| OCR / 表格 / 术语 | 功能较少 | 功能更完整 |
| DeepSeek V4 Thinking | 不适用 | v2.9.0+ 支持 |

除非依赖旧版特性，推荐使用 **pdf2zh_next**。

<a id="wenyi-引擎第一版"></a>

### Wenyi 引擎（第一版）

插件支持用文译翻译完整 PDF。配置、输出和任务管理见[文译使用指南](./wenyi.md)。

### Bing

- 原来的 Bing 和 Bing (Edge) 现在共用一个 Bing 选项，旧设置无需重新选择。待翻译的文本会发往 `edge.microsoft.com`。
- Python 版 `pdf2zh_next` 需要支持 Edge 的 Server。使用 `pdf2zh` 1.x 请同时更新 Server。独立 EXE 不支持此接口。
- 接口可能限流或拒绝请求。失败时不会再请求旧网页接口。

## LLM API 配置

使用自己的 API Key 时，在「LLM API 配置管理」中新增或编辑服务，勾选“激活此配置”并保存，再在当前引擎的“翻译服务”下拉框选择同名服务。首次免费试译可选 Hybrid Free。SiliconFlow Free 是独立的免 Key 服务，遇到限流可更换服务。

**通过硅基流动使用 DeepSeek** 时，请选 `pdf2zh_next` 和内置的 **SiliconFlow（silicon）**。从 4.3.1 起，编辑器的「思考模式」默认关闭。旧配置中手动选过开启或不发送思考参数的，请检查这一项。建议先译一页，在硅基流动后台核对用量，再批量翻译。[查看三种模式](./extra-params.md#siliconflow)

常用字段：

| 字段 | 说明 |
|---|---|
| Service | 翻译服务类型 |
| Model | 模型名称 |
| Base URL | API 基础地址 |
| API Key | 密钥 |
| Extra Parameters | 服务特定的 `extraData` 参数 |

v4.1.0 的编辑器支持**获取模型列表**。在线获取的模型会与插件默认模型、用户历史模型合并并去重；获取失败不会清空默认列表。

### 自定义服务名称与配置切换

在 LLM API 编辑窗口的服务下拉框选择「自定义（请自行输入名称）」，输入喜欢的服务名称，填写 API URL、模型和密钥并保存。
自定义名称使用 OpenAI-compatible 接口，保存后会出现在两种 PDF2zh 引擎的服务下拉框中。
内置服务仍使用各自的引擎适配器；Wenyi 仍使用 DeepSeek 配置。

插件和 Server 需要同步更新。选中的 LLM API 配置会完整替换本次任务的服务参数。
例如从含 5 个额外参数的配置切换到含 2 个参数的配置，另外 3 个参数不会继续生效。
清空的密钥也不会从 Server 配置文件中补回。
Server 为每个任务生成独立的临时配置，任务结束后清理，不改写共享配置文件。
旧客户端的局部请求仍保留手工配置文件中的默认值。

### API Key 日志

插件和 Server 日志会对 API Key / token / secret 等敏感字段脱敏，不会在正常 Debug Log 中打印明文密钥。

## 自定义术语表

自定义 CSV 上传需要配套插件和 Server。正式发布的 v4.1.8 未包含该接口；可在实际 Server 的 `/health` 中确认 `supportsGlossaryUpload` 为 `true`。

在 Zotero 设置 → PDF2zh 中选择 `pdf2zh_next`，点击「选择 CSV」。文件需用 UTF-8 编码，最大 1 MiB，包含 `source` 和 `target` 两列。例如：

```csv
source,target
domain adaptation,领域自适应
attention mechanism,注意力机制
```

可选的 `tgt_lng` 列用于限定目标语言，例如 `zh-CN`。选择 CSV 后，插件将其内容保存到设置，并在翻译时发送给 Server；移动或删除原文件不影响使用。点击「移除」可停止使用。需要支持术语表上传的 Server。选择的文件优先于 Server 配置里的 `glossaries`。

**从 4.3.1 起，自动术语提取默认关闭。** 只用自己的 CSV 时，保持「禁用自动术语提取」勾选即可。若希望引擎从论文中提取更多术语，请取消勾选，再按需选择「保存自动提取术语表」。自动提取可能增加 API 请求和费用。

## 智谱免费 API

愿意配置自己 API 的用户可以试用智谱 GLM-4.7-Flash。官方提供免费调用，需要用户注册 BigModel 并创建自己的 API Key。在「LLM API 配置管理」中选择 `zhipu`，填写 Key 和模型 `glm-4.7-flash`，激活并保存，再在当前 `pdf2zh_next` 引擎的翻译服务下拉框选择 `zhipu`。先用一页原文验证，QPS 和并发按账号实际限制设置。[官方公告](https://www.zhipuai.cn/zh/news/148) · [开放平台](https://bigmodel.cn/) · [模型文档](https://docs.bigmodel.cn/cn/guide/models/free/glm-4.7-flash)

## Hybrid Free 免费池（实验性）

选择本地 Python 版 `pdf2zh_next` → **Hybrid Free**。默认按段先用哔哩哔哩，失败再用 Bing，无需 Key。

- **可选服务。** 同步更新插件和本机 Server 后，可分别勾选混元和 GLM。两项默认关闭，勾选后对后续所有免费池任务生效，取消勾选即可停用。两项均开启时顺序为哔哩哔哩 → GLM-4.7-Flash → 本地 Hy-MT3 → Bing。混元的 QPS 和 Pool Size 可独立设置（默认 10 / 0，0 从 1–2 路起步，根据吞吐量自动调整，正整数指定并发上限）。免费池取混元设置和池整体上限中的较小值，最高 3 QPS、3 并发。
- **智谱和混元。** GLM 只使用已激活的智谱 Key，固定调用 Flash 并关闭思考。混元会在任务开始时准备模型，首次下载约 1.9 GB。多篇论文共享一个模型，免费池在模型启动中或内存不足时跳过混元。只想本地翻译时，请直接选混元。
- **混元内存保护。** 冷启动时，1 路至少需要 4 GiB 可用系统内存，每增加 1 路多预留 1 GiB。Windows 同时检查系统提交额度与 Vulkan 设备余量。两者不能相加。内存不足时会降低并发，无法加载时单独使用混元会提示错误，免费池则跳过混元。解析 PDF 需要额外空间。运行中可用内存或提交余量低于 1 GiB 时暂停新请求，恢复后继续。连续 5 次每秒采样均低于 1 GiB，或任一次低于 512 MiB 时，停止本地模型。若在本地翻译开始前停止，任务会直接提示原因。已有部分译文时，请根据提示检查 PDF。默认空闲 180 秒后卸载，可在启动 Server 前设置 `ZOTERO_HY_KEEP_ALIVE`（秒，最多 600，0 表示用完即卸载）。
- **等待和限流。** 单次远程调用最多等 10 秒，混元单独使用和参与免费池时均按流式输出判断进度，首个文本片段最多等 120 秒，后续连续 60 秒没有新文本视为停滞，总时限按输入长度设为 4–20 分钟。遇到超时、网络错误、429 或服务端故障会切换，至少 30 秒内暂时跳过该服务，并尊重更长的 Retry-After。权限拒绝或内容过滤不会转发给下一家。以上不含模型准备、排队和 PDF 排版。
- **核对译文。** 会检查空响应、占位符和部分英译中漏译特征。终端 `--bing` 是引擎入口，`[Hybrid Free] totals` 统计有效返回和失败请求，含连通检查，不含缓存命中。`unresolved` 大于零时请核对原文。零也不能保证没有漏译。
- **隐私。** 补译会向对应服务发送原文段落。免费池不使用自定义术语表或自动术语提取。

## Bilibili Index-Translate 和 OpenCode Go

请同时更新插件和 Server，选择本地 Python 版 `pdf2zh_next`，先用一页非敏感文档试译。

- **Bilibili Index-Translate** 直接在翻译服务中选择，无需填写密钥或单独启动代理。提取的文字会发往 B 站的在线服务。遇到限流请稍后重试。
  - 建议使用 3–5 QPS。Pool Size 设为 0 表示跟随 QPS。
  - 从 4.3.3 起，两项都不超过 5 时保持原值。任一项超过 5 时，两项都取 5、QPS 和非零 Pool Size 中的最小值。
  - 例如，QPS 为 10、Pool Size 为 3 时，本次任务按 3 和 3 运行。插件保存的设置不变。
- **OpenCode Go（实验性）** 面向编程助手。请先[确认订阅允许此用途](https://opencode.ai/docs/console/go/#where-can-i-use-it)。在 LLM API 配置中选择 OpenCode Go，填写 Go 专用密钥，选择支持 Chat Completions 的模型，保存并激活。模型列表能加载不代表密钥可用，翻译可能消耗订阅额度。

在 OpenCode Go 的「思考模式」中，DeepSeek V4 系列默认请求关闭思考。选强度会开启思考，选「跟随模型默认值」则不发送思考参数。点击「获取模型列表」刷新可用档位。部分模型只提供强度设置，最终行为取决于服务端。

在「额外参数」中按需添加 `temperature`、`top_p`、`top_k`、`max_tokens`、`frequency_penalty`、`presence_penalty`、`seed` 或 `stop`。停止序列可填文本或最多 4 个字符串的 JSON 数组。部分模型不接受所有参数。切换模型后，隐藏的参数不参与保存。连接测试限制输出长度，正式翻译才使用指定上限。

`openai_timeout` 是引擎的请求超时秒数。`openai_enable_json_mode` 只在引擎要求 JSON 的步骤生效。Bilibili 使用固定翻译预设，关闭思考，温度 0，单次最多输出 4096 tokens，使用非流式响应。

## DeepSeek

v4.1.0 默认提供：

- `deepseek-v4-flash`
- `deepseek-v4-pro`

旧的 `deepseek-chat` / `deepseek-reasoner` 不再作为可选项显示，旧名称仅用于识别历史配置。未明确保存思考开关的旧配置会自动迁移：

```text
deepseek-chat
→ deepseek-v4-flash + thinking=disabled

deepseek-reasoner
→ deepseek-v4-flash + thinking=disabled
```

如果已经明确保存了思考开关，则保留该选择；不会根据废弃模型名自动开启思考。迁移后的请求使用新模型名。

### Thinking Mode

PDF 翻译默认：

```text
Thinking Mode = Disabled
```

开启后可选：

```text
Reasoning Effort = low / high / max
```

Thinking Control 需要实际 `pdf2zh_next` runtime 支持。新配置默认关闭思考，已保存的开关会被保留；开启与关闭都必须明确传递给服务端，runtime 不支持时会在 API 请求前停止并提示更新。详见 [额外参数](/zh/guide/extra-params) 与 [翻译环境更新](/zh/guide/package-update)。

## QPS 与 Pool Size

- **QPS**：限制翻译请求发送速率。
- **Pool Size**：限制并发 Worker 数。
- **Pool Size = 0（推荐）**：不显式指定 `pool_max_workers`，交给 `pdf2zh_next` 根据 QPS 处理。

旧版的 `pool size = qps × 10` 已废弃，不要继续使用。 Bing / Google 下单个 Worker 和“仅保留实际翻译页面”的限制见[已知问题](./faq/plugin-features.md#known-issues)。

## Dual PDF 布局

### Side by Side / LR

同一页左右排列。

默认顺序使用上游原文优先行为，通常是：

```text
原文 | 译文
```

开启「译文在前」后顺序相反。

### Alternating Pages / TB

原文页与译文页交替出现。

::: info 旧文案
历史 UI 曾把 TB 写成 “Top & Bottom / 上下对照”，但当前含义是 **Alternating Pages**，不是在同一页上下排版。
:::

## PDF 后处理操作

v4.1.0 会识别附件状态，避免重复处理：

```text
origin
→ mono / dual(LR/TB)
→ mono-cut / dual-cut / compare / crop-compare
```

`compare` 与 `crop-compare` 是终态；对结果文件再次执行同一操作会直接提示，不会再次上传/生成重复附件。

LR dual 执行 Crop 或 Crop-Compare 时，Server 会先内部转换为适合处理的 TB 结构，然后继续完成真正的 `dual-cut` / `crop-compare`，不会把“LR→TB”错误当成最终结果。

详见 [翻译选项](/zh/guide/translation-options)。

## 其他 pdf2zh_next 选项

### 仅保留实际翻译页面

仅在指定页码范围时有意义，例如使用「跳过最后几页」后，只保留实际参与翻译的页面。

### OCR Workaround

该选项主要改善已经具有文字层的特殊/扫描类 PDF 的兼容性，并不是完整 OCR 引擎。BabelDOC 0.8.2 默认自动处理 OCR 文字层；强制与自动同时开启时，强制优先。在 4.3.0 中明确关闭两项时，Server 会跳过扫描件检测。纯图片扫描件仍需先用其他工具生成文字层。

### 增强兼容性

只建议在遇到渲染或文字层异常时开启。上游兼容模式可能同时改变部分布局/页序策略。

### 数学公式兼容（实验性）

默认关闭。遇到部分根号、独立变量或短分数线识别问题时可尝试启用。
此模式只用于 pdf2zh_next 的 Python 引擎，在已验证的引擎版本组合上应用补丁；
不支持的组合会回退到原生处理。它与“增强兼容性”是两个独立选项。
启用后请检查公式和正文排版结果。

### 无水印输出（兼容旧版引擎）

在 pdf2zh 2.x 的「兼容性与缓存」中设置。使用 BabelDOC 0.7.0 以前的引擎时，默认勾选会关闭引擎添加的首页水印。从 0.7.0 起，两种设置都不会添加首页水印；支持这个选项的引擎仍会根据勾选状态生成带或不带 `.no_watermark` 的文件名。如果引擎忽略此选项，Server 会在本次任务中查找两种名称的实际译文。[BabelDOC 发布说明](https://github.com/funstory-ai/BabelDOC/blob/main/docs/release-notes/v0.7.0.md)

使用单独引擎容器的 Docker 部署时，请同时更新 Server 镜像，以便启动脚本把这项设置传入引擎容器。

## 配置文件迁移

v4.1.0 不再每次启动都用 `.example` 覆盖用户配置。

Server 会：

- 保留已有用户值；
- 保留未知自定义字段；
- 只补充新版缺失的默认字段；
- 更新项目托管的 `venv.json` package 约束，同时保留用户额外添加的包；
- 旧配置无法解析时先备份为 `.invalid.bak`。

当前 `config.toml.example` 以 `pdf2zh_next 2.9.0` schema 为基线，同时保留 Zotero PDF2zh 自己的安全默认，例如 DeepSeek V4、无水印和 `zh-CN`。

## Server 命令行参数

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--host` | `127.0.0.1` | 监听地址 |
| `--port` | `8890` | Server 端口 |
| `--enable_venv` | `True` | 托管翻译环境 |
| `--env_tool` | `auto` | 沿用已有 uv/conda；新环境优先 uv |
| `--check_update` | `True` | 启动时检查 Server 更新 |
| `--update_source` | `gitee` | 优先源 `gitee` / `github`；两个都会尝试 |
| `--enable_mirror` | `True` | 自动优化 Python 包下载源 |
| `--enable_winexe` | `False` | Windows standalone exe 模式 |
| `--skip_install` | `False` | 禁止自动创建/修复翻译环境 |

示例：

```shell
# 普通用户
python server.py

# 强制 conda
python server.py --env_tool=conda

# 强制 uv
python server.py --env_tool=uv

# 优先用 GitHub 更新源（失败会自动试 Gitee）
python server.py --update_source=github

# 局域网访问（高级）
python server.py --host 0.0.0.0
```

## 下一步

- [安装指南](/zh/guide/installation)
- [翻译选项](/zh/guide/translation-options)
- [额外参数](/zh/guide/extra-params)
- [翻译环境更新](/zh/guide/package-update)

选择需要 Key 的服务后，若插件中尚未填写并激活 API 配置，设置页会提示配置；SiliconFlow Free 等免 Key 服务不提示。智谱免费模型仍需申请 Key。已在 Server 配置凭据的用户可忽略此提示。

标题模板使用 `{titlePrefix}`、`{shortTitle}`（驼峰写法），不使用 `title_prefix`、`short_title`。目前修改的是附件显示标题，不是磁盘文件名，也不修改 Zotero 全局重命名设置。详见[与 Zotero 重命名的关系](./attachment-naming.md)。
