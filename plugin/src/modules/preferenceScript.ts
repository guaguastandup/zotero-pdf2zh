import { normalizeRenameStyle, titlePrefixOf } from "./pdf2zhTitleFormat";
import { config, version as pluginVersion } from "../../package.json";
import { setPref, getPref } from "../utils/prefs";
import {
    llmApiManager,
    LLMApiData,
    emptyLLMApi,
    formatExtraDataForDisplay,
} from "./llmApiManager";
import axios from "axios";
import {
    findOmniPair,
    omniApi,
    excludedOmniService,
    omniServiceOptions,
    omniBase,
    omniService,
    type OmniPair,
} from "./omniPaper";
import {
    wenyiExportOptions,
    wenyiPipelineOptions,
    wenyiPromptGenre,
} from "./wenyiConfig";
import { getString } from "../utils/locale";
import { readGlossaryFile } from "./pdf2zhGlossary";
import {
    componentStatus,
    serverUpdateHint,
    readLegacyComponents,
    type ServerHealthResult,
    probeServerHealth,
    isLocalServerUrl,
    discoverLocalServerHealth,
    errorMessage,
    formatServerRequestError,
    normalizeServerAddress,
    readLocalPortDiscoveryFile,
    resolveUserHomeCandidates,
    showActionableErrorDialog,
} from "./pdf2zhServerErrors";
import {
    bindShortcutRecorderInput,
    formatShortcutForDisplay,
    normalizeShortcutSetting,
} from "./quickConfigShortcut";

export function maskApiKeyForDisplay(apiKey?: string): string {
    const trimmed = String(apiKey ?? "").trim();
    if (!trimmed) return "";
    if (trimmed.length <= 4) return "****";
    if (trimmed.length <= 8) {
        return `${trimmed[0]}****${trimmed.slice(-2)}`;
    }
    if (trimmed.startsWith("sk-") && trimmed.length >= 10) {
        return `sk-****${trimmed.slice(-4)}`;
    }
    return `${trimmed.slice(0, 3)}****${trimmed.slice(-4)}`;
}

const initializedPanes = new WeakSet<Element>();
let renderPrefsShortcut: (() => void) | undefined;
let notifyOpenQuickConfig: (() => void) | null = null;
let pendingEditorService: string | null = null;

const NON_EDITOR_SERVICES = new Set([
    "hymt-local",
    "hybrid-free",
    "index-translate",
    "siliconflowfree",
    "bing-edge",
    "bing",
    "google",
    "argos",
]);

export function resolveDefaultEditorService(preferredService?: string): string {
    const candidate = String(preferredService ?? "").trim();
    if (
        candidate.toLowerCase() === "hybrid-free" &&
        getPref("poolEnableFlash") === true
    ) {
        return "zhipu";
    }
    if (candidate && !NON_EDITOR_SERVICES.has(candidate.toLowerCase())) {
        return candidate;
    }
    const engine = String(getPref("engine") || "pdf2zh_next");
    if (engine === "wenyi") return "deepseek";
    if (engine === "omni_paper") {
        for (const raw of [
            getPref("omniService"),
            getPref("next_service"),
            getPref("service"),
        ]) {
            const val = String(raw || "").trim();
            if (
                val.toLowerCase() === "hybrid-free" &&
                getPref("poolEnableFlash") === true
            ) {
                return "zhipu";
            }
            if (val && !NON_EDITOR_SERVICES.has(val.toLowerCase())) {
                return val;
            }
        }
        return "deepseek";
    }
    const svc = String(
        getPref(engine === "pdf2zh" ? "service" : "next_service") || "",
    ).trim();
    if (
        svc.toLowerCase() === "hybrid-free" &&
        getPref("poolEnableFlash") === true
    ) {
        return "zhipu";
    }
    if (svc && !NON_EDITOR_SERVICES.has(svc.toLowerCase())) {
        return svc;
    }
    return "openai";
}

export async function openLLMApiEditorForService(
    preferredService?: string,
): Promise<boolean> {
    const target = resolveDefaultEditorService(preferredService);
    const doc = addon.data?.prefs?.window?.document;
    const manager = doc?.getElementById(
        "pdf2zh-api-management",
    ) as HTMLDetailsElement | null;
    if (manager && !manager.open) manager.open = true;
    const container = doc?.getElementById(
        `zotero-prefpane-${config.addonRef}-llmapi-table-container`,
    ) as HTMLElement | null;
    container?.scrollIntoView?.({ behavior: "smooth", block: "center" });
    const apis = Array.from(addon.data?.llmApis?.map.values() || []);
    const existing =
        apis.find((a) => a.activate && a.service === target) ??
        apis.find((a) => a.service === target);
    if (existing?.key) {
        return openLLMApiEditDialog(existing.key);
    }
    return openLLMApiEditDialog(undefined, target);
}

export function requestOpenLLMApiEditor(preferredService?: string): void {
    const target = resolveDefaultEditorService(preferredService);
    if (isPrefsWindowOpen(addon.data?.prefs?.window)) {
        pendingEditorService = null;
        void openLLMApiEditorForService(target);
    } else {
        pendingEditorService = target;
    }
}

export function setQuickConfigLiveRefresh(fn: (() => void) | null): void {
    notifyOpenQuickConfig = fn;
}

function isPrefsWindowOpen(win?: Window): win is Window {
    if (!win) return false;
    try {
        if (
            typeof Components !== "undefined" &&
            Components?.utils?.isDeadWrapper?.(win)
        ) {
            return false;
        }
        return !win.closed && Boolean(win.document);
    } catch {
        return false;
    }
}

export async function registerPrefsScripts(_window: Window) {
    const pane = _window.document.getElementById(
        "zotero-prefpane-pdf2zh-load-error",
    );
    if (pane && initializedPanes.has(pane)) return;
    if (pane) initializedPanes.add(pane);
    if (!addon.data.prefs) {
        addon.data.prefs = {
            window: _window,
            columns: [],
            rows: [],
        };
    } else {
        addon.data.prefs.window = _window;
    }
    if (!addon.data.llmApis) {
        addon.data.llmApis = {
            map: new Map<string, LLMApiData>(),
            cachedKeys: [],
        };
    }
    _window.document
        .getElementById(`zotero-prefpane-${config.addonRef}-new_serverip`)
        ?.addEventListener("input", () => {
            ++probeGeneration;
            lastHealth = undefined;
            renderComponents();
        });
    bindPrefEvents();
    initializeEngineConfig();
    try {
        await initTableUI();
    } catch (error) {
        if (pane) initializedPanes.delete(pane);
        throw error;
    }
    if (
        !addon.data.alive ||
        _window.closed ||
        addon.data.prefs?.window !== _window
    )
        return;
    updateServiceConfigHint();
    if (pendingEditorService) {
        const target = pendingEditorService;
        pendingEditorService = null;
        _window.setTimeout(() => {
            if (!_window.closed && addon.data.prefs?.window === _window) {
                void openLLMApiEditorForService(target);
            }
        }, 60);
    }
    void previewComponents(_window);
}

function bindPrefEvents() {
    const { window } = addon.data.prefs ?? {};
    if (!window) return;
    const doc = window.document;
    if (!doc) return;
    bindOmniCache(doc, window);
    renderPrefsShortcut = undefined;
    const shortcutInput = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-quickConfigShortcut`,
    ) as HTMLInputElement | null;
    if (shortcutInput && typeof bindShortcutRecorderInput === "function") {
        renderPrefsShortcut = bindShortcutRecorderInput({
            input: shortcutInput,
            resetBtn: doc.getElementById(
                `zotero-prefpane-${config.addonRef}-quickConfigShortcut-reset`,
            ),
            clearBtn: doc.getElementById(
                `zotero-prefpane-${config.addonRef}-quickConfigShortcut-clear`,
            ),
            getText: (key, args) =>
                args ? getString(key, { args }) : getString(key),
            getValue: () =>
                normalizeShortcutSetting(getPref("quickConfigShortcut")),
            setValue: (next) => {
                setPref("quickConfigShortcut", normalizeShortcutSetting(next));
                notifyOpenQuickConfig?.();
            },
        });
    }
    doc
        .getElementById(`zotero-prefpane-${config.addonRef}-openQuickConfig`)
        ?.addEventListener("click", () => {
            addon.hooks?.onDialogEvents?.("openQuickConfig");
        });
    for (const node of doc.querySelectorAll(".pdf2zh-notice-link")) {
        const link = node as Element;
        if (
            link.getAttribute("href") === "https://zotero-pdf2zh.github.io/" &&
            !/^zh/i.test(Zotero.locale || "")
        ) {
            const url =
                "https://zotero-pdf2zh.github.io/en/guide/settings-reference.html";
            link.setAttribute("href", url);
            link.textContent = url;
        }
        link.addEventListener("click", (event) => {
            event.preventDefault();
            const url = (event.currentTarget as Element | null)?.getAttribute(
                "href",
            );
            if (url && typeof Zotero.launchURL === "function") {
                Zotero.launchURL(url);
            }
        });
    }
    for (const pref of ["service", "next_service"]) {
        for (const suffix of ["", "Select"]) {
            const element = doc.getElementById(
                `zotero-prefpane-${config.addonRef}-${pref}${suffix}`,
            );
            element?.addEventListener(suffix ? "command" : "input", (event) => {
                const value = (event.currentTarget as HTMLInputElement).value;
                setPref(pref, value);
                updateServiceConfigHint();
            });
        }
    }
    doc
        .getElementById(`zotero-prefpane-${config.addonRef}-poolEnableLocal`)
        ?.addEventListener("command", () =>
            window.setTimeout(updateServiceConfigHint, 0),
        );
    doc
        .getElementById(`zotero-prefpane-${config.addonRef}-serviceConfigHint`)
        ?.addEventListener("click", () => {
            void openLLMApiEditorForService(currentApiService());
        });
    const advancedDetails = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-nextOutputAdvanced`,
    ) as HTMLDetailsElement | null;
    if (advancedDetails) {
        advancedDetails.open =
            getPref("noDual") === true ||
            getPref("noMono") === true ||
            getPref("onlyIncludeTranslatedPage") === true;
    }
    const disableGlossary = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-disableGlossary`,
    ) as XUL.Checkbox | null;
    const saveGlossary = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-saveGlossary`,
    ) as XUL.Checkbox | null;
    if (disableGlossary && saveGlossary) {
        // Keep the saved choice for when extraction is enabled again.
        saveGlossary.disabled =
            getPref("disableGlossary")?.toString() !== "false";
        const syncSaveGlossary = () => {
            saveGlossary.disabled = disableGlossary.checked;
        };
        disableGlossary.addEventListener("command", syncSaveGlossary);
        disableGlossary.addEventListener("change", syncSaveGlossary);
    }
    const translateTableCheckbox = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-translateTableText`,
    ) as XUL.Checkbox | null;
    const prettierTableCheckbox = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-prettierTables`,
    ) as XUL.Checkbox | null;
    const forcedOCR = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-ocr`,
    ) as XUL.Checkbox | null;
    const math = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-mathCompatibility`,
    ) as XUL.Checkbox | null;
    const conflict = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-ocrConflict`,
    );
    const syncOptions = (ocr: boolean, tables: boolean) => {
        if (prettierTableCheckbox)
            prettierTableCheckbox.disabled = ocr || !tables;
        if (math) math.disabled = ocr;
        if (conflict) conflict.hidden = !ocr;
    };
    syncOptions(
        getPref("ocr") === true,
        getPref("translateTableText") === true,
    );
    const syncFromUI = () =>
        syncOptions(!!forcedOCR?.checked, !!translateTableCheckbox?.checked);
    for (const control of [translateTableCheckbox, forcedOCR]) {
        control?.addEventListener("command", syncFromUI);
        control?.addEventListener("change", syncFromUI);
    }
    const locale = typeof Zotero !== "undefined" ? Zotero.locale : "en-US";
    let languages: Intl.DisplayNames | undefined;
    try {
        languages = new Intl.DisplayNames([locale || "en-US"], {
            type: "language",
            fallback: "none",
        });
    } catch {
        // Some older hosts lack DisplayNames or expose a non-BCP47 locale.
    }
    for (const id of ["sourceLangSelect", "targetLangSelect"] as const) {
        const menu = doc.querySelector<XUL.MenuList>(
            `#zotero-prefpane-${config.addonRef}-${id}`,
        );
        // The menu is empty in the markup. Fill it once, then select the saved
        // code. A custom code that is not in the list stays in the text field.
        if (!menu || menu.getAttribute("data-pdf2zh-langs") === "ready") {
            continue;
        }
        const pref = id === "sourceLangSelect" ? "sourceLang" : "targetLang";
        const current = String(getPref(pref) ?? "");
        for (const [label, value] of Object.entries(lang_map)) {
            // Labels follow Zotero. The engine still receives its original code.
            let display = label;
            try {
                display = languages?.of(value) || label;
            } catch {
                // Engine-specific language codes may be outside BCP 47.
            }
            menu.appendItem(display, value);
        }
        for (let index = 0; index < menu.itemCount; index++) {
            if (menu.getItemAtIndex(index).value === current) {
                menu.value = current;
                break;
            }
        }
        menu.setAttribute("data-pdf2zh-langs", "ready");
    }
    // ********************* Engine *********************
    doc
        .querySelector(`#zotero-prefpane-${config.addonRef}-engine`)
        ?.addEventListener("change", (e) => {
            const value = (e.target as HTMLInputElement).value;
            if (value) {
                setPref("engine", value);
                handleEngineChange(value);
            }
        });

    const renameStyleSelect = doc.querySelector(
        `#zotero-prefpane-${config.addonRef}-renameStyle`,
    );
    doc
        .querySelector<HTMLInputElement>(
            `#zotero-prefpane-${config.addonRef}-renamePrefixLength`,
        )
        ?.addEventListener("input", () => {
            handleRenameStyleChange(
                String(
                    (renameStyleSelect as XUL.MenuList)?.value ||
                        getPref("renameStyle"),
                ),
            );
        });
    renameStyleSelect?.addEventListener("command", (e) => {
        const value = (e.currentTarget as XUL.MenuList).value;
        if (value) {
            setPref("renameStyle", value);
            handleRenameStyleChange(value);
        }
    });

    doc
        .querySelector(`#zotero-prefpane-${config.addonRef}-engineSelect`)
        ?.addEventListener("command", (e) => {
            const value = (e.currentTarget as XUL.MenuList).value;
            if (value) {
                setPref("engine", value);
                handleEngineChange(value);
            }
        });

    for (const key of ["prompt_genre", "bilingual_order"] as const) {
        doc
            .querySelector(`#zotero-prefpane-${config.addonRef}-wenyi-${key}`)
            ?.addEventListener("command", (event) => {
                setPref(
                    `wenyi.${key}`,
                    (event.currentTarget as XUL.MenuList).value,
                );
            });
    }

    // Keep the existing string preferences instead of using boolean preference bindings.
    for (const key of [
        "book_understanding",
        "translation_mode",
        "polish",
        "review",
        "annotation_alignment",
        "mono",
        "bilingual",
    ] as const) {
        doc
            .querySelector(`#zotero-prefpane-${config.addonRef}-wenyi-${key}`)
            ?.addEventListener("command", (event) => {
                const checked = (event.target as XUL.Checkbox).checked;
                setPref(
                    `wenyi.${key}`,
                    key === "translation_mode"
                        ? checked
                            ? "three_draft_synthesis"
                            : "standard"
                        : String(checked),
                );
                handleEngineChange(String(getPref("engine")));
            });
    }

    // ********************* pdf1.x字体 *********************
    doc
        .querySelector(`#zotero-prefpane-${config.addonRef}-fontFile-clear`)
        ?.addEventListener("click", () => {
            setPref("fontFile", "");
        });
    doc
        .getElementById(`zotero-prefpane-${config.addonRef}-fontFile`)
        ?.addEventListener("change", function (event) {
            const file = (event.target as HTMLInputElement).files?.[0];
            ztoolkit.log("Selected font file:", getPref("fontFile"));
            if (file) {
                const validExtensions = [".ttf", ".otf", ".woff", ".woff2"];
                const extension = file.name
                    .slice(file.name.lastIndexOf("."))
                    .toLowerCase();
                if (!validExtensions.includes(extension)) {
                    alert(getString("settings-invalidFont"));
                    setPref("fontFile", "");

                    ztoolkit.log("Selected font file1:", file);
                } else {
                    setPref("fontFile", file.mozFullPath);
                    ztoolkit.log("Selected font file2:", getPref("fontFile"));
                }
            }
        });

    // 术语表模板: source/target 必填列 + 可选 tgt_lng(按目标语言过滤,
    // 如 zh_CN)。示例行仅演示格式, 用户上传前自行替换。
    const GLOSSARY_TEMPLATE_CSV = [
        "source,target,tgt_lng",
        "attention,注意力,zh_CN",
        "reinforcement learning,强化学习,zh_CN",
        "few-shot,小样本,zh_CN",
        "",
    ].join("\n");
    const glossaryId = `zotero-prefpane-${config.addonRef}-glossaryFile`;
    const glossaryName = doc.getElementById(`${glossaryId}-name`);
    const glossaryClear = doc.getElementById(
        `${glossaryId}-clear`,
    ) as XUL.Button | null;
    const refreshGlossaryName = () => {
        const path = getPref("glossaryFile")?.toString() || "";
        if (glossaryName) {
            glossaryName.textContent = path
                ? PathUtils.filename(path)
                : getString("glossary-no-file");
            glossaryName.setAttribute("data-selected", path ? "true" : "false");
        }
        if (glossaryClear) glossaryClear.disabled = !path;
    };
    refreshGlossaryName();
    doc.getElementById(glossaryId)?.addEventListener("click", async () => {
        try {
            const path = await new ztoolkit.FilePicker(
                getString("glossary-picker"),
                "open",
                [["CSV", "*.csv"]],
                undefined,
                window,
            ).open();
            if (!path) return;
            // 内容在选取时就存进设置: 翻译时不依赖文件仍存在于原位置。
            const content = await readGlossaryFile(path);
            setPref("glossaryFile", path);
            setPref("glossaryCsv", content);
            refreshGlossaryName();
        } catch (error) {
            ztoolkit.getGlobal("alert")(errorMessage(error));
        }
    });
    doc.getElementById(`${glossaryId}-clear`)?.addEventListener("click", () => {
        setPref("glossaryFile", "");
        setPref("glossaryCsv", "");
        refreshGlossaryName();
    });
    // 与其向用户解释 CSV 表头规则, 不如直接给一份能用的模板: 下载 → 填好
    // 术语 → 上传。示例行同时演示了可选的 tgt_lng 列(按目标语言过滤)。
    doc
        .getElementById(`${glossaryId}-template`)
        ?.addEventListener("click", async () => {
            try {
                const path = await new ztoolkit.FilePicker(
                    getString("glossary-picker"),
                    "save",
                    [["CSV", "*.csv"]],
                    "glossary-template.csv",
                    window,
                ).open();
                if (!path) return;
                const target = path.toLowerCase().endsWith(".csv")
                    ? path
                    : `${path}.csv`;
                await Zotero.File.putContentsAsync(
                    target,
                    GLOSSARY_TEMPLATE_CSV,
                );
                ztoolkit.getGlobal("alert")(
                    getString("glossary-template-saved", {
                        args: { path: target },
                    }),
                );
            } catch (error) {
                ztoolkit.getGlobal("alert")(
                    getString("glossary-template-failed", {
                        args: { error: errorMessage(error) },
                    }),
                );
            }
        });

    // ********************* Server连接检查 *********************
    // 新增：测试Server连接按钮事件
    doc
        .querySelector(`#zotero-prefpane-${config.addonRef}-checkConnection`)
        ?.addEventListener("click", async () => {
            await checkServerConnection();
        });
    doc
        .querySelector(`#zotero-prefpane-${config.addonRef}-openWebDashboard`)
        ?.addEventListener("click", () => {
            openServerWebDashboard();
        });

    // ********************* LLM API 表格 *********************
    // LLM API 表格
    const tableContainer = doc.querySelector(
        `#zotero-prefpane-${config.addonRef}-llmapi-table-container`,
    );
    tableContainer?.addEventListener("showing", () => {
        ztoolkit.log("LLM API 表格容器显示事件触发");
        updateLLMApiTableUI();
    });
    tableContainer?.addEventListener("dblclick", async () => {
        const selectedKeys = getLLMApiSelection();
        if (selectedKeys.length === 1) {
            await openLLMApiEditDialog(selectedKeys[0]);
        }
    });

    const manager = doc.getElementById(
        "pdf2zh-api-management",
    ) as HTMLDetailsElement | null;
    manager?.addEventListener("toggle", () => {
        // The collapsed table has no viewport. Opening it only needs a redraw.
        if (manager.open)
            addon.data.prefs?.tableHelper?.treeInstance?.invalidate();
    });
    const configure = doc.getElementById(
        "pdf2zh-configure-service",
    ) as HTMLButtonElement | null;
    configure?.addEventListener("click", async () => {
        const service = currentApiService();
        if (!service || configure.hidden || configure.disabled) return;
        configure.disabled = true;
        try {
            await openLLMApiEditorForService(service);
        } finally {
            if (isPrefsWindowOpen(window)) configure.disabled = false;
        }
    });
    // 绑定 LLM API 相关按钮事件
    const addButton = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-llmapi-add`,
    );
    const removeButton = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-llmapi-remove`,
    );
    const editButton = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-llmapi-edit`,
    );
    const activateButton = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-llmapi-activate`,
    );
    const toTopButton = doc.getElementById(
        `zotero-prefpane-${config.addonRef}-llmapi-totop`,
    );
    addButton?.addEventListener("command", async () => {
        await openLLMApiEditDialog();
    });
    removeButton?.addEventListener("command", () => {
        const selectedKeys = getLLMApiSelection();
        selectedKeys.forEach((key) => {
            if (key) {
                const removed = addon.data.llmApis?.map.get(key);
                llmApiManager.deleteLLMApi(key);
                addon.data.llmApis?.map.delete(key);
                if (removed?.service) {
                    void clearSavedServerCredential(removed.service);
                }
            }
        });
        updateCachedLLMApiKeys();
        saveLLMApisToPrefs();
        updateLLMApiTableUI();
    });
    editButton?.addEventListener("command", async () => {
        const selectedKeys = getLLMApiSelection();
        if (selectedKeys.length === 1) {
            await openLLMApiEditDialog(selectedKeys[0]);
        }
    });
    activateButton?.addEventListener("command", () => {
        const selectedKeys = getLLMApiSelection();
        if (selectedKeys.length === 1) {
            const key = selectedKeys[0];
            const llmApi = addon.data.llmApis?.map.get(key);
            if (llmApi) {
                if (llmApi.activate) {
                    llmApiManager.deactivateLLMApi(key);
                } else {
                    llmApiManager.activateLLMApi(key);
                }
                const updated = llmApiManager.getLLMApi(key)!;
                // 更新addon.data中的数据
                addon.data.llmApis?.map.set(key, updated);
                // 保存到偏好设置
                saveLLMApisToPrefs();
                // 更新表格显示
                updateLLMApiTableUI();
                if (updated?.activate) {
                    syncSelectedServiceOnActivate(
                        updated.service,
                        updated.apiType,
                    );
                }
            }
        }
    });
    toTopButton?.addEventListener("command", () => {
        // 将这个条目移动到所有条目的最上面
        const selectedKeys = getLLMApiSelection();
        if (selectedKeys.length === 1) {
            const key = selectedKeys[0];
            const llmApi = addon.data.llmApis?.map.get(key);
            if (llmApi) {
                const llmApis = Array.from(
                    addon.data.llmApis?.map.values() || [],
                );
                const index = llmApis.findIndex((llmApi) => llmApi.key === key);
                if (index !== -1) {
                    llmApis.splice(index, 1);
                    llmApis.unshift(llmApi);
                    addon.data.llmApis?.map.clear();
                    llmApiManager.clear();
                    llmApis.forEach((llmApi) => {
                        addon.data.llmApis?.map.set(llmApi.key, llmApi);
                        llmApiManager.updateLLMApi(llmApi);
                    });
                    updateCachedLLMApiKeys();
                    saveLLMApisToPrefs();
                    updateLLMApiTableUI();
                }
            }
        }
    });
}

// 初始化 LLM API 表格
export async function initTableUI() {
    const prefs = addon.data.prefs;
    const prefsWindow = prefs?.window;
    if (!prefs || !prefsWindow || prefsWindow.closed) return;
    loadLLMApisFromPrefs();
    const renderLock = Zotero.Promise.defer();
    prefs.tableHelper = new ztoolkit.VirtualizedTable(prefsWindow)
        .setContainerId(
            `zotero-prefpane-${config.addonRef}-llmapi-table-container`,
        )
        .setProp({
            id: `zotero-prefpane-${config.addonRef}-llmapi-table`,
            columns: [
                {
                    dataKey: "service",
                    label: getString("settings-colService"),
                    width: 150,
                },
                {
                    dataKey: "model",
                    label: getString("settings-colModel"),
                    width: 200,
                },
                {
                    dataKey: "apiUrl",
                    label: getString("settings-colApiUrl"),
                    width: 140,
                },
                {
                    dataKey: "apiKey",
                    label: getString("settings-colApiKey"),
                    width: 100,
                },
                {
                    dataKey: "activate",
                    label: getString("settings-colActivate"),
                    width: 80,
                },
                {
                    dataKey: "extraData",
                    label: getString("settings-colExtraData"),
                    width: 200,
                },
            ],
            showHeader: true,
            multiSelect: true,
            staticColumns: false,
            disableFontSizeScaling: true,
        })
        .setProp(
            "getRowCount",
            () => addon.data.llmApis?.cachedKeys.length || 0,
        )
        .setProp("getRowData", getRowData)
        .setProp("onSelectionChange", (selection) => {
            const selectedKeys = getLLMApiSelection();
            addon.data.llmApis.selectedKey = selectedKeys[0];
            addon.data.prefs?.window?.document
                .querySelectorAll(".llmapi-selection")
                ?.forEach((e) =>
                    setButtonDisabled(
                        e as XULButtonElement,
                        selectedKeys.length === 0,
                    ),
                );
            addon.data.prefs?.window?.document
                .querySelectorAll(".llmapi-selection-single")
                ?.forEach((e) =>
                    setButtonDisabled(
                        e as XULButtonElement,
                        selectedKeys.length !== 1,
                    ),
                );
        })
        .setProp("onKeyDown", (event: KeyboardEvent) => {
            if (
                event.key == "Delete" ||
                (Zotero.isMac && event.key == "Backspace")
            ) {
                const selectedKeys = getLLMApiSelection();
                selectedKeys.forEach((key) => {
                    if (key) {
                        const removed = addon.data.llmApis?.map.get(key);
                        llmApiManager.deleteLLMApi(key);
                        addon.data.llmApis?.map.delete(key);
                        if (removed?.service) {
                            void clearSavedServerCredential(removed.service);
                        }
                    }
                });
                updateCachedLLMApiKeys();
                saveLLMApisToPrefs();
                updateLLMApiTableUI();
                return false;
            }
            return true;
        })
        .render(-1, () => {
            renderLock.resolve();
        });
    await renderLock.promise;
    updateLLMApiTableUI();
    // 强制刷新表格显示所有行;
    setTimeout(() => {
        if (prefsWindow.closed || addon.data.prefs?.window !== prefsWindow)
            return;
        ztoolkit.log("Forcing table refresh...");
        const tableHelper = (addon.data.prefs as any).tableHelper;
        if (tableHelper && tableHelper.treeInstance) {
            // 强制重新计算行数
            const rowCount = addon.data.llmApis?.cachedKeys.length || 0;
            // 强制重新渲染
            tableHelper.treeInstance.invalidate();
            tableHelper.render(-1, () => {
                ztoolkit.log("Forced table refresh completed");
            });
        }
    }, 500);
}

// 更新 LLM API 缓存键列表
function updateCachedLLMApiKeys() {
    if (!addon.data.llmApis) return;
    addon.data.llmApis.cachedKeys = Array.from(addon.data.llmApis.map.keys());
}

// 打开 LLM API 编辑对话框
async function openLLMApiEditDialog(key?: string, preset?: string) {
    const llmApi = key ? addon.data.llmApis?.map.get(key) : emptyLLMApi;
    if (!llmApi) {
        return false;
    }

    const dialogData = {
        service: key
            ? llmApi.service || "openai"
            : resolveDefaultEditorService(preset),
        apiType: llmApi.apiType,
        model: llmApi.model || "",
        apiKey: llmApi.apiKey || "",
        apiUrl: llmApi.apiUrl || "",
        activate: key ? Boolean(llmApi.activate) : true,
        extraData: llmApi.extraData || {},
    };

    // 创建窗口参数
    const windowArgs: {
        _initPromise: any;
        getString: typeof getString;
        Zotero: typeof Zotero;
        serverUrl: string;
        data: {
            service: string;
            model: string;
            apiKey: string;
            apiUrl: string;
            activate: boolean;
            extraData: any;
        };
        isEdit: boolean;
        result?: {
            success: boolean;
            data: {
                service: string;
                model: string;
                apiKey: string;
                apiUrl: string;
                activate: boolean;
            };
            isEdit: boolean;
            originalKey?: string;
        };
    } = {
        _initPromise: Zotero.Promise.defer(),
        getString,
        Zotero,
        serverUrl: (getPref("new_serverip")?.toString() || "")
            .trim()
            .replace(/\/+$/, ""),
        data: dialogData,
        isEdit: !!key,
    };

    // 打开XHTML对话框
    const dialogWindow = Zotero.getMainWindow().openDialog(
        `chrome://${config.addonRef}/content/llmApiEditor.xhtml`,
        `${config.addonRef}-llmApiEditor`,
        `chrome,centerscreen,resizable,status,dialog=no`,
        windowArgs,
    );
    if (!dialogWindow) {
        return false;
    }
    // 等待对话框初始化完成
    // Closing a failed editor must also release the caller.
    dialogWindow.addEventListener(
        "unload",
        () => windowArgs._initPromise.resolve(),
        { once: true },
    );
    await windowArgs._initPromise.promise;
    // 等待对话框关闭
    const result = await new Promise<any>((resolve) => {
        const checkClosed = () => {
            if (dialogWindow.closed) {
                resolve(windowArgs.result);
            } else {
                setTimeout(checkClosed, 100);
            }
        };
        checkClosed();
    });

    if (!result || !result.success) {
        return false;
    }

    const userData = result.data;
    try {
        // 如果是编辑现有配置，使用现有key；否则创建新的key
        const newLLMApi: LLMApiData = {
            key: key || Zotero.Utilities.generateObjectKey(),
            service: userData.service || userData.serviceselect || "",
            apiType: userData.apiType,
            model: userData.model || userData.modelselect || "",
            apiKey: userData.apiKey,
            apiUrl: userData.apiUrl,
            activate: userData.activate,
            extraData: userData.extraData || {},
        };
        // 添加到addon.data.llmApis
        if (addon.data.llmApis) {
            addon.data.llmApis.map.set(newLLMApi.key, newLLMApi);
            updateCachedLLMApiKeys();
        }
        // 更新llmApiManager
        llmApiManager.updateLLMApi(newLLMApi);
        // 保存到偏好设置
        saveLLMApisToPrefs();
        // 更新表格
        updateLLMApiTableUI();
        if (newLLMApi.activate) {
            syncSelectedServiceOnActivate(newLLMApi.service, newLLMApi.apiType);
        }
        return true;
    } catch (error) {
        return false;
    }
}

// 保存 LLM APIs 到偏好设置
function saveLLMApisToPrefs() {
    if (!addon.data.llmApis) return;
    const llmApisArray = Array.from(addon.data.llmApis.map.values());
    const llmApisJson = JSON.stringify(llmApisArray);
    setPref("llmApis", llmApisJson as string);
}

function migrateLegacyDeepSeekConfig(llmApi: LLMApiData): boolean {
    if (llmApi.service !== "deepseek") return false;
    let effortChanged = false;
    const effort = llmApi.extraData?.deepseek_reasoning_effort;
    if (
        typeof effort === "string" &&
        ["minimal", "medium", "xhigh", "ultra"].includes(effort)
    ) {
        // Previous editor accepted unsupported values; restore the documented default.
        llmApi.extraData!.deepseek_reasoning_effort = "high";
        effortChanged = true;
    }
    if (
        llmApi.model !== "deepseek-chat" &&
        llmApi.model !== "deepseek-reasoner"
    ) {
        return effortChanged;
    }

    llmApi.model = "deepseek-v4-flash";
    llmApi.extraData = llmApi.extraData || {};

    // Retired names only identify saved data to migrate. Do not infer a new
    // thinking choice from them; preserve an explicit choice or default off.
    if (!("deepseek_thinking_mode" in llmApi.extraData)) {
        llmApi.extraData.deepseek_thinking_mode = "disabled";
        delete llmApi.extraData.deepseek_reasoning_effort;
    }
    return true;
}

// 从偏好设置加载 LLM APIs
export function loadLLMApisFromPrefs() {
    // Empty or invalid preferences must not leave a previously active key usable.
    addon.data.llmApis?.map.clear();
    llmApiManager.clear();
    updateCachedLLMApiKeys();
    const llmApisJson = getPref("llmApis");
    if (!llmApisJson || typeof llmApisJson !== "string") {
        ztoolkit.log("No valid data found in prefs");
        return;
    }
    try {
        const llmApisArray = JSON.parse(llmApisJson);
        if (Array.isArray(llmApisArray)) {
            let migratedLegacyDeepSeek = false;
            // 加载数据到addon.data.llmApis和llmApiManager
            llmApisArray.forEach((llmApi: LLMApiData) => {
                if (llmApi.key && llmApi.service) {
                    if (migrateLegacyDeepSeekConfig(llmApi)) {
                        migratedLegacyDeepSeek = true;
                    }
                    // 为旧数据设置默认值
                    if (llmApi.activate === undefined) {
                        llmApi.activate = false;
                    }
                    if (!llmApi.extraData) {
                        llmApi.extraData = {};
                    }
                    let key = llmApi.key;
                    if (!key) {
                        key = Zotero.Utilities.generateObjectKey();
                        llmApi.key = key;
                    }
                    addon.data.llmApis?.map.set(llmApi.key, llmApi);
                    llmApiManager.updateLLMApi(llmApi);
                }
            });
            updateCachedLLMApiKeys();
            if (migratedLegacyDeepSeek) {
                saveLLMApisToPrefs();
                ztoolkit.log(
                    "Migrated retired DeepSeek aliases to DeepSeek V4 Flash",
                );
            }
        } else {
            ztoolkit.log("Parsed data is not an array");
        }
    } catch (error) {
        addon.data.llmApis?.map.clear();
        llmApiManager.clear();
        updateCachedLLMApiKeys();
        // JSON parser errors can quote input containing credentials.
        ztoolkit.log(
            "Error loading LLM APIs from prefs:",
            error instanceof Error ? error.name : "Unknown error",
        );
    }
    ztoolkit.log(
        "LLM API configuration count:",
        addon.data.llmApis?.map.size ?? 0,
    );
}

function updateLLMApiTableUI() {
    refreshServiceOptions();
    updateServiceConfigHint();
    notifyOpenQuickConfig?.();
    setTimeout(() => {
        if (!addon.data.prefs?.window?.closed)
            addon.data.prefs?.tableHelper?.treeInstance?.invalidate();
    });
}

let lastHealth: ServerHealthResult | undefined;
let probeGeneration = 0;

function renderComponents() {
    const node = addon.data.prefs?.window?.document.getElementById(
        `zotero-prefpane-${config.addonRef}-components`,
    );
    if (!node) return;
    if (!lastHealth) {
        node.textContent = getString("components-idle", {
            args: { plugin: pluginVersion },
        });
        return;
    }
    const selected =
        getPref("engine") === "pdf2zh_next"
            ? String(getPref("next_service") || "")
            : "";
    const { versions, state, hint } = componentStatus(
        lastHealth,
        pluginVersion,
        selected,
    );
    const transition = serverUpdateHint(
        lastHealth.serverUrl,
        lastHealth.version,
        pluginVersion,
    );
    const warning = transition
        ? hint === "components-unsupported"
            ? "components-old-service"
            : ""
        : hint;
    node.textContent = [
        getString(
            lastHealth.nextRuntime?.pdf2zhNext ||
                lastHealth.nextRuntime?.babeldoc
                ? "components-versions"
                : "components-short",
            { args: versions },
        ),
        (state !== "components-unknown" || !hint) && getString(state),
        warning &&
            getString(warning, {
                args: {
                    service:
                        selected === "hymt-local"
                            ? "Hy-MT3 Local"
                            : selected === "hybrid-free"
                              ? "Hybrid Free"
                              : selected === "index-translate"
                                ? "Bilibili Index-Translate"
                                : "OpenCode Go",
                },
            }),
        transition && getString(transition),
    ]
        .filter(Boolean)
        .join("\n");
}

// Read diagnostics only for the selected, positively identified Server, never
// for each port in discovery. Don't block the connection result on a slow SDK.
let legacyProbe:
    | { key: string; result: Promise<ServerHealthResult> }
    | undefined;
async function showComponents(health: ServerHealthResult, id: number) {
    const win = addon.data.prefs?.window;
    const current = () =>
        id === probeGeneration &&
        addon.data.alive &&
        win &&
        !win.closed &&
        addon.data.prefs?.window === win;
    if (!current()) return;
    if (health.nextRuntime) {
        lastHealth = health;
        renderComponents();
        return;
    }
    lastHealth = { ...health, nextRuntime: { state: "reading" } };
    renderComponents();
    const key = JSON.stringify([health.serverUrl, health.version]);
    if (legacyProbe?.key !== key) {
        legacyProbe = {
            key,
            result: readLegacyComponents(health, (address) =>
                axios.get(address, {
                    timeout: 30000,
                    validateStatus: () => true,
                }),
            ),
        };
    }
    const probe = legacyProbe;
    const result = await probe.result;
    if (probe === legacyProbe) legacyProbe = undefined;
    if (current()) {
        lastHealth = result;
        renderComponents();
    }
}

async function previewComponents(win: Window) {
    const id = ++probeGeneration;
    const url = String(getPref("new_serverip") || "");
    lastHealth = undefined;
    renderComponents();
    // No discovery, preference writes, remote requests or dialogs on pane open.
    if (!isLocalServerUrl(url)) return;
    for (const delay of [0, 3000, 7000, 15000]) {
        if (delay) await Zotero.Promise.delay(delay);
        const stale = () =>
            id !== probeGeneration ||
            !addon.data.alive ||
            win.closed ||
            addon.data.prefs?.window !== win ||
            getPref("new_serverip") !== url ||
            !win.document.getElementById(
                `zotero-prefpane-${config.addonRef}-components`,
            );
        if (stale()) return;
        try {
            const health = await probeServerHealth(url, (address) =>
                axios.get(address, {
                    timeout: 2000,
                    validateStatus: () => true,
                }),
            );
            if (stale()) return;
            await showComponents(health, id);
            if (
                !["checking", "assets", "layout"].includes(
                    health.nextRuntime?.state || "",
                )
            )
                return;
        } catch {
            return;
        }
    }
}

function bindOmniCache(doc: Document, win: Window) {
    const refresh = doc.getElementById(
        "omni-cache-refresh",
    ) as HTMLButtonElement | null;
    const clear = doc.getElementById(
        "omni-cache-clear",
    ) as HTMLButtonElement | null;
    const jobs = doc.getElementById(
        "omni-cache-jobs",
    ) as HTMLSelectElement | null;
    const status = doc.getElementById("omni-cache-status");
    if (!refresh || !clear || !jobs || !status) return;
    const load = async (job?: string) => {
        refresh.disabled = jobs.disabled = clear.disabled = true;
        status.textContent = "";
        try {
            const pair = await findOmniPair(
                resolveUserHomeCandidates((_globalThis as any).omniHome),
                async (home, file) =>
                    (await IOUtils.readJSON(
                        PathUtils.join(home, ".zotero-pdf2zh", file),
                    )) as OmniPair,
            );
            if (!pair) throw new Error("offline");
            const host = Zotero.getMainWindow() as unknown as typeof globalThis;
            const request = async (action: string, data?: object) => {
                const cancel = new host.AbortController();
                const timeout = host.setTimeout(() => cancel.abort(), 10000);
                try {
                    const response = await host.fetch(
                        omniBase(pair) + "/api/omni-paper/" + action,
                        {
                            method: data ? "POST" : "GET",
                            redirect: "error",
                            credentials: "omit",
                            cache: "no-store",
                            signal: cancel.signal,
                            headers: {
                                "X-Omni-Client": "zotero-pdf2zh",
                                "X-Omni-Session": pair.token,
                                "Content-Type": "application/json",
                            },
                            body: data ? JSON.stringify(data) : undefined,
                        },
                    );
                    if (!response.ok) throw new Error("request");
                    return (await response.json()) as unknown as {
                        proof?: string;
                        jobs: {
                            state: string;
                            job: string;
                            name: string;
                            target: string;
                            model: string;
                        }[];
                        cache: { entries: number };
                    };
                } finally {
                    host.clearTimeout(timeout);
                }
            };
            if ((await request("session")).proof !== pair.proof)
                throw new Error("session");
            const result = job
                ? await request("clear", { job })
                : await request("history", {});
            if (!job) {
                jobs.replaceChildren();
                for (const row of result.jobs) {
                    if (
                        !["complete", "sample"].includes(row.state) ||
                        !/^[a-f0-9]{40}$/.test(row.job)
                    )
                        continue;
                    const option = doc.createElementNS(
                        "http://www.w3.org/1999/xhtml",
                        "option",
                    );
                    option.setAttribute("value", row.job);
                    option.textContent = [
                        row.name,
                        row.target,
                        row.model,
                        row.job.slice(0, 8),
                    ].join(" · ");
                    jobs.appendChild(option);
                }
            }
            jobs.disabled = clear.disabled = !jobs.value;
            status.textContent =
                (job ? getString("omni-cache-cleared") + " " : "") +
                getString("omni-cache-count", {
                    args: { count: result.cache.entries },
                });
        } catch {
            status.textContent = getString("omni-cache-error");
        } finally {
            refresh.disabled = false;
        }
    };
    refresh.onclick = () => void load();
    clear.onclick = () => {
        if (jobs.value && win.confirm(getString("omni-cache-confirm")))
            void load(jobs.value);
    };
}

function renderOmniServices(doc: Document | undefined) {
    const select = doc?.getElementById(
        "omni-service",
    ) as HTMLSelectElement | null;
    if (!doc || !select) return;
    const apis = Array.from(addon.data.llmApis?.map.values() || []);
    const current = String(getPref("omniService") || "");
    const preferred = [String(getPref("next_service") || "")];
    select.replaceChildren();
    const add = (key: string, label: string) => {
        const option = doc.createElementNS(
            "http://www.w3.org/1999/xhtml",
            "option",
        );
        option.setAttribute("value", key);
        option.textContent = label;
        select.appendChild(option);
    };
    const choices = omniServiceOptions(
        apis,
        getString("omni-auto"),
        getString("omni-local"),
        preferred,
        getString("omni-choose-service"),
    );
    for (const [key, name] of choices) add(key, name);
    if (
        current &&
        !excludedOmniService(current) &&
        !choices.some(([key]) => key === current)
    )
        add(current, "⚠ " + current);
    select.value = current;
    select.onchange = () => {
        setPref("omniService", select.value);
        updateServiceConfigHint();
    };
}

function currentApiService() {
    const engine = getPref("engine");
    if (engine === "wenyi") return "deepseek";
    if (engine === "pdf2zh") return String(getPref("service") || "").trim();
    return String(
        (engine === "omni_paper" && getPref("omniService")) ||
            getPref("next_service") ||
            "",
    ).trim();
}

function updateServiceConfigHint() {
    const doc = addon.data.prefs?.window?.document;
    renderComponents();
    const engine = String(getPref("engine") || "pdf2zh_next");
    if (engine === "omni_paper") renderOmniServices(doc);
    const hint = doc?.getElementById(
        `zotero-prefpane-${config.addonRef}-serviceConfigHint`,
    ) as HTMLElement | null;
    if (!hint) return;
    const service = currentApiService();
    const resolvedOmni =
        engine === "omni_paper"
            ? omniService(
                  Array.from(addon.data.llmApis?.map.values() || []),
                  service,
                  [],
              )
            : undefined;
    const omniLocal =
        engine === "omni_paper" && resolvedOmni?.service === "hymt-local";
    const provider = resolvedOmni ? omniApi(resolvedOmni)?.provider : undefined;
    const streamRow = doc?.getElementById("omni-stream-row");
    if (streamRow) streamRow.hidden = !resolvedOmni || !!provider;
    const poolRow = doc?.getElementById("pdf2zh-pool-row");
    if (poolRow) poolRow.hidden = false;
    // Hide ineffective controls without changing preferences used by other services.
    const local = engine === "pdf2zh_next" && service === "hymt-local";
    for (const id of [
        "next-rate-row",
        "next-auto-terms",
        "next-auto-terms-note",
    ]) {
        const row = doc?.getElementById(
            `zotero-prefpane-${config.addonRef}-${id}`,
        );
        if (row)
            row.style.display =
                local ||
                omniLocal ||
                (engine !== "pdf2zh_next" && id !== "next-rate-row")
                    ? "none"
                    : "";
    }
    const rate = doc?.getElementById(
        `zotero-prefpane-${config.addonRef}-hymt-rate`,
    );
    if (rate)
        rate.style.display =
            local ||
            omniLocal ||
            (((engine === "pdf2zh_next" && service === "hybrid-free") ||
                (engine === "omni_paper" &&
                    resolvedOmni?.service === "hybrid-free")) &&
                getPref("poolEnableLocal") === true)
                ? ""
                : "none";
    const configured = local
        ? undefined
        : llmApiManager.getActiveLLMApiByService(service);
    for (const id of [
        "hymt-local",
        "hybrid-free",
        "index-translate",
        "opencode-go",
    ]) {
        const note = doc?.getElementById(
            `zotero-prefpane-${config.addonRef}-${id}-note`,
        ) as HTMLElement | null;
        if (note)
            note.style.display =
                (engine === "pdf2zh_next" && service === id) ||
                (engine === "omni_paper" && resolvedOmni?.service === id)
                    ? "block"
                    : "none";
    }
    const apiButton = doc?.getElementById("pdf2zh-configure-service");
    const builtin = [
        "hymt-local",
        "hybrid-free",
        "index-translate",
        "siliconflowfree",
        "bing-edge",
        "bing",
        "google",
        "argos",
    ].includes(service.toLowerCase());
    const hideConfiguration = !service || builtin;
    if (apiButton) apiButton.hidden = hideConfiguration;
    const omni = engine === "omni_paper";
    hint.setAttribute?.(
        "data-l10n-id",
        config.addonRef +
            (omni
                ? "-pref-omni-service-config-hint"
                : "-pref-service-config-hint"),
    );
    const optionalKey = ["ollama", "xinference", "claudecode"].includes(
        service.toLowerCase(),
    );
    const configuredService = omni
        ? resolvedOmni
        : optionalKey || configured?.apiKey?.trim();
    hint.style.display =
        hideConfiguration || configuredService ? "none" : "block";
}

function refreshServiceOptions() {
    const doc = addon.data.prefs?.window?.document;
    if (!doc) return;
    for (const [id, pref] of [
        ["serviceSelect", "service"],
        ["next_serviceSelect", "next_service"],
    ]) {
        const select = doc.getElementById(
            `zotero-prefpane-${config.addonRef}-${id}`,
        ) as XUL.MenuList | null;
        if (!select) continue;
        let current = getPref(pref)?.toString() || "";
        // Both historical values have one visible menu item. Leave custom APIs intact.
        if (
            current === "bing-edge" &&
            !Array.from(addon.data.llmApis?.map.values() || []).some(
                (api) =>
                    api.service === current &&
                    api.apiType === "openai-compatible",
            )
        ) {
            current = "bing";
            setPref(pref, current);
        }
        select
            .querySelectorAll("[data-custom-service]")
            .forEach((option) => option.remove());
        const existing = new Set<string>();
        for (let index = 0; index < select.itemCount; index++) {
            existing.add(select.getItemAtIndex(index).value);
        }
        for (const api of addon.data.llmApis?.map.values() || []) {
            if (
                api.apiType !== "openai-compatible" ||
                existing.has(api.service)
            )
                continue;
            const option = select.appendItem(api.service, api.service);
            option.setAttribute("data-custom-service", "true");
            existing.add(api.service);
        }
        if (existing.has(current)) select.value = current;
    }
}

const BUILTIN_SERVICES_PDF1X = new Set([
    "bing",
    "google",
    "openailiked",
    "deepseek",
    "openai",
    "gemini",
    "silicon",
    "zhipu",
    "modelscope",
    "qwen-mt",
    "deepl",
    "tencent",
    "grok",
    "dify",
    "argos",
    "ollama",
    "xinference",
    "anythingllm",
    "azure-openai",
    "azure",
    "groq",
]);

const BUILTIN_SERVICES_PDF2X = new Set([
    "hymt-local",
    "hybrid-free",
    "index-translate",
    "opencode-go",
    "siliconflowfree",
    "bing-edge",
    "bing",
    "google",
    "openailiked",
    "AliyunDashScope",
    "deepseek",
    "openai",
    "gemini",
    "silicon",
    "zhipu",
    "modelscope",
    "qwen-mt",
    "deepl",
    "tencent",
    "grok",
    "dify",
    "ollama",
    "xinference",
    "anythingllm",
    "azure-openai",
    "azure",
    "groq",
    "claudecode",
]);

export function syncSelectedServiceOnActivate(
    service?: string,
    apiType?: string,
): boolean {
    const normalized = String(service ?? "").trim();
    if (!normalized) return false;
    refreshServiceOptions();
    const engine = String(getPref("engine") || "pdf2zh_next");
    if (engine !== "pdf2zh" && engine !== "pdf2zh_next") {
        updateServiceConfigHint();
        return false;
    }
    const pref = engine === "pdf2zh" ? "service" : "next_service";
    const doc = addon.data.prefs?.window?.document;
    const select = doc?.getElementById(
        `zotero-prefpane-${config.addonRef}-${pref}Select`,
    ) as XUL.MenuList | null;
    let supported = apiType === "openai-compatible";
    if (!supported && select && typeof select.itemCount === "number") {
        for (let i = 0; i < select.itemCount; i++) {
            if (select.getItemAtIndex(i)?.value === normalized) {
                supported = true;
                break;
            }
        }
    }
    if (!supported) {
        const builtins =
            engine === "pdf2zh"
                ? BUILTIN_SERVICES_PDF1X
                : BUILTIN_SERVICES_PDF2X;
        supported = builtins.has(normalized);
    }
    if (!supported) {
        updateServiceConfigHint();
        return false;
    }
    setPref(pref, normalized);
    const input = doc?.getElementById(
        `zotero-prefpane-${config.addonRef}-${pref}`,
    ) as HTMLInputElement | null;
    if (input) input.value = normalized;
    if (select) select.value = normalized;
    updateServiceConfigHint();
    return true;
}

function setButtonDisabled(button: XUL.Button, disabled: boolean) {
    if (button) {
        button.disabled = disabled;
    }
}

function getRowData(index: number) {
    const keys = addon.data.llmApis?.cachedKeys || [];
    let llmApi = emptyLLMApi;
    if (keys && keys.length > index) {
        const key = keys[index];
        llmApi = addon.data.llmApis?.map.get(key) || emptyLLMApi;
    }
    return {
        key: llmApi.key || "",
        service:
            llmApi.apiType === "openai-compatible"
                ? llmApi.service
                : llmApi.service === "openailiked"
                  ? getString("editor-openaiCompatible")
                  : llmApi.service === "silicon"
                    ? "SiliconFlow"
                    : llmApi.service === "opencode-go"
                      ? "OpenCode Go"
                      : llmApi.service || "",
        model: llmApi.model || "",
        apiUrl: llmApi.apiUrl || "",
        apiKey: maskApiKeyForDisplay(llmApi.apiKey),
        extraData: formatExtraDataForDisplay(llmApi.extraData),
        activate: llmApi.activate ? "✅" : "",
    };
}

// 获取 LLM API 选择
function getLLMApiSelection() {
    const indices =
        addon.data.prefs?.tableHelper?.treeInstance?.selection.selected;
    if (!indices) {
        return [];
    }
    const keys = addon.data.llmApis?.cachedKeys || [];
    return Array.from(indices).map((i) => keys[i]) || [];
}

// ------------ pdf2zh 1.x & pdf2zh 2.x switch ------------
// 初始化引擎配置显示
function initializeEngineConfig() {
    const { window } = addon.data.prefs ?? {};
    if (!window) {
        ztoolkit.log("Window object not found");
        return;
    }
    // 延迟执行，确保DOM完全加载
    setTimeout(() => {
        const engineSelect = window.document.querySelector(
            `#zotero-prefpane-${config.addonRef}-engineSelect`,
        ) as XUL.MenuList | null;
        if (engineSelect) {
            const currentEngine =
                engineSelect.value || String(getPref("engine"));
            handleEngineChange(currentEngine);
        }
        const renameStyleSelect = window.document.querySelector(
            `#zotero-prefpane-${config.addonRef}-renameStyle`,
        ) as XUL.MenuList | null;
        if (renameStyleSelect) {
            handleRenameStyleChange(renameStyleSelect.value);
        }
    }, 100);
}

// 附件标题格式切换处理函数 (#310)
function handleRenameStyleChange(value: string) {
    const style = normalizeRenameStyle(value);
    const { window } = addon.data.prefs ?? {};
    if (!window) return;
    const example = window.document.querySelector<HTMLElement>(
        `#zotero-prefpane-${config.addonRef}-renameExample`,
    );
    const words = window.document.querySelector<HTMLInputElement>(
        `#zotero-prefpane-${config.addonRef}-renamePrefixLength`,
    );
    const prefix = titlePrefixOf(
        "Attention Is All You Need",
        Number(words?.value) || 20,
    );
    example?.setAttribute(
        "data-l10n-args",
        JSON.stringify({
            example: "{titlePrefix}[$5]-{year}-{service}-{type}",
            prefix,
        }),
    );
    example?.setAttribute(
        "data-l10n-id",
        `${config.addonRef}-pref-rename-example-${style}`,
    );
    const showPrefixLength =
        style === "titlePrefix" || style === "shortTitleOrPrefix";
    const showTemplate = style === "custom";
    const prefixInputs = window.document.getElementsByClassName(
        "rename-prefix-length",
    );
    for (const el of prefixInputs as any as HTMLElement[]) {
        el.style.display = showPrefixLength ? "" : "none";
    }
    const templateInputs =
        window.document.getElementsByClassName("rename-template");
    for (const el of templateInputs as any as HTMLElement[]) {
        el.style.display = showTemplate ? "" : "none";
    }
}

function syncWenyiControls(doc: Document) {
    const genre = doc.querySelector<XUL.MenuList>(
        `#zotero-prefpane-${config.addonRef}-wenyi-prompt_genre`,
    );
    if (genre) {
        genre.value = wenyiPromptGenre(getPref);
    }
    const pipeline = wenyiPipelineOptions(getPref);
    for (const [key, value] of Object.entries(pipeline)) {
        const element = doc.querySelector<XUL.Checkbox>(
            `#zotero-prefpane-${config.addonRef}-wenyi-${key}`,
        );
        if (element) {
            element.checked =
                key === "translation_mode"
                    ? value === "three_draft_synthesis"
                    : value === true;
        }
    }
    const polish = doc.querySelector<XUL.Checkbox>(
        `#zotero-prefpane-${config.addonRef}-wenyi-polish`,
    );
    if (polish) {
        polish.disabled = pipeline.translation_mode === "three_draft_synthesis";
    }
    const output = wenyiExportOptions(getPref);
    for (const key of ["mono", "bilingual"] as const) {
        const checkbox = doc.querySelector<XUL.Checkbox>(
            `#zotero-prefpane-${config.addonRef}-wenyi-${key}`,
        );
        if (checkbox) checkbox.checked = output[key];
    }
    const order = doc.querySelector<XUL.MenuList>(
        `#zotero-prefpane-${config.addonRef}-wenyi-bilingual_order`,
    );
    if (order) {
        order.value = output.bilingual_order;
        order.disabled = !output.bilingual;
    }
}

function syncMenuListSelection(menu: any, value: string) {
    if (!menu) return;
    if (
        typeof menu.itemCount === "number" &&
        typeof menu.getItemAtIndex === "function"
    ) {
        let matched = false;
        for (let i = 0; i < menu.itemCount; i++) {
            if (menu.getItemAtIndex(i)?.value === value) {
                matched = true;
                break;
            }
        }
        menu.value = matched ? value : "";
        return;
    }
    if (Array.isArray(menu.options)) {
        menu.value = menu.options.some((opt: any) => opt?.value === value)
            ? value
            : "";
    }
}

export function refreshOpenPrefsPane(): boolean {
    const win = addon.data?.prefs?.window;
    if (!isPrefsWindowOpen(win)) return false;
    const doc = win.document;
    const prefix = `zotero-prefpane-${config.addonRef}-`;
    const isBoolTrue = (v: unknown) =>
        v === true ||
        v === "true" ||
        v === "1" ||
        v === 1 ||
        v === "True" ||
        v === "TRUE";

    if (renderPrefsShortcut) {
        renderPrefsShortcut();
    } else {
        const shortcutInput = doc.getElementById(
            `${prefix}quickConfigShortcut`,
        ) as HTMLInputElement | null;
        if (shortcutInput && typeof formatShortcutForDisplay === "function") {
            const formatted = formatShortcutForDisplay(
                getPref("quickConfigShortcut"),
            );
            shortcutInput.value =
                formatted || getString("quick-shortcut-disabled");
        }
    }

    refreshServiceOptions();

    const engine = String(getPref("engine") || "pdf2zh_next");
    for (const [suffix, val] of [
        ["engine", engine],
        ["engineSelect", engine],
        ["service", String(getPref("service") ?? "")],
        ["next_service", String(getPref("next_service") ?? "")],
        ["sourceLang", String(getPref("sourceLang") ?? "")],
        ["targetLang", String(getPref("targetLang") ?? "")],
        [
            "dualMode",
            String(getPref("dualMode") || "LR") === "TB" ? "TB" : "LR",
        ],
        [
            "omniFont",
            getPref("omniFont") === "sans"
                ? "sans"
                : getPref("omniFont") === "kai"
                  ? "kai"
                  : "serif",
        ],
    ] as const) {
        const el = (doc.getElementById(`${prefix}${suffix}`) ??
            doc.querySelector(`#${prefix}${suffix}`)) as
            | HTMLInputElement
            | XUL.MenuList
            | null;
        if (el) el.value = val;
    }

    syncMenuListSelection(
        doc.getElementById(`${prefix}sourceLangSelect`) ??
            doc.querySelector(`#${prefix}sourceLangSelect`),
        String(getPref("sourceLang") ?? ""),
    );
    syncMenuListSelection(
        doc.getElementById(`${prefix}targetLangSelect`) ??
            doc.querySelector(`#${prefix}targetLangSelect`),
        String(getPref("targetLang") ?? ""),
    );

    const monoOpen = isBoolTrue(getPref("mono-open"));
    const dualOpen = isBoolTrue(getPref("dual-open"));
    const ignoreCache = getPref("ignoreCache") === true;
    const tableText = isBoolTrue(getPref("translateTableText"));
    const ocr = getPref("ocr") === true;

    for (const [suffix, checked] of [
        ["mono", isBoolTrue(getPref("mono"))],
        ["mono-open", monoOpen],
        ["bilingual-open", isBoolTrue(getPref("bilingual-open"))],
        ["omniBilingual", isBoolTrue(getPref("omniBilingual"))],
        ["wenyi-mono-open", monoOpen],
        ["dual", isBoolTrue(getPref("dual"))],
        ["dual-open", dualOpen],
        ["wenyi-dual-open", dualOpen],
        ["preferOmniPaper", getPref("preferOmniPaper") === true],
        ["skipReferences", getPref("skipReferences") === true],
        ["translateTableText", tableText],
        ["ignoreCache", ignoreCache],
        ["omni-ignoreCache", ignoreCache],
    ] as const) {
        const chk = doc.getElementById(
            `${prefix}${suffix}`,
        ) as XUL.Checkbox | null;
        if (chk) chk.checked = checked;
    }

    const prettierTables = doc.getElementById(
        `${prefix}prettierTables`,
    ) as XUL.Checkbox | null;
    if (prettierTables) prettierTables.disabled = ocr || !tableText;
    const mathCompat = doc.getElementById(
        `${prefix}mathCompatibility`,
    ) as XUL.Checkbox | null;
    if (mathCompat) mathCompat.disabled = ocr;
    const ocrConflict = doc.getElementById(`${prefix}ocrConflict`);
    if (ocrConflict) ocrConflict.hidden = !ocr;
    const advancedDetails = doc.getElementById(
        `${prefix}nextOutputAdvanced`,
    ) as HTMLDetailsElement | null;
    if (advancedDetails) {
        advancedDetails.open =
            getPref("noDual") === true ||
            getPref("noMono") === true ||
            getPref("onlyIncludeTranslatedPage") === true;
    }

    syncWenyiControls(doc);
    renderOmniServices(doc);
    handleEngineChange(engine);
    return true;
}

// 引擎切换处理函数
function handleEngineChange(engine: string) {
    updateServiceConfigHint();
    ztoolkit.log("引擎切换处理函数", engine);
    const { window } = addon.data.prefs ?? {};
    if (!window) {
        ztoolkit.log("窗口对象不存在");
        return;
    }
    if (engine === "wenyi") {
        syncWenyiControls(window.document);
    }
    for (const [className, visible] of Object.entries({
        "pdf1x-config": engine === "pdf2zh",
        "pdf2x-config": engine === "pdf2zh_next",
        "shared-content": engine === "omni_paper" || engine === "pdf2zh_next",
        "wenyi-config": engine === "wenyi",
        "omni-config": engine === "omni_paper",
        "glossary-csv-config":
            engine === "pdf2zh_next" || engine === "omni_paper",
        "skip-pages-config": engine === "pdf2zh" || engine === "pdf2zh_next",
        "request-rate-config":
            engine === "pdf2zh_next" || engine === "omni_paper",
        "legacy-pdf-config": engine !== "wenyi",
    })) {
        for (const element of window.document.querySelectorAll(
            `.${className}`,
        ) as unknown as HTMLElement[]) {
            element.style.display = visible ? "block" : "none";
        }
    }
}

const lang_map = {
    English: "en",
    "Simplified Chinese": "zh-CN",
    "Traditional Chinese - Hong Kong": "zh-HK",
    "Traditional Chinese - Taiwan": "zh-TW",
    Japanese: "ja",
    Korean: "ko",
    Polish: "pl",
    Russian: "ru",
    Spanish: "es",
    Portuguese: "pt",
    "Brazilian Portuguese": "pt-BR",
    French: "fr",
    Malay: "ms",
    Indonesian: "id",
    Turkmen: "tk",
    "Filipino (Tagalog)": "tl",
    Vietnamese: "vi",
    "Kazakh (Latin)": "kk",
    German: "de",
    Dutch: "nl",
    Irish: "ga",
    Italian: "it",
    Greek: "el",
    Swedish: "sv",
    Danish: "da",
    Norwegian: "no",
    Icelandic: "is",
    Finnish: "fi",
    Ukrainian: "uk",
    Czech: "cs",
    Romanian: "ro",
    Hungarian: "hu",
    Slovak: "sk",
    Croatian: "hr",
    Estonian: "et",
    Latvian: "lv",
    Lithuanian: "lt",
    Belarusian: "be",
    Macedonian: "mk",
    Albanian: "sq",
    "Serbian (Cyrillic)": "sr",
    Slovenian: "sl",
    Catalan: "ca",
    Bulgarian: "bg",
    Maltese: "mt",
    Swahili: "sw",
    Amharic: "am",
    Oromo: "om",
    Tigrinya: "ti",
    "Haitian Creole": "ht",
    Latin: "la",
    Lao: "lo",
    Malayalam: "ml",
    Gujarati: "gu",
    Thai: "th",
    Burmese: "my",
    Tamil: "ta",
    Telugu: "te",
    Oriya: "or",
    Armenian: "hy",
    "Mongolian (Cyrillic)": "mn",
    Georgian: "ka",
    Khmer: "km",
    Bosnian: "bs",
    Luxembourgish: "lb",
    Romansh: "rm",
    Turkish: "tr",
    Sinhala: "si",
    Uzbek: "uz",
    Kyrgyz: "ky",
    Tajik: "tg",
    Abkhazian: "ab",
    Afar: "aa",
    Afrikaans: "af",
    Akan: "ak",
    Aragonese: "an",
    Avaric: "av",
    Ewe: "ee",
    Aymara: "ay",
    Ojibwa: "oj",
    Occitan: "oc",
    Ossetian: "os",
    Pali: "pi",
    Bashkir: "ba",
    Basque: "eu",
    Breton: "br",
    Chamorro: "ch",
    Chechen: "ce",
    Chuvash: "cv",
    Tswana: "tn",
    "Ndebele, South": "nr",
    Ndonga: "ng",
    Faroese: "fo",
    Fijian: "fj",
    "Frisian, Western": "fy",
    Ganda: "lg",
    Kongo: "kg",
    Kalaallisut: "kl",
    "Church Slavic": "cu",
    Guarani: "gn",
    Interlingua: "ia",
    Herero: "hz",
    Kikuyu: "ki",
    Rundi: "rn",
    Kinyarwanda: "rw",
    Galician: "gl",
    Kanuri: "kr",
    Cornish: "kw",
    Komi: "kv",
    Xhosa: "xh",
    Corsican: "co",
    Cree: "cr",
    Quechua: "qu",
    "Kurdish (Latin)": "ku",
    Kuanyama: "kj",
    Limburgan: "li",
    Lingala: "ln",
    Manx: "gv",
    Malagasy: "mg",
    Marshallese: "mh",
    Maori: "mi",
    Navajo: "nv",
    Nauru: "na",
    Nyanja: "ny",
    "Norwegian Nynorsk": "nn",
    Sardinian: "sc",
    "Northern Sami": "se",
    Samoan: "sm",
    Sango: "sg",
    Shona: "sn",
    Esperanto: "eo",
    "Scottish Gaelic": "gd",
    Somali: "so",
    "Southern Sotho": "st",
    Tatar: "tt",
    Tahitian: "ty",
    Tongan: "to",
    Twi: "tw",
    Walloon: "wa",
    Welsh: "cy",
    Venda: "ve",
    Volapük: "vo",
    Interlingue: "ie",
    "Hiri Motu": "ho",
    Igbo: "ig",
    Ido: "io",
    Inuktitut: "iu",
    Inupiaq: "ik",
    "Sichuan Yi": "ii",
    Yoruba: "yo",
    Zhuang: "za",
    Tsonga: "ts",
    Zulu: "zu",
};

// ********************* Server连接检查 *********************
async function clearSavedServerCredential(service?: string) {
    const normalizedService = (service || "").trim();
    const serverUrl = (getPref("new_serverip")?.toString() || "")
        .trim()
        .replace(/\/+$/, "");
    if (!serverUrl || !normalizedService) return;
    try {
        const response = await axios.post(
            `${serverUrl}/api/llm-api/clear`,
            { service: normalizedService },
            { timeout: 5000, headers: { "Content-Type": "application/json" } },
        );
        ztoolkit.log(
            `[llm-api-clear] ${normalizedService} cleared:`,
            response.data?.cleared,
        );
    } catch {
        ztoolkit.log("[llm-api-clear] failed:", normalizedService);
    }
}

function syncPrefServerUrlInput(newUrl: string) {
    setPref("new_serverip", newUrl);
    const doc = addon.data.prefs?.window?.document;
    const input = doc?.getElementById(
        `zotero-prefpane-${config.addonRef}-new_serverip`,
    ) as HTMLInputElement | null;
    if (input) {
        input.value = newUrl;
    }
}

export function openServerWebDashboard() {
    const doc = addon.data.prefs?.window?.document;
    const input = doc?.getElementById(
        `zotero-prefpane-${config.addonRef}-new_serverip`,
    ) as HTMLInputElement | null;
    const raw = (
        input?.value ??
        getPref("new_serverip")?.toString() ??
        ""
    ).trim();
    try {
        const serverUrl = normalizeServerAddress(raw);
        Zotero.launchURL(`${serverUrl}/`);
    } catch (error) {
        const message =
            formatServerRequestError(
                error,
                (key, args) => getString(key, { args }),
                "connection-test",
            ) ?? errorMessage(error);
        showActionableErrorDialog({
            text: getString,
            message,
            fallbackAlert: (msg) => ztoolkit.getGlobal("alert")(msg),
            openUrl: (url) => Zotero.launchURL(url),
        });
    }
}

// 新增：测试Server连接功能的实现
// 使用axios请求/health端点来验证服务器是否正常运行
// 本机地址连接失败时自动探测并同步空闲端口（8890-8899）
async function checkServerConnection() {
    const checkId = ++probeGeneration;
    lastHealth = undefined;
    renderComponents();
    const serverUrl = getPref("new_serverip")?.toString() || "";

    const progressWindow = new ztoolkit.ProgressWindow(
        getString("settings-connectionTitle"),
        { closeOnClick: false, closeTime: -1 },
    ).createLine({
        text: getString("settings-checking"),
        type: "default",
        progress: 50,
    });
    progressWindow.show();

    try {
        const result = await discoverLocalServerHealth(
            serverUrl,
            (url) =>
                axios.get(url, {
                    timeout: 10000,
                    headers: { "Content-Type": "application/json" },
                    validateStatus: () => true,
                }),
            {
                probeGet: (url) =>
                    axios.get(url, {
                        timeout: 1500,
                        headers: { "Content-Type": "application/json" },
                        validateStatus: () => true,
                    }),
                readDiscoveryPort: readLocalPortDiscoveryFile,
            },
        );
        if (result.autoSynced) {
            syncPrefServerUrlInput(result.serverUrl);
        }
        if (checkId === probeGeneration) {
            void showComponents(result, checkId);
        }
        const version = result.version;
        const upgrade = serverUpdateHint(
            result.serverUrl,
            version,
            pluginVersion,
        );
        ztoolkit.log("Server connection succeeded:", version);
        progressWindow.changeLine({
            text: getString("settings-successLine", { args: { version } }),
            type: "success",
            progress: 100,
        });
        setTimeout(() => {
            progressWindow.close();
            ztoolkit.getGlobal("alert")(
                [
                    getString("settings-successLine", { args: { version } }),
                    result.serverUrl,
                    upgrade && getString(upgrade),
                    result.autoSynced
                        ? getString("settings-synced", {
                              args: { url: result.previousServerUrl },
                          })
                        : "",
                ]
                    .filter(Boolean)
                    .join("\n"),
            );
        }, 1000);
    } catch (error) {
        const message =
            formatServerRequestError(
                error,
                (key, args) => getString(key, { args }),
                "connection-test",
            ) ?? errorMessage(error);
        ztoolkit.log("Server connection failed:", message);

        progressWindow.changeLine({
            text: message.split("\n", 1)[0],
            type: "error",
            progress: 100,
        });
        setTimeout(() => {
            progressWindow.close();
            showActionableErrorDialog({
                text: getString,
                message,
                serverUrl,
                fallbackAlert: (msg) => ztoolkit.getGlobal("alert")(msg),
                openUrl: (url) => Zotero.launchURL(url),
            });
        }, 1500);
    }
}
