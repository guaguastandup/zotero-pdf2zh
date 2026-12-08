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
pref-rename-example-shortTitle = 例如：LLM Survey-siliconflowfree-mono
pref-rename-example-shortTitleOrPrefix = 优先使用短标题；缺失时按上方词数截取，例如 { $prefix }-siliconflowfree-mono。
pref-rename-example-titlePrefix = 例如：{ $prefix }-2024-siliconflowfree-mono
pref-rename-example-fullTitle = 例如：A Survey of Large Language Models-siliconflowfree-mono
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

pref-glossary-file-choose = 选择术语表 CSV…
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
pref-ignoreCache      = 跳过翻译缓存（重新请求翻译服务，会产生额外费用，默认关闭）

pref-mathCompatibility = 数学公式兼容（实验性，改善部分根号、变量和分数线）

pref-wenyi-book-understanding-description = 先分析全文以提供上下文；会增加模型调用、Token 消耗和等待时间，默认关闭。
pref-wenyi-translation-mode-description = 生成多份译稿再综合润色，并联动开启译文润色；会明显增加 Token 消耗和耗时，默认关闭。
pref-wenyi-polish-description = 对初步译文再进行润色，需要额外模型调用，默认关闭。
pref-wenyi-review-description = 翻译后再次检查全文，可能进行多轮修订；长文档可能耗时较长，默认关闭。
pref-wenyi-annotation-alignment-description = 尝试对齐注释和链接的位置，会增加处理步骤，默认关闭。

pref-rename-template-fields = { $title } 完整标题 · { $prefix } 标题前缀 · { $short } 短标题 · { $author } 作者 · { $year } 年份 · { $service } 服务 · { $type } 输出类型。{ $count } 取前 5 词。

pref-service-config-hint = 请在下方「LLM API 配置管理」中填写此服务的 API Key 并激活；已在 Server 配置的可忽略。
