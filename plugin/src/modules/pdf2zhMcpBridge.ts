/**
 * Optional, default-off local bridge for the PDF2zh MCP V1 contract.
 *
 * The bridge registers one localhost-only Zotero.Server endpoint protected by
 * a per-start random Bearer token and browser-origin checks. It only resolves
 * exact personal-library origin PDF attachment keys, reuses the plugin's shared
 * processing chain (PDF2zhHelperFactory.runSharedTasks) after explicit user
 * approval, and confirms success by reading Zotero back.
 */

import axios from "axios";
import {
    version as pluginVersion,
    config as pluginConfig,
} from "../../package.json";
import { getPref } from "../utils/prefs";
import { PDF2zhHelperFactory } from "./pdf2zhHelper";
import type { McpEffectiveOptions } from "./pdf2zhHelper";
import { discoverLocalServerHealth } from "./pdf2zhServerErrors";
import { sanitizePublicValue } from "./pdf2zhPublicSanitizer";
import { mergeRunEvidence } from "./pdf2zhMcpRunMerge";
import { publicStatsForRun } from "./pdf2zhMcpPublicStats";
import {
    leafName,
    isBilingualOutputName,
    responseBilingualOutputs,
    normalizeImportedOutputEntries,
    mergeImportedOutputs,
    recordKey,
    titleSuggestsBilingual,
    runConfirmedBilingual,
    bilingualOutputNameFor,
} from "./pdf2zhMcpEvidence";
import {
    classifyPDFFileName,
    isPDFPath,
    validatePDFBytes,
} from "./pdf2zhAttachmentUtils";
import {
    MCP_BASE_PATH,
    MCP_BRIDGE_DISCOVERY_FILENAME,
    MCP_BRIDGE_SERVICE,
    MCP_PLAN_TTL_MS,
    MCP_RUNS_FILENAME,
    MCP_SCHEMA_VERSION,
    McpBridgeError,
    cleanServerUrl,
    emptyCostStats,
    emptyTimingStats,
    emptyUsageStats,
    isTruthyFlag,
    normalizeStoredTranslationStatistics,
    normalizeTranslationStatistics,
    redactText,
    serviceRiskSummary,
    serverUrlIsLoopback,
    sha256Hex,
    summarizeServerConfig,
    validateToolArguments,
} from "./pdf2zhMcpContract";
import type {
    ExistingCandidate,
    LlmSummary,
    McpImportedOutput,
    McpPlanRecord,
    McpReuseAccounting,
    McpRunRecord,
    McpRunState,
    McpToolName,
    McpTranslationStatistics,
    McpVerificationEvidence,
} from "./pdf2zhMcpContract";

const RUN_TIMEOUT_MS = 30 * 60 * 1000;
const activeWorkInProcess = new Set<string>();
const ALLOWED_HTTP_STATUSES = new Set([
    200, 201, 204, 400, 403, 404, 409, 412, 500, 501, 503, 504,
]);

type ConfigMap = Record<string, any>;

export interface BridgeItem {
    id: number;
    key: string;
    libraryID: number;
    parentItemID?: number | false | null;
    deleted?: boolean;
    attachmentLinkMode?: number;
    attachmentContentType?: string;
    isAttachment(): boolean;
    isRegularItem(): boolean;
    getField(field: string): unknown;
    getFilePath(): string | false | null;
    getAttachments(): number[];
    isInTrash?(): boolean;
}

export interface BridgeHelper {
    getValidatedServerConfig(
        endpoint: string,
    ): ConfigMap & { serverUrl: string };
    buildTaskForItem(
        item: any,
        endpoint: string,
        config: any,
    ): Promise<{ fileName: string; item: any; config: any; endpoint: string }>;
    runSharedTasks(
        tasks: Array<{
            fileName: string;
            item: any;
            config: any;
            endpoint: string;
        }>,
        options: {
            importedItems?: any[];
            onProgress?: (update: Record<string, any>) => void;
            onResponse?: (response: Record<string, unknown>) => void;
            onSourceBytes?: (bytes: Uint8Array) => void;
            onOutputBytes?: (name: string, bytes: Uint8Array) => Promise<void>;
            onOutputImported?: (info: {
                fileName: string;
                attachmentKey: string;
            }) => void;
            beforeSubmit?: (config: ConfigMap) => Promise<void> | void;
            resumeTaskId?: string;
            beforeResume?: (config: ConfigMap) => Promise<void> | void;
            onTaskAccepted?: (taskId: string) => Promise<void> | void;
            onTaskConfirmedFailure?: () => void;
            mcpContext?: McpEffectiveOptions;
        },
    ): Promise<{
        total: number;
        succeeded: number;
        failed: number;
        cancelled: number;
        errors: string[];
        serverUrls: string[];
    }>;
    getActiveLLMApiConfig(service: string): any;
    getMcpEffectiveOptions(config: ConfigMap): Promise<McpEffectiveOptions>;
}

export interface BridgeDeps {
    now(): number;
    randomHex(byteCount: number): string;
    getUserLibraryID(): number;
    getItemByKeyAsync(
        libraryID: number,
        key: string,
    ): Promise<BridgeItem | null | false>;
    getItemByKeyAnyLibraryAsync?(
        key: string,
    ): Promise<BridgeItem | null | false>;
    getItemById(id: number): BridgeItem | null | false;
    fileExists(path: string): Promise<boolean>;
    readFileBytes(path: string): Promise<Uint8Array>;
    fileStat(path: string): Promise<{ size: number; lastModified: number }>;
    readTextFile(path: string): Promise<string | null>;
    writeTextFile(path: string, content: string): Promise<void>;
    withRunStoreLock<T>(action: () => Promise<T>): Promise<T>;
    removeFile(path: string): Promise<void>;
    runsFilePath(): string;
    log(message: string): void;
    getPref(key: string): unknown;
    helper: BridgeHelper;
    discoverServerHealth(url: string): Promise<Record<string, unknown>>;
    isLinkModeLinkedUrl(mode: number | undefined): boolean;
    isPluginAlive(): boolean;
    getProcessId?(): number | null;
    runTimeoutMs?: number;
}

interface ResolvedSource {
    snapshot: {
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
    };
    item: BridgeItem;
    parent: BridgeItem;
    children: BridgeItem[];
}

type ExistingTrust = "trusted" | "suspected" | "unconfirmable" | "manual";

interface ExistingCandidateDetail {
    key: string;
    fileName: string;
    trust: ExistingTrust;
    valid: boolean;
    proven: boolean;
    bilingualMarker: boolean;
    recordedByRun: boolean;
    hashMatchesRun: boolean;
    hashConflict: boolean;
}

interface ExistingInspection {
    status: "none" | "reusable" | "ambiguous";
    matches: ExistingCandidate[];
    allDualKeys: string[];
    invalidDualKeys: string[];
    originPdfCount: number;
    reason: string;
    details: ExistingCandidateDetail[];
    suspectedKeys: string[];
    unconfirmableKeys: string[];
}

function allParentChildren(
    parent: BridgeItem | null,
    deps: BridgeDeps,
): BridgeItem[] {
    const out: BridgeItem[] = [];
    if (parent) {
        for (const id of parent.getAttachments() || []) {
            const child = deps.getItemById(id);
            if (child && typeof child === "object" && !child.deleted) {
                out.push(child);
            }
        }
    }
    return out;
}

function errorText(error: unknown): string {
    return error instanceof Error
        ? error.message
        : String(error ?? "Unknown error");
}

const SAFE_ERROR_CODE_RE = /^[a-z0-9_]{1,64}$/;
const SAFE_PHASE_RE = /^[A-Za-z0-9_-]{1,40}$/;
const SAFE_TASK_ID_RE = /^[A-Za-z0-9_-]{1,80}$/;

/**
 * Safe log label for exceptions: class name and errno-style code only.
 * Never includes error.message, cause, stack, URLs or filesystem paths.
 */
function safeErrorLogTag(error: unknown): string {
    const rawName =
        error && typeof error === "object"
            ? String((error as { name?: unknown }).name || "Error")
            : "Error";
    const name = /^[A-Za-z][A-Za-z0-9_.]{0,40}$/.test(rawName)
        ? rawName
        : "Error";
    const rawCode =
        error && typeof error === "object"
            ? String((error as { code?: unknown }).code || "")
            : "";
    const code = /^[A-Z][A-Z0-9_]{1,39}$/.test(rawCode) ? rawCode : "";
    return code ? `${name}(${code})` : name;
}

/** Fixed whitelist messages for run failures; raw external errors are never stored. */
const RUN_ERROR_MESSAGES: Record<string, string> = {
    preflight_or_validation_failed:
        "翻译预检或源文件校验未通过，翻译请求未提交（外部异常详情已省略，以避免泄露本地路径或凭据）",
    translation_failed:
        "翻译请求已提交，但 Server 任务返回失败或被取消（Server 底层错误文本已按安全策略省略）",
    import_or_partial_failure:
        "Server 已返回结果或部分附件已导入，但未完整挂回（底层导入错误文本已按安全策略省略）",
    run_timeout: "任务超过 MCP 本地等待上限，后台插件任务可能仍在运行",
    run_timeout_unconfirmed: "任务超过等待上限仍未返回终态",
    server_task_unconfirmed: "Server 已受理任务，但当前无法确认其最终状态",
    run_interrupted_or_error:
        "翻译请求提交后发生执行异常，当前结果无法确认（底层异常文本与堆栈已省略）",
    interrupted_by_reload: "插件重载或 Zotero 重启时任务仍在执行，结果待核实",
    submission_uncertain:
        "运行记录提示可能已提交但结果未确认，已阻断自动重发（历史错误文本已省略）",
    unexpected_runner_error:
        "MCP 执行器发生未预期异常，运行结果待核实（底层异常详情已省略）",
    verification_failed:
        "插件流程返回完成，但回读 Zotero 未确认目标父条目下的独立可读双语 PDF",
    post_success_check_failed:
        "此前已核对成功的双语附件当前未通过 Zotero 回读（可能被删除、移动或文件损坏）",
    existing_reuse_failed:
        "已有双语附件复核失败（文件或父条目状态不符），未发起新翻译",
};

const DEFAULT_RUN_ERROR_MESSAGE =
    "运行未成功；底层异常文本已按安全策略省略，请结合 error code、phase 与恢复建议核对";

function runErrorMessageFor(code: string | null | undefined): string {
    if (code && Object.prototype.hasOwnProperty.call(RUN_ERROR_MESSAGES, code))
        return RUN_ERROR_MESSAGES[code];
    return DEFAULT_RUN_ERROR_MESSAGE;
}

/** Fixed recovery guidance derived only from trusted error code and run state. */
const RUN_RECOVERIES: Record<string, string> = {
    server_task_unconfirmed:
        "请稍后查询本 run；系统只查询已受理任务，不会重新提交翻译。",
    preflight_or_validation_failed:
        "预检或文件校验在提交翻译请求前失败，未产生模型计费且预约已释放。修复 Server 连通性或预检问题后重新 plan/apply。",
    translation_failed:
        "请求可能已提交；请先核对 Server 任务和已有输出，勿盲目重发。",
    import_or_partial_failure:
        "译文已生成或部分导入，不要直接重新翻译。请先在父条目附件和 PDF2zh Server 的 translated 目录中查找已有输出并手动挂回缺失文件，然后重新调用 pdf2zh_status 复核。",
    run_timeout:
        "不要立即重发！后台翻译或 Server 任务可能仍在继续。请稍后再次调用 pdf2zh_status（若随后完成并正确挂回会自动转为成功）或人工检查父条目与 Server 任务状态。",
    run_timeout_unconfirmed: "请人工核对父条目与 Server 任务状态，不要直接重发",
    run_interrupted_or_error:
        "无法确认请求是否已完整结束；请先查询父条目附件和 Server 任务列表，避免重复计费。插件重载后本 run 状态会被保留并回读核对。",
    interrupted_by_reload:
        "查询本 run 并核对已有产物；无法证明归属时人工检查，切勿重复提交。",
    submission_uncertain:
        "记录提示可能已提交但结果未确认；请核对父条目附件与 Server 任务，切勿直接重发",
    unexpected_runner_error:
        "执行器出现异常，请先回读父条目确认是否已有双语附件，不要盲目重发",
    verification_failed:
        "请人工打开目标父条目核对附件；确认没有正确挂回前不要重复发起翻译。已导入的文件可保留或手动处理。",
    post_success_check_failed: "人工检查目标父条目下的附件键与文件路径",
    existing_reuse_failed:
        "人工检查父条目下该附件文件是否完整；需要翻译时重新 plan",
};

const DEFAULT_RUN_RECOVERY =
    "请先人工核对目标父条目附件与 PDF2zh Server 任务状态；未确认结果前不要重复提交可能已发起的翻译。";

function runRecoveryFor(
    run: Pick<McpRunRecord, "state" | "errorCode">,
): string | null {
    if (run.state === "succeeded" || run.state === "running") return null;
    if (
        run.errorCode &&
        Object.prototype.hasOwnProperty.call(RUN_RECOVERIES, run.errorCode)
    )
        return RUN_RECOVERIES[run.errorCode];
    if (run.state !== "failed" && run.state !== "needs_verification")
        return null;
    return DEFAULT_RUN_RECOVERY;
}

/** Normalize persisted/in-memory run error fields to safe structured values. */
function normalizeRunErrorFields<T extends McpRunRecord>(run: T): T {
    run.phase = SAFE_PHASE_RE.test(String(run.phase || ""))
        ? run.phase
        : "unknown_phase";
    if (run.errorCode !== null && run.errorCode !== undefined) {
        run.errorCode =
            typeof run.errorCode === "string" &&
            SAFE_ERROR_CODE_RE.test(run.errorCode)
                ? run.errorCode
                : "unknown_run_error";
    } else {
        run.errorCode = null;
    }
    run.errorMessage =
        run.errorCode || run.errorMessage
            ? runErrorMessageFor(run.errorCode)
            : null;
    if (
        !run.errorCode &&
        !run.errorMessage &&
        (run.state === "failed" || run.state === "needs_verification")
    ) {
        run.errorMessage = runErrorMessageFor(null);
    }
    run.recovery = runRecoveryFor(run);
    run.serverTaskId =
        typeof run.serverTaskId === "string" &&
        SAFE_TASK_ID_RE.test(run.serverTaskId)
            ? run.serverTaskId
            : null;
    run.serverOutputs = Array.isArray(run.serverOutputs)
        ? run.serverOutputs
              .filter((f) => typeof f === "string")
              .map((f) => leafName(f))
              .slice(0, 20)
        : [];
    if (typeof run.serverConfirmedBilingual !== "boolean")
        delete run.serverConfirmedBilingual;
    run.bilingualOutputName =
        typeof run.bilingualOutputName === "string" &&
        isPDFPath(leafName(run.bilingualOutputName)) &&
        !run.bilingualOutputName.includes("/") &&
        !run.bilingualOutputName.includes("\\")
            ? leafName(run.bilingualOutputName)
            : null;
    run.importedOutputs = normalizeImportedOutputEntries(run.importedOutputs);
    run.translationStats = run.translationStats
        ? normalizeStoredTranslationStatistics(run.translationStats)
        : null;
    run.reuseOfRunId =
        typeof run.reuseOfRunId === "string" &&
        /^run-[A-Za-z0-9-]{1,100}$/.test(run.reuseOfRunId)
            ? run.reuseOfRunId
            : null;
    return run;
}

function safeFieldLabel(value: unknown): string {
    const s = typeof value === "string" ? value : "";
    return /^[A-Za-z_][A-Za-z0-9_]{0,40}$/.test(s) ? s : "<invalid-field>";
}

function safeToolLabel(value: unknown): string {
    const s = typeof value === "string" ? value : "";
    return /^[A-Za-z][A-Za-z0-9_]{0,40}$/.test(s) ? s : "<invalid-tool>";
}

function safeContentTypeLabel(value: unknown): string {
    const s = typeof value === "string" ? value : "";
    return s && /^[A-Za-z0-9.+_-]{1,40}$/.test(s) ? s : "unknown";
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
    return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function stableStringify(value: unknown): string {
    if (value === null || typeof value !== "object")
        return JSON.stringify(value);
    if (Array.isArray(value)) {
        return `[${value.map((item) => stableStringify(item)).join(",")}]`;
    }
    const obj = value as Record<string, unknown>;
    const keys = Object.keys(obj).sort();
    return `{${keys
        .map((key) => `${JSON.stringify(key)}:${stableStringify(obj[key])}`)
        .join(",")}}`;
}

function safeHttpStatus(status: number): number {
    return ALLOWED_HTTP_STATUSES.has(status) ? status : 500;
}

function utf8Bytes(text: string): Uint8Array {
    return new TextEncoder().encode(text);
}

function sanitizePublic(value: unknown): unknown {
    return sanitizePublicValue(value, redactText);
}

const STATE_LABELS: Record<McpRunState, string> = {
    running: "执行中",
    generated_not_attached: "已生成未挂回",
    succeeded: "成功",
    failed: "失败",
    needs_verification: "结果待核实",
};

export class PDF2zhMcpBridgeCore {
    private readonly deps: BridgeDeps;
    private readonly instanceId: string;
    private enabled = false;
    private token = "";
    private readonly plans = new Map<string, McpPlanRecord>();
    private readonly runs = new Map<string, McpRunRecord>();
    private storedRuns = new Map<string, McpRunRecord>();
    private readonly applyingPlans = new Set<string>();
    private readonly applyWaiters = new Map<string, Array<() => void>>();
    private readonly inFlightBySource = new Map<number, string>();
    private readonly importedByRun = new Map<string, any[]>();
    private readonly activeWork = activeWorkInProcess;
    private readonly recovering = new Set<string>();
    private runsLoaded = false;
    private loadPromise: Promise<void> | null = null;
    private persistQueue: Promise<void> = Promise.resolve();
    private runsLoadError: Error | null = null;

    constructor(deps: BridgeDeps) {
        this.deps = deps;
        this.instanceId = `inst-${deps.randomHex(16)}`;
    }

    getInstanceId(): string {
        return this.instanceId;
    }

    setRunningState(enabled: boolean, token = ""): void {
        this.enabled = enabled;
        this.token = token;
    }

    isBridgeActive(): boolean {
        return (
            this.enabled &&
            this.deps.isPluginAlive() &&
            this.deps.getPref("mcpEnabled") === true
        );
    }

    async loadPersistedRuns(): Promise<void> {
        await this.ensureRunsLoaded();
        // Migration is an enable/reload operation, never a side effect of plan.
        await this.deps.withRunStoreLock(async () => {
            if (!(await this.mergeStoredRuns())) return;
            for (const run of this.runs.values()) {
                if (
                    run.instanceId !== this.instanceId &&
                    run.state === "running"
                ) {
                    run.state = "needs_verification";
                    run.mayHaveSubmitted = true;
                    run.errorCode = "interrupted_by_reload";
                    run.errorMessage =
                        "插件重载或 Zotero 重启时任务仍在执行，结果待核实";
                    run.recovery =
                        "查询本 run 并核对已有产物；无法证明归属时人工检查，切勿重复提交。";
                    run.finishedAt = run.finishedAt ?? this.deps.now();
                }
            }
            await this.writeRunsLocked();
        });
    }

    private async ensureRunsLoaded(): Promise<void> {
        if (this.runsLoadError) throw this.runsLoadError;
        if (this.runsLoaded) return;
        if (this.loadPromise) return this.loadPromise;
        this.loadPromise = this.loadRunsOnce();
        return this.loadPromise;
    }

    private async loadRunsOnce(): Promise<void> {
        try {
            await this.mergeStoredRuns(true);
            this.runsLoaded = true;
        } catch (error) {
            this.deps.log(
                `PDF2zh MCP: failed to load persisted runs (${safeErrorLogTag(error)})`,
            );
            this.runsLoadError = new Error(
                "Run history unavailable; manual verification is required.",
            );
            throw this.runsLoadError;
        }
    }

    private async mergeStoredRuns(
        reloaded = false,
        dirtyRunId?: string,
    ): Promise<boolean> {
        const raw = await this.deps.readTextFile(this.deps.runsFilePath());
        if (!raw) {
            if (
                await this.deps.readTextFile(
                    `${this.deps.runsFilePath()}.initialized`,
                )
            )
                throw new Error("Run history missing after initialization");
            this.storedRuns = new Map();
            return false;
        }
        const parsed = JSON.parse(raw);
        if (!Array.isArray(parsed?.runs)) throw new Error("Invalid run store");
        const stored = new Map<string, McpRunRecord>();
        for (const item of parsed.runs) {
            if (
                !item ||
                typeof item.runId !== "string" ||
                typeof item.sourceKey !== "string" ||
                typeof item.sourceSha256 !== "string"
            )
                throw new Error("Invalid run record");
            const incoming = item as McpRunRecord;
            delete (incoming as any).sourceFilePath;
            normalizeRunErrorFields(incoming);
            if (incoming.mayHaveSubmitted === undefined)
                incoming.mayHaveSubmitted = !(
                    incoming.state === "failed" &&
                    incoming.errorCode === "preflight_or_validation_failed"
                );
            stored.set(incoming.runId, { ...incoming });
            const local = this.runs.get(incoming.runId);
            if (local) {
                if (
                    incoming.instanceId !== this.instanceId &&
                    incoming.runId !== dirtyRunId
                ) {
                    Object.assign(local, incoming);
                    continue;
                }
                mergeRunEvidence(local, incoming, runErrorMessageFor);
            } else {
                if (reloaded && incoming.state === "running") {
                    incoming.state = "needs_verification";
                    incoming.mayHaveSubmitted = true;
                    incoming.errorCode = "interrupted_by_reload";
                    incoming.errorMessage =
                        "插件重载或 Zotero 重启时任务仍在执行，结果待核实";
                    incoming.recovery =
                        "查询本 run 并核对已有产物；无法证明归属时人工检查，切勿重复提交。";
                    incoming.finishedAt =
                        incoming.finishedAt ?? this.deps.now();
                }
                this.runs.set(incoming.runId, incoming);
            }
        }
        this.storedRuns = stored;
        return true;
    }

    private async writeRunsLocked(dirtyRunId?: string): Promise<void> {
        const records = dirtyRunId
            ? new Map(this.storedRuns)
            : new Map(this.runs);
        if (dirtyRunId) {
            const dirty = this.runs.get(dirtyRunId);
            if (!dirty) throw new Error("Dirty run missing");
            records.set(dirtyRunId, dirty);
        }
        const all = Array.from(records.values()).sort(
            (a, b) => a.startedAt - b.startedAt,
        );
        const fields = [
            "runId",
            "planId",
            "instanceId",
            "state",
            "phase",
            "reused",
            "sourceItemId",
            "sourceKey",
            "sourceSha256",
            "outputSha256",
            "outputAmbiguous",
            "mayHaveSubmitted",
            "parentId",
            "parentKey",
            "libraryId",
            "baselineChildKeys",
            "expectedBilingualKey",
            "importedAttachmentKeys",
            "candidateAttachmentKeys",
            "serverTaskId",
            "approvedConfigHash",
            "workerProcessId",
            "workActive",
            "serverOutputs",
            "serverConfirmedBilingual",
            "bilingualOutputName",
            "importedOutputs",
            "translationStats",
            "reuseOfRunId",
            "progressPercent",
            "errorCode",
            "errorMessage",
            "recovery",
            "startedAt",
            "finishedAt",
            "verification",
        ];
        const keep = all.map((run) =>
            Object.fromEntries(
                fields
                    .filter((key) => key in run)
                    .map((key) => [key, (run as any)[key]]),
            ),
        );
        const marker = `${this.deps.runsFilePath()}.initialized`;
        if (!(await this.deps.readTextFile(marker)))
            await this.deps.writeTextFile(
                marker,
                "PDF2zh MCP run history initialized",
            );
        await this.deps.writeTextFile(
            this.deps.runsFilePath(),
            JSON.stringify(
                {
                    version: 1,
                    runs: keep.map((run) =>
                        sanitizePublic(
                            normalizeRunErrorFields(run as McpRunRecord),
                        ),
                    ),
                },
                null,
                2,
            ),
        );
        this.storedRuns = records;
    }

    private persistRuns(run: McpRunRecord): Promise<void> {
        const write = this.persistQueue
            .then(() =>
                this.deps.withRunStoreLock(async () => {
                    await this.mergeStoredRuns(false, run.runId);
                    await this.writeRunsLocked(run.runId);
                }),
            )
            .catch((error) => {
                this.deps.log(
                    `PDF2zh MCP: persist runs failed (${safeErrorLogTag(error)})`,
                );
                throw new Error(
                    "Run history could not be saved; no new translation may be submitted.",
                );
            });
        this.persistQueue = write.catch(() => {});
        return write;
    }

    /** Zotero.Server endpoint entry point. Never logs or returns the token. */
    async handleHttpRequest(req: {
        method: string;
        headers: Record<string, string>;
        data: unknown;
    }): Promise<[number, string, string]> {
        const reply = (
            status: number,
            body: Record<string, unknown>,
        ): [number, string, string] => [
            status,
            "application/json",
            JSON.stringify(
                sanitizePublic({ instance_id: this.instanceId, ...body }),
            ),
        ];
        const headers: Record<string, string> = {};
        for (const key of Object.keys(req.headers || {})) {
            headers[key.toLowerCase()] = String(req.headers[key] ?? "");
        }
        const userAgent = headers["user-agent"] || "";
        if (headers["origin"] || /^mozilla\//i.test(userAgent)) {
            return reply(403, {
                ok: false,
                error: {
                    code: "forbidden_origin",
                    message:
                        "Browser-origin requests are not allowed on the PDF2zh MCP bridge.",
                },
            });
        }
        if (!this.isBridgeActive()) {
            return reply(503, {
                ok: false,
                error: {
                    code: "mcp_disabled",
                    message: "PDF2zh MCP bridge is disabled.",
                    recovery:
                        "在 PDF2zh 设置中勾选启用 MCP 本机桥（默认关闭），或在确认偏好 extensions.zotero.pdf2zh.mcpEnabled=true 后重试。",
                },
            });
        }
        const expectedAuth = `Bearer ${this.token}`;
        if (!this.token || headers["authorization"] !== expectedAuth) {
            return reply(401, {
                ok: false,
                error: {
                    code: "unauthorized",
                    message: "Missing or invalid bridge bearer token.",
                    recovery:
                        "通过 MCP stdio 客户端调用（它会读取本机 discovery 文件中的令牌）；不要手工猜测或复制令牌到其他机器。",
                },
            });
        }
        if (req.method !== "POST" || !isPlainObject(req.data)) {
            return reply(400, {
                ok: false,
                error: {
                    code: "invalid_request",
                    message: "Expected POST with a JSON object body.",
                },
            });
        }
        const body = req.data;
        const extra = Object.keys(body).filter(
            (key) => key !== "tool" && key !== "arguments",
        );
        if (extra.length) {
            return reply(400, {
                ok: false,
                error: {
                    code: "unknown_field",
                    message: `Unknown request field: ${safeFieldLabel(extra[0])}`,
                },
            });
        }
        const tool = body.tool;
        if (
            tool !== "pdf2zh_health" &&
            tool !== "pdf2zh_plan" &&
            tool !== "pdf2zh_apply" &&
            tool !== "pdf2zh_status"
        ) {
            return reply(400, {
                ok: false,
                error: {
                    code: "unknown_tool",
                    message: `Unknown PDF2zh MCP tool: ${safeToolLabel(tool)}`,
                },
            });
        }
        try {
            const result = await this.callTool(tool, body.arguments ?? {});
            return reply(200, { ok: true, tool, result });
        } catch (error) {
            if (error instanceof McpBridgeError) {
                const code = SAFE_ERROR_CODE_RE.test(error.code)
                    ? error.code
                    : "internal_error";
                return reply(safeHttpStatus(error.bridgeStatus), {
                    ok: false,
                    error: {
                        code,
                        message:
                            code === "internal_error"
                                ? "PDF2zh MCP request failed."
                                : redactText(error.message, 1000),
                        recovery:
                            code === "internal_error"
                                ? "请稍后重试只读查询；若刚调用 apply 请先核对任务状态，勿盲目重发。"
                                : error.recovery
                                  ? redactText(error.recovery, 500)
                                  : null,
                        details: this.sanitizeDetails(error.details),
                    },
                });
            }
            this.deps.log(
                `PDF2zh MCP internal error (${safeErrorLogTag(error)})`,
            );
            return reply(500, {
                ok: false,
                error: {
                    code: "internal_error",
                    message:
                        "PDF2zh MCP internal error; underlying exception text and stack were omitted for safety.",
                    recovery:
                        "错误详情已按安全策略省略；请查看本地状态并人工核对父条目与 Server 任务，不要盲目重发可能已提交的翻译。",
                },
            });
        }
    }

    private sanitizeDetails(
        details: Record<string, unknown> | null,
    ): Record<string, unknown> | null {
        if (!details) return null;
        const safe: Record<string, unknown> = {};
        for (const [key, value] of Object.entries(details)) {
            if (
                !/^[A-Za-z_][A-Za-z0-9_]{0,40}$/.test(key) ||
                /(?:api.?key|api.?url|token|password|secret|authorization|extraData)/i.test(
                    key,
                )
            )
                continue;
            if (
                typeof value === "number" ||
                typeof value === "boolean" ||
                value === null
            ) {
                safe[key] = value;
            } else if (typeof value === "string") {
                safe[key] = redactText(value, 300);
            } else if (Array.isArray(value)) {
                safe[key] = value
                    .filter(
                        (v) => typeof v === "string" || typeof v === "number",
                    )
                    .map((v) =>
                        typeof v === "string" ? redactText(v, 300) : v,
                    )
                    .slice(0, 20);
            }
        }
        return safe;
    }

    async callTool(tool: McpToolName, rawArgs: unknown): Promise<unknown> {
        const args = validateToolArguments(tool, rawArgs);
        await this.ensureRunsLoaded();
        let result: unknown;
        switch (tool) {
            case "pdf2zh_health":
                result = await this.health();
                break;
            case "pdf2zh_plan":
                result = await this.plan(String(args.item_key));
                break;
            case "pdf2zh_apply":
                result = await this.apply(String(args.plan_id));
                break;
            case "pdf2zh_status":
                result = await this.status(String(args.run_id));
                break;
        }
        return sanitizePublic(result);
    }

    private effectiveService(config: ConfigMap): string {
        const engine = String(config.engine || "");
        if (engine === "wenyi") return "deepseek";
        if (engine === "pdf2zh") return String(config.service || "");
        return String(config.next_service || "");
    }

    private readLlmSummary(service: string, engine: string): LlmSummary | null {
        if (service === "hymt-local") {
            return {
                service,
                model: null,
                apiType: null,
                hasApiKey: false,
            };
        }
        try {
            const active = this.deps.helper.getActiveLLMApiConfig(service);
            if (!active) {
                return {
                    service: service || null,
                    model: null,
                    apiType: null,
                    hasApiKey: false,
                };
            }
            return {
                service: active.service
                    ? String(active.service)
                    : service || null,
                model: active.model ? String(active.model) : null,
                apiType: active.apiType ? String(active.apiType) : null,
                hasApiKey: Boolean(active.apiKey),
            };
        } catch (error) {
            this.deps.log(
                `PDF2zh MCP: LLM summary unavailable (${safeErrorLogTag(error)})`,
            );
            return null;
        }
    }

    private summaryFromEffective(service: string, effective: any): LlmSummary {
        const active = effective?.llm;
        return {
            service: active?.service ? String(active.service) : service || null,
            model: active?.model ? String(active.model) : null,
            apiType: active?.apiType ? String(active.apiType) : null,
            hasApiKey: Boolean(active?.apiKey),
        };
    }

    private computeConfigHash(
        config: ConfigMap,
        llm: LlmSummary | null,
        effective: unknown,
    ): string {
        return sha256Hex(
            utf8Bytes(stableStringify({ config, llm, effective })),
        );
    }

    private async health(): Promise<Record<string, unknown>> {
        let config: ConfigMap | null = null;
        let configError: string | null = null;
        try {
            config = this.deps.helper.getValidatedServerConfig("translate");
        } catch (error) {
            configError =
                "PDF2zh 配置预检失败：请检查引擎、服务与双语输出设置（配置异常文本已省略）";
        }
        const serverUrl = cleanServerUrl(config?.serverUrl);
        const engine = String(config?.engine || "");
        const service = config ? this.effectiveService(config) : "";
        const llm = service ? this.readLlmSummary(service, engine) : null;
        const activeRuns = Array.from(this.runs.values()).filter(
            (run) => run.state === "running",
        ).length;

        let server: Record<string, unknown>;
        if (!serverUrl) {
            server = {
                configured: false,
                reachable: false,
                error: "Server 地址未配置",
                message: "未配置 PDF2zh Server 地址，未执行健康探测",
            };
        } else {
            let timer: ReturnType<typeof setTimeout> | undefined;
            try {
                const discovered = await Promise.race([
                    this.deps.discoverServerHealth(serverUrl),
                    new Promise<never>((_, reject) => {
                        timer = setTimeout(
                            () => reject(new Error("health probe timeout")),
                            8000,
                        );
                    }),
                ]);
                server = {
                    configured: true,
                    url: cleanServerUrl(discovered.serverUrl || serverUrl),
                    is_loopback: serverUrlIsLoopback(
                        cleanServerUrl(discovered.serverUrl || serverUrl),
                    ),
                    reachable: true,
                    version: discovered.version
                        ? String(discovered.version)
                        : null,
                    engines: Array.isArray(discovered.engines)
                        ? discovered.engines.filter(
                              (e): e is string => typeof e === "string",
                          )
                        : null,
                    supports_glossary_upload: Boolean(
                        discovered.supportsGlossaryUpload,
                    ),
                    supports_translation_stats: Boolean(
                        discovered.translationStatsSupport &&
                            typeof discovered.translationStatsSupport ===
                                "object" &&
                            (
                                discovered.translationStatsSupport as Record<
                                    string,
                                    unknown
                                >
                            ).supported === true,
                    ),
                    message:
                        "PDF2zh Server 健康检查通过（固定状态说明，未透传 Server 原始消息）",
                };
            } catch (error) {
                server = {
                    configured: true,
                    url: serverUrl,
                    reachable: false,
                    version: null,
                    error: "Server 健康探测失败（连接不可达、超时或响应不符合 PDF2zh 协议）",
                    message:
                        "PDF2zh Server 健康检查未通过（连接不可达、超时或响应不符合协议）",
                };
            } finally {
                if (timer) clearTimeout(timer);
            }
        }

        const ok =
            this.isBridgeActive() &&
            !configError &&
            Boolean((server as Record<string, unknown>).reachable);
        return {
            ok,
            schema_version: MCP_SCHEMA_VERSION,
            bridge: {
                running: this.isBridgeActive(),
                endpoint_path: MCP_BASE_PATH,
                auth: "localhost bearer token (discovery file)",
                active_runs: activeRuns,
                persisted_runs: this.runs.size,
            },
            plugin: {
                alive: this.deps.isPluginAlive(),
                version: pluginVersion,
                mcp_enabled: this.deps.getPref("mcpEnabled") === true,
                config_valid: !configError,
                config_error: configError,
            },
            config: config ? summarizeServerConfig(config, llm) : null,
            engine,
            service,
            llm,
            server,
            notes: [
                "health 只做只读健康探测，不测试模型提供商、不发起翻译、不修改偏好。",
                "模型费用/连通性未在 health 中实测；付费或外发风险以 plan 返回的风险提示为准。",
            ],
        };
    }

    private async resolveSource(itemKey: string): Promise<ResolvedSource> {
        const userLib = this.deps.getUserLibraryID();
        const foundItem = await this.deps.getItemByKeyAsync(userLib, itemKey);
        const item: BridgeItem | null =
            foundItem && typeof foundItem === "object" ? foundItem : null;
        if (!item) {
            const elsewhere =
                await this.deps.getItemByKeyAnyLibraryAsync?.(itemKey);
            if (elsewhere && elsewhere.libraryID !== userLib) {
                throw new McpBridgeError(
                    "wrong_library",
                    "Target key belongs to a non-personal library (e.g. group library). Only the personal library is allowed.",
                    "请使用个人库（我的文库）中的原文 PDF 子附件键",
                    403,
                    { library_id: elsewhere.libraryID },
                );
            }
            throw new McpBridgeError(
                "item_not_found",
                `No personal-library item found for attachment key ${itemKey}.`,
                "核对 Zotero 个人库原文 PDF 子附件的 8 位键（不是父条目键）",
                404,
            );
        }
        if (item.libraryID !== userLib) {
            throw new McpBridgeError(
                "wrong_library",
                "Item does not belong to the personal library.",
                "只支持个人库原文 PDF 附件键",
                403,
            );
        }
        if (!item.isAttachment()) {
            throw new McpBridgeError(
                "not_attachment",
                "item_key refers to a regular item, note or collection object, not an attachment. Parent-key guessing is disabled.",
                "传入原文 PDF 子附件本身的精确 8 位键，而不是文献父条目键",
                400,
            );
        }
        if (item.deleted || item.isInTrash?.()) {
            throw new McpBridgeError(
                "item_deleted",
                "Attachment is deleted or in Trash.",
                "恢复该附件或重新导入原文后再 plan",
                400,
            );
        }
        if (this.deps.isLinkModeLinkedUrl(item.attachmentLinkMode)) {
            throw new McpBridgeError(
                "linked_url_attachment",
                "Linked-URL attachment has no local PDF file to translate.",
                "请使用已下载到本机的 PDF 文件附件",
                400,
            );
        }
        const contentType = String(
            item.attachmentContentType || "",
        ).toLowerCase();
        if (contentType && contentType !== "application/pdf") {
            throw new McpBridgeError(
                "not_pdf_attachment",
                `Attachment content type is ${safeContentTypeLabel(contentType)}, not application/pdf.`,
                "请传入 PDF 格式附件键",
                400,
            );
        }
        const rawPath = item.getFilePath();
        if (!rawPath || typeof rawPath !== "string") {
            throw new McpBridgeError(
                "source_missing",
                "Attachment has no local file path.",
                "确认原文 PDF 文件已下载且 Zotero 能正常打开它",
                400,
            );
        }
        if (!isPDFPath(rawPath)) {
            throw new McpBridgeError(
                "not_pdf_attachment",
                "Attachment file does not have a .pdf extension.",
                "请传入 PDF 原文附件键",
                400,
            );
        }
        if (!(await this.deps.fileExists(rawPath))) {
            throw new McpBridgeError(
                "source_missing",
                "Source PDF file is missing on disk.",
                "在 Zotero 中定位缺失的原文件后再重新 plan",
                400,
            );
        }
        const fileName = leafName(rawPath);
        if (classifyPDFFileName(fileName) !== "origin") {
            throw new McpBridgeError(
                "not_origin_pdf",
                "Target PDF is a translated/processed product, not an origin PDF.",
                "请传入原始未翻译 PDF 的附件键（不能传 -dual.pdf/-mono.pdf 等译本键）",
                400,
            );
        }
        const parentId =
            typeof item.parentItemID === "number" && item.parentItemID > 0
                ? item.parentItemID
                : null;
        const parentRaw = parentId ? this.deps.getItemById(parentId) : null;
        const parent: BridgeItem | null =
            parentRaw && typeof parentRaw === "object" ? parentRaw : null;
        if (!parent || parent.deleted || !parent.isRegularItem()) {
            throw new McpBridgeError(
                "orphan_attachment",
                "Attachment has no valid regular parent item. Orphan/standalone attachments are rejected by V1.",
                "在 Zotero 中将原文 PDF 作为某个文献条目的子附件，或先手动处理",
                400,
            );
        }
        const bytes = await this.deps.readFileBytes(rawPath);
        let stat = { size: bytes.byteLength, lastModified: 0 };
        try {
            stat = await this.deps.fileStat(rawPath);
        } catch {
            // Size from bytes is sufficient when stat is unavailable.
        }
        const childIds = parent.getAttachments() || [];
        const children: BridgeItem[] = [];
        for (const id of childIds) {
            const child = this.deps.getItemById(id);
            if (child && !child.deleted) children.push(child);
        }
        const provenKeys = new Set<string>();
        for (const child of children) {
            if (!child.isAttachment() || child.deleted) continue;
            const cp = child.getFilePath();
            if (typeof cp !== "string" || !isPDFPath(cp)) continue;
            try {
                const b = await this.deps.readFileBytes(cp);
                if (
                    this.hasSucceededProofForKey(
                        child.key,
                        sha256Hex(b),
                        child.libraryID,
                    )
                )
                    provenKeys.add(child.key);
            } catch {
                // Unreadable siblings are not counted as bilingual proof.
            }
        }
        if (
            this.isKnownOutputKey(item.libraryID, item.key) ||
            provenKeys.has(item.key)
        ) {
            throw new McpBridgeError(
                "not_origin_pdf",
                "Target PDF is a verified translated bilingual attachment, not an origin PDF.",
                "请传入原始未翻译 PDF 的附件键（不能传入已验证的双语译文附件键）",
                400,
            );
        }
        if (titleSuggestsBilingual(String(item.getField("title") || ""))) {
            throw new McpBridgeError(
                "not_origin_pdf",
                "Target attachment title suggests a bilingual output; its origin cannot be confirmed.",
                "请人工核对该附件是否为双语译文，再选择明确的原文 PDF 附件键。",
                400,
            );
        }
        let originPdfCount = 0;
        for (const child of children) {
            if (!child.isAttachment() || child.deleted) continue;
            const cp = child.getFilePath();
            if (
                typeof cp === "string" &&
                isPDFPath(cp) &&
                classifyPDFFileName(leafName(cp)) === "origin" &&
                !provenKeys.has(child.key)
            ) {
                originPdfCount++;
            }
        }
        return {
            item,
            parent,
            children,
            snapshot: {
                itemId: item.id,
                itemKey: item.key,
                libraryId: item.libraryID,
                parentId: parent.id,
                parentKey: parent.key,
                parentTitle: String(parent.getField("title") || ""),
                fileName,
                filePath: rawPath,
                byteSize: stat.size || bytes.byteLength,
                mtimeMs: stat.lastModified || 0,
                sha256: sha256Hex(bytes),
                originPdfCount,
                baselineChildKeys: children.map((c) => c.key),
            },
        };
    }

    private isKnownOutputKey(libraryId: number, key: string): boolean {
        return Array.from(this.runs.values()).some(
            (run) =>
                run.libraryId === libraryId &&
                run.sourceKey !== key &&
                (recordKey(run, key) ||
                    run.verification?.bilingualItemKey === key ||
                    run.candidateAttachmentKeys?.includes(key) ||
                    run.expectedBilingualKey === key),
        );
    }

    private hasSucceededProofForKey(
        key: string,
        hash: string,
        libraryId: number,
    ): boolean {
        return Array.from(this.runs.values()).some(
            (run) =>
                run.state === "succeeded" &&
                run.libraryId === libraryId &&
                !run.outputAmbiguous &&
                Boolean(run.outputSha256) &&
                run.outputSha256 === hash &&
                (run.verification?.bilingualItemKey === key ||
                    recordKey(run, key)),
        );
    }

    private findProofRun(
        source: ResolvedSource["snapshot"],
        attachmentKey: string,
        hash?: string | null,
    ): McpRunRecord | undefined {
        return Array.from(this.runs.values()).find(
            (run) =>
                run.state === "succeeded" &&
                run.libraryId === source.libraryId &&
                run.parentKey === source.parentKey &&
                run.sourceKey === source.itemKey &&
                run.sourceSha256 === source.sha256 &&
                !run.outputAmbiguous &&
                (run.verification?.bilingualItemKey === attachmentKey ||
                    recordKey(run, attachmentKey)) &&
                (hash === undefined || run.outputSha256 === hash),
        );
    }

    private async inspectExisting(
        children: BridgeItem[],
        originPdfCount: number,
        source: ResolvedSource["snapshot"],
    ): Promise<ExistingInspection> {
        const candidates: ExistingCandidate[] = [];
        const details: ExistingCandidateDetail[] = [];
        const allDualKeys: string[] = [];
        const invalidDualKeys: string[] = [];
        const suspectedKeys: string[] = [];
        const unconfirmableKeys: string[] = [];
        for (const child of children) {
            if (!child.isAttachment() || child.deleted) continue;
            if (child.key === source.itemKey) continue;
            const cp = child.getFilePath();
            if (typeof cp !== "string" || !isPDFPath(cp)) continue;
            const name = leafName(cp);
            const suffixDual = isBilingualOutputName(name);
            let valid = false;
            let hash: string | null = null;
            try {
                if (await this.deps.fileExists(cp)) {
                    const bytes = await this.deps.readFileBytes(cp);
                    validatePDFBytes(bytes, name);
                    hash = sha256Hex(bytes);
                    valid = true;
                }
            } catch {
                valid = false;
            }
            const proofRun = hash
                ? this.findProofRun(source, child.key, hash)
                : undefined;
            const recordedByRun = Array.from(this.runs.values()).some(
                (r) =>
                    r.libraryId === source.libraryId &&
                    r.sourceKey === source.itemKey &&
                    recordKey(r, child.key),
            );
            // Only dual-suffix files or run-recorded/proven attachments enter
            // the bilingual candidate pool; unrelated origin PDFs are not flagged.
            const titleSuggestsDual = titleSuggestsBilingual(
                String(child.getField("title") || ""),
            );
            if (
                !suffixDual &&
                !titleSuggestsDual &&
                !proofRun &&
                !recordedByRun
            )
                continue;
            allDualKeys.push(child.key);
            const hashConflict = Boolean(
                hash &&
                    !proofRun &&
                    Array.from(this.runs.values()).some(
                        (r) =>
                            r.state === "succeeded" &&
                            r.libraryId === source.libraryId &&
                            r.parentKey === source.parentKey &&
                            (r.verification?.bilingualItemKey === child.key ||
                                recordKey(r, child.key)) &&
                            Boolean(r.outputSha256) &&
                            r.outputSha256 !== hash,
                    ),
            );
            const trust: ExistingTrust = proofRun
                ? "trusted"
                : !valid
                  ? "unconfirmable"
                  : "suspected";
            if (trust === "suspected") suspectedKeys.push(child.key);
            if (trust === "unconfirmable") unconfirmableKeys.push(child.key);
            if (!valid || hashConflict) invalidDualKeys.push(child.key);
            details.push({
                key: child.key,
                fileName: name,
                trust,
                valid,
                proven: Boolean(proofRun),
                bilingualMarker: suffixDual || titleSuggestsDual,
                recordedByRun,
                hashMatchesRun: Boolean(proofRun),
                hashConflict,
            });
            candidates.push({
                key: child.key,
                fileName: name,
                title: String(child.getField("title") || ""),
                valid,
            });
        }
        const knownHistory = Array.from(this.runs.values()).some(
            (run) =>
                run.libraryId === source.libraryId &&
                run.sourceKey === source.itemKey &&
                run.state === "succeeded",
        );
        const proven = candidates.filter(
            (candidate) => details.find((d) => d.key === candidate.key)?.proven,
        );
        const status =
            candidates.length === 1 && proven.length === 1
                ? "reusable"
                : candidates.length ||
                    suspectedKeys.length ||
                    unconfirmableKeys.length ||
                    knownHistory
                  ? "ambiguous"
                  : "none";
        return {
            status,
            matches: status === "reusable" ? proven : candidates,
            allDualKeys: Array.from(new Set(allDualKeys)),
            invalidDualKeys: Array.from(new Set(invalidDualKeys)),
            originPdfCount,
            reason:
                status === "reusable"
                    ? "proven_run_source_and_output"
                    : status === "ambiguous"
                      ? "origin_or_output_unproven"
                      : "no_bilingual_or_history",
            details,
            suspectedKeys: Array.from(new Set(suspectedKeys)),
            unconfirmableKeys: Array.from(new Set(unconfirmableKeys)),
        };
    }

    private pendingSource(
        source: ResolvedSource["snapshot"],
    ): McpRunRecord | undefined {
        return Array.from(this.runs.values()).find(
            (run) =>
                run.libraryId === source.libraryId &&
                run.sourceKey === source.itemKey &&
                run.state !== "succeeded" &&
                !(
                    run.state === "failed" &&
                    run.errorCode === "preflight_or_validation_failed" &&
                    !run.mayHaveSubmitted
                ),
        );
    }

    private getOutputTypes(config: ConfigMap): string[] {
        const outputs: string[] = [];
        if (isTruthyFlag(config.mono) && !isTruthyFlag(config.noMono))
            outputs.push("mono");
        if (isTruthyFlag(config.dual) && !isTruthyFlag(config.noDual))
            outputs.push("dual");
        if (isTruthyFlag(config.mono_cut)) outputs.push("mono-cut");
        if (isTruthyFlag(config.dual_cut)) outputs.push("dual-cut");
        if (isTruthyFlag(config.crop_compare)) outputs.push("crop-compare");
        if (isTruthyFlag(config.compare)) outputs.push("compare");
        return outputs;
    }

    private publicPlan(plan: McpPlanRecord): Record<string, unknown> {
        return {
            plan_id: plan.planId,
            schema_version: MCP_SCHEMA_VERSION,
            created_at: new Date(plan.createdAt).toISOString(),
            expires_at: new Date(plan.expiresAt).toISOString(),
            ttl_ms: plan.expiresAt - plan.createdAt,
            executable: plan.blockedReason === null,
            reuse_existing: plan.reuseExisting,
            blocked_reason: plan.blockedReason,
            source: {
                item_key: plan.source.itemKey,
                library_id: plan.source.libraryId,
                library_type: "user",
                parent_key: plan.source.parentKey,
                parent_title: plan.source.parentTitle,
                file_name: plan.source.fileName,
                byte_size: plan.source.byteSize,
                mtime_ms: plan.source.mtimeMs,
                sha256: plan.source.sha256,
                origin_pdf_count_under_parent: plan.originPdfCount,
            },
            config: plan.configSummary,
            engine: plan.engine,
            service: plan.service,
            model: plan.model,
            llm: plan.llm,
            risk: serviceRiskSummary(
                plan.engine,
                plan.service,
                {
                    serverUrl: plan.configSummary.serverUrl,
                    server_is_loopback: plan.configSummary.server_is_loopback,
                },
                plan.llm,
            ),
            expected_bilingual: {
                enabled: plan.expectedDual,
                parent_key: plan.source.parentKey,
                output_types: plan.outputTypes,
                naming_note:
                    "沿用原插件 rename/命名规则生成双语附件（通常以 -dual.pdf 或 .zh-CN.dual.pdf 结尾），挂到源附件的同一父条目。",
            },
            existing: {
                status: plan.existingStatus,
                bilingual_keys: plan.existingBilingualKeys,
                existing_bilingual_key: plan.existingBilingualKey,
                origin_pdf_count: plan.originPdfCount,
            },
            user_approval: {
                required: true,
                instruction:
                    "向用户展示本计划的来源、目标父条目、模型/服务、费用与外发提示和有效期，取得用户明确同意后调用 pdf2zh_apply(plan_id, user_approved=true)。plan 本身不是授权。",
            },
        };
    }

    private prunePlans(now: number): void {
        for (const [id, plan] of this.plans) {
            if (!plan.appliedRunId && plan.expiresAt <= now)
                this.plans.delete(id);
        }
        if (this.plans.size > 200) {
            const oldest = Array.from(this.plans.values())
                .filter((p) => !p.appliedRunId)
                .sort((a, b) => a.createdAt - b.createdAt);
            for (const p of oldest.slice(0, this.plans.size - 200)) {
                this.plans.delete(p.planId);
            }
        }
    }

    private async plan(itemKey: string): Promise<Record<string, unknown>> {
        if (!this.isBridgeActive()) {
            throw new McpBridgeError(
                "mcp_disabled",
                "PDF2zh MCP bridge is disabled.",
                "在 PDF2zh 设置中启用 MCP 本机桥",
                503,
            );
        }
        const now = this.deps.now();
        this.prunePlans(now);
        await this.mergeStoredRuns();
        const resolved = await this.resolveSource(itemKey);

        let config: ConfigMap & { serverUrl: string };
        try {
            config = this.deps.helper.getValidatedServerConfig("translate");
        } catch {
            throw new McpBridgeError(
                "config_invalid",
                "PDF2zh configuration precheck failed (engine, service or output settings invalid; underlying error text omitted)",
                "请在 PDF2zh 设置页选择有效引擎和输出（需要启用双语输出）后重新 plan",
                400,
            );
        }
        const engine = String(config.engine || "");
        const service = this.effectiveService(config);
        const effective = await this.deps.helper.getMcpEffectiveOptions(config);
        const llm = this.summaryFromEffective(service, effective);
        const summary = summarizeServerConfig(config, llm);
        const configHash = this.computeConfigHash(config, llm, effective);
        const expectedDual =
            isTruthyFlag(config.dual) && !isTruthyFlag(config.noDual);
        const existing = await this.inspectExisting(
            resolved.children,
            resolved.snapshot.originPdfCount,
            resolved.snapshot,
        );
        const pending = this.pendingSource(resolved.snapshot);
        const inFlightRunId =
            this.inFlightBySource.get(resolved.item.id) || null;
        const inFlightRun = inFlightRunId ? this.runs.get(inFlightRunId) : null;
        const liveInFlight =
            inFlightRun && inFlightRun.state === "running"
                ? inFlightRun.runId
                : null;
        if (!liveInFlight && inFlightRunId) {
            this.inFlightBySource.delete(resolved.item.id);
        }

        let blockedReason: string | null = null;
        if (!expectedDual) blockedReason = "dual_output_disabled";
        else if (pending)
            blockedReason =
                pending.state === "running"
                    ? "source_in_flight"
                    : "source_needs_verification";
        else if (existing.status === "ambiguous") {
            blockedReason = "ambiguous_existing_output";
        } else if (liveInFlight) blockedReason = "source_in_flight";

        const expiresAt = now + MCP_PLAN_TTL_MS;
        const plan: McpPlanRecord = {
            planId: `plan-${this.deps.randomHex(16)}`,
            instanceId: this.instanceId,
            createdAt: now,
            expiresAt,
            endpoint: "translate",
            source: resolved.snapshot,
            configSummary: summary,
            configHash,
            engine,
            service,
            model: llm?.model ?? null,
            llm,
            expectedDual,
            outputTypes: this.getOutputTypes(config),
            reuseExisting: existing.status === "reusable" && !blockedReason,
            existingBilingualKey:
                existing.status === "reusable" ? existing.matches[0].key : null,
            existingStatus: liveInFlight ? "in_flight" : existing.status,
            existingBilingualKeys: existing.allDualKeys,
            originPdfCount: resolved.snapshot.originPdfCount,
            blockedReason,
            appliedRunId: null,
        };
        this.plans.set(plan.planId, plan);
        const out = this.publicPlan(plan);
        out.in_flight = {
            in_flight: Boolean(pending),
            run_id: pending?.runId || liveInFlight,
        };
        out.existing_detail = {
            reason: existing.reason,
            invalid_dual_keys: existing.invalidDualKeys,
            suspected_keys: existing.suspectedKeys.slice(),
            unconfirmable_keys: existing.unconfirmableKeys.slice(),
            candidates: existing.details.map((d) => ({ ...d })),
            multi_origin_note:
                existing.originPdfCount > 1
                    ? "同一父条目下有多个原文 PDF，不能仅凭同父或文件名把已有双语附件归给某个原文。"
                    : "父条目下仅一个原文 PDF，仍要求唯一有效双语附件才复用。",
        };
        return out;
    }

    private publicRun(
        run: McpRunRecord,
        duplicateApply = false,
    ): Record<string, unknown> {
        return {
            run_id: run.runId,
            plan_id: run.planId,
            state: run.state,
            state_label: STATE_LABELS[run.state],
            phase: run.phase,
            reused: run.reused,
            duplicate_apply: duplicateApply,
            source: {
                item_key: run.sourceKey,
                parent_key: run.parentKey,
                library_id: run.libraryId,
            },
            bilingual_attachment_key:
                run.verification?.bilingualItemKey ?? null,
            imported_attachment_keys: run.importedAttachmentKeys.slice(),
            candidate_attachment_keys: run.candidateAttachmentKeys.slice(),
            server_task_id: run.serverTaskId,
            server_outputs: run.serverOutputs.slice(),
            progress_percent: run.progressPercent,
            ...publicStatsForRun(run),
            verification: run.verification,
            error:
                run.errorCode || run.errorMessage
                    ? {
                          code:
                              run.errorCode &&
                              SAFE_ERROR_CODE_RE.test(run.errorCode)
                                  ? run.errorCode
                                  : "unknown_run_error",
                          message: runErrorMessageFor(run.errorCode),
                          recovery: runRecoveryFor(run),
                      }
                    : null,
            started_at: new Date(run.startedAt).toISOString(),
            finished_at: run.finishedAt
                ? new Date(run.finishedAt).toISOString()
                : null,
        };
    }

    private async apply(planId: string): Promise<Record<string, unknown>> {
        if (!this.isBridgeActive()) {
            throw new McpBridgeError(
                "mcp_disabled",
                "PDF2zh MCP bridge is disabled.",
                "在 PDF2zh 设置中启用 MCP 本机桥后重新 plan",
                503,
            );
        }
        const plan = this.plans.get(planId);
        if (!plan) {
            throw new McpBridgeError(
                "plan_not_found",
                "plan_id was not found. Plans are held in memory and are lost on plugin reload.",
                "重新调用 pdf2zh_plan 获取新的 plan_id，再展示给用户确认后 apply",
                404,
            );
        }
        // Idempotent repeated apply returns the same run without any side effects.
        if (plan.appliedRunId) {
            const existingRun = this.runs.get(plan.appliedRunId);
            if (existingRun) return this.publicRun(existingRun, true);
        }
        if (this.applyingPlans.has(planId)) {
            // Coalesce double-click / concurrent applies of the same plan onto
            // the single submission; they all observe the same run_id.
            await new Promise<void>((resolvePromise) => {
                const list = this.applyWaiters.get(planId) || [];
                list.push(resolvePromise);
                this.applyWaiters.set(planId, list);
            });
            return this.apply(planId);
        }
        this.applyingPlans.add(planId);
        try {
            if (plan.expiresAt <= this.deps.now()) {
                this.plans.delete(planId);
                throw new McpBridgeError(
                    "plan_expired",
                    "Plan has expired (TTL is 5 minutes).",
                    "重新调用 pdf2zh_plan 生成新计划并取得用户同意",
                    400,
                );
            }
            if (plan.instanceId !== this.instanceId) {
                throw new McpBridgeError(
                    "plan_stale_instance",
                    "Plan belongs to a previous plugin instance.",
                    "重新 plan 后再 apply",
                    409,
                );
            }
            if (plan.blockedReason)
                throw new McpBridgeError(
                    plan.blockedReason,
                    "The source requires verification before any new submission.",
                    "使用已有 run_id 查询状态；无法证明结果时请人工核对。",
                    409,
                );

            // Refresh persisted output identities before rechecking an approved plan.
            await this.mergeStoredRuns();
            // Recheck source, parent, config, outputs and concurrency before submit.
            let fresh: ResolvedSource;
            try {
                fresh = await this.resolveSource(plan.source.itemKey);
            } catch {
                throw new McpBridgeError(
                    "source_changed",
                    "Source attachment is no longer valid after plan (underlying details omitted)",
                    "源附件状态已变化，请确认后重新 plan",
                    409,
                );
            }
            if (
                fresh.snapshot.itemId !== plan.source.itemId ||
                fresh.snapshot.parentId !== plan.source.parentId ||
                fresh.snapshot.libraryId !== plan.source.libraryId ||
                fresh.snapshot.fileName !== plan.source.fileName ||
                fresh.snapshot.sha256 !== plan.source.sha256
            ) {
                throw new McpBridgeError(
                    "source_changed",
                    "Source PDF bytes or parent changed since plan. Drift is not allowed.",
                    "重新调用 pdf2zh_plan 核对新文件指纹后，经用户同意再 apply",
                    409,
                );
            }
            let freshConfig: ConfigMap & { serverUrl: string };
            try {
                freshConfig =
                    this.deps.helper.getValidatedServerConfig("translate");
            } catch {
                throw new McpBridgeError(
                    "config_changed",
                    "Configuration invalid after plan (underlying error text omitted)",
                    "修复 PDF2zh 配置后重新 plan",
                    409,
                );
            }
            const freshEffective =
                await this.deps.helper.getMcpEffectiveOptions(freshConfig);
            const freshLlm = this.summaryFromEffective(
                this.effectiveService(freshConfig),
                freshEffective,
            );
            const freshHash = this.computeConfigHash(
                freshConfig,
                freshLlm,
                freshEffective,
            );
            if (freshHash !== plan.configHash) {
                throw new McpBridgeError(
                    "config_changed",
                    "PDF2zh configuration changed since plan. Refusing to use a stale plan.",
                    "向用户展示新的 plan 摘要并重新取得同意后 apply",
                    409,
                );
            }
            const freshDual =
                isTruthyFlag(freshConfig.dual) &&
                !isTruthyFlag(freshConfig.noDual);
            if (!freshDual || !plan.expectedDual) {
                throw new McpBridgeError(
                    "dual_output_disabled",
                    "Bilingual (dual) output is disabled or suppressed by noDual.",
                    "在 PDF2zh 设置中启用双语输出并关闭“不生成双语/noDual”后重新 plan",
                    409,
                );
            }

            const freshExisting = await this.inspectExisting(
                fresh.children,
                fresh.snapshot.originPdfCount,
                fresh.snapshot,
            );
            const pending = this.pendingSource(fresh.snapshot);
            if (pending)
                throw new McpBridgeError(
                    pending.state === "running"
                        ? "source_in_flight"
                        : "source_needs_verification",
                    "A prior run must be verified before resubmission.",
                    "查询已有 run_id，勿重复提交。",
                    409,
                    { run_id: pending.runId },
                );
            if (freshExisting.status === "ambiguous") {
                throw new McpBridgeError(
                    plan.existingStatus === "none"
                        ? "output_changed"
                        : "ambiguous_existing_output",
                    "Existing bilingual attachments cannot be unambiguously attributed.",
                    "人工清理或确认父条目下的重复双语附件后重新 plan",
                    409,
                );
            }
            if (plan.reuseExisting) {
                if (
                    freshExisting.status !== "reusable" ||
                    freshExisting.matches[0].key !== plan.existingBilingualKey
                ) {
                    throw new McpBridgeError(
                        "output_changed",
                        "The reusable bilingual attachment changed or disappeared after plan.",
                        "重新 plan 确认当前输出状态",
                        409,
                    );
                }
            } else if (freshExisting.status !== "none") {
                throw new McpBridgeError(
                    "output_changed",
                    "A valid bilingual attachment appeared after plan. Refusing to translate a duplicate.",
                    "重新调用 plan 查看 existing/reuse_existing 状态；优先复用已有双语版",
                    409,
                );
            }

            const existingInFlight = this.inFlightBySource.get(fresh.item.id);
            const existingRun = existingInFlight
                ? this.runs.get(existingInFlight)
                : null;
            if (existingRun && existingRun.state === "running") {
                throw new McpBridgeError(
                    "source_in_flight",
                    "The same source attachment already has an active run. No second job submitted.",
                    "使用已有的 run_id 调用 pdf2zh_status 查询进度",
                    409,
                    { run_id: existingRun.runId },
                );
            }
            this.inFlightBySource.delete(fresh.item.id);

            const runId = `run-${this.deps.randomHex(16)}`;
            const run: McpRunRecord = {
                runId,
                planId: plan.planId,
                instanceId: this.instanceId,
                state: "running",
                phase: plan.reuseExisting ? "verifying_existing" : "queued",
                reused: plan.reuseExisting,
                sourceItemId: fresh.item.id,
                sourceKey: fresh.item.key,
                sourceSha256: fresh.snapshot.sha256,
                outputSha256: plan.reuseExisting
                    ? (Array.from(this.runs.values()).find(
                          (r) =>
                              r.state === "succeeded" &&
                              r.libraryId === fresh.snapshot.libraryId &&
                              r.parentKey === fresh.snapshot.parentKey &&
                              r.sourceKey === fresh.snapshot.itemKey &&
                              r.verification?.bilingualItemKey ===
                                  plan.existingBilingualKey &&
                              r.sourceSha256 === fresh.snapshot.sha256,
                      )?.outputSha256 ?? null)
                    : null,
                mayHaveSubmitted: false,
                parentId: fresh.parent.id,
                parentKey: fresh.parent.key,
                libraryId: fresh.snapshot.libraryId,
                baselineChildKeys: fresh.snapshot.baselineChildKeys,
                expectedBilingualKey: plan.existingBilingualKey,
                importedAttachmentKeys:
                    plan.reuseExisting && plan.existingBilingualKey
                        ? [plan.existingBilingualKey]
                        : [],
                candidateAttachmentKeys: [],
                serverTaskId: null,
                approvedConfigHash: plan.configHash,
                workerProcessId: this.deps.getProcessId?.() ?? null,
                workActive: true,
                serverOutputs: plan.reuseExisting
                    ? Array.from(
                          Array.from(this.runs.values()).find(
                              (r) =>
                                  r.state === "succeeded" &&
                                  r.libraryId === fresh.snapshot.libraryId &&
                                  r.parentKey === fresh.snapshot.parentKey &&
                                  r.sourceKey === fresh.snapshot.itemKey &&
                                  r.verification?.bilingualItemKey ===
                                      plan.existingBilingualKey &&
                                  r.sourceSha256 === fresh.snapshot.sha256,
                          )?.serverOutputs || [],
                      )
                    : [],
                serverConfirmedBilingual: false,
                bilingualOutputName: null,
                importedOutputs: [],
                translationStats: null,
                reuseOfRunId: null,
                progressPercent: null,
                errorCode: null,
                errorMessage: null,
                recovery: null,
                startedAt: this.deps.now(),
                finishedAt: null,
                verification: null,
            };
            // Synchronous reservation happens before any further await so
            // concurrent apply calls for the same plan or source cannot double-submit.
            await this.deps.withRunStoreLock(async () => {
                await this.mergeStoredRuns();
                if (
                    this.isKnownOutputKey(
                        fresh.snapshot.libraryId,
                        fresh.snapshot.itemKey,
                    )
                )
                    throw new McpBridgeError(
                        "source_changed",
                        "Source is recorded as a prior output; refusing submission.",
                        "核对附件身份和已有任务，不要重新翻译译文。",
                        409,
                    );
                const concurrent = this.pendingSource(fresh.snapshot);
                if (concurrent)
                    throw new McpBridgeError(
                        "source_in_flight",
                        "A previous run is already reserved.",
                        "查询已有 run_id，勿重复提交。",
                        409,
                        { run_id: concurrent.runId },
                    );
                if (
                    !plan.reuseExisting &&
                    Array.from(this.runs.values()).some(
                        (r) =>
                            r.state === "succeeded" &&
                            r.libraryId === run.libraryId &&
                            r.sourceKey === run.sourceKey,
                    )
                )
                    throw new McpBridgeError(
                        "output_changed",
                        "The source has a completed run. Replan before continuing.",
                        "重新 plan 并核对已有产物。",
                        409,
                    );
                this.runs.set(runId, run);
                try {
                    await this.writeRunsLocked(runId);
                } catch (error) {
                    this.runs.delete(runId);
                    throw error;
                }
                plan.appliedRunId = runId;
                this.inFlightBySource.set(fresh.item.id, runId);
            });

            if (plan.reuseExisting) {
                try {
                    const proofRun = this.findProofRun(
                        fresh.snapshot,
                        plan.existingBilingualKey || "",
                    );
                    const proofName = proofRun
                        ? bilingualOutputNameFor(proofRun)
                        : null;
                    run.outputSha256 =
                        run.outputSha256 || proofRun?.outputSha256 || null;
                    run.serverConfirmedBilingual = proofRun
                        ? runConfirmedBilingual(proofRun)
                        : true;
                    run.bilingualOutputName = proofName;
                    if (proofName) {
                        run.importedOutputs = [
                            {
                                fileName: proofName,
                                attachmentKey: plan.existingBilingualKey,
                                sha256: run.outputSha256,
                                bilingual: true,
                                imported: true,
                            },
                        ];
                    }
                    run.reuseOfRunId = proofRun?.runId ?? null;
                    const noNewCost = {
                        ...emptyCostStats("no_new_model_call"),
                        estimated_usd: 0,
                        pricing_source: "no_new_model_call",
                        is_estimate: false,
                    };
                    run.translationStats = {
                        usage: emptyUsageStats(
                            "reused_existing_no_new_translation",
                        ),
                        timing: emptyTimingStats(
                            "reused_existing_no_new_translation",
                        ),
                        cost: { ...noNewCost },
                        available: false,
                        reuse_accounting: {
                            original_run_id: run.reuseOfRunId,
                            original_translation_stats:
                                proofRun?.translationStats
                                    ? normalizeStoredTranslationStatistics(
                                          proofRun.translationStats,
                                      )
                                    : null,
                            new_model_call: false,
                            new_usage: null,
                            new_cost: { ...noNewCost },
                            no_double_billing: true,
                            billing_note:
                                "Reused an existing verified bilingual attachment; no new model call or new translation cost. Original cost is listed separately for reference only.",
                        },
                    };
                    const check = await this.verifyRun(run, true);
                    if (check.ok) {
                        run.state = "succeeded";
                        run.phase = "reused_existing";
                        run.finishedAt = this.deps.now();
                    } else {
                        run.state = "failed";
                        run.phase = "reused_existing_failed";
                        run.errorCode = "existing_reuse_failed";
                        run.errorMessage =
                            "已有双语附件复核失败（文件或父条目状态不符），未发起新翻译";
                        run.recovery =
                            "人工检查父条目下该附件文件是否完整；需要翻译时重新 plan";
                        run.finishedAt = this.deps.now();
                    }
                    if (run.translationStats) {
                        run.translationStats.timing.end_to_end_seconds =
                            Math.round(
                                ((run.finishedAt - run.startedAt) / 1000) *
                                    1000,
                            ) / 1000;
                    }
                    await this.persistRuns(run);
                } finally {
                    this.inFlightBySource.delete(run.sourceItemId);
                }
                return this.publicRun(run, false);
            }

            this.importedByRun.set(runId, []);
            void this.executeRun(runId, freshConfig, freshEffective).catch(
                async () => {
                    const current = this.runs.get(runId);
                    if (current && current.state === "running") {
                        current.state = "needs_verification";
                        current.errorCode = "unexpected_runner_error";
                        current.errorMessage = runErrorMessageFor(
                            "unexpected_runner_error",
                        );
                        current.recovery =
                            "执行器出现异常，请先回读父条目确认是否已有双语附件，不要盲目重发";
                        current.finishedAt = this.deps.now();
                        await this.persistRuns(current);
                    }
                    this.inFlightBySource.delete(
                        current?.sourceItemId || plan.source.itemId,
                    );
                },
            );
            return this.publicRun(run, false);
        } finally {
            this.applyingPlans.delete(planId);
            const waiters = this.applyWaiters.get(planId) || [];
            this.applyWaiters.delete(planId);
            for (const wake of waiters) wake();
        }
    }

    private syncImported(run: McpRunRecord, importedItems: any[]): void {
        const keys = importedItems
            .map((it) => (it && typeof it.key === "string" ? it.key : ""))
            .filter(Boolean);
        run.importedAttachmentKeys = Array.from(
            new Set([...(run.importedAttachmentKeys || []), ...keys]),
        );
        run.candidateAttachmentKeys = Array.from(
            new Set([...run.candidateAttachmentKeys, ...keys]),
        );
    }

    private async executeRun(
        runId: string,
        approvedConfig: ConfigMap,
        approvedEffective: McpEffectiveOptions,
        resumeTaskId?: string,
    ): Promise<void> {
        const run = this.runs.get(runId);
        if (!run) return;
        const importedItems = this.importedByRun.get(runId) || [];
        const timeoutMs = this.deps.runTimeoutMs ?? RUN_TIMEOUT_MS;
        let settled = false;
        let submitPhaseEntered = Boolean(resumeTaskId);
        let confirmedTaskFailure = false;
        let timer: ReturnType<typeof setTimeout> | undefined;
        try {
            const sourceItem = this.deps.getItemById(run.sourceItemId);
            if (!sourceItem)
                throw new Error("Source attachment disappeared before submit");

            const work = (async () => {
                const config = approvedConfig;
                const task = await this.deps.helper.buildTaskForItem(
                    sourceItem,
                    "translate",
                    config,
                );
                return this.deps.helper.runSharedTasks([task], {
                    importedItems,
                    mcpContext: approvedEffective,
                    resumeTaskId,
                    beforeResume: async (actualConfig) => {
                        const current = { ...actualConfig };
                        delete current.glossaryCsv;
                        const effective =
                            await this.deps.helper.getMcpEffectiveOptions(
                                current,
                            );
                        const llm = this.summaryFromEffective(
                            this.effectiveService(current),
                            effective,
                        );
                        if (
                            !run.approvedConfigHash ||
                            this.computeConfigHash(current, llm, effective) !==
                                run.approvedConfigHash
                        )
                            throw new Error(
                                "Approved settings changed before recovery",
                            );
                    },
                    onTaskAccepted: async (taskId) => {
                        if (!SAFE_TASK_ID_RE.test(taskId))
                            throw new Error("Invalid accepted task identity");
                        run.serverTaskId = taskId;
                        run.phase = "accepted";
                        await this.persistRuns(run);
                    },
                    onTaskConfirmedFailure: () => {
                        confirmedTaskFailure = true;
                    },
                    onSourceBytes: (bytes) => {
                        if (sha256Hex(bytes) !== run.sourceSha256)
                            throw new Error("Source changed before submit");
                    },
                    beforeSubmit: async (actualConfig) => {
                        if (run.serverTaskId)
                            throw new Error(
                                "An accepted task already exists; refusing a second submission",
                            );
                        const withoutGlossary = { ...actualConfig };
                        delete withoutGlossary.glossaryCsv;
                        const source = this.deps.getItemById(run.sourceItemId);
                        if (
                            !source ||
                            source.key !== run.sourceKey ||
                            Number(source.parentItemID) !== run.parentId ||
                            source.libraryID !== run.libraryId
                        ) {
                            throw new Error(
                                "Approved source identity changed before submission",
                            );
                        }
                        if (
                            stableStringify(withoutGlossary) !==
                            stableStringify(approvedConfig)
                        ) {
                            throw new Error(
                                `Approved request settings changed before submission (route=${actualConfig.serverUrl !== approvedConfig.serverUrl}, table=${actualConfig.tableMode !== approvedConfig.tableMode})`,
                            );
                        }
                        if (
                            String(actualConfig.glossaryCsv || "") !==
                            String(approvedEffective.glossaryCsv || "")
                        ) {
                            throw new Error(
                                "Approved glossary changed before submission",
                            );
                        }
                        run.mayHaveSubmitted = true;
                        await this.persistRuns(run);
                        const afterWrite = this.deps.getItemById(
                            run.sourceItemId,
                        );
                        if (
                            !afterWrite ||
                            afterWrite.key !== run.sourceKey ||
                            Number(afterWrite.parentItemID) !== run.parentId ||
                            afterWrite.libraryID !== run.libraryId
                        )
                            throw new Error("Source changed before submission");
                    },
                    onOutputBytes: async (name, bytes) => {
                        if (resumeTaskId) {
                            const fresh = await this.resolveSource(
                                run.sourceKey,
                            );
                            if (
                                fresh.snapshot.libraryId !== run.libraryId ||
                                fresh.snapshot.parentId !== run.parentId ||
                                fresh.snapshot.parentKey !== run.parentKey ||
                                fresh.snapshot.itemId !== run.sourceItemId ||
                                fresh.snapshot.sha256 !== run.sourceSha256
                            )
                                throw new Error(
                                    "Approved source changed before recovery import",
                                );
                            // Earlier outputs imported by this very recovery
                            // are not foreign attachments. Exclude them only
                            // after independently verifying their persisted key
                            // and content; unknown or changed evidence blocks.
                            const ownKeys = new Set<string>();
                            for (const entry of run.importedOutputs || []) {
                                if (!entry.imported) continue;
                                if (
                                    !entry.attachmentKey ||
                                    !entry.sha256 ||
                                    ownKeys.has(entry.attachmentKey) ||
                                    run.baselineChildKeys.includes(
                                        entry.attachmentKey,
                                    )
                                )
                                    throw new Error(
                                        "Unverified previous recovery output",
                                    );
                                const child = fresh.children.find(
                                    (item) => item.key === entry.attachmentKey,
                                );
                                if (
                                    !child ||
                                    child.deleted ||
                                    !child.isAttachment() ||
                                    child.libraryID !== run.libraryId ||
                                    Number(child.parentItemID) !== run.parentId
                                )
                                    throw new Error(
                                        "Previous recovery output moved or missing",
                                    );
                                const path = child.getFilePath();
                                if (
                                    !path ||
                                    !isPDFPath(path) ||
                                    !(await this.deps.fileExists(path))
                                )
                                    throw new Error(
                                        "Previous recovery output is unreadable",
                                    );
                                const previousBytes =
                                    await this.deps.readFileBytes(path);
                                validatePDFBytes(previousBytes, leafName(path));
                                if (sha256Hex(previousBytes) !== entry.sha256)
                                    throw new Error(
                                        "Previous recovery output changed",
                                    );
                                ownKeys.add(entry.attachmentKey);
                            }
                            const existing = await this.inspectExisting(
                                fresh.children.filter(
                                    (item) => !ownKeys.has(item.key),
                                ),
                                fresh.snapshot.originPdfCount,
                                fresh.snapshot,
                            );
                            if (existing.status !== "none")
                                throw new Error(
                                    "Existing output requires verification before recovery import",
                                );
                        }
                        const leaf = leafName(name);
                        const isBi = isBilingualOutputName(leaf);
                        validatePDFBytes(bytes, leaf);
                        const hash = sha256Hex(bytes);
                        if (
                            isBi &&
                            run.outputSha256 &&
                            run.outputSha256 !== hash
                        ) {
                            run.outputAmbiguous = true;
                            await this.persistRuns(run);
                            throw new Error(
                                "Multiple different bilingual outputs require manual verification",
                            );
                        }
                        if (isBi) run.outputSha256 = hash;
                        run.importedOutputs = mergeImportedOutputs(
                            run.importedOutputs,
                            [
                                {
                                    fileName: leaf,
                                    attachmentKey: null,
                                    sha256: hash,
                                    bilingual: isBi,
                                    imported: false,
                                },
                            ],
                        );
                        await this.persistRuns(run);
                    },
                    onOutputImported: (info) => {
                        if (!info || !info.attachmentKey) return;
                        const leaf = leafName(info.fileName);
                        const existing = (run.importedOutputs || []).find(
                            (e) => e.fileName === leaf,
                        );
                        run.importedOutputs = mergeImportedOutputs(
                            run.importedOutputs,
                            [
                                {
                                    fileName: leaf,
                                    attachmentKey: info.attachmentKey,
                                    sha256: existing?.sha256 ?? null,
                                    bilingual:
                                        existing?.bilingual ||
                                        isBilingualOutputName(leaf) ||
                                        run.bilingualOutputName === leaf,
                                    imported: true,
                                },
                            ],
                        );
                        run.importedAttachmentKeys = Array.from(
                            new Set([
                                ...(run.importedAttachmentKeys || []),
                                info.attachmentKey,
                            ]),
                        );
                        void this.persistRuns(run).catch(() => {});
                    },
                    onProgress: (update) => {
                        if (settled) return;
                        if (update.phase === "submitting")
                            submitPhaseEntered = true;
                        const progressTaskId = update.taskId ?? update.task_id;
                        if (
                            typeof progressTaskId === "string" ||
                            typeof progressTaskId === "number"
                        ) {
                            if (
                                run.serverTaskId &&
                                run.serverTaskId !== String(progressTaskId)
                            )
                                throw new Error(
                                    "Accepted task identity changed",
                                );
                            run.serverTaskId = String(progressTaskId);
                        }
                        if (typeof update.phase === "string")
                            run.phase = update.phase;
                        if (typeof update.percent === "number")
                            run.progressPercent = update.percent;
                        if (update.phase === "importing") {
                            run.state = "generated_not_attached";
                            this.syncImported(run, importedItems);
                            void this.persistRuns(run).catch(() => {});
                        }
                    },
                    onResponse: (response) => {
                        if (settled && !this.activeWork.has(runId)) return;
                        submitPhaseEntered = true;
                        const taskId = response.taskId ?? response.task_id;
                        run.serverTaskId =
                            typeof taskId === "string" ||
                            typeof taskId === "number"
                                ? String(taskId)
                                : run.serverTaskId;
                        const rawFiles = Array.isArray(response.fileList)
                            ? response.fileList
                            : [];
                        const rawPaths = Array.isArray(response.filePaths)
                            ? response.filePaths
                            : [];
                        const rawList = rawFiles.length ? rawFiles : rawPaths;
                        const outputNames = Array.from(
                            new Set(
                                rawList
                                    .filter(
                                        (f): f is string =>
                                            typeof f === "string",
                                    )
                                    .map((f) => leafName(f)),
                            ),
                        );
                        if (outputNames.length > 20) run.outputAmbiguous = true;
                        run.serverOutputs = outputNames.slice(0, 20);
                        const biOut = responseBilingualOutputs(response);
                        run.serverConfirmedBilingual =
                            response.bilingualDocument === true ||
                            biOut.length > 0 ||
                            run.serverOutputs.some(isBilingualOutputName);
                        run.bilingualOutputName =
                            biOut[0] ||
                            run.serverOutputs.find(isBilingualOutputName) ||
                            null;
                        run.translationStats = normalizeTranslationStatistics(
                            response.translationStats ??
                                response.translation_stats ??
                                response,
                            "server_did_not_report_statistics",
                        );
                        // Server finished producing output; until Zotero import and
                        // readback are verified it is "generated_not_attached".
                        run.state = "generated_not_attached";
                        run.phase = "response_received";
                        void this.persistRuns(run).catch(() => {});
                    },
                });
            })();
            this.activeWork.add(runId);
            void work.then(
                () => {
                    this.activeWork.delete(runId);
                    run.workActive = false;
                    void this.persistRuns(run).catch(() => {});
                },
                () => {
                    this.activeWork.delete(runId);
                    run.workActive = false;
                    void this.persistRuns(run).catch(() => {});
                },
            );

            const result = await Promise.race([
                work,
                new Promise<never>((_, reject) => {
                    timer = setTimeout(() => {
                        reject(
                            new McpBridgeError(
                                "run_timeout",
                                "MCP run exceeded its local wait deadline",
                                undefined,
                                504,
                            ),
                        );
                    }, timeoutMs);
                }),
            ]);
            settled = true;
            this.syncImported(run, importedItems);

            if (
                result.failed === 0 &&
                result.cancelled === 0 &&
                result.succeeded >= 1
            ) {
                run.phase = "verifying";
                await this.persistRuns(run);
                const check = await this.verifyRun(run, false);
                if (check.ok) {
                    run.state = "succeeded";
                    run.phase = "verified_attached";
                    run.errorCode = null;
                    run.errorMessage = null;
                    run.recovery = null;
                } else {
                    run.state = "needs_verification";
                    run.errorCode = "verification_failed";
                    run.errorMessage =
                        "插件流程返回完成，但回读 Zotero 未确认目标父条目下的独立可读双语 PDF";
                    run.recovery =
                        "请人工打开目标父条目核对附件；确认没有正确挂回前不要重复发起翻译。已导入的文件可保留或手动处理。";
                }
            } else {
                const producedOrImported =
                    importedItems.length > 0 ||
                    run.serverOutputs.length > 0 ||
                    run.state === "generated_not_attached";
                if (producedOrImported) {
                    run.state = "generated_not_attached";
                    run.errorCode = "import_or_partial_failure";
                    run.errorMessage = runErrorMessageFor(run.errorCode);
                    run.recovery =
                        "译文已生成或部分导入，不要直接重新翻译。请先在父条目附件和 PDF2zh Server 的 translated 目录中查找已有输出并手动挂回缺失文件，然后重新调用 pdf2zh_status 复核。";
                } else if (
                    run.serverTaskId &&
                    !confirmedTaskFailure &&
                    result.cancelled === 0
                ) {
                    run.state = "needs_verification";
                    run.errorCode = "server_task_unconfirmed";
                    run.errorMessage = runErrorMessageFor(run.errorCode);
                    run.recovery = runRecoveryFor(run);
                } else {
                    run.state = "failed";
                    run.errorCode = submitPhaseEntered
                        ? "translation_failed"
                        : "preflight_or_validation_failed";
                    run.errorMessage = runErrorMessageFor(run.errorCode);
                    run.recovery = submitPhaseEntered
                        ? "请求可能已提交；请先核对 Server 任务和已有输出，勿盲目重发。"
                        : "请求尚未提交；修复预检问题后重新 plan 并取得批准。";
                }
            }
            run.finishedAt = this.deps.now();
            if (!run.translationStats) {
                run.translationStats = normalizeTranslationStatistics(
                    null,
                    "server_did_not_report_statistics",
                );
            }
            run.translationStats.timing.end_to_end_seconds =
                Math.round(((run.finishedAt - run.startedAt) / 1000) * 1000) /
                1000;
        } catch (error) {
            settled = true;
            const isTimeout =
                error instanceof McpBridgeError && error.code === "run_timeout";
            run.state = "needs_verification";
            run.finishedAt = this.deps.now();
            if (!run.translationStats) {
                run.translationStats = normalizeTranslationStatistics(
                    null,
                    "server_did_not_report_statistics",
                );
            }
            run.translationStats.timing.end_to_end_seconds =
                Math.round(((run.finishedAt - run.startedAt) / 1000) * 1000) /
                1000;
            if (isTimeout) {
                run.errorCode = "run_timeout";
                run.errorMessage = `任务超过 MCP 本地等待上限（${Math.round(timeoutMs / 1000)} 秒），后台插件任务可能仍在运行`;
                run.recovery =
                    "不要立即重发！后台翻译或 Server 任务可能仍在继续。请稍后再次调用 pdf2zh_status（若随后完成并正确挂回会自动转为成功）或人工检查父条目与 Server 任务状态。";
            } else if (!submitPhaseEntered) {
                run.state = "failed";
                run.errorCode = "preflight_or_validation_failed";
                run.errorMessage = runErrorMessageFor(run.errorCode);
                run.recovery =
                    "预检或文件校验在提交翻译请求前失败，未产生模型计费且预约已释放。修复 Server 连通性或预检问题后重新 plan/apply。";
            } else {
                run.errorCode = "run_interrupted_or_error";
                run.errorMessage = runErrorMessageFor(run.errorCode);
                run.recovery =
                    "无法确认请求是否已完整结束；请先查询父条目附件和 Server 任务列表，避免重复计费。插件重载后本 run 状态会被保留并回读核对。";
            }
        } finally {
            if (timer) clearTimeout(timer);
            if (this.inFlightBySource.get(run.sourceItemId) === run.runId) {
                this.inFlightBySource.delete(run.sourceItemId);
            }
            await this.persistRuns(run);
        }
    }

    private async verifyRun(
        run: McpRunRecord,
        isReuse: boolean,
    ): Promise<{ ok: boolean; evidence: McpVerificationEvidence }> {
        const userLib = this.deps.getUserLibraryID();
        const sourceRaw = await this.deps.getItemByKeyAsync(
            run.libraryId,
            run.sourceKey,
        );
        const source: BridgeItem | null =
            sourceRaw && typeof sourceRaw === "object" ? sourceRaw : null;
        const parentId =
            source && typeof source.parentItemID === "number"
                ? source.parentItemID
                : run.parentId;
        const parentRaw = parentId ? this.deps.getItemById(parentId) : null;
        const parent: BridgeItem | null =
            parentRaw && typeof parentRaw === "object" ? parentRaw : null;
        const libraryOk =
            run.libraryId === userLib &&
            (!source || source.libraryID === run.libraryId);
        const sourceOk =
            Boolean(source) &&
            !source!.deleted &&
            source!.isAttachment() &&
            source!.key === run.sourceKey &&
            source!.libraryID === run.libraryId &&
            Number(source!.parentItemID) === run.parentId;
        const parentOk =
            Boolean(parent) &&
            !parent!.deleted &&
            parent!.isRegularItem() &&
            parent!.key === run.parentKey &&
            Number(parent!.id) === run.parentId;

        let sourceUnchanged = false;
        if (sourceOk) {
            try {
                const fp = source!.getFilePath();
                if (
                    typeof fp === "string" &&
                    isPDFPath(fp) &&
                    (await this.deps.fileExists(fp))
                ) {
                    const bytes = await this.deps.readFileBytes(fp);
                    sourceUnchanged = sha256Hex(bytes) === run.sourceSha256;
                }
            } catch {
                sourceUnchanged = false;
            }
        }

        const serverBilingualConfirmed = runConfirmedBilingual(run);
        const outputAmbiguous = Boolean(run.outputAmbiguous);

        interface CandidateCheck {
            item: BridgeItem;
            sha: string | null;
            pass: boolean;
            attachmentKeyIndependent: boolean;
            attachmentUnderExpectedParent: boolean;
            pdfReadable: boolean;
            nonEmptyPdf: boolean;
            bilingualMarkerOk: boolean;
            outputSha256Match: boolean;
            importedAttachmentKeyRecorded: boolean;
            deltaCandidate: boolean;
        }

        const checkCandidate = async (
            item: BridgeItem,
        ): Promise<CandidateCheck> => {
            const importedAttachmentKeyRecorded = recordKey(run, item.key);
            const deltaCandidate = !run.baselineChildKeys.includes(item.key);
            const attachmentKeyIndependent = item.key !== run.sourceKey;
            const attachmentUnderExpectedParent =
                Number(item.parentItemID) === run.parentId &&
                item.libraryID === run.libraryId;
            let pdfReadable = false;
            let nonEmptyPdf = false;
            let sha: string | null = null;
            if (
                item.isAttachment() &&
                !item.deleted &&
                item.libraryID === run.libraryId
            ) {
                const fp = item.getFilePath();
                if (typeof fp === "string" && isPDFPath(fp)) {
                    try {
                        if (await this.deps.fileExists(fp)) {
                            const bytes = await this.deps.readFileBytes(fp);
                            nonEmptyPdf = bytes.byteLength > 0;
                            validatePDFBytes(bytes, leafName(fp));
                            pdfReadable = true;
                            sha = sha256Hex(bytes);
                        }
                    } catch {
                        pdfReadable = false;
                    }
                }
            }
            const outputSha256Match = Boolean(
                !outputAmbiguous &&
                    run.outputSha256 &&
                    sha &&
                    sha === run.outputSha256,
            );
            const name = leafName(item.getFilePath() || "");
            const bilingualMarkerOk =
                isBilingualOutputName(name) ||
                titleSuggestsBilingual(String(item.getField("title") || ""));
            const hashChainOk =
                serverBilingualConfirmed &&
                outputSha256Match &&
                sha !== run.sourceSha256 &&
                !outputAmbiguous &&
                (importedAttachmentKeyRecorded || deltaCandidate);
            const pass =
                attachmentKeyIndependent &&
                attachmentUnderExpectedParent &&
                pdfReadable &&
                nonEmptyPdf &&
                hashChainOk;
            return {
                item,
                sha,
                pass,
                attachmentKeyIndependent,
                attachmentUnderExpectedParent,
                pdfReadable,
                nonEmptyPdf,
                bilingualMarkerOk,
                outputSha256Match,
                importedAttachmentKeyRecorded,
                deltaCandidate,
            };
        };

        const poolItems = allParentChildren(parent, this.deps).filter(
            (child) =>
                child.key !== run.sourceKey &&
                (recordKey(run, child.key) ||
                    !run.baselineChildKeys.includes(child.key) ||
                    (isReuse && child.key === run.expectedBilingualKey)),
        );
        const checks: CandidateCheck[] = [];
        for (const item of poolItems) {
            if (isReuse && item.key !== run.expectedBilingualKey) continue;
            checks.push(await checkCandidate(item));
        }
        const passing = checks.filter((c) => c.pass);
        const uniqueCandidate = passing.length === 1;
        const chosenCheck = uniqueCandidate ? passing[0] : null;
        const repCheck =
            chosenCheck ||
            checks.find((c) => c.importedAttachmentKeyRecorded) ||
            checks[0] ||
            null;
        const chosen = chosenCheck ? chosenCheck.item : null;

        const failureReasons: string[] = [];
        if (!libraryOk) failureReasons.push("library_mismatch");
        if (!parentOk) failureReasons.push("parent_mismatch");
        if (!sourceOk) failureReasons.push("source_missing_or_moved");
        if (!sourceUnchanged) failureReasons.push("source_changed");
        if (outputAmbiguous) failureReasons.push("output_ambiguous");
        if (!serverBilingualConfirmed)
            failureReasons.push("server_bilingual_not_confirmed");
        if (!uniqueCandidate)
            failureReasons.push(
                passing.length === 0
                    ? "no_matching_bilingual_candidate"
                    : "multiple_matching_candidates",
            );
        if (repCheck && !repCheck.outputSha256Match)
            failureReasons.push("output_sha256_not_matched");
        if (repCheck && !repCheck.pdfReadable)
            failureReasons.push("candidate_pdf_not_readable");

        // For a multi-output Server response, each named file must be tied to
        // one distinct, readable attachment and the bytes observed at import.
        // Old single-output records retain their existing compatibility path.
        let allOutputsVerified = true;
        const expectedOutputs = Array.from(new Set(run.serverOutputs || []));
        const pendingClaims: Array<{ fileName: string; key: string }> = [];
        const workerActive =
            this.activeWork.has(run.runId) ||
            (run.workActive === true &&
                (!this.deps.getProcessId?.() ||
                    !run.workerProcessId ||
                    run.workerProcessId === this.deps.getProcessId?.()));
        if (!isReuse && expectedOutputs.length > 1) {
            const keys = new Set<string>();
            for (const name of expectedOutputs) {
                const matches = (run.importedOutputs || []).filter(
                    (entry) => entry.fileName === name,
                );
                const entry = matches.length === 1 ? matches[0] : null;
                let key = entry?.imported ? entry.attachmentKey : null;
                if (
                    !key &&
                    entry?.sha256 &&
                    !entry.imported &&
                    !workerActive &&
                    libraryOk &&
                    parentOk &&
                    sourceOk &&
                    sourceUnchanged &&
                    !outputAmbiguous
                ) {
                    const sameDigestOutputs = (
                        run.importedOutputs || []
                    ).filter(
                        (other) =>
                            expectedOutputs.includes(other.fileName) &&
                            other.sha256 === entry.sha256,
                    );
                    const candidates = checks.filter(
                        (candidate) =>
                            candidate.sha === entry.sha256 &&
                            candidate.pdfReadable &&
                            candidate.nonEmptyPdf &&
                            candidate.attachmentUnderExpectedParent &&
                            candidate.attachmentKeyIndependent &&
                            candidate.deltaCandidate,
                    );
                    if (
                        sameDigestOutputs.length === 1 &&
                        candidates.length === 1
                    ) {
                        key = candidates[0].item.key;
                        pendingClaims.push({ fileName: name, key });
                    }
                }
                if (!entry || !key || !entry.sha256 || keys.has(key)) {
                    allOutputsVerified = false;
                    break;
                }
                const matchingAttachments = checks.filter(
                    (candidate) =>
                        candidate.sha === entry.sha256 &&
                        candidate.pdfReadable &&
                        candidate.nonEmptyPdf &&
                        candidate.attachmentUnderExpectedParent &&
                        candidate.attachmentKeyIndependent &&
                        candidate.deltaCandidate,
                );
                const knownKeys = new Set([
                    ...(run.importedOutputs || [])
                        .filter(
                            (item) =>
                                item.imported &&
                                item.attachmentKey &&
                                expectedOutputs.includes(item.fileName),
                        )
                        .map((item) => item.attachmentKey),
                    ...pendingClaims.map((item) => item.key),
                ]);
                if (
                    !matchingAttachments.some(
                        (candidate) => candidate.item.key === key,
                    ) ||
                    matchingAttachments.some(
                        (candidate) => !knownKeys.has(candidate.item.key),
                    )
                ) {
                    allOutputsVerified = false;
                    break;
                }
                keys.add(key);
                const item = await this.deps.getItemByKeyAsync(
                    run.libraryId,
                    key,
                );
                if (
                    !item ||
                    item.deleted ||
                    !item.isAttachment() ||
                    item.key === run.sourceKey ||
                    item.libraryID !== run.libraryId ||
                    Number(item.parentItemID) !== run.parentId ||
                    run.baselineChildKeys.includes(item.key)
                ) {
                    allOutputsVerified = false;
                    break;
                }
                try {
                    const path = item.getFilePath();
                    if (
                        !path ||
                        !isPDFPath(path) ||
                        !(await this.deps.fileExists(path))
                    )
                        throw new Error("missing output");
                    const bytes = await this.deps.readFileBytes(path);
                    validatePDFBytes(bytes, leafName(path));
                    if (sha256Hex(bytes) !== entry.sha256)
                        throw new Error("output changed");
                } catch {
                    allOutputsVerified = false;
                    break;
                }
            }
        }
        if (!allOutputsVerified)
            failureReasons.push("outputs_incomplete_or_unverified");

        const evidence: McpVerificationEvidence = {
            checkedAt: this.deps.now(),
            libraryOk,
            parentOk,
            sourceOk,
            sourceUnchanged,
            attachmentKeyIndependent: repCheck
                ? repCheck.attachmentKeyIndependent
                : false,
            attachmentUnderExpectedParent: repCheck
                ? repCheck.attachmentUnderExpectedParent
                : false,
            pdfReadable: repCheck ? repCheck.pdfReadable : false,
            bilingualMarkerOk: repCheck ? repCheck.bilingualMarkerOk : false,
            bilingualItemKey: chosen ? chosen.key : null,
            serverBilingualConfirmed,
            outputSha256Match: repCheck ? repCheck.outputSha256Match : false,
            importedAttachmentKeyRecorded: repCheck
                ? repCheck.importedAttachmentKeyRecorded
                : false,
            uniqueCandidate,
            nonEmptyPdf: repCheck ? repCheck.nonEmptyPdf : false,
            outputAmbiguous,
            deltaCandidate: repCheck ? repCheck.deltaCandidate : false,
            failureReasons: Array.from(new Set(failureReasons)),
        };
        run.verification = evidence;
        if (chosen) {
            run.candidateAttachmentKeys = Array.from(
                new Set([...run.candidateAttachmentKeys, chosen.key]),
            );
        }
        const ok =
            libraryOk &&
            parentOk &&
            sourceOk &&
            sourceUnchanged &&
            Boolean(chosen) &&
            evidence.attachmentKeyIndependent &&
            evidence.attachmentUnderExpectedParent &&
            evidence.pdfReadable &&
            evidence.nonEmptyPdf &&
            !outputAmbiguous &&
            uniqueCandidate &&
            allOutputsVerified;
        if (ok && pendingClaims.length) {
            for (const claim of pendingClaims) {
                const entry = (run.importedOutputs || []).find(
                    (item) => item.fileName === claim.fileName,
                );
                if (entry) {
                    entry.attachmentKey = claim.key;
                    entry.imported = true;
                }
                run.importedAttachmentKeys = Array.from(
                    new Set([...(run.importedAttachmentKeys || []), claim.key]),
                );
            }
        }
        return { ok, evidence };
    }

    private async tryResume(run: McpRunRecord): Promise<void> {
        if (
            run.state !== "needs_verification" ||
            !run.serverTaskId ||
            !SAFE_TASK_ID_RE.test(run.serverTaskId) ||
            !run.approvedConfigHash ||
            !/^[a-f0-9]{64}$/i.test(run.approvedConfigHash) ||
            (run.workActive === true &&
                (!this.deps.getProcessId?.() ||
                    !run.workerProcessId ||
                    run.workerProcessId === this.deps.getProcessId?.())) ||
            ![
                "server_task_unconfirmed",
                "run_timeout",
                "run_timeout_unconfirmed",
                "interrupted_by_reload",
                "run_interrupted_or_error",
            ].includes(run.errorCode || "") ||
            this.activeWork.has(run.runId) ||
            this.recovering.has(run.runId)
        )
            return;
        this.recovering.add(run.runId);
        try {
            const config =
                this.deps.helper.getValidatedServerConfig("translate");
            const effective =
                await this.deps.helper.getMcpEffectiveOptions(config);
            const llm = this.summaryFromEffective(
                this.effectiveService(config),
                effective,
            );
            if (
                this.computeConfigHash(config, llm, effective) !==
                run.approvedConfigHash
            )
                return;
            const source = await this.resolveSource(run.sourceKey);
            if (
                source.snapshot.libraryId !== run.libraryId ||
                source.snapshot.parentId !== run.parentId ||
                source.snapshot.parentKey !== run.parentKey ||
                source.snapshot.itemId !== run.sourceItemId ||
                source.snapshot.sha256 !== run.sourceSha256
            )
                return;
            const existing = await this.inspectExisting(
                source.children,
                source.snapshot.originPdfCount,
                source.snapshot,
            );
            if (existing.status !== "none") return;
            let claimed = false;
            await this.deps.withRunStoreLock(async () => {
                await this.mergeStoredRuns();
                const current = this.runs.get(run.runId);
                if (
                    !current ||
                    current.state !== "needs_verification" ||
                    current.serverTaskId !== run.serverTaskId ||
                    current.approvedConfigHash !== run.approvedConfigHash ||
                    this.activeWork.has(run.runId)
                )
                    return;
                const previous = {
                    state: current.state,
                    phase: current.phase,
                    instanceId: current.instanceId,
                    workerProcessId: current.workerProcessId,
                    workActive: current.workActive,
                    errorCode: current.errorCode,
                    errorMessage: current.errorMessage,
                    recovery: current.recovery,
                    finishedAt: current.finishedAt,
                };
                current.state = "running";
                current.phase = "resuming";
                current.instanceId = this.instanceId;
                current.workerProcessId = this.deps.getProcessId?.() ?? null;
                current.workActive = true;
                current.errorCode = null;
                current.errorMessage = null;
                current.recovery = null;
                current.finishedAt = null;
                try {
                    await this.writeRunsLocked(current.runId);
                } catch (error) {
                    Object.assign(current, previous);
                    throw error;
                }
                this.inFlightBySource.set(current.sourceItemId, current.runId);
                claimed = true;
            });
            if (claimed) {
                void this.executeRun(
                    run.runId,
                    config,
                    effective,
                    run.serverTaskId,
                ).catch(() => {});
            }
        } catch {
            // No automatic submission or import when any recovery evidence is unavailable.
        } finally {
            this.recovering.delete(run.runId);
        }
    }

    private async status(runId: string): Promise<Record<string, unknown>> {
        await this.mergeStoredRuns();
        const run = this.runs.get(runId);
        if (!run) {
            throw new McpBridgeError(
                "run_not_found",
                "Unknown run_id (it may belong to another profile or have been pruned).",
                "确认 run_id 来自本机桥最近一次 pdf2zh_apply 返回",
                404,
            );
        }
        const imported = this.importedByRun.get(runId);
        if (imported) this.syncImported(run, imported);

        let changed = false;
        if (run.state === "running") {
            const timeoutMs = this.deps.runTimeoutMs ?? RUN_TIMEOUT_MS;
            if (this.deps.now() - run.startedAt > timeoutMs + 5000) {
                run.state = "needs_verification";
                run.errorCode = "run_timeout_unconfirmed";
                run.errorMessage = "任务超过等待上限仍未返回终态";
                run.recovery =
                    "请人工核对父条目与 Server 任务状态，不要直接重发";
                run.finishedAt = this.deps.now();
                changed = true;
            }
        }
        // Readback reconciliation: never trust a status without checking Zotero.
        if (
            run.state === "succeeded" ||
            run.state === "needs_verification" ||
            run.state === "generated_not_attached"
        ) {
            const check = await this.verifyRun(run, run.reused);
            const workerActive =
                this.activeWork.has(runId) ||
                (run.workActive === true &&
                    (!this.deps.getProcessId?.() ||
                        !run.workerProcessId ||
                        run.workerProcessId === this.deps.getProcessId?.()));
            if (check.ok && run.state !== "succeeded" && !workerActive) {
                run.state = "succeeded";
                run.phase = run.reused
                    ? "reused_existing"
                    : "verified_attached";
                run.errorCode = null;
                run.errorMessage = null;
                run.recovery = null;
                run.finishedAt = this.deps.now();
                if (!run.translationStats) {
                    run.translationStats = normalizeTranslationStatistics(
                        null,
                        "server_did_not_report_statistics",
                    );
                }
                run.translationStats.timing.end_to_end_seconds =
                    Math.round(run.finishedAt - run.startedAt) / 1000;
                changed = true;
            } else if (!check.ok && run.state === "succeeded") {
                run.state = "needs_verification";
                run.errorCode = "post_success_check_failed";
                run.errorMessage =
                    "此前已核对成功的双语附件当前未通过 Zotero 回读（可能被删除、移动或文件损坏）";
                run.recovery = "人工检查目标父条目下的附件键与文件路径";
                changed = true;
            }
        }
        if (changed) await this.persistRuns(run);
        await this.tryResume(run);
        return this.publicRun(run, false);
    }
}

function dirNameOf(path: string): string {
    return String(path).replace(/[/\\][^/\\]*$/, "");
}

function randomHexFromGecko(byteCount: number): string {
    const g = globalThis as any;
    const out: number[] = [];
    if (g.crypto && typeof g.crypto.getRandomValues === "function") {
        const buf = new Uint8Array(byteCount);
        g.crypto.getRandomValues(buf);
        for (const b of buf) out.push(b);
    } else {
        const C =
            g.Components ||
            (typeof Components !== "undefined" ? Components : undefined);
        const rng = C?.classes?.["@mozilla.org/security/random-generator;1"]
            ?.createInstance(C.interfaces.nsIRandomGenerator)
            ?.randomBytes(byteCount);
        if (!rng) {
            throw new Error("Secure random generator is unavailable in Zotero");
        }
        for (let i = 0; i < byteCount; i++) {
            out.push(
                typeof rng === "string"
                    ? rng.charCodeAt(i) & 0xff
                    : Number(rng[i]) & 0xff,
            );
        }
    }
    return out.map((b) => b.toString(16).padStart(2, "0")).join("");
}

function defaultDiscoveryPath(): string {
    const g = globalThis as any;
    const C =
        g.Components ||
        (typeof Components !== "undefined" ? Components : undefined);
    const services =
        g.Services || (typeof Services !== "undefined" ? Services : undefined);
    const override = services?.env?.get("PDF2ZH_MCP_DISCOVERY_FILE");
    if (override) {
        if (!/^(?:[A-Za-z]:[\\/]|\/(?!\/))/.test(override))
            throw new Error(
                "Discovery override must be an absolute local path",
            );
        return override;
    }
    const home = services?.dirsvc?.get("Home", C?.interfaces?.nsIFile)?.path;
    if (home)
        return PathUtils.join(
            home,
            ".pdf2zh-mcp",
            MCP_BRIDGE_DISCOVERY_FILENAME,
        );
    return PathUtils.join(
        (Zotero as any).Profile.dir,
        MCP_BRIDGE_DISCOVERY_FILENAME,
    );
}

function getZoteroHttpPort(): number {
    try {
        const p = Number((Zotero.Server as any).port);
        if (Number.isInteger(p) && p > 0) return p;
    } catch {
        // Server.port throws when Zotero.Server has not finished starting.
    }
    const configured = Number(Zotero.Prefs.get("httpServer.port"));
    return Number.isInteger(configured) && configured > 0 ? configured : 23119;
}

function createZoteroDeps(): BridgeDeps {
    const helper: BridgeHelper = {
        getValidatedServerConfig: (endpoint) =>
            PDF2zhHelperFactory.getValidatedServerConfig(endpoint),
        buildTaskForItem: (item, endpoint, config) =>
            PDF2zhHelperFactory.buildTaskForItem(
                item as Zotero.Item,
                endpoint,
                config,
            ),
        runSharedTasks: (tasks, options) =>
            PDF2zhHelperFactory.runSharedTasks(tasks, {
                importedItems: options.importedItems as
                    | Zotero.Item[]
                    | undefined,
                onProgress: (update) => options.onProgress?.(update),
                onResponse: (response) => options.onResponse?.(response),
                onSourceBytes: options.onSourceBytes,
                onOutputBytes: options.onOutputBytes,
                onOutputImported: options.onOutputImported,
                beforeSubmit: options.beforeSubmit,
                resumeTaskId: options.resumeTaskId,
                beforeResume: options.beforeResume,
                onTaskAccepted: options.onTaskAccepted,
                onTaskConfirmedFailure: options.onTaskConfirmedFailure,
                mcpContext: options.mcpContext,
            }),
        getActiveLLMApiConfig: (service) =>
            PDF2zhHelperFactory.getActiveLLMApiConfig(service),
        getMcpEffectiveOptions: (config) =>
            PDF2zhHelperFactory.getMcpEffectiveOptions(config as any),
    };
    return {
        now: () => Date.now(),
        randomHex: (n) => randomHexFromGecko(n),
        getUserLibraryID: () => Zotero.Libraries.userLibraryID,
        getItemByKeyAsync: async (libraryID, key) =>
            (await Zotero.Items.getByLibraryAndKeyAsync(
                libraryID,
                key,
            )) as unknown as BridgeItem | false,
        getItemByKeyAnyLibraryAsync: async (key) => {
            const libraries = (Zotero.Libraries as any).getAll?.() || [];
            for (const lib of libraries) {
                const id = Number(lib?.libraryID);
                if (!Number.isInteger(id)) continue;
                const found = await Zotero.Items.getByLibraryAndKeyAsync(
                    id,
                    key,
                );
                if (found) return found as unknown as BridgeItem;
            }
            return null;
        },
        getItemById: (id) =>
            Zotero.Items.get(id) as unknown as BridgeItem | false,
        fileExists: async (path) => {
            try {
                return await IOUtils.exists(path);
            } catch {
                return false;
            }
        },
        readFileBytes: (path) => IOUtils.read(path),
        fileStat: async (path) => {
            const stat = await IOUtils.stat(path);
            return {
                size: Number(stat.size) || 0,
                lastModified: Number(stat.lastModified) || 0,
            };
        },
        readTextFile: async (path) => {
            if (!(await IOUtils.exists(path))) return null;
            return await IOUtils.readUTF8(path);
        },
        writeTextFile: async (path, content) => {
            const dir = dirNameOf(path);
            if (dir) await IOUtils.makeDirectory(dir);
            await IOUtils.writeUTF8(path, content, {
                tmpPath: `${path}.tmp`,
                flush: true,
            });
        },
        withRunStoreLock: async (action) => {
            const path = PathUtils.join(
                (Zotero as any).Profile.dir,
                `${MCP_RUNS_FILENAME}.lock`,
            );
            let acquired = false;
            for (let attempt = 0; attempt < 40; attempt++) {
                try {
                    await IOUtils.writeUTF8(path, "PDF2zh MCP run store lock", {
                        mode: "create",
                        flush: true,
                    });
                    acquired = true;
                    break;
                } catch (error) {
                    // The owner may release between our failed create and any
                    // existence check. Retry only the explicit create collision.
                    if (
                        !/NoModificationAllowedError|NS_ERROR_FILE_ALREADY_EXISTS/.test(
                            `${(error as any)?.name || ""} ${errorText(error)}`,
                        )
                    )
                        throw error;
                    await Zotero.Promise.delay(50);
                }
            }
            if (!acquired)
                throw new Error(
                    "Run store lock unavailable; verify no previous instance is active.",
                );
            try {
                return await action();
            } finally {
                await IOUtils.remove(path);
            }
        },
        removeFile: async (path) => {
            try {
                if (await IOUtils.exists(path)) await IOUtils.remove(path);
            } catch {
                // Best effort on shutdown.
            }
        },
        runsFilePath: () =>
            PathUtils.join((Zotero as any).Profile.dir, MCP_RUNS_FILENAME),
        log: (message) => Zotero.log(message),
        getPref: (key) => getPref(key as any),
        helper,
        discoverServerHealth: async (url) => {
            const result = await discoverLocalServerHealth(
                url,
                (u) =>
                    axios.get(u, {
                        timeout: 6000,
                        validateStatus: () => true,
                    }),
                {
                    probeGet: (u) =>
                        axios.get(u, {
                            timeout: 2000,
                            validateStatus: () => true,
                        }),
                    // Never probe unrelated local servers in the 8890-8899 pool
                    // or read another server's discovery file during MCP health.
                    portPool: [],
                },
            );
            return result as unknown as Record<string, unknown>;
        },
        isLinkModeLinkedUrl: (mode) => {
            const linkedUrl = (Zotero.Attachments as any).LINK_MODE_LINKED_URL;
            return typeof linkedUrl === "number" && mode === linkedUrl;
        },
        isPluginAlive: () => Boolean(addon?.data?.alive),
        getProcessId: () => {
            const pid = Number(
                (globalThis as any).Services?.appinfo?.processID,
            );
            return Number.isSafeInteger(pid) && pid > 0 ? pid : null;
        },
    };
}

/**
 * Lifecycle owner for the optional bridge. Registers and unregisters a single
 * Zotero.Server endpoint and writes/removes the user-only discovery file.
 */
export class PDF2zhMcpBridgeManager {
    private static instance: PDF2zhMcpBridgeManager | null = null;
    private core: PDF2zhMcpBridgeCore | null = null;
    private endpointClass: any = null;
    private prefObserver: any = null;
    private discoveryPath = "";
    private running = false;

    static getInstance(): PDF2zhMcpBridgeManager {
        if (!PDF2zhMcpBridgeManager.instance) {
            PDF2zhMcpBridgeManager.instance = new PDF2zhMcpBridgeManager();
        }
        return PDF2zhMcpBridgeManager.instance;
    }

    isRunning(): boolean {
        return this.running;
    }

    private ensurePrefObserver(): void {
        if (this.prefObserver) return;
        try {
            const fullPref = `${pluginConfig.prefsPrefix}.mcpEnabled`;
            this.prefObserver = Zotero.Prefs.registerObserver(
                fullPref,
                () => {
                    void this.syncEnabled().catch((error) => {
                        Zotero.logError(
                            error instanceof Error
                                ? error
                                : new Error(String(error)),
                        );
                    });
                },
                true,
            );
        } catch (error) {
            Zotero.logError(
                error instanceof Error ? error : new Error(String(error)),
            );
        }
    }

    private unregisterPrefObserver(): void {
        if (this.prefObserver && Zotero.Prefs?.unregisterObserver) {
            try {
                Zotero.Prefs.unregisterObserver(this.prefObserver);
            } catch {
                // Ignore cleanup errors during shutdown.
            }
        }
        this.prefObserver = null;
    }

    async startIfEnabled(): Promise<void> {
        // Keep observing even while disabled (the default) so toggling the
        // preference in settings starts/stops the bridge without a restart.
        this.ensurePrefObserver();
        if (getPref("mcpEnabled") !== true) {
            await this.stop();
            return;
        }
        await this.start();
    }

    async syncEnabled(): Promise<void> {
        await this.startIfEnabled();
    }

    async start(): Promise<void> {
        if (this.running) return;
        const server = Zotero.Server as any;
        if (!server || !server.Endpoints) {
            Zotero.log(
                "PDF2zh MCP: Zotero.Server endpoints are unavailable; bridge not started",
            );
            return;
        }
        try {
            const core = new PDF2zhMcpBridgeCore(createZoteroDeps());
            const token = randomHexFromGecko(32);
            class McpEndpoint {
                supportedMethods = ["POST"];
                supportedDataTypes = ["application/json"];
                allowRequestsFromUnsafeWebContent = false;
                init = async (req: any): Promise<[number, string, string]> => {
                    const result = await core.handleHttpRequest({
                        method: String(req?.method || "POST"),
                        headers: (req?.headers || {}) as Record<string, string>,
                        data: req?.data,
                    });
                    return result;
                };
            }
            server.Endpoints[MCP_BASE_PATH] = McpEndpoint;
            this.core = core;
            this.endpointClass = McpEndpoint;
            this.running = true;
            core.setRunningState(true, token);
            await core.loadPersistedRuns();

            this.discoveryPath = defaultDiscoveryPath();
            const endpointUrl = `http://127.0.0.1:${getZoteroHttpPort()}${MCP_BASE_PATH}`;
            const discovery = {
                service: MCP_BRIDGE_SERVICE,
                schema_version: MCP_SCHEMA_VERSION,
                instance_id: core.getInstanceId(),
                endpoint: endpointUrl,
                token,
                started_at: new Date().toISOString(),
                plugin_version: pluginVersion,
            };
            const content = JSON.stringify(discovery, null, 2);
            await IOUtils.makeDirectory(dirNameOf(this.discoveryPath));
            await IOUtils.writeUTF8(this.discoveryPath, content);
            const io = IOUtils as any;
            if (typeof io.setPermissions === "function") {
                try {
                    await io.setPermissions(this.discoveryPath, 0o600);
                } catch {
                    // Windows ACLs are governed by user profile permissions.
                }
            }

            this.ensurePrefObserver();
            Zotero.log("PDF2zh MCP bridge enabled on local Zotero Server");
        } catch (error) {
            await this.stop();
            throw error;
        }
    }

    async stop(): Promise<void> {
        const wasRunning = this.running;
        this.running = false;

        if (this.endpointClass) {
            const endpoints = (Zotero.Server as any)?.Endpoints;
            if (endpoints && endpoints[MCP_BASE_PATH] === this.endpointClass) {
                delete endpoints[MCP_BASE_PATH];
            }
        }
        this.endpointClass = null;
        this.core?.setRunningState(false, "");
        this.core = null;

        const discoveryPath = this.discoveryPath;
        this.discoveryPath = "";
        if (wasRunning && discoveryPath) {
            try {
                await IOUtils.remove(discoveryPath);
            } catch {
                // File may not exist; never fail shutdown over cleanup.
            }
        }
    }

    /** Full plugin shutdown: stop the bridge and release the pref observer. */
    async shutdown(): Promise<void> {
        this.unregisterPrefObserver();
        await this.stop();
    }
}
