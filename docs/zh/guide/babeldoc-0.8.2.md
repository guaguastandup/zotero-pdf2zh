# BabelDOC 0.8.2 适配

4.3.0 可在[任务详情](./progress.md)核对参考文献、表格和数学兼容的处理结果。

4.3.0 的托管环境面向 **Python 3.12 + pdf2zh_next 2.10.2 + BabelDOC 0.8.2 + PyMuPDF 1.28.2**。已经发布的 4.2.0 安装包仍以 BabelDOC 0.7.1 为基线；更新文档不会改变旧安装包中的代码。

## 安装与更新

新安装继续使用完整解压目录里的 `Start-Server-Windows.cmd`、`Start-Server-macOS.command` 或 `Start-Server-Linux.desktop`。已有用户先更新 Server 源码，再在 Server 目录运行：

```sh
python update_packages.py --engine pdf2zh_next
python manage_packages.py status --engine pdf2zh_next
```

沿用启动 Server 的 Python 环境执行命令。插件版本、Server 源码和已安装的翻译环境是三个不同层次；只更新插件不会更换 BabelDOC。

pdf2zh-next 2.10.2 的上游依赖声明仍要求 `BabelDOC<0.8.0`。为安装这个明确组合，安装器先解析和安装 next 2.10.2 / BabelDOC 0.7.1 的完整依赖，再安装 BabelDOC 0.8.2 及其依赖。依赖检查仅豁免这一条已知版本声明冲突，其他冲突仍报错。不要把此兼容处理推广为任意版本可强制安装，也不要对整个环境使用 `--no-deps`。

普通 `pip check` 可能仍报告这条上游声明冲突；不要据此反复降级或重装。先核对上面的实际版本和 Server 自检结果。Windows 独立 exe 与关闭托管环境的安装不会由此自动升级；旧 pdf2zh 和 Wenyi 仍使用各自环境。

## 资源预热

托管 Server 启动后，会在后台准备默认 pdf2zh_next 环境并运行 BabelDOC warmup。首个翻译任务等待同一准备过程。已有完整资源先在本地校验，缺失或损坏时才联网下载；预热不需要 PDF、API Key，也不会产生翻译 API 调用。

> 正在下载首次翻译所需资源，耗时取决于网络。请保持 Server 窗口打开。

资源准备失败不会关闭 Server。查看该次资源错误，恢复网络后可再次提交任务；不要为了下载资源开启 debug 或反复翻译整篇论文。Python 依赖镜像和 BabelDOC 资源下载是不同步骤。

## 翻译选项

- **参考文献列表跳过**：使用对应版本的布局适配，仍依赖保守的参考文献区域识别，建议用少量页面检查。
- **数学公式兼容**：保留字体、变量和短线的有限兼容处理。BabelDOC 自身也更新了公式规则，这不等于所有公式均可修复。
- **表格处理**：沿用独立的原生布局适配。可靠识别和归属文字的单元格可以翻译；复杂合并格、图像和歧义区域仍可能保留原文。与旧版智能分组不完全等价。
- **OCR**：0.8.2 默认自动处理已有 OCR 文字层；强制 OCR 与自动 OCR 同时开启时，强制优先。在 4.3.0 中明确关闭两项时，Server 会跳过扫描件检测。纯图片扫描件仍需先用其他 OCR 工具生成文字层。

4.3.0 在 BabelDOC 0.7.1 和 0.8.2 下均允许自动 OCR 与数学兼容、增强表格配合使用。遇到 OCR 文字层或大幅扫描图时可能沿用原生排版。4.3.0 开启强制 OCR 后会暂停增强表格和数学兼容，保留已有偏好，仍可使用原生表格文本翻译。

其他版本不能仅靠扩大白名单视为兼容。先用默认设置完成一页翻译，再按需逐项比较实验性选项。

## 验证边界

自动化回归、离线标记译文及本地模拟接口可以验证配置传递和 PDF 处理流程，不能代替模型译文质量或用户实际 Windows/Linux 环境验收。发布前仍应在 Zotero 中核对单语、双语、参考文献、表格和数学样本，以及首次下载和已有缓存两种启动状态。

相关说明：[安装](./installation.md) · [环境更新](./package-update.md) · [翻译选项](./translation-options.md) · [BabelDOC 公共发布记录](https://github.com/funstory-ai/BabelDOC/releases/tag/v0.8.2)
