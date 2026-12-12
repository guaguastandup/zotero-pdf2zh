# 功能对照与语言支持

在 Zotero 里直接配置翻译，选 **Zotero PDF2zh**。需要脱离 Zotero 拖入 PDF、批量预检或查看历史记录，选 **Omni Translate**。两个项目各自提供插件和本地服务，请按项目配套安装。

## 对照当前源码

| 功能 | Zotero PDF2zh | Omni Translate |
| --- | --- | --- |
| 翻译入口 | Zotero 右键菜单 | 桌面 App 或 Zotero 右键菜单 |
| 语言、API 和输出设置 | Zotero 的 PDF2zh 设置 | App 的翻译设置，插件读取 App 配置 |
| PDF 输出 | Mono、Dual、裁剪和对照 | 同左 |
| pdf2zh_next | 自定义 CSV 术语表、跳过缓存、表格翻译、增强表格、数学公式兼容、跳过参考文献 | 同左 |
| DeepSeek 思考 | 关闭或启用后选择 low、high、max | 同左 |
| 其他引擎 | 支持文译 Wenyi | 支持 MinerU 转 Markdown |
| `pdf2zh_next` 运行环境 | Server 默认托管，使用 BabelDOC 0.8.2 | 桌面 App 内置，锁定 BabelDOC 0.8.2 |

两边的当前源码都使用 `pdf2zh-next 2.10.2`，并保留 BabelDOC 0.7.1 的排版适配。已发布的 PDF2zh 4.2.0 仍使用 0.7.1。Omni 用户请随桌面 App 更新引擎，单独更新 Zotero 插件不会替换内置环境。

启用增强表格前先勾选翻译表格文本。参考文献和公式处理属于实验功能，建议先试译一页有代表性的内容。

文字可以选中的 PDF 可保留自动 OCR。使用增强表格时，请关闭强制 OCR。若自动检测到扫描页并启用 OCR，表格会沿用引擎原有的处理方式。

## 让两边的附件标题一致

在自定义标题模板中填入 `{author}-{year}-{titlePrefix}[$5]-{service}-{type}`。其中 `{author}` 与 `{firstCreator}` 均为 Zotero 的作者摘要。`[$5]` 只对紧邻的标题前缀生效，按空白取前 5 个词，无空格的标题完整保留。省略数量时沿用各自保存的词数，初始值为 PDF2zh 20 词、Omni 6 词。服务名称和双语类型的显示可能随项目和排版方式变化。这些规则修改附件标题，磁盘文件名仍由 Zotero 管理。

## 界面语言和翻译语言

两套 Zotero 插件提供简体中文、英语、法语、日语和韩语。Omni 桌面翻译界面提供这五种语言，PDF2zh Server 监控页提供中英文。文档站提供中英文，首次访问首页时按浏览器语言选择，点击语言菜单可切换当前页。翻译目标语言需在翻译设置里选择。第三方引擎输出和部分底层日志保留原文。

[安装](./installation.md) · [翻译选项](./translation-options.md) · [按阶段排障](./faq/by-stage.md)
