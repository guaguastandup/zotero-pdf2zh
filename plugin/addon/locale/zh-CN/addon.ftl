startup-begin = 插件加载中
startup-finish = 插件已就绪

prefs-title = PDF2zh

prefs-menu-translate = 翻译PDF
prefs-menu-cut = 裁剪PDF
prefs-menu-compare = 双语对照
prefs-menu-crop-compare = 双语对照(裁剪后拼接)

operation-progress-title = PDF2zh
operation-progress-processing = 正在准备请求...
operation-progress-submitting = 正在提交「{ $fileName }」...
operation-progress-accepted = 已提交，正在{ $action }「{ $fileName }」
operation-progress-running = 正在{ $action }「{ $fileName }」{ $suffix }
operation-progress-importing = 服务器已完成，正在导入「{ $fileName }」的附件...
operation-progress-file-done = 「{ $fileName }」已导入
operation-progress-file-cancelled = 「{ $fileName }」已取消
operation-progress-file-failed = 「{ $fileName }」失败：{ $message }
operation-progress-waiting = 等待处理「{ $fileName }」
operation-progress-reconnecting = 与 Server 的连接暂时中断，正在重新检查；任务可能仍在运行
operation-progress-summary = 已处理 { $done }/{ $total } 个文件
operation-action-translate = 翻译
operation-action-crop = 裁剪
operation-action-compare = 生成双语对照
operation-action-crop-compare = 生成裁剪双语对照
operation-batch-progress = 第 { $current }/{ $total } 个：{ $text }
operation-error-translate = 请选择原文 PDF，或选择含原文附件的条目。
operation-error-crop = 请选择原文、单语译文或双语 PDF 进行裁剪。
operation-error-compare = 双语对照需要原文或双语 PDF。请选择其中一种附件。
operation-error-crop-compare = 裁剪后对照需要原文、双语 PDF 或已裁剪的双语 PDF。
operation-error-crop-compare-terminal = 这份 PDF 已经是裁剪后的双语对照。要重新生成，请选择原文或双语附件。
operation-error-compare-terminal = 这份 PDF 已经是双语对照。要重新生成，请选择原文或双语附件。

operation-error-no-selection = 请先选择一个条目或 PDF 附件。
operation-error-wenyi-translate-only = Wenyi 只支持「翻译 PDF」。如需双语文件，请在 Wenyi 设置中开启双语输出。
operation-error-wenyi-key-required = Wenyi 需要 DeepSeek API Key。请在「翻译服务配置」中填写并激活 DeepSeek 配置。
operation-error-unknown = 操作失败，未收到错误原因。请查看 Server 日志。
operation-error-single-file = 处理「{ $fileName }」时出错

    { $message }
operation-batch-started = 已开始处理 { $count } 个文件，请稍候
operation-batch-completed =
    { $kind ->
        [cancelled] 处理结束。成功 { $succeeded } 个，失败 { $failed } 个，已取消 { $cancelled } 个
        [failed] 处理失败。失败 { $failed } 个
        [mixed] 处理结束。成功 { $succeeded } 个，失败 { $failed } 个
       *[success] 全部完成。成功 { $succeeded } 个
    }
operation-error-no-output-selected = 请在 PDF2zh 设置的「默认生成文件」中至少勾选一种 PDF，再开始翻译。
operation-error-no-files = Server 没有返回可导入的文件。请先检查任务记录和输出目录。
operation-error-completed-no-files = Server 已标记任务完成，但没有返回文件。请先检查输出目录，确认结果后再决定是否重新翻译。
operation-table-native-fallback = 当前 Server 不支持所选的增强表格模式。本次使用普通表格翻译。
operation-error-partial-attachments = 已导入 { $attached }/{ $total } 个附件。请在 Server 输出目录中检查其余文件。
operation-reference-native-fallback = 当前 Server 不支持跳过参考文献，本次会正常翻译参考文献。

operation-error-no-attachments = 没有附件导入 Zotero。请先检查 Server 输出目录，找到文件后可手动添加。
operation-error-no-attachment = 所选条目没有可用的 PDF 附件。请先添加 PDF，或直接选择 PDF 附件。
operation-error-not-pdf = 当前附件格式无法处理。请直接选择要处理的 PDF 附件。
operation-error-source-missing = 本机找不到原文 PDF。请先在 Zotero 中打开附件，等待同步下载，或重新链接本地文件。
operation-error-source-read = 原文 PDF 无法读取，文件尚未提交。请确认 Zotero 能打开它。

    原始错误：{ $detail }
operation-error-no-task-id = Server 已接收请求，但没有返回任务编号。请先在 Server 中查看任务状态，以免重复提交。
operation-error-task-missing = Server 中找不到已提交的任务，服务可能已重启。请先检查任务日志和输出目录，再决定是否重新翻译，以免重复计费。
operation-error-wait-timeout = 等待 Server 返回结果超时。任务可能仍在运行，请先查看 Server 的任务列表。
operation-error-task-pending = 任务还在运行，结果尚未返回。请在 Server 中查看进度。
operation-error-flash-server = 当前 Server 无法控制 deepseek-flash 的思考设置，翻译尚未提交。请使用支持该功能的 Server，再试一次。
operation-error-result-empty = Server 返回的「{ $fileName }」是空文件。请先检查其输出目录中的文件。
operation-error-result-invalid = Server 返回的「{ $fileName }」无法作为 PDF 导入。请先打开 Server 输出目录中的文件确认是否完整。

    原始错误：{ $detail }
operation-error-import-no-item = Zotero 未创建附件。
operation-error-import-file = Zotero 无法导入「{ $fileName }」。请检查条目所在文库的写入权限，或从 Server 输出目录手动添加。

    原始错误：{ $detail }
operation-error-detail-truncated = 提示只显示部分细节，完整错误见 Zotero 调试日志。

server-error-missing-address-title = 请先填写 PDF2zh Server 地址
server-error-missing-address-help = 打开 Zotero 设置 → PDF2zh，在「Python Server IP」中填写地址，例如 http://localhost:8890。
server-error-invalid-address-title = PDF2zh Server 地址格式有误
server-error-invalid-address-help = 请填写以 http:// 或 https:// 开头的 Server 地址，例如 http://localhost:8890。
server-error-unreachable-title = 无法连接 PDF2zh Server
server-error-unreachable-help = 本机部署请确认 Server 已启动。远程部署请核对地址和网络。然后在 PDF2zh 设置中点「测试连接」。
server-error-timeout-title = PDF2zh Server 响应超时
server-error-timeout-help = 请确认 Server 仍在运行。使用远程 Server 时，请同时检查网络。
server-error-unexpected-response-title = 未收到有效的 PDF2zh Server 响应
server-error-unexpected-response-help = 请核对「Python Server IP」是否指向 PDF2zh Server。地址正确时，请检查插件和 Server 版本是否配套。
server-error-access-denied-title = Server 拒绝访问
server-error-access-denied-help = 请检查 Server 或反向代理的访问权限。共享服务可联系管理员。
server-error-file-too-large-title = 上传的 PDF 超过大小限制
server-error-file-too-large-help = 请使用较小的 PDF，或请管理员调整 Server 或代理的上传上限。
server-error-file-missing-title = Server 上找不到结果文件
server-error-file-missing-help = 请检查 Server 输出目录中文件是否被移动或清理。找到文件后可手动导入 Zotero。
server-error-http-title = Server 请求失败（HTTP { $status }）
server-error-http-help = 请查看 Server 日志。使用共享服务时，可以把此提示提供给管理员。
server-error-phase-check = 文件尚未提交。
server-error-phase-submit = 无法确认任务是否已提交。请先查看 Server 任务列表，再决定是否重试。
server-error-phase-poll = 任务已提交，可能仍在运行。恢复连接后请先查看任务列表。
server-error-phase-download = 任务已返回结果。请先检查 Server 输出目录，再尝试导入。
server-error-phase-rejected = 本次上传被 Server 或代理拒绝。
server-error-details = 技术信息：{ $detail }

glossary-no-file = 未选择术语表
glossary-picker = 选择自定义术语表 CSV
glossary-error-format = 请选择非空的 CSV 术语表。
glossary-error-read = 无法读取术语表。请在插件设置中重新选择 UTF-8 编码的 CSV。
glossary-error-size = 术语表大小不能超过 1 MiB。
glossary-error-server = 当前 Server 不支持自定义术语表。请连接支持该功能的 Server，或清除已选术语表。
operation-error-wenyi-server = 这个 Server 不支持 Wenyi。请连接支持 Wenyi 的 Server，或在插件设置中切换翻译引擎。
glossary-template-saved = 模板已保存：{$path}，填好术语后回到插件设置上传即可。
glossary-template-failed = 模板保存失败：{$error}

custom-service-server-required = 当前 Server 无法使用这项自定义模型配置。请更新 Server，或切换到预设服务商。

# Server progress and warnings
stage-start = 正在初始化…
stage-queue = 排队中，前方还有 { $count } 个任务
stage-install = 正在安装翻译引擎，可能需要几分钟。
stage-repair = 正在修复翻译引擎环境…
stage-download = 正在下载首次翻译所需资源，耗时取决于网络。请保持 Server 窗口打开。
stage-check = 正在检查首次翻译所需资源。请保持 Server 窗口打开。
stage-parse = 正在解析 PDF 版面…
stage-glossary = 正在自动提取全文术语表…
stage-layout = 正在转换双语页面布局…
stage-crop = 正在裁剪页面…
stage-compare = 正在拼接双语对照…
stage-running = 处理中…
warning-saved-key = 插件未发送 { $service } 的密钥，Server 将复用已保存的密钥，可能产生费用。请检查 API 配置。

# Settings dialog
settings-invalidFont = 请选择 .ttf、.otf、.woff 或 .woff2 字体。
settings-colService = 服务
settings-colModel = 模型
settings-colApiUrl = API URL
settings-colApiKey = API Key
settings-colActivate = 激活
settings-colExtraData = 额外参数
settings-connectionTitle = Server 连接检查
settings-checking = 正在检查 Server 连接…
settings-successLine = ✓ 已连接到 Server { $version }
settings-synced = 已自动从 { $url } 同步新地址

# LLM API editor
editor-windowTitle = LLM API 配置编辑器
editor-serviceName = LLM 服务名称
editor-servicePlaceholder = 选择或输入服务（如 deepseek）
editor-deleteCustomService = 删除自定义服务
editor-modelName = 模型名称
editor-modelPlaceholder = 选择或输入模型（如 deepseek-flash）
editor-deleteCustomModel = 删除自定义模型
editor-apiKey = API Key
editor-showApiKey = 显示 API Key
editor-hideApiKey = 隐藏 API Key
editor-deleteApiKey = 删除 API Key 记录
editor-baseUrl = Base URL
editor-deleteCustomUrl = 删除自定义 URL
editor-activate = 激活该配置并停用同一服务的其他配置
editor-extraParams = 额外参数
editor-addParam = + 添加参数
editor-zhipuFree = GLM-4.7-Flash 免费。登录智谱创建 API Key，填入后激活并保存。其他模型不一定免费。
editor-getApiKey = 注册 / 获取智谱 API Key
editor-customServiceChoice = 自定义（请自行输入名称）
editor-customServiceHint = 名称可自定。请填写 OpenAI 兼容服务的模型、API Key 和 Base URL。额外参数使用 OpenAI 兼容格式。
editor-modelList = 查看支持的模型列表
editor-cancel = 取消
editor-save = 保存
editor-editTitle = 编辑 LLM API 配置
editor-addTitle = 添加新的 LLM API 配置
editor-parameterName = 参数名
editor-parameterValue = 参数值
editor-selectPlaceholder = 请选择…
editor-openModelList = 打开模型列表
editor-deleteRecord = 删除此记录
editor-cannotDelete = 无法删除
editor-confirmDeleteService = 确定删除服务 { $value } 的历史记录吗？
editor-deepseekThinkingModeTitle = 思考模式（默认关闭以控制费用）
editor-deepseekReasoningEffortTitle = 思考强度（仅在思考模式开启时生效）
editor-deprecatedDeepSeekModel = 请选择 DeepSeek V4 模型，如 deepseek-flash。无法保存为 deepseek-chat 或 deepseek-reasoner。
editor-deepseekNonFlashSpellingAlert = 无法确认模型支持思考控制。请核对完整模型名，如 deepseek-flash 或 deepseek-v4-flash。
editor-deepseekThinkingCompatWarning = 无法确认 Server 支持控制 deepseek-flash 的思考设置，可能产生额外费用。点「确定」改用 deepseek-v4-flash 并保存，点「取消」继续编辑。
editor-extraFieldsHint = 可从下拉列表选择或自定义参数，留空使用默认值。支持的字段有 { $value }。
editor-customServiceModelRequired = 请填写自定义服务的模型名称。
editor-customServiceUrlInvalid = 请输入以 http:// 或 https:// 开头的 API URL。密钥请单独填写。
editor-extraFieldsHintEmpty = 没有预置字段，可自行输入。
editor-extraFieldUnset = 未设置（使用默认值）
editor-selectExtraField = 选择字段…
editor-customExtraField = 自定义…
editor-fetchModels = 获取模型列表
editor-fetching = 正在获取模型…
editor-fetched = 已获取 { $value } 个模型，默认模型仍保留。
editor-noModels = 未识别到模型列表
editor-baseUrlRequired = 请先填写 Base URL
editor-apiKeyRequired = 请填写 API Key
editor-modelRequired = 请先选择或填写模型名称
editor-failed = 获取失败。{ $value }
editor-testConn = 测试连接
editor-testingConn = 正在测试连接…
editor-testOk = ✓ 连接正常 ({ $value } ms)
editor-testOkTrailingWarning = ✓ 连接正常 ({ $value } ms)。建议移除 Base URL 末尾的 /chat/completions。
editor-testSkipped = 无需测试，保存后可通过翻译验证
editor-testAuthFailed = 认证失败 (401)。请核对 API Key 和服务商。
editor-testQuotaFailed = 余额或额度不足 (402)。请检查服务商账户。
editor-testRateLimit = 请求受限 (429)。请检查额度或调低 QPS。
editor-testModelNotFound = 模型 { $value } 不可用。请核对名称和权限。
editor-testOllamaMissingModel = Ollama 已连接，模型尚未下载。请运行 ollama pull { $value }
editor-testOllamaOffline = 请检查 Ollama 是否运行且端口一致。
editor-testHtmlEndpoint = Base URL 返回网页而非 API，请检查地址（通常以 /v1 结尾）。
editor-testInvalidUrl = Base URL 必须以 http:// 或 https:// 开头
editor-testNetworkFailed = 连接失败，仍可保存。{ $value }
editor-testAdvisoryHint = 无论测试结果如何，都可以保存配置。
editor-legacyModel = 已将 { $value } 迁移为 deepseek-v4-flash。思考模式默认关闭，已有设置保持不变。
editor-unsupported = 服务商可能不支持获取列表，默认模型仍保留。
editor-disabled = 关闭
editor-enabled = 开启
editor-low = 低
editor-high = 高
editor-max = 最大
editor-timeout = 超时秒数
editor-temperature = 温度
editor-reasoning = 推理强度（部分模型支持 none）
editor-json = JSON 模式（默认关闭）
editor-sendTemperature = 发送 temperature
editor-sendReasoning = 发送推理强度
editor-maxTokens = 最大预测 token 数
editor-apiVersion = API 版本
editor-thinking = 启用思考
editor-sendThinking = 发送思考参数
editor-thinkingMode = 思考模式
editor-thinkingEffort = 思考强度
editor-domain = 领域提示

# Translation errors
engine-ASSET_PREPARATION_FAILED-title = 首次翻译所需资源尚未准备完成。
engine-ASSET_PREPARATION_FAILED-hint = 请稍后重试；若仍失败，打开本次任务日志检查资源下载。
engine-PDF_UNREADABLE_TEXT-title = 这份 PDF 的文字无法提取。
engine-PDF_UNREADABLE_TEXT-hint = 请换一份可选中文字的 PDF，或先做 OCR 再翻译。
engine-PDF_ALREADY_TRANSLATED-title = 这份 PDF 已经是翻译生成的文档，不能再次作为原文直接翻译。
engine-PDF_ALREADY_TRANSLATED-hint = 请在 Zotero 中选中原始外文 PDF 附件后再执行翻译。
engine-PDF_ENCRYPTED_OR_CORRUPTED-title = 这份 PDF 受密码保护或文件结构已损坏，无法读取。
engine-PDF_ENCRYPTED_OR_CORRUPTED-hint = 请先解除 PDF 密码限制（或重新下载/导出完整的 PDF 文件）后再试。
engine-BITSTRING_INCOMPATIBLE-title = 翻译引擎无法加载 bitstring。
engine-BITSTRING_INCOMPATIBLE-hint = 在 Server 目录运行 python manage_packages.py doctor，检查引擎环境。
engine-API_QUOTA_EXCEEDED-title = 当前翻译服务账户余额不足或免费额度已用尽。
engine-API_QUOTA_EXCEEDED-hint = 请前往对应模型服务商控制台检查账户余额/额度，或在插件设置中切换其他可用的翻译服务。
engine-API_RATE_LIMIT-title = 模型服务商限制了这次请求（HTTP 429 / 限流）。
engine-API_RATE_LIMIT-hint = 先检查服务商额度。额度充足时，降低 QPS 或并行任务数后再试。
engine-API_KEY_MISSING-title = 翻译引擎未收到当前服务的 API Key。
engine-API_KEY_MISSING-hint = 请打开 Zotero 设置 → PDF2zh → LLM API 配置，填写当前翻译服务的 API Key 并激活配置。若已填写，请确认选中了对应服务；OpenAI 兼容接口应填写实际服务商的 Key，无需申请 OpenAI 官方 Key。
engine-API_CONFIG_MISSING-title = 当前所选翻译服务缺少必填配置（如 API Key 或本地服务地址）。
engine-API_CONFIG_MISSING-hint = 请在 Zotero 插件设置的「LLM API 配置」中补全对应服务的 API Key / URL，并确认已勾选「激活」。
engine-API_AUTH_FAILED-title = 模型服务商拒绝了 API 认证。
engine-API_AUTH_FAILED-hint = 在「翻译服务配置」中核对当前服务商、API Key 和所选模型的权限。
engine-API_MODEL_NOT_FOUND-title = 所填写的模型名称不存在，或当前账号无权调用该模型。
engine-API_MODEL_NOT_FOUND-hint = 请在「LLM API 配置」中核对模型名称拼写（可在编辑弹窗点击「获取模型列表」或「测试连接」验证）。
engine-API_ENDPOINT_INVALID-title = 翻译接口地址（Base URL）格式不正确或返回了非 API 网页。
engine-API_ENDPOINT_INVALID-hint = 请检查「LLM API 配置」中的 Base URL（通常以 /v1 结尾，不要填写控制台网页链接，末尾也不要多加 /chat/completions）。
engine-API_CONTENT_FILTERED-title = 文档中部分段落触发了模型服务商的内容安全审核。
engine-API_CONTENT_FILTERED-hint = 可尝试在插件设置中切换其他翻译服务或模型（如本地模型或其他服务商）后重新翻译。
engine-LOCAL_SERVICE_UNREACHABLE-title = 无法连接本地模型服务（如 Ollama / XInference 未启动）。
engine-LOCAL_SERVICE_UNREACHABLE-hint = 请确认本地 Ollama 或推理服务已在后台启动，且端口与「LLM API 配置」中的 Base URL 一致。
engine-NETWORK_CONNECTION_FAILED-title = 连接翻译服务或下载资源时网络中断（代理 / SSL / 连接超时）。
engine-NETWORK_CONNECTION_FAILED-hint = 若开启了系统代理或 VPN，请尝试切换规则或关闭代理后重试；国内首次运行建议保持镜像加速开启。
engine-DISK_OR_FILE_LOCKED-title = 无法写入翻译结果文件（磁盘空间不足或文件正被其他程序占用）。
engine-DISK_OR_FILE_LOCKED-hint = 请先关闭外部 PDF 阅读器中打开的同名文件，并检查磁盘剩余空间后重试。
engine-PDF_RESOURCE_LIMIT-title = 这份 PDF 内部对象或页面结构过于复杂，超出了引擎解析资源上限。
engine-PDF_RESOURCE_LIMIT-hint = 建议先用 PDF 阅读器「打印为新 PDF」重新保存，或拆分为较短分卷后再翻译。
engine-ENGINE_SUBPROCESS_CRASHED-title = 翻译引擎子进程意外崩溃或通信中断（常见于内存不足或安全软件拦截）。
engine-ENGINE_SUBPROCESS_CRASHED-hint = 请先关闭部分占用内存的程序、检查杀毒软件是否拦截，或点击网页端「查看运行日志」定位原因。
engine-LEGACY_TENCENT_SDK_INCOMPATIBLE-title = 旧版 pdf2zh 的腾讯云翻译 SDK 不兼容。
engine-LEGACY_TENCENT_SDK_INCOMPATIBLE-hint = 在 Server 目录运行 python manage_packages.py doctor，检查旧版引擎环境。
engine-detail = 原始错误：
engine-fingerprint = 错误指纹
engine-exit = 翻译引擎异常退出，当前信息不足以确定原因。请点击「打开网页日志与自检」，找到本次失败任务并复制脱敏日志。
engine-unknown = 翻译失败。请查看任务日志或复制错误信息。
dialog-close = 关闭
dialog-copy = 复制错误信息
dialog-open = 打开网页日志与自检

stage-translating = 翻译中 { $current }/{ $total }
progress-details = 任务详情
progress-collapse = 收起详情
progress-monitor = 打开网页日志
progress-cancel = 取消当前文件
progress-cancelling = 正在取消，请等待确认…
progress-too-late = 正在保存或已结束，无法取消
progress-cancel-error = 未能确认取消，请查看网页日志
progress-elapsed = 已用时 { $time }
progress-wait = 仍在等待引擎更新
effect-references = 参考文献
effect-tables = 增强表格
effect-math = 数学兼容
effect-references-applied = 保留 { $count } 个片段
effect-tables-applied = 选中 { $count } 个文本单元，整表保留 { $preserved } 个
effect-math-applied = 保护 { $count } 处变量，调整 { $rules } 条线，扩展 { $fonts } 个字体模式
effect-none = 未匹配到适用内容
effect-native = 本次使用引擎原生处理
effect-ocr = 检测到 OCR 或扫描件，未启用增强处理
effect-fuse = 疑似误判，已按原文档正常翻译
effect-rotated = 页面旋转或裁剪，未跳过
effect-unknown = 引擎未返回处理详情
stage-output = 正在生成译文文件…
