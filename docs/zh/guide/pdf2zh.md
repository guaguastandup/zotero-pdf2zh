# PDF2ZH（旧版 1.x 引擎）

`PDF2ZH`（`pdf2zh` 1.x）是基于 [Byaidu/PDFMathTranslate](https://github.com/Byaidu/PDFMathTranslate) 的经典旧版引擎。上游项目现已转向 `PDFMathTranslate-next`，旧版 1.x 不再活跃维护，仅作为兼容选项保留。

> 大多数用户请优先使用主力引擎 [PDF2ZH Next](./pdf2zh-next.md)。

---

## 什么时候需要选择 PDF2ZH（1.x）？

仅在以下场景建议切换为 `pdf2zh`：

1. **需要自定义中文字体**：旧版支持直接上传本地 `.ttf` / `.otf` 字体文件（如霞鹜文楷、思源宋体等），目前 `PDF2ZH Next` 暂不支持指定任意本地字体路径。
2. **依赖 1.x 独有的传统翻译服务**：旧版内置了部分传统机翻与小众接口。
3. **个别旧 PDF 的备选方案**：极少数特殊版式 PDF 在 2.x 渲染不理想时，可切换 1.x 对照尝试。

---

## 与 PDF2ZH Next 的主要区别

| 对比项 | `PDF2ZH`（旧版 1.x） | `PDF2ZH Next`（推荐 2.x） |
| --- | --- | --- |
| **维护状态** | 停止活跃维护，仅兼容保留 | **持续更新维护** |
| **翻译速度** | 较快 | 适中 |
| **本地自定义字体** | 支持（上传 `.ttf` / `.otf`） | 不支持 |
| **双语模式** | 原文与译文交替分页（TB） | 支持同页左右对照（LR）与交替分页（TB） |
| **术语表 / 表格 / 跳参考文献 / 公式兼容** | 不支持 | **全部支持** |
| **本地混元 / Hybrid Free** | 不支持 | **支持** |
| **配置文件** | `server/config/config.json` | `server/config/config.toml` |

---

## 专属配置项说明

在 Zotero **设置 → PDF2zh** 中将「翻译引擎」切换为 `pdf2zh` 后，会显示以下 1.x 专属选项：

- **翻译线程数**：控制并发线程数（默认 `4`）。使用 Bing 等易限流服务时建议调至 `2` 及以下。
- **上传字体文件**：点击 `Browse...` 选择本机的 `.ttf` 或 `.otf` 字体文件（点 `清除` 恢复默认）。
  - 注意：**远程部署 Server 时**无法在 Zotero 中直接指定客户端本地路径，需要到服务端手动编辑 `server/config/config.json` 中的 `NOTO_FONT_PATH` 字段。
- **跳过字体子集化**：默认关闭。仅当译文出现缺字、乱码或渲染失败时尝试开启（生成 PDF 体积会明显变大）。
- **启用 BabelDOC（实验性）**：默认关闭。如需体验完整的 BabelDOC 能力，建议直接切换到 [PDF2ZH Next](./pdf2zh-next.md)。

---

## 虚拟环境隔离说明

旧版 `pdf2zh==1.9.11` 与新版 `pdf2zh_next` 所需的 `PyMuPDF` 版本不兼容，因此 Server 会为它维护独立的虚拟环境 `zotero-pdf2zh-venv`：

- 请勿在 `--enable_venv=False`（关闭托管虚拟环境）模式下同时混装 1.x 与 2.x 依赖。
- 平时使用默认托管环境即可，两个引擎的虚拟环境互不干扰。

## 相关文档

- 🌟 [主力推荐：PDF2ZH Next 引擎指南](./pdf2zh-next.md)
- 📖 [文译（Wenyi）引擎指南](./wenyi.md)
- 🔑 [配置说明与付费 API 推荐](./configuration.md)
