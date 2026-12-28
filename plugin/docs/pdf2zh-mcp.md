# PDF2zh MCP V1（按原文附件键的后台双语翻译）

本页说明 PDF2zh 的可选、默认关闭的 MCP 入口。它面向**已经能查到 Zotero 原文子附件键、但不应也无法操作界面选中项**的调用会话：通过独立 stdio MCP 客户端传入精确的个人库原文 PDF 子附件键，先生成只读计划，经用户明确同意后再发起翻译，最终拿到挂回同一父条目的双语附件键。

本功能不会自动修改 MCP 客户端配置。

## 1. 组成与数据流

V1 在插件内分两层实现：

1. **共享单篇处理入口**（`src/modules/pdf2zhHelper.ts`）：
    - `getValidatedServerConfig(endpoint)`、`buildTaskForItem(item, endpoint, config)`、`reserveTasks(...)`、`runPreflight(tasks, { suppressUi })` 和 `runSharedTasks(tasks, options)` 从原手工 `processWorker/runBatch` 链路抽出。
    - `runSharedTasks` 使用**与原手工入口完全相同**的附件校验、`getServerConfig` 参数映射、Server 预检、`sendRequest`（`asyncJob: true` 原协议）、任务轮询、`handleResponse`、下载/本地路径回退和 `Zotero.Attachments.importFromFile` 挂回逻辑。
    - 与原手工入口的区别仅在非界面副作用：不弹模态错误框、不弹进度窗、不自动打开阅读器（`forceNoOpen: true` 覆盖 `dual-open` 等偏好）、不弹 Server 警告通知、不写偏好（`suppressUi: true` 时不写入自动端口同步），失败不自动重试翻译。
2. **本机桥与独立 stdio MCP 客户端**：
    - `src/modules/pdf2zhMcpBridge.ts`：默认关闭的本机桥。开启时向 `Zotero.Server.Endpoints` 注册**唯一**路径 `/pdf2zh-mcp/v1`（仅 `POST`、`application/json`），并写出 discovery 文件；关闭、禁用或卸载时注销该端点并清理 discovery 文件。
    - `src/modules/pdf2zhMcpContract.ts`：纯契约函数（参数严格校验、密钥脱敏、配置摘要、同源双语复用判定、SHA-256），不含 Zotero 全局副作用。
    - `mcp/pdf2zh-mcp.mjs`：零第三方依赖的 Node stdio MCP 服务端（建议 Node 18+），实现 `initialize`、`ping`、`tools/list` 和 `tools/call`（仅 4 个工具），负责读取 discovery 文件中的令牌并通过回环 HTTP 调用插件内桥。

```
调用会话 / Codex (MCP stdio)
   │  只有 item_key / plan_id / run_id，不接受路径或 URL
   ▼
node plugin/mcp/pdf2zh-mcp.mjs
   │  读取 ~/.pdf2zh-mcp/pdf2zh-mcp-bridge.json，校验回环地址与 instance_id
   │  POST http://127.0.0.1:<zoteroHttpPort>/pdf2zh-mcp/v1
   │  Authorization: Bearer <本机随机令牌>
   ▼
Zotero.Server  →  PDF2zhMcpBridgeCore
   │  精确键解析 → plan（只读）→ 用户明确批准 → apply
   ▼
PDF2zhHelperFactory.runSharedTasks  →  原插件 Server 协议与 importFromFile
   ▼
pdf2zh_status 回读 Zotero 核对目标库、父键、源键、独立双语键与可读 PDF 字节
```

## 3. 构建、安装与启停

### 3.1 构建候选插件

在 `plugin/` 目录（Node 依赖按上游 `npm ci` 锁定还原）：

```bash
npm run lint:check
npm test
npm run build
```

`npm run build` 输出 `build/` 下的候选 XPI（构建产物为 `zotero-pdf-2-zh.xpi`）。`mcp/pdf2zh-mcp.mjs` 可直接从源码目录运行，无需打包进 XPI；Codex 直接指向仓库中的该文件即可。

### 3.2 安装与启用（默认不自动开启）

1. 在目标 Zotero 中通过“工具 → 插件”安装候选 XPI。安装后偏好 `extensions.zotero.pdf2zh.mcpEnabled` **默认为 `false`**，不会注册 MCP 端点、不会写 discovery 文件。
2. 在 Zotero 设置 → Zotero PDF2zh 设置页中，勾选 **“启用本机 MCP 桥（默认关闭；需本机令牌认证，每次翻译须显式批准）”**（英文界面：`Local MCP bridge`）。
    - 桥监听 pref observer，勾选后立即启动，取消勾选立即停止，无需重启 Zotero。
    - 如手动设置偏好 `extensions.zotero.pdf2zh.mcpEnabled` 为 `true` 后启动 Zotero，插件 `onStartup` 会自动加载桥。
3. 确认 Zotero 本地 HTTP Server 已启用（Zotero 默认 `httpServer.enabled=true`，默认端口 `23119`）。桥复用 Zotero Server 端口，不另开常驻端口，因此**一个 Zotero 实例只对应一个回环端点**。

### 3.3 停用、卸载与恢复

- **临时停用**：取消设置页 MCP 复选框（或把 `mcpEnabled` 设为 `false`）。桥同步执行：
    - 保留轻量 `mcpEnabled` 偏好观察者（即使默认关闭也注册），以便之后重新勾选时无需重启即可再次启动；
    - 仅当 `Zotero.Server.Endpoints["/pdf2zh-mcp/v1"]` 仍是当前实例注册的类时将其删除（不会误删其他实例或新实例的端点）；
    - 清除内存中的令牌并删除 `~/.pdf2zh-mcp/pdf2zh-mcp-bridge.json`。
- **恢复原有插件行为**：关闭 MCP 开关即可；手工右键菜单、单篇/批量翻译和 Server 设置完全独立于 MCP 开关。卸载或禁用插件时 `onShutdown` 会注销偏好观察者并停止桥。
- **异常退出后的残留**：若 Zotero 进程被强杀导致 discovery 文件残留，下次启动桥时会用新随机令牌和新的 `instance_id` 覆盖该文件；stdio 客户端会校验响应的 `instance_id` 与 discovery 一致，旧令牌也无法通过新实例认证，不会误连或误提交。

## 4. Codex / MCP 客户端最小配置

stdio 客户端**不需要也不接受**在配置里写令牌或端口；令牌只从当前用户的 discovery 文件（默认 `~/.pdf2zh-mcp/pdf2zh-mcp-bridge.json`，Windows 为 `C:\Users\<用户名>\.pdf2zh-mcp\pdf2zh-mcp-bridge.json`）读取。

在 Codex 的 `config.toml` 中手动添加（路径改为本仓库绝对路径）：

```toml
[mcp_servers.pdf2zh]
command = "node"
args = ["C:/path/to/zotero-pdf2zh/plugin/mcp/pdf2zh-mcp.mjs"]
startup_timeout_sec = 20
tool_timeout_sec = 30
```

支持 `mcpServers` JSON 格式的客户端等价配置：

```json
{
    "mcpServers": {
        "pdf2zh": {
            "command": "node",
            "args": ["C:/path/to/zotero-pdf2zh/plugin/mcp/pdf2zh-mcp.mjs"]
        }
    }
}
```

可选环境变量（仅用于非默认路径或隔离测试）：

- `PDF2ZH_MCP_DISCOVERY_FILE`：自定义 discovery 文件绝对路径；隔离运行时须同时设置在 Zotero 插件进程和 stdio 客户端进程，且不得指向日常实例的 discovery 文件。
- `PDF2ZH_MCP_TIMEOUT_MS`：单次工具 HTTP 调用超时（默认 health 20 秒，其余 18 秒；桥内单次 Server 健康探测上限 8 秒）。

## 5. 四个工具的合同

| 工具            | 允许的参数（严格模式，多余字段一律拒绝）           | 主要返回                                                                                                                                                                                                                                                                                                                                                      |
| --------------- | -------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `pdf2zh_health` | `{}`                                               | `bridge`（本机桥是否运行、端点路径、活跃 run 数）、`plugin`（插件存活、版本、`mcp_enabled`、配置预检）、`config`（脱敏摘要）、`engine`、`service`、`llm`（`service/model/apiType/hasApiKey`）、`server`（可达性、版本、能力标志）。只探测配置的 Server 地址，不扫描 8890–8899 端口池，不测试模型。                                                            |
| `pdf2zh_plan`   | `{ "item_key": "<8位附件键>" }`                    | `plan_id`、`created_at`/`expires_at`（TTL 5 分钟）、`source`（附件键、个人库 ID、父键、父标题、文件名、大小、`sha256`、同父原文 PDF 数）、脱敏配置摘要、`engine/service/model`、`risk`（Server 是否回环、PDF 是否上传非本机 Server、文本是否发外部模型、费用等级与提示）、`expected_bilingual`、`reuse_existing`、`blocked_reason`、已有/在途情况和批准指引。 |
| `pdf2zh_apply`  | `{ "plan_id": "plan-...", "user_approved": true }` | `run_id`、`state`、`reused`、`duplicate_apply`、来源定位与初始状态。若 plan 为同源复用计划，直接复核并返回 `succeeded`（`reused: true`），不访问翻译 Server。                                                                                                                                                                                                 |
| `pdf2zh_status` | `{ "run_id": "run-..." }`                          | `state` 与中文 `state_label`、`phase`、`bilingual_attachment_key`、`imported_attachment_keys`、`server_outputs`（仅文件名）、`verification`（回读证据）、脱敏 `error` 与恢复建议。                                                                                                                                                                            |

### 来源解析规则（plan 阶段，纯只读）

- 只查找 `Zotero.Libraries.userLibraryID`（个人库）下精确匹配的附件键；群组库或其他库的键返回 `wrong_library`。
- 只接受附件本身：传入文献父条目/笔记键返回 `not_attachment`（**绝不按父条目自动猜 PDF**）；找不到返回 `item_not_found`。
- 拒绝已删除/回收站附件、URL 链接附件、非 PDF 附件（`not_pdf_attachment`）、本地文件缺失（`source_missing`）。
- 拒绝孤儿/无常规父条目的顶层附件（`orphan_attachment`），保证译文必有正确文献父条目可挂回。
- 拒绝译本或处理产物（文件名后缀判定非 `origin`，返回 `not_origin_pdf`），不覆盖原件。
- 同父已有双语附件时，只有已保存的成功记录能同时证明个人库、父键、源键、源文件指纹、双语附件键和双语字节指纹一致，且不存在其他候选，才可复用。旧记录缺证明、原文或译文内容更换、未知或多余双语附件均停止并要求人工核对；同父唯一、文件名和附件差集都不是同源证据。
- 已有 1 个原文 PDF 时按精确附件键发起翻译不会与其他原文混淆；父条目有多个原文 PDF 且没有已有双语时，精确附件键仍明确绑定来源与目标父条目。
- `plan` 不发起任何网络请求（不连 Server、不测模型提供商）、不写库、不改偏好。

### apply 批准与并发规则

- `user_approved` 是受信客户端声明用户已经明确同意，并非插件独立验证用户点击；必须严格等于布尔值 `true`（字符串 `"true"`、`1`、`false` 或省略都返回 403 `approval_required`）。
- 只接受 `plan_id` 和 `user_approved` 两个字段；传 `item_key`、`path`、`url`、`service`、`engine`、`model`、`server_url` 等覆盖字段直接返回 `unknown_field`。
- 执行前复核源字节、父条目、输出状态及有效配置，包括服务端点、模型、密钥和额外选项；私有快照只用于本机比对和提交，不输出或持久化。预检改变 Server 地址或其他已批准配置时拒绝提交。提交使用已批准的配置和已核验的源字节；实质漂移需重新 plan、再次批准。
- 并发与幂等：同一 `plan_id` 重复返回同一 run；跨计划和桥重载按库及源附件持久预约，未决、已生成未挂回或提交结果不明时禁止再次提交。记录写入失败则不开始翻译；出现持久锁或记录异常必须先人工核对，不能靠清空历史绕过保护。底层 `pendingOperations` 仍负责手工路径并发保护。

### status 状态与恢复建议

| `state`                  | 中文标签     | 含义与建议                                                                                                                                                                                                                                                       |
| ------------------------ | ------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `running`                | 执行中       | 已排队、预检或正在 Server 翻译/轮询。用 `run_id` 继续查 `status`。                                                                                                                                                                                               |
| `generated_not_attached` | 已生成未挂回 | 不要重新翻译。核对 Server 输出与父条目，手动挂回后调用 `status`。它仅在同库同父、原文未变、附件不在基线且与本 run 已记录的产物字节指纹唯一匹配时认领；导入仍在进行、证据缺失或存在冲突时保守待核实。                                                             |
| `succeeded`              | 成功         | 已回读 Zotero 并核对：目标库为个人库、父条目键一致、源附件键存在且源文件 SHA-256 未变、译文附件键独立于源键、挂回目标父键、文件可读且为完整 PDF（`%PDF-`/`%%EOF`）、文件名为双语（`dual`）标志。若之后文件被删或损坏，`status` 会如实降为 `needs_verification`。 |
| `failed`                 | 失败         | 明确在提交前失败时修复后可重新申请；请求可能已提交时仍须人工核对，不能直接重试。插件不会自动重试翻译。                                                                                                                                                           |
| `needs_verification`     | 结果待核实   | 超时、中断或回读失败。**切勿盲目重发**；只有捕获到的 Server 双语输出字节指纹与正确父条目中的独立附件一致时，`status` 才能确认。没有输出指纹或存在歧义时保留待核实。                                                                                              |

其他常见错误码：`plan_not_found`（插件重载后内存 plan 失效，需重新 plan）、`plan_expired`（超过 5 分钟）、`dual_output_disabled`（未启用双语或被 `noDual` 抑制）、`mcp_disabled`、`unauthorized`、`bridge_timeout`。

### 用量、耗时与费用统计（向后兼容）

- `pdf2zh_status` 顶层返回 `usage`、`timing`、`cost`，并同时保留 `translation_stats`（`{ usage, timing, cost, available, reuse_accounting? }`）：
    - `usage`：`model`、`input_tokens`、`cached_input_tokens`、`output_tokens`、`total_tokens`、`source`、`reason`，以及参考明细 `main_translator`、`total_token_usage`（不重复累加）。
    - `timing`：`server_seconds`（Server 任务耗时）、`end_to_end_seconds`（本机桥从 run 开始到结束的墙钟耗时；终态落盘前可能为 `null`，完成后再读取可获得桥端耗时）、`engine_seconds`、`reason`。
    - `cost`：`estimated_usd`、`pricing_source`、`pricing_version`、`is_estimate`、`reason`。价格来自 Server 可维护的模型价格映射，支持第三方服务商通过 Server 价格配置覆盖。
- 统计优先取翻译引擎结构化用量；引擎仅输出日志时，由 **Server 在任务内部**按独立 `task_id` 解析任务日志（兼容换行、进度条与 ANSI 字符）。MCP 客户端不读取任何固定本机 Server 日志路径。Server task_id 通过进度与任务结果透传并保存为 `server_task_id`。
- 旧版 Server 不返回统计时仍可正常翻译与验证：数值字段返回 `null` 并附 `reason`，绝不伪造零 token 或零费用。未知模型或缺失价格时 `cost.estimated_usd` 为 `null`。`cost.estimated_usd` 始终只是估算，不等于服务商实际扣费（见 `cost_notice` 与 `is_estimate`）。
- 复用已验证译文（或 `reused: true`）不产生新模型调用：复用 run 顶层 `cost.estimated_usd` 为本次新增费用 `0`（`is_estimate: false`、`pricing_source: "no_new_model_call"`），`translation_stats.reuse_accounting` 标明 `new_model_call: false`、`new_usage: null`、`new_cost.estimated_usd: 0`、`no_double_billing: true`；原译文的历史用量与成本仅保存在 `original_translation_stats` 中作参考。
- 统计只透传白名单数值与标签字段；stdio 客户端对 `input_tokens` 等数值统计键不做凭据替换，同时继续遮蔽 `apiKey`、认证 token、Bearer、本地绝对路径、URL 与论文正文。`pdf2zh_health` 的 `server` 能力摘要增加 `supports_translation_stats`（旧 Server 返回 `false`）。

## 6. 人工审批示范流程

1. 调用 `pdf2zh_health`，确认 `bridge.running === true` 且 `server.reachable === true`。
2. 调用 `pdf2zh_plan`：`{ "item_key": "ABCD1234" }`（此处为示例键）。
3. 把计划摘要展示给用户并明确询问同意，内容至少包括：
    - 来源：附件键、文件名、父条目键与父标题；
    - 目标：`expected_bilingual.parent_key` 与复用状态（若 `reuse_existing: true`，告知用户将直接复用已有双语，不重新翻译）；
    - 模型/服务与外发风险：`engine`、`service`、`model`、`risk.cost_notice`、`risk.external_notice`（例如是否付费 API、是否发到外部提供商、是否上传到非本机 Server）；
    - 有效期：5 分钟。
4. 仅在用户明确回复同意后调用：
    ```json
    { "plan_id": "plan-返回的id", "user_approved": true }
    ```
5. 用返回的 `run_id` 调用 `pdf2zh_status`，直到 `state` 进入终态。拿到 `succeeded` 后把 `bilingual_attachment_key` 和所在 `parent_key` 交给调用会话。

## 7. 安全与隐私边界

- **最小权限与来源限制**：桥复用 Zotero 自带 HTTP Server（其自身强制 `Host` 为 `localhost`/`127.0.0.1`/`[::1]` 防 DNS 重绑定），端点 `supportedMethods = ["POST"]`、`supportedDataTypes = ["application/json"]`，未开启 `allowRequestsFromUnsafeWebContent`（Zotero 默认拦截带 Origin 或 `Mozilla/` UA 的浏览器请求），桥内还额外拒绝任何带 `origin` 头或 `Mozilla/` UA 的请求。
- **本机令牌**：每次启用桥生成 32 字节加密随机令牌（Gecko `crypto.getRandomValues` 或 `nsIRandomGenerator`，绝不使用 `Math.random`），仅以 `Authorization: Bearer ...` 校验；所有桥请求（包括 health）都需要有效令牌。
- **客户端防重定向**：stdio 客户端只连接 `http` 协议的 `127.0.0.1`/`localhost`/`::1` 且路径精确为 `/pdf2zh-mcp/v1` 的 discovery 地址，且校验 `instance_id`，不会把令牌发往远程或重定向后的非标准路径。
- **配置与密钥不外泄**：`getServerConfig()` 与插件自身的 LLM 配置管理器只在插件内部正常路径使用；工具输出、日志和持久化 run 记录绝不包含 `apiKey`、`apiUrl`、`extraData`、术语表内容或本机绝对路径。摘要只含 `hasApiKey` 布尔值，`serverUrl` 与 `server_url` 不输出原始地址（仅输出 `server_is_loopback`），`pdf2zh_health` 返回固定说明文本与 `bridge.endpoint_path`（`/pdf2zh-mcp/v1`）。
- **白名单结构化错误与日志脱敏**：run 失败只写固定错误码对应的目录化说明（`preflight_or_validation_failed`、`translation_failed`、`import_or_partial_failure` 等）和固定恢复建议，外部异常消息、`result.errors`、堆栈和未知异常 `cause` 不原样写入 `error.message`、响应或 `pdf2zh-mcp-runs.json`；旧持久化记录中的 `errorMessage`、`phase`、`serverTaskId` 等在读取与再写入时归一化为白名单/安全标识形态，`serverOutputs` 仅保留文件名。桥日志只记录异常类名与安全 `errno` 标签（如 `Error(EACCES)`），不记录 `error.message`/`stack`/`path`。参数与 HTTP 请求中的未知字段、未知工具及 JSON-RPC 未知 `method`/`name` 仅回显安全标识符（不匹配时返回 `<invalid-field>` / `<invalid-tool>` / `<invalid-name>`），discovery 读取失败只返回安全 `errno` 或 `read_failed`。run 的 `recovery` 与健康响应的 `server.message` 均改为按受信任错误码/运行状态或实际健康探测结果生成的固定提示，不再透传或正则清洗历史 `recovery` 自由文本与 `discovered.message`（未知或缺失错误码使用固定兜底恢复建议；`succeeded`/`running` 无错误时恢复提示保持 `null`；健康成功、失败/超时与未配置各有固定说明，结构化字段 `configured`/`reachable`/`version`/`engines`/`is_loopback` 与判定逻辑不变）。`redactText`（桥）与 `redactPublic`（stdio 客户端）作为纵深防御额外遮蔽 Bearer/`sk-` 密钥、凭据赋值、HTTP/URL/file URL、带撇号或空格及 `path=` 边界的 Windows/POSIX 路径，非 `McpClientError` 的 stdio 异常统一兜底为固定 `mcp_client_error`。
- **持久化文件**：run 元数据存于 Zotero profile 下 `pdf2zh-mcp-runs.json`，不裁剪未决或来源证明记录；白名单写入并原子替换，不存原文绝对路径、令牌、密钥或原文内容。`.initialized` 标记用于发现记录意外丢失，`.lock` 串行化桥实例；异常留下锁时先确认所有相关 Zotero 实例和任务均已停止、备份并核对记录，再人工处理，不能删除记录或标记以强制重试。
- **测试与费用边界**：候选开发与测试使用合成 PDF 与本地无费替身/内存夹具；不会读取用户真实 API Key 去请求提供商，也不会外发真实论文。
