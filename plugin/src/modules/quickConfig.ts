import { config } from "../../package.json";
import { getString } from "../utils/locale";
import { getPref, setPref } from "../utils/prefs";
import { isWindowAlive } from "../utils/window";
import type { LLMApiData } from "./llmApiManager";
import {
    excludedOmniService,
    omniApi,
    omniFree,
    omniService,
    omniServiceOptions,
    omniTarget,
    SERVICES_PDF2X,
} from "./omniPaper";
import { PDF2zhHelperFactory } from "./pdf2zhHelper";
import {
    loadLLMApisFromPrefs,
    refreshOpenPrefsPane,
    requestOpenLLMApiEditor,
    setQuickConfigLiveRefresh,
} from "./preferenceScript";
import {
    bindShortcutRecorderInput,
    formatShortcutForDisplay,
    isMacPlatform,
    matchesShortcutEvent,
    normalizeShortcutSetting,
} from "./quickConfigShortcut";
import {
    wenyiExportOptions,
    wenyiPipelineOptions,
    wenyiPromptGenre,
} from "./wenyiConfig";

const SERVICES_PDF1X: ReadonlyArray<[string, string]> = [
    ["bing", "Bing"],
    ["google", "Google"],
    ["deepseek", "DeepSeek"],
    ["openai", "OpenAI"],
    ["gemini", "Gemini"],
    ["silicon", "SiliconFlow"],
    ["zhipu", "Zhipu"],
    ["qwen-mt", "Qwen-MT"],
    ["modelscope", "ModelScope"],
    ["openailiked", "OpenAI-compatible"],
    ["grok", "Grok"],
    ["groq", "Groq"],
    ["ollama", "Ollama"],
    ["xinference", "XInference"],
    ["anythingllm", "AnythingLLM"],
    ["dify", "Dify"],
    ["deepl", "DeepL"],
    ["tencent", "Tencent"],
    ["argos", "Argos"],
    ["azure-openai", "Azure OpenAI"],
    ["azure", "Azure"],
];

const NO_KEY_SERVICES = new Set([
    "hymt-local",
    "hybrid-free",
    "index-translate",
    "siliconflowfree",
    "bing-edge",
    "bing",
    "google",
    "argos",
    "ollama",
    "xinference",
    "claudecode",
]);

const COMMON_LANGUAGES: ReadonlyArray<[string, string]> = [
    ["en", "English (en)"],
    ["zh-CN", "简体中文 (zh-CN)"],
    ["zh-TW", "繁體中文 (zh-TW)"],
    ["ja", "日本語 (ja)"],
    ["ko", "한국어 (ko)"],
    ["fr", "Français (fr)"],
    ["de", "Deutsch (de)"],
    ["es", "Español (es)"],
    ["ru", "Русский (ru)"],
    ["pt-BR", "Português (pt-BR)"],
    ["it", "Italiano (it)"],
];

const OMNI_LANGUAGES: ReadonlyArray<[string, string]> = [
    ["zh-CN", "简体中文 (zh-CN)"],
    ["zh-TW", "繁體中文 (zh-TW)"],
    ["en", "English (en)"],
    ["fr", "Français (fr)"],
    ["de", "Deutsch (de)"],
    ["es", "Español (es)"],
    ["ja", "日本語 (ja)"],
    ["ko", "한국어 (ko)"],
    ["it", "Italiano (it)"],
    ["pt", "Português (pt)"],
    ["pt-BR", "Português (Brasil) (pt-BR)"],
    ["nl", "Nederlands (nl)"],
    ["sv", "Svenska (sv)"],
];

function matchesReaderWindow(reader: any, candidateWin: Window): boolean {
    if (!reader || !candidateWin) return false;
    if (reader._iframeWindow === candidateWin) return true;
    const internal = reader._internalReader;
    if (internal?._primaryView?._iframeWindow === candidateWin) return true;
    if (internal?._secondaryView?._iframeWindow === candidateWin) return true;
    if (!reader.tabID && reader._window === candidateWin) return true;
    return false;
}

export function resolveQuickTargetItems(sourceWin?: Window): Zotero.Item[] {
    try {
        const candidateWin =
            sourceWin ??
            ((globalThis as any).Services?.focus?.activeWindow as
                | Window
                | undefined);
        const readers = (Zotero as any).Reader?._readers;
        if (candidateWin && Array.isArray(readers)) {
            const matched = readers.find((r: any) =>
                matchesReaderWindow(r, candidateWin),
            );
            if (typeof matched?.itemID === "number") {
                const matchedItem = Zotero.Items.get(matched.itemID);
                if (matchedItem) return [matchedItem];
            }
        }
    } catch {
        // Continue to tab / ZoteroPane resolution
    }
    try {
        const tabs = ztoolkit.getGlobal("Zotero_Tabs") as any;
        const selectedTabId = tabs?.selectedID;
        if (
            selectedTabId &&
            selectedTabId !== "library" &&
            typeof (Zotero as any).Reader?.getByTabID === "function"
        ) {
            const reader = (Zotero as any).Reader.getByTabID(selectedTabId);
            const itemID = reader?.itemID;
            if (typeof itemID === "number") {
                const readerItem = Zotero.Items.get(itemID);
                if (readerItem) return [readerItem];
            }
        }
    } catch {
        // Fall back to main ZoteroPane selection
    }
    try {
        const pane = ztoolkit.getGlobal("ZoteroPane");
        const selected = pane?.getSelectedItems?.();
        return Array.isArray(selected) ? selected : [];
    } catch {
        return [];
    }
}

export function openFullPdf2zhPreferences(): void {
    try {
        const internal = (Zotero as any)?.Utilities?.Internal;
        if (typeof internal?.openPreferences === "function") {
            internal.openPreferences("zotero-prefpane-pdf2zh");
            return;
        }
    } catch (error) {
        ztoolkit.log("Failed to open PDF2zh preferences pane:", error);
    }
}

export class QuickConfigManager {
    private static activeDialog?: Window;
    private static refreshActiveDialog: ((sourceWin?: Window) => void) | null =
        null;
    private static readonly windowListeners = new Map<
        Window,
        (event: KeyboardEvent) => void
    >();
    private static readerHookRegistered = false;

    static registerWindowShortcut(win: Window): void {
        if (
            !win ||
            typeof win.addEventListener !== "function" ||
            this.windowListeners.has(win)
        ) {
            return;
        }
        const listener = (event: KeyboardEvent) => {
            if (!addon.data.alive) return;
            if (matchesShortcutEvent(event, getPref("quickConfigShortcut"))) {
                event.preventDefault();
                event.stopPropagation();
                this.openQuickConfigDialog(win);
            }
        };
        win.addEventListener("keydown", listener, true);
        this.windowListeners.set(win, listener);
    }

    static unregisterWindowShortcut(win: Window): void {
        const listener = this.windowListeners.get(win);
        if (listener && typeof win?.removeEventListener === "function") {
            win.removeEventListener("keydown", listener, true);
        }
        this.windowListeners.delete(win);
    }

    static registerReaderShortcuts(): void {
        const readerApi = (Zotero as any)?.Reader;
        if (
            this.readerHookRegistered ||
            typeof readerApi?.registerEventListener !== "function"
        ) {
            return;
        }
        this.readerHookRegistered = true;
        const hookWin = (candidate: Window | undefined) => {
            if (candidate && typeof candidate.addEventListener === "function") {
                this.registerWindowShortcut(candidate);
            }
        };
        const attachReader = (reader: any) => {
            const syncFrames = () => {
                try {
                    if (!reader?.tabID) {
                        hookWin(reader?._window as Window | undefined);
                    }
                    hookWin(reader?._iframeWindow as Window | undefined);
                    const internal = reader?._internalReader;
                    const primary = internal?._primaryView;
                    const secondary = internal?._secondaryView;
                    hookWin(primary?._iframeWindow as Window | undefined);
                    hookWin(secondary?._iframeWindow as Window | undefined);
                    if (primary?.initializedPromise) {
                        void Promise.resolve(primary.initializedPromise)
                            .then(() =>
                                hookWin(
                                    primary?._iframeWindow as
                                        | Window
                                        | undefined,
                                ),
                            )
                            .catch(() => {});
                    }
                    if (secondary?.initializedPromise) {
                        void Promise.resolve(secondary.initializedPromise)
                            .then(() =>
                                hookWin(
                                    secondary?._iframeWindow as
                                        | Window
                                        | undefined,
                                ),
                            )
                            .catch(() => {});
                    }
                } catch {
                    // Ignore uninitialized reader frames
                }
            };
            syncFrames();
            if (reader?._initPromise) {
                void Promise.resolve(reader._initPromise)
                    .then(syncFrames)
                    .catch(() => {});
            }
        };
        try {
            readerApi.registerEventListener(
                "renderToolbar",
                (event: { reader?: unknown }) => attachReader(event?.reader),
                addon.data.config.addonID,
            );
            if (Array.isArray(readerApi._readers)) {
                for (const reader of readerApi._readers) {
                    attachReader(reader);
                }
            }
        } catch {
            // Reader listener registration is optional
        }
    }

    static unregisterAll(): void {
        for (const [win, listener] of this.windowListeners.entries()) {
            try {
                if (typeof win?.removeEventListener === "function") {
                    win.removeEventListener("keydown", listener, true);
                }
            } catch {
                // Window may already be closed
            }
        }
        this.windowListeners.clear();
        this.readerHookRegistered = false;
        try {
            if (isWindowAlive(this.activeDialog)) {
                this.activeDialog?.close();
            }
        } catch {
            // Ignore already-closed dialog
        }
        this.activeDialog = undefined;
        this.refreshActiveDialog = null;
        setQuickConfigLiveRefresh?.(null);
    }

    static openQuickConfigDialog(sourceWin?: Window): Window | null {
        if (isWindowAlive(this.activeDialog)) {
            this.refreshActiveDialog?.(sourceWin);
            this.activeDialog!.focus();
            return this.activeDialog!;
        }
        const mainWin = Zotero.getMainWindow?.();
        if (!mainWin || typeof mainWin.openDialog !== "function") {
            return null;
        }
        const snapshotItems = resolveQuickTargetItems(sourceWin);
        const windowArgs = {
            mount: (dialogWin: Window) => {
                this.mountDialog(dialogWin, snapshotItems);
            },
        };
        const dialogWin = mainWin.openDialog(
            `chrome://${config.addonRef}/content/quickConfig.xhtml`,
            `${config.addonRef}-quickConfig`,
            "chrome,centerscreen,resizable,dialog=no,width=530,height=535",
            windowArgs,
        );
        if (dialogWin) {
            this.activeDialog = dialogWin;
            dialogWin.addEventListener?.(
                "unload",
                () => {
                    if (this.activeDialog === dialogWin) {
                        this.activeDialog = undefined;
                        this.refreshActiveDialog = null;
                        setQuickConfigLiveRefresh?.(null);
                    }
                },
                { once: true },
            );
        }
        return dialogWin;
    }

    static mountDialog(
        win: Window,
        initialItems: Zotero.Item[] = resolveQuickTargetItems(),
    ): void {
        const doc = win.document;
        const isMac = isMacPlatform();
        const t = (key: string, args?: Record<string, unknown>) =>
            args ? getString(key, { args }) : getString(key);

        const byId = <T extends HTMLElement = HTMLElement>(id: string) =>
            doc.getElementById(id) as T;

        byId("qc-window-title").textContent = t("quick-config-title");
        byId("qc-heading").textContent = t("quick-config-title");
        byId("lbl-engine").textContent = t("quick-label-engine");
        byId("lbl-service").textContent = t("quick-label-service");
        byId("lbl-source-lang").textContent = t("quick-label-source-lang");
        byId("lbl-target-lang").textContent = t("quick-label-target-lang");
        byId("lbl-output-pdf").textContent = t("quick-label-output");
        byId("lbl-mono").textContent = t("quick-label-mono");
        byId("lbl-mono-open").textContent = t("quick-label-open");
        byId("lbl-dual").textContent = t("quick-label-dual");
        byId("lbl-dual-open").textContent = t("quick-label-open");
        byId("lbl-dual-mode").textContent = t("quick-label-dual-mode");
        byId("opt-dual-lr").textContent = t("quick-dual-lr");
        byId("opt-dual-tb").textContent = t("quick-dual-tb");
        byId("lbl-skip-refs").textContent = t("quick-label-skip-refs");
        byId("lbl-table-text").textContent = t("quick-label-table-text");
        byId("lbl-ignore-cache").textContent = t("quick-label-ignore-cache");
        byId("lbl-omni-font").textContent = t("quick-omni-font");
        byId("opt-omni-serif").textContent = t("quick-omni-serif");
        byId("opt-omni-sans").textContent = t("quick-omni-sans");
        byId("opt-omni-kai").textContent = t("quick-omni-kai");
        byId("lbl-omni-bilingual").textContent = t("quick-omni-bilingual");
        byId("lbl-omni-open").textContent = t("quick-label-open");
        byId("lbl-wenyi-genre").textContent = t("quick-label-wenyi-genre");
        byId("opt-wenyi-academic").textContent = t("quick-wenyi-academic");
        byId("opt-wenyi-literary").textContent = t("quick-wenyi-literary");
        byId("lbl-wenyi-mono").textContent = t("quick-label-mono");
        byId("lbl-wenyi-mono-open").textContent = t("quick-label-open");
        byId("lbl-wenyi-dual").textContent = t("quick-label-dual");
        byId("lbl-wenyi-dual-open").textContent = t("quick-label-open");
        byId("lbl-wenyi-book").textContent = t("quick-wenyi-book");
        byId("lbl-wenyi-three").textContent = t("quick-wenyi-three");
        byId("lbl-wenyi-polish").textContent = t("quick-wenyi-polish");
        byId("lbl-shortcut").textContent = t("quick-label-shortcut");
        byId("qc-shortcut-reset").textContent = t("quick-shortcut-reset");
        byId("qc-shortcut-clear").textContent = t("quick-shortcut-clear");
        byId("qc-manage-api").textContent = t("quick-manage-api");
        byId("qc-open-prefs").textContent = t("quick-open-full-settings");
        byId("qc-cancel").textContent = t("quick-btn-cancel");
        byId("qc-save").textContent = t("quick-btn-save");
        byId("qc-save-translate").textContent = t("quick-btn-save-translate");

        loadLLMApisFromPrefs();
        const getApis = (): LLMApiData[] =>
            Array.from(addon.data.llmApis?.map.values() || []);

        let currentItems = initialItems;
        const engineEl = byId<HTMLSelectElement>("qc-engine");
        const serviceEl = byId<HTMLSelectElement>("qc-service");
        const srcLangEl = byId<HTMLSelectElement>("qc-source-lang");
        const tgtLangEl = byId<HTMLSelectElement>("qc-target-lang");
        const monoEl = byId<HTMLInputElement>("qc-mono");
        const monoOpenEl = byId<HTMLInputElement>("qc-mono-open");
        const dualEl = byId<HTMLInputElement>("qc-dual");
        const dualOpenEl = byId<HTMLInputElement>("qc-dual-open");
        const dualModeEl = byId<HTMLSelectElement>("qc-dual-mode");
        const skipRefsEl = byId<HTMLInputElement>("qc-skip-refs");
        const tableTextEl = byId<HTMLInputElement>("qc-table-text");
        const ignoreCacheEl = byId<HTMLInputElement>("qc-ignore-cache");
        const omniFontEl = byId<HTMLSelectElement>("qc-omni-font");
        const omniBilingualEl = byId<HTMLInputElement>("qc-omni-bilingual");
        const omniOpenEl = byId<HTMLInputElement>("qc-omni-open");
        const normalizeOmniFont = (v: unknown): "serif" | "sans" | "kai" =>
            v === "sans" ? "sans" : v === "kai" ? "kai" : "serif";
        const wenyiGenreEl = byId<HTMLSelectElement>("qc-wenyi-genre");
        const wenyiMonoEl = byId<HTMLInputElement>("qc-wenyi-mono");
        const wenyiMonoOpenEl = byId<HTMLInputElement>("qc-wenyi-mono-open");
        const wenyiDualEl = byId<HTMLInputElement>("qc-wenyi-dual");
        const wenyiDualOpenEl = byId<HTMLInputElement>("qc-wenyi-dual-open");
        const wenyiBookEl = byId<HTMLInputElement>("qc-wenyi-book");
        const wenyiThreeEl = byId<HTMLInputElement>("qc-wenyi-three");
        const wenyiPolishEl = byId<HTMLInputElement>("qc-wenyi-polish");
        const saveTranslateBtn = byId<HTMLButtonElement>("qc-save-translate");

        // Draft per-engine service selections so switching engines inside the popup preserves each choice
        const draftServices: Record<string, string> = {
            pdf2zh_next: String(getPref("next_service") || "siliconflowfree"),
            pdf2zh: String(getPref("service") || "bing"),
            omni_paper: String(getPref("omniService") || ""),
            wenyi: "deepseek",
        };
        let draftShortcut = normalizeShortcutSetting(
            getPref("quickConfigShortcut"),
        );

        const updateShortcutBadge = () => {
            const label = formatShortcutForDisplay(draftShortcut, isMac);
            byId("qc-shortcut-badge").textContent =
                label || t("quick-shortcut-disabled");
        };

        const renderShortcutInput = bindShortcutRecorderInput({
            input: byId<HTMLInputElement>("qc-shortcut-input"),
            resetBtn: byId("qc-shortcut-reset"),
            clearBtn: byId("qc-shortcut-clear"),
            isMac,
            getText: t,
            getValue: () => draftShortcut,
            setValue: (next) => {
                draftShortcut = normalizeShortcutSetting(next);
                setPref("quickConfigShortcut", draftShortcut);
                updateShortcutBadge();
                refreshOpenPrefsPane?.();
            },
        });
        updateShortcutBadge();

        const populateSelect = (
            select: HTMLSelectElement,
            entries: ReadonlyArray<[string, string]>,
            selected: string,
        ) => {
            select.replaceChildren();
            const seen = new Set<string>();
            for (const [val, label] of entries) {
                if (seen.has(val)) continue;
                seen.add(val);
                const opt = doc.createElementNS(
                    "http://www.w3.org/1999/xhtml",
                    "option",
                ) as HTMLOptionElement;
                opt.value = val;
                opt.textContent = label;
                select.appendChild(opt);
            }
            if (
                select === serviceEl &&
                engineEl.value === "omni_paper" &&
                excludedOmniService(selected)
            ) {
                select.value = selected; // No selection until the user chooses a replacement.
                return;
            }
            if (selected && !seen.has(selected)) {
                const customOpt = doc.createElementNS(
                    "http://www.w3.org/1999/xhtml",
                    "option",
                ) as HTMLOptionElement;
                customOpt.value = selected;
                customOpt.textContent = selected;
                select.appendChild(customOpt);
            }
            select.value = selected;
        };

        const refreshSelectionBanner = () => {
            const bar = byId("qc-target-summary");
            if (!currentItems.length) {
                bar.textContent = t("quick-selection-none");
                bar.setAttribute("data-has-items", "false");
                saveTranslateBtn.disabled = true;
            } else if (currentItems.length === 1) {
                const item = currentItems[0];
                const parent =
                    item.isAttachment?.() && item.parentItemID
                        ? Zotero.Items.get(item.parentItemID)
                        : item;
                const title =
                    String(parent?.getField?.("title") || "").trim() ||
                    String(item?.getField?.("title") || "").trim() ||
                    "#1";
                bar.textContent = t("quick-selection-single", { title });
                bar.setAttribute("data-has-items", "true");
                saveTranslateBtn.disabled = false;
            } else {
                bar.textContent = t("quick-selection-multiple", {
                    count: currentItems.length,
                });
                bar.setAttribute("data-has-items", "true");
                saveTranslateBtn.disabled = false;
            }
        };

        const refreshServiceAndStatus = () => {
            const engine = engineEl.value;
            const apis = getApis();
            if (engine === "wenyi") {
                populateSelect(
                    serviceEl,
                    [["deepseek", "DeepSeek"]],
                    "deepseek",
                );
                serviceEl.disabled = true;
            } else if (engine === "omni_paper") {
                serviceEl.disabled = false;
                const opts = omniServiceOptions(
                    apis,
                    t("omni-auto"),
                    t("omni-local"),
                    [draftServices.pdf2zh_next],
                    t("omni-choose-service"),
                );
                populateSelect(serviceEl, opts, draftServices.omni_paper);
            } else {
                serviceEl.disabled = false;
                const base =
                    engine === "pdf2zh"
                        ? [...SERVICES_PDF1X]
                        : [...SERVICES_PDF2X];
                const existing = new Set(base.map(([k]) => k));
                for (const api of apis) {
                    if (
                        api.apiType === "openai-compatible" &&
                        !existing.has(api.service)
                    ) {
                        base.push([api.service, api.service]);
                        existing.add(api.service);
                    }
                }
                const currentSvc =
                    draftServices[engine] === "bing-edge"
                        ? "bing"
                        : draftServices[engine];
                populateSelect(serviceEl, base, currentSvc);
            }

            // Update API status pill
            const statusBox = byId("qc-api-status");
            const statusText = byId("qc-api-status-text");
            if (engine === "omni_paper") {
                const resolved = omniService(apis, draftServices.omni_paper, [
                    draftServices.pdf2zh_next,
                ]);
                if (resolved) {
                    const resolvedModel =
                        omniApi(resolved)?.model ||
                        resolved.model ||
                        resolved.service;
                    statusBox.setAttribute("data-state", "ok");
                    statusText.textContent =
                        resolved.service === "hymt-local" ||
                        omniFree.has(resolved.service)
                            ? t("quick-status-nokey")
                            : t("quick-status-ready", {
                                  model:
                                      resolved.service === "tencent"
                                          ? "Tencent"
                                          : resolvedModel,
                              });
                } else {
                    statusBox.setAttribute("data-state", "warn");
                    const route =
                        draftServices.omni_paper || draftServices.pdf2zh_next;
                    statusText.textContent = t(
                        !route || excludedOmniService(route)
                            ? "omni-choose-service"
                            : "quick-status-missing",
                    );
                }
            } else {
                const svc =
                    engine === "wenyi" ? "deepseek" : serviceEl.value || "";
                const svcLower = svc.toLowerCase();
                if (
                    engine === "pdf2zh_next" &&
                    svcLower === "hybrid-free" &&
                    getPref("poolEnableFlash") === true &&
                    !apis.some(
                        (a) =>
                            a.activate &&
                            a.service === "zhipu" &&
                            a.apiType !== "openai-compatible" &&
                            Boolean(a.apiKey?.trim()),
                    )
                ) {
                    statusBox.setAttribute("data-state", "warn");
                    statusText.textContent = t("pool-key-required");
                } else if (NO_KEY_SERVICES.has(svcLower)) {
                    statusBox.setAttribute("data-state", "ok");
                    statusText.textContent = t("quick-status-nokey");
                } else {
                    const active = apis.find(
                        (a) => a.activate && a.service === svc,
                    );
                    const needsExplicitModel =
                        svc === "opencode-go" ||
                        svc === "openailiked" ||
                        active?.apiType === "openai-compatible";
                    const hasRequiredModel =
                        !needsExplicitModel || Boolean(active?.model?.trim());
                    if (active?.apiKey?.trim() && hasRequiredModel) {
                        statusBox.setAttribute("data-state", "ok");
                        statusText.textContent = t("quick-status-ready", {
                            model: active.model?.trim() || svc,
                        });
                    } else {
                        statusBox.setAttribute("data-state", "warn");
                        statusText.textContent = t("quick-status-missing");
                    }
                }
            }
        };

        const refreshTargetLanguages = (preserveValue?: string) => {
            const currentTgt =
                preserveValue ||
                tgtLangEl.value ||
                String(getPref("targetLang") || "zh-CN");
            if (engineEl.value === "omni_paper") {
                const normalizedOmni = omniTarget(currentTgt) || currentTgt;
                populateSelect(
                    tgtLangEl,
                    omniTarget(currentTgt)
                        ? OMNI_LANGUAGES
                        : [...OMNI_LANGUAGES, [currentTgt, currentTgt]],
                    normalizedOmni,
                );
            } else {
                populateSelect(tgtLangEl, COMMON_LANGUAGES, currentTgt);
            }
        };

        const syncEngineCards = () => {
            const engine = engineEl.value;
            byId("qc-options-pdf").hidden = engine === "wenyi";
            byId("qc-next-extras").hidden =
                engine !== "pdf2zh_next" && engine !== "omni_paper";
            byId("qc-refs-row").hidden = byId("qc-next-extras").hidden;
            byId("qc-table-row").hidden = byId("qc-next-extras").hidden;
            byId("qc-options-omni").hidden = engine !== "omni_paper";
            byId("qc-options-wenyi").hidden = engine !== "wenyi";
            refreshServiceAndStatus();
            refreshTargetLanguages();
            try {
                (win as any).sizeToContent?.();
            } catch {
                // Optional window auto-sizing
            }
        };

        // Load initial preference values
        const initialEngine = String(getPref("engine") || "pdf2zh_next");
        engineEl.value = [
            "pdf2zh_next",
            "omni_paper",
            "wenyi",
            "pdf2zh",
        ].includes(initialEngine)
            ? initialEngine
            : "pdf2zh_next";

        populateSelect(
            srcLangEl,
            COMMON_LANGUAGES,
            String(getPref("sourceLang") || "en"),
        );
        refreshTargetLanguages(String(getPref("targetLang") || "zh-CN"));

        const isTrue = (v: unknown) => PDF2zhHelperFactory.isTrue(v as any);
        monoEl.checked = isTrue(getPref("mono"));
        monoOpenEl.checked = isTrue(getPref("mono-open"));
        dualEl.checked = isTrue(getPref("dual"));
        dualOpenEl.checked = isTrue(getPref("dual-open"));
        dualModeEl.value =
            String(getPref("dualMode") || "LR") === "TB" ? "TB" : "LR";
        skipRefsEl.checked = getPref("skipReferences") === true;
        tableTextEl.checked = isTrue(getPref("translateTableText"));
        ignoreCacheEl.checked = getPref("ignoreCache") === true;

        omniFontEl.value = normalizeOmniFont(getPref("omniFont"));
        omniBilingualEl.checked = getPref("omniBilingual") === true;
        omniOpenEl.checked = isTrue(getPref("bilingual-open"));

        wenyiGenreEl.value = wenyiPromptGenre(getPref);
        const wenyiOut = wenyiExportOptions(getPref);
        wenyiMonoEl.checked = wenyiOut.mono;
        wenyiMonoOpenEl.checked = isTrue(getPref("mono-open"));
        wenyiDualEl.checked = wenyiOut.bilingual;
        wenyiDualOpenEl.checked = isTrue(getPref("dual-open"));
        const wenyiPipe = wenyiPipelineOptions(getPref);
        wenyiBookEl.checked = wenyiPipe.book_understanding === true;
        wenyiThreeEl.checked =
            wenyiPipe.translation_mode === "three_draft_synthesis";
        wenyiPolishEl.checked =
            wenyiThreeEl.checked || wenyiPipe.polish === true;
        wenyiPolishEl.disabled = wenyiThreeEl.checked;

        wenyiThreeEl.addEventListener("change", () => {
            if (wenyiThreeEl.checked) {
                wenyiPolishEl.checked = true;
                wenyiPolishEl.disabled = true;
            } else {
                wenyiPolishEl.disabled = false;
                wenyiPolishEl.checked =
                    wenyiPipelineOptions((k) =>
                        k === "wenyi.translation_mode"
                            ? "standard"
                            : getPref(k),
                    ).polish === true;
            }
        });

        // Keep shared checkboxes synced when switching engine tabs inside the popup
        monoOpenEl.addEventListener("change", () => {
            wenyiMonoOpenEl.checked = monoOpenEl.checked;
        });
        wenyiMonoOpenEl.addEventListener("change", () => {
            monoOpenEl.checked = wenyiMonoOpenEl.checked;
        });
        dualOpenEl.addEventListener("change", () => {
            wenyiDualOpenEl.checked = dualOpenEl.checked;
        });
        wenyiDualOpenEl.addEventListener("change", () => {
            dualOpenEl.checked = wenyiDualOpenEl.checked;
        });
        engineEl.addEventListener("change", () => {
            syncEngineCards();
        });
        serviceEl.addEventListener("change", () => {
            const eng = engineEl.value;
            if (eng !== "wenyi") {
                draftServices[eng] = serviceEl.value;
            }
            refreshServiceAndStatus();
        });

        const saveDraftToPrefs = (validateOutputs = true): boolean => {
            const eng = engineEl.value;
            if (
                validateOutputs &&
                (eng === "pdf2zh_next" ||
                    eng === "pdf2zh" ||
                    eng === "omni_paper") &&
                !(eng === "omni_paper" && omniBilingualEl.checked) &&
                !monoEl.checked &&
                !dualEl.checked &&
                !isTrue(getPref("mono-cut")) &&
                !isTrue(getPref("dual-cut")) &&
                !isTrue(getPref("crop-compare")) &&
                !isTrue(getPref("compare"))
            ) {
                win.alert?.(t("operation-error-no-output-selected"));
                return false;
            }
            if (
                validateOutputs &&
                eng === "wenyi" &&
                !wenyiMonoEl.checked &&
                !wenyiDualEl.checked
            ) {
                win.alert?.(t("operation-error-no-output-selected"));
                return false;
            }

            setPref("engine", eng);
            setPref("engineSelect", eng);
            setPref("next_service", draftServices.pdf2zh_next);
            setPref("next_serviceSelect", draftServices.pdf2zh_next);
            setPref("service", draftServices.pdf2zh);
            setPref("serviceSelect", draftServices.pdf2zh);
            setPref("omniService", draftServices.omni_paper);
            setPref("sourceLang", srcLangEl.value);
            setPref("sourceLangSelect", srcLangEl.value);
            setPref("targetLang", tgtLangEl.value);
            setPref("targetLangSelect", tgtLangEl.value);
            setPref("quickConfigShortcut", draftShortcut);

            if (eng === "omni_paper") {
                setPref("omniFont", normalizeOmniFont(omniFontEl.value));
                setPref("omniBilingual", omniBilingualEl.checked);
                setPref("bilingual-open", omniOpenEl.checked);
            }
            if (eng === "wenyi") {
                setPref("wenyi.prompt_genre", wenyiGenreEl.value);
                setPref("wenyi.mono", String(wenyiMonoEl.checked));
                setPref("wenyi.bilingual", String(wenyiDualEl.checked));
                setPref(
                    "wenyi.book_understanding",
                    String(wenyiBookEl.checked),
                );
                setPref(
                    "wenyi.translation_mode",
                    wenyiThreeEl.checked ? "three_draft_synthesis" : "standard",
                );
                if (!wenyiThreeEl.checked) {
                    setPref("wenyi.polish", String(wenyiPolishEl.checked));
                }
                setPref("mono-open", wenyiMonoOpenEl.checked);
                setPref("dual-open", wenyiDualOpenEl.checked);
            } else {
                setPref("mono", monoEl.checked);
                setPref("mono-open", monoOpenEl.checked);
                setPref("dual", dualEl.checked);
                setPref("dual-open", dualOpenEl.checked);
                setPref("dualMode", dualModeEl.value);
                if (eng === "pdf2zh_next" || eng === "omni_paper") {
                    setPref("skipReferences", skipRefsEl.checked);
                    setPref("translateTableText", tableTextEl.checked);
                    setPref("ignoreCache", ignoreCacheEl.checked);
                }
            }
            refreshOpenPrefsPane?.();
            return true;
        };

        byId("qc-manage-api").addEventListener("click", () => {
            const targetService =
                engineEl.value === "wenyi"
                    ? "deepseek"
                    : engineEl.value === "omni_paper"
                      ? serviceEl.value || draftServices.pdf2zh_next
                      : serviceEl.value;
            saveDraftToPrefs(false);
            win.close();
            if (typeof requestOpenLLMApiEditor === "function") {
                requestOpenLLMApiEditor(targetService);
            }
            openFullPdf2zhPreferences();
        });
        byId("qc-open-prefs").addEventListener("click", () => {
            saveDraftToPrefs(false);
            win.close();
            openFullPdf2zhPreferences();
        });
        byId("qc-cancel").addEventListener("click", () => {
            win.close();
        });
        byId("qc-save").addEventListener("click", () => {
            if (!saveDraftToPrefs()) return;
            win.close();
        });
        saveTranslateBtn.addEventListener("click", () => {
            if (!saveDraftToPrefs()) return;
            const targets = currentItems.slice();
            win.close();
            if (targets.length) {
                void PDF2zhHelperFactory.processWorker(
                    "translate",
                    false,
                    targets,
                );
            }
        });

        win.addEventListener("keydown", (event: KeyboardEvent) => {
            if (event.defaultPrevented || event.isComposing) return;
            if (doc.activeElement?.id === "qc-shortcut-input") return;
            if (event.key === "Escape") {
                event.preventDefault();
                win.close();
            } else if (
                event.key === "Enter" &&
                (event.metaKey || event.ctrlKey)
            ) {
                event.preventDefault();
                if (!saveTranslateBtn.disabled) {
                    saveTranslateBtn.click();
                } else {
                    byId("qc-save").click();
                }
            }
        });

        const focusInitialControl = () => {
            if (!saveTranslateBtn.disabled) {
                saveTranslateBtn.focus();
            } else {
                engineEl.focus();
            }
        };

        const syncFromPrefsChange = () => {
            if (!isWindowAlive(win)) return;
            loadLLMApisFromPrefs();
            draftShortcut = normalizeShortcutSetting(
                getPref("quickConfigShortcut"),
            );
            omniFontEl.value = normalizeOmniFont(getPref("omniFont"));
            omniBilingualEl.checked = getPref("omniBilingual") === true;
            omniOpenEl.checked = isTrue(getPref("bilingual-open"));
            renderShortcutInput();
            updateShortcutBadge();
            refreshServiceAndStatus();
        };
        setQuickConfigLiveRefresh?.(syncFromPrefsChange);

        this.refreshActiveDialog = (sourceWin?: Window) => {
            loadLLMApisFromPrefs();
            currentItems = resolveQuickTargetItems(sourceWin);
            draftShortcut = normalizeShortcutSetting(
                getPref("quickConfigShortcut"),
            );
            omniFontEl.value = normalizeOmniFont(getPref("omniFont"));
            omniBilingualEl.checked = getPref("omniBilingual") === true;
            omniOpenEl.checked = isTrue(getPref("bilingual-open"));
            renderShortcutInput();
            updateShortcutBadge();
            refreshSelectionBanner();
            refreshServiceAndStatus();
            if (
                !doc.activeElement ||
                (doc.activeElement as HTMLButtonElement).disabled
            ) {
                focusInitialControl();
            }
        };

        refreshSelectionBanner();
        syncEngineCards();
        focusInitialControl();
    }
}
