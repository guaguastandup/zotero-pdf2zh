import { getPref, setPref, clearPref } from "../utils/prefs";
import { getString } from "../utils/locale";
import { version as pluginVersion } from "../../package.json";
import { FileProcessor } from "./pdf2zhFileProcessor";
import { tableModeFromPref, supportsTableMode } from "./pdf2zhTableMode";
import { supportsReferenceSkip } from "./pdf2zhReferenceSkip";
import {
    needsDeepSeekFlashPatch,
    supportsDeepSeekFlashPatch,
} from "./pdf2zhDeepSeekFlash";
import {
    buildAttachmentTitle,
    extractServiceFromAttachmentTitle,
} from "./pdf2zhTitleFormat";
import { presentableError, errorDialogSummary } from "./errorCatalog";
import {
    classifyPDFFileName,
    isPDFPath,
    taskFinishedWithoutFiles,
    validatePDFBytes,
} from "./pdf2zhAttachmentUtils";
import {
    ServerConfig,
    PDFType,
    PDFOperationOptions,
    JobProgressUpdate,
} from "./pdf2zhTypes";
import { loadLLMApisFromPrefs } from "./preferenceScript";
import { translationConfig, wenyiModelOptions } from "./wenyiConfig";
import axios from "axios";
import {
    OMNI_URL,
    omniBase,
    type OmniPair,
    OmniSourceUnavailable,
    arxivCandidates,
    omniApi,
    omniOutput,
    findOmniPair,
    omniService,
    omniTarget,
    translateArxiv,
} from "./omniPaper";
import { readGlossaryFile } from "./pdf2zhGlossary";
import { supportsWenyi } from "./pdf2zhWenyiSupport";
import {
    LOCAL_PORT_POOL,
    isLocalServerUrl,
    serverUpdateHint,
    ServerRequestError,
    discoverLocalServerHealth,
    errorMessage,
    formatServerRequestError,
    normalizeServerAddress,
    readLocalPortDiscoveryFile,
    resolveUserHomeCandidates,
    showActionableErrorDialog,
    withServerTransport,
} from "./pdf2zhServerErrors";

type CompletedPaper = {
    job: string;
    state: string;
    name: string;
    model: string;
    attachmentService?: string;
    target: string;
};
type PDFOperation = {
    preferOmni?: boolean;
    fileName: string;
    item: Zotero.Item;
    config: ServerConfig;
    endpoint: string;
};

class TaskFailure extends Error {
    taskId: string;

    constructor(message: string, taskId: string) {
        super(message);
        this.taskId = taskId;
    }
}

class ReaderReport {
    opened = 0;
    failed = 0;

    summary() {
        return [
            this.opened
                ? getString("operation-reader-opened", {
                      args: { count: this.opened },
                  })
                : "",
            this.failed
                ? getString("operation-reader-failed", {
                      args: { count: this.failed },
                  })
                : "",
        ]
            .filter(Boolean)
            .join(" · ");
    }
}

export class PDF2zhHelperFactory {
    // 翻译请求本身不要重试，避免同一篇 PDF 被重复翻译。
    private static readonly MAX_RETRIES = 1;
    private static readonly RETRY_DELAY = 2000; // 2秒
    // 下载/补拉附件可以多试几次：文件往往已经在 translated 目录里了。
    private static readonly DOWNLOAD_MAX_RETRIES = 3;
    // Server may report completion before its file metadata is visible to the
    // polling endpoint. Allow a short grace period, never the full job timeout.
    private static readonly COMPLETED_FILE_GRACE_MS = 20_000;
    private static readonly MISSING_TASK_GRACE_MS = 20_000;
    private static readonly pendingOperations = new Set<string>();
    private static readonly tableFallbackNotices = new Set<string>();
    private static readonly verifiedPreserveConfigs = new WeakSet<object>();
    // server 提示「复用了磁盘上保存的 API Key」时只弹一次，避免批量翻译刷屏。
    private static readonly serverWarningsShown = new Set<string>();
    private static readonly referenceFallbackNotices = new Set<string>();

    // **** 由hooks.ts调用, main entries *****
    static async processWorker(
        endpoint: string, // 仅包含请求类型
        forceOmni = false,
        itemsOverride?: Zotero.Item[],
    ) {
        const pane = ztoolkit.getGlobal("ZoteroPane");
        const selectedItems = itemsOverride?.length
            ? itemsOverride
            : pane.getSelectedItems();
        if (selectedItems.length == 0) {
            ztoolkit.getGlobal("alert")(
                getString("operation-error-no-selection"),
            );
            return;
        }
        let config: ServerConfig;
        let resolveOriginalForFallback = false;
        let confirmPdfTranslation = false;
        try {
            if (
                !forceOmni &&
                getPref("engine") === "wenyi" &&
                endpoint !== "translate"
            ) {
                throw new Error(
                    getString("operation-error-wenyi-translate-only"),
                );
            }
            if (
                !forceOmni &&
                getPref("engine") === "omni_paper" &&
                endpoint !== "translate"
            ) {
                confirmPdfTranslation = endpoint !== "crop";
                config = this.buildPdf2zhNextFallbackConfig(false);
            } else {
                config = this.getServerConfig(forceOmni);
            }
            if (config.engine === "omni_paper") {
                if (endpoint !== "translate")
                    throw new Error(getString("omni-only"));
                if (!config.targetLang) {
                    let hasLocalPdf = false;
                    for (const candidate of selectedItems) {
                        if (
                            (candidate.isRegularItem?.() ||
                                candidate.isAttachment?.()) &&
                            (await this.findOriginalPDFAttachment(candidate))
                        ) {
                            hasLocalPdf = true;
                            break;
                        }
                    }
                    const win = Zotero.getMainWindow?.();
                    if (hasLocalPdf && typeof win?.confirm === "function") {
                        if (
                            !win.confirm(
                                `${getString("omni-target")}\n\n${getString("omni-fallback-pdf2zh")}`,
                            )
                        ) {
                            return;
                        }
                        config = this.buildPdf2zhNextFallbackConfig(true);
                        resolveOriginalForFallback = true;
                    } else {
                        throw new Error(getString("omni-target"));
                    }
                }
            }
            if (config.engine === "omni_paper") {
                loadLLMApisFromPrefs();
                if (!omniOutput(config).kinds.length)
                    throw new Error(
                        getString("operation-error-no-output-selected"),
                    );
                const preferred = [config.next_service];
                const service = omniService(
                    Array.from(addon.data.llmApis.map.values()),
                    String(getPref("omniService") || ""),
                    preferred,
                );
                if (!service) throw new Error(getString("omni-api"));
                config.omniService = service.service;
            } else if (endpoint === "translate") {
                const otherOutputs = [
                    config.mono,
                    config.dual,
                    config.mono_cut,
                    config.dual_cut,
                    config.crop_compare,
                ];
                const hasOtherOutput = otherOutputs.some((value) =>
                    this.isTrue(value),
                );
                if (!hasOtherOutput && !this.isTrue(config.compare)) {
                    throw new Error(
                        getString("operation-error-no-output-selected"),
                    );
                }
            }
        } catch (error) {
            ztoolkit.getGlobal("alert")(this.userFacingError(error));
            return;
        }
        const seenAttachments = new Set<number>();
        const tasks: PDFOperation[] = [];
        const fallbackTasks: PDFOperation[] = [];
        for (const item of selectedItems) {
            try {
                if (config.engine === "omni_paper") {
                    if (!item.isRegularItem() && !item.isAttachment())
                        throw new Error(getString("omni-only"));
                    const parent =
                        item.isAttachment() && item.parentItemID
                            ? Zotero.Items.get(item.parentItemID)
                            : item;
                    if (seenAttachments.has(parent.id)) continue;
                    const detected = await this.detectArxivCandidates(
                        parent,
                        item,
                    );
                    const localPdf =
                        detected.length === 0
                            ? await this.findOriginalPDFAttachment(item, parent)
                            : null;
                    const useBatchPdf = localPdf && selectedItems.length > 1;
                    const id = useBatchPdf
                        ? "PDF"
                        : detected.length === 1
                          ? detected[0]
                          : this.promptArxivSelection(
                                parent,
                                detected,
                                Boolean(localPdf),
                            );
                    if (id === "PDF" && localPdf) {
                        if (seenAttachments.has(localPdf.attachment.id))
                            continue;
                        seenAttachments.add(parent.id);
                        seenAttachments.add(localPdf.attachment.id);
                        (useBatchPdf ? fallbackTasks : tasks).push({
                            fileName: PathUtils.filename(localPdf.filepath),
                            item: localPdf.attachment,
                            config: this.buildPdf2zhNextFallbackConfig(true),
                            endpoint: "translate",
                        });
                        continue;
                    }
                    if (id) {
                        seenAttachments.add(parent.id);
                        tasks.push({
                            item: parent,
                            endpoint,
                            config: { ...config, omniArxiv: id },
                            fileName:
                                "arXiv-" +
                                id.replace("/", "-") +
                                "." +
                                config.targetLang +
                                (config.omniBilingual
                                    ? ".bilingual.pdf"
                                    : ".mono.pdf"),
                        });
                        continue;
                    }
                    continue;
                }
                const resolvedOrigin = resolveOriginalForFallback
                    ? await this.findOriginalPDFAttachment(item)
                    : null;
                const { attachment, filepath } =
                    resolvedOrigin ?? (await this.validatePDFAttachment(item));
                if (seenAttachments.has(attachment.id)) continue;
                seenAttachments.add(attachment.id);
                const fileName = PathUtils.filename(filepath);
                const inputType = this.getFileType(fileName);
                const operationError = this.getOperationValidationError(
                    endpoint,
                    inputType,
                );
                if (operationError) {
                    throw new Error(operationError);
                }
                if (confirmPdfTranslation && inputType === PDFType.ORIGIN) {
                    const win = Zotero.getMainWindow?.();
                    if (typeof win?.confirm !== "function")
                        throw new Error(getString("omni-only"));
                    if (!win.confirm(getString("omni-bilingual-fallback")))
                        return;
                    confirmPdfTranslation = false;
                }
                tasks.push({
                    fileName,
                    item: attachment,
                    preferOmni:
                        endpoint === "translate" &&
                        !forceOmni &&
                        !resolveOriginalForFallback &&
                        config.engine === "pdf2zh_next" &&
                        getPref("engine") === "pdf2zh_next" &&
                        getPref("preferOmniPaper") === true &&
                        inputType === PDFType.ORIGIN &&
                        !this.isTrue(config.ocr) &&
                        !Number(config.skipLastPages),
                    config: { ...config },
                    endpoint,
                });
            } catch (error) {
                ztoolkit.log("PDF selection failed:", error);
                ztoolkit.getGlobal("alert")(this.userFacingError(error));
            }
        }
        if (
            fallbackTasks.length &&
            Zotero.getMainWindow().confirm(
                [
                    getString("omni-no-arxiv"),
                    fallbackTasks.length + " PDF",
                    getString("omni-fallback-pdf2zh"),
                ].join("\n"),
            )
        )
            tasks.push(...fallbackTasks);
        // Reserve the whole selection before preflight. A second menu action
        // can overlap a batch while a later attachment is still queued.
        const reserved: string[] = [];
        const batch = tasks.filter(({ item, config: taskConfig }) => {
            const key = JSON.stringify([item.id, endpoint, taskConfig]);
            if (this.pendingOperations.has(key)) return false;
            reserved.push(key);
            this.pendingOperations.add(key);
            return true;
        });
        if (!batch.length) return;
        try {
            await this.runBatch(batch, batch[0].config.serverUrl);
        } finally {
            for (const key of reserved) this.pendingOperations.delete(key);
        }
    }

    private static notifyOlderServer(url: string, version: string) {
        const key = JSON.stringify(["server-update", url, version]);
        if (this.serverWarningsShown.has(key)) return;
        const hint = serverUpdateHint(url, version, pluginVersion);
        if (!hint) return;
        this.serverWarningsShown.add(key);
        try {
            const title = getString("components-short", {
                args: { plugin: pluginVersion, server: version },
            });
            new ztoolkit.ProgressWindow(title, {
                closeOtherProgressWindows: false,
                closeTime: 10000,
            })
                .createLine({ text: getString(hint), type: "default" })
                .show();
        } catch (error) {
            // A notification failure must never cancel a translation.
            ztoolkit.log("Server update notice unavailable", error);
        }
    }

    private static async runBatch(tasks: PDFOperation[], serverUrl: string) {
        // One check per server per batch, before reading/uploading PDF contents.
        // An offline Server produces one actionable message, not one per file.
        try {
            const checked = new Map<
                string,
                Awaited<ReturnType<typeof discoverLocalServerHealth>>
            >();
            // 主来源: 选择文件时已存入设置的术语内容(翻译时零磁盘读取)。
            // 路径 pref 只作旧版本升级兼容的兜底(老用户还没重新选择过)。
            // 注意: pref 读取可能是布尔 false, `?.toString()||""` 会把它变成
            // 字符串 "false"(truthy)——这里必须按类型过滤。
            const prefText = (key: string) => {
                const value = getPref(key);
                return typeof value === "string" ? value : "";
            };
            const glossaryStored = prefText("glossaryCsv");
            const glossaryPath = prefText("glossaryFile");
            let glossaryCsv: string | undefined;
            for (const task of tasks) {
                if (task.config.engine === "omni_paper") {
                    task.config.serverUrl = omniBase(await this.readOmniPair());
                    if (
                        !task.config.omniRetry &&
                        (glossaryStored || glossaryPath)
                    ) {
                        glossaryCsv ??=
                            glossaryStored ||
                            (glossaryPath
                                ? await readGlossaryFile(glossaryPath)
                                : "");
                        if (glossaryCsv) task.config.glossaryCsv = glossaryCsv;
                    }
                    continue;
                }
                const originalUrl = normalizeServerAddress(
                    task.config.serverUrl,
                );
                let health = checked.get(originalUrl);
                if (!health) {
                    health = await discoverLocalServerHealth(
                        originalUrl,
                        (url) =>
                            axios.get(url, {
                                timeout: 10_000,
                                validateStatus: () => true,
                            }),
                        {
                            probeGet: (url) =>
                                axios.get(url, {
                                    timeout: 1_500,
                                    validateStatus: () => true,
                                }),
                            readDiscoveryPort: readLocalPortDiscoveryFile,
                            portPool:
                                typeof (globalThis as any).Services !==
                                "undefined"
                                    ? LOCAL_PORT_POOL
                                    : [],
                        },
                    );
                    checked.set(originalUrl, health);
                    checked.set(health.serverUrl, health);
                    this.notifyOlderServer(health.serverUrl, health.version);
                    if (health.autoSynced) {
                        ztoolkit.log("Auto-synced local PDF2zh Server port");
                        setPref("new_serverip", health.serverUrl);
                    }
                }
                task.config.serverUrl = health.serverUrl;
                if (
                    task.preferOmni &&
                    (!health.omniPaper || !isLocalServerUrl(health.serverUrl))
                )
                    task.preferOmni = false;
                // Wenyi 引擎需要 server 明确声明支持(/health engines 字段):
                // 旧 server 收到 wenyi 任务只会给出晦涩报错, 这里前置拦截。
                if (task.config.engine === "wenyi" && !supportsWenyi(health)) {
                    throw new Error(getString("operation-error-wenyi-server"));
                }
                if (
                    task.config.engine === "pdf2zh_next" &&
                    task.config.tableMode === "preserve"
                ) {
                    if (supportsTableMode("preserve", health)) {
                        this.verifiedPreserveConfigs.add(task.config);
                    } else {
                        task.config.tableMode = "";
                    }
                }
                if (
                    (glossaryStored || glossaryPath) &&
                    task.config.next_service !== "hybrid-free" &&
                    task.config.engine === "pdf2zh_next" &&
                    (task.endpoint === "translate" ||
                        ((task.endpoint === "compare" ||
                            task.endpoint === "crop-compare") &&
                            this.getFileType(task.fileName) === PDFType.ORIGIN))
                ) {
                    if (!health.supportsGlossaryUpload) {
                        throw new Error(getString("glossary-error-server"));
                    }
                    glossaryCsv ??=
                        glossaryStored ||
                        (glossaryPath
                            ? await readGlossaryFile(glossaryPath)
                            : "");
                    task.config.glossaryCsv = glossaryCsv;
                }
            }
        } catch (error) {
            const message = this.userFacingError(error);
            ztoolkit.log("Server preflight failed:", message);
            const allOmni =
                tasks.length > 0 &&
                tasks.every((task) => task.config.engine === "omni_paper");
            const omniUrl = allOmni
                ? this.normalizeServerUrl(
                      tasks[0].config.serverUrl || serverUrl,
                  )
                : "";
            showActionableErrorDialog({
                text: getString,
                message,
                serverUrl,
                webUrl: omniUrl ? `${omniUrl}/paper` : undefined,
                openWebLabel: allOmni
                    ? getString("dialog-open-omni")
                    : undefined,
                fallbackAlert: (msg) => ztoolkit.getGlobal("alert")(msg),
                openUrl: (url) => Zotero.launchURL(url),
            });
            return;
        }

        const progress = JobProgressPopup.open(
            tasks.map((task) => task.fileName),
            tasks.map((task) => task.config.serverUrl),
            tasks.map((task) => task.config.engine),
        );
        const fileProcessor = FileProcessor.getInstance();
        try {
            const result = await fileProcessor.processBatch(tasks, (update) => {
                progress.updateFile(update);
            });
            progress.complete(
                result.succeeded,
                result.failed,
                result.cancelled,
            );
        } catch (error) {
            progress.complete(0, tasks.length);
            throw error;
        }
    }

    static operationActionLabel(endpoint: string): string {
        if (endpoint === "crop") {
            return getString("operation-action-crop");
        }
        if (endpoint === "compare") {
            return getString("operation-action-compare");
        }
        if (endpoint === "crop-compare") {
            return getString("operation-action-crop-compare");
        }
        return getString("operation-action-translate");
    }

    static userFacingError(error: unknown): string {
        return (
            formatServerRequestError(error, (key, args) =>
                getString(key, { args }),
            ) ?? errorMessage(error)
        );
    }

    // Older Servers report the current stage as text. Keep the original
    // protocol intact and only translate known stages for the Zotero popup.
    static localizedStage(detail: string): string {
        if (detail.includes("时间较长，"))
            return /^zh/i.test(Zotero.locale || "")
                ? detail
                : getString("stage-stalled");
        if (/^正在检查翻译接口/.test(detail)) return getString("stage-service");
        if (/^正在(准备排版环境|检查临时目录)/.test(detail))
            return getString("stage-temp");
        if (/^正在(检查版面|初始化版面|测试版面)/.test(detail))
            return /^zh/i.test(Zotero.locale || "")
                ? detail
                : getString("stage-model");
        if (/^正在启动翻译/.test(detail)) return getString("stage-start");
        if (/^translate\s+0\/\d+$/i.test(detail))
            return getString("stage-start");
        if (/^正在生成译文文件/.test(detail)) return getString("stage-output");
        const translating = detail.match(/^translate\s+(\d+)\/(\d+)$/i);
        if (translating)
            return getString("stage-translating", {
                args: { current: translating[1], total: translating[2] },
            });
        const queued = detail.match(/^排队等待中.*?([0-9]+) 个任务/);
        if (queued)
            return getString("stage-queue", { args: { count: queued[1] } });
        if (/^正在下载首次翻译/.test(detail))
            return getString("stage-download");
        if (/^正在检查首次翻译/.test(detail)) return getString("stage-check");
        if (/^首次运行.*安装/.test(detail)) return getString("stage-install");
        if (/^检测到.*自动修复/.test(detail)) return getString("stage-repair");
        if (/^(正在初始化|已结束排队|开始翻译|开始处理)/.test(detail))
            return getString("stage-start");
        if (/正在解析 PDF 版面/.test(detail)) return getString("stage-parse");
        if (/^正在自动提取全文术语/.test(detail))
            return getString("stage-glossary");
        if (/^正在转换双语页面布局/.test(detail))
            return getString("stage-layout");
        if (/^正在(生成裁剪双语|拼接|裁剪并拼接)/.test(detail))
            return getString("stage-compare");
        if (/^(正在裁剪|开始裁剪)/.test(detail)) return getString("stage-crop");
        if (
            /^(正在|已开始|排队中|处理中|翻译中)/.test(detail) &&
            !/^zh/i.test(Zotero.locale || "")
        ) {
            return getString("stage-running");
        }
        return detail;
    }

    static formatJobProgressText(update: JobProgressUpdate): string {
        const action = this.operationActionLabel(update.endpoint);
        let text = "";
        switch (update.phase) {
            case "submitting":
                text = getString("operation-progress-submitting", {
                    args: { fileName: update.fileName },
                });
                break;
            case "accepted":
                text = getString("operation-progress-accepted", {
                    args: { fileName: update.fileName, action },
                });
                break;
            case "running": {
                const parts: string[] = [];
                if (
                    typeof update.percent === "number" &&
                    Number.isFinite(update.percent) &&
                    update.percent > 0 &&
                    !update.detail?.startsWith("Hy-MT3 ·")
                ) {
                    parts.push(`${Math.round(update.percent)}%`);
                }
                if (update.detail) {
                    parts.push(this.localizedStage(update.detail));
                }
                text = getString("operation-progress-running", {
                    args: {
                        fileName: update.fileName,
                        action,
                        suffix: parts.length ? ` · ${parts.join(" · ")}` : "",
                    },
                });
                break;
            }
            case "importing":
                text = getString("operation-progress-importing", {
                    args: { fileName: update.fileName },
                });
                break;
            case "file-done":
                text = [
                    getString("operation-progress-file-done", {
                        args: { fileName: update.fileName },
                    }),
                    update.detail,
                ]
                    .filter(Boolean)
                    .join(" · ");
                break;
            case "file-cancelled":
                text =
                    update.detail ||
                    getString("operation-progress-file-cancelled", {
                        args: { fileName: update.fileName },
                    });
                break;
            case "file-failed":
                text = getString("operation-progress-file-failed", {
                    args: {
                        fileName: update.fileName,
                        message: this.shortProgressError(
                            update.error ||
                                getString("operation-error-unknown"),
                        ),
                    },
                });
                break;
        }
        return text;
    }

    static shortProgressError(message: string): string {
        const compact = message.split(/\r?\n/, 1)[0].trim();
        if (compact.length <= 80) {
            return compact;
        }
        return `${compact.slice(0, 77)}...`;
    }

    static jobProgressPercent(update: JobProgressUpdate): number {
        const fileFraction = (() => {
            if (update.phase === "submitting") {
                return 0;
            }
            if (update.phase === "accepted") {
                return 0;
            }
            if (update.phase === "running") {
                const raw =
                    typeof update.percent === "number" &&
                    Number.isFinite(update.percent)
                        ? Math.min(Math.max(update.percent, 0), 100)
                        : 0;
                return raw ? 0.12 + (raw / 100) * 0.73 : 0;
            }
            if (update.phase === "importing") {
                return 0.9;
            }
            return 1;
        })();
        return Math.round(
            ((update.current - 1 + fileFraction) / update.total) * 100,
        );
    }

    static getOperationValidationError(
        endpoint: string,
        inputType: string,
    ): string | null {
        const allowed: Record<string, string[]> = {
            translate: [PDFType.ORIGIN],
            crop: [
                PDFType.ORIGIN,
                PDFType.MONO,
                PDFType.BILINGUAL,
                PDFType.DUAL,
            ],
            compare: [PDFType.ORIGIN, PDFType.DUAL],
            "crop-compare": [PDFType.ORIGIN, PDFType.DUAL, PDFType.DUAL_CUT],
        };

        if (endpoint === "crop-compare" && inputType === PDFType.CROP_COMPARE) {
            return getString("operation-error-crop-compare-terminal");
        }
        if (endpoint === "compare" && inputType === PDFType.COMPARE) {
            return getString("operation-error-compare-terminal");
        }
        const accepted = allowed[endpoint];
        if (!accepted || accepted.includes(inputType)) {
            return null;
        }
        const key =
            endpoint === "translate"
                ? "operation-error-translate"
                : endpoint === "crop"
                  ? "operation-error-crop"
                  : endpoint === "compare"
                    ? "operation-error-compare"
                    : "operation-error-crop-compare";
        return getString(key);
    }

    private static safeItemField(record: Zotero.Item, key: string): string {
        try {
            return String(record.getField(key) || "");
        } catch {
            return "";
        }
    }

    private static buildPdf2zhNextFallbackConfig(
        ensureOutput = true,
    ): ServerConfig {
        const raw = this.getServerConfig(false);
        const prefTarget = getPref("targetLang");
        const preservedTargetLang =
            (typeof prefTarget === "string" ? prefTarget.trim() : "") ||
            raw.targetLang ||
            "";
        const baseCfg = translationConfig(
            {
                ...raw,
                engine: "pdf2zh_next",
                serverUrl:
                    getPref("new_serverip")?.toString() || raw.serverUrl || "",
                targetLang: preservedTargetLang,
            },
            getPref,
            () => getString("operation-error-no-output-selected"),
        );
        if (ensureOutput) {
            const hasAnyOutput = [
                baseCfg.mono,
                baseCfg.dual,
                baseCfg.mono_cut,
                baseCfg.dual_cut,
                baseCfg.crop_compare,
                baseCfg.compare,
            ].some((value) => this.isTrue(value));
            if (!hasAnyOutput) {
                baseCfg.mono = "true";
                baseCfg.noMono = "false";
            }
        }
        return baseCfg;
    }

    private static async findOriginalPDFAttachment(
        item: Zotero.Item,
        parentItem?: Zotero.Item,
    ): Promise<{ attachment: Zotero.Item; filepath: string } | null> {
        const direct = await this.validatePDFAttachment(item).catch(() => null);
        if (
            direct &&
            this.getFileType(PathUtils.filename(direct.filepath)) ===
                PDFType.ORIGIN
        ) {
            return direct;
        }
        const parent =
            parentItem ??
            (item.isAttachment?.() && item.parentItemID
                ? Zotero.Items.get(item.parentItemID)
                : item);
        if (parent && typeof parent.getAttachments === "function") {
            for (const attId of parent.getAttachments()) {
                const att = Zotero.Items.get(attId);
                if (!att) continue;
                const candidate = await this.validatePDFAttachment(att).catch(
                    () => null,
                );
                if (
                    candidate &&
                    this.getFileType(PathUtils.filename(candidate.filepath)) ===
                        PDFType.ORIGIN
                ) {
                    return candidate;
                }
            }
        }
        return null;
    }

    private static async detectArxivCandidates(
        parent: Zotero.Item,
        item: Zotero.Item,
    ): Promise<string[]> {
        const metadata = [
            "url",
            "DOI",
            "extra",
            "archiveLocation",
            "archiveID",
            "archive",
            "callNumber",
        ].map((key) => this.safeItemField(parent, key));
        const names = [this.safeItemField(parent, "title")];
        const files = item.isAttachment()
            ? [item]
            : parent.getAttachments().map((id) => Zotero.Items.get(id));
        for (const file of files) {
            if (!file || file.attachmentContentType !== "application/pdf")
                continue;
            names.push(
                this.safeItemField(file, "url"),
                this.safeItemField(file, "title"),
                file.attachmentFilename || "",
            );
        }
        let ids = arxivCandidates(metadata, names);
        // A PDF title-page arXiv stamp is a strong signal. Never search the paper's references.
        const worker = (Zotero as any).PDFWorker;
        if (!ids.length && worker?.getFullText) {
            const stamps: string[] = [];
            for (const file of files) {
                if (!file || file.attachmentContentType !== "application/pdf")
                    continue;
                try {
                    const page = await worker.getFullText(file.id, 1);
                    stamps.push(
                        ...(String(page?.text || "").match(
                            /^\s*arxiv:\s*[^\s]+/gim,
                        ) || []),
                    );
                } catch {
                    /* An unavailable attachment must not block manual input. */
                }
            }
            ids = arxivCandidates(stamps);
        }
        return ids;
    }

    private static promptArxivSelection(
        parent: Zotero.Item,
        ids: string[],
        hasLocalPdf = false,
    ): string | undefined {
        const title = this.safeItemField(parent, "title");
        const promptText =
            ids.length === 0
                ? [
                      title,
                      getString("omni-no-arxiv"),
                      getString(
                          hasLocalPdf ? "omni-no-arxiv-pdf-hint" : "omni-id",
                      ),
                  ]
                      .filter(Boolean)
                      .join("\n\n")
                : [title, getString("omni-id"), ...ids]
                      .filter(Boolean)
                      .join("\n");
        const input = Zotero.getMainWindow()?.prompt?.(
            promptText,
            hasLocalPdf ? "PDF" : "",
        );
        const trimmed = typeof input === "string" ? input.trim() : "";
        if (!trimmed) return;
        if (hasLocalPdf && trimmed.toUpperCase() === "PDF") return "PDF";
        const manual = arxivCandidates([trimmed]);
        if (manual.length !== 1) throw new Error(getString("omni-id"));
        return manual[0];
    }

    // 处理单个文件
    static async identifyArxiv(
        parent: Zotero.Item,
        item: Zotero.Item,
        options?: { hasLocalPdf?: boolean },
    ) {
        const ids = await this.detectArxivCandidates(parent, item);
        if (ids.length === 1) return ids[0];
        return this.promptArxivSelection(
            parent,
            ids,
            Boolean(options?.hasLocalPdf),
        );
    }

    private static readonly omniActive = new Set<string>();
    private static async readOmniPair(): Promise<OmniPair> {
        const homes = resolveUserHomeCandidates((_globalThis as any).omniHome);
        const pair = await findOmniPair(
            homes,
            async (home, file) =>
                (await IOUtils.readJSON(
                    PathUtils.join(home, ".zotero-pdf2zh", file),
                )) as OmniPair,
        );
        if (pair) return pair;
        throw await this.omniConnectionError();
    }

    private static async omniConnectionError(pairedUrl?: string) {
        const configured = String(
            getPref("new_serverip") || "http://127.0.0.1:8890",
        );
        const remote = !isLocalServerUrl(configured);
        // Discovery only. Never send the pairing token or a document to an unpaired endpoint.
        try {
            const health = await discoverLocalServerHealth(
                pairedUrl || (remote ? "http://127.0.0.1:8890" : configured),
                (url) =>
                    axios.get(url, {
                        timeout: 1500,
                        validateStatus: () => true,
                    }),
                {
                    readDiscoveryPort: readLocalPortDiscoveryFile,
                    portPool: LOCAL_PORT_POOL,
                },
            );
            if (health.omniPaperStatus === "local-only")
                return new Error(getString("omni-local-only"));
            if (health.omniPaper === undefined)
                return new Error(
                    getString("omni-update-server") +
                        " (" +
                        health.version +
                        ")",
                );
            if (!health.omniPaper)
                return new Error(getString("omni-unavailable"));
            return new Error(getString("omni-pair-failed"));
        } catch {
            return new Error(
                getString(remote ? "omni-local-only" : "omni-offline"),
            );
        }
    }

    private static async autoOmniTask(task: PDFOperation) {
        const { config, item } = task;
        const targetLang = omniTarget(config.targetLang || "");
        if (!targetLang || !config.next_service) return;
        try {
            loadLLMApisFromPrefs();
            // Never borrow a different provider or a saved paid key for a free service.
            const service = omniService(
                Array.from(addon.data.llmApis.map.values()),
                config.next_service,
                [],
            );
            if (!service) return;
            const parent = item.parentItemID
                ? Zotero.Items.get(item.parentItemID)
                : item;
            if (!parent) return;
            const ids = await this.detectArxivCandidates(parent, item);
            if (ids.length !== 1) return;
            const pair = await this.readOmniPair();
            const URLConstructor =
                typeof URL === "undefined" ? ztoolkit.getGlobal("URL") : URL;
            const url = new URLConstructor(config.serverUrl);
            if (
                url.protocol !== "http:" ||
                url.pathname !== "/" ||
                Number(url.port || 80) !== (pair.port ?? 8920)
            )
                return;
            const bilingual = getPref("omniBilingual") === true;
            const omniConfig: ServerConfig = {
                ...config,
                engine: "omni_paper",
                omniService: service.service,
                omniArxiv: ids[0],
                omniFont:
                    getPref("omniFont") === "sans"
                        ? "sans"
                        : getPref("omniFont") === "kai"
                          ? "kai"
                          : "serif",
                omniBilingual: bilingual,
                targetLang,
            };
            return {
                pair,
                item: parent,
                config: omniConfig,
                fileName:
                    "arXiv-" +
                    ids[0].replace("/", "-") +
                    "." +
                    targetLang +
                    (bilingual ? ".bilingual.pdf" : ".mono.pdf"),
            };
        } catch {
            ztoolkit.log("OmniPaper detection unavailable; using pdf2zh_next");
            return;
        }
    }

    private static watchTimer?: number;
    private static deliveryQueue = Promise.resolve();

    static stopOmniWatch() {
        if (this.watchTimer)
            Zotero.getMainWindow()?.clearTimeout(this.watchTimer);
        this.watchTimer = undefined;
    }

    static watchOmni() {
        this.stopOmniWatch();
        const check = async () => {
            if (!addon.data.alive) return;
            try {
                const keys: string[] =
                    (_globalThis as any).omniPendingKeys?.() || [];
                const pending = keys.filter(
                    (p) =>
                        !this.omniActive.has(p) &&
                        /^[a-f0-9]{40}$/.test(String(getPref(p))),
                );
                if (!pending.length) return;
                const pair = await this.readOmniPair();
                const jobs = await this.completedJobs(pair);
                for (const pref of pending) {
                    if (!addon.data.alive) return;
                    const [, library, key, ...encoded] = pref.split(".");
                    const job = jobs.find((j) => j.job === getPref(pref));
                    if (!job || this.omniActive.has(pref)) continue;
                    const item = await Zotero.Items.getByLibraryAndKeyAsync(
                        Number(library),
                        key,
                    );
                    if (
                        !item ||
                        item.deleted ||
                        !item.isRegularItem() ||
                        !encoded.length
                    )
                        continue;
                    const id = job.name.replace(/^tex-arxiv-/, "");
                    const spec = decodeURIComponent(encoded.join("."));
                    if (
                        !spec
                            .replace("/", "-")
                            .startsWith(id + "-" + job.target + "-")
                    )
                        continue;
                    if (this.omniActive.has(pref) || getPref(pref) !== job.job)
                        continue;
                    this.omniActive.add(pref);
                    try {
                        await this.retrieveOmni(item, pair, job, false);
                        if (getPref(pref) === job.job) clearPref(pref);
                    } catch (e) {
                        ztoolkit.log(
                            "OmniPaper delivery pending",
                            errorMessage(e),
                        );
                    } finally {
                        this.omniActive.delete(pref);
                    }
                }
            } catch {
                /* The paired server may not have started yet. */
            } finally {
                if (addon.data.alive)
                    this.watchTimer = Zotero.getMainWindow().setTimeout(
                        check,
                        30000,
                    );
            }
        };
        this.watchTimer = Zotero.getMainWindow().setTimeout(check, 3000);
    }

    private static async pairedRequest(
        pair: OmniPair,
        action: "session" | "history" | "delivery",
        body?: object,
    ) {
        const host = Zotero.getMainWindow() as unknown as typeof globalThis;
        const controller = new host.AbortController();
        const timeout = host.setTimeout(() => controller.abort(), 5000);
        try {
            const response = await host.fetch(
                omniBase(pair) + "/api/omni-paper/" + action,
                {
                    method: body ? "POST" : "GET",
                    redirect: "error",
                    credentials: "omit",
                    cache: "no-store",
                    headers: {
                        "X-Omni-Client": "zotero-pdf2zh",
                        "X-Omni-Session": pair.token,
                        "Content-Type": "application/json",
                    },
                    body: body ? JSON.stringify(body) : undefined,
                    signal: controller.signal,
                },
            );
            if (!response.ok) throw new Error(getString("omni-offline"));
            return (await response.json()) as unknown as {
                proof?: string;
                jobs: CompletedPaper[];
            };
        } finally {
            host.clearTimeout(timeout);
        }
    }
    private static async completedJobs(
        pair: OmniPair,
    ): Promise<CompletedPaper[]> {
        if ((await this.pairedRequest(pair, "session")).proof !== pair.proof)
            throw new Error(getString("omni-offline"));
        const { jobs } = await this.pairedRequest(pair, "history", {});
        return jobs.filter(
            (j: CompletedPaper) =>
                j.state === "complete" &&
                /^[a-f0-9]{40}$/.test(j.job) &&
                j.name.startsWith("tex-arxiv-"),
        );
    }
    static async reimportOmni() {
        try {
            const pane = ztoolkit.getGlobal("ZoteroPane");
            const selected = pane.getSelectedItems();
            const parent =
                selected.length === 1 && this.getParentItemID(selected[0]);
            if (!parent)
                throw new Error(getString("operation-error-no-selection"));
            const item = Zotero.Items.get(parent);
            const ids = (
                await this.detectArxivCandidates(item, selected[0])
            ).map((id) => "tex-arxiv-" + id.replace("/", "-"));
            const pair = await this.readOmniPair();
            const last = getPref("omniLast." + item.libraryID + "." + item.key);
            const jobs = (await this.completedJobs(pair)).filter((j) =>
                ids.length ? ids.includes(j.name) : j.job === last,
            );
            if (!jobs.length) throw new Error(getString("omni-no-result"));
            const n =
                jobs.length === 1
                    ? 1
                    : Number(
                          Zotero.getMainWindow().prompt(
                              getString("omni-pick-result") +
                                  "\n" +
                                  jobs
                                      .map((j, i) =>
                                          [
                                              i + 1,
                                              j.name,
                                              j.target,
                                              j.model,
                                              j.job.slice(0, 8),
                                          ].join(" · "),
                                      )
                                      .join("\n"),
                              "1",
                          ),
                      );
            if (!jobs[n - 1]) return;
            const id = await this.retrieveOmni(item, pair, jobs[n - 1], true);
            await pane.selectItem(id);
        } catch (e) {
            ztoolkit.getGlobal("alert")(errorMessage(e));
        }
    }
    private static async retrieveOmni(
        item: Zotero.Item,
        pair: OmniPair,
        row: CompletedPaper,
        manual: boolean,
    ) {
        const id = row.name.slice("tex-arxiv-".length);
        const outputs = await translateArxiv({
            host: Zotero.getMainWindow() as unknown as typeof globalThis,
            previous: row.job,
            downloadOnly: true,
            pair,
            api: undefined,
            arxiv: id,
            target: row.target,
            ignoreCache: false,
            text: getString,
            choose: () => undefined,
            progress: () => {},
        });
        if (!outputs) throw new Error(getString("omni-no-result"));
        return this.deliverOmni(
            item,
            pair,
            row.job,
            outputs,
            "arXiv-" + id + "." + row.target + ".mono.pdf",
            row.attachmentService || row.model,
            new ReaderReport(),
            manual ? "manual" : "background",
        );
    }

    private static async deliverOmni(
        item: Zotero.Item,
        pair: OmniPair,
        job: string,
        outputs: NonNullable<Awaited<ReturnType<typeof translateArxiv>>>,
        fileName: string,
        service: string,
        reader: ReaderReport,
        mode: "normal" | "manual" | "background",
    ) {
        const previous = this.deliveryQueue;
        let release!: () => void;
        this.deliveryQueue = new Promise<void>((resolve) => {
            release = resolve;
        });
        await previous;
        try {
            if (!addon.data.alive || item.deleted)
                throw new Error(getString("omni-interrupted"));
            const attachKeys = new Set<string>();
            const ids: number[] = [];
            for (const { bytes } of outputs) validatePDFBytes(bytes, fileName);
            const existing = item
                .getAttachments()
                .map((id) => Zotero.Items.get(id))
                .filter(
                    (a) =>
                        !a.deleted &&
                        a.attachmentContentType === "application/pdf",
                );
            const hashes = new Map<number, string>();
            for (const { type, suffix, bytes } of outputs) {
                const filePath = await this.writeTempPdf(bytes);
                try {
                    const name = fileName.replace(
                        /\.(?:mono|bilingual)\.pdf$/i,
                        "." + suffix + ".pdf",
                    );
                    const digest =
                        await Zotero.Utilities.Internal.md5Async(filePath);
                    let match: Zotero.Item | undefined;
                    for (const a of existing) {
                        if (ids.includes(a.id)) continue;
                        if (!hashes.has(a.id))
                            hashes.set(a.id, await a.attachmentHash);
                        if (digest && hashes.get(a.id) === digest) {
                            match = a;
                            break;
                        }
                    }
                    if (match) {
                        // Only an explicit reimport may repair an exact legacy title.
                        if (
                            mode === "manual" &&
                            this.getPDFOptions(type).rename
                        ) {
                            const title = this.attachmentTitle(
                                item,
                                service,
                                type,
                            );
                            if (
                                match.getField("title") ===
                                "OmniPaper · " + title
                            ) {
                                match.setField("title", title);
                                await match.saveTx();
                            }
                        }
                        ids.push(match.id);
                        continue;
                    }
                    const options = this.getPDFOptions(type);
                    if (mode !== "normal") options.openAfterProcess = false;
                    const attached = await this.addAttachment({
                        item,
                        fileName: name,
                        filePath,
                        service,
                        type,
                        options,
                        reader,
                        attachKeys,
                        onImported: (id) => ids.push(id),
                    });
                    if (!attached)
                        throw new Error(
                            getString("operation-error-import-no-item"),
                        );
                } finally {
                    await IOUtils.remove(filePath).catch(() => {});
                }
            }
            if (ids.length !== outputs.length)
                throw new Error(getString("operation-error-import-no-item"));
            setPref("omniLast." + item.libraryID + "." + item.key, job);
            const key = Zotero.Items.get(ids[0]).key;
            const attachment =
                item.libraryID === Zotero.Libraries.userLibraryID
                    ? key
                    : "groups/" +
                      Zotero.Groups.getGroupIDFromLibraryID(item.libraryID) +
                      "/items/" +
                      key;
            await this.pairedRequest(pair, "delivery", {
                job,
                attachment,
            }).catch(() => ztoolkit.log("OmniPaper: receipt unavailable"));
            return ids[0];
        } finally {
            release();
        }
    }

    private static localLimits() {
        const qps = Number(getPref("hymtQps"));
        const workers = Number(getPref("hymtPoolSize"));
        return {
            qps: String(Number.isSafeInteger(qps) && qps > 0 ? qps : 10),
            poolSize: String(
                Number.isSafeInteger(workers) && workers >= 0 ? workers : 1,
            ),
        };
    }
    private static hybridPool() {
        const local = getPref("poolEnableLocal") === true;
        const flash = getPref("poolEnableFlash") === true;
        if (!local && !flash) return;
        const pool: {
            hymt?: boolean;
            glmFlash?: boolean;
            apiKey?: string;
        } = {};
        if (local) Object.assign(pool, { hymt: true }, this.localLimits());
        if (flash) {
            const glm = this.getActiveLLMApiConfig("zhipu");
            if (!glm?.apiKey?.trim() || glm.apiType === "openai-compatible") {
                throw new Error(getString("pool-key-required"));
            }
            pool.glmFlash = true;
            pool.apiKey = glm.apiKey.trim();
        }

        return pool;
    }

    private static async runOmni(
        item: Zotero.Item,
        config: ServerConfig,
        fileName: string,
        report: (
            update: Omit<
                JobProgressUpdate,
                "fileName" | "endpoint" | "current" | "total"
            >,
        ) => void,
        autoPair?: OmniPair,
        original?: PDFOperation,
    ) {
        report({ phase: "running", detail: getString("omni-loading") });
        const pair = autoPair ?? (await this.readOmniPair());
        config.serverUrl = omniBase(pair);
        const service = config.omniService!;
        loadLLMApisFromPrefs();
        const api = omniApi(
            omniService(
                Array.from(addon.data.llmApis.map.values()),
                service,
                [],
            ),
        );
        if (!api && !config.omniRetry?.compileOnly)
            throw new Error(getString("omni-api"));
        const pref =
            config.omniRetry?.pref ??
            "omniPending." +
                item.libraryID +
                "." +
                item.key +
                "." +
                encodeURIComponent(
                    config.omniArxiv! +
                        "-" +
                        config.targetLang +
                        "-" +
                        service +
                        "-" +
                        api!.model +
                        ((config.sourceLang || "en") === "en"
                            ? ""
                            : "-" + config.sourceLang),
                );
        if (this.omniActive.has(pref)) throw new Error(getString("omni-busy"));
        this.omniActive.add(pref);
        let currentJob = "";
        try {
            let saved = "";
            let omniAction: JobProgressUpdate["omniAction"];
            const isLocalHy =
                (api as { provider?: string } | undefined)?.provider ===
                "hymt-local";
            const numberPref = (
                key: string,
                fallback: number,
                min: number,
                max: number,
            ) => {
                const value = getPref(key);
                const n = typeof value === "number" ? value : fallback;
                if (!Number.isSafeInteger(n) || n < min || n > max)
                    throw new Error(getString("omni-settings"));
                return n;
            };
            const rates = isLocalHy ? this.localLimits() : config;
            const qps = Number(rates.qps) || 10;
            const pool = Number(rates.poolSize) || qps;
            if (
                !config.omniRetry?.compileOnly &&
                ![qps, pool].every(
                    (n) => Number.isSafeInteger(n) && n >= 1 && n <= 20,
                )
            )
                throw new Error(
                    getString("omni-settings") + " (QPS / Workers 1–20)",
                );

            const outputs = await translateArxiv({
                automatic: !!autoPair,
                diagnose: () => this.omniConnectionError(config.serverUrl),
                pdfOutput: omniOutput(config),
                limits: {
                    timeoutSec: numberPref("omniTimeout", 600, 30, 1800),
                    retries: numberPref("omniRetries", 2, 0, 6),
                    rpm: numberPref("omniRpm", 0, 0, 1000000),
                    tpm: numberPref("omniTpm", 0, 0, 1000000000),
                    stream: !api?.provider && getPref("omniStream") === true,
                },
                font: config.omniFont,
                bilingual: config.omniBilingual,
                host: Zotero.getMainWindow() as unknown as typeof globalThis,
                pair,
                api,
                glossaryCsv: config.glossaryCsv || undefined,
                qps,
                concurrency: pool,
                source: config.sourceLang || "en",
                skipReferences: this.isTrue(config.skipReferences),
                translateTableText: this.isTrue(config.translateTableText),
                hybridPool:
                    service === "hybrid-free" && !config.omniRetry?.compileOnly
                        ? this.hybridPool()
                        : undefined,
                identify: (id) => {
                    currentJob = id;
                    report({ phase: "running", omniJob: id });
                },
                previous: String(getPref(pref) || ""),
                retry: config.omniRetry,
                offer: !JobProgressPopup.shouldShow()
                    ? undefined
                    : (retry, setup, claim) => {
                          omniAction = {
                              label: setup
                                  ? retry.compileOnly
                                      ? "omni-install-compile"
                                      : "omni-install"
                                  : retry.compileOnly
                                    ? "omni-recompile"
                                    : "omni-resume",
                              fallback:
                                  claim && original
                                      ? async () => {
                                            loadLLMApisFromPrefs();
                                            const active = omniApi(
                                                omniService(
                                                    Array.from(
                                                        addon.data.llmApis.map.values(),
                                                    ),
                                                    original.config
                                                        .next_service || "",
                                                    [],
                                                ),
                                            );
                                            const source =
                                                await this.validatePDFAttachment(
                                                    original.item,
                                                );
                                            if (
                                                source.attachment.id !==
                                                    original.item.id ||
                                                (source.attachment
                                                    .parentItemID &&
                                                    source.attachment
                                                        .parentItemID !==
                                                        item.id) ||
                                                PathUtils.filename(
                                                    source.filepath,
                                                ) !== original.fileName ||
                                                original.config.engine !==
                                                    "pdf2zh_next" ||
                                                original.endpoint !==
                                                    "translate" ||
                                                !active ||
                                                active.model !== api?.model ||
                                                active.apiUrl !== api?.apiUrl ||
                                                active.apiKey !== api?.apiKey ||
                                                getPref(pref) !== retry.job
                                            )
                                                throw new Error(
                                                    getString(
                                                        "omni-interrupted",
                                                    ),
                                                );
                                            await claim();
                                            await this.runBatch(
                                                [
                                                    {
                                                        ...original,
                                                        preferOmni: false,
                                                    },
                                                ],
                                                original.config.serverUrl,
                                            );
                                        }
                                      : undefined,
                              run: async (notice) => {
                                  if (setup) {
                                      const outcome = await setup(notice);
                                      setup = undefined;
                                      if (!retry.compileOnly) {
                                          notice(outcome);
                                          return "omni-resume";
                                      }
                                  }
                                  notice(
                                      getString(
                                          retry.compileOnly
                                              ? "omni-typeset"
                                              : "omni-checking",
                                      ),
                                  );
                                  const latestBilingual =
                                      getPref("omniBilingual") === true;
                                  const rawOmniFont = getPref("omniFont");
                                  const latestFont =
                                      rawOmniFont === "sans"
                                          ? "sans"
                                          : rawOmniFont === "kai"
                                            ? "kai"
                                            : "serif";
                                  const retryFileName = fileName.replace(
                                      /\.(?:mono|bilingual)\.pdf$/i,
                                      latestBilingual
                                          ? ".bilingual.pdf"
                                          : ".mono.pdf",
                                  );
                                  await this.runBatch(
                                      [
                                          {
                                              item,
                                              fileName: retryFileName,
                                              endpoint: "translate",
                                              config: {
                                                  ...config,
                                                  omniFont: latestFont,
                                                  omniBilingual:
                                                      latestBilingual,
                                                  omniRetry: { ...retry, pref },
                                              },
                                          },
                                      ],
                                      config.serverUrl,
                                  );
                              },
                          };
                      },
                remember: (id) => (id ? setPref(pref, id) : clearPref(pref)),
                makeId: () =>
                    Array.from(
                        Zotero.getMainWindow().crypto.getRandomValues(
                            new Uint8Array(20),
                        ) as Uint8Array,
                        (v) => v.toString(16).padStart(2, "0"),
                    ).join(""),
                saved: (message) => {
                    saved = message;
                },
                confirm: (message) => Zotero.getMainWindow().confirm(message),
                arxiv: config.omniArxiv!,
                target: config.targetLang,
                ignoreCache: this.isTrue(config.ignoreCache),
                text: getString,
                progress: (done, total, detail, omniControls) =>
                    report({
                        omniControls,
                        phase: "running",
                        percent: (100 * done) / total,
                        detail:
                            detail ||
                            (done >= total
                                ? getString("omni-typeset")
                                : "OmniPaper · " + done + "/" + total),
                    }),
                choose: (roots) => {
                    const answer = Zotero.getMainWindow().prompt(
                        getString("omni-root") +
                            "\n" +
                            roots.map((r, i) => i + 1 + ". " + r).join("\n"),
                        "1",
                    );
                    if (!answer) return;
                    const trimmed = answer.trim();
                    const root =
                        roots.find((r) => r === trimmed) ||
                        roots[Number(trimmed) - 1];
                    if (!root) throw new Error(getString("omni-root"));
                    return root;
                },
            });
            if (!outputs) {
                report({ phase: "file-cancelled", detail: saved, omniAction });
                return "cancelled" as const;
            }
            report({ phase: "importing" });
            const reader = new ReaderReport();
            await this.deliverOmni(
                item,
                pair,
                currentJob,
                outputs,
                fileName,
                service,
                reader,
                "normal",
            );
            clearPref(pref);
            report({
                phase: "file-done",
                detail: [getString("omni-imported"), reader.summary()]
                    .filter(Boolean)
                    .join(" · "),
            });
        } catch (error) {
            const job = (error as { omniJob?: string })?.omniJob || currentJob;
            if (job && /^[a-f0-9]{40}$/.test(job))
                throw new TaskFailure(errorMessage(error), job);
            throw error;
        } finally {
            this.omniActive.delete(pref);
        }
    }

    static async processSingleFile(
        params: PDFOperation,
        onProgress?: (
            update: Omit<JobProgressUpdate, "current" | "total">,
        ) => void,
        options?: { suppressAlert?: boolean },
    ): Promise<"cancelled" | void> {
        const { item, endpoint } = params;
        let { fileName, config } = params;
        ztoolkit.log("Processing PDF:", endpoint, config.engine);
        try {
            const auto = params.preferOmni
                ? await this.autoOmniTask(params)
                : undefined;
            if (auto) {
                config = auto.config;
                fileName = auto.fileName;
            }
            if (config.engine === "omni_paper") {
                try {
                    return await this.runOmni(
                        auto?.item ?? item,
                        config,
                        fileName,
                        (update) =>
                            onProgress?.({
                                ...update,
                                fileName,
                                endpoint,
                                engine: "omni_paper",
                            }),
                        auto?.pair,
                        auto ? params : undefined,
                    );
                } catch (omniErr) {
                    if (auto && omniErr instanceof OmniSourceUnavailable) {
                        ztoolkit.log(
                            "OmniPaper source unavailable; using pdf2zh_next",
                            omniErr.message,
                        );
                        return this.processSingleFile(
                            { ...params, preferOmni: false },
                            onProgress,
                            options,
                        );
                    }
                    const msg = errorMessage(omniErr);
                    const isPdfFallbackCandidate =
                        msg === getString("omni-pdf-only") ||
                        msg === getString("omni-plain-tex");
                    const found = isPdfFallbackCandidate
                        ? await this.findOriginalPDFAttachment(item, item)
                        : null;
                    if (found && onProgress && JobProgressPopup.shouldShow()) {
                        onProgress({
                            phase: "file-cancelled",
                            fileName,
                            endpoint,
                            detail: msg,
                            omniAction: {
                                label: "omni-use-pdf",
                                run: async () => {
                                    const cfg =
                                        this.buildPdf2zhNextFallbackConfig(
                                            true,
                                        );
                                    await this.runBatch(
                                        [
                                            {
                                                fileName: PathUtils.filename(
                                                    found.filepath,
                                                ),
                                                item: found.attachment,
                                                config: cfg,
                                                endpoint: "translate",
                                            },
                                        ],
                                        cfg.serverUrl,
                                    );
                                },
                            },
                        });
                        return "cancelled";
                    }
                    throw omniErr;
                }
            }
            if (config.engine === "wenyi" && endpoint !== "translate") {
                throw new Error(
                    getString("operation-error-wenyi-translate-only"),
                );
            }
            const fileData = await this.prepareFileData(item);
            onProgress?.({
                phase: "submitting",
                fileName,
                endpoint,
                engine: config.engine,
            });
            const response = await this.sendRequest(
                fileData,
                config,
                endpoint,
                onProgress,
            );
            if (response.status === "cancelled") {
                onProgress?.({ phase: "file-cancelled", fileName, endpoint });
                return "cancelled";
            }
            onProgress?.({ phase: "importing", fileName, endpoint });
            let preservedService = "";
            if (
                endpoint !== "translate" &&
                this.getFileType(fileName) !== PDFType.ORIGIN
            ) {
                const parentItemID = this.getParentItemID(item);
                const parentItem =
                    item.isAttachment() && parentItemID
                        ? Zotero.Items.get(parentItemID)
                        : null;
                const excludeNames = parentItem
                    ? [
                          String(parentItem.getField("title") || ""),
                          String(parentItem.getField("shortTitle") || ""),
                      ]
                    : [];
                preservedService = extractServiceFromAttachmentTitle(
                    String(item.getField("title") || ""),
                    excludeNames,
                );
            }
            const detail = await this.handleResponse(
                response,
                item,
                config,
                preservedService,
            );
            onProgress?.({
                phase: "file-done",
                detail,
                fileName,
                endpoint,
                effects: response.effects as JobProgressUpdate["effects"],
            });
        } catch (error) {
            ztoolkit.log("PDF operation failed:", endpoint, config.engine);
            const message = this.userFacingError(error);
            const summary = errorDialogSummary(message, getString);
            onProgress?.({
                phase: "file-failed",
                fileName,
                endpoint,
                error: summary,
            });
            if (!options?.suppressAlert) {
                // alert 是模态框: 多篇批量时由进度窗行内标红汇总, 单篇时弹出带操作按钮的清晰提示。
                const alertMessage =
                    summary.length > 500
                        ? `${summary.slice(0, 500).trimEnd()}…\n\n${getString("operation-error-detail-truncated")}`
                        : summary;
                const omniJob =
                    error instanceof TaskFailure
                        ? error.taskId
                        : (error as { omniJob?: string })?.omniJob || "";
                const omniBaseUrl =
                    config.engine === "omni_paper"
                        ? this.normalizeServerUrl(config.serverUrl)
                        : "";
                showActionableErrorDialog({
                    text: getString,
                    message: getString("operation-error-single-file", {
                        args: { fileName, message: alertMessage },
                    }),
                    serverUrl: config.serverUrl,
                    webUrl: omniBaseUrl
                        ? `${omniBaseUrl}/paper${/^[a-f0-9]{40}$/.test(omniJob) ? `#${omniJob}` : ""}`
                        : undefined,
                    openWebLabel:
                        config.engine === "omni_paper"
                            ? getString("dialog-open-omni")
                            : undefined,
                    copyText: await this.taskCopyText(
                        config.serverUrl,
                        error,
                        fileName,
                        message,
                    ),
                    fallbackAlert: (msg) => ztoolkit.getGlobal("alert")(msg),
                    openUrl: (url) => Zotero.launchURL(url),
                });
            }
            // FileProcessor owns batch success/failure accounting. Propagate the
            // error after showing the per-file message so a failed task is not
            // counted as success.
            throw error;
        }
    }

    // 准备文件数据
    static async prepareFileData(
        item: Zotero.Item,
    ): Promise<{ fileName: string; base64: string }> {
        const { filepath } = await this.validatePDFAttachment(item);
        const fileName = PathUtils.filename(filepath);
        let base64: string;
        try {
            base64 = await this.readPDFAsBase64(filepath);
        } catch (error) {
            ztoolkit.log("Failed to read the source PDF:", error);
            throw new Error(
                getString("operation-error-source-read", {
                    args: { detail: errorMessage(error) },
                }),
            );
        }
        return { fileName, base64 }; // 返回PDF数据用于传输, 返回fileName
    }

    static async sendRequest(
        fileData: { fileName: string; base64: string },
        config: ServerConfig,
        endpoint: string,
        onProgress?: (
            update: Omit<JobProgressUpdate, "current" | "total">,
        ) => void,
    ) {
        return this.retryOperation(async () => {
            const requestBody: any = {
                fileName: fileData.fileName,
                fileContent: fileData.base64,
                ...config, // 发送config数据
                // 新协议：Server 立刻返回 accepted + taskId，插件再轮询。
                // 没带这个标记的旧插件（含 DCC 4.0.3）会走 Server 同步返回 fileList。
                asyncJob: true,
            };
            delete requestBody.hybridPool;
            const localHy =
                config.engine === "pdf2zh_next" &&
                config.next_service === "hymt-local";
            let llmApiConfig = localHy
                ? null
                : this.getActiveLLMApiConfig(
                      config.engine === "wenyi"
                          ? "deepseek"
                          : config.engine === "pdf2zh"
                            ? config.service
                            : config.next_service,
                  );
            if (
                llmApiConfig &&
                llmApiConfig.apiType !== "openai-compatible" &&
                ["silicon", "siliconflow"].includes(llmApiConfig.service)
            ) {
                // Older profiles have no thinking settings. Fill them on the
                // request only, so users need not reopen or resave their keys.
                const extra = { ...llmApiConfig.extraData };
                if (config.engine === "pdf2zh_next") {
                    const defaults = {
                        siliconflow_enable_thinking: "false",
                        siliconflow_send_enable_thinking_param: "true",
                    };
                    for (const [key, value] of Object.entries(defaults)) {
                        if (!String(extra[key] ?? "").trim()) {
                            extra[key] = value;
                        }
                    }
                } else {
                    // The 1.x adapter uses SILICON_* environment variables.
                    delete extra.siliconflow_enable_thinking;
                    delete extra.siliconflow_send_enable_thinking_param;
                }
                llmApiConfig = { ...llmApiConfig, extraData: extra };
            }
            if (config.engine === "wenyi") {
                if (
                    llmApiConfig?.service !== "deepseek" ||
                    typeof llmApiConfig.apiKey !== "string" ||
                    !llmApiConfig.apiKey.trim()
                ) {
                    throw new Error(
                        getString("operation-error-wenyi-key-required"),
                    );
                }
                // Reuse only authentication and the two shared thinking controls.
                requestBody.wenyi = {
                    ...config.wenyi,
                    model: wenyiModelOptions(llmApiConfig.extraData),
                };
                llmApiConfig = {
                    service: "deepseek",
                    apiKey: llmApiConfig.apiKey.trim(),
                };
            }
            const preserveVerified =
                config.tableMode === "preserve" &&
                this.verifiedPreserveConfigs.has(config);
            const wantsTableMode =
                config.engine === "pdf2zh_next" &&
                Boolean(config.tableMode) &&
                !preserveVerified;
            const wantsReferenceSkip =
                config.engine === "pdf2zh_next" &&
                config.skipReferences === "true";
            const wantsFlashPatch =
                config.engine === "pdf2zh_next" &&
                needsDeepSeekFlashPatch(llmApiConfig);
            const wantsCustomService =
                llmApiConfig?.apiType === "openai-compatible";
            if (
                llmApiConfig &&
                (wantsCustomService ||
                    ["openailiked", "openaicompatible"].includes(
                        llmApiConfig.service,
                    )) &&
                /^(?:null|none)?$/i.test(
                    String(llmApiConfig.model ?? "").trim(),
                )
            ) {
                throw new Error(
                    getString("engine-API_MODEL_REQUIRED-title") +
                        "\n\n" +
                        getString("engine-API_MODEL_REQUIRED-hint"),
                );
            }
            const provider = String(config.next_service || "");
            const wantsProvider =
                config.engine === "pdf2zh_next" &&
                !wantsCustomService &&
                [
                    "hymt-local",
                    "hybrid-free",
                    "index-translate",
                    "opencode-go",
                ].includes(provider);
            if (
                wantsProvider &&
                provider === "opencode-go" &&
                (!llmApiConfig?.apiKey?.trim() || !llmApiConfig?.model?.trim())
            ) {
                throw new Error(getString("go-config-required"));
            }
            // Resolve on every submission, even before the settings pane is opened.
            const legacyBing = config.engine === "pdf2zh";
            const wantsBingEdge =
                !wantsCustomService &&
                (legacyBing || config.engine === "pdf2zh_next") &&
                ["bing", "bing-edge"].includes(
                    legacyBing
                        ? config.service
                        : config.next_service || config.service,
                );
            if (
                wantsProvider ||
                wantsBingEdge ||
                wantsTableMode ||
                wantsReferenceSkip ||
                wantsFlashPatch ||
                wantsCustomService
            ) {
                const serverUrl = this.normalizeServerUrl(config.serverUrl);
                const health = await withServerTransport(
                    serverUrl,
                    "check",
                    () =>
                        axios.get(`${serverUrl}/health`, {
                            timeout: 10_000,
                            validateStatus: () => true,
                            headers: { "Cache-Control": "no-cache" },
                        }),
                );
                if (health.status < 200 || health.status >= 300) {
                    throw new ServerRequestError(
                        "http",
                        serverUrl,
                        "check",
                        `HTTP ${health.status}`,
                        health.status,
                    );
                }
                const capabilities = health.data;
                if (capabilities?.status !== "ok") {
                    throw new ServerRequestError(
                        "unexpected-response",
                        serverUrl,
                        "check",
                        "Unexpected health response",
                    );
                }
                if (
                    wantsProvider &&
                    !capabilities.chatProviders?.includes(provider)
                ) {
                    const upgrade = serverUpdateHint(
                        serverUrl,
                        capabilities.version,
                        pluginVersion,
                    );
                    const reason = getString(
                        localHy
                            ? "hymt-required"
                            : "chat-provider-server-required",
                    );
                    throw new Error(
                        upgrade ? reason + "\n" + getString(upgrade) : reason,
                    );
                }
                if (wantsProvider && provider === "hybrid-free") {
                    const pool = this.hybridPool();
                    if (pool) {
                        if (
                            !isLocalServerUrl(serverUrl) ||
                            (pool.hymt &&
                                !capabilities.hybridPool?.includes("hymt")) ||
                            (pool.glmFlash &&
                                !capabilities.hybridPool?.includes("glmFlash"))
                        )
                            throw new Error(getString("pool-server-required"));
                        requestBody.hybridPool = pool;
                    }
                }
                if (wantsBingEdge) {
                    const supported = legacyBing
                        ? capabilities.bingEdgeLegacy
                        : capabilities.bingEdge;
                    if (supported !== true) {
                        throw new Error(getString("bing-edge-server-required"));
                    }
                    // Existing 4.3.x Servers only enable the hook for this wire ID.
                    if (legacyBing) requestBody.service = "bing";
                    else requestBody.next_service = "bing-edge";
                }
                if (
                    wantsCustomService &&
                    capabilities?.customServices !== true
                ) {
                    throw new Error(
                        getString("custom-service-server-required"),
                    );
                }
                if (
                    wantsFlashPatch &&
                    !supportsDeepSeekFlashPatch(capabilities)
                ) {
                    throw new Error(getString("operation-error-flash-server"));
                }
                if (wantsTableMode && config.tableMode) {
                    if (supportsTableMode(config.tableMode, capabilities)) {
                        this.tableFallbackNotices.delete(serverUrl);
                    } else {
                        delete requestBody.tableMode;
                        if (
                            config.tableMode !== "preserve" &&
                            !this.tableFallbackNotices.has(serverUrl)
                        ) {
                            this.tableFallbackNotices.add(serverUrl);
                            new ztoolkit.ProgressWindow(
                                getString("operation-progress-title"),
                                { closeOtherProgressWindows: false },
                            )
                                .createLine({
                                    text: getString(
                                        "operation-table-native-fallback",
                                    ),
                                    type: "default",
                                })
                                .show();
                        }
                    }
                } else if (!preserveVerified) {
                    delete requestBody.tableMode;
                }
                if (wantsReferenceSkip) {
                    if (supportsReferenceSkip(capabilities)) {
                        this.referenceFallbackNotices.delete(serverUrl);
                    } else {
                        delete requestBody.skipReferences;
                        if (!this.referenceFallbackNotices.has(serverUrl)) {
                            this.referenceFallbackNotices.add(serverUrl);
                            new ztoolkit.ProgressWindow(
                                getString("operation-progress-title"),
                                { closeOtherProgressWindows: false },
                            )
                                .createLine({
                                    text: getString(
                                        "operation-reference-native-fallback",
                                    ),
                                    type: "default",
                                })
                                .show();
                        }
                    }
                } else {
                    delete requestBody.skipReferences;
                }
            } else {
                if (!preserveVerified) {
                    delete requestBody.tableMode;
                }
                delete requestBody.skipReferences;
            }
            // 如果有激活的 LLM API 配置，添加到请求中
            delete requestBody.hybridUseGLM;
            if (localHy) {
                delete requestBody.llm_api;
                requestBody.disableGlossary = "true";
                requestBody.saveGlossary = "false";
                Object.assign(requestBody, this.localLimits());
            } else if (wantsProvider && provider === "hybrid-free") {
                delete requestBody.llm_api;
                delete requestBody.glossaryCsv;
                requestBody.disableGlossary = "true";
                requestBody.saveGlossary = "false";
            } else if (llmApiConfig) {
                requestBody.llm_api = llmApiConfig;
            }
            const options = {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-PDF2zh-Protocol": "accepted",
                    "X-PDF2zh-Plugin-Version": pluginVersion,
                },
                body: JSON.stringify(requestBody),
                cache: "no-store" as RequestCache,
            };
            const { response, text } = await withServerTransport(
                config.serverUrl,
                "submit",
                async () => {
                    const response = await fetch(
                        `${this.normalizeServerUrl(config.serverUrl)}/${endpoint}`,
                        options,
                    );
                    return { response, text: await response.text() };
                },
            );
            if (response.status === 413) {
                ztoolkit.log("Server rejected the upload:", response.status);
                throw new ServerRequestError(
                    "http",
                    config.serverUrl,
                    "submit",
                    "HTTP 413",
                    413,
                );
            }
            let result: {
                status?: string;
                message?: string;
                taskId?: string;
                [key: string]: unknown;
            };
            try {
                result = this.parseServerPayload(text);
            } catch (error) {
                ztoolkit.log("Invalid Server response:", response.status);
                throw new ServerRequestError(
                    response.ok ? "unexpected-response" : "http",
                    config.serverUrl,
                    "submit",
                    `HTTP ${response.status}`,
                    response.status,
                );
            }
            if (result.status === "cancelled") return result;
            if (
                !response.ok ||
                result.status === "error" ||
                result.status === "failed"
            ) {
                ztoolkit.log("Server request failed:", response.status);
                if (result.message || result.userMessage || result.errorCode)
                    throw new TaskFailure(
                        this.formatJobError(result),
                        this.taskIdFromPayload(result),
                    );
                throw new ServerRequestError(
                    "http",
                    config.serverUrl,
                    "submit",
                    `HTTP ${response.status}`,
                    response.status,
                );
            }
            this.notifyServerWarnings(result, config);
            const taskId = this.taskIdFromPayload(result);
            if (
                !taskId &&
                result.status !== "accepted" &&
                result.status !== "success"
            ) {
                throw new ServerRequestError(
                    "unexpected-response",
                    config.serverUrl,
                    "submit",
                    "Unexpected task response",
                );
            }
            if (
                result.status === "accepted" ||
                (taskId && result.status !== "success")
            ) {
                if (!taskId) {
                    throw new Error(getString("operation-error-no-task-id"));
                }
                onProgress?.({
                    phase: "accepted",
                    taskId,
                    fileName: fileData.fileName,
                    endpoint,
                });
                return this.waitForAcceptedTask(config, taskId, (running) => {
                    onProgress?.({
                        phase: "running",
                        fileName: fileData.fileName,
                        endpoint,
                        percent: running.percent,
                        detail: running.message,
                    });
                });
            }
            return result;
        });
    }

    static notifyServerWarnings(
        payload: Record<string, unknown>,
        config: ServerConfig,
    ) {
        const warnings = this.stringList(payload.warnings);
        if (!warnings.length) {
            return;
        }
        const serverUrl = this.normalizeServerUrl(config.serverUrl);
        for (const warning of warnings) {
            // Older Servers mix successful policy reports into the warning list.
            if (/^参考文献跳过生效/.test(warning)) continue;
            if (
                payload.effects &&
                JobProgressPopup.shouldShow() &&
                /^(参考文献跳过未生效|增强表格未生效)/.test(warning)
            )
                continue;
            const noticeKey = `${serverUrl}|${warning}`;
            const incompleteHybrid =
                warning.startsWith("Hybrid Free 有部分请求");
            const lowMemory = warning.startsWith("[HYMT_MEMORY]");
            const incompleteHy =
                lowMemory || warning.startsWith("[HYMT_PARTIAL]");
            if (
                !incompleteHy &&
                !incompleteHybrid &&
                this.serverWarningsShown.has(noticeKey)
            ) {
                continue;
            }
            this.serverWarningsShown.add(noticeKey);
            const savedKey = warning.match(
                /^未收到插件下发的 (.+?) API Key.*复用/,
            );
            const text = incompleteHy
                ? lowMemory
                    ? getString("hymt-partial-memory")
                    : getString("hymt-partial")
                : incompleteHybrid
                  ? getString("hybrid-check-result")
                  : savedKey
                    ? getString("warning-saved-key", {
                          args: { service: savedKey[1] },
                      })
                    : warning;
            ztoolkit.log("[server warning]", text);
            new ztoolkit.ProgressWindow(getString("operation-progress-title"), {
                closeOtherProgressWindows: false,
            })
                .createLine({
                    text,
                    type: incompleteHy || incompleteHybrid ? "default" : "fail",
                })
                .show();
        }
    }

    static parseServerPayload(text: string): {
        status?: string;
        message?: string;
        taskId?: string;
        task_id?: string;
        [key: string]: unknown;
    } {
        const trimmed = (text || "").trim();
        if (!trimmed) {
            throw new Error("Empty Server response");
        }
        const payload = JSON.parse(trimmed);
        if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
            throw new Error("Expected a task response object");
        }
        return payload as {
            status?: string;
            message?: string;
            taskId?: string;
            task_id?: string;
            [key: string]: unknown;
        };
    }

    static taskIdFromPayload(payload: {
        taskId?: unknown;
        task_id?: unknown;
    }): string {
        const raw = payload.taskId ?? payload.task_id ?? "";
        return typeof raw === "string" || typeof raw === "number"
            ? String(raw).trim()
            : "";
    }

    static stringList(value: unknown): string[] {
        if (!Array.isArray(value)) {
            return [];
        }
        return value.filter(
            (item): item is string =>
                typeof item === "string" && item.length > 0,
        );
    }

    // Fetch only the failed task before opening the native (synchronous)
    // clipboard dialog. Never include logs from the global doctor or history.
    private static async taskCopyText(
        serverUrl: string,
        error: unknown,
        fileName: string,
        message: string,
    ) {
        const fallback = fileName + "\n\n" + message;
        if (
            !(error instanceof TaskFailure) ||
            !/^[a-zA-Z0-9_-]{1,128}$/.test(error.taskId)
        )
            return fallback;
        const id = error.taskId;
        const lang = /^zh/i.test(Zotero.locale || "") ? "zh" : "en";
        try {
            const { data } = await axios.get(
                this.normalizeServerUrl(serverUrl) +
                    "/api/task/" +
                    encodeURIComponent(id) +
                    "/log?full=1&lang=" +
                    lang,
                { timeout: 5000, headers: { "Cache-Control": "no-cache" } },
            );
            if (
                data?.status === "success" &&
                data.taskId === id &&
                typeof data.logText === "string" &&
                data.logText.trim()
            ) {
                return data.logText;
            }
            // Older servers may return only the final engine lines. Keep
            // their order, whitespace and duplicates, never a generated report.
            if (
                data?.status === "success" &&
                data.taskId === id &&
                Array.isArray(data.lines) &&
                data.lines.length &&
                data.lines.every((line: unknown) => typeof line === "string")
            ) {
                return (
                    getString("dialog-log-partial") +
                    "\n" +
                    data.lines.join("\n")
                );
            }
        } catch {
            // A Server restart or missing route must not hide the original error.
        }
        return (
            getString("dialog-log-unavailable") +
            "\nTask ID: " +
            id +
            "\n" +
            fallback
        );
    }

    static formatJobError(payload: Record<string, unknown>): string {
        return presentableError(
            String(payload.message || ""),
            payload,
            getString,
        );
    }

    static completedTaskPayload(
        task: Record<string, unknown> | undefined,
        taskId: string,
    ): { status: string; message?: string; [key: string]: unknown } | null {
        if (!task || Array.isArray(task.tasks) || Array.isArray(task.history)) {
            return null;
        }
        const id = this.taskIdFromPayload(task);
        if (!id || id !== taskId) {
            return null;
        }
        const nested =
            task.result && typeof task.result === "object"
                ? (task.result as Record<string, unknown>)
                : null;
        const status = String(task.status || nested?.status || "");
        if (
            task.cancelled === true ||
            status === "已取消" ||
            status === "cancelled" ||
            nested?.status === "cancelled"
        ) {
            return { status: "cancelled" };
        }
        const failed =
            status === "失败" ||
            status === "failed" ||
            status === "error" ||
            nested?.status === "failed" ||
            nested?.status === "error" ||
            (task.finished === true &&
                status !== "完成" &&
                status !== "success");
        if (failed) {
            return {
                status: "error",
                message: this.formatJobError({
                    ...task,
                    ...nested,
                    message: nested?.message || task.error || task.message,
                }),
            };
        }
        const files = this.stringList(nested?.fileList ?? task.fileList);
        const paths = this.stringList(nested?.filePaths ?? task.filePaths);
        const succeeded =
            (task.finished === true ||
                status === "完成" ||
                status === "success" ||
                nested?.status === "success") &&
            (files.length > 0 || paths.length > 0);
        if (!succeeded) {
            return null;
        }
        return {
            ...nested,
            ...(task.effects ? { effects: task.effects } : {}),
            status: "success",
            fileList: files,
            filePaths: paths,
            outputDir: String(nested?.outputDir || task.outputDir || ""),
        };
    }

    static taskFinishedWithoutFiles(
        task: Record<string, unknown> | undefined,
        taskId: string,
    ): boolean {
        return taskFinishedWithoutFiles(task, taskId);
    }

    private static async pollTaskRecord(
        config: ServerConfig,
        taskId: string,
    ): Promise<{ task?: Record<string, unknown>; historyOnly: boolean }> {
        const base = this.normalizeServerUrl(config.serverUrl);
        const readRecords = async (kind: "tasks" | "history") => {
            const response = await withServerTransport(base, "poll", () =>
                axios.get(`${base}/api/${kind}`, {
                    timeout: 10_000,
                    validateStatus: () => true,
                    headers: { "Cache-Control": "no-cache" },
                }),
            );
            // Older Servers may expose history without the active-task route.
            if (kind === "tasks" && response.status === 404) return null;
            if (response.status < 200 || response.status >= 300) {
                throw new ServerRequestError(
                    "http",
                    base,
                    "poll",
                    `HTTP ${response.status}`,
                    response.status,
                );
            }
            if (!Array.isArray(response.data?.[kind])) {
                throw new ServerRequestError(
                    "unexpected-response",
                    base,
                    "poll",
                    "Unexpected task list response",
                );
            }
            return response.data[kind] as Array<Record<string, unknown>>;
        };
        const matches = (task: Record<string, unknown>) =>
            this.taskIdFromPayload(task) === taskId;
        const tasks = await readRecords("tasks");
        const active = tasks?.find(matches);
        if (active) return { task: active, historyOnly: false };
        const history = await readRecords("history");
        return { task: history?.find(matches), historyOnly: tasks === null };
    }

    static async fetchCompletedTask(
        config: ServerConfig,
        taskId: string,
    ): Promise<{
        status: string;
        message?: string;
        [key: string]: unknown;
    } | null> {
        const { task } = await this.pollTaskRecord(config, taskId);
        return this.completedTaskPayload(task, taskId);
    }

    static async waitForAcceptedTask(
        config: ServerConfig,
        taskId: string,
        onRunning?: (info: { percent: number; message: string }) => void,
    ): Promise<{ status: string; message?: string; [key: string]: unknown }> {
        // Zotero 插件沙箱没有 AbortController / ReadableStream / EventSource，
        // 不能去拉无限的 /events。POST 已经成功开工，这里只等这个 taskId 结束。
        const deadline = Date.now() + 3 * 60 * 60 * 1000;
        let completedWithoutFilesSince: number | null = null;
        let missingSince: number | null = null;
        let connectionFailures = 0;
        while (Date.now() < deadline) {
            let record;
            try {
                record = await this.pollTaskRecord(config, taskId);
                connectionFailures = 0;
            } catch (error) {
                missingSince = null;
                if (
                    error instanceof ServerRequestError &&
                    (error.kind === "unreachable" || error.kind === "timeout")
                ) {
                    connectionFailures++;
                    if (connectionFailures < 3) {
                        onRunning?.({
                            percent: 0,
                            message: getString(
                                "operation-progress-reconnecting",
                            ),
                        });
                        await Zotero.Promise.delay(1000);
                        continue;
                    }
                }
                throw error;
            }
            const { task, historyOnly } = record;
            // A history-only Server cannot report a running task. Only count
            // consecutive successful reads of both lists that lack this ID.
            if (!task && !historyOnly) {
                missingSince ??= Date.now();
                if (Date.now() - missingSince >= this.MISSING_TASK_GRACE_MS) {
                    throw new Error(getString("operation-error-task-missing"));
                }
            } else {
                missingSince = null;
            }
            const payload = this.completedTaskPayload(task, taskId);
            if (payload) {
                if (payload.status === "cancelled") return payload;
                if (payload.status === "error") {
                    ztoolkit.log("Server task failed:", taskId);
                    throw new TaskFailure(
                        payload.message || getString("operation-error-unknown"),
                        taskId,
                    );
                }
                this.notifyServerWarnings(
                    {
                        warnings: payload.warnings ?? task?.warnings,
                        effects: payload.effects,
                    },
                    config,
                );
                const files = this.stringList(payload.fileList);
                ztoolkit.log(
                    `任务 ${taskId} 已完成，准备导入 ${files.length} 个文件`,
                );
                return payload;
            }
            if (this.taskFinishedWithoutFiles(task, taskId)) {
                completedWithoutFilesSince ??= Date.now();
                if (
                    Date.now() - completedWithoutFilesSince >=
                    this.COMPLETED_FILE_GRACE_MS
                ) {
                    throw new Error(
                        getString("operation-error-completed-no-files"),
                    );
                }
                ztoolkit.log(
                    `任务 ${taskId} 标记完成但还没有文件，等待 Server 落盘`,
                );
            } else {
                completedWithoutFilesSince = null;
            }
            if (task && task.finished !== true) {
                const raw = Number(task.progress);
                const fallback = new Map([
                    ["bing-edge", "Bing"],
                    ["glm-flash", "GLM-4.7-Flash"],
                    ["hymt-local", "Hy-MT3"],
                ]).get(String(task.hybridRoute));
                onRunning?.({
                    percent: Number.isFinite(raw) ? raw : 0,
                    message:
                        fallback && raw < 95
                            ? getString("hybrid-fallback", {
                                  args: { provider: fallback },
                              })
                            : typeof task.retryNotice === "string" &&
                                task.retryNotice
                              ? task.retryNotice +
                                " " +
                                getString("engine-retrying")
                              : String(task.message || task.status || ""),
                });
            }
            await Zotero.Promise.delay(1000);
        }
        throw new Error(getString("operation-error-wait-timeout"));
    }

    static async handleResponse(
        response: any,
        item: Zotero.Item,
        config: ServerConfig,
        preservedService?: string,
    ) {
        if (response.status === "accepted") {
            throw new Error(getString("operation-error-task-pending"));
        }
        if (response.status !== "success") {
            throw new Error(this.formatJobError(response));
        }
        // History from older Servers can contain paths alone. Keep the exact
        // download name (including job prefixes and literal percent escapes).
        const paths = new Map(
            this.stringList(response.filePaths).map((path) => [
                path.replace(/^.*[/\\]/, ""),
                path,
            ]),
        );
        const files = this.stringList(response.fileList);
        const fileList = [...new Set(files.length ? files : paths.keys())];
        if (!fileList.length) {
            ztoolkit.log(`服务器返回的 fileList 不是数组`);
            throw new Error(getString("operation-error-no-files"));
        }
        const outputDir =
            typeof response.outputDir === "string" ? response.outputDir : "";
        const errors = new Set<string>();
        let attached = 0;
        const reader = new ReaderReport();
        const attachKeys = new Set<string>();
        for (const fileName of fileList) {
            const fileType = this.getFileType(fileName);
            const options = this.getPDFOptions(fileType);
            try {
                await this.fetchAndAttachPDF({
                    fileName,
                    config,
                    item,
                    options,
                    type: fileType,
                    localPath: paths.get(fileName),
                    outputDir,
                    reader,
                    attachKeys,
                    preservedService,
                });
                attached++;
            } catch (error) {
                const detail = this.userFacingError(error);
                ztoolkit.log(`处理文件 ${fileName} 时出错:`, detail);
                errors.add(detail);
            }
        }
        if (errors.size > 0) {
            const summary = attached
                ? getString("operation-error-partial-attachments", {
                      args: { attached, total: fileList.length },
                  })
                : getString("operation-error-no-attachments");
            throw new Error(
                [summary, reader.summary(), ...errors]
                    .filter(Boolean)
                    .join("\n\n"),
            );
        }
        return reader.summary();
        if (attached > 0) {
            return;
        }
        throw new Error(getString("operation-error-no-files"));
    }
    // ************* PDF Utils *************
    static async blobToBase64(blob: Blob): Promise<string> {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onloadend = () => resolve(reader.result as string);
            reader.onerror = reject;
            reader.readAsDataURL(blob);
        });
    }
    static async safeExists(path: string) {
        try {
            return await IOUtils.exists(path);
        } catch (error) {
            ztoolkit.log(`检查路径 ${path} 时出错:`, error);
            return false;
        }
    }

    static async getAttachmentItem(
        item: Zotero.Item,
    ): Promise<Zotero.Item | false> {
        let attachItem;
        if (item.isAttachment()) {
            attachItem = item;
        } else if (item.isRegularItem()) {
            const bestItem = await item.getBestAttachment(); // 最早添加的附件Item
            attachItem = bestItem;
        }
        if (!attachItem) return false;
        return attachItem;
    }

    static async validatePDFAttachment(item: Zotero.Item) {
        const attachItem = await this.getAttachmentItem(item);
        if (!attachItem) {
            throw new Error(getString("operation-error-no-attachment"));
        }
        const filepath = attachItem.getFilePath();
        if (!filepath) {
            throw new Error(getString("operation-error-source-missing"));
        }
        if (!isPDFPath(filepath)) {
            throw new Error(getString("operation-error-not-pdf"));
        }
        if (!(await this.safeExists(filepath))) {
            throw new Error(getString("operation-error-source-missing"));
        }
        return { attachment: attachItem, filepath };
    }

    static async readPDFAsBase64(filepath: string): Promise<string> {
        const contentRaw = await IOUtils.read(filepath);
        const blob = new Blob([contentRaw], { type: "application/pdf" });
        return this.blobToBase64(blob);
    }

    static getPDFOptions(type: string): PDFOperationOptions {
        return {
            rename: this.isTrue(getPref("rename")),
            openAfterProcess: this.isTrue(getPref(`${type}-open`)),
        };
    }
    // *************** PDF文件类型管理 ***************
    // 这段逻辑应该放到server里面, 不需要在插件中
    static getFileType(fileName: string): string {
        return classifyPDFFileName(fileName);
    }

    // ************* 从 Server.py 获取PDF文件 *************
    static normalizeServerUrl(serverUrl: string): string {
        return (serverUrl || "").trim().replace(/\/+$/, "");
    }

    static translatedFileUrl(serverUrl: string, fileName: string): string {
        return `${this.normalizeServerUrl(serverUrl)}/translatedFile/${encodeURIComponent(fileName)}`;
    }

    static async downloadTranslatedFile(
        fileName: string,
        config: ServerConfig,
    ): Promise<Uint8Array> {
        const url = this.translatedFileUrl(config.serverUrl, fileName);
        const buffer = await withServerTransport(
            config.serverUrl,
            "download",
            async () => {
                const response = await fetch(url, { method: "GET" });
                if (!response.ok) {
                    throw new ServerRequestError(
                        "http",
                        config.serverUrl,
                        "download",
                        `HTTP ${response.status}`,
                        response.status,
                    );
                }
                return response.arrayBuffer();
            },
        );
        if (!buffer || buffer.byteLength === 0) {
            throw new Error(
                getString("operation-error-result-empty", {
                    args: { fileName: this.storageLeafName(fileName) },
                }),
            );
        }
        const bytes = new Uint8Array(buffer);
        try {
            validatePDFBytes(bytes, fileName);
        } catch (error) {
            ztoolkit.log("Invalid PDF returned by Server:", error);
            throw new Error(
                getString("operation-error-result-invalid", {
                    args: {
                        fileName: this.storageLeafName(fileName),
                        detail: errorMessage(error),
                    },
                }),
            );
        }
        return bytes;
    }

    static storageLeafName(fileName: string): string {
        const leaf = String(fileName || "")
            .replace(/^.*[/\\]/, "")
            // Older servers prefixed a job id. New results use the product name.
            .replace(/^job-[0-9a-f]{32}\./, "")
            .trim();
        return leaf || "translated.pdf";
    }

    static storageFileBaseName(fileName: string): string {
        const leaf = this.storageLeafName(fileName);
        return leaf.replace(/\.pdf$/i, "") || leaf;
    }

    static safeStorageLeafName(fileName: string): string {
        const leaf = this.storageLeafName(fileName);
        // Preserve the translated filename structure and semantic suffixes;
        // only cross-platform-invalid characters are normalized by Zotero.
        return Zotero.File.getValidFileName(leaf) || "translated.pdf";
    }

    static async writeTempPdf(bytes: Uint8Array): Promise<string> {
        // Keep the temp leaf ASCII-only. PathUtils.join/filename reject some
        // Docker paths and unicode names (e.g. "Shi 等 - test.pdf") with
        // NS_ERROR_FILE_UNRECOGNIZED_PATH on Windows. importFromFile later
        // copies this file into storage/ using fileBaseName, so the temp
        // name is only a transfer vehicle.
        const tempName = `pdf2zh-${Date.now()}-${Math.random()
            .toString(36)
            .slice(2, 10)}.pdf`;
        const tempPath = PathUtils.join(PathUtils.tempDir, tempName);
        await IOUtils.write(tempPath, bytes);
        return tempPath;
    }

    static localPathCandidates(
        fileName: string,
        localPath?: string,
        outputDir?: string,
    ): string[] {
        if (!fileName || /[/\\]/.test(fileName) || !isPDFPath(fileName))
            return [];
        const candidates =
            localPath?.replace(/^.*[/\\]/, "") === fileName ? [localPath] : [];
        if (outputDir) {
            try {
                candidates.push(PathUtils.join(outputDir, fileName));
            } catch (error) {
                ztoolkit.log(
                    `拼接本地输出路径失败: ${outputDir} / ${fileName}`,
                    error,
                );
            }
        }
        return candidates.filter(
            (path, index, all) => path && all.indexOf(path) === index,
        );
    }

    static async attachFromLocalPath(params: {
        reader?: ReaderReport;
        localPath: string;
        fileName: string;
        item: Zotero.Item;
        config: ServerConfig;
        options: PDFOperationOptions;
        type: string;
        attachKeys: Set<string>;
        preservedService?: string;
    }): Promise<boolean> {
        const { localPath, fileName, item, config, options, type, attachKeys } =
            params;
        if (!localPath) {
            return false;
        }
        const exists = await this.safeExists(localPath);
        if (!exists) {
            return false;
        }
        const configuredService =
            config.engine == "pdf2zh" ? config.service : config.next_service;
        const service = params.preservedService || configuredService;
        const bytes = await IOUtils.read(localPath);
        validatePDFBytes(bytes, fileName);
        const tempPath = await this.writeTempPdf(bytes);
        try {
            const attached = await this.addAttachment({
                item,
                filePath: tempPath,
                fileName,
                options,
                type,
                service,
                reader: params.reader,
                attachKeys,
            });
            if (!attached)
                throw new Error(getString("operation-error-import-no-item"));
            ztoolkit.log(`已从本地路径添加附件: ${localPath}`);
            return true;
        } finally {
            try {
                await IOUtils.remove(tempPath);
            } catch (error) {
                ztoolkit.log(`清理临时文件失败: ${tempPath}`, error);
            }
        }
    }

    static async fetchAndAttachPDF(params: {
        reader?: ReaderReport;
        fileName: string;
        config: ServerConfig;
        item: Zotero.Item;
        options: PDFOperationOptions;
        type: string;
        localPath?: string;
        outputDir?: string;
        retries?: number;
        attachKeys: Set<string>;
        preservedService?: string;
    }) {
        const { fileName, config, item, options, type } = params;
        if (!isPDFPath(fileName) || /[/\\]/.test(fileName)) {
            throw new Error(getString("operation-error-not-pdf"));
        }
        const configuredService =
            config.engine == "pdf2zh" ? config.service : config.next_service;
        const service = params.preservedService || configuredService;
        let bytes: Uint8Array;
        try {
            bytes = await this.retryOperation(
                () => this.downloadTranslatedFile(fileName, config),
                params.retries ?? this.DOWNLOAD_MAX_RETRIES,
                this.RETRY_DELAY,
            );
        } catch (error) {
            ztoolkit.log(
                `下载结果失败 ${fileName}，尝试本机路径:`,
                this.userFacingError(error),
            );
            for (const localPath of this.localPathCandidates(
                fileName,
                params.localPath,
                params.outputDir,
            )) {
                if (await this.attachFromLocalPath({ ...params, localPath }))
                    return;
            }
            throw error;
        }

        // Import can fail after Zotero has already created an attachment.
        // Only downloads are safe to retry automatically.
        let tempPath: string | undefined;
        try {
            tempPath = await this.writeTempPdf(bytes);
            const attached = await this.addAttachment({
                item,
                filePath: tempPath,
                fileName,
                options,
                type,
                service,
                reader: params.reader,
                attachKeys: params.attachKeys,
            });
            if (!attached) {
                throw new Error(getString("operation-error-import-no-item"));
            }
            ztoolkit.log(`已通过 HTTP 添加文件: ${fileName}`);
        } catch (error) {
            throw new Error(
                getString("operation-error-import-file", {
                    args: {
                        fileName: this.storageLeafName(fileName),
                        detail: errorMessage(error),
                    },
                }),
            );
        } finally {
            if (tempPath) {
                try {
                    await IOUtils.remove(tempPath);
                } catch (error) {
                    ztoolkit.log(`清理临时文件失败: ${tempPath}`, error);
                }
            }
        }
    }

    private static attachmentTitle(
        targetItem: Zotero.Item,
        service: string,
        type: string,
    ) {
        return buildAttachmentTitle({
            title: targetItem.getField("title") || "",
            shortTitle: targetItem.getField("shortTitle") || "",
            firstCreator: targetItem.getField("firstCreator") || "",
            date: targetItem.getField("date") || "",
            service,
            type,
            style: getPref("renameStyle")?.toString() || "",
            prefixLength: Number(getPref("renamePrefixLength")) || 20,
            template: getPref("renameTemplate")?.toString() || "",
        });
    }

    static async addAttachment(params: {
        onImported?: (id: number) => void;
        reader?: ReaderReport;
        item: Zotero.Item;
        filePath: string; // 文件路径(已经保存到Zotero临时文件夹)
        fileName: string;
        options: PDFOperationOptions; // PDF(rename, open)
        type: string; // PDF处理类型(用于短标题)
        service: string; // 服务(用于短标题)
        attachKeys: Set<string>;
    }): Promise<boolean> {
        const { item, filePath, fileName, options, type, service, attachKeys } =
            params;
        const parentItemID = this.getParentItemID(item); // 如果本身就是parent条目, 那么会返回id.item
        let targetItem = item;
        if (item.isAttachment() && parentItemID) {
            targetItem = Zotero.Items.get(parentItemID);
        }
        // Server filenames may be valid on Linux/Docker but invalid on the
        // Zotero host (notably Windows). Sanitize using Zotero's own rules
        // before using the name in storage or as the attachment title.
        const leafName = this.safeStorageLeafName(fileName);
        // 标题格式 (#310): 短标题 / 标题前缀-年份 / 完整标题 / 自定义模板。
        const newTitle = this.attachmentTitle(targetItem, service, type);
        const attachKey = `${parentItemID ?? "none"}::${service}::${type}::${leafName}`;
        if (attachKeys.has(attachKey)) {
            ztoolkit.log(`跳过本轮重复附件: ${newTitle}`);
            return true;
        }
        // parentItemID and collections cannot both be provided.
        // fileBaseName is the storage leaf without extension; title is only
        // the Zotero item display name. The storage name keeps translated/'s
        // naming format after cross-platform-invalid characters are normalized.
        const attachment = await Zotero.Attachments.importFromFile({
            file: filePath,
            parentItemID: parentItemID == undefined ? undefined : parentItemID,
            libraryID: item.libraryID,
            collections:
                parentItemID == undefined
                    ? this.getCollections(item)
                    : undefined,
            fileBaseName: this.storageFileBaseName(leafName),
            title: options.rename ? newTitle : leafName,
        });
        if (!attachment?.id) {
            ztoolkit.log(`importFromFile 未返回附件: ${newTitle}`);
            return false;
        }
        params.onImported?.(attachment.id);
        attachKeys.add(attachKey);
        ztoolkit.log(`[Zotero] 已导入附件 #${attachment.id} · ${leafName}`);
        if (options.openAfterProcess) {
            try {
                await Zotero.Reader.open(attachment.id);
                if (params.reader) params.reader.opened++;
                ztoolkit.log(
                    `[Zotero] 已打开附件 #${attachment.id} · ${leafName}`,
                );
            } catch (error) {
                if (params.reader) params.reader.failed++;
                ztoolkit.log(
                    `附件已添加，但打开阅读器失败: ${newTitle}`,
                    error,
                );
            }
        }
        return true;
    }

    // ************* Config *************
    static getServerConfig(forceOmni = false): ServerConfig {
        const disableGlossary =
            getPref("disableGlossary")?.toString() !== "false";
        const config: ServerConfig = {
            serverUrl: getPref("new_serverip")?.toString() || "",

            service: getPref("service")?.toString() || "",
            next_service: getPref("next_service")?.toString() || "",
            engine: getPref("engine")?.toString() || "",

            sourceLang: String(getPref("sourceLang") || "en"),
            targetLang: getPref("targetLang")?.toString() || "",

            skipLastPages: getPref("skipLastPages")?.toString() || "",
            threadNum: getPref("threadNum")?.toString() || "",
            qps: getPref("qps")?.toString() || "10",
            poolSize: getPref("poolSize")?.toString() || "0",

            // generate
            mono: getPref("mono")?.toString() || "",
            dual: getPref("dual")?.toString() || "",
            mono_cut: getPref("mono-cut")?.toString() || "",
            dual_cut: getPref("dual-cut")?.toString() || "",
            crop_compare: getPref("crop-compare")?.toString() || "",
            compare: getPref("compare")?.toString() || "",

            // pdf1x专用配置
            babeldoc: getPref("babeldoc")?.toString() || "",
            skipSubsetFonts: getPref("skipSubsetFonts")?.toString() || "",
            fontFile: getPref("fontFile")?.toString() || "",

            // pdf2x专用配置
            // TODO: 如果noDual和noMono同时被选择, 我们默认不选择noDual
            fontFamily: getPref("fontFamily")?.toString() || "",
            dualMode: getPref("dualMode")?.toString() || "",
            transFirst: getPref("transFirst")?.toString() || "",
            ocr: getPref("ocr")?.toString() || "",
            autoOcr: getPref("autoOcr")?.toString() || "",
            noWatermark: getPref("noWatermark")?.toString() || "",
            saveGlossary: String(
                !disableGlossary && getPref("saveGlossary") === true,
            ),
            disableGlossary: String(disableGlossary),
            noDual: getPref("noDual")?.toString() || "",
            noMono: getPref("noMono")?.toString() || "",
            skipClean: getPref("skipClean")?.toString() || "",
            disableRichTextTranslate:
                getPref("disableRichTextTranslate")?.toString() || "",
            mathCompatibility:
                getPref("ocr") === true
                    ? "false"
                    : getPref("mathCompatibility")?.toString() || "false",
            enhanceCompatibility:
                getPref("enhanceCompatibility")?.toString() || "",
            translateTableText: getPref("translateTableText")?.toString() || "",
            skipReferences: getPref("skipReferences") === true ? "true" : "",
            tableMode: tableModeFromPref(
                getPref("ocr") === true ? false : getPref("prettierTables"),
                getPref("translateTableText"),
            ),
            ignoreCache: getPref("ignoreCache") === true ? "true" : "",
            onlyIncludeTranslatedPage:
                getPref("onlyIncludeTranslatedPage")?.toString() || "",
        };
        if (forceOmni || config.engine === "omni_paper") {
            return {
                ...config,
                engine: "omni_paper",
                serverUrl: OMNI_URL,
                omniBilingual: getPref("omniBilingual") === true,
                omniFont:
                    getPref("omniFont") === "sans"
                        ? "sans"
                        : getPref("omniFont") === "kai"
                          ? "kai"
                          : "serif",
                targetLang: omniTarget(config.targetLang),
            };
        }
        return translationConfig(config, getPref, () =>
            getString("operation-error-no-output-selected"),
        );
    }

    static getActiveLLMApiConfig(service: string): any {
        // 获取当前激活的 LLM API 配置
        loadLLMApisFromPrefs();
        if (!addon.data.llmApis?.map) {
            return null;
        }
        // 查找激活的配置
        for (const [key, llmApi] of addon.data.llmApis.map) {
            if (llmApi.activate && llmApi.service == service) {
                return {
                    service: llmApi.service,
                    model: llmApi.model,
                    apiKey: llmApi.apiKey,
                    apiType: llmApi.apiType,
                    configMode: "replace",
                    apiUrl: llmApi.apiUrl,
                    extraData: llmApi.extraData || {},
                };
            }
        }
        return null;
    }

    // **************** Utils ****************
    static isTrue(value: string | number | boolean | undefined): boolean {
        if (value == undefined) return false;
        return (
            value == true ||
            value == "true" ||
            value == "1" ||
            value == "True" ||
            value == "TRUE" ||
            value == 1
        );
    }

    // 重试机制
    static async retryOperation<T>(
        operation: () => Promise<T>,
        maxRetries: number = this.MAX_RETRIES,
        delay: number = this.RETRY_DELAY,
    ): Promise<T> {
        let lastError: Error;
        for (let attempt = 1; attempt <= maxRetries; attempt++) {
            try {
                return await operation();
            } catch (error) {
                lastError =
                    error instanceof Error ? error : new Error(String(error));
                if (attempt === maxRetries) {
                    throw lastError;
                }
                ztoolkit.log(
                    `操作失败，第 ${attempt} 次重试 (共 ${maxRetries} 次): ${lastError.message}`,
                );
                await new Promise((resolve) =>
                    setTimeout(resolve, delay * attempt),
                );
            }
        }
        throw lastError!;
    }

    // 获取item的 partent itemID
    static getParentItemID(item: Zotero.Item): number | undefined {
        let ID;
        if (item.isAttachment()) {
            const parentItemID = item.parentItemID;
            ID =
                parentItemID != null && parentItemID !== false
                    ? parentItemID
                    : undefined;
        } else {
            ID = item.id;
        }
        return ID;
    }

    // 获取item对应的分类(collections)
    static getCollections(item: Zotero.Item): number[] | undefined {
        const collections = item.getCollections();
        return collections.length > 0 ? [collections[0]] : undefined;
    }
}

/**
 * 让 Zotero 进度窗口重新按内容自适应高度。
 * Zotero 只在窗口创建/移动时 sizeToContent, 行文字增长(长文件名换行、
 * 错误信息追加)后窗口不会跟着长, 底部内容会被裁掉。
 */
function resizeProgressWindow(helper: any): void {
    try {
        const line = helper?.lines?.[0];
        const domWindow = (line as any)?._hbox?.ownerGlobal;
        if (domWindow?.sizeToContent) {
            domWindow.sizeToContent();
        }
    } catch {
        // 内部结构变化时静默跳过, 不影响翻译流程
    }
}

class JobProgressPopup {
    private static shared: {
        window: any;
        lineCount: number;
        batches: number;
        closeToken: number;
        hasFailures: boolean;
    } | null = null;

    private window: any;
    private summaryIdx: number;
    private fileIdx: number[];
    private readonly started = Date.now();
    private readonly entries: string[];
    private readonly compact: boolean;
    private active = -1;
    private fileStarted = 0;
    private highWater = 0;
    private lastAdvance = 0;
    private modelStage = "";
    private taskId = "";
    private cancelState = "";
    private readonly rendered = new Map<number, string>();
    private omni?: JobProgressUpdate["omniControls"];
    private readonly omniJobs = new Map<number, string>();
    private savedOmni = false;
    private readonly actions = new Map<
        number,
        { name: string; action: NonNullable<JobProgressUpdate["omniAction"]> }
    >();
    private renderActions?: () => void;
    private controls?: {
        pause: HTMLButtonElement;
        stop: HTMLButtonElement;
        cancel: HTMLButtonElement;
        detail: HTMLElement;
        notice: HTMLElement;
    };
    private closed = false;

    private total: number;
    private done = 0;
    private finishedFiles = new Set<number>();
    private enabled: boolean;

    static shouldShow(): boolean {
        const raw = getPref("showProgress");
        if (raw === undefined || raw === null || raw === "") {
            return true;
        }
        return PDF2zhHelperFactory.isTrue(raw);
    }

    static open(
        fileNames: string[],
        urls: string[] = [],
        engines: string[] = [],
    ): JobProgressPopup {
        return new JobProgressPopup(fileNames, urls, engines);
    }

    private constructor(
        fileNames: string[],
        private urls: string[],
        private engines: string[] = [],
    ) {
        this.compact = fileNames.length > 3;
        this.entries = fileNames.map((fileName) =>
            getString("operation-progress-waiting", { args: { fileName } }),
        );
        this.enabled = JobProgressPopup.shouldShow();
        this.total = fileNames.length;
        this.fileIdx = [];
        this.summaryIdx = 0;
        if (!this.enabled) {
            this.window = null;
            return;
        }
        const firstOpen = !JobProgressPopup.shared?.window;
        const shared = JobProgressPopup.ensureWindow();
        this.window = shared.window;
        shared.batches += 1;
        shared.closeToken += 1;
        this.summaryIdx = shared.lineCount;
        this.createLine({
            text: getString("operation-batch-started", {
                args: { count: this.total },
            }),
            type: "default",
            progress: 0,
        });
        this.fileIdx = fileNames
            .slice(0, this.compact ? 1 : this.total)
            .map((fileName) => {
                const idx = shared.lineCount;
                this.createLine({
                    text: getString("operation-progress-waiting", {
                        args: { fileName: this.shortName(fileName) },
                    }),
                    type: "default",
                    progress: 0,
                });
                return idx;
            });
        if (firstOpen) {
            try {
                this.window.show();
            } catch (error) {
                ztoolkit.log("显示进度窗口失败:", error);
            }
        }
        this.attachControls();
    }

    private shortName(name: string) {
        const letters = Array.from(name);
        return letters.length <= 48
            ? name
            : letters.slice(0, 30).join("") + "…" + letters.slice(-14).join("");
    }

    private get base() {
        return PDF2zhHelperFactory.normalizeServerUrl(
            this.urls[Math.max(this.active, 0)] || "",
        );
    }

    private get monitorUrl() {
        const base = this.base;
        if (!base) return "";
        const idx = Math.max(this.active, 0);
        const isOmni =
            this.engines[idx] === "omni_paper" ||
            Boolean(this.omni) ||
            base === OMNI_URL;
        const job = this.omniJobs.get(idx);
        return base + (isOmni || job ? "/paper" + (job ? "#" + job : "") : "/");
    }

    // The native window loads asynchronously. Keep the standard progress
    // lines usable even in Zotero builds without a compatible DOM.
    private attachControls(attempt = 0) {
        try {
            if (!this.window?.lines || this.closed) return;
            const box =
                this.window.lines[this.fileIdx[this.fileIdx.length - 1]]?._hbox;
            if (!box?.parentNode) {
                if (attempt < 16)
                    setTimeout(() => this.attachControls(attempt + 1), 100);
                return;
            }
            box.ownerGlobal?.addEventListener(
                "unload",
                () => {
                    this.closed = true;
                    this.controls = undefined;
                    if (JobProgressPopup.shared?.window === this.window)
                        JobProgressPopup.shared = null;
                },
                { once: true },
            );
            const doc = box.ownerDocument as Document;
            const panel = doc.createElementNS(
                "http://www.w3.org/1999/xhtml",
                "div",
            );
            panel.style.cssText =
                "margin:6px 0 2px;max-width:360px;overflow-wrap:anywhere;";
            panel.addEventListener("mouseup", (event) =>
                event.stopPropagation(),
            );
            const button = (label: string, handler: () => void) => {
                const el = doc.createElementNS(
                    "http://www.w3.org/1999/xhtml",
                    "button",
                ) as HTMLButtonElement;
                el.type = "button";
                el.setAttribute("data-pdf2zh-action", label);
                el.textContent = getString(label);
                el.style.cssText =
                    "font:inherit;margin:2px 4px 2px 0;padding:2px 6px;cursor:pointer;";
                el.addEventListener("click", handler);
                panel.appendChild(el);
                return el;
            };
            const detail = doc.createElementNS(
                "http://www.w3.org/1999/xhtml",
                "div",
            );
            detail.style.cssText =
                "white-space:pre-wrap;max-height:140px;overflow:auto;line-height:1.5;margin-top:4px;user-select:text;";
            detail.hidden = true;
            const toggle = button("progress-details", () => {
                detail.hidden = !detail.hidden;
                toggle.textContent = getString(
                    detail.hidden ? "progress-details" : "progress-collapse",
                );
                toggle.setAttribute("aria-expanded", String(!detail.hidden));
                this.refreshControls();
                resizeProgressWindow(this.window);
            });
            toggle.setAttribute("aria-expanded", "false");
            if (this.base)
                button("progress-monitor", () => {
                    const url = this.monitorUrl;
                    if (url) Zotero.launchURL(url);
                });
            const cancel = button(
                "progress-cancel",
                () => void this.cancelCurrent(),
            );
            const notice = doc.createElementNS(
                "http://www.w3.org/1999/xhtml",
                "div",
            );
            notice.setAttribute("role", "status");
            panel.append(notice, detail);
            const rendered = new Set<number>();
            this.renderActions = () => {
                for (const [index, { name, action }] of this.actions) {
                    if (rendered.has(index)) continue;
                    rendered.add(index);
                    const status = doc.createElementNS(
                        "http://www.w3.org/1999/xhtml",
                        "div",
                    );
                    const submit = async (usePdf = false) => {
                        if (el.disabled) return;
                        el.disabled = true;
                        if (pdf) pdf.disabled = true;
                        try {
                            const next = usePdf
                                ? await action.fallback?.()
                                : await action.run((value) => {
                                      status.textContent = value;
                                  });
                            if (next) {
                                el.textContent = getString(next);
                                el.setAttribute("data-pdf2zh-action", next);
                            } else {
                                el.remove();
                                pdf?.remove();
                                status.remove();
                            }
                        } catch (error) {
                            status.textContent = errorMessage(error);
                        } finally {
                            el.disabled = false;
                            if (pdf) pdf.disabled = false;
                            resizeProgressWindow(this.window);
                        }
                    };
                    const el = button(action.label, () => void submit());
                    const pdf = action.fallback
                        ? button("omni-use-pdf", () => void submit(true))
                        : undefined;
                    if (pdf) pdf.title = name;
                    if (this.total > 1)
                        el.textContent = index + 1 + ". " + el.textContent;
                    el.title = name;
                    panel.append(status);
                }
            };
            this.renderActions();
            box.parentNode.insertBefore(panel, box.nextSibling);
            const send = async (action: "pause" | "stop" | "resume") => {
                const task = this.omni;
                if (!task) return;
                try {
                    await task.run(action);
                } catch (error) {
                    notice.textContent = errorMessage(error);
                }
            };
            const pause = button(
                "omni-pause",
                () =>
                    void send(
                        this.omni?.state === "paused" ? "resume" : "pause",
                    ),
            );
            const stop = button("omni-stop", () => void send("stop"));
            this.controls = { detail, cancel, notice, pause, stop };
            this.refreshControls();
            resizeProgressWindow(this.window);
        } catch (error) {
            ztoolkit.log("Progress controls unavailable", error);
        }
    }

    private refreshControls() {
        if (!this.controls || this.closed) return;
        const { cancel, detail, notice } = this.controls;
        const { pause, stop } = this.controls;
        const state = this.omni?.state || "";
        pause.hidden = !["queued", "running", "paused", "pausing"].includes(
            state,
        );
        pause.disabled = state === "pausing";
        pause.textContent = getString(
            state === "paused" ? "omni-resume" : "omni-pause",
        );
        stop.hidden = !["queued", "running", "pausing", "compiling"].includes(
            state,
        );
        cancel.hidden = !this.taskId || !this.base;
        cancel.disabled =
            this.cancelState === "progress-cancelling" ||
            this.cancelState === "progress-too-late";
        notice.textContent = this.cancelState
            ? getString(this.cancelState)
            : "";
        if (!detail.hidden) {
            const text = this.entries.join("\n\n");
            if (detail.textContent !== text) detail.textContent = text;
        }
    }

    private async cancelCurrent() {
        const id = this.taskId;
        if (!id || !this.base || this.closed || this.controls?.cancel.disabled)
            return;
        this.cancelState = "progress-cancelling";
        this.refreshControls();
        resizeProgressWindow(this.window);
        try {
            const response = await axios.post(
                this.base + "/api/task/cancel",
                { taskId: id },
                { timeout: 8000, validateStatus: () => true },
            );
            if (this.taskId !== id) return;
            if (response.status === 409) this.cancelState = "progress-too-late";
            else if (
                response.status !== 200 ||
                response.data?.status !== "success"
            )
                this.cancelState = "progress-cancel-error";
        } catch {
            if (this.taskId === id) this.cancelState = "progress-cancel-error";
        }
        // Only the normal polling loop can decide whether cancellation won.
        if (this.taskId === id && !this.closed) {
            this.refreshControls();
            resizeProgressWindow(this.window);
        }
    }

    private static ensureWindow() {
        if (!JobProgressPopup.shared?.window) {
            const window = new ztoolkit.ProgressWindow(
                getString("operation-progress-title"),
                {
                    // Dismissing the popup must never cancel a task or reopen it on a poll.
                    closeOnClick: true,
                    closeTime: -1,
                    closeOtherProgressWindows: false,
                },
            );
            JobProgressPopup.shared = {
                window,
                lineCount: 0,
                batches: 0,
                closeToken: 0,
                hasFailures: false,
            };
        }
        return JobProgressPopup.shared;
    }

    private createLine(line: { text: string; type: string; progress: number }) {
        if (!this.window || !JobProgressPopup.shared) {
            return;
        }
        this.window.createLine(line);
        JobProgressPopup.shared.lineCount += 1;
    }

    private changeLine(
        idx: number,
        line: { text: string; type: string; progress: number },
    ) {
        if (!this.window || this.closed) return false;
        const signature = JSON.stringify(line);
        if (this.rendered.get(idx) === signature) return false;
        try {
            this.window.changeLine({ idx, ...line });
            this.rendered.set(idx, signature);
            return true;
        } catch (error) {
            ztoolkit.log("Progress update failed", error);
            return false;
        }
    }

    private elapsed(start: number, finished: boolean) {
        const seconds = Math.max(0, Math.floor((Date.now() - start) / 1000));
        const shown = finished ? seconds : seconds - (seconds % 5);
        return getString("progress-elapsed", {
            args: {
                time:
                    Math.floor(shown / 60) +
                    ":" +
                    String(shown % 60).padStart(2, "0"),
            },
        });
    }

    private effects(effects: JobProgressUpdate["effects"]) {
        const texts: string[] = [];
        for (const key of ["references", "tables", "math"] as const) {
            const item = effects?.[key];
            if (!item) continue;
            const status = [
                "applied",
                "none",
                "native",
                "ocr",
                "fuse",
                "rotated",
                "unknown",
            ].includes(item.status)
                ? item.status
                : "unknown";
            const args = {
                count: Number(item.count) || 0,
                preserved: Number(item.preserved) || 0,
                fonts: Number(item.fonts) || 0,
                rules: Number(item.rules) || 0,
            };
            texts.push(
                getString("effect-" + key) +
                    " · " +
                    getString(
                        "effect-" +
                            (status === "applied" ? key + "-applied" : status),
                        { args },
                    ),
            );
        }
        return texts.join("\n");
    }

    updateFile(update: JobProgressUpdate) {
        const i = update.current - 1;
        if (
            !this.enabled ||
            this.closed ||
            i < 0 ||
            i >= this.total ||
            this.finishedFiles.has(update.current) ||
            i < this.active
        )
            return;
        if (update.omniJob) this.omniJobs.set(i, update.omniJob);
        if (update.engine) this.engines[i] = update.engine;
        const terminal = [
            "file-done",
            "file-failed",
            "file-cancelled",
        ].includes(update.phase);
        if (i !== this.active) {
            this.active = i;
            this.fileStarted = this.lastAdvance = Date.now();
            this.highWater = 0;
            this.taskId = this.cancelState = "";
        }
        if (update.omniAction) {
            this.actions.set(i, {
                name: update.fileName,
                action: update.omniAction,
            });
            this.renderActions?.();
        }
        this.omni = update.omniControls;
        if (
            update.phase === "file-cancelled" &&
            update.detail &&
            this.total === 1
        )
            this.savedOmni = true;
        if (update.phase === "accepted") this.taskId = update.taskId || "";
        if (terminal || update.phase === "importing")
            this.taskId = this.cancelState = "";
        const computed = PDF2zhHelperFactory.jobProgressPercent({
            ...update,
            current: 1,
            total: 1,
        });
        const modelStage =
            update.phase === "running" &&
            update.detail &&
            (update.detail.startsWith("Hy-MT3 ·") || !update.percent)
                ? update.detail
                : "";
        if (modelStage && modelStage !== this.modelStage)
            this.lastAdvance = Date.now();
        this.modelStage = modelStage;
        if (computed > this.highWater) {
            this.highWater = computed;
            this.lastAdvance = Date.now();
        }
        const format = (fileName: string) =>
            PDF2zhHelperFactory.formatJobProgressText({
                ...update,
                fileName,
                percent: this.highWater,
            });
        const waiting =
            update.phase === "running" &&
            Date.now() - this.lastAdvance >= 60000 &&
            !update.detail?.includes("时间较长，") &&
            !update.detail?.includes(
                getString("operation-progress-reconnecting"),
            );
        const suffix =
            " · " +
            this.elapsed(this.fileStarted, terminal) +
            (waiting ? " · " + getString("progress-wait") : "");
        const effects = this.effects(update.effects);
        this.entries[i] = [
            format(update.fileName) + suffix,
            effects,
            update.error,
        ]
            .filter(Boolean)
            .join("\n");
        const changed = this.changeLine(this.fileIdx[this.compact ? 0 : i], {
            text:
                (this.compact
                    ? update.current + "/" + this.total + " · "
                    : "") +
                format(this.shortName(update.fileName)) +
                suffix +
                (effects ? "\n" + effects : ""),
            type:
                update.phase === "file-failed"
                    ? "error"
                    : update.phase === "file-done"
                      ? "success"
                      : "default",
            progress: this.highWater,
        });
        if (terminal) {
            this.finishedFiles.add(update.current);
            this.done++;
        }
        const overall = Math.min(
            this.done === this.total ? 100 : 99,
            Math.round(
                (100 * this.done + (terminal ? 0 : this.highWater)) /
                    this.total,
            ),
        );
        const summary = this.changeLine(this.summaryIdx, {
            text:
                getString("operation-progress-summary", {
                    args: { done: this.done, total: this.total },
                }) +
                " · " +
                overall +
                "% · " +
                this.elapsed(this.started, false),
            type: "default",
            progress: overall,
        });
        if (changed || summary || this.omni) {
            this.refreshControls();
            resizeProgressWindow(this.window);
        }
    }

    complete(succeeded: number, failed: number, cancelled = 0) {
        if (!this.enabled || this.closed) return;
        this.taskId = this.cancelState = "";
        this.omni = undefined;
        this.refreshControls();
        this.changeLine(this.summaryIdx, {
            text:
                (this.savedOmni
                    ? "OmniPaper"
                    : getString("operation-batch-completed", {
                          args: {
                              succeeded,
                              failed,
                              cancelled,
                              kind:
                                  cancelled > 0
                                      ? "cancelled"
                                      : failed > 0 && succeeded === 0
                                        ? "failed"
                                        : failed > 0
                                          ? "mixed"
                                          : "success",
                          },
                      })) +
                " · " +
                this.elapsed(this.started, true),
            type:
                failed > 0 && succeeded === 0 && cancelled === 0
                    ? "error"
                    : failed > 0 || cancelled > 0
                      ? "default"
                      : "success",
            progress: 100,
        });
        resizeProgressWindow(this.window);
        const shared = JobProgressPopup.shared;
        if (!shared || shared.window !== this.window) {
            return;
        }
        if (failed > 0 || this.actions.size || this.savedOmni) {
            shared.hasFailures = true;
        }
        shared.batches = Math.max(0, shared.batches - 1);
        if (shared.batches > 0) {
            return;
        }
        const token = ++shared.closeToken;
        // 存在失败文件时保留右下角进度弹窗(用户点击即可关闭), 避免批量静默失败后提示消失。
        if (shared.hasFailures) {
            JobProgressPopup.shared = null;
            return;
        }
        Zotero.Promise.delay(8000).then(() => {
            if (
                JobProgressPopup.shared !== shared ||
                JobProgressPopup.shared.closeToken !== token ||
                JobProgressPopup.shared.batches > 0
            ) {
                return;
            }
            try {
                JobProgressPopup.shared.window?.close();
            } catch (error) {
                ztoolkit.log("关闭进度窗口失败:", error);
            }
            JobProgressPopup.shared = null;
        });
    }
}
