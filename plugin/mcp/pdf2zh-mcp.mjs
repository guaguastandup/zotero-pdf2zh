#!/usr/bin/env node
/**
 * Zotero PDF2zh MCP stdio client (zero external dependencies, Node >= 18).
 *
 * Exposes exactly four tools: pdf2zh_health, pdf2zh_plan, pdf2zh_apply and
 * pdf2zh_status. Calls the default-off Zotero plugin bridge on loopback via a
 * per-start Bearer token from the discovery file. Never accepts file paths,
 * URLs, credentials or server/service overrides from tool callers.
 */

import { Buffer } from "node:buffer";
import { readFileSync } from "node:fs";
import http from "node:http";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import { createInterface } from "node:readline";
import process from "node:process";
import { fileURLToPath, URL } from "node:url";

export const MCP_PROTOCOL_FALLBACK = "2024-11-05";
export const MCP_SUPPORTED_VERSIONS = ["2024-11-05", "2025-06-18"];
export const MCP_SERVER_VERSION = "1.0.0";

export const TOOLS = [
    {
        name: "pdf2zh_health",
        description:
            "检查本机 PDF2zh MCP 桥、插件与 PDF2zh Server 健康状态。只读探测，不测试真实模型提供商、不翻译、不改设置。",
        inputSchema: {
            type: "object",
            properties: {},
            additionalProperties: false,
        },
    },
    {
        name: "pdf2zh_plan",
        description:
            "按个人库原文 PDF 子附件的精确 8 位键生成只读翻译计划（不接受父条目键自动猜测或路径）。返回来源、父条目、配置摘要、引擎/模型、外发与费用提示、已有/在途冲突和 5 分钟有效期。计划不是授权。",
        inputSchema: {
            type: "object",
            required: ["item_key"],
            properties: {
                item_key: {
                    type: "string",
                    pattern: "^[A-Za-z0-9]{8}$",
                    description: "个人库原文 PDF 子附件的精确 8 位 Zotero 键",
                },
            },
            additionalProperties: false,
        },
    },
    {
        name: "pdf2zh_apply",
        description:
            "仅在向用户展示 pdf2zh_plan 摘要并取得用户明确同意后调用。必须传对应的有效 plan_id 和 user_approved: true，不接受任何目标、服务或路径临时覆盖。返回可跟踪的 run_id。",
        inputSchema: {
            type: "object",
            required: ["plan_id", "user_approved"],
            properties: {
                plan_id: {
                    type: "string",
                    pattern: "^plan-[A-Za-z0-9-]{1,100}$",
                    description: "pdf2zh_plan 返回的 plan_id",
                },
                user_approved: {
                    type: "boolean",
                    enum: [true],
                    description: "必须为用户明确同意后的 true",
                },
            },
            additionalProperties: false,
        },
    },
    {
        name: "pdf2zh_status",
        description:
            "查询 run_id 状态：running（执行中）、generated_not_attached（已生成未挂回）、succeeded（已回读 Zotero 验证成功）、failed（失败）、needs_verification（结果待核实）。含独立双语附件键和脱敏错误。",
        inputSchema: {
            type: "object",
            required: ["run_id"],
            properties: {
                run_id: {
                    type: "string",
                    pattern: "^run-[A-Za-z0-9-]{1,100}$",
                    description: "pdf2zh_apply 返回的 run_id",
                },
            },
            additionalProperties: false,
        },
    },
];

const TOOL_NAMES = new Set(TOOLS.map((tool) => tool.name));

export class McpClientError extends Error {
    constructor(code, message, recovery = null, details = null) {
        super(message);
        this.name = "McpClientError";
        this.code = code;
        this.recovery = recovery;
        this.details = details;
    }
}

export function discoveryFilePath() {
    const override = process.env.PDF2ZH_MCP_DISCOVERY_FILE;
    if (override && override.trim()) return override.trim();
    // Must match MCP_BRIDGE_DISCOVERY_FILENAME written by the Zotero bridge.
    return join(homedir(), ".pdf2zh-mcp", "pdf2zh-mcp-bridge.json");
}

export function loadBridgeDiscovery(filePath = discoveryFilePath()) {
    let raw;
    try {
        raw = readFileSync(filePath, "utf8");
    } catch (error) {
        throw new McpClientError(
            "bridge_discovery_missing",
            "未找到 PDF2zh MCP discovery 文件。",
            "确认 Zotero 正在运行、已安装候选 PDF2zh 插件并在设置中启用了 MCP 本机桥（默认关闭）。启用后插件会写入 discovery 文件。",
            {
                reason:
                    typeof error?.code === "string" &&
                    /^[A-Z][A-Z0-9_]{1,39}$/.test(error.code)
                        ? error.code
                        : "read_failed",
            },
        );
    }
    let data;
    try {
        data = JSON.parse(raw);
    } catch {
        throw new McpClientError(
            "bridge_discovery_invalid",
            "discovery 文件不是有效 JSON（可能正在写入或已损坏）。",
            "稍后重试一次 pdf2zh_health；持续失败时在 Zotero 中关闭再重新开启 MCP 本机桥。",
        );
    }
    if (
        data?.service !== "pdf2zh-mcp" ||
        data?.schema_version !== 1 ||
        typeof data?.token !== "string" ||
        data.token.length < 16 ||
        typeof data?.instance_id !== "string" ||
        !/^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/.test(data.instance_id) ||
        typeof data?.endpoint !== "string"
    ) {
        throw new McpClientError(
            "bridge_discovery_invalid",
            "discovery 文件字段不完整或版本不兼容。",
            "重新启用 Zotero 中的 PDF2zh MCP 本机桥以重新生成 discovery 文件。",
        );
    }
    let url;
    try {
        url = new URL(data.endpoint);
    } catch {
        throw new McpClientError(
            "bridge_discovery_invalid",
            "discovery 文件 endpoint 无效。",
            "重新生成 discovery 文件",
        );
    }
    const hostname = url.hostname.replace(/^\[|\]$/g, "");
    const loopbackHosts = new Set(["127.0.0.1", "localhost", "::1"]);
    if (
        url.protocol !== "http:" ||
        !loopbackHosts.has(hostname.toLowerCase()) ||
        url.pathname !== "/pdf2zh-mcp/v1" ||
        url.username ||
        url.password
    ) {
        throw new McpClientError(
            "bridge_endpoint_rejected",
            "桥接 endpoint 非本机回环地址或路径不符，已拒绝携带令牌连接。",
            "本 MCP 只允许连接 http://127.0.0.1:<port>/pdf2zh-mcp/v1",
        );
    }
    return { ...data, parsedUrl: url, hostname };
}

function defaultTimeoutMs(toolName) {
    const envRaw = Number(process.env.PDF2ZH_MCP_TIMEOUT_MS);
    if (Number.isFinite(envRaw) && envRaw >= 50) return envRaw;
    return toolName === "pdf2zh_health" ? 20000 : 18000;
}

function postToBridge(discovery, body, timeoutMs) {
    const url = discovery.parsedUrl;
    const payload = JSON.stringify(body);
    const hostHeader = url.hostname.includes(":")
        ? url.hostname
        : `${url.hostname}:${url.port || 80}`;
    return new Promise((resolvePromise, reject) => {
        const req = http.request(
            {
                host: discovery.hostname,
                port: Number(url.port || 80),
                path: url.pathname,
                method: "POST",
                headers: {
                    Host: hostHeader,
                    "Content-Type": "application/json",
                    "Content-Length": Buffer.byteLength(payload, "utf8"),
                    Authorization: `Bearer ${discovery.token}`,
                    Accept: "application/json",
                    "User-Agent": "zotero-pdf2zh-mcp-stdio/1.0",
                },
                timeout: timeoutMs,
            },
            (res) => {
                let text = "";
                let overflow = false;
                res.setEncoding("utf8");
                res.on("data", (chunk) => {
                    if (overflow) return;
                    text += chunk;
                    if (text.length > 4 * 1024 * 1024) {
                        overflow = true;
                        req.destroy(
                            new McpClientError(
                                "bridge_response_too_large",
                                "Bridge response exceeded size limit.",
                            ),
                        );
                    }
                });
                res.on("end", () => {
                    if (overflow) return;
                    let json = null;
                    try {
                        json = JSON.parse(text);
                    } catch {
                        reject(
                            new McpClientError(
                                "bridge_bad_response",
                                `桥返回了非 JSON 响应（HTTP ${res.statusCode}），可能端点未注册或被其他服务占用。`,
                                body.tool === "pdf2zh_apply"
                                    ? "请求可能已提交但响应不可信；不要自动重发，请先核实任务状态。"
                                    : "确认 Zotero 的 httpServer 正常，且没有其他程序占用 /pdf2zh-mcp/v1",
                            ),
                        );
                        return;
                    }
                    resolvePromise({ status: res.statusCode || 0, json });
                });
            },
        );
        req.on("timeout", () => {
            req.destroy(
                new McpClientError(
                    "bridge_timeout",
                    `调用本机桥超时（${timeoutMs} ms）。`,
                    "若刚调用过 pdf2zh_apply，请求可能已提交但响应迟到：切勿直接重复 apply，请先在 Zotero 中查看任务或用新 plan/status 核实。",
                ),
            );
        });
        req.on("error", (error) => {
            if (error instanceof McpClientError) {
                reject(error);
                return;
            }
            const netCode =
                typeof error?.code === "string" &&
                /^[A-Z][A-Z0-9_]{1,39}$/.test(error.code)
                    ? error.code
                    : "NETWORK_ERROR";
            reject(
                new McpClientError(
                    "bridge_unreachable",
                    `无法连接 Zotero 中的 PDF2zh MCP 本机桥（${netCode}）。`,
                    "确认 Zotero 已启动且未被重启；检查 MCP 开关是否打开、Zotero 本地 HTTP 端口是否被防火墙或端口冲突影响。若 apply 已发出，先人工核对再重发。",
                ),
            );
        });
        req.end(payload, "utf8");
    });
}

/** Call one of the four tools through the local bridge. Never auto-retries. */
export async function callBridgeTool(name, args) {
    if (!TOOL_NAMES.has(name)) {
        throw new McpClientError(
            "unknown_tool",
            `未知工具: ${safeRpcLabel(name)}`,
            `仅支持 ${Array.from(TOOL_NAMES).join(", ")}`,
        );
    }
    const discovery = loadBridgeDiscovery();
    const timeoutMs = defaultTimeoutMs(name);
    let response;
    try {
        response = await postToBridge(
            discovery,
            { tool: name, arguments: args ?? {} },
            timeoutMs,
        );
    } catch (error) {
        if (name === "pdf2zh_apply" && error instanceof McpClientError) {
            throw new McpClientError(
                error.code,
                error.message,
                "请求可能已提交但响应未获确认；不要自动重发，请先核实任务状态。",
                error.details,
            );
        }
        throw error;
    }
    const { status, json } = response;
    const badResponse = () =>
        new McpClientError(
            "bridge_bad_response",
            "桥响应的状态或信封无效。",
            name === "pdf2zh_apply"
                ? "请求可能已提交但响应不可信；不要自动重发，请先核实任务状态。"
                : "请检查本机桥状态后重试只读查询。",
        );
    if (
        !isObject(json) ||
        typeof json.instance_id !== "string" ||
        !/^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/.test(json.instance_id)
    ) {
        throw badResponse();
    }
    if (json.instance_id !== discovery.instance_id) {
        throw new McpClientError(
            "bridge_instance_changed",
            "桥实例在读取 discovery 后发生了变化（Zotero 或插件可能已重载）。",
            "客户端不会自动重发；请重新调用 pdf2zh_health 与 pdf2zh_plan。若刚提交 apply，先人工确认任务结果。",
        );
    }
    if (json.ok === false) {
        if (
            !Number.isInteger(status) ||
            status < 400 ||
            status > 599 ||
            !isObject(json.error) ||
            typeof json.error.code !== "string" ||
            !/^[a-z0-9_]{1,64}$/.test(json.error.code) ||
            typeof json.error.message !== "string" ||
            !json.error.message.trim() ||
            (json.error.recovery != null &&
                typeof json.error.recovery !== "string") ||
            (json.error.details != null && !isObject(json.error.details)) ||
            (json.tool !== undefined && json.tool !== name) ||
            Object.hasOwn(json, "result")
        )
            throw badResponse();
        const err =
            json.error && typeof json.error === "object" ? json.error : {};
        const code =
            typeof err.code === "string" && /^[a-z0-9_]{1,64}$/.test(err.code)
                ? err.code
                : "bridge_error";
        throw new McpClientError(
            code,
            redactPublic(
                typeof err.message === "string" && err.message
                    ? err.message
                    : `桥返回错误（HTTP ${Number.isInteger(status) ? status : 0}）`,
            ),
            err.recovery ? redactPublic(String(err.recovery)) : null,
            err.details && typeof err.details === "object"
                ? redactPublic(err.details)
                : null,
        );
    }
    if (
        status !== 200 ||
        json.ok !== true ||
        json.tool !== name ||
        !isObject(json.result) ||
        Object.hasOwn(json, "error")
    )
        throw badResponse();
    if (
        name === "pdf2zh_apply" &&
        (typeof json.result.run_id !== "string" ||
            !/^run-[A-Za-z0-9-]{1,100}$/.test(json.result.run_id))
    )
        throw badResponse();
    return json.result;
}

export function errorResultPayload(err) {
    // Only McpClientError carries client-controlled structured messages.
    // Arbitrary thrown values (and their stacks/causes) never pass through raw.
    if (!(err instanceof McpClientError)) {
        return {
            ok: false,
            error: {
                code: "mcp_client_error",
                message:
                    "PDF2zh MCP client failed unexpectedly; underlying exception text and stack were omitted.",
                recovery:
                    "请确认 Zotero 本机桥与 Server 状态；若刚提交 apply 请先人工核对任务，勿盲目重发",
            },
        };
    }
    const code =
        typeof err.code === "string" && /^[a-z0-9_]{1,64}$/.test(err.code)
            ? err.code
            : "mcp_client_error";
    return redactPublic({
        ok: false,
        error: {
            code,
            message: String(err.message || "MCP request failed"),
            recovery: err.recovery ? String(err.recovery) : null,
            ...(err.details && typeof err.details === "object"
                ? { details: err.details }
                : {}),
        },
    });
}

/** Defensive output boundary. Paths below are protocol locations, not key-name exceptions. */
const TOKEN_COUNTS = new Set([
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "total_tokens",
]);
const USAGE_SECTIONS = new Set(["main_translator", "total_token_usage"]);
const USAGE_FIELDS = new Set([
    ...TOKEN_COUNTS,
    ...USAGE_SECTIONS,
    "model",
    "source",
    "reason",
]);
const STATS_FIELDS = new Set([
    "usage",
    "timing",
    "cost",
    "available",
    "reuse_accounting",
]);
const REUSE_FIELDS = new Set([
    "original_run_id",
    "original_translation_stats",
    "new_model_call",
    "new_usage",
    "new_cost",
    "no_double_billing",
    "billing_note",
]);
const TIMING_FIELDS = new Set([
    "server_seconds",
    "end_to_end_seconds",
    "engine_seconds",
    "reason",
]);
const COST_FIELDS = new Set([
    "estimated_usd",
    "pricing_source",
    "pricing_version",
    "is_estimate",
    "reason",
]);
const STATS_ROOTS = new Set([
    "translation_stats",
    "translationStats",
    "translation_stats.reuse_accounting.original_translation_stats",
    "translationStats.reuse_accounting.original_translation_stats",
]);
const USAGE_ROOTS = new Set([
    "usage",
    "translation_stats.usage",
    "translationStats.usage",
    "translation_stats.reuse_accounting.original_translation_stats.usage",
    "translationStats.reuse_accounting.original_translation_stats.usage",
    "translation_stats.reuse_accounting.new_usage",
    "translationStats.reuse_accounting.new_usage",
]);
function canonicalPath(path) {
    const parts = [...path];
    if (parts[0] === "result") parts.shift();
    if (parts[0] === "structuredContent") parts.shift();
    return parts.join(".");
}
function isObject(value) {
    return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}
/** Valid counters are non-negative safe integers at a specific usage path. */
function sanitizePublicValue(input, redact) {
    const walk = (value, path) => {
        if (value === "/pdf2zh-mcp/v1") return value;
        if (typeof value === "string") return redact(value, 2000);
        if (Array.isArray(value))
            return value.map((item) => walk(item, [...path, "*"]));
        if (!isObject(value)) return value;
        const parent = canonicalPath(path);
        const isUsage = USAGE_ROOTS.has(parent);
        const isSection = [...USAGE_SECTIONS].some(
            (name) =>
                parent.endsWith("." + name) &&
                USAGE_ROOTS.has(parent.slice(0, -name.length - 1)),
        );
        const isStats = STATS_ROOTS.has(parent);
        const isReuse =
            parent.endsWith(".reuse_accounting") &&
            STATS_ROOTS.has(parent.slice(0, -".reuse_accounting".length));
        const isTiming =
            parent.endsWith(".timing") &&
            STATS_ROOTS.has(parent.slice(0, -".timing".length));
        const isCost =
            (parent.endsWith(".cost") &&
                STATS_ROOTS.has(parent.slice(0, -".cost".length))) ||
            (parent.endsWith(".reuse_accounting.new_cost") &&
                STATS_ROOTS.has(
                    parent.slice(0, -".reuse_accounting.new_cost".length),
                ));
        return Object.fromEntries(
            Object.entries(value).map(([key, item]) => {
                const safeKey = redact(key, 120);
                const child = canonicalPath([...path, key]);
                if (
                    (isUsage && !USAGE_FIELDS.has(key)) ||
                    (isSection && !TOKEN_COUNTS.has(key)) ||
                    (isStats && !STATS_FIELDS.has(key)) ||
                    (isReuse && !REUSE_FIELDS.has(key)) ||
                    (isTiming && !TIMING_FIELDS.has(key)) ||
                    (isCost && !COST_FIELDS.has(key))
                )
                    return [safeKey, "[REDACTED]"];
                if ((isUsage || isTiming || isCost) && key === "reason")
                    return [
                        safeKey,
                        typeof item === "string" &&
                        /^[a-z0-9_]{1,80}$/.test(item)
                            ? item
                            : null,
                    ];
                if (
                    (isUsage && (key === "model" || key === "source")) ||
                    (isCost &&
                        (key === "pricing_source" || key === "pricing_version"))
                ) {
                    return [
                        safeKey,
                        typeof item === "string" &&
                        /^[A-Za-z0-9][A-Za-z0-9._:@+/-]{0,119}$/.test(item) &&
                        !item.includes("..")
                            ? redact(item, 120)
                            : null,
                    ];
                }
                if (
                    (isStats && key === "available") ||
                    (isCost && key === "is_estimate") ||
                    (isReuse &&
                        (key === "new_model_call" ||
                            key === "no_double_billing"))
                )
                    return [safeKey, typeof item === "boolean" ? item : null];
                if (TOKEN_COUNTS.has(key)) {
                    if (!isUsage && !isSection) return [safeKey, "[REDACTED]"];
                    return [
                        safeKey,
                        typeof item === "number" &&
                        Number.isSafeInteger(item) &&
                        item >= 0
                            ? item
                            : null,
                    ];
                }
                if (USAGE_SECTIONS.has(key)) {
                    if (!isUsage) return [safeKey, "[REDACTED]"];
                    return [
                        safeKey,
                        item === null || isObject(item)
                            ? walk(item, [...path, key])
                            : null,
                    ];
                }
                if (key === "usage" || key === "new_usage") {
                    if (!USAGE_ROOTS.has(child)) return [safeKey, "[REDACTED]"];
                    return [
                        safeKey,
                        item === null || isObject(item)
                            ? walk(item, [...path, key])
                            : null,
                    ];
                }
                if (
                    key === "translation_stats" ||
                    key === "translationStats" ||
                    key === "original_translation_stats"
                ) {
                    if (!STATS_ROOTS.has(child)) return [safeKey, "[REDACTED]"];
                    return [
                        safeKey,
                        item === null || isObject(item)
                            ? walk(item, [...path, key])
                            : null,
                    ];
                }
                if (
                    (isStats &&
                        (key === "timing" ||
                            key === "cost" ||
                            key === "reuse_accounting")) ||
                    (isReuse && key === "new_cost")
                )
                    return [
                        safeKey,
                        item === null || isObject(item)
                            ? walk(item, [...path, key])
                            : null,
                    ];
                if (
                    (isTiming && key !== "reason") ||
                    (isCost && key === "estimated_usd")
                )
                    return [
                        safeKey,
                        typeof item === "number" &&
                        Number.isFinite(item) &&
                        item >= 0
                            ? item
                            : null,
                    ];
                if (
                    /(?:api.?key|api.?url|token|password|secret|authorization|extraData)/i.test(
                        key,
                    ) &&
                    typeof item !== "boolean" &&
                    item !== null
                )
                    return [safeKey, "[REDACTED]"];
                return [safeKey, walk(item, [...path, key])];
            }),
        );
    };
    return walk(input, []);
}

function redactPublicString(value) {
    if (value === "/pdf2zh-mcp/v1") return value;
    return value
        .replace(/Bearer\s+[A-Za-z0-9._~+/=-]{6,}/gi, "Bearer [REDACTED]")
        .replace(/\bsk-[A-Za-z0-9_-]{6,}\b/g, "sk-[REDACTED]")
        .replace(
            /((?:api[_-]?key|apikey|token|password|secret|authorization)\s*["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;}]+)/gi,
            "$1[REDACTED]",
        )
        .replace(/(?:https?|wss?):\/\/[^\s"'<>]+/gi, " [URL] ")
        .replace(/file:\/\/[^\s"'<>]+/gi, " [PATH] ")
        .replace(/(?:[A-Za-z]:[\\/]|\\\\)(?:[^"'<>;\r\n]|'(?=\S))+/g, "[PATH]")
        .replace(
            /(^|[[\s=(:,>"'（{])\/(?!\/)(?!pdf2zh-mcp\/v1(?:$|[\s,;)}\]"']))(?:[^"'<>;\r\n/]|'(?=\S))+\/(?:[^"'<>;\r\n]|'(?=\S))+/g,
            "$1[PATH]",
        );
}

export function redactPublic(value) {
    return sanitizePublicValue(value, (text, maxLength) =>
        redactPublicString(text).slice(0, maxLength),
    );
}

export async function executeToolForMcp(name, args) {
    try {
        const result = redactPublic(await callBridgeTool(name, args));
        const text = JSON.stringify(result, null, 2);
        return {
            content: [{ type: "text", text }],
            ...(result && typeof result === "object" && !Array.isArray(result)
                ? { structuredContent: result }
                : {}),
            isError: false,
        };
    } catch (error) {
        const payload = errorResultPayload(error);
        // Health reports a structured offline status instead of failing hard
        // when the bridge or Zotero is simply not running.
        if (name === "pdf2zh_health") {
            const offlineHealth = {
                ok: false,
                bridge: {
                    running: false,
                    error: payload.error,
                },
                plugin: { reachable: false },
                server: null,
                recovery: payload.error.recovery,
            };
            return {
                content: [
                    {
                        type: "text",
                        text: JSON.stringify(offlineHealth, null, 2),
                    },
                ],
                structuredContent: offlineHealth,
                isError: false,
            };
        }
        return {
            content: [{ type: "text", text: JSON.stringify(payload, null, 2) }],
            isError: true,
        };
    }
}

function safeRpcLabel(value) {
    const s = typeof value === "string" ? value : "";
    return /^[A-Za-z][A-Za-z0-9_]{0,40}(?:\/[A-Za-z][A-Za-z0-9_]{0,40})*$/.test(
        s,
    )
        ? s
        : "<invalid-name>";
}

/** Handle a single JSON-RPC message object; returns a response or null. */
export async function handleRpcMessage(msg) {
    if (!msg || typeof msg !== "object" || msg.jsonrpc !== "2.0") {
        if (msg?.id !== undefined) {
            return {
                jsonrpc: "2.0",
                id: msg.id,
                error: {
                    code: -32600,
                    message: "Invalid JSON-RPC 2.0 request",
                },
            };
        }
        return null;
    }
    const hasId = Object.hasOwn(msg, "id");
    const validId =
        typeof msg.id === "string" ||
        (typeof msg.id === "number" && Number.isSafeInteger(msg.id));
    if (hasId && !validId) {
        return {
            jsonrpc: "2.0",
            id: null,
            error: { code: -32600, message: "Invalid request ID" },
        };
    }
    const isNotification = !hasId;
    const respond = (result) =>
        isNotification ? null : { jsonrpc: "2.0", id: msg.id, result };
    const respondError = (code, message, data) =>
        isNotification
            ? null
            : {
                  jsonrpc: "2.0",
                  id: msg.id,
                  error: { code, message, ...(data ? { data } : {}) },
              };

    const method = msg.method;
    if (typeof method !== "string" || !method) {
        return respondError(-32600, "Invalid JSON-RPC method");
    }
    // Request-only methods cannot have side effects when sent as notifications.
    if (isNotification && !method.startsWith("notifications/")) return null;

    if (method === "initialize") {
        const requested = msg.params?.protocolVersion;
        return respond({
            protocolVersion: MCP_SUPPORTED_VERSIONS.includes(requested)
                ? requested
                : MCP_SUPPORTED_VERSIONS[MCP_SUPPORTED_VERSIONS.length - 1],
            capabilities: { tools: { listChanged: false } },
            serverInfo: {
                name: "zotero-pdf2zh-mcp",
                version: MCP_SERVER_VERSION,
            },
        });
    }
    if (
        method === "notifications/initialized" ||
        method.startsWith("notifications/")
    ) {
        return null;
    }
    if (method === "ping") return respond({});
    if (method === "tools/list") return respond({ tools: TOOLS });
    if (method === "tools/call") {
        const name = msg.params?.name;
        if (!TOOL_NAMES.has(name)) {
            return respondError(
                -32602,
                `Unknown PDF2zh MCP tool: ${safeRpcLabel(name)}`,
            );
        }
        const args =
            msg.params?.arguments === undefined ? {} : msg.params.arguments;
        if (!isObject(args)) {
            return respondError(-32602, "Tool arguments must be an object");
        }
        const result = await executeToolForMcp(name, args);
        return respond(result);
    }
    return respondError(-32601, `Method not found: ${safeRpcLabel(method)}`);
}

export function startStdioServer() {
    const rl = createInterface({
        input: process.stdin,
        crlfDelay: Infinity,
    });
    const writeMessage = (message) => {
        if (!message) return;
        process.stdout.write(`${JSON.stringify(message)}\n`);
    };
    rl.on("line", (line) => {
        const trimmed = line.trim();
        if (!trimmed) return;
        let parsed;
        try {
            parsed = JSON.parse(trimmed);
        } catch {
            writeMessage({
                jsonrpc: "2.0",
                id: null,
                error: { code: -32700, message: "Parse error" },
            });
            return;
        }
        // Handle messages concurrently so a slow health probe never blocks
        // tools/list or pdf2zh_status; JSON-RPC ids correlate responses.
        Promise.resolve()
            .then(() => handleRpcMessage(parsed))
            .then(writeMessage)
            .catch(() => {
                // Never echo raw exception messages/stacks (may contain paths).
                process.stderr.write(
                    "pdf2zh-mcp internal error (exception details omitted)\n",
                );
            });
    });
    const close = () => {
        try {
            rl.close();
        } catch {
            // already closed
        }
    };
    process.stdin.on("end", close);
    process.stdin.on("close", close);
    return rl;
}

const invokedAsScript =
    process.argv[1] &&
    resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (invokedAsScript) {
    startStdioServer();
}
