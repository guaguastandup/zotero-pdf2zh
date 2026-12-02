# 2026-11-23 维护与验证记录

基线为远端 `main` 的 `05f44427cb35c16ca25ab5728518fe5004563285`。
原本的本地改动保存在 `backup/local-improvements-20261123`（`65fac6c`），
迁移到基线后保留术语表上传、连接错误提示及已验证依赖组合。
本轮工作分支为 `fix/recent-issues-20261123`。

| 项目 | 本轮处理 |
| --- | --- |
| [#385](https://github.com/guaguastandup/zotero-pdf2zh/issues/385) | 移除会触发调试桥初始化的设置及未使用的工具包组件。 |
| [#396](https://github.com/guaguastandup/zotero-pdf2zh/issues/396) | 安装前只探测下载源，不在每个镜像上重复完整依赖解析；正式安装保留可见输出和失败换源。 |
| [#391](https://github.com/guaguastandup/zotero-pdf2zh/pull/391) | 按现有架构修复异步启动、偏好注册和编辑器加载；新版模块接口仅在本插件作用域适配。 |
| [#393](https://github.com/guaguastandup/zotero-pdf2zh/pull/393) | 重新实现自定义服务协议及整份配置替换，增加每任务临时配置，解决额外字段残留和并发覆盖。 |
| [#390](https://github.com/guaguastandup/zotero-pdf2zh/pull/390) | 引入 `1daf97d2db807a5d08e2baf81a0f92ab1ad57266` 的数学兼容实现及测试，并增加默认关闭的插件选项。 |

自定义服务名称映射到对应引擎的 OpenAI-compatible 适配器，内置服务仍使用各自适配器。
选中配置从 5 个额外字段减少到 2 个时，仅本次提交的 2 个字段生效；清空密钥不从磁盘补回。
任务结束或失败都会清理临时配置，共享配置文件不被任务改写。旧客户端局部请求保留原有默认值语义。
插件和 Server 需一起更新。

## 本轮验证

- 插件 99 项测试通过，TypeScript、Prettier、ESLint 和 XPI 构建通过。
- Server 187 项测试中 180 项通过、7 项因可选运行时或版本条件跳过。
- 使用 Python 3.12.10、pdf2zh-next 2.10.2、BabelDOC 0.7.1、PyMuPDF 1.28.2。
  `uv pip check` 检查 135 个包通过。工作流中额外 8 个 Python 验证块本地执行通过。
- 配置测试覆盖字段减少、全部清空、空密钥、内置服务替换、并发隔离、异常清理、
  旧请求语义、真实引擎设置解析，以及 Server 正常翻译入口的临时文件生命周期。
- 在独立临时资料库中实际启动 Zotero 10.0.9。右键菜单、编辑窗口、设置页、
  自定义服务保存与选择、术语表入口和默认关闭的数学选项通过检查。
  未注册工具包调试桥；新版模块导入警告消除。

## 尚未验证

- Zotero 7、8、9、11、12 的实际宿主回归。Gecko 115 与新版模块路径已有模拟测试，
  manifest 的最高版本 12 是兼容目标，不代表所有版本已通过验收。
- 本轮未调用真实付费模型进行整篇翻译，未重新执行 PR #390 原作者的论文实译矩阵。
  原作者记录见 [数学兼容说明](https://github.com/guaguastandup/zotero-pdf2zh/blob/main/server/doc/math-compatibility.md)，已单独标明来源。
- macOS 以外的平台安装和完整翻译流程仍需实机回归。安装换源与超时通过模拟进程验证。
