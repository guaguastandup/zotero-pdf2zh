# 附件标题与 Zotero 文件重命名

PDF2zh 的“翻译后重命名附件标题”控制条目列表中的附件标题；Zotero 的“文件重命名”控制磁盘文件名。这是两个独立概念。勾选 Zotero 的“在条目列表中显示附件文件名”时，看到的也不再是插件生成的标题。

## 插件模板

`{type}` 可区分单语译文（`mono`）、左右对照（`dual`）和 OmniPaper 段落双语（`bilingual`）。

例如 `{author}-{year}-{titlePrefix}[$5]-{service}-{type}`。`{author}` 与 `{firstCreator}` 相同，直接使用 Zotero 的作者摘要，可包含多人作者，不保证只返回第一位作者。作者缺失时为空；自己写入的连字符等分隔符仍保留。

`{titlePrefix}` 不指定数量时沿用此前保存的词数，初始值为 20；显式的 `[$5]` 始终取前 5 词。按空白分词，没有空格的中文标题完整保留。字段名区分大小写，使用 `{shortTitle}`、`{titlePrefix}`，不支持下划线写法。未知字段和非法数量保留原文，暂不提供输入错误提示。

## 与 Zotero 规则兼容的方向

Zotero 使用双花括号，如 <code v-pre>{{ firstCreator suffix=" - " }}{{ year suffix=" - " }}{{ title truncate="100" }}</code>，其中 truncate 按字符截断，与插件按词截取不同。当前插件没有实现这套语法，不能直接粘贴互用。

推荐后续独立增加“Zotero 模板”模式及预览弹窗：普通书目字段交由 Zotero 原生接口解析，service/type 由插件提供，保留现有单花括号模式。必须先验证支持的 Zotero 版本、非法模板处理、文件名字符清理和多次翻译的唯一性；不要替换全局规则或拦截其他附件的命名。

现有原生 getFileBaseNameFromItem 接口接受模板和 attachmentTitle，没有任意 service/type 变量注入参数。新版原生规则有 attachmentTitle 变量，但不能据此承诺所有旧版均可用。把字段写进父条目的 Extra 也不合适：同一文献可能同时有不同服务、Mono/Dual 等多个译文，信息属于各个翻译附件。持久化方案需另行设计，当前不写入这些元数据。

[Zotero 官方文件重命名文档](https://www.zotero.org/support/file_renaming) · [原生接口源码](https://github.com/zotero/zotero/blob/main/chrome/content/zotero/xpcom/attachments.js)
