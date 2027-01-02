pref-title = Zotero PDF2zh
pref-wenyi-pipeline-title = 翻译流程配置
pref-wenyi-service = 翻译服务(当前仅支持 DeepSeek)
pref-wenyi-prompt-genre = 翻译文体
pref-wenyi-prompt-genre-academic =
    .label = 学术
pref-wenyi-prompt-genre-literary =
    .label = 文学
pref-wenyi-book-understanding = 全书预扫
pref-wenyi-translation-mode = 三译合润
pref-wenyi-polish = 译文润色
pref-wenyi-review = 全书审校
pref-wenyi-annotation-alignment = 注释/链接对齐
pref-wenyi-bilingual-order = 双语顺序（从左到右）
pref-wenyi-target-first =
    .label = 译文在前
pref-wenyi-source-first =
    .label = 原文在前
pref-help = { $name } Build { $version } { $time }

pref-config          = Zotero PDF2zh配置
pref-config-basic    = PDF2zh翻译配置
pref-serverip        = Python服务器IP地址
pref-engine          = 翻译引擎
pref-engine-wenyi-note = 文译为可选实验引擎，目前仅支持 DeepSeek。额外流程默认关闭，请按需开启；长文档可能消耗较多 Token 和时间。
pref-service         = 翻译服务
pref-threadNum       = 翻译线程数
pref-qps             = 最大QPS(每秒请求数)
pref-poolSize        = 最大并发Worker数(0=跟随QPS)
pref-attachment-naming = 附件命名
pref-rename          = 翻译后重命名附件标题
pref-rename-style    = 标题格式
pref-rename-style-short =
    .label = 短标题-服务-类型
pref-rename-style-short-or-prefix =
    .label = 短标题优先-服务-类型
pref-rename-style-prefix =
    .label = 标题前缀-年份-服务-类型
pref-rename-style-full =
    .label = 完整标题-服务-类型
pref-rename-style-custom =
    .label = 自定义模板
pref-rename-example-shortTitle = 示例：LLM Survey-服务-类型
pref-rename-example-shortTitleOrPrefix = 有短标题时用短标题；没有时按上面的词数截取。示例：{ $prefix }-服务-类型
pref-rename-example-titlePrefix = 示例：{ $prefix }-2024-服务-类型
pref-rename-example-fullTitle = 示例：Attention Is All You Need-服务-类型
pref-rename-example-custom = 模板示例：{ $example }
pref-rename-prefix-length = 前缀单词数
pref-rename-template = 标题模板
pref-showProgress    = 在 Zotero 右下角显示翻译进度
pref-skipLastPages   = 最后几页跳过翻译

pref-sourceLang      = 源语言
pref-targetLang      = 目标语言

# pdf1x
pref-babeldoc        = 启用Babeldoc（实验性）
pref-skipSubsetFonts = 跳过字体子集化(渲染失败时尝试, 生成文件大小更大)
pref-fontFile        = 上传字体文件
pref-clear =
    .label = 清除

# pdf2x
pref-ocr             = 强制开启OCR版临时解决方案（不推荐）
pref-autoOcr         = 自动开启OCR版临时解决方案
pref-transFirst      = 双语(Dual)译文在前（左右模式时译文在左）
pref-next-output = 版式与输出文件
pref-prefer-omni-paper = arXiv 论文有 LaTeX 源码时优先使用 OmniPaper
pref-next-content = 表格、公式与参考文献
pref-next-glossary = 术语表
pref-next-scans = 扫描件与 OCR
pref-next-advanced = 兼容性与缓存
pref-noWatermark = 无水印输出（兼容旧版引擎）
pref-fontFamily      = 选择字体
pref-dualMode        = 双语(Dual)文件显示模式
pref-pdf1x-config-title = pdf2zh 1.x 配置
pref-pdf2x-config-title = pdf2zh 2.x 配置
pref-dualMode-lr =
    .label = 左右对照
pref-dualMode-tb =
    .label = 上下对照（原文/译文交替页）
pref-saveGlossary    = 保存自动提取术语表
pref-disableGlossary = 禁用自动术语提取
pref-glossary-auto-help = 自动提取默认关闭，不影响导入的 CSV 术语表。取消勾选后会自动提取术语，可能增加 API 用量和费用。

pref-glossary-file-choose = 选择 CSV
pref-glossary-file-template = 下载模板
pref-glossary-file-clear = 移除
pref-glossary-file-help = 不知道格式？点「下载模板」，填好术语保存后，再点「选择术语表 CSV」上传即可。术语内容会保存在设置里，原文件移动或删除都不影响翻译。
pref-noDual          = 不生成双语（Dual）文件
pref-noMono          = 不生成单语（Mono）文件
pref-enhanceCompatibility         = 增强兼容性（会启用跳过清理、禁用富文本翻译，并可能使译文在前）
pref-skipClean                    = 跳过清理步骤（可能增强兼容性）
pref-disableRichTextTranslate     = 禁用富文本翻译（可能增强兼容性）
pref-translateTableText           = 翻译表格文本（实验性）
pref-skipReferences = 跳过参考文献列表翻译（实验性；不影响正文引用）
pref-prettierTables = 更美观的表格
pref-onlyIncludeTranslatedPage    = 仅保留实际翻译的页面（仅设置跳过/选择页面时生效）

pref-gen           = 默认生成文件
pref-open          = 生成后自动打开
pref-mono          = 生成mono文件 (仅包含翻译语言)
pref-dual          = 生成dual文件 (双语对照)
pref-mono-cut      = 生成单栏mono文件 (适配手机阅读)
pref-dual-cut      = 生成单栏dual文件 (适配手机阅读)
pref-crop-compare  = 生成双语对照文件 (竖向切割后左右拼接）
pref-compare       = 生成双语对照文件 (直接左右拼接)

pref-llmapi-services  = 翻译服务配置
pref-llmapi-add       = 新增
pref-llmapi-remove    = 删除
pref-llmapi-edit      = 编辑
pref-llmapi-activate  = 激活
pref-llmapi-totop     = 置顶
pref-check-connection = 检查连接
pref-open-web-dashboard = 打开网页监控页
pref-ignoreCache      = 跳过翻译缓存（重新请求翻译服务，会产生额外费用，默认关闭）

pref-mathCompatibility = 数学公式兼容（实验性，改善部分根号、变量和分数线）

pref-wenyi-book-understanding-description = 先分析全文以提供上下文；会增加模型调用、Token 消耗和等待时间，默认关闭。
pref-wenyi-translation-mode-description = 生成多份译稿再综合润色，并联动开启译文润色；会明显增加 Token 消耗和耗时，默认关闭。
pref-wenyi-polish-description = 对初步译文再进行润色，需要额外模型调用，默认关闭。
pref-wenyi-review-description = 翻译后再次检查全文，可能进行多轮修订；长文档可能耗时较长，默认关闭。
pref-wenyi-annotation-alignment-description = 尝试对齐注释和链接的位置，会增加处理步骤，默认关闭。

pref-rename-template-fields = { $title } 完整标题 · { $prefix } 标题前缀 · { $short } 短标题 · { $author } 作者 · { $year } 年份 · { $service } 服务 · { $type } 输出类型。{ $count } 取前 5 词。

pref-configure-service = 配置 API
pref-more-outputs = 更多输出选项
pref-request-settings = 请求与处理设置
pref-omni-service-config-hint = 请检查并激活所选服务的配置。
pref-service-config-hint = 请配置并激活此服务的 API Key。已在 Server 配置的可忽略。
pref-dual-input-hint = 常用项用右侧下拉选择。特殊语言码或自定义服务名，写在左侧输入框。
pref-next-output-advanced = 高级输出开关（一般保持默认）
pref-llmapi-title = LLM API 配置管理
pref-llmapi-desc = 在此配置您自行申请的翻译服务 API，双击表格行可快速编辑，激活后即可在上方直接使用。
pref-notice-title = 注意事项
pref-notice-server = 🌷 翻译前请先启动 Server 并保持终端开启；插件与 Server 请一起更新。
pref-notice-github-label = 🌷 GitHub：
pref-notice-gitee-label = 🌷 Gitee：
pref-notice-docs-label = 🌷 文档：
pref-notice-free = 🌷 本插件免费开源，请勿在任何渠道付费购买；QQ 群号与入群口令见仓库主页。

pref-ocrConflict = 强制 OCR 期间暂停增强表格和数学兼容，保留原有设置。仍可使用原生表格文本翻译。

pref-openai-compatible =
    .label = OpenAI 兼容接口
pref-load-error = PDF2zh 的部分设置未能加载。请关闭设置窗口后重新打开。可在「帮助 → 报告错误」中查看详情，无需提交。

pref-hymt-local =
    .label = 腾讯混元 Hy-MT3（本地）
pref-hymt-local-note = 首次翻译会在运行 Server 的电脑上下载约 1.93 GB 到 server/hymt-local/，以后复用。无需 API Key 或 Ollama。支持 CSV 术语表，关闭自动术语提取，不切换在线服务。
pref-hybrid-free-note = 每篇优先使用哔哩哔哩，服务不可用时本篇切换至 Bing。已勾选的 GLM、混元会在 Bing 前尝试。文本可能发往在线服务。仅限本地翻译请单选混元。
pref-index-translate-note = 实验性服务。提取的文本将发送至 Bilibili 公网翻译，无需密钥，默认关闭思考。 建议 3–5 QPS。QPS 或 Pool Size 超过 5 时，两项均取 5 与两项正数设置中的最小值。Pool Size 为 0 时跟随 QPS。

pref-opencode-go-note = 实验性服务。OpenCode Go 面向编程助手，请确认订阅允许文档翻译。使用 Go 专用密钥，可能消耗额度。

pref-pool-local =
    .label = 加入本地混元 Hy-MT3（首次下载约 1.9 GB）
pref-pool-flash =
    .label = 加入 GLM-4.7-Flash（自动使用已启用的智谱 Key）
pref-hymt-rate-note = QPS 默认 10。Pool Size 填 0 自动调速，填正整数指定并发上限。多篇 PDF 共享一个模型，实际并发受可用内存和设备余量限制。免费池最多 3 路。空闲 3 分钟后释放。

pref-changelog = 更新日志与 Server 升级
pref-update-both = 更新插件不会自动更新 Server。请在翻译结束后同步更新两者。
pref-changes-446 = 4.4.6 · 一键配置自动选中当前翻译服务并完整显示 HTTP 422 连接诊断，精简右键菜单并附快捷键提示，段落对照 PDF 支持单栏裁剪，增强 TinyTeX 跨平台准备与 /paper 拖拽体验。
pref-changes-445 = 4.4.5 · 精简设置页，常用输出前移，支持直接配置当前翻译服务。原有设置和功能均保留。
pref-changes-444 = 4.4.4 · OmniPaper 沿用附件命名、源语言、并发和表格翻译设置，支持跳过参考文献。可在 Zotero 中确认重试。
pref-changes-443 = 4.4.3 · OmniPaper 可同时生成单语、双语及段落对照 PDF，支持在 Zotero 内设置请求参数、管理缓存。请同步更新 Server。改进 TeX 字体安装，支持补导缺失译文。
pref-changes-442 = 4.4.2 · OmniPaper 新增免费翻译服务和多语言排版，默认使用宋体。改进 TeX 宏包准备和 Windows 版面分析自检。
pref-changes-441 = 4.4.1 · pdf2zh_next 可选在 arXiv 论文有 LaTeX 源码时优先使用 OmniPaper。默认关闭。
pref-changes-440 = 4.4.0 · 新增 OmniPaper，支持 arXiv 论文原生排版与段落双语对照。请同步更新 Server。
pref-changes-436 = 4.3.6　增强 Hybrid Free 故障切换与 BabelDOC 预热重试，修复原生表格重叠与保留原文模式，优化 DeepSeek Flash 兼容。
pref-changes-435 = 4.3.5　修复 Windows 下 Python 解释器识别问题，优化混元内存保护和翻译前的配置检查。
pref-changes-434 = 4.3.4　支持腾讯混元 Hy-MT3 本地翻译，可将混元和 GLM-4.7-Flash 加入免费池。
pref-changes-433 = 4.3.3　新增 Hybrid Free 免费翻译池，修复 Windows 进度条重复刷屏。
pref-upgrade-guide = 如何更新
pref-all-releases = 完整更新日志

pref-omni-service = OmniPaper 翻译服务

pref-omni-requests = 请求与缓存
pref-omni-timeout = 超时（秒）
pref-omni-retries = 重试次数
pref-omni-rpm = 每分钟请求（0 不限）
pref-omni-tpm = 每分钟 Token（0 不限）
pref-omni-stream = 流式响应
pref-omni-refresh = 查看缓存
pref-omni-clear = 清除所选缓存
pref-quick-shortcut-label = 快速配置弹窗快捷键
pref-quick-shortcut-reset = 恢复默认
pref-quick-shortcut-clear = 禁用
pref-open-quick-config = 打开快速配置
pref-quick-shortcut-note = 默认两键组合 Alt+P（macOS 为 Option+P）。点击输入框后按下任意两键组合（如 Alt+P、Ctrl+E）即可修改，按 Backspace 或点「禁用」可关闭。
pref-omni-bilingual =
    .label = 段落双语对照
pref-omni-font = 中文字体
pref-omni-sans =
    .label = 黑体
pref-omni-serif =
    .label = 宋体（默认）
pref-omni-kai =
    .label = 霞鹜文楷
