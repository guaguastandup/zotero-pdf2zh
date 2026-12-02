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
operation-progress-summary = 正在处理 { $done }/{ $total } 个文件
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
operation-error-babeldoc-compare = pdf2zh 1.x 的 BabelDOC 模式无法直接生成左右对照文件。要生成直接左右对照，请关闭 BabelDOC。要继续使用 BabelDOC，请改选其他产物，例如单语译文。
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
