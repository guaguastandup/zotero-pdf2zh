# 翻译选项

4.3.0 可在[任务详情](./progress.md)核对参考文献、表格和数学兼容的处理结果。

表格、公式、参考文献、OCR 和术语表选项见[设置字段说明](./settings-reference.md)。

在 Zotero 中选中论文条目或 PDF 附件，右键打开「PDF2zh」菜单。

<div align="center">
  <img src="/images/menu.png" alt="Zotero 右键菜单" width="420" />
</div>

v4.1.0 起会识别附件当前状态，避免把已经处理过的 PDF 再次送入不兼容操作。

## PDF 状态

可以把常见流程理解为：

```text
origin
→ mono / dual(LR/TB)
→ mono-cut / dual-cut / compare / crop-compare
```

其中 `compare` 和 `crop-compare` 是终态结果；如果再次执行同一操作，插件会在上传前直接提示，不会生成重复附件。

## 翻译 PDF

<img src="/images/image3.png" alt="纯译文示例" width="320" />

**输入：** 原始 PDF / 论文条目。

根据插件设置生成 mono、dual 以及用户启用的附加输出。

对已经生成的 mono / dual / compare / crop-compare 再执行「翻译 PDF」会被拒绝；需要重新翻译时请回到原始附件。

## 裁剪 PDF（Crop）

<img src="/images/image4-1.png" alt="单栏裁剪示例" width="320" />

**支持输入：**

- origin
- mono
- dual

按输入类型分别生成 `origin-cut`、`mono-cut` 或 `dual-cut`。

对于 `pdf2zh_next` 的 **LR dual（左右同页）**，v4.1.0 会先在内部规范化为适合裁剪的 TB/交替页结构，然后继续完成真正的 `dual-cut`。

因此：

```text
LR dual
→ 内部 LR→TB
→ 真正裁剪
→ dual-cut
```

不会再把「LR→TB」本身错误当作 Crop 的最终结果。

::: tip 适用场景
Crop 主要用于把双栏论文拆成更适合窄屏阅读的单栏结构。
:::

## 双语对照（Compare）

<img src="/images/image4-3.png" alt="双语对照示例" width="420" />

**支持输入：**

- origin
- dual

输出 `compare`。

如果输入是原文，Server 会先生成需要的 dual，再完成对照布局。

`compare` 是终态；对 `compare` 再执行 Compare 会直接提示选择原文或 dual。

## 双语对照（裁剪后拼接 / Crop-Compare）

<img src="/images/image4-2.png" alt="裁剪后双语对照示例" width="420" />

**支持输入：**

- origin
- dual
- dual-cut

适合双栏论文：先规范化/裁剪成单栏，再生成双语对照结果。

对于 LR dual：

```text
LR dual
→ 内部 LR→TB
→ 真正 crop-compare
→ crop-compare
```

v4.1.0 不会再出现“第一次 Crop-Compare 只把左右布局变成交替页，却把文件命名成 crop-compare”的问题。

`crop-compare` 也是终态。再次执行 Crop-Compare 时，插件和 Server 都会拒绝该操作。

## LR 与 TB 是什么？

### LR / Side by Side

原文和译文在同一页左右排列。

### TB / Alternating Pages

原文页与译文页交替出现。

::: info 历史名称
旧界面曾把 TB 写成“Top & Bottom / 上下对照”。当前 `pdf2zh_next` / BabelDOC 中它实际表示 **Alternating Pages**，不是同页上下排列。
:::

## 什么时候应该回到原文？

如果您想：

- 改翻译模型；
- 改语言；
- 改 Thinking 设置；
- 重新生成不同布局；
- 对已经是 compare / crop-compare 的文件重新处理；

推荐直接选择原始 PDF 或原始 dual，而不是把后处理结果继续链式加工。

## 批量处理

可以多选多个条目或附件执行同一种操作。

v4.1.0 修复了批处理统计：单个文件失败会计入 `failed`，不会再因为内部异常被吞掉而错误显示为成功；每次批处理完成后事件监听器也会释放。

## 操作选择建议

| 需求 | 推荐 |
|---|---|
| 普通翻译 | 翻译 PDF |
| 小屏/手机单栏阅读 | Crop |
| 原译文对照 | Compare |
| 双栏论文裁剪后对照 | Crop-Compare |
| 已经生成终态但想重做 | 回到原文/dual 重新生成 |

## 相关文档

- [配置说明](/zh/guide/configuration)
- [安装指南](/zh/guide/installation)
- [翻译环境更新](/zh/guide/package-update)

## 实验性选项兼容范围

4.3.0 适配 `pdf2zh_next 2.10.2 + BabelDOC 0.8.2`，同时保留 0.7.1 路径；4.2.0 仍以 0.7.1 为基线。不代表任意新旧版本都兼容，见 [0.8.2 适配说明](./babeldoc-0.8.2.md)。

| 功能 | 当前实现与限制 |
| --- | --- |
| 跳过参考文献列表 | 使用对应版本的布局适配；识别列表区域后保留原文，仍需按样本文档检查识别效果。 |
| 数学公式兼容 | 已纳入该版本组合，处理部分字体、变量与分数线；不是通用公式修复或 OCR。 |
| 翻译表格文本 / 更美观的表格 | 4.2.0 引入 0.7.1 适配，4.3.0 扩展至 0.8.2；可靠识别的单元格可翻译；复杂表格可能保留原文，见下文。 |

不建议为表格功能直接降级当前环境。后续引擎版本仍需验证内部接口与布局，不能仅修改版本白名单。首次试译保持实验性选项关闭，之后逐项开启，用同一小样本比较结果。

4.3.0 在 BabelDOC 0.7.1 和 0.8.2 下均允许自动 OCR 与数学兼容、增强表格配合使用。遇到 OCR 文字层或大幅扫描图时可能沿用原生排版。4.3.0 开启强制 OCR 后会暂停增强表格和数学兼容，保留已有偏好，仍可使用原生表格文本翻译。

### 4.2.0 的 0.7.1 表格适配

4.2.0 已增加独立的 Rust 布局入口：`preserve` 保留识别出的表格；`fixed` 对可可靠识别网格、完整归属文字的单元格启用原生翻译和排版，保留数字与代码型标签。旋转/裁剪页面、含图或文字归属不清的表格保留原文。简单无框表格可尝试文字列推断并验证归属；复杂合并格和旧版智能分组效果尚未达到完整等价，不应把此实现称为所有表格都可优化。

此适配从 4.2.0 开始提供，4.1.9 安装包不包含这些改动。验证使用真实 BabelDOC 0.7.1 PDF 流程与本地标记译文，未调用模型 API；真实论文质量仍需另行验收。
