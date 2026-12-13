# 常见问题

找不到原因时，先看[哪一步出了问题](./by-stage.md)。请保留原论文，用同一个短样本复测，每次只改一个设置。

| 现象 | 从哪里看起 |
| --- | --- |
| 第一次安装，不确定需要哪些文件 | [快速开始](../quick-start.md) · [让 Agent 帮忙](../agent-install.md) |
| 启动器报错、缺少 Python 模块或 DLL | [环境与路径](./environment.md) · [uv 和 Conda](./virtual-env.md) |
| 提示服务已在运行、端口占用、资源下载反复重试 | [网络与连接](./network.md) |
| 想取消一篇，或进度很久没有变化 | [任务进度与网页日志](../progress.md) |
| 缺少密钥、模型不可用、余额或限速 | [翻译服务](./translation-service.md) |
| 找不到译文、扫描件失败、排版不理想 | [插件与文件](./plugin-features.md) · [翻译选项](../translation-options.md) |
| 需要提交问题 | [提取任务日志和隐私检查](./asking-questions.md) |

## 🔍 常见错误码速查

| 错误信息 | 可能原因 | 解决方案 |
|----------|----------|----------|
| `NetworkError` | 端口占用或防火墙 | [网络问题](./network.md) |
| `DLL initialization failed` | 缺少 VC++ 运行库 | [环境配置问题](./environment.md) |
| `Failed to canonicalize` | 虚拟环境路径问题 | [虚拟环境问题](./virtual-env.md) |
| `Scanned PDF detected` | 需要先 OCR 处理 | [插件功能问题](./plugin-features.md) |
| `API Key is Required` | 未配置或未激活 API | [翻译服务问题](./translation-service.md) |

---

## 获取更多帮助

- 💬 [GitHub Issues](https://github.com/guaguastandup/zotero-pdf2zh/issues)
- 👥 在 [仓库 README 的 QQ 群信息](https://github.com/guaguastandup/zotero-pdf2zh#community) 查看目前可加入的群和入群口令。

::: warning 提问规则
确保已经阅读过 issue 区和常见问题文档，重复问题不会得到回复。
确定问题为新问题后，将终端报错复制到 txt 文件，并截图 Zotero 插件设置端配置。
:::
