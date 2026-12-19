# 常见问题（FAQ）

找不到原因时，可以先看 [按使用阶段查找](./by-stage.md)。排障时请保留原论文，用同一个短样本复测，每次只改一个设置。

::: tip 常见问题提示
1. **使用 AI Agent 自动排查**：复制 [让 Agent 帮你安装与排障](../agent-install.md) 开头的提示词发送给 AI 助手。
2. **译文出现部分段落漏译（保留原文）**：免费服务（`Hybrid Free` / `Bilibili` / `Bing` / `SiliconFlow Free`）极易限流导致失败段落保留原文，**强烈建议换用自己的付费 API**（见 [配置说明](../configuration.md#配置自己的付费-api强烈推荐)）。
:::

## 按问题分类查找

| 遇到的问题 | 查看页面 |
| --- | --- |
| 首次安装，不确定操作步骤 | [快速开始](../quick-start.md) · [让 Agent 帮你安装](../agent-install.md) |
| 启动器报错、缺少 Flask / Python、Windows DLL 失败 | [环境与路径](./environment.md) · [uv 和 Conda](./virtual-env.md) |
| `NetworkError`、端口被占、首次翻译卡 `10/100`、`assets download failed` | [网络与连接](./network.md) |
| 想取消任务、查看进度或导出本次翻译日志 | [进度、取消与任务详情](../progress.md) |
| 没配 API 能用吗、漏翻译、401/403/429、Token 消耗多 | [翻译服务问题](./translation-service.md) |
| `Scanned PDF detected`（扫描件）、排版/公式异常、找不到译文 | [插件与文件功能](./plugin-features.md) · [翻译选项](../translation-options.md) |
| 仍然没解决，准备去群里或 GitHub 提问 | [日志获取与有效提问](./asking-questions.md) |

## 常见报错速查

| 报错关键词 | 常见原因 | 排查入口 |
| --- | --- | --- |
| `NetworkError when attempting to fetch resource` | Server 未运行、端口已自动变化或防火墙拦截 | [网络问题](./network.md) |
| `assets download failed` / 卡在 `10/100` | 首次下载字体/模型受网络影响 | [网络问题](./network.md) |
| `动态链接库 (DLL) 初始化例程失败` | Windows 缺少 VC++ 运行库或旧环境 `onnx` 异常 | [环境配置](./environment.md) |
| `Failed to canonicalize script path` | 安装 `uv` 环境后移动或重命名了 `server` 文件夹 | [虚拟环境](./virtual-env.md) |
| `Cannot locate the Python interpreter` / `No module named 'flask'` | 用了旧启动脚本或连到未装依赖的 Python 环境 | [环境配置](./environment.md) |
| `Scanned PDF detected` | 纯图片扫描件，需先用专业工具做 OCR | [插件功能](./plugin-features.md) |
| 部分段落未翻译（留着英文） | 免费服务限流、API 报错或需开启 JSON 模式 | [翻译服务](./translation-service.md) |
| `API Key is Required` / 401 / 403 | 未激活配置、未在顶部选中服务或 Key/模型有误 | [翻译服务](./translation-service.md) |

---

## 获取更多帮助与 QQ 交流群

- **GitHub Issues**：[提交问题或功能建议](https://github.com/guaguastandup/zotero-pdf2zh/issues)
- **QQ 交流群**（入群口令 **`github`**，建议优先加入 **14 群**，其他群有空位时也可加入）：

| 群 | 群号 | 群 | 群号 |
| --- | --- | --- | --- |
| **14 群（推荐）** | **`1140672119`** | 13 群 | `817752536` |
| 12 群 | `635857533` | 11 群 | `1043819190` |
| 10 群 | `1128045982` | 9 群 | `1108984892` |
| 8 群 | `1093571926` | 7 群 | `930368730` |
| 6 群 | `1083772600` | 5 群 | `1064435415` |
| 4 群 | `443031486` | 3 群 | `1064375380` |
| 2 群 | `897867369` | 1 群 | `971960014` |

::: warning 提问规则（提问前必看）
1. 请先阅读常见问题和群公告，重复提问可能不会得到回复。
2. 提问请附上：**完整任务/启动日志（`.txt`）、Zotero 插件设置截图、报错弹窗截图**以及插件与 Server 版本号。
3. **发送前请务必遮住截图中的 API Key，并删掉日志里的密钥和个人敏感路径！**
:::
