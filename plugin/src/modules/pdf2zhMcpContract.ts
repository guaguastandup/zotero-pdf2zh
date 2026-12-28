/**
 * Pure contract helpers for the optional PDF2zh MCP bridge.
 * No Zotero globals and no side effects so this module is safe in plan calls
 * and directly unit-testable with Node's type stripping.
 */

export const MCP_BRIDGE_SERVICE = "pdf2zh-mcp";
export const MCP_SCHEMA_VERSION = 1;
export const MCP_BASE_PATH = "/pdf2zh-mcp/v1";
export const MCP_BRIDGE_DISCOVERY_FILENAME = "pdf2zh-mcp-bridge.json";
export const MCP_RUNS_FILENAME = "pdf2zh-mcp-runs.json";
export const MCP_PLAN_TTL_MS = 5 * 60 * 1000;
export const MCP_ITEM_KEY_RE = /^[A-Za-z0-9]{8}$/;
export const MCP_PLAN_ID_RE = /^plan-[A-Za-z0-9-]{1,100}$/;
export const MCP_RUN_ID_RE = /^run-[A-Za-z0-9-]{1,100}$/;

export type McpToolName =
    | "pdf2zh_health"
    | "pdf2zh_plan"
    | "pdf2zh_apply"
    | "pdf2zh_status";

export class McpBridgeError extends Error {
    code: string;
    bridgeStatus: number;
    recovery: string | null;
    details: Record<string, unknown> | null;

    constructor(
        code: string,
        message: string,
        recovery: string | null = null,
        bridgeStatus = 400,
        details: Record<string, unknown> | null = null,
    ) {
        super(message);
        this.name = "McpBridgeError";
        this.code = code;
        this.bridgeStatus = bridgeStatus;
        this.recovery = recovery;
        this.details = details;
    }
}

export function isTruthyFlag(value: unknown): boolean {
    return (
        value === true ||
        value === 1 ||
        value === "true" ||
        value === "True" ||
        value === "TRUE" ||
        value === "1"
    );
}

/**
 * Defense-in-depth redaction for untrusted fallback strings.
 * Structured error paths never pass raw external messages in the first place.
 * Boundaries include `=` and quotes so `path=/...` is covered; apostrophes
 * inside path segments (O'Brien) do not terminate a path, while a closing
 * quote followed by whitespace or punctuation does.
 */
export function redactText(value: unknown, maxLength = 800): string {
    let text = String(value ?? "");
    text = text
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
    text = text.replace(/\s+/g, " ").trim();
    if (text.length > maxLength) {
        return `${text.slice(0, Math.max(0, maxLength - 1))}…`;
    }
    return text;
}

/** Strip URL credentials, query and hash before exposing a Server address. */
export function cleanServerUrl(value: unknown): string {
    return String(value || "")
        .trim()
        .replace(/^(https?:\/\/)[^/@\s]+@/i, "$1")
        .replace(/[?#].*$/, "")
        .replace(/\/+$/, "");
}

export function serverUrlIsLoopback(value: unknown): boolean {
    const s = cleanServerUrl(value).toLowerCase();
    const m = /^https?:\/\/([^/]+)/.exec(s);
    if (!m) return false;
    return /^(?:localhost|127\.\d{1,3}\.\d{1,3}\.\d{1,3}|\[::1\])(?::\d+)?$/.test(
        m[1],
    );
}

/** Services that never send extracted paper text to a cloud provider. */
export function serviceIsLocalOnly(engine: string, service: string): boolean {
    return service === "hymt-local";
}

export interface LlmSummary {
    service: string | null;
    model: string | null;
    apiType: string | null;
    hasApiKey: boolean;
}

/** Safe config projection: never includes apiKey, apiUrl or extraData. */
export function summarizeServerConfig(
    config: Record<string, unknown>,
    llm: LlmSummary | null,
): Record<string, unknown> {
    const flag = (key: string) => isTruthyFlag(config[key]);
    return {
        engine: String(config.engine || ""),
        service: String(config.service || ""),
        next_service: String(config.next_service || ""),
        sourceLang: String(config.sourceLang || ""),
        targetLang: String(config.targetLang || ""),
        mono: flag("mono"),
        dual: flag("dual"),
        mono_cut: flag("mono_cut"),
        dual_cut: flag("dual_cut"),
        crop_compare: flag("crop_compare"),
        compare: flag("compare"),
        noDual: flag("noDual"),
        noMono: flag("noMono"),
        dualMode: String(config.dualMode || ""),
        tableMode: String(config.tableMode || ""),
        serverUrl: config.serverUrl ? "[redacted]" : "",
        server_is_loopback: serverUrlIsLoopback(config.serverUrl),
        llm: llm
            ? {
                  service: llm.service,
                  model: llm.model,
                  apiType: llm.apiType,
                  hasApiKey: Boolean(llm.hasApiKey),
              }
            : null,
    };
}

export function configFingerprintOf(summary: Record<string, unknown>): string {
    return JSON.stringify(summary);
}

export interface ExistingCandidate {
    key: string;
    fileName: string;
    title: string;
    valid: boolean;
}

export function serviceRiskSummary(
    engine: string,
    service: string,
    config: Record<string, unknown>,
    llm: LlmSummary | null,
): Record<string, unknown> {
    const serverUrl = cleanServerUrl(config.serverUrl);
    const loopback =
        typeof config.server_is_loopback === "boolean"
            ? config.server_is_loopback
            : serverUrlIsLoopback(serverUrl);
    const localOnly = serviceIsLocalOnly(engine, service);
    let costLevel = "paid_or_metered_api_possible";
    if (localOnly) costLevel = "local_model_no_model_api_fee";
    else if (service === "siliconflowfree" || service === "glm-flash") {
        costLevel = "free_service_subject_to_provider_limits";
    }
    return {
        server_url: serverUrl ? "[redacted]" : null,
        server_is_loopback: loopback,
        uploads_pdf_to_non_loopback_server: !loopback,
        sends_text_to_external_model: !localOnly,
        cost_level: costLevel,
        cost_notice: localOnly
            ? "本地模型服务 hymt-local 不产生模型 API 费用；仍会将 PDF 发送至配置的 PDF2zh Server。"
            : costLevel === "free_service_subject_to_provider_limits"
              ? "当前为免费/共享模型服务档位，可能受额度、限流或提供商政策变化影响；本工具未调用模型测试费用。"
              : "配置指向可能计费或按量收费的翻译服务；本工具未测试提供商，apply 可能产生真实 API 费用。",
        external_notice: localOnly
            ? "模型推理在本地 hymt-local 完成；PDF 文件仍会发送给 Server 地址。"
            : "PDF 文本/页面会发送给当前配置的模型服务提供商；请先确认目标原文与提供商均可外发。",
        has_llm_api_key_configured: Boolean(llm?.hasApiKey),
    };
}

function isSupplementLike(text: string): boolean {
    return /(?:supplement(?:ary)?|supporting[ _-]?information|附录|补充材料)/i.test(
        text,
    );
}

/**
 * Decide whether existing bilingual children can be safely reused for the
 * exact source attachment. Never guess origin from filename alone: reuse is
 * allowed only when the source is the parent's sole origin PDF.
 */
export function evaluateExistingBilingual(
    candidates: ExistingCandidate[],
    originPdfCount: number,
): {
    matches: ExistingCandidate[];
    reusable: boolean;
    ambiguous: boolean;
    reason: string;
} {
    const matches = candidates.filter(
        (candidate) =>
            candidate.valid &&
            !isSupplementLike(`${candidate.title} ${candidate.fileName}`),
    );
    if (!matches.length) {
        return {
            matches,
            reusable: false,
            ambiguous: false,
            reason: "no_valid_bilingual",
        };
    }
    if (originPdfCount === 1 && matches.length === 1) {
        return {
            matches,
            reusable: true,
            ambiguous: false,
            reason: "single_origin_pdf_and_single_bilingual",
        };
    }
    return {
        matches,
        reusable: false,
        ambiguous: true,
        reason:
            originPdfCount !== 1
                ? "multiple_origin_pdfs_cannot_attribute_by_name"
                : "multiple_bilingual_candidates",
    };
}

export const MCP_RUN_STATES = [
    "running",
    "generated_not_attached",
    "succeeded",
    "failed",
    "needs_verification",
] as const;

export type McpRunState = (typeof MCP_RUN_STATES)[number];

export interface McpSourceSnapshot {
    itemId: number;
    itemKey: string;
    libraryId: number;
    parentId: number;
    parentKey: string;
    parentTitle: string;
    fileName: string;
    filePath: string;
    byteSize: number;
    mtimeMs: number;
    sha256: string;
    originPdfCount: number;
    baselineChildKeys: string[];
}

export interface McpPlanRecord {
    planId: string;
    instanceId: string;
    createdAt: number;
    expiresAt: number;
    endpoint: string;
    source: McpSourceSnapshot;
    configSummary: Record<string, unknown>;
    configHash: string;
    engine: string;
    service: string;
    model: string | null;
    llm: LlmSummary | null;
    expectedDual: boolean;
    outputTypes: string[];
    reuseExisting: boolean;
    existingBilingualKey: string | null;
    existingStatus: string;
    existingBilingualKeys: string[];
    originPdfCount: number;
    blockedReason: string | null;
    appliedRunId: string | null;
}

export interface McpVerificationEvidence {
    checkedAt: number;
    libraryOk: boolean;
    parentOk: boolean;
    sourceOk: boolean;
    sourceUnchanged: boolean;
    attachmentKeyIndependent: boolean;
    attachmentUnderExpectedParent: boolean;
    pdfReadable: boolean;
    /** Auxiliary only: filename/title marker never proves success by itself. */
    bilingualMarkerOk: boolean;
    bilingualItemKey: string | null;
    /** Strong evidence chain added for evidence-based verification. */
    serverBilingualConfirmed: boolean;
    outputSha256Match: boolean;
    importedAttachmentKeyRecorded: boolean;
    uniqueCandidate: boolean;
    nonEmptyPdf: boolean;
    outputAmbiguous: boolean;
    deltaCandidate: boolean;
    failureReasons: string[];
}

export interface McpImportedOutput {
    fileName: string;
    attachmentKey: string | null;
    sha256: string | null;
    bilingual: boolean;
    imported: boolean;
}

export interface McpUsageSection {
    input_tokens: number | null;
    cached_input_tokens: number | null;
    output_tokens: number | null;
    total_tokens: number | null;
}

export interface McpUsageStats {
    model: string | null;
    input_tokens: number | null;
    cached_input_tokens: number | null;
    output_tokens: number | null;
    total_tokens: number | null;
    source: string;
    reason: string | null;
    main_translator: McpUsageSection | null;
    total_token_usage: McpUsageSection | null;
}

export interface McpTimingStats {
    server_seconds: number | null;
    end_to_end_seconds: number | null;
    engine_seconds: number | null;
    reason: string | null;
}

export interface McpReuseAccounting {
    original_run_id: string | null;
    /** Statistics of the original translation run (never a new charge). */
    original_translation_stats: McpTranslationStatistics | null;
    new_model_call: false;
    new_usage: null;
    new_cost: McpCostStats;
    no_double_billing: true;
    billing_note: string;
}

export interface McpCostStats {
    estimated_usd: number | null;
    pricing_source: string | null;
    pricing_version: string | null;
    is_estimate: boolean;
    reason: string | null;
}

export interface McpTranslationStatistics {
    usage: McpUsageStats;
    timing: McpTimingStats;
    cost: McpCostStats;
    available: boolean;
    /** Present for runs that only reused an already translated attachment. */
    reuse_accounting?: McpReuseAccounting | null;
}

const SAFE_REASON_RE = /^[a-z0-9_]{1,80}$/;
const SAFE_LABEL_RE = /^[A-Za-z0-9][A-Za-z0-9._:@+/-]{0,119}$/;

function safeStatsLabel(value: unknown): string | null {
    if (typeof value !== "string") return null;
    const s = value.trim();
    if (
        !s ||
        !SAFE_LABEL_RE.test(s) ||
        s.includes("..") ||
        /^[A-Za-z]:[\\/]/.test(s)
    )
        return null;
    if (s.startsWith("/") || s.includes("\\") || s.includes("://")) return null;
    return s;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
    return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function safeReason(value: unknown): string | null {
    if (typeof value !== "string") return null;
    const s = value.trim();
    return SAFE_REASON_RE.test(s) ? s : null;
}

function finiteNumberOrNull(value: unknown, integer = false): number | null {
    if (typeof value !== "number" || !Number.isFinite(value) || value < 0)
        return null;
    if (integer && !Number.isSafeInteger(value)) return null;
    return value;
}

export function emptyUsageStats(reason: string): McpUsageStats {
    return {
        model: null,
        input_tokens: null,
        cached_input_tokens: null,
        output_tokens: null,
        total_tokens: null,
        source: "unavailable",
        reason: safeReason(reason) || "usage_unavailable",
        main_translator: null,
        total_token_usage: null,
    };
}

export function emptyTimingStats(reason: string): McpTimingStats {
    return {
        server_seconds: null,
        end_to_end_seconds: null,
        engine_seconds: null,
        reason: safeReason(reason) || "timing_unavailable",
    };
}

export function emptyCostStats(reason: string): McpCostStats {
    return {
        estimated_usd: null,
        pricing_source: null,
        pricing_version: null,
        is_estimate: false,
        reason: safeReason(reason) || "cost_unavailable",
    };
}

function normalizeUsageSection(value: unknown): McpUsageSection | null {
    if (!isPlainObject(value)) return null;
    const section: McpUsageSection = {
        input_tokens: finiteNumberOrNull(value.input_tokens, true),
        cached_input_tokens: finiteNumberOrNull(
            value.cached_input_tokens,
            true,
        ),
        output_tokens: finiteNumberOrNull(value.output_tokens, true),
        total_tokens: finiteNumberOrNull(value.total_tokens, true),
    };
    return section.input_tokens !== null ||
        section.cached_input_tokens !== null ||
        section.output_tokens !== null ||
        section.total_tokens !== null
        ? section
        : null;
}

function normalizeUsageStats(
    value: unknown,
    fallbackReason: string,
): McpUsageStats {
    if (!isPlainObject(value)) return emptyUsageStats(fallbackReason);
    const section = {
        input_tokens: finiteNumberOrNull(value.input_tokens, true),
        cached_input_tokens: finiteNumberOrNull(
            value.cached_input_tokens,
            true,
        ),
        output_tokens: finiteNumberOrNull(value.output_tokens, true),
        total_tokens: finiteNumberOrNull(value.total_tokens, true),
    };
    const main = normalizeUsageSection(value.main_translator);
    const total = normalizeUsageSection(value.total_token_usage);
    const hasTokens =
        section.input_tokens !== null ||
        section.cached_input_tokens !== null ||
        section.output_tokens !== null ||
        section.total_tokens !== null ||
        main !== null ||
        total !== null;
    const source = safeStatsLabel(value.source) || "unavailable";
    const reason = safeReason(value.reason);
    if (!hasTokens) {
        return {
            model: safeStatsLabel(value.model),
            ...section,
            source: "unavailable",
            reason: reason || fallbackReason,
            main_translator: null,
            total_token_usage: null,
        };
    }
    return {
        model: safeStatsLabel(value.model),
        ...section,
        source,
        reason,
        main_translator: main,
        total_token_usage: total,
    };
}

function normalizeTimingStats(
    value: unknown,
    fallbackReason: string,
): McpTimingStats {
    if (!isPlainObject(value)) return emptyTimingStats(fallbackReason);
    const server = finiteNumberOrNull(value.server_seconds);
    const endToEnd = finiteNumberOrNull(value.end_to_end_seconds);
    const engine = finiteNumberOrNull(value.engine_seconds);
    if (server === null && endToEnd === null && engine === null) {
        return emptyTimingStats(safeReason(value.reason) || fallbackReason);
    }
    return {
        server_seconds: server,
        end_to_end_seconds: endToEnd,
        engine_seconds: engine,
        reason: safeReason(value.reason),
    };
}

function normalizeCostStats(
    value: unknown,
    fallbackReason: string,
): McpCostStats {
    if (!isPlainObject(value)) return emptyCostStats(fallbackReason);
    const estimated = finiteNumberOrNull(value.estimated_usd);
    if (estimated === null) {
        return {
            ...emptyCostStats(safeReason(value.reason) || fallbackReason),
            pricing_source: safeStatsLabel(value.pricing_source),
            pricing_version: safeStatsLabel(value.pricing_version),
            is_estimate: value.is_estimate === true,
        };
    }
    return {
        estimated_usd: estimated,
        pricing_source: safeStatsLabel(value.pricing_source),
        pricing_version: safeStatsLabel(value.pricing_version),
        is_estimate: value.is_estimate !== false,
        reason: safeReason(value.reason),
    };
}

/**
 * Normalize Server-reported translation statistics. Missing fields never
 * become fake zeros: they stay null with a fixed reason code.
 */
function normalizeReuseAccounting(value: unknown): McpReuseAccounting | null {
    if (!isPlainObject(value)) return null;
    const originalRunId =
        typeof value.original_run_id === "string" &&
        /^run-[A-Za-z0-9-]{1,100}$/.test(value.original_run_id)
            ? value.original_run_id
            : null;
    const originalStats =
        value.original_translation_stats === null ||
        value.original_translation_stats === undefined
            ? null
            : normalizeTranslationStatistics(
                  value.original_translation_stats,
                  "original_translation_statistics_unavailable",
              );
    const newCostRaw = isPlainObject(value.new_cost) ? value.new_cost : {};
    const newCost = normalizeCostStats(
        newCostRaw,
        newCostRaw.reason === "no_new_model_call"
            ? "no_new_model_call"
            : "new_cost_unavailable",
    );
    return {
        original_run_id: originalRunId,
        original_translation_stats: originalStats,
        new_model_call: false,
        new_usage: null,
        new_cost: newCost,
        no_double_billing: true,
        billing_note:
            typeof value.billing_note === "string" &&
            value.billing_note.trim() &&
            !/[\\/]|:\/\//.test(value.billing_note)
                ? value.billing_note.trim().slice(0, 300)
                : "Reused historical translation: this run made no new model call and adds no new cost; original statistics are recorded separately.",
    };
}

export function normalizeTranslationStatistics(
    raw: unknown,
    fallbackReason = "server_did_not_report_statistics",
): McpTranslationStatistics {
    const root = isPlainObject(raw) ? raw : {};
    const nested = isPlainObject(root.translationStats)
        ? root.translationStats
        : root;
    const usage = normalizeUsageStats(nested.usage, fallbackReason);
    const timing = normalizeTimingStats(
        nested.timing,
        "server_did_not_report_timing",
    );
    const cost = normalizeCostStats(
        nested.cost,
        usage.source === "unavailable"
            ? usage.reason || "usage_unavailable"
            : "server_did_not_report_cost",
    );
    const available =
        usage.source !== "unavailable" &&
        (usage.total_tokens !== null ||
            usage.input_tokens !== null ||
            usage.output_tokens !== null);
    const reuseAccounting = normalizeReuseAccounting(
        nested.reuse_accounting ?? root.reuse_accounting,
    );
    return {
        usage,
        timing,
        cost,
        available,
        ...(reuseAccounting ? { reuse_accounting: reuseAccounting } : {}),
    };
}

export function normalizeStoredTranslationStatistics(
    value: unknown,
): McpTranslationStatistics | null {
    if (!isPlainObject(value)) return null;
    const normalized = normalizeTranslationStatistics(
        value,
        "statistics_unavailable",
    );
    return normalized;
}

export interface McpRunRecord {
    runId: string;
    planId: string;
    instanceId: string;
    state: McpRunState;
    phase: string;
    reused: boolean;
    sourceItemId: number;
    sourceKey: string;
    sourceSha256: string;
    outputSha256?: string | null;
    outputAmbiguous?: boolean;
    mayHaveSubmitted?: boolean;
    parentId: number;
    parentKey: string;
    libraryId: number;
    baselineChildKeys: string[];
    expectedBilingualKey: string | null;
    importedAttachmentKeys: string[];
    candidateAttachmentKeys: string[];
    serverTaskId: string | null;
    approvedConfigHash?: string | null;
    workerProcessId?: number | null;
    workActive?: boolean;
    serverOutputs: string[];
    serverConfirmedBilingual?: boolean;
    bilingualOutputName?: string | null;
    importedOutputs?: McpImportedOutput[];
    translationStats?: McpTranslationStatistics | null;
    reuseOfRunId?: string | null;
    progressPercent: number | null;
    errorCode: string | null;
    errorMessage: string | null;
    recovery: string | null;
    startedAt: number;
    finishedAt: number | null;
    verification: McpVerificationEvidence | null;
}

function safeFieldLabel(value: unknown): string {
    const s = typeof value === "string" ? value : "";
    return /^[A-Za-z_][A-Za-z0-9_]{0,40}$/.test(s) ? s : "<invalid-field>";
}

function requirePlainObject(args: unknown): Record<string, unknown> {
    if (!args || typeof args !== "object" || Array.isArray(args)) {
        throw new McpBridgeError(
            "invalid_arguments",
            "Tool arguments must be a JSON object.",
            null,
            400,
        );
    }
    return args as Record<string, unknown>;
}

function rejectUnknownFields(
    args: Record<string, unknown>,
    allowed: string[],
): void {
    const unknown = Object.keys(args).filter((key) => !allowed.includes(key));
    if (unknown.length) {
        throw new McpBridgeError(
            "unknown_field",
            `Unknown argument field: ${safeFieldLabel(unknown[0])}`,
            `仅允许字段: ${allowed.join(", ") || "(无)"}`,
            400,
        );
    }
}

export function validateToolArguments(
    toolName: McpToolName,
    rawArgs: unknown,
): Record<string, unknown> {
    const args = requirePlainObject(rawArgs ?? {});
    if (toolName === "pdf2zh_health") {
        rejectUnknownFields(args, []);
        return {};
    }
    if (toolName === "pdf2zh_plan") {
        rejectUnknownFields(args, ["item_key"]);
        const key = args.item_key;
        if (typeof key !== "string" || !MCP_ITEM_KEY_RE.test(key)) {
            throw new McpBridgeError(
                "invalid_item_key",
                "item_key must be an 8-character Zotero attachment key.",
                "传入个人库原文 PDF 子附件的精确 8 位键，不要传父条目键或文件路径",
                400,
            );
        }
        return { item_key: key };
    }
    if (toolName === "pdf2zh_apply") {
        rejectUnknownFields(args, ["plan_id", "user_approved"]);
        const planId = args.plan_id;
        if (typeof planId !== "string" || !MCP_PLAN_ID_RE.test(planId)) {
            throw new McpBridgeError(
                "invalid_plan_id",
                "plan_id must be a plan-... identifier returned by pdf2zh_plan.",
                "先调用 pdf2zh_plan 获取有效 plan_id",
                400,
            );
        }
        if (args.user_approved !== true) {
            throw new McpBridgeError(
                "approval_required",
                "Explicit user approval is required: pass user_approved: true only after showing the plan and obtaining user consent.",
                "向用户展示 plan 摘要并取得明确同意后再调用 apply",
                403,
            );
        }
        return { plan_id: planId, user_approved: true };
    }
    if (toolName === "pdf2zh_status") {
        rejectUnknownFields(args, ["run_id"]);
        const runId = args.run_id;
        if (typeof runId !== "string" || !MCP_RUN_ID_RE.test(runId)) {
            throw new McpBridgeError(
                "invalid_run_id",
                "run_id must be a run-... identifier returned by pdf2zh_apply.",
                "使用 pdf2zh_apply 返回的 run_id 查询",
                400,
            );
        }
        return { run_id: runId };
    }
    const label =
        typeof toolName === "string" &&
        /^[A-Za-z][A-Za-z0-9_]{0,40}$/.test(toolName)
            ? toolName
            : "<invalid-tool>";
    throw new McpBridgeError(
        "unknown_tool",
        `Unknown PDF2zh MCP tool: ${label}`,
        null,
        400,
    );
}

const K256 = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1,
    0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
    0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
    0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
    0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
    0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
    0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
    0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
    0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

/** Pure JS SHA-256 (Zotero sandbox has no guaranteed crypto.subtle). */
export function sha256Hex(input: Uint8Array): string {
    const len = input.length;
    const bitLenHi = Math.floor((len * 8) / 0x100000000);
    const bitLenLo = (len * 8) >>> 0;
    const totalLen = ((len + 9 + 63) >> 6) << 6;
    const bytes = new Uint8Array(totalLen);
    bytes.set(input);
    bytes[len] = 0x80;
    const dv = new DataView(bytes.buffer);
    dv.setUint32(totalLen - 8, bitLenHi, false);
    dv.setUint32(totalLen - 4, bitLenLo, false);

    let h0 = 0x6a09e667;
    let h1 = 0xbb67ae85;
    let h2 = 0x3c6ef372;
    let h3 = 0xa54ff53a;
    let h4 = 0x510e527f;
    let h5 = 0x9b05688c;
    let h6 = 0x1f83d9ab;
    let h7 = 0x5be0cd19;
    const w = new Int32Array(64);
    const rotr = (x: number, n: number) => (x >>> n) | (x << (32 - n));

    for (let offset = 0; offset < totalLen; offset += 64) {
        for (let i = 0; i < 16; i++) w[i] = dv.getInt32(offset + i * 4, false);
        for (let i = 16; i < 64; i++) {
            const s0 =
                rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
            const s1 =
                rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
            w[i] = (w[i - 16] + s0 + w[i - 7] + s1) | 0;
        }
        let a = h0,
            b = h1,
            c = h2,
            d = h3,
            e = h4,
            f = h5,
            g = h6,
            h = h7;
        for (let i = 0; i < 64; i++) {
            const s1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
            const ch = (e & f) ^ (~e & g);
            const temp1 = (h + s1 + ch + (K256[i] | 0) + w[i]) | 0;
            const s0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
            const maj = (a & b) ^ (a & c) ^ (b & c);
            const temp2 = (s0 + maj) | 0;
            h = g;
            g = f;
            f = e;
            e = (d + temp1) | 0;
            d = c;
            c = b;
            b = a;
            a = (temp1 + temp2) | 0;
        }
        h0 = (h0 + a) | 0;
        h1 = (h1 + b) | 0;
        h2 = (h2 + c) | 0;
        h3 = (h3 + d) | 0;
        h4 = (h4 + e) | 0;
        h5 = (h5 + f) | 0;
        h6 = (h6 + g) | 0;
        h7 = (h7 + h) | 0;
    }
    return [h0, h1, h2, h3, h4, h5, h6, h7]
        .map((x) => (x >>> 0).toString(16).padStart(8, "0"))
        .join("");
}
