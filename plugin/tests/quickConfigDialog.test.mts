import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";
import * as omni from "../src/modules/omniPaper.ts";
import {
    WENYI_DEFAULTS,
    wenyiExportOptions,
    wenyiPipelineOptions,
    wenyiPromptGenre,
} from "../src/modules/wenyiConfig.ts";

const xhtmlSource = fs.readFileSync(
    new URL("../addon/content/quickConfig.xhtml", import.meta.url),
    "utf8",
);

function transpileModule(relPath: string): string {
    const raw = fs.readFileSync(new URL(relPath, import.meta.url), "utf8");
    return ts.transpileModule(raw, {
        compilerOptions: {
            module: ts.ModuleKind.CommonJS,
            target: ts.ScriptTarget.ES2022,
        },
    }).outputText;
}

const shortcutJs = transpileModule("../src/modules/quickConfigShortcut.ts");
const quickConfigJs = transpileModule("../src/modules/quickConfig.ts");

interface MockEvent {
    type: string;
    target: unknown;
    currentTarget: unknown;
    defaultPrevented: boolean;
    propagationStopped: boolean;
    key?: string;
    code?: string;
    ctrlKey?: boolean;
    altKey?: boolean;
    shiftKey?: boolean;
    metaKey?: boolean;
    repeat?: boolean;
    isComposing?: boolean;
    preventDefault(): void;
    stopPropagation(): void;
}

type EventListenerFn = (event: MockEvent) => void;

class MockElement {
    readonly tagName: string;
    readonly localName: string;
    readonly ownerDocument: MockDocument;
    parentNode: MockElement | null = null;
    children: MockElement[] = [];
    disabled = false;
    checked = false;
    readOnly = false;
    style: Record<string, string> = {};

    private readonly attrs = new Map<string, string>();
    private readonly listeners = new Map<string, EventListenerFn[]>();
    private _text = "";
    private _inputValue = "";
    private _selectValue: string | null = null;

    constructor(
        ownerDocument: MockDocument,
        tagName: string,
        attrs: Record<string, string> = {},
    ) {
        this.ownerDocument = ownerDocument;
        this.localName = tagName.toLowerCase();
        this.tagName = this.localName.toUpperCase();
        for (const [k, v] of Object.entries(attrs)) {
            this.setAttribute(k, v);
        }
    }

    get id(): string {
        return this.attrs.get("id") ?? "";
    }

    set id(next: string) {
        this.setAttribute("id", next);
    }

    get hidden(): boolean {
        return this.attrs.has("hidden");
    }

    set hidden(flag: boolean) {
        if (flag) {
            this.attrs.set("hidden", "hidden");
        } else {
            this.attrs.delete("hidden");
        }
    }

    get textContent(): string {
        if (!this.children.length) return this._text;
        return (
            this._text +
            this.children.map((child) => child.textContent).join("")
        );
    }

    set textContent(val: string) {
        this.children = [];
        this._text = String(val ?? "");
    }

    appendText(chunk: string): void {
        this._text += chunk;
    }

    get options(): MockElement[] {
        return this.children.filter((c) => c.localName === "option");
    }

    get value(): string {
        if (this.localName === "select") {
            const opts = this.options;
            if (
                this._selectValue !== null &&
                opts.some((o) => o.value === this._selectValue)
            ) {
                return this._selectValue;
            }
            return opts[0]?.value ?? "";
        }
        if (this.localName === "option") {
            return this.attrs.get("value") ?? this.textContent.trim();
        }
        return this._inputValue;
    }

    set value(next: string) {
        const str = String(next ?? "");
        if (this.localName === "select") {
            this._selectValue = this.options.some((o) => o.value === str)
                ? str
                : "";
            return;
        }
        if (this.localName === "option") {
            this.setAttribute("value", str);
            return;
        }
        this._inputValue = str;
    }

    getAttribute(name: string): string | null {
        return this.attrs.has(name) ? this.attrs.get(name)! : null;
    }

    setAttribute(name: string, value: string): void {
        const prevId = this.attrs.get("id");
        this.attrs.set(name, String(value));
        if (name === "id") {
            if (prevId) this.ownerDocument.unregisterId(prevId, this);
            if (value) this.ownerDocument.registerId(value, this);
        } else if (name === "disabled") {
            this.disabled = true;
        } else if (name === "readonly") {
            this.readOnly = true;
        } else if (name === "checked") {
            this.checked = true;
        } else if (name === "value" && this.localName !== "option") {
            this._inputValue = String(value);
        }
    }

    removeAttribute(name: string): void {
        if (name === "id") {
            const prevId = this.attrs.get("id");
            if (prevId) this.ownerDocument.unregisterId(prevId, this);
        } else if (name === "disabled") {
            this.disabled = false;
        } else if (name === "readonly") {
            this.readOnly = false;
        }
        this.attrs.delete(name);
    }

    hasAttribute(name: string): boolean {
        return this.attrs.has(name);
    }

    appendChild(child: MockElement): MockElement {
        child.parentNode = this;
        this.children.push(child);
        if (child.id) {
            this.ownerDocument.registerTree(child);
        }
        if (
            this.localName === "select" &&
            this._selectValue === null &&
            child.localName === "option"
        ) {
            this._selectValue = child.value;
        }
        return child;
    }

    replaceChildren(...nodes: MockElement[]): void {
        for (const old of this.children) {
            this.ownerDocument.unregisterTree(old);
            old.parentNode = null;
        }
        this.children = [];
        this._text = "";
        if (this.localName === "select") {
            this._selectValue = null;
        }
        for (const node of nodes) {
            this.appendChild(node);
        }
    }

    addEventListener(type: string, fn: EventListenerFn): void {
        const list = this.listeners.get(type) ?? [];
        if (!list.includes(fn)) list.push(fn);
        this.listeners.set(type, list);
    }

    removeEventListener(type: string, fn: EventListenerFn): void {
        const list = this.listeners.get(type);
        if (!list) return;
        const idx = list.indexOf(fn);
        if (idx >= 0) list.splice(idx, 1);
    }

    dispatch(
        type: string,
        init: Partial<MockEvent> = {},
        bubbles = true,
    ): MockEvent {
        const event: MockEvent = {
            type,
            target: init.target ?? this,
            currentTarget: this,
            defaultPrevented: false,
            propagationStopped: false,
            ...init,
            preventDefault() {
                this.defaultPrevented = true;
            },
            stopPropagation() {
                this.propagationStopped = true;
            },
        };
        MockElement.propagate(this, type, event, bubbles);
        if (
            bubbles &&
            !event.propagationStopped &&
            this.ownerDocument.defaultView
        ) {
            this.ownerDocument.defaultView.dispatchFromDocument(event);
        }
        return event;
    }

    private static propagate(
        start: MockElement,
        type: string,
        event: MockEvent,
        bubbles: boolean,
    ): void {
        let cursor: MockElement | null = start;
        while (cursor) {
            event.currentTarget = cursor;
            const list = [...(cursor.listeners.get(type) ?? [])];
            for (const fn of list) {
                fn(event);
            }
            if (!bubbles || event.propagationStopped) break;
            cursor = cursor.parentNode;
        }
    }

    focus(): void {
        if (this.disabled) return;
        this.ownerDocument.activeElement = this;
        this.dispatch("focus", {}, false);
    }

    blur(): void {
        if (this.ownerDocument.activeElement === this) {
            this.ownerDocument.activeElement = null;
        }
        this.dispatch("blur", {}, false);
    }

    click(): void {
        if (this.disabled) return;
        if (
            this.localName === "input" &&
            this.getAttribute("type") === "checkbox"
        ) {
            this.checked = !this.checked;
            this.dispatch("change");
        }
        this.dispatch("click");
    }
}

class MockDocument {
    defaultView: MockWindow | null = null;
    documentElement: MockElement | null = null;
    activeElement: MockElement | null = null;
    private readonly byId = new Map<string, MockElement>();

    createElementNS(namespace: string, tagName: string): MockElement {
        assert.equal(namespace, "http://www.w3.org/1999/xhtml");
        return new MockElement(this, tagName);
    }

    getElementById(id: string): MockElement | null {
        return this.byId.get(id) ?? null;
    }

    registerId(id: string, el: MockElement): void {
        this.byId.set(id, el);
    }

    unregisterId(id: string, el: MockElement): void {
        if (this.byId.get(id) === el) {
            this.byId.delete(id);
        }
    }

    registerTree(root: MockElement): void {
        if (root.id) this.byId.set(root.id, root);
        for (const child of root.children) this.registerTree(child);
    }

    unregisterTree(root: MockElement): void {
        if (root.id && this.byId.get(root.id) === root) {
            this.byId.delete(root.id);
        }
        for (const child of root.children) this.unregisterTree(child);
    }
}

class MockWindow {
    readonly document: MockDocument;
    arguments?: unknown[];
    closed = false;
    focusedCount = 0;
    sizeToContentCount = 0;
    alerts: string[] = [];

    private readonly captureListeners = new Map<
        string,
        Array<{ fn: EventListenerFn; once: boolean }>
    >();
    private readonly bubbleListeners = new Map<
        string,
        Array<{ fn: EventListenerFn; once: boolean }>
    >();

    constructor(doc: MockDocument, args?: unknown[]) {
        this.document = doc;
        this.document.defaultView = this;
        this.arguments = args;
    }

    addEventListener(
        type: string,
        fn: EventListenerFn,
        options?: boolean | { capture?: boolean; once?: boolean },
    ): void {
        const capture =
            typeof options === "boolean" ? options : Boolean(options?.capture);
        const once = typeof options === "object" && Boolean(options?.once);
        const store = capture ? this.captureListeners : this.bubbleListeners;
        const list = store.get(type) ?? [];
        list.push({ fn, once });
        store.set(type, list);
    }

    removeEventListener(
        type: string,
        fn: EventListenerFn,
        options?: boolean | { capture?: boolean },
    ): void {
        const capture =
            typeof options === "boolean" ? options : Boolean(options?.capture);
        const store = capture ? this.captureListeners : this.bubbleListeners;
        const list = store.get(type);
        if (!list) return;
        const idx = list.findIndex((entry) => entry.fn === fn);
        if (idx >= 0) list.splice(idx, 1);
    }

    private fireList(
        store: Map<string, Array<{ fn: EventListenerFn; once: boolean }>>,
        type: string,
        event: MockEvent,
    ): void {
        const list = store.get(type);
        if (!list?.length) return;
        const snapshot = [...list];
        for (const entry of snapshot) {
            if (entry.once) {
                const idx = list.indexOf(entry);
                if (idx >= 0) list.splice(idx, 1);
            }
            entry.fn(event);
        }
    }

    dispatchFromDocument(event: MockEvent): void {
        event.currentTarget = this;
        this.fireList(this.bubbleListeners, event.type, event);
    }

    dispatchWindowEvent(
        type: string,
        init: Partial<MockEvent> = {},
    ): MockEvent {
        const event: MockEvent = {
            type,
            target: init.target ?? this.document.activeElement ?? this,
            currentTarget: this,
            defaultPrevented: false,
            propagationStopped: false,
            ...init,
            preventDefault() {
                this.defaultPrevented = true;
            },
            stopPropagation() {
                this.propagationStopped = true;
            },
        };
        this.fireList(this.captureListeners, type, event);
        if (!event.propagationStopped) {
            this.fireList(this.bubbleListeners, type, event);
        }
        return event;
    }

    focus(): void {
        this.focusedCount++;
    }

    sizeToContent(): void {
        this.sizeToContentCount++;
    }

    alert(msg: string): void {
        this.alerts.push(String(msg));
    }

    close(): void {
        if (this.closed) return;
        this.closed = true;
        this.dispatchWindowEvent("unload");
    }
}

function parseQuickConfigXhtml(xhtml: string): {
    doc: MockDocument;
    inlineScript: string;
} {
    let inlineScript = "";
    const withoutScript = xhtml.replace(
        /<script\b[^>]*>([\s\S]*?)<\/script>/gi,
        (_, body: string) => {
            inlineScript += body
                .replace(/\/\/\s*<!\[CDATA\[/g, "")
                .replace(/\/\/\s*\]\]>/g, "");
            return "";
        },
    );
    const cleaned = withoutScript
        .replace(/<\?[\s\S]*?\?>/g, "")
        .replace(/<!DOCTYPE[^>]*>/gi, "")
        .replace(/<!--[\s\S]*?-->/g, "")
        .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, "");

    const doc = new MockDocument();
    const stack: MockElement[] = [];
    const tokenRe = /<\/?([a-zA-Z0-9:_-]+)([^>]*?)(\/?)>|([^<]+)/g;

    for (const match of cleaned.matchAll(tokenRe)) {
        const [raw, rawTag, rawAttrs, selfClosing, textChunk] = match;
        if (textChunk !== undefined) {
            const top = stack[stack.length - 1];
            if (top && textChunk.trim()) {
                top.appendText(textChunk.replace(/\s+/g, " ").trim());
            }
            continue;
        }
        if (raw.startsWith("</")) {
            const closingName = rawTag.toLowerCase();
            const popped = stack.pop();
            assert.equal(
                popped?.localName,
                closingName,
                `Mismatched XHTML closing tag </${closingName}>`,
            );
            continue;
        }
        const attrs: Record<string, string> = {};
        for (const attrMatch of rawAttrs.matchAll(
            /([a-zA-Z0-9:_-]+)\s*=\s*"([^"]*)"/g,
        )) {
            attrs[attrMatch[1]] = attrMatch[2];
        }
        const el = new MockElement(doc, rawTag, attrs);
        const parent = stack[stack.length - 1];
        if (parent) {
            parent.appendChild(el);
        } else {
            doc.documentElement = el;
            doc.registerTree(el);
        }
        if (!selfClosing) {
            stack.push(el);
        }
    }
    assert.equal(stack.length, 0, "Unclosed tags in quickConfig.xhtml");
    assert.ok(doc.documentElement, "Missing root <html> in quickConfig.xhtml");
    return { doc, inlineScript };
}

interface MockItem {
    id: number;
    parentItemID?: number;
    title?: string;
    attachment?: boolean;
    regular?: boolean;
    isAttachment(): boolean;
    isRegularItem(): boolean;
    getField(field: string): string;
}

function makeItem(spec: {
    id: number;
    title?: string;
    attachment?: boolean;
    parentItemID?: number;
}): MockItem {
    return {
        id: spec.id,
        parentItemID: spec.parentItemID,
        title: spec.title ?? "",
        attachment: Boolean(spec.attachment),
        regular: !spec.attachment,
        isAttachment() {
            return Boolean(spec.attachment);
        },
        isRegularItem() {
            return !spec.attachment;
        },
        getField(field: string) {
            return field === "title" ? (spec.title ?? "") : "";
        },
    };
}

interface HarnessOptions {
    isMac?: boolean;
    prefs?: Record<string, unknown>;
    llmApis?: Array<Record<string, unknown>>;
    selectedItems?: MockItem[];
    itemsById?: Record<number, MockItem>;
    selectedTabId?: string;
    readersByTabId?: Record<string, { itemID?: number }>;
    readers?: Array<{
        tabID?: string;
        _window?: MockWindow;
        _iframeWindow?: MockWindow;
        _initPromise?: Promise<void>;
        _internalReader?: {
            _primaryView?: {
                _iframeWindow?: MockWindow;
                initializedPromise?: Promise<void>;
            };
            _secondaryView?: {
                _iframeWindow?: MockWindow;
                initializedPromise?: Promise<void>;
            };
        };
        itemID?: number;
    }>;
}

function createQuickConfigHarness(options: HarnessOptions = {}) {
    const isMac = Boolean(options.isMac);
    const prefs: Record<string, unknown> = {
        engine: "pdf2zh_next",
        engineSelect: "pdf2zh_next",
        next_service: "siliconflowfree",
        next_serviceSelect: "siliconflowfree",
        service: "bing",
        serviceSelect: "bing",
        omniService: "",
        sourceLang: "en",
        sourceLangSelect: "en",
        targetLang: "zh-CN",
        targetLangSelect: "zh-CN",
        quickConfigShortcut: "Alt+P",
        mono: true,
        "mono-open": false,
        dual: true,
        "dual-open": false,
        "mono-cut": false,
        "dual-cut": false,
        "crop-compare": false,
        compare: false,
        dualMode: "LR",
        skipReferences: false,
        translateTableText: false,
        ignoreCache: false,
        ...Object.fromEntries(
            Object.entries(WENYI_DEFAULTS).map(([k, v]) => [`wenyi.${k}`, v]),
        ),
        ...(options.prefs ?? {}),
    };
    if (options.llmApis && prefs.llmApis === undefined) {
        prefs.llmApis = JSON.stringify(options.llmApis);
    }

    const state = {
        selectedItems: [...(options.selectedItems ?? [])],
        selectedTabId: options.selectedTabId ?? "library",
        readersByTabId: new Map<string, { itemID?: number }>(
            Object.entries(options.readersByTabId ?? {}),
        ),
        itemsById: new Map<number, MockItem>(),
        openedDialogs: [] as Array<{
            url: string;
            name: string;
            features: string;
            win: MockWindow;
        }>,
        openedPrefPanes: [] as string[],
        workerCalls: [] as Array<{
            endpoint: string;
            forceOmni: boolean;
            items: MockItem[];
        }>,
        readerListeners: new Map<string, (ev: { reader?: unknown }) => void>(),
        deadWindows: new WeakSet<object>(),
    };

    for (const item of state.selectedItems) {
        state.itemsById.set(item.id, item);
    }
    for (const [idStr, item] of Object.entries(options.itemsById ?? {})) {
        state.itemsById.set(Number(idStr), item);
    }

    const formatLocale = (
        key: string,
        opts?: { args?: Record<string, unknown> },
    ) => (opts?.args ? `${key}:${JSON.stringify(opts.args)}` : key);

    const llmApiMap = new Map<string, Record<string, unknown>>();
    const loadLLMApisFromPrefs = () => {
        llmApiMap.clear();
        const raw = prefs.llmApis;
        if (typeof raw !== "string" || !raw.trim()) return;
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
            for (const entry of parsed) {
                if (entry?.key && entry?.service) {
                    llmApiMap.set(String(entry.key), entry);
                }
            }
        }
    };

    const mainWin = new MockWindow(new MockDocument());
    (mainWin as unknown as Record<string, unknown>).openDialog = (
        url: string,
        name: string,
        features: string,
        windowArgs: unknown,
    ) => {
        const { doc, inlineScript } = parseQuickConfigXhtml(xhtmlSource);
        const dialogWin = new MockWindow(doc, [windowArgs]);
        state.openedDialogs.push({ url, name, features, win: dialogWin });
        const dialogCtx = vm.createContext({
            window: dialogWin,
            document: doc,
        });
        vm.runInContext(inlineScript, dialogCtx);
        dialogWin.dispatchWindowEvent("DOMContentLoaded");
        return dialogWin;
    };

    const ZoteroMock = {
        isMac,
        getMainWindow: () => mainWin,
        Items: {
            get: (id: number) => state.itemsById.get(id) ?? null,
        },
        Reader: {
            _readers: [...(options.readers ?? [])],
            getByTabID: (tabId: string) =>
                state.readersByTabId.get(tabId) ?? undefined,
            registerEventListener: (
                eventName: string,
                cb: (ev: { reader?: unknown }) => void,
            ) => {
                state.readerListeners.set(eventName, cb);
            },
        },
        Utilities: {
            Internal: {
                openPreferences: (paneId: string) => {
                    state.openedPrefPanes.push(paneId);
                },
            },
        },
    };

    const addonMock = {
        data: {
            alive: true,
            config: {
                addonID: "pdf2zh@guaguastandup.com",
                addonRef: "pdf2zh",
            },
            llmApis: {
                map: llmApiMap,
            },
        },
    };

    const ztoolkitMock = {
        log: () => {},
        getGlobal: (name: string) => {
            if (name === "Zotero_Tabs") {
                return {
                    get selectedID() {
                        return state.selectedTabId;
                    },
                };
            }
            if (name === "ZoteroPane") {
                return {
                    getSelectedItems: () => state.selectedItems,
                };
            }
            return undefined;
        },
    };

    const sandbox = vm.createContext({
        Services: {
            appinfo: {
                OS: isMac ? "Darwin" : "WINNT",
            },
        },
        navigator: {
            platform: isMac ? "MacIntel" : "Win32",
        },
        Components: {
            utils: {
                isDeadWrapper: (w: object) => state.deadWindows.has(w),
            },
        },
        Zotero: ZoteroMock,
        addon: addonMock,
        ztoolkit: ztoolkitMock,
    });

    const shortcutExports: Record<string, unknown> = {};
    vm.runInContext(
        `(function(exports) { ${shortcutJs} })`,
        sandbox,
    )(shortcutExports);

    const moduleMap: Record<string, unknown> = {
        "../../package.json": { config: { addonRef: "pdf2zh" } },
        "../utils/locale": { getString: formatLocale },
        "../utils/prefs": {
            getPref: (k: string) => prefs[k],
            setPref: (k: string, v: unknown) => {
                prefs[k] = v;
            },
        },
        "../utils/window": {
            isWindowAlive: (w?: MockWindow) =>
                Boolean(w && !state.deadWindows.has(w) && !w.closed),
        },
        "./omniPaper": omni,
        "./pdf2zhHelper": {
            PDF2zhHelperFactory: {
                isTrue: (v: unknown) => v === true || v === "true",
                processWorker: async (
                    endpoint: string,
                    forceOmni = false,
                    itemsOverride?: MockItem[],
                ) => {
                    state.workerCalls.push({
                        endpoint,
                        forceOmni,
                        items: itemsOverride ? [...itemsOverride] : [],
                    });
                },
            },
        },
        "./preferenceScript": {
            loadLLMApisFromPrefs,
        },
        "./quickConfigShortcut": shortcutExports,
        "./wenyiConfig": {
            wenyiExportOptions,
            wenyiPipelineOptions,
            wenyiPromptGenre,
        },
    };

    const qcExports: Record<string, any> = {};
    vm.runInContext(
        `(function(require, exports) { ${quickConfigJs} })`,
        sandbox,
    )((specifier: string) => {
        assert.ok(
            specifier in moduleMap,
            `Unexpected require("${specifier}") in quickConfig.ts`,
        );
        return moduleMap[specifier];
    }, qcExports);

    const QuickConfigManager = qcExports.QuickConfigManager as {
        openQuickConfigDialog(sourceWin?: MockWindow): MockWindow | null;
        mountDialog(win: MockWindow, initialItems?: MockItem[]): void;
        registerWindowShortcut(win: MockWindow): void;
        unregisterWindowShortcut(win: MockWindow): void;
        registerReaderShortcuts(): void;
        unregisterAll(): void;
    };
    const resolveQuickTargetItems = qcExports.resolveQuickTargetItems as (
        sourceWin?: MockWindow,
    ) => MockItem[];

    const mountFreshWindow = (initialItems?: MockItem[]) => {
        const { doc } = parseQuickConfigXhtml(xhtmlSource);
        const win = new MockWindow(doc);
        if (initialItems !== undefined) {
            QuickConfigManager.mountDialog(win, initialItems);
        } else {
            QuickConfigManager.mountDialog(win);
        }
        return { win, doc };
    };

    return {
        prefs,
        state,
        mainWin,
        ZoteroMock,
        addonMock,
        QuickConfigManager,
        resolveQuickTargetItems,
        mountFreshWindow,
    };
}

function selectValue(doc: MockDocument, id: string, value: string): void {
    const el = doc.getElementById(id);
    assert.ok(el, `Missing select #${id}`);
    assert.equal(el.disabled, false, `Select #${id} is disabled`);
    assert.ok(
        el.options.some((o) => o.value === value),
        `Select #${id} has no option "${value}" (available: ${el.options.map((o) => o.value).join(", ")})`,
    );
    el.value = value;
    el.dispatch("change");
}

test("openQuickConfigDialog boots quickConfig.xhtml inline script, reuses active window, and cleans up on unload", () => {
    const paperA = makeItem({ id: 101, title: "Attention Is All You Need" });
    const paperB = makeItem({ id: 102, title: "DeepSeek-V3 Technical Report" });
    const harness = createQuickConfigHarness({
        selectedItems: [paperA],
    });

    const dialogWin = harness.QuickConfigManager.openQuickConfigDialog();
    assert.ok(dialogWin);
    assert.equal(harness.state.openedDialogs.length, 1);
    assert.equal(
        harness.state.openedDialogs[0].url,
        "chrome://pdf2zh/content/quickConfig.xhtml",
    );
    assert.match(harness.state.openedDialogs[0].features, /dialog=no/);

    const doc = dialogWin.document;
    assert.equal(
        doc.getElementById("qc-heading")?.textContent,
        "quick-config-title",
    );
    assert.equal(
        doc.getElementById("qc-target-summary")?.textContent,
        'quick-selection-single:{"title":"Attention Is All You Need"}',
    );
    assert.equal(doc.getElementById("qc-save-translate")?.disabled, false);

    // Re-invoking while open focuses and refreshes the existing dialog instead of spawning a second window
    harness.state.selectedItems = [paperA, paperB];
    harness.prefs.llmApis = JSON.stringify([
        {
            key: "ds1",
            service: "deepseek",
            model: "deepseek-v4-flash",
            apiKey: "test-key",
            apiUrl: "https://api.deepseek.com/v1",
            activate: true,
        },
    ]);
    selectValue(doc, "qc-service", "deepseek");
    assert.equal(
        doc.getElementById("qc-api-status")?.getAttribute("data-state"),
        "warn",
    );

    const reusedWin = harness.QuickConfigManager.openQuickConfigDialog();
    assert.equal(reusedWin, dialogWin);
    assert.equal(harness.state.openedDialogs.length, 1);
    assert.equal(dialogWin.focusedCount, 1);
    assert.equal(
        doc.getElementById("qc-api-status")?.getAttribute("data-state"),
        "ok",
    );
    assert.equal(
        doc.getElementById("qc-target-summary")?.textContent,
        'quick-selection-multiple:{"count":2}',
    );

    // Closing triggers unload cleanup so the next call opens a fresh dialog
    dialogWin.close();
    assert.equal(dialogWin.closed, true);
    const secondWin = harness.QuickConfigManager.openQuickConfigDialog();
    assert.ok(secondWin);
    assert.notEqual(secondWin, dialogWin);
    assert.equal(harness.state.openedDialogs.length, 2);

    // unregisterAll closes any active dialog
    harness.QuickConfigManager.unregisterAll();
    assert.equal(secondWin.closed, true);
});

test("all 4 engines switch cards, populate dynamic + custom openai-compatible services, and preserve draft choices", () => {
    const harness = createQuickConfigHarness({
        prefs: {
            engine: "pdf2zh_next",
            next_service: "bing-edge",
            service: "google",
            omniService: "",
        },
        llmApis: [
            {
                key: "custom1",
                service: "my-vllm-cluster",
                apiType: "openai-compatible",
                model: "Qwen2.5-72B-Instruct",
                apiKey: "sk-vllm-key",
                apiUrl: "https://llm.example.org/v1",
                activate: true,
            },
            {
                key: "inactive1",
                service: "openai",
                model: "gpt-4.1-mini",
                apiKey: "sk-inactive",
                apiUrl: "https://api.openai.com/v1",
                activate: false,
            },
        ],
    });
    const { win, doc } = harness.mountFreshWindow([]);

    // 1. pdf2zh_next (2.x): PDF card + 2.x extras visible, legacy bing-edge normalized to bing
    assert.equal(doc.getElementById("qc-engine")?.value, "pdf2zh_next");
    assert.equal(doc.getElementById("qc-options-pdf")?.hidden, false);
    assert.equal(doc.getElementById("qc-next-extras")?.hidden, false);
    assert.equal(doc.getElementById("qc-options-omni")?.hidden, true);
    assert.equal(doc.getElementById("qc-options-wenyi")?.hidden, true);

    const pdf2xValues = doc
        .getElementById("qc-service")!
        .options.map((o) => o.value);
    assert.ok(pdf2xValues.includes("siliconflowfree"));
    assert.ok(pdf2xValues.includes("hymt-local"));
    assert.ok(pdf2xValues.includes("my-vllm-cluster"));
    assert.equal(doc.getElementById("qc-service")?.value, "bing");
    selectValue(doc, "qc-service", "my-vllm-cluster");

    // 2. omni_paper: shared PDF outputs and the paragraph option; offers Automatic, hymt-local, and active omniApi-eligible services
    selectValue(doc, "qc-engine", "omni_paper");
    assert.equal(doc.getElementById("qc-options-pdf")?.hidden, false);
    assert.equal(doc.getElementById("qc-options-omni")?.hidden, false);
    assert.equal(doc.getElementById("qc-refs-row")?.hidden, false);
    assert.equal(doc.getElementById("qc-table-row")?.hidden, false);
    assert.equal(doc.getElementById("qc-options-wenyi")?.hidden, true);

    const omniOpts = doc
        .getElementById("qc-service")!
        .options.map((o) => [o.value, o.textContent]);
    assert.deepEqual(
        omniOpts.map(([id]) => id),
        [
            "",
            ...omni.SERVICES_PDF2X.map(([id]) => id).filter(
                (id) => id !== "google" && id !== "siliconflowfree",
            ),
            "my-vllm-cluster",
        ],
    );
    assert.equal(omniOpts.find(([id]) => id === "deepseek")?.[1], "DeepSeek");
    assert.match(omniOpts[0][1], /my-vllm-cluster/);
    assert.equal(omniOpts.at(-1)?.[1], "my-vllm-cluster");
    assert.doesNotMatch(JSON.stringify(omniOpts), /Qwen2/);
    selectValue(doc, "qc-service", "hymt-local");

    // 3. wenyi: only Wenyi card visible; service locked to DeepSeek
    selectValue(doc, "qc-engine", "wenyi");
    assert.equal(doc.getElementById("qc-options-pdf")?.hidden, true);
    assert.equal(doc.getElementById("qc-options-omni")?.hidden, true);
    assert.equal(doc.getElementById("qc-options-wenyi")?.hidden, false);
    assert.equal(doc.getElementById("qc-service")?.disabled, true);
    assert.deepEqual(
        doc.getElementById("qc-service")!.options.map((o) => o.value),
        ["deepseek"],
    );

    // 4. pdf2zh (1.x): PDF card visible WITHOUT 2.x extras; includes 1.x + custom openai-compatible services
    selectValue(doc, "qc-engine", "pdf2zh");
    assert.equal(doc.getElementById("qc-options-pdf")?.hidden, false);
    assert.equal(doc.getElementById("qc-next-extras")?.hidden, true);
    assert.equal(doc.getElementById("qc-service")?.disabled, false);
    const pdf1xValues = doc
        .getElementById("qc-service")!
        .options.map((o) => o.value);
    assert.ok(pdf1xValues.includes("argos"));
    assert.ok(pdf1xValues.includes("my-vllm-cluster"));
    assert.ok(!pdf1xValues.includes("siliconflowfree"));
    assert.equal(doc.getElementById("qc-service")?.value, "google");
    selectValue(doc, "qc-service", "argos");

    // Switching back across engines retains each engine's draft service selection
    selectValue(doc, "qc-engine", "pdf2zh_next");
    assert.equal(doc.getElementById("qc-service")?.value, "my-vllm-cluster");
    selectValue(doc, "qc-engine", "omni_paper");
    assert.equal(doc.getElementById("qc-service")?.value, "hymt-local");
    assert.ok(win.sizeToContentCount >= 5);
});

test("live API status pill distinguishes keyless services, active keys, missing keys, and OmniPaper resolution", () => {
    const harness = createQuickConfigHarness({
        prefs: {
            engine: "pdf2zh_next",
            next_service: "siliconflowfree",
            omniService: "",
        },
        llmApis: [
            {
                key: "oai-active",
                service: "openai",
                model: "gpt-4.1-mini",
                apiKey: "sk-openai-valid",
                apiUrl: "https://api.openai.com/v1",
                activate: true,
            },
            {
                key: "ds-empty",
                service: "deepseek",
                model: "deepseek-v4-flash",
                apiKey: "   ",
                apiUrl: "https://api.deepseek.com/v1",
                activate: true,
            },
        ],
    });
    const { doc } = harness.mountFreshWindow([]);
    const statusBox = doc.getElementById("qc-api-status")!;
    const statusText = doc.getElementById("qc-api-status-text")!;

    // Keyless services: siliconflowfree & hymt-local -> ok / quick-status-nokey
    assert.equal(statusBox.getAttribute("data-state"), "ok");
    assert.equal(statusText.textContent, "quick-status-nokey");

    selectValue(doc, "qc-service", "hymt-local");
    assert.equal(statusBox.getAttribute("data-state"), "ok");
    assert.equal(statusText.textContent, "quick-status-nokey");

    // Missing/blank API key: deepseek -> warn / quick-status-missing
    selectValue(doc, "qc-service", "deepseek");
    assert.equal(statusBox.getAttribute("data-state"), "warn");
    assert.equal(statusText.textContent, "quick-status-missing");

    // Active API key: openai -> ok / quick-status-ready with model
    selectValue(doc, "qc-service", "openai");
    assert.equal(statusBox.getAttribute("data-state"), "ok");
    assert.equal(
        statusText.textContent,
        'quick-status-ready:{"model":"gpt-4.1-mini"}',
    );

    // Wenyi without active DeepSeek key -> warn
    selectValue(doc, "qc-engine", "wenyi");
    assert.equal(statusBox.getAttribute("data-state"), "warn");
    assert.equal(statusText.textContent, "quick-status-missing");

    // OmniPaper Automatic ("") resolves single active openai profile -> ok
    selectValue(doc, "qc-engine", "omni_paper");
    assert.equal(doc.getElementById("qc-service")?.value, "");
    assert.equal(statusBox.getAttribute("data-state"), "ok");
    assert.equal(
        statusText.textContent,
        'quick-status-ready:{"model":"gpt-4.1-mini"}',
    );

    // OmniPaper explicit hymt-local -> ok / quick-status-nokey
    selectValue(doc, "qc-service", "hymt-local");
    assert.equal(statusBox.getAttribute("data-state"), "ok");
    assert.equal(statusText.textContent, "quick-status-nokey");

    // OmniPaper with no configured APIs and Automatic ("") -> warn
    const emptyOmniHarness = createQuickConfigHarness({
        prefs: {
            engine: "omni_paper",
            omniService: "",
            next_service: "deepseek",
        },
        llmApis: [],
    });
    const emptyDoc = emptyOmniHarness.mountFreshWindow([]).doc;
    assert.equal(
        emptyDoc.getElementById("qc-api-status")?.getAttribute("data-state"),
        "warn",
    );
    assert.equal(
        emptyDoc.getElementById("qc-api-status-text")?.textContent,
        "quick-status-missing",
    );
});

test("OmniPaper filters target languages to supported codes and normalizes unsupported or alias codes", () => {
    // Saved targetLang "ja" stays selected under omni_paper
    const harnessJa = createQuickConfigHarness({
        prefs: {
            engine: "pdf2zh_next",
            targetLang: "ja",
        },
    });
    const { doc } = harnessJa.mountFreshWindow([]);
    const tgtSelect = doc.getElementById("qc-target-lang")!;

    assert.equal(tgtSelect.value, "ja");
    assert.ok(tgtSelect.options.some((o) => o.value === "ja"));
    assert.ok(tgtSelect.options.some((o) => o.value === "ru"));

    selectValue(doc, "qc-engine", "omni_paper");
    assert.deepEqual(
        tgtSelect.options.map((o) => o.value),
        [
            "zh-CN",
            "zh-TW",
            "en",
            "fr",
            "de",
            "es",
            "ja",
            "ko",
            "it",
            "pt",
            "pt-BR",
            "nl",
            "sv",
        ],
    );
    assert.equal(tgtSelect.value, "ja");

    // Selecting "fr" in omni_paper preserves "fr" when switching back to pdf2zh_next
    selectValue(doc, "qc-target-lang", "fr");
    selectValue(doc, "qc-engine", "pdf2zh_next");
    assert.equal(tgtSelect.value, "fr");
    assert.ok(tgtSelect.options.some((o) => o.value === "ja"));
    assert.ok(tgtSelect.options.some((o) => o.value === "pt-BR"));

    // Alias "zh-Hant" normalizes to "zh-TW" when mounting directly in omni_paper
    const harnessHant = createQuickConfigHarness({
        prefs: {
            engine: "omni_paper",
            targetLang: "zh-Hant",
        },
    });
    const hantDoc = harnessHant.mountFreshWindow([]).doc;
    assert.equal(hantDoc.getElementById("qc-target-lang")?.value, "zh-TW");
});

test("Wenyi 3-draft synthesis locks polish checkbox, preserves underlying polish pref, and restores it when unchecked", () => {
    const harness = createQuickConfigHarness({
        prefs: {
            engine: "wenyi",
            "wenyi.prompt_genre": "academic",
            "wenyi.translation_mode": "standard",
            "wenyi.polish": "false",
            "wenyi.book_understanding": "false",
            "wenyi.mono": "true",
            "wenyi.bilingual": "false",
        },
    });
    const { win, doc } = harness.mountFreshWindow([]);
    const threeEl = doc.getElementById("qc-wenyi-three")!;
    const polishEl = doc.getElementById("qc-wenyi-polish")!;

    assert.equal(threeEl.checked, false);
    assert.equal(polishEl.checked, false);
    assert.equal(polishEl.disabled, false);

    // Enabling 3-draft forces polish checked + disabled
    threeEl.click();
    assert.equal(threeEl.checked, true);
    assert.equal(polishEl.checked, true);
    assert.equal(polishEl.disabled, true);

    // Unchecking 3-draft unlocks polish and restores saved "false" choice
    threeEl.click();
    assert.equal(threeEl.checked, false);
    assert.equal(polishEl.disabled, false);
    assert.equal(polishEl.checked, false);

    // Re-check 3-draft, switch to literary + bilingual, and Save only:
    // wenyi.translation_mode becomes "three_draft_synthesis" while wenyi.polish remains "false"
    threeEl.click();
    selectValue(doc, "qc-wenyi-genre", "literary");
    doc.getElementById("qc-wenyi-dual")!.click();
    doc.getElementById("qc-wenyi-book")!.click();
    doc.getElementById("qc-save")!.click();

    assert.equal(win.closed, true);
    assert.equal(harness.prefs.engine, "wenyi");
    assert.equal(harness.prefs["wenyi.prompt_genre"], "literary");
    assert.equal(
        harness.prefs["wenyi.translation_mode"],
        "three_draft_synthesis",
    );
    assert.equal(harness.prefs["wenyi.polish"], "false");
    assert.equal(harness.prefs["wenyi.bilingual"], "true");
    assert.equal(harness.prefs["wenyi.book_understanding"], "true");

    // Regression #1: Re-opening with saved 3-draft mode (while wenyi.polish="false")
    // starts with polish locked, and unchecking 3-draft restores polish=false instead of clobbering it!
    const reopened = harness.mountFreshWindow([]);
    const reThree = reopened.doc.getElementById("qc-wenyi-three")!;
    const rePolish = reopened.doc.getElementById("qc-wenyi-polish")!;
    assert.equal(reThree.checked, true);
    assert.equal(rePolish.checked, true);
    assert.equal(rePolish.disabled, true);
    reThree.click();
    assert.equal(rePolish.disabled, false);
    assert.equal(rePolish.checked, false);
    reopened.doc.getElementById("qc-save")!.click();
    assert.equal(harness.prefs["wenyi.translation_mode"], "standard");
    assert.equal(harness.prefs["wenyi.polish"], "false");

    // And when saved polish="true" in standard mode, unchecking 3-draft restores true
    harness.prefs["wenyi.polish"] = "true";
    const standardTrue = harness.mountFreshWindow([]);
    const stThree = standardTrue.doc.getElementById("qc-wenyi-three")!;
    const stPolish = standardTrue.doc.getElementById("qc-wenyi-polish")!;
    assert.equal(stThree.checked, false);
    assert.equal(stPolish.checked, true);
    stThree.click();
    assert.equal(stPolish.disabled, true);
    stThree.click();
    assert.equal(stPolish.disabled, false);
    assert.equal(stPolish.checked, true);
});

test("target items resolve from both ZoteroPane selection and active Zotero PDF Reader tab", () => {
    const libraryPaper = makeItem({
        id: 10,
        title: "Library Background Selection",
    });
    const readerParent = makeItem({
        id: 20,
        title: "Active Reader Tab Paper",
    });
    const readerPdf = makeItem({
        id: 21,
        title: "2401.12345.pdf",
        attachment: true,
        parentItemID: 20,
    });

    const harness = createQuickConfigHarness({
        selectedItems: [libraryPaper],
        itemsById: {
            10: libraryPaper,
            20: readerParent,
            21: readerPdf,
        },
        selectedTabId: "reader-tab-1",
        readersByTabId: {
            "reader-tab-1": { itemID: 21 },
        },
    });

    // 1. Active Reader tab takes precedence over ZoteroPane selection and displays parent title
    assert.deepEqual(
        Array.from(harness.resolveQuickTargetItems(), (i) => i.id),
        [21],
    );
    const readerMount = harness.mountFreshWindow();
    assert.equal(
        readerMount.doc
            .getElementById("qc-target-summary")
            ?.getAttribute("data-has-items"),
        "true",
    );
    assert.equal(
        readerMount.doc.getElementById("qc-target-summary")?.textContent,
        'quick-selection-single:{"title":"Active Reader Tab Paper"}',
    );
    assert.equal(
        readerMount.doc.getElementById("qc-save-translate")?.disabled,
        false,
    );

    // 2. Switching back to Library tab ("library" or Zotero 7 "zotero-pane") falls back to ZoteroPane.getSelectedItems()
    harness.state.selectedTabId = "zotero-pane";
    assert.deepEqual(
        Array.from(harness.resolveQuickTargetItems(), (i) => i.id),
        [10],
    );
    const libMount = harness.mountFreshWindow();
    assert.equal(
        libMount.doc.getElementById("qc-target-summary")?.textContent,
        'quick-selection-single:{"title":"Library Background Selection"}',
    );

    // 3. Empty selection disables "Save & translate now" while keeping "Save only" enabled
    harness.state.selectedItems = [];
    const emptyMount = harness.mountFreshWindow();
    assert.equal(
        emptyMount.doc
            .getElementById("qc-target-summary")
            ?.getAttribute("data-has-items"),
        "false",
    );
    assert.equal(
        emptyMount.doc.getElementById("qc-target-summary")?.textContent,
        "quick-selection-none",
    );
    assert.equal(
        emptyMount.doc.getElementById("qc-save-translate")?.disabled,
        true,
    );
    assert.equal(emptyMount.doc.getElementById("qc-save")?.disabled, false);
});

test("Save only vs Save & translate now, output validation guard, shared checkboxes, and Ctrl+Enter / Escape shortcuts", () => {
    const targetPaper = makeItem({ id: 55, title: "Scaling Laws Paper" });
    const harness = createQuickConfigHarness({
        selectedItems: [targetPaper],
    });

    // 1. Validation guard blocks saving when both mono and dual outputs are unchecked
    const first = harness.mountFreshWindow();
    first.doc.getElementById("qc-mono")!.click(); // true -> false
    first.doc.getElementById("qc-dual")!.click(); // true -> false
    first.doc.getElementById("qc-save-translate")!.click();
    assert.deepEqual(first.win.alerts, ["operation-error-no-output-selected"]);
    assert.equal(first.win.closed, false);
    assert.equal(harness.state.workerCalls.length, 0);

    // Re-enable mono, sync shared checkboxes across cards, change 2.x options, and click "Save only"
    first.doc.getElementById("qc-mono")!.click(); // false -> true
    first.doc.getElementById("qc-mono-open")!.click(); // shares mono, not paragraph output
    first.doc.getElementById("qc-ignore-cache")!.click();
    assert.equal(first.doc.getElementById("qc-omni-open")?.checked, false);
    assert.equal(first.doc.getElementById("qc-wenyi-mono-open")?.checked, true);
    assert.equal(first.doc.getElementById("qc-ignore-cache")?.checked, true);

    first.doc.getElementById("qc-skip-refs")!.click();
    first.doc.getElementById("qc-table-text")!.click();
    selectValue(first.doc, "qc-dual-mode", "TB");
    selectValue(first.doc, "qc-target-lang", "de");
    first.doc.getElementById("qc-save")!.click();

    assert.equal(first.win.closed, true);
    assert.equal(harness.state.workerCalls.length, 0);
    assert.equal(harness.prefs.mono, true);
    assert.equal(harness.prefs.dual, false);
    assert.equal(harness.prefs["mono-open"], true);
    assert.equal(harness.prefs.dualMode, "TB");
    assert.equal(harness.prefs.skipReferences, true);
    assert.equal(harness.prefs.translateTableText, true);
    assert.equal(harness.prefs.ignoreCache, true);
    assert.equal(harness.prefs.targetLang, "de");
    assert.equal(harness.prefs.targetLangSelect, "de");

    // 2. "Save & translate now" writes prefs, closes dialog, and dispatches processWorker("translate", false, targets)
    const second = harness.mountFreshWindow();
    selectValue(second.doc, "qc-engine", "omni_paper");
    selectValue(second.doc, "qc-service", "hymt-local");
    second.doc.getElementById("qc-save-translate")!.click();

    assert.equal(second.win.closed, true);
    assert.equal(harness.prefs.engine, "omni_paper");
    assert.equal(harness.prefs.engineSelect, "omni_paper");
    assert.equal(harness.prefs.omniService, "hymt-local");
    assert.equal(harness.state.workerCalls.length, 1);
    assert.equal(harness.state.workerCalls[0].endpoint, "translate");
    assert.equal(harness.state.workerCalls[0].forceOmni, false);
    assert.deepEqual(
        harness.state.workerCalls[0].items.map((i) => i.id),
        [55],
    );

    // 3. Ctrl+Enter triggers "Save & translate now" when items are selected, and "Save only" when no items are selected
    const third = harness.mountFreshWindow([targetPaper]);
    selectValue(third.doc, "qc-engine", "pdf2zh_next");
    third.win.dispatchWindowEvent("keydown", { key: "Enter", ctrlKey: true });
    assert.equal(third.win.closed, true);
    assert.equal(harness.prefs.engine, "pdf2zh_next");
    assert.equal(harness.state.workerCalls.length, 2);

    harness.state.selectedItems = [];
    const fourth = harness.mountFreshWindow([]);
    selectValue(fourth.doc, "qc-target-lang", "fr");
    fourth.win.dispatchWindowEvent("keydown", { key: "Enter", metaKey: true });
    assert.equal(fourth.win.closed, true);
    assert.equal(harness.prefs.targetLang, "fr");
    assert.equal(harness.state.workerCalls.length, 2);

    // 4. Escape closes dialog without persisting unsaved draft changes
    harness.state.selectedItems = [targetPaper];
    const fifth = harness.mountFreshWindow([targetPaper]);
    selectValue(fifth.doc, "qc-target-lang", "ja");
    fifth.win.dispatchWindowEvent("keydown", { key: "Escape" });
    assert.equal(fifth.win.closed, true);
    assert.equal(harness.prefs.targetLang, "fr");
    assert.equal(harness.state.workerCalls.length, 2);

    // 5. "Full settings…" saves draft, closes dialog, and opens PDF2zh preference pane
    const sixth = harness.mountFreshWindow([]);
    selectValue(sixth.doc, "qc-source-lang", "de");
    sixth.doc.getElementById("qc-open-prefs")!.click();
    assert.equal(sixth.win.closed, true);
    assert.equal(harness.prefs.sourceLang, "de");
    assert.deepEqual(harness.state.openedPrefPanes, ["zotero-prefpane-pdf2zh"]);
});

test("shortcut recorder updates live header badge on both Windows (isMac=false) and macOS (isMac=true)", () => {
    // Windows Zotero 7 (WINNT / isMac = false)
    const winHarness = createQuickConfigHarness({
        isMac: false,
        prefs: { quickConfigShortcut: "Alt+P" },
    });
    const winDialog = winHarness.mountFreshWindow([]);
    const winBadge = winDialog.doc.getElementById("qc-shortcut-badge")!;
    const winInput = winDialog.doc.getElementById("qc-shortcut-input")!;

    assert.equal(winBadge.textContent, "Alt+P");
    assert.equal(winInput.value, "Alt+P");

    // Focus recorder -> Escape cancels recording WITHOUT closing the dialog!
    winInput.focus();
    assert.equal(winInput.value, "quick-shortcut-recording");
    winInput.dispatch("keydown", { code: "Escape", key: "Escape" });
    assert.equal(winDialog.win.closed, false);
    assert.equal(winBadge.textContent, "Alt+P");
    assert.equal(winInput.value, "Alt+P");

    // Record Ctrl+Shift+Y on Windows
    winInput.focus();
    winInput.dispatch("keydown", {
        code: "KeyY",
        key: "Y",
        ctrlKey: true,
        shiftKey: true,
    });
    assert.equal(winHarness.prefs.quickConfigShortcut, "Ctrl+Shift+Y");
    assert.equal(winBadge.textContent, "Ctrl+Shift+Y");
    assert.equal(winInput.value, "Ctrl+Shift+Y");

    // Disable shortcut -> badge & input show disabled text
    winDialog.doc.getElementById("qc-shortcut-clear")!.click();
    assert.equal(winHarness.prefs.quickConfigShortcut, "none");
    assert.equal(winBadge.textContent, "quick-shortcut-disabled");
    assert.equal(winInput.value, "quick-shortcut-disabled");

    // Reset shortcut -> badge & input restore Alt+P
    winDialog.doc.getElementById("qc-shortcut-reset")!.click();
    assert.equal(winHarness.prefs.quickConfigShortcut, "Alt+P");
    assert.equal(winBadge.textContent, "Alt+P");
    assert.equal(winInput.value, "Alt+P");

    // Global window & Reader iframe shortcut triggers openQuickConfigDialog on Windows
    const readerIframe = new MockWindow(new MockDocument());
    winHarness.ZoteroMock.Reader._readers.push({
        _iframeWindow: readerIframe,
        itemID: 1,
    });
    winHarness.QuickConfigManager.registerWindowShortcut(winHarness.mainWin);
    winHarness.QuickConfigManager.registerReaderShortcuts();
    readerIframe.dispatchWindowEvent("keydown", {
        code: "KeyP",
        key: "p",
        altKey: true,
    });
    assert.equal(winHarness.state.openedDialogs.length, 1);

    // macOS Zotero 7 (Darwin / isMac = true)
    const macHarness = createQuickConfigHarness({
        isMac: true,
        prefs: { quickConfigShortcut: "Alt+P" },
    });
    const macDialog = macHarness.mountFreshWindow([]);
    const macBadge = macDialog.doc.getElementById("qc-shortcut-badge")!;
    const macInput = macDialog.doc.getElementById("qc-shortcut-input")!;

    assert.equal(macBadge.textContent, "Option+P");
    assert.equal(macInput.value, "Option+P");

    // Record Cmd+Shift+K on macOS -> persisted as Shift+Meta+K, displayed as Shift+Cmd+K
    macInput.focus();
    macInput.dispatch("keydown", {
        code: "KeyK",
        key: "k",
        metaKey: true,
        shiftKey: true,
    });
    assert.equal(macHarness.prefs.quickConfigShortcut, "Shift+Meta+K");
    assert.equal(macBadge.textContent, "Shift+Cmd+K");
    assert.equal(macInput.value, "Shift+Cmd+K");

    // Record Option+P on macOS where dead-key layout sets event.key = "π" and event.code = "KeyP"
    macInput.focus();
    macInput.dispatch("keydown", {
        code: "KeyP",
        key: "π",
        altKey: true,
    });
    assert.equal(macHarness.prefs.quickConfigShortcut, "Alt+P");
    assert.equal(macBadge.textContent, "Option+P");
    assert.equal(macInput.value, "Option+P");
});

test("pdf2zh 1.x save isolation, Wenyi empty-output guard, Configure API key button, and renderToolbar reader hook", () => {
    const harness = createQuickConfigHarness({
        prefs: {
            engine: "pdf2zh",
            service: "bing",
            skipReferences: false,
            translateTableText: false,
            ignoreCache: false,
        },
    });

    // 1. pdf2zh (1.x) saves 1.x service & output prefs without clobbering 2.x extras
    const pdf1x = harness.mountFreshWindow([]);
    selectValue(pdf1x.doc, "qc-service", "argos");
    pdf1x.doc.getElementById("qc-dual-open")!.click();
    assert.equal(pdf1x.doc.getElementById("qc-wenyi-dual-open")?.checked, true);
    pdf1x.doc.getElementById("qc-save")!.click();
    assert.equal(pdf1x.win.closed, true);
    assert.equal(harness.prefs.engine, "pdf2zh");
    assert.equal(harness.prefs.service, "argos");
    assert.equal(harness.prefs.serviceSelect, "argos");
    assert.equal(harness.prefs["dual-open"], true);
    assert.equal(harness.prefs.skipReferences, false);

    // 2. Wenyi empty-output guard blocks saving when neither mono nor bilingual is checked
    const wenyi = harness.mountFreshWindow([]);
    selectValue(wenyi.doc, "qc-engine", "wenyi");
    wenyi.doc.getElementById("qc-wenyi-mono")!.click(); // true -> false
    wenyi.doc.getElementById("qc-save")!.click();
    assert.deepEqual(wenyi.win.alerts, ["operation-error-no-output-selected"]);
    assert.equal(wenyi.win.closed, false);

    // Re-enable mono and click "Configure API key…" (#qc-manage-api)
    wenyi.doc.getElementById("qc-wenyi-mono")!.click();
    wenyi.doc.getElementById("qc-manage-api")!.click();
    assert.equal(wenyi.win.closed, true);
    assert.equal(harness.prefs.engine, "wenyi");
    assert.deepEqual(harness.state.openedPrefPanes, ["zotero-prefpane-pdf2zh"]);

    // 3. Dynamic renderToolbar event attaches shortcut to newly opened Reader tab iframe,
    // and unregisterWindowShortcut detaches cleanly
    harness.QuickConfigManager.registerReaderShortcuts();
    const dynamicReaderWin = new MockWindow(new MockDocument());
    harness.state.readerListeners.get("renderToolbar")?.({
        reader: { _iframeWindow: dynamicReaderWin },
    });
    dynamicReaderWin.dispatchWindowEvent("keydown", {
        code: "KeyP",
        key: "p",
        altKey: true,
    });
    assert.equal(harness.state.openedDialogs.length, 1);
    harness.state.openedDialogs[0].win.close();

    harness.QuickConfigManager.unregisterWindowShortcut(dynamicReaderWin);
    dynamicReaderWin.dispatchWindowEvent("keydown", {
        code: "KeyP",
        key: "p",
        altKey: true,
    });
    assert.equal(harness.state.openedDialogs.length, 1);
});

test("Windows/Zotero 7 regressions: XHTML scrolling, inner PDF.js & detached ReaderWindow, deselection refresh, and non-blocking prefs navigation", async () => {
    // Regression #2: Top-level chrome XHTML window has scrolling="true" and overflow-y: auto
    const parsed = parseQuickConfigXhtml(xhtmlSource);
    assert.equal(parsed.doc.documentElement?.getAttribute("scrolling"), "true");
    assert.match(xhtmlSource, /overflow-y:\s*auto\s*;/);

    // Regression #3: Inner PDF.js view iframe + detached ReaderWindow vs background ReaderTab
    const libItem = makeItem({ id: 10, title: "Library Selected Item" });
    const bgTabPdf = makeItem({ id: 30, title: "Background Tab PDF" });
    const detachedParent = makeItem({
        id: 90,
        title: "Detached Window Paper",
    });
    const detachedPdf = makeItem({
        id: 91,
        title: "detached.pdf",
        attachment: true,
        parentItemID: 90,
    });

    const detachedTopWin = new MockWindow(new MockDocument());
    const detachedShellWin = new MockWindow(new MockDocument());
    const pdfJsPrimaryWin = new MockWindow(new MockDocument());
    let resolvePdfInit!: () => void;
    const pdfInitPromise = new Promise<void>((resolve) => {
        resolvePdfInit = resolve;
    });

    const harness = createQuickConfigHarness({
        selectedItems: [libItem],
        selectedTabId: "zotero-pane",
        itemsById: {
            10: libItem,
            30: bgTabPdf,
            90: detachedParent,
            91: detachedPdf,
        },
    });

    const detachedReaderObj: any = {
        tabID: "",
        _window: detachedTopWin,
        _iframeWindow: detachedShellWin,
        _internalReader: {
            _primaryView: {
                _iframeWindow: undefined as MockWindow | undefined,
                initializedPromise: pdfInitPromise,
            },
        },
        itemID: 91,
    };
    // Also add a background ReaderTab sharing mainWin so mainWin shortcuts don't misidentify it as a detached window
    harness.ZoteroMock.Reader._readers.push(
        {
            tabID: "reader-bg-tab",
            _window: harness.mainWin,
            _iframeWindow: new MockWindow(new MockDocument()),
            itemID: 30,
        },
        detachedReaderObj,
    );

    harness.QuickConfigManager.registerWindowShortcut(harness.mainWin);
    harness.QuickConfigManager.registerReaderShortcuts();

    // Pressing Alt+P on mainWin (while on zotero-pane Library tab) targets libItem (#10), NOT bgTabPdf (#30)
    harness.mainWin.dispatchWindowEvent("keydown", {
        code: "KeyP",
        key: "p",
        altKey: true,
    });
    assert.equal(harness.state.openedDialogs.length, 1);
    const activeDialog = harness.state.openedDialogs[0].win;
    assert.equal(
        activeDialog.document.getElementById("qc-target-summary")?.textContent,
        'quick-selection-single:{"title":"Library Selected Item"}',
    );

    // Simulate inner PDF.js iframe finishing async initialization, then pressing Alt+P inside PDF.js page canvas
    detachedReaderObj._internalReader._primaryView._iframeWindow =
        pdfJsPrimaryWin;
    resolvePdfInit();
    await new Promise((r) => setImmediate(r));

    pdfJsPrimaryWin.dispatchWindowEvent("keydown", {
        code: "KeyP",
        key: "p",
        altKey: true,
    });
    assert.equal(
        activeDialog.document.getElementById("qc-target-summary")?.textContent,
        'quick-selection-single:{"title":"Detached Window Paper"}',
    );

    // Pressing Alt+P on detachedTopWin outer chrome also resolves detachedPdf (#91)
    detachedTopWin.dispatchWindowEvent("keydown", {
        code: "KeyP",
        key: "p",
        altKey: true,
    });
    assert.equal(
        activeDialog.document.getElementById("qc-target-summary")?.textContent,
        'quick-selection-single:{"title":"Detached Window Paper"}',
    );

    // Regression #4: Deselecting all items in Zotero while dialog is open and pressing Alt+P clears stale currentItems
    harness.state.selectedItems = [];
    harness.mainWin.dispatchWindowEvent("keydown", {
        code: "KeyP",
        key: "p",
        altKey: true,
    });
    assert.equal(
        activeDialog.document
            .getElementById("qc-target-summary")
            ?.getAttribute("data-has-items"),
        "false",
    );
    assert.equal(
        activeDialog.document.getElementById("qc-save-translate")?.disabled,
        true,
    );
    activeDialog.close();

    // Explicit mountDialog(win, []) is never clobbered even when background selection is non-empty
    harness.state.selectedItems = [libItem];
    const explicitEmpty = harness.mountFreshWindow([]);
    assert.equal(
        explicitEmpty.doc
            .getElementById("qc-target-summary")
            ?.getAttribute("data-has-items"),
        "false",
    );
    assert.equal(
        explicitEmpty.doc.getElementById("qc-save-translate")?.disabled,
        true,
    );

    // Regression #5: Escape during IME composition or pre-prevented select dropdown does NOT close dialog,
    // and clicking "Configure API key…" / "Full settings…" with 0 outputs checked saves draft without spurious alert
    explicitEmpty.win.dispatchWindowEvent("keydown", {
        key: "Escape",
        isComposing: true,
    });
    assert.equal(explicitEmpty.win.closed, false);

    explicitEmpty.win.dispatchWindowEvent("keydown", {
        key: "Escape",
        defaultPrevented: true,
    });
    assert.equal(explicitEmpty.win.closed, false);

    explicitEmpty.doc.getElementById("qc-mono")!.click(); // true -> false
    explicitEmpty.doc.getElementById("qc-dual")!.click(); // true -> false
    selectValue(explicitEmpty.doc, "qc-service", "openai");
    selectValue(explicitEmpty.doc, "qc-target-lang", "ko");
    explicitEmpty.doc.getElementById("qc-manage-api")!.click();

    assert.deepEqual(explicitEmpty.win.alerts, []);
    assert.equal(explicitEmpty.win.closed, true);
    assert.equal(harness.prefs.next_service, "openai");
    assert.equal(harness.prefs.targetLang, "ko");
    assert.deepEqual(harness.state.openedPrefPanes, ["zotero-prefpane-pdf2zh"]);
});

test("initial keyboard focus, deselection focus recovery, focus-visible CSS, and Hybrid Free / model-required status checks", () => {
    // 1. quickConfig.xhtml carries light & dark focus-ring / hover styling and ARIA status roles
    assert.match(xhtmlSource, /--qc-focus-ring:/);
    assert.match(xhtmlSource, /--qc-focus-outline:/);
    assert.match(xhtmlSource, /--qc-btn-hover:/);
    assert.match(xhtmlSource, /\.qc-btn:focus-visible/);
    assert.match(xhtmlSource, /\.qc-btn:hover:not\(:disabled\)/);
    assert.match(xhtmlSource, /select:focus-visible/);
    const parsed = parseQuickConfigXhtml(xhtmlSource);
    assert.equal(
        parsed.doc.getElementById("qc-target-summary")?.getAttribute("role"),
        "status",
    );
    assert.equal(
        parsed.doc.getElementById("qc-api-status")?.getAttribute("aria-live"),
        "polite",
    );

    // 2. Initial focus lands on #qc-save-translate when items are selected, and #qc-engine when none are selected
    const paper = makeItem({ id: 77, title: "Keyboard Ergonomics Paper" });
    const harness = createQuickConfigHarness({
        selectedItems: [paper],
        prefs: {
            engine: "pdf2zh_next",
            next_service: "hybrid-free",
            poolEnableFlash: true,
        },
        llmApis: [
            {
                key: "go-no-model",
                service: "opencode-go",
                model: "   ",
                apiKey: "sk-go-key",
                apiUrl: "",
                activate: true,
            },
            {
                key: "custom-no-model",
                service: "my-gateway",
                apiType: "openai-compatible",
                model: "",
                apiKey: "sk-gw-key",
                apiUrl: "https://gw.example.org/v1",
                activate: true,
            },
        ],
    });

    const dialogWin = harness.QuickConfigManager.openQuickConfigDialog()!;
    assert.equal(dialogWin.document.activeElement?.id, "qc-save-translate");

    // Deselecting items in Zotero and pressing Alt+P again moves focus off disabled #qc-save-translate onto #qc-engine
    harness.state.selectedItems = [];
    harness.QuickConfigManager.openQuickConfigDialog();
    assert.equal(
        dialogWin.document.getElementById("qc-save-translate")?.disabled,
        true,
    );
    assert.equal(dialogWin.document.activeElement?.id, "qc-engine");
    dialogWin.close();

    const emptyMount = harness.mountFreshWindow([]);
    assert.equal(emptyMount.doc.activeElement?.id, "qc-engine");

    // 3. Hybrid Free with poolEnableFlash=true warns when Zhipu key is missing, and turns ok once active Zhipu key exists
    const statusBox = emptyMount.doc.getElementById("qc-api-status")!;
    const statusText = emptyMount.doc.getElementById("qc-api-status-text")!;
    assert.equal(statusBox.getAttribute("data-state"), "warn");
    assert.equal(statusText.textContent, "pool-key-required");

    // opencode-go & custom openai-compatible without model show warn instead of false Ready
    selectValue(emptyMount.doc, "qc-service", "opencode-go");
    assert.equal(statusBox.getAttribute("data-state"), "warn");
    assert.equal(statusText.textContent, "quick-status-missing");

    selectValue(emptyMount.doc, "qc-service", "my-gateway");
    assert.equal(statusBox.getAttribute("data-state"), "warn");
    assert.equal(statusText.textContent, "quick-status-missing");

    harness.prefs.llmApis = JSON.stringify([
        {
            key: "zhipu-ok",
            service: "zhipu",
            model: "glm-4.7-flash",
            apiKey: "sk-zhipu-live",
            apiUrl: "",
            activate: true,
        },
    ]);
    const refreshed = harness.mountFreshWindow([]);
    assert.equal(
        refreshed.doc
            .getElementById("qc-api-status")
            ?.getAttribute("data-state"),
        "ok",
    );
    assert.equal(
        refreshed.doc.getElementById("qc-api-status-text")?.textContent,
        "quick-status-nokey",
    );
});

test("bidirectional live sync between open Preferences window and Quick Config dialog", () => {
    const preferenceScriptJs = transpileModule(
        "../src/modules/preferenceScript.ts",
    );
    const prefs: Record<string, unknown> = {
        engine: "pdf2zh_next",
        engineSelect: "pdf2zh_next",
        next_service: "siliconflowfree",
        next_serviceSelect: "siliconflowfree",
        service: "bing",
        serviceSelect: "bing",
        omniService: "",
        sourceLang: "en",
        sourceLangSelect: "en",
        targetLang: "zh-CN",
        targetLangSelect: "zh-CN",
        quickConfigShortcut: "Alt+P",
        mono: true,
        "mono-open": false,
        dual: true,
        "dual-open": false,
        "mono-cut": false,
        "dual-cut": false,
        "crop-compare": false,
        compare: false,
        dualMode: "LR",
        skipReferences: false,
        translateTableText: false,
        prettierTables: true,
        ocr: false,
        ignoreCache: false,
        ...Object.fromEntries(
            Object.entries(WENYI_DEFAULTS).map(([k, v]) => [`wenyi.${k}`, v]),
        ),
    };

    const prefDoc = new MockDocument();
    const prefWin = new MockWindow(prefDoc);
    const deadWindows = new WeakSet<object>();

    const makeMenuList = (id: string, initialValues: string[]) => {
        const el = new MockElement(prefDoc, "menulist", { id });
        const items = initialValues.map((value) => ({
            value,
            label: value,
            attrs: new Map<string, string>(),
            setAttribute(k: string, v: string) {
                this.attrs.set(k, v);
            },
            remove() {
                const idx = items.indexOf(this);
                if (idx >= 0) items.splice(idx, 1);
            },
        }));
        let selectedVal = initialValues[0] ?? "";
        Object.defineProperties(el, {
            itemCount: { get: () => items.length },
            value: {
                get: () => selectedVal,
                set: (v: string) => {
                    selectedVal = String(v ?? "");
                },
            },
        });
        (el as any).getItemAtIndex = (idx: number) => items[idx];
        (el as any).appendItem = (label: string, value: string) => {
            const item = {
                value,
                label,
                attrs: new Map<string, string>(),
                setAttribute(k: string, v: string) {
                    this.attrs.set(k, v);
                },
                remove() {
                    const idx = items.indexOf(this);
                    if (idx >= 0) items.splice(idx, 1);
                },
            };
            items.push(item);
            return item;
        };
        (el as any).querySelectorAll = (sel: string) =>
            sel === "[data-custom-service]"
                ? items.filter(
                      (it) => it.attrs.get("data-custom-service") === "true",
                  )
                : [];
        prefDoc.registerId(id, el);
        return el;
    };

    const registerPrefEl = (tag: string, id: string) => {
        const el = new MockElement(prefDoc, tag, { id });
        prefDoc.registerId(id, el);
        return el;
    };

    const p = (suffix: string) => `zotero-prefpane-pdf2zh-${suffix}`;
    const prefShortcutInput = registerPrefEl("input", p("quickConfigShortcut"));
    const prefShortcutReset = registerPrefEl(
        "button",
        p("quickConfigShortcut-reset"),
    );
    const prefShortcutClear = registerPrefEl(
        "button",
        p("quickConfigShortcut-clear"),
    );
    const prefEngineInput = registerPrefEl("input", p("engine"));
    const prefEngineSelect = makeMenuList(p("engineSelect"), [
        "pdf2zh",
        "pdf2zh_next",
        "wenyi",
        "omni_paper",
    ]);
    const prefServiceInput = registerPrefEl("input", p("service"));
    const prefServiceSelect = makeMenuList(p("serviceSelect"), [
        "bing",
        "google",
        "deepseek",
        "openai",
    ]);
    const prefNextServiceInput = registerPrefEl("input", p("next_service"));
    const prefNextServiceSelect = makeMenuList(p("next_serviceSelect"), [
        "siliconflowfree",
        "hymt-local",
        "hybrid-free",
        "bing",
        "deepseek",
        "openai",
    ]);
    const prefSourceLang = registerPrefEl("input", p("sourceLang"));
    const prefSourceLangSelect = makeMenuList(p("sourceLangSelect"), []);
    const prefTargetLang = registerPrefEl("input", p("targetLang"));
    const prefTargetLangSelect = makeMenuList(p("targetLangSelect"), []);
    const prefDualMode = makeMenuList(p("dualMode"), ["LR", "TB"]);
    const prefOmniFont = makeMenuList(p("omniFont"), ["serif", "sans", "kai"]);
    const prefOmniService = registerPrefEl("select", "omni-service");
    const prefServiceHint = registerPrefEl("p", p("serviceConfigHint"));

    for (const chk of [
        "mono",
        "mono-open",
        "bilingual-open",
        "omniBilingual",
        "wenyi-mono-open",
        "dual",
        "dual-open",
        "wenyi-dual-open",
        "skipReferences",
        "translateTableText",
        "prettierTables",
        "mathCompatibility",
        "ocr",
        "ignoreCache",
        "omni-ignoreCache",
        "wenyi-book_understanding",
        "wenyi-translation_mode",
        "wenyi-polish",
        "wenyi-review",
        "wenyi-annotation_alignment",
        "wenyi-mono",
        "wenyi-bilingual",
    ]) {
        registerPrefEl("input", p(chk));
    }
    registerPrefEl("p", p("ocrConflict"));
    makeMenuList(p("wenyi-prompt_genre"), ["academic", "literary"]);
    makeMenuList(p("wenyi-bilingual_order"), ["target_first", "source_first"]);

    const sectionGroups = new Map<string, MockElement[]>(
        [
            "pdf1x-config",
            "pdf2x-config",
            "wenyi-config",
            "omni-config",
            "glossary-csv-config",
            "legacy-pdf-config",
        ].map((cls) => [
            cls,
            [new MockElement(prefDoc, "div", { class: cls })],
        ]),
    );
    (prefDoc as any).querySelector = (sel: string) =>
        sel.startsWith("#") ? prefDoc.getElementById(sel.slice(1)) : null;
    (prefDoc as any).querySelectorAll = (sel: string) =>
        sel.startsWith(".") ? (sectionGroups.get(sel.slice(1)) ?? []) : [];

    const llmApiMap = new Map<string, any>();
    const activeApiStore = new Map<string, any>();
    const addonObj: any = {
        data: {
            alive: true,
            config: { addonID: "pdf2zh@guaguastandup.com", addonRef: "pdf2zh" },
            prefs: { window: prefWin, columns: [], rows: [] },
            llmApis: { map: llmApiMap, cachedKeys: [] as string[] },
        },
    };
    const sandbox = vm.createContext({
        Services: { appinfo: { OS: "Darwin" } },
        navigator: { platform: "MacIntel" },
        Components: {
            utils: { isDeadWrapper: (w: object) => deadWindows.has(w) },
        },
        Zotero: {
            isMac: true,
            locale: "en-US",
            getMainWindow: () => prefWin,
            Items: { get: () => null },
            Reader: { _readers: [] },
            Utilities: { generateObjectKey: () => "k1" },
        },
        addon: addonObj,
        ztoolkit: { log() {}, getGlobal: () => undefined },
        setTimeout: () => 0,
        clearTimeout: () => {},
    });

    const shortcutExports: Record<string, any> = {};
    vm.runInContext(
        `(function(exports) { ${shortcutJs} })`,
        sandbox,
    )(shortcutExports);

    const formatLocale = (
        key: string,
        opts?: { args?: Record<string, unknown> },
    ) => (opts?.args ? `${key}:${JSON.stringify(opts.args)}` : key);

    const sharedModules: Record<string, any> = {
        "../../package.json": {
            config: { addonRef: "pdf2zh" },
            version: "4.3.6",
        },
        "../utils/locale": { getString: formatLocale },
        "../utils/prefs": {
            getPref: (k: string) => prefs[k],
            setPref: (k: string, v: unknown) => {
                prefs[k] = v;
            },
        },
        "../utils/window": {
            isWindowAlive: (w?: MockWindow) =>
                Boolean(w && !deadWindows.has(w) && !w.closed),
        },
        "./omniPaper": omni,
        "./quickConfigShortcut": shortcutExports,
        "./wenyiConfig": {
            wenyiExportOptions,
            wenyiPipelineOptions,
            wenyiPromptGenre,
        },
        "./llmApiManager": {
            emptyLLMApi: {},
            formatExtraDataForDisplay: () => "",
            llmApiManager: {
                clear: () => activeApiStore.clear(),
                updateLLMApi: (api: any) => activeApiStore.set(api.key, api),
                deleteLLMApi: (key: string) => activeApiStore.delete(key),
                getActiveLLMApiByService: (svc: string) =>
                    Array.from(activeApiStore.values()).find(
                        (a) => a.activate && a.service === svc,
                    ),
            },
        },
        "./pdf2zhTitleFormat": {
            normalizeRenameStyle: (s: string) => s || "shortTitle",
            titlePrefixOf: () => "Attention",
        },
        "./pdf2zhGlossary": { readGlossaryFile: async () => "" },
        "./pdf2zhServerErrors": {
            componentStatus: () => ({
                versions: {},
                state: "components-ready",
                hint: "",
            }),
            serverUpdateHint: () => "",
            readLegacyComponents: async (h: unknown) => h,
            probeServerHealth: async () => ({}),
            isLocalServerUrl: () => false,
            discoverLocalServerHealth: async () => ({}),
            errorMessage: (e: unknown) => String(e),
            formatServerRequestError: () => null,
            normalizeServerAddress: (u: string) => u,
            readLocalPortDiscoveryFile: async () => null,
            resolveUserHomeCandidates: () => [],
            showActionableErrorDialog: () => "close",
        },
        "./pdf2zhHelper": {
            PDF2zhHelperFactory: {
                isTrue: (v: unknown) => v === true || v === "true",
                processWorker: async () => {},
            },
        },
        axios: { get: async () => ({ status: 200, data: {} }) },
    };

    const prefExports: Record<string, any> = {};
    vm.runInContext(
        `(function(require, exports) { ${preferenceScriptJs}
        exports._bindPrefEvents = bindPrefEvents;
        exports._updateLLMApiTableUI = updateLLMApiTableUI; })`,
        sandbox,
    )((spec: string) => sharedModules[spec] ?? {}, prefExports);
    sharedModules["./preferenceScript"] = prefExports;

    const qcExports: Record<string, any> = {};
    vm.runInContext(
        `(function(require, exports) { ${quickConfigJs} })`,
        sandbox,
    )((spec: string) => sharedModules[spec], qcExports);

    // Initialize open Preferences pane
    prefExports._bindPrefEvents();
    assert.equal(prefExports.refreshOpenPrefsPane(), true);
    assert.equal(prefShortcutInput.value, "Option+P");
    assert.equal(sectionGroups.get("pdf2x-config")![0].style.display, "block");
    assert.equal(sectionGroups.get("omni-config")![0].style.display, "none");
    assert.equal(prefDoc.getElementById(p("prettierTables"))?.disabled, true);

    // Mount Quick Config while Preferences pane is open
    const mountQuick = () => {
        const { doc } = parseQuickConfigXhtml(xhtmlSource);
        const win = new MockWindow(doc);
        qcExports.QuickConfigManager.mountDialog(win, []);
        return { win, doc };
    };

    // 1. Changing/disabling/resetting shortcut in Quick Config updates open Preferences input immediately
    const qc1 = mountQuick();
    const qcShortcutInput = qc1.doc.getElementById("qc-shortcut-input")!;
    qcShortcutInput.focus();
    qcShortcutInput.dispatch("keydown", {
        code: "KeyE",
        key: "e",
        ctrlKey: true,
    });
    assert.equal(prefShortcutInput.value, "Ctrl+E");
    qc1.doc.getElementById("qc-shortcut-clear")!.click();
    assert.equal(prefShortcutInput.value, "quick-shortcut-disabled");
    qc1.doc.getElementById("qc-shortcut-reset")!.click();
    assert.equal(prefShortcutInput.value, "Option+P");

    // 2. Switching to OmniPaper + Hy-MT3 + Kai + French + Bilingual + Open/IgnoreCache in Quick Config live-syncs open Preferences
    selectValue(qc1.doc, "qc-engine", "omni_paper");
    selectValue(qc1.doc, "qc-service", "hymt-local");
    selectValue(qc1.doc, "qc-omni-font", "kai");
    selectValue(qc1.doc, "qc-target-lang", "fr");
    qc1.doc.getElementById("qc-omni-bilingual")!.click();
    qc1.doc.getElementById("qc-omni-open")!.click();
    qc1.doc.getElementById("qc-ignore-cache")!.click();
    qc1.doc.getElementById("qc-save")!.click();

    assert.equal(prefEngineInput.value, "omni_paper");
    assert.equal(prefEngineSelect.value, "omni_paper");
    assert.equal(sectionGroups.get("omni-config")![0].style.display, "block");
    assert.equal(sectionGroups.get("pdf2x-config")![0].style.display, "none");
    assert.equal(prefs.omniFont, "kai");
    assert.equal(prefOmniFont.value, "kai");
    assert.equal(prefs.omniBilingual, true);
    assert.equal(prefDoc.getElementById(p("omniBilingual"))?.checked, true);
    assert.equal(prefOmniService.value, "hymt-local");
    assert.equal(prefTargetLang.value, "fr");
    assert.equal(prefTargetLangSelect.value, "fr");
    assert.equal(prefDoc.getElementById(p("bilingual-open"))?.checked, true);
    assert.equal(prefDoc.getElementById(p("mono-open"))?.checked, false);
    assert.equal(prefDoc.getElementById(p("omni-ignoreCache"))?.checked, true);
    assert.equal(prefServiceHint.style.display, "none");

    // 3. Switching to Wenyi (literary + 3-draft + bilingual + book pre-scan) live-syncs all non-bound wenyi-* controls
    const qc2 = mountQuick();
    selectValue(qc2.doc, "qc-engine", "wenyi");
    selectValue(qc2.doc, "qc-wenyi-genre", "literary");
    qc2.doc.getElementById("qc-wenyi-three")!.click();
    qc2.doc.getElementById("qc-wenyi-dual")!.click();
    qc2.doc.getElementById("qc-wenyi-book")!.click();
    qc2.doc.getElementById("qc-save")!.click();

    assert.equal(prefEngineSelect.value, "wenyi");
    assert.equal(sectionGroups.get("wenyi-config")![0].style.display, "block");
    assert.equal(sectionGroups.get("omni-config")![0].style.display, "none");
    assert.equal(
        prefDoc.getElementById(p("wenyi-prompt_genre"))?.value,
        "literary",
    );
    assert.equal(
        prefDoc.getElementById(p("wenyi-translation_mode"))?.checked,
        true,
    );
    assert.equal(prefDoc.getElementById(p("wenyi-polish"))?.checked, true);
    assert.equal(prefDoc.getElementById(p("wenyi-polish"))?.disabled, true);
    assert.equal(prefDoc.getElementById(p("wenyi-bilingual"))?.checked, true);
    assert.equal(
        prefDoc.getElementById(p("wenyi-bilingual_order"))?.disabled,
        false,
    );
    assert.equal(
        prefDoc.getElementById(p("wenyi-book_understanding"))?.checked,
        true,
    );
    assert.equal(prefServiceHint.style.display, "block"); // No DeepSeek key yet

    // 4. Reverse live-sync: while Quick Config is open side-by-side on Wenyi, activating DeepSeek key & resetting shortcut in Preferences updates Quick Config live!
    const qc3 = mountQuick();
    assert.equal(
        qc3.doc.getElementById("qc-api-status")?.getAttribute("data-state"),
        "warn",
    );
    prefs.llmApis = JSON.stringify([
        {
            key: "ds-live",
            service: "deepseek",
            model: "deepseek-v4-flash",
            apiKey: "sk-deepseek-live",
            apiUrl: "https://api.deepseek.com/v1",
            activate: true,
        },
    ]);
    prefExports.loadLLMApisFromPrefs();
    prefExports._updateLLMApiTableUI();
    assert.equal(
        qc3.doc.getElementById("qc-api-status")?.getAttribute("data-state"),
        "ok",
    );
    assert.equal(
        qc3.doc.getElementById("qc-api-status-text")?.textContent,
        'quick-status-ready:{"model":"deepseek-v4-flash"}',
    );
    prefShortcutClear.click();
    assert.equal(
        qc3.doc.getElementById("qc-shortcut-badge")?.textContent,
        "quick-shortcut-disabled",
    );

    // 5. Switching back to pdf2zh_next with translateTableText=true enables prettierTables in open Preferences
    selectValue(qc3.doc, "qc-engine", "pdf2zh_next");
    selectValue(qc3.doc, "qc-service", "deepseek");
    qc3.doc.getElementById("qc-table-text")!.click();
    selectValue(qc3.doc, "qc-dual-mode", "TB");
    qc3.doc.getElementById("qc-save")!.click();

    assert.equal(prefEngineSelect.value, "pdf2zh_next");
    assert.equal(prefNextServiceInput.value, "deepseek");
    assert.equal(prefNextServiceSelect.value, "deepseek");
    assert.equal(prefDualMode.value, "TB");
    assert.equal(
        prefDoc.getElementById(p("translateTableText"))?.checked,
        true,
    );
    assert.equal(prefDoc.getElementById(p("prettierTables"))?.disabled, false);

    // 6. Closed or dead-wrapper Preferences window returns false safely
    deadWindows.add(prefWin);
    assert.equal(prefExports.refreshOpenPrefsPane(), false);
    deadWindows.delete(prefWin);
    prefWin.close();
    assert.equal(prefExports.refreshOpenPrefsPane(), false);

    // 7. resolveDefaultEditorService pre-selects the active service instead of always "openai"
    prefs.engine = "pdf2zh_next";
    prefs.next_service = "groq";
    assert.equal(prefExports.resolveDefaultEditorService(), "groq");
    prefs.next_service = "hybrid-free";
    prefs.poolEnableFlash = true;
    assert.equal(prefExports.resolveDefaultEditorService(), "zhipu");
    prefs.poolEnableFlash = false;
    assert.equal(prefExports.resolveDefaultEditorService(), "openai");
    prefs.engine = "wenyi";
    assert.equal(prefExports.resolveDefaultEditorService(), "deepseek");
    prefs.engine = "omni_paper";
    prefs.omniService = "";
    prefs.next_service = "siliconflowfree";
    assert.equal(prefExports.resolveDefaultEditorService(), "deepseek");
});

test("Retired OmniPaper preferences never reappear as custom options or switch to a paid profile", () => {
    for (const service of ["siliconflowfree", "google"]) {
        const harness = createQuickConfigHarness({
            prefs: {
                engine: "omni_paper",
                omniService: service,
                next_service: "openai",
            },
            llmApis: [
                {
                    key: "fake",
                    service: "openai",
                    activate: true,
                    model: "test",
                    apiUrl: "",
                    apiKey: "fake",
                },
            ],
        });
        const doc = harness.mountFreshWindow([]).doc;
        assert.ok(
            !doc
                .getElementById("qc-service")!
                .options.some((o) => o.value === service),
        );
        assert.equal(
            doc.getElementById("qc-api-status")?.getAttribute("data-state"),
            "warn",
        );
        selectValue(doc, "qc-service", "bing");
        assert.equal(
            doc.getElementById("qc-api-status")?.getAttribute("data-state"),
            "ok",
        );
    }
});
