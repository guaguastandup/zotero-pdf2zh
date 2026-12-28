import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import process from "node:process";
import test from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

import * as contract from "../src/modules/pdf2zhMcpContract.ts";
// @ts-expect-error plain JS stdio module without declarations
import { handleRpcMessage } from "../mcp/pdf2zh-mcp.mjs";
import * as attachmentUtils from "../src/modules/pdf2zhAttachmentUtils.ts";
import * as serverErrors from "../src/modules/pdf2zhServerErrors.ts";
import * as publicSanitizer from "../src/modules/pdf2zhPublicSanitizer.ts";
import * as tableMode from "../src/modules/pdf2zhTableMode.ts";
import * as referenceSkip from "../src/modules/pdf2zhReferenceSkip.ts";
import * as flash from "../src/modules/pdf2zhDeepSeekFlash.ts";
import * as titleFormat from "../src/modules/pdf2zhTitleFormat.ts";
import * as wenyi from "../src/modules/wenyiConfig.ts";
import {
    errorDialogSummary,
    presentableError,
} from "../src/modules/errorCatalog.ts";

function transpileSource(url: string): string {
    return ts.transpileModule(
        readFileSync(new URL(url, import.meta.url), "utf8"),
        {
            compilerOptions: {
                module: ts.ModuleKind.CommonJS,
                target: ts.ScriptTarget.ES2022,
            },
        },
    ).outputText;
}

const helperSource = transpileSource("../src/modules/pdf2zhHelper.ts");
const bridgeSource = transpileSource("../src/modules/pdf2zhMcpBridge.ts");
const evidenceSource = transpileSource("../src/modules/pdf2zhMcpEvidence.ts");
const mergeSource = transpileSource("../src/modules/pdf2zhMcpRunMerge.ts");
const publicStatsSource = transpileSource(
    "../src/modules/pdf2zhMcpPublicStats.ts",
);

const SOURCE_PDF = new TextEncoder().encode(
    "%PDF-1.4\n% synthetic origin A\n1 0 obj <<>> endobj\ntrailer <<>>\n%%EOF\n",
);
const DUAL_PDF = new TextEncoder().encode(
    "%PDF-1.4\n% synthetic bilingual output marker\n1 0 obj <<>> endobj\ntrailer <<>>\n%%EOF\n",
);

const SECRET_API_KEY = ["sk", "test123456789"].join("-");

interface FakeItem {
    id: number;
    key: string;
    libraryID: number;
    parentItemID: number | null;
    deleted: boolean;
    attachmentLinkMode: number;
    attachmentContentType: string;
    filePath: string | null;
    title: string;
    isAttachment(): boolean;
    isRegularItem(): boolean;
    getField(field: string): string;
    getFilePath(): string | null;
    getAttachments(): number[];
    isInTrash(): boolean;
}

function makeItem(init: {
    id: number;
    key: string;
    libraryID: number;
    parentItemID?: number | null;
    filePath?: string | null;
    contentType?: string;
    title?: string;
    linkMode?: number;
}): FakeItem {
    const parentId = init.parentItemID ?? null;
    const filePath = init.filePath ?? null;
    return {
        id: init.id,
        key: init.key,
        libraryID: init.libraryID,
        parentItemID: parentId,
        deleted: false,
        attachmentLinkMode: init.linkMode ?? 0,
        attachmentContentType:
            init.contentType ??
            (filePath && filePath.toLowerCase().endsWith(".pdf")
                ? "application/pdf"
                : "application/pdf"),
        filePath,
        title: init.title || "Paper Title",
        isAttachment() {
            return (
                filePath !== null ||
                this.attachmentLinkMode !== 0 ||
                this.title === "attachment"
            );
        },
        isRegularItem() {
            return (
                filePath === null &&
                this.attachmentLinkMode === 0 &&
                this.title !== "attachment"
            );
        },
        getField(field: string) {
            if (field === "title") return this.title;
            return "";
        },
        getFilePath() {
            return this.filePath;
        },
        getAttachments() {
            const world = currentWorld!;
            return Array.from(world.byId.values())
                .filter((it) => it.parentItemID === this.id && !it.deleted)
                .map((it) => it.id);
        },
        isInTrash() {
            return false;
        },
    };
}

let currentWorld: any = null;

function createWorld(options: { runTimeoutMs?: number } = {}) {
    const files = new Map<string, Uint8Array>();
    const mtimes = new Map<string, number>();
    const textFiles = new Map<string, string>();
    const byId = new Map<number, FakeItem>();
    let nextId = 100;
    let nowMs = 1_700_000_000_000;
    let seq = 0;
    let serverSubmissions = 0;
    let storeTail: Promise<void> = Promise.resolve();
    const postBodies: any[] = [];
    const imports: any[] = [];
    const alerts: string[] = [];
    const readerOpens: number[] = [];
    const progressWindows: unknown[] = [];
    const setPrefCalls: Array<[string, unknown]> = [];
    const selectedItems = [{ key: "SRCB0001" }]; // selected item is B!

    const prefs: Record<string, any> = {
        mcpEnabled: true,
        engine: "pdf2zh_next",
        next_service: "siliconflowfree",
        service: "bing",
        new_serverip: "http://127.0.0.1:18891",
        sourceLang: "en",
        targetLang: "zh-CN",
        mono: "false",
        dual: "true",
        noDual: false,
        noMono: false,
        "dual-open": true, // must still never open reader in headless path
        rename: false,
        renameStyle: "shortTitleOrPrefix",
    };

    const world: any = {
        files,
        mtimes,
        textFiles,
        byId,
        prefs,
        postBodies,
        imports,
        alerts,
        readerOpens,
        progressWindows,
        setPrefCalls,
        selectedItems,
        now: () => nowMs,
        advance: (ms: number) => {
            nowMs += ms;
        },
        serverSubmissions: () => serverSubmissions,
        behavior: {
            preflightError: null as string | null,
            translateError: null as string | null,
            importFailure: false,
            delayMs: 25,
            customFileList: null as string[] | null,
            invalidDownloadedPdf: false,
            hang: false,
            taskExtras: null as Record<string, unknown> | null,
        },
        addRegular(
            key: string,
            libraryID = 1,
            title = "Paper Title",
        ): FakeItem {
            const item = makeItem({
                id: nextId++,
                key,
                libraryID,
                title,
            });
            byId.set(item.id, item);
            return item;
        },
        addAttachment(opts: {
            key: string;
            parentId: number | null;
            fileName?: string;
            bytes?: Uint8Array;
            contentType?: string;
            linkMode?: number;
            libraryID?: number;
        }): FakeItem {
            const parent = opts.parentId ? byId.get(opts.parentId) : null;
            const libraryID = opts.libraryID ?? parent?.libraryID ?? 1;
            const fileName = opts.fileName || `${opts.key.toLowerCase()}.pdf`;
            const filePath =
                opts.filePath ?? `/data/storage/${opts.key}/${fileName}`;
            const item = makeItem({
                id: nextId++,
                key: opts.key,
                libraryID,
                parentItemID: opts.parentId,
                filePath: opts.linkMode === 2 ? null : filePath,
                contentType: opts.contentType,
                title: "attachment",
                linkMode: opts.linkMode,
            });
            byId.set(item.id, item);
            if (opts.linkMode !== 2) {
                files.set(filePath, opts.bytes || SOURCE_PDF);
                mtimes.set(filePath, nowMs);
            }
            return item;
        },
        getByKey(libraryID: number, key: string) {
            return (
                Array.from(byId.values()).find(
                    (it) => it.libraryID === libraryID && it.key === key,
                ) || null
            );
        },
    };
    currentWorld = world;

    const parentA = world.addRegular("PARENTA1", 1, "Paper A Title");
    const sourceA = world.addAttachment({
        key: "SRCA0001",
        parentId: parentA.id,
        fileName: "source-a.pdf",
    });
    const parentB = world.addRegular("PARENTB2", 1, "Paper B Title");
    const sourceB = world.addAttachment({
        key: "SRCB0001",
        parentId: parentB.id,
        fileName: "source-b.pdf",
    });
    world.parentA = parentA;
    world.sourceA = sourceA;
    world.parentB = parentB;
    world.sourceB = sourceB;

    const zoteroGlobal: any = {
        locale: "zh-CN",
        Promise: {
            delay: (ms: number) =>
                new Promise((r) => setTimeout(r, Math.min(ms, 10))),
        },
        Items: {
            get: (id: number) => byId.get(id) || false,
        },
        Attachments: {
            importFromFile: async (args: any) => {
                imports.push(args);
                if (world.behavior.importFailure) {
                    throw new Error(
                        `synthetic import failure token=${SECRET_API_KEY}`,
                    );
                }
                const leaf = `${args.fileBaseName}.pdf`;
                const dest = `/zotero/storage/${args.parentItemID ?? "none"}/${leaf}`;
                const bytes = files.get(args.file);
                if (bytes) files.set(dest, bytes);
                mtimes.set(dest, nowMs);
                seq++;
                const key = `DL${String(seq).padStart(6, "0")}`;
                const attachment = makeItem({
                    id: nextId++,
                    key,
                    libraryID: args.libraryID || 1,
                    parentItemID: args.parentItemID ?? null,
                    filePath: dest,
                    contentType: "application/pdf",
                    title: args.title || leaf,
                });
                // title is filename when rename=false
                attachment.title = args.title || leaf;
                byId.set(attachment.id, attachment);
                return attachment;
            },
        },
        Reader: {
            open: async (id: number) => {
                readerOpens.push(id);
            },
        },
        File: { getValidFileName: (s: string) => s },
        launchURL: () => {
            throw new Error("launchURL must never be called");
        },
        getMainWindow: () => ({
            document: {
                createElement: () => ({}),
                querySelector: () => null,
            },
        }),
    };

    const helperDeps: Record<string, unknown> = {
        "../utils/prefs": {
            getPref: (key: string) => prefs[key],
            setPref: (key: string, value: unknown) => {
                setPrefCalls.push([key, value]);
                prefs[key] = value;
            },
        },
        "../utils/locale": {
            getString: (key: string) => key,
        },
        "../../package.json": { version: "4.3.5" },
        "./pdf2zhFileProcessor": {
            FileProcessor: {
                getInstance: () => ({
                    processBatch: async () => {
                        throw new Error(
                            "UI processBatch must not be called by MCP",
                        );
                    },
                }),
            },
        },
        "./pdf2zhAttachmentUtils": attachmentUtils,
        "./pdf2zhTableMode": tableMode,
        "./pdf2zhReferenceSkip": referenceSkip,
        "./pdf2zhDeepSeekFlash": flash,
        "./pdf2zhTitleFormat": titleFormat,
        "./wenyiConfig": wenyi,
        "./errorCatalog": { errorDialogSummary, presentableError },
        "./pdf2zhGlossary": { readGlossaryFile: async () => "" },
        "./pdf2zhWenyiSupport": { supportsWenyi: () => true },
        "./pdf2zhTypes": {
            PDFType: {
                MONO: "mono",
                DUAL: "dual",
                MONO_CUT: "mono-cut",
                DUAL_CUT: "dual-cut",
                CROP_COMPARE: "crop-compare",
                COMPARE: "compare",
                ORIGIN_CUT: "origin-cut",
                ORIGIN: "origin",
            },
        },
        "./preferenceScript": { loadLLMApisFromPrefs: () => {} },
        "./pdf2zhServerErrors": serverErrors,
        axios: {
            default: {
                get: async () => ({
                    status: 200,
                    data: {
                        status: "ok",
                        version: "4.3.5",
                        customServices: true,
                    },
                }),
            },
        },
    };

    const context: any = {
        addon: { data: { alive: true, llmApis: { map: new Map() } } },
        exports: {},
        require: (name: string) => {
            assert.ok(
                name in helperDeps,
                `Unmocked helper dependency: ${name}`,
            );
            return helperDeps[name];
        },
        console: { log() {}, warn() {}, error() {} },
        TextEncoder,
        Uint8Array,
        Set,
        Map,
        Date,
        JSON,
        Math,
        Number,
        String,
        Object,
        Array,
        RegExp,
        Error,
        Promise,
        URL,
        Blob: class {
            parts: any[];
            constructor(parts: any[]) {
                this.parts = parts;
            }
            arrayBuffer() {
                const p = this.parts[0];
                return Promise.resolve(
                    p instanceof Uint8Array
                        ? p.buffer.slice(
                              p.byteOffset,
                              p.byteOffset + p.byteLength,
                          )
                        : new ArrayBuffer(0),
                );
            }
        },
        FileReader: class {
            onloadend: (() => void) | null = null;
            result = "data:application/pdf;base64,JVBERi0=";
            readAsDataURL() {
                this.onloadend?.();
            }
        },
        setTimeout,
        clearTimeout,
        PathUtils: {
            filename: (p: string) => p.split(/[\\/]/).pop() || p,
            join: (...parts: string[]) => parts.join("/"),
            tempDir: "/tmp",
        },
        IOUtils: {
            exists: async (p: string) => files.has(p),
            read: async (p: string) => {
                const b = files.get(p);
                if (!b) throw new Error(`file missing: ${p}`);
                return b;
            },
            write: async (p: string, b: Uint8Array) => {
                files.set(p, new Uint8Array(b));
            },
            remove: async (p: string) => {
                files.delete(p);
            },
        },
        fetch: async (_url: string, init?: any) => {
            if (init?.method === "POST") {
                serverSubmissions++;
                postBodies.push(JSON.parse(init.body));
                if (world.behavior.translateError && serverSubmissions === 1) {
                    return {
                        status: 500,
                        ok: false,
                        text: async () =>
                            JSON.stringify({
                                message: `provider failed with key ${SECRET_API_KEY}`,
                            }),
                    };
                }
                return {
                    status: 200,
                    ok: true,
                    text: async () =>
                        JSON.stringify({
                            status: "accepted",
                            taskId: `task-${serverSubmissions}`,
                        }),
                };
            }
            return {
                ok: true,
                status: 200,
                arrayBuffer: async () => DUAL_PDF.buffer.slice(0),
            };
        },
        Zotero: zoteroGlobal,
        ztoolkit: {
            log: () => {},
            ProgressWindow: class {
                constructor() {
                    progressWindows.push({});
                }
                createLine() {
                    return this;
                }
                show() {
                    return this;
                }
            },
            getGlobal: (key: string) =>
                key === "alert"
                    ? (msg: string) => alerts.push(msg)
                    : {
                          getSelectedItems: () => selectedItems,
                      },
        },
    };
    runInNewContext(helperSource, context);
    const helper = context.exports.PDF2zhHelperFactory;
    // Route config reads from our prefs object while keeping the real mapping.
    const originalGetServerConfig = helper.getServerConfig.bind(helper);
    helper.getServerConfig = () => ({
        ...originalGetServerConfig(),
        serverUrl: prefs.new_serverip,
    });
    helper.runPreflight = async () => {
        if (world.behavior.preflightError) {
            throw new Error(world.behavior.preflightError);
        }
    };
    helper.waitForAcceptedTask = async (
        _config: any,
        taskId: string,
        _progress: any,
        options: any,
    ) => {
        if (world.behavior.hang) {
            return new Promise(() => {});
        }
        if (world.behavior.delayMs > 0) {
            await new Promise((r) => setTimeout(r, world.behavior.delayMs));
        }
        if (world.behavior.translateError) {
            options?.onTaskConfirmedFailure?.();
            throw new Error(`Server task failed token=${SECRET_API_KEY}`);
        }
        const fileList =
            world.behavior.customFileList ||
            postBodies
                .slice(-1)
                .map((p) => String(p.fileName || "source.pdf"))
                .map((name) =>
                    name.includes("source-b")
                        ? "source-b.zh-CN.dual.pdf"
                        : "source-a.zh-CN.dual.pdf",
                );
        return {
            status: "success",
            taskId,
            fileList,
            filePaths: [],
            outputDir: "",
            ...(world.behavior.taskExtras || {}),
        };
    };
    helper.downloadTranslatedFile = async () => {
        if (world.behavior.invalidDownloadedPdf) {
            return new TextEncoder().encode("NOT A PDF");
        }
        return DUAL_PDF;
    };

    const evidenceContext: any = {
        exports: {},
        require: (name: string) => {
            if (name === "./pdf2zhAttachmentUtils") return attachmentUtils;
            throw new Error(`Unexpected evidence dependency: ${name}`);
        },
    };
    runInNewContext(evidenceSource, evidenceContext);
    const mergeContext: any = {
        exports: {},
        require: (name: string) => {
            if (name === "./pdf2zhMcpEvidence") return evidenceContext.exports;
            if (name === "./pdf2zhMcpContract") return contract;
            throw new Error(`Unexpected merge dependency: ${name}`);
        },
    };
    runInNewContext(mergeSource, mergeContext);
    const publicStatsContext: any = {
        exports: {},
        require: (name: string) => {
            if (name === "./pdf2zhMcpContract") return contract;
            throw new Error(`Unexpected public stats dependency: ${name}`);
        },
    };
    runInNewContext(publicStatsSource, publicStatsContext);
    // Bridge core module loaded with real pure dependencies and stubbed Zotero wrappers.
    const bridgeDeps: Record<string, unknown> = {
        axios: { default: { get: async () => ({ status: 200, data: {} }) } },
        "../../package.json": {
            version: "4.3.5",
            config: { prefsPrefix: "extensions.zotero.pdf2zh" },
        },
        "../utils/prefs": { getPref: (key: string) => prefs[key] },
        "./pdf2zhHelper": { PDF2zhHelperFactory: helper },
        "./pdf2zhServerErrors": {
            discoverLocalServerHealth: async (url: string) => ({
                serverUrl: url,
                version: "4.3.5",
                engines: ["pdf2zh_next"],
            }),
        },
        "./pdf2zhAttachmentUtils": attachmentUtils,
        "./pdf2zhMcpContract": contract,
        "./pdf2zhPublicSanitizer": publicSanitizer,
        "./pdf2zhMcpEvidence": evidenceContext.exports,
        "./pdf2zhMcpRunMerge": mergeContext.exports,
        "./pdf2zhMcpPublicStats": publicStatsContext.exports,
    };
    const bridgeContext: any = {
        exports: {},
        module: { exports: {} },
        require: (name: string) => {
            assert.ok(name in bridgeDeps, `Unmocked bridge dep: ${name}`);
            return bridgeDeps[name];
        },
        console: { log() {}, warn() {}, error() {} },
        TextEncoder,
        Uint8Array,
        Date,
        JSON,
        Promise,
        Set,
        Map,
        Object,
        Array,
        String,
        Number,
        Error,
        RegExp,
        setTimeout,
        clearTimeout,
        globalThis: {},
    };
    bridgeContext.globalThis = bridgeContext;
    runInNewContext(bridgeSource, bridgeContext);
    const Core = bridgeContext.exports.PDF2zhMcpBridgeCore;

    const deps: any = {
        now: () => nowMs,
        randomHex: (n: number) => {
            let s = "";
            while (s.length < n * 2) s += Math.random().toString(16).slice(2);
            return s.slice(0, n * 2);
        },
        getUserLibraryID: () => 1,
        getItemByKeyAsync: async (libraryID: number, key: string) =>
            world.getByKey(libraryID, key),
        getItemByKeyAnyLibraryAsync: async (key: string) =>
            Array.from(byId.values()).find((it) => it.key === key) || null,
        getItemById: (id: number) => byId.get(id) || false,
        fileExists: async (p: string) => files.has(p),
        readFileBytes: async (p: string) => {
            const b = files.get(p);
            if (!b) throw new Error("missing");
            return b;
        },
        fileStat: async (p: string) => {
            const b = files.get(p);
            return {
                size: b ? b.byteLength : 0,
                lastModified: mtimes.get(p) || 0,
            };
        },
        readTextFile: async (p: string) => textFiles.get(p) ?? null,
        writeTextFile: async (p: string, content: string) => {
            textFiles.set(p, content);
        },
        withRunStoreLock: async (action: () => Promise<any>) => {
            const previous = storeTail;
            let release!: () => void;
            storeTail = new Promise<void>((resolve) => {
                release = resolve;
            });
            await previous;
            try {
                return await action();
            } finally {
                release();
            }
        },
        removeFile: async (p: string) => {
            textFiles.delete(p);
            files.delete(p);
        },
        runsFilePath: () => "/profile/pdf2zh-mcp-runs.json",
        log: () => {},
        getPref: (key: string) => prefs[key],
        helper,
        discoverServerHealth: async (url: string) => ({
            serverUrl: url,
            version: "4.3.5-test",
            engines: ["pdf2zh_next"],
            message: "synthetic server ok",
        }),
        isLinkModeLinkedUrl: (mode?: number) => mode === 2,
        isPluginAlive: () => true,
        getProcessId: () => 1001,
        runTimeoutMs: options.runTimeoutMs,
    };

    const core = new Core(deps);
    core.setRunningState(true, "bridge-test-token-1234567890");
    world.core = core;
    world.deps = deps;
    world.helper = helper;
    world.Core = Core;
    world.mergeRunEvidence = mergeContext.exports.mergeRunEvidence;
    world.evidenceHelpers = evidenceContext.exports;
    world.helperContext = context;
    world.zoteroGlobal = zoteroGlobal;
    world.createZoteroDeps = bridgeContext.createZoteroDeps;

    world.rpc = async (
        tool: string,
        args: unknown,
        headers?: Record<string, string>,
    ) => {
        const [status, , body] = await core.handleHttpRequest({
            method: "POST",
            headers: {
                authorization: "Bearer bridge-test-token-1234567890",
                "content-type": "application/json",
                ...headers,
            },
            data: { tool, arguments: args },
        });
        return { status, json: JSON.parse(body), raw: body };
    };

    world.call = async (tool: string, args: unknown) => {
        const r = await world.rpc(tool, args);
        if (r.status !== 200 || !r.json.ok) {
            const err: any = new Error(
                r.json?.error?.message || "bridge error",
            );
            err.code = r.json?.error?.code;
            err.recovery = r.json?.error?.recovery;
            err.status = r.status;
            err.details = r.json?.error?.details;
            throw err;
        }
        return r.json.result;
    };

    world.waitRun = async (
        runId: string,
        targetStates: string[],
        timeoutMs = 4000,
    ) => {
        const deadline = Date.now() + timeoutMs;
        let last: any = null;
        while (Date.now() < deadline) {
            last = await world.call("pdf2zh_status", { run_id: runId });
            if (targetStates.includes(last.state)) return last;
            await new Promise((r) => setTimeout(r, 15));
        }
        throw new Error(
            `run ${runId} did not reach ${targetStates}: last=${JSON.stringify(last)}`,
        );
    };

    return world;
}

test("generated but unattached run blocks a fresh approved plan", async () => {
    const w = createWorld();
    w.behavior.importFailure = true;
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["generated_not_attached"]);
    const next = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(next.executable, false);
    await assert.rejects(
        w.call("pdf2zh_apply", { plan_id: next.plan_id, user_approved: true }),
    );
    assert.equal(w.serverSubmissions(), 1);
});

test("changed source bytes cannot reuse an earlier bilingual attachment", async () => {
    const w = createWorld();
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["succeeded"]);
    w.files.set(
        w.sourceA.filePath,
        new TextEncoder().encode("%PDF-1.4\nnew content\n%%EOF\n"),
    );
    const next = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(next.reuse_existing, false);
    assert.equal(next.executable, false);
});

test("a provider URL change invalidates the approval", async () => {
    const w = createWorld();
    const api = {
        activate: true,
        service: "siliconflowfree",
        model: "same",
        apiKey: "synthetic",
        apiType: "openai-compatible",
        apiUrl: "https://old.invalid/v1",
        extraData: {},
    };
    w.helperContext.addon.data.llmApis.map.set("one", api);
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    api.apiUrl = "https://new.invalid/v1";
    await assert.rejects(
        w.call("pdf2zh_apply", { plan_id: p.plan_id, user_approved: true }),
        (e: any) => e.code === "config_changed",
    );
    assert.equal(w.serverSubmissions(), 0);
});

test("durable run records omit source absolute paths", async () => {
    const w = createWorld();
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["succeeded"]);
    const saved = w.textFiles.get("/profile/pdf2zh-mcp-runs.json");
    assert.ok(!saved.includes(w.sourceA.filePath));
    assert.ok(!saved.includes("sourceFilePath"));
});

test("an uncertain submitted run stays blocked after reload and a new plan", async () => {
    const w = createWorld({ runTimeoutMs: 80 });
    w.behavior.hang = true;
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["needs_verification"]);
    const reloaded = new w.Core({ ...w.deps });
    reloaded.setRunningState(true, "synthetic-token");
    await reloaded.loadPersistedRuns();
    const next: any = await reloaded.callTool("pdf2zh_plan", {
        item_key: "SRCA0001",
    });
    assert.equal(next.executable, false);
    assert.equal(next.in_flight.run_id, r.run_id);
    await assert.rejects(
        reloaded.callTool("pdf2zh_apply", {
            plan_id: next.plan_id,
            user_approved: true,
        }),
    );
    assert.equal(w.serverSubmissions(), 1);
});

test("replaced output and unattributed siblings cannot be reused", async () => {
    const w = createWorld();
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    const done = await w.waitRun(r.run_id, ["succeeded"]);
    const dual = w.getByKey(1, done.bilingual_attachment_key);
    w.files.set(
        dual.filePath,
        new TextEncoder().encode("%PDF-1.4\nreplaced\n%%EOF\n"),
    );
    const plan = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(plan.executable, false);
    assert.equal(plan.reuse_existing, false);
    const check = await w.call("pdf2zh_status", { run_id: r.run_id });
    assert.equal(check.state, "needs_verification");
    assert.equal(w.serverSubmissions(), 1);
});

test("persistence failure prevents submission and legacy run paths are removed", async () => {
    const w = createWorld();
    w.deps.writeTextFile = async () => {
        throw new Error("disk unavailable C:\\private\\record.json");
    };
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    await assert.rejects(
        w.call("pdf2zh_apply", { plan_id: p.plan_id, user_approved: true }),
    );
    assert.equal(w.serverSubmissions(), 0);
    const good = createWorld({ runTimeoutMs: 80 });
    good.behavior.hang = true;
    const p2 = await good.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await good.call("pdf2zh_apply", {
        plan_id: p2.plan_id,
        user_approved: true,
    });
    await good.waitRun(r.run_id, ["needs_verification"]);
    const path = "/profile/pdf2zh-mcp-runs.json";
    const record = JSON.parse(good.textFiles.get(path));
    record.runs[0].sourceFilePath = "C:\\private\\paper.pdf";
    record.runs[0].unknownPrivate = "/private/paper.pdf";
    good.textFiles.set(path, JSON.stringify(record));
    const reloaded = new good.Core({ ...good.deps });
    reloaded.setRunningState(true, "synthetic-token");
    await reloaded.loadPersistedRuns();
    const saved = good.textFiles.get(path);
    assert.ok(!saved.includes("sourceFilePath") && !saved.includes("private"));
    const blocked: any = await reloaded.callTool("pdf2zh_plan", {
        item_key: "SRCA0001",
    });
    assert.equal(blocked.executable, false);
    assert.equal(good.serverSubmissions(), 1);
});

test("request options are frozen after approval, not re-read before send", async () => {
    const w = createWorld();
    const api = {
        activate: true,
        service: "siliconflowfree",
        model: "same",
        apiKey: "synthetic",
        apiType: "openai-compatible",
        apiUrl: "https://old.invalid/v1",
        extraData: { temperature: "0" },
    };
    w.helperContext.addon.data.llmApis.map.set("one", api);
    let release!: () => void;
    w.helper.runPreflight = async () =>
        new Promise<void>((resolve) => {
            release = resolve;
        });
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    while (!release) await new Promise((resolve) => setTimeout(resolve, 1));
    api.apiUrl = "https://new.invalid/v1";
    api.extraData.temperature = "1";
    release();
    await w.waitRun(r.run_id, ["succeeded"]);
    assert.equal(w.postBodies[0].llm_api.apiUrl, "https://old.invalid/v1");
    assert.equal(w.postBodies[0].llm_api.extraData.temperature, "0");
    assert.equal(w.serverSubmissions(), 1);
});

test("HTTP errors and records redact embedded paths and API URLs", async () => {
    const w = createWorld();
    w.behavior.preflightError =
        "failed C:\\Users\\Private\\paper.pdf /home/private/paper.pdf https://api.invalid/v1?key=secret";
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    const status = await w.waitRun(r.run_id, ["failed"]);
    const text =
        JSON.stringify(status) +
        w.textFiles.get("/profile/pdf2zh-mcp-runs.json");
    for (const sensitive of [
        "C:\\Users\\Private",
        "/home/private",
        "https://api.invalid",
    ])
        assert.ok(!text.includes(sensitive));
    assert.equal(w.serverSubmissions(), 0);
});

test("two bridge instances cannot reserve the same source concurrently", async () => {
    const w = createWorld();
    w.behavior.delayMs = 150;
    const other = new w.Core({ ...w.deps });
    other.setRunningState(true, "synthetic-token");
    const a: any = await w.core.callTool("pdf2zh_plan", {
        item_key: "SRCA0001",
    });
    const b: any = await other.callTool("pdf2zh_plan", {
        item_key: "SRCA0001",
    });
    const result = await Promise.allSettled([
        w.core.callTool("pdf2zh_apply", {
            plan_id: a.plan_id,
            user_approved: true,
        }),
        other.callTool("pdf2zh_apply", {
            plan_id: b.plan_id,
            user_approved: true,
        }),
    ]);
    assert.equal(result.filter((x) => x.status === "fulfilled").length, 1);
    await new Promise((resolve) => setTimeout(resolve, 250));
    assert.equal(w.serverSubmissions(), 1);
});

test("independent bridge instances preserve each other's completed records", async () => {
    const w = createWorld();
    w.behavior.delayMs = 80;
    const other = new w.Core({ ...w.deps });
    other.setRunningState(true, "synthetic-token");
    const a: any = await w.core.callTool("pdf2zh_plan", {
        item_key: "SRCA0001",
    });
    const b: any = await other.callTool("pdf2zh_plan", {
        item_key: "SRCB0001",
    });
    const ra: any = await w.core.callTool("pdf2zh_apply", {
        plan_id: a.plan_id,
        user_approved: true,
    });
    const rb: any = await other.callTool("pdf2zh_apply", {
        plan_id: b.plan_id,
        user_approved: true,
    });
    await w.waitRun(ra.run_id, ["succeeded"]);
    let sb: any;
    for (let i = 0; i < 100; i++) {
        sb = await other.callTool("pdf2zh_status", { run_id: rb.run_id });
        if (sb.state === "succeeded") break;
        await new Promise((resolve) => setTimeout(resolve, 10));
    }
    assert.equal(sb.state, "succeeded");
    const saved = JSON.parse(w.textFiles.get("/profile/pdf2zh-mcp-runs.json"));
    assert.equal(
        saved.runs.find((x: any) => x.runId === ra.run_id).state,
        "succeeded",
    );
    assert.equal(
        saved.runs.find((x: any) => x.runId === rb.run_id).state,
        "succeeded",
    );
    assert.equal(w.serverSubmissions(), 2);
});

test("deleting initialized history or loading corrupt history fails closed", async () => {
    const w = createWorld({ runTimeoutMs: 80 });
    w.behavior.hang = true;
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["needs_verification"]);
    const path = "/profile/pdf2zh-mcp-runs.json";
    const backup = w.textFiles.get(path);
    w.textFiles.delete(path);
    const missing = new w.Core({ ...w.deps });
    missing.setRunningState(true, "synthetic-token");
    await assert.rejects(
        missing.callTool("pdf2zh_plan", { item_key: "SRCA0001" }),
    );
    w.textFiles.set(path, "not json");
    const broken = new w.Core({ ...w.deps });
    broken.setRunningState(true, "synthetic-token");
    await assert.rejects(
        broken.callTool("pdf2zh_plan", { item_key: "SRCA0001" }),
    );
    w.textFiles.set(path, backup);
    assert.equal(w.serverSubmissions(), 1);
});

test("plan reads existing history without rewriting it", async () => {
    const w = createWorld({ runTimeoutMs: 80 });
    w.behavior.hang = true;
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["needs_verification"]);
    let writes = 0;
    const readonly = new w.Core({
        ...w.deps,
        writeTextFile: async () => {
            writes++;
            throw new Error("unexpected write");
        },
    });
    readonly.setRunningState(true, "synthetic-token");
    const plan: any = await readonly.callTool("pdf2zh_plan", {
        item_key: "SRCA0001",
    });
    assert.equal(plan.executable, false);
    assert.equal(writes, 0);
});

test("unresolved history is retained beyond fifty newer records", async () => {
    const w = createWorld({ runTimeoutMs: 80 });
    w.behavior.hang = true;
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["needs_verification"]);
    const path = "/profile/pdf2zh-mcp-runs.json";
    const saved = JSON.parse(w.textFiles.get(path));
    for (let i = 0; i < 60; i++)
        saved.runs.push({
            ...saved.runs[0],
            runId: `run-extra-${i}`,
            sourceKey: `X${String(i).padStart(7, "0")}`,
            state: "failed",
            errorCode: "preflight_or_validation_failed",
            mayHaveSubmitted: false,
            startedAt: saved.runs[0].startedAt + i + 1,
        });
    w.textFiles.set(path, JSON.stringify(saved));
    const loaded = new w.Core({ ...w.deps });
    loaded.setRunningState(true, "synthetic-token");
    await loaded.loadPersistedRuns();
    const next: any = await loaded.callTool("pdf2zh_plan", {
        item_key: "SRCA0001",
    });
    assert.equal(next.executable, false);
    assert.equal(next.in_flight.run_id, r.run_id);
    assert.equal(JSON.parse(w.textFiles.get(path)).runs.length, 61);
});

test("preflight route or source drift after apply cannot submit", async () => {
    for (const drift of ["route", "source", "table"]) {
        const w = createWorld();
        let release!: () => void;
        w.helper.runPreflight = async (tasks: any[]) => {
            await new Promise<void>((resolve) => {
                release = resolve;
            });
            if (drift === "route")
                tasks[0].config.serverUrl = "http://127.0.0.1:19999";
            if (drift === "table") tasks[0].config.tableMode = "changed";
        };
        const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
        const r = await w.call("pdf2zh_apply", {
            plan_id: p.plan_id,
            user_approved: true,
        });
        while (!release) await new Promise((resolve) => setTimeout(resolve, 1));
        if (drift === "source")
            w.files.set(
                w.sourceA.filePath,
                new TextEncoder().encode("%PDF-1.4\nchanged\n%%EOF\n"),
            );
        release();
        const status = await w.waitRun(r.run_id, ["failed"]);
        assert.equal(status.error.code, "preflight_or_validation_failed");
        assert.equal(w.serverSubmissions(), 0);
    }
});

test("bridge endpoint enforces auth, origin/UA restrictions, disabled state and redaction", async () => {
    const w = createWorld();
    const c = w.core;

    // No token -> 401, never leaks expected token.
    const noAuth = await c.handleHttpRequest({
        method: "POST",
        headers: {},
        data: { tool: "pdf2zh_health", arguments: {} },
    });
    assert.equal(noAuth[0], 401);
    assert.ok(!noAuth[2].includes("bridge-test-token"));

    // Wrong token -> 401.
    assert.equal(
        (await w.rpc("pdf2zh_health", {}, { authorization: "Bearer wrong" }))
            .status,
        401,
    );

    // Browser Origin or Mozilla User-Agent blocked even with token.
    assert.equal(
        (await w.rpc("pdf2zh_health", {}, { origin: "https://evil.example" }))
            .status,
        403,
    );
    assert.equal(
        (await w.rpc("pdf2zh_health", {}, { "user-agent": "Mozilla/5.0" }))
            .status,
        403,
    );

    // Disabled bridge refuses calls even with valid token.
    c.setRunningState(false, "bridge-test-token-1234567890");
    const disabled = await w.rpc("pdf2zh_health", {});
    assert.equal(disabled.status, 503);
    assert.equal(disabled.json.error.code, "mcp_disabled");
    c.setRunningState(true, "bridge-test-token-1234567890");
    w.prefs.mcpEnabled = false;
    assert.equal((await w.rpc("pdf2zh_health", {})).status, 503);
    w.prefs.mcpEnabled = true;

    // Health distinguishes bridge, plugin and Server health, never leaks apiKey.
    const h = await w.call("pdf2zh_health", {});
    assert.equal(h.bridge.running, true);
    assert.equal(h.plugin.alive, true);
    assert.equal(h.server.reachable, true);
    assert.equal(h.server.version, "4.3.5-test");
    assert.ok(!JSON.stringify(h).includes(SECRET_API_KEY));
    assert.equal(w.serverSubmissions(), 0);

    // Unknown tool and extra envelope fields rejected.
    assert.equal((await w.rpc("evil_tool", {})).status, 400);
    const extraField = await c.handleHttpRequest({
        method: "POST",
        headers: { authorization: "Bearer bridge-test-token-1234567890" },
        data: { tool: "pdf2zh_health", arguments: {}, token: "x" },
    });
    assert.equal(extraField[0], 400);
});

test("plan is read-only, precise and rejects wrong keys/parents/orphans/missing/translated/group/non-PDF", async () => {
    const w = createWorld();
    const beforeCount = w.byId.size;
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(p.executable, true);
    assert.equal(p.reuse_existing, false);
    assert.equal(p.source.item_key, "SRCA0001");
    assert.equal(p.source.parent_key, "PARENTA1");
    assert.equal(p.parent_key, undefined); // not top-level confusion
    assert.equal(p.risk.server_is_loopback, true);
    assert.ok(!JSON.stringify(p).includes("/data/storage"));
    assert.ok(!JSON.stringify(p).includes(SECRET_API_KEY));
    assert.equal(w.serverSubmissions(), 0);
    assert.equal(w.byId.size, beforeCount);
    assert.deepEqual(w.setPrefCalls, []);

    const expectErr = async (key: string, code: string) => {
        try {
            await w.call("pdf2zh_plan", { item_key: key });
            assert.fail(`Expected ${code} for ${key}`);
        } catch (err: any) {
            assert.equal(err.code, code, `for ${key}: ${err.message}`);
        }
        assert.equal(w.serverSubmissions(), 0);
    };

    await expectErr("PARENTA1", "not_attachment");
    await expectErr("NOTHERE1", "item_not_found");

    w.addAttachment({
        key: "ORPHAN01",
        parentId: null,
        fileName: "orphan.pdf",
    });
    await expectErr("ORPHAN01", "orphan_attachment");

    const missing = w.addAttachment({
        key: "MISSING1",
        parentId: w.parentA.id,
        fileName: "missing.pdf",
    });
    w.files.delete(missing.filePath);
    await expectErr("MISSING1", "source_missing");

    w.addAttachment({
        key: "TRANS001",
        parentId: w.parentA.id,
        fileName: "paper.zh-CN.dual.pdf",
    });
    await expectErr("TRANS001", "not_origin_pdf");

    const txt = w.addAttachment({
        key: "TEXTFILE",
        parentId: w.parentA.id,
        fileName: "notes.txt",
        contentType: "text/plain",
    });
    txt.filePath = txt.filePath!.replace(/\.pdf$/, ".txt");
    await expectErr("TEXTFILE", "not_pdf_attachment");

    const groupParent = w.addRegular("GRPPAR01", 2, "Group Paper");
    w.addAttachment({
        key: "GRPATT01",
        parentId: groupParent.id,
        fileName: "group.pdf",
        libraryID: 2,
    });
    await expectErr("GRPATT01", "wrong_library");
});

test("explicit approval, exact parent attachment, headless behavior, idempotent apply and existing reuse", async () => {
    const w = createWorld();
    const origA = w.files.get(w.sourceA.filePath)!.slice();

    // Plan never authorizes; apply without explicit approval is refused via tool validation.
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    for (const args of [
        { plan_id: p.plan_id },
        { plan_id: p.plan_id, user_approved: false },
        { plan_id: p.plan_id, user_approved: "true" },
    ]) {
        const r = await w.rpc("pdf2zh_apply", args);
        assert.equal(r.status, 403);
        assert.equal(r.json.error.code, "approval_required");
    }
    assert.equal(w.serverSubmissions(), 0);

    // Client-supplied overrides are rejected outright.
    const overrideRes = await w.rpc("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
        item_key: "SRCB0001",
        service: "evil-service",
    });
    assert.equal(overrideRes.status, 400);
    assert.equal(overrideRes.json.error.code, "unknown_field");
    assert.equal(w.serverSubmissions(), 0);

    // Valid approved apply runs the real plugin chain with Paper B selected in UI.
    const applyRes = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    assert.ok(applyRes.run_id.startsWith("run-"));
    assert.equal(applyRes.state, "running");

    const done = await w.waitRun(applyRes.run_id, ["succeeded"]);
    assert.equal(done.state, "succeeded");
    assert.equal(done.state_label, "成功");
    assert.ok(done.bilingual_attachment_key);
    assert.notEqual(done.bilingual_attachment_key, "SRCA0001");

    const dualItem = w.byId.get(
        Array.from(w.byId.values()).find(
            (it: FakeItem) => it.key === done.bilingual_attachment_key,
        )!.id,
    );
    assert.equal(
        dualItem.parentItemID,
        w.parentA.id,
        "attached under Paper A parent, not selected Paper B",
    );
    assert.equal(
        w.parentB.getAttachments().length,
        1,
        "Paper B got no new attachment",
    );
    assert.deepEqual(
        w.files.get(w.sourceA.filePath),
        origA,
        "original PDF bytes unchanged",
    );
    assert.equal(w.serverSubmissions(), 1);
    assert.equal(w.alerts.length, 0, "no modal alerts");
    assert.equal(
        w.readerOpens.length,
        0,
        "reader never opened despite dual-open=true",
    );
    assert.equal(w.progressWindows.length, 0, "no progress windows");

    // Repeated apply of the same plan returns the same run without new work.
    const again = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    assert.equal(again.run_id, applyRes.run_id);
    assert.equal(again.duplicate_apply, true);
    assert.equal(w.serverSubmissions(), 1);

    // Re-planning after success safely reuses the existing verified bilingual attachment.
    const p2 = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(p2.reuse_existing, true);
    assert.equal(p2.existing.status, "reusable");
    const r2 = await w.call("pdf2zh_apply", {
        plan_id: p2.plan_id,
        user_approved: true,
    });
    assert.equal(r2.reused, true);
    assert.equal(r2.state, "succeeded");
    assert.equal(r2.bilingual_attachment_key, done.bilingual_attachment_key);
    assert.equal(
        w.serverSubmissions(),
        1,
        "reusing existing bilingual never re-translates",
    );
    assert.equal(w.parentA.getAttachments().length, 2);
});

test("plan expiry and source/config/output drift block apply without submitting", async () => {
    const w = createWorld();

    // Expiry
    const p1 = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    w.advance(5 * 60 * 1000 + 10);
    await assert.rejects(
        w.call("pdf2zh_apply", { plan_id: p1.plan_id, user_approved: true }),
        (err: any) => err.code === "plan_expired",
    );

    // Source byte drift
    const p2 = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    w.files.set(
        w.sourceA.filePath,
        new TextEncoder().encode("%PDF-1.4\nchanged\n%%EOF\n"),
    );
    await assert.rejects(
        w.call("pdf2zh_apply", { plan_id: p2.plan_id, user_approved: true }),
        (err: any) => err.code === "source_changed",
    );
    // Restore source bytes
    w.files.set(w.sourceA.filePath, SOURCE_PDF);

    // Config drift
    const p3 = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    w.prefs.targetLang = "ja";
    await assert.rejects(
        w.call("pdf2zh_apply", { plan_id: p3.plan_id, user_approved: true }),
        (err: any) => err.code === "config_changed",
    );
    w.prefs.targetLang = "zh-CN";

    // Output changed after plan (someone added a valid bilingual manually)
    const p4 = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    w.addAttachment({
        key: "MANUALD1",
        parentId: w.parentA.id,
        fileName: "paper.zh-CN.dual.pdf",
        bytes: DUAL_PDF,
    });
    await assert.rejects(
        w.call("pdf2zh_apply", { plan_id: p4.plan_id, user_approved: true }),
        (err: any) => err.code === "output_changed",
    );
    assert.equal(w.serverSubmissions(), 0);
});

test("same-parent multiple origin PDFs never guess bilingual origin; exact source key still binds parent", async () => {
    const w = createWorld();
    // Add second origin under parent A plus an existing bilingual.
    w.addAttachment({
        key: "SRCA0002",
        parentId: w.parentA.id,
        fileName: "source-a2.pdf",
    });
    w.addAttachment({
        key: "DUALA999",
        parentId: w.parentA.id,
        fileName: "paper.zh-CN.dual.pdf",
        bytes: DUAL_PDF,
    });
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(p.source.origin_pdf_count_under_parent, 2);
    assert.equal(p.reuse_existing, false);
    assert.equal(p.blocked_reason, "ambiguous_existing_output");
    await assert.rejects(
        w.call("pdf2zh_apply", { plan_id: p.plan_id, user_approved: true }),
        (err: any) => err.code === "ambiguous_existing_output",
    );
    assert.equal(w.serverSubmissions(), 0);

    // With two origin PDFs and NO existing dual, exact key resolves the target unambiguously.
    const w2 = createWorld();
    w2.addAttachment({
        key: "SRCA0002",
        parentId: w2.parentA.id,
        fileName: "source-a2.pdf",
    });
    const p2 = await w2.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(p2.executable, true);
    const r2 = await w2.call("pdf2zh_apply", {
        plan_id: p2.plan_id,
        user_approved: true,
    });
    const s2 = await w2.waitRun(r2.run_id, ["succeeded"]);
    const dualItem2 = Array.from(w2.byId.values()).find(
        (it: FakeItem) => it.key === s2.bilingual_attachment_key,
    )!;
    assert.equal(dualItem2.parentItemID, w2.parentA.id);
    assert.equal(w2.parentB.getAttachments().length, 1);
});

test("concurrent apply of same plan or same source never double-submits or double-attaches", async () => {
    const w = createWorld();
    w.behavior.delayMs = 100;
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const [a1, a2] = await Promise.all([
        w.call("pdf2zh_apply", { plan_id: p.plan_id, user_approved: true }),
        w.call("pdf2zh_apply", { plan_id: p.plan_id, user_approved: true }),
    ]);
    assert.equal(a1.run_id, a2.run_id);

    // Two different plans on the same source: second live apply rejected with source_in_flight.
    const w3 = createWorld();
    w3.behavior.delayMs = 120;
    const q1 = await w3.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const q2 = await w3.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const first = await w3.call("pdf2zh_apply", {
        plan_id: q1.plan_id,
        user_approved: true,
    });
    const secondResult = await w3.rpc("pdf2zh_apply", {
        plan_id: q2.plan_id,
        user_approved: true,
    });
    assert.equal(secondResult.status, 409);
    assert.equal(secondResult.json.error.code, "source_in_flight");
    assert.equal(secondResult.json.error.details.run_id, first.run_id);
    await w3.waitRun(first.run_id, ["succeeded"]);
    assert.equal(w3.serverSubmissions(), 1);
    assert.equal(w3.parentA.getAttachments().length, 2);

    await w.waitRun(a1.run_id, ["succeeded"]);
    assert.equal(w.serverSubmissions(), 1);
    assert.equal(w.parentA.getAttachments().length, 2);
});

test("preflight failure, translation failure and import failure follow distinct non-retry states", async () => {
    // 1. Preflight failure: failed before submit, reservation released, no charge/submit.
    const w = createWorld();
    w.behavior.preflightError = "Server offline apiKey=" + SECRET_API_KEY;
    const p1 = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r1 = await w.call("pdf2zh_apply", {
        plan_id: p1.plan_id,
        user_approved: true,
    });
    const s1 = await w.waitRun(r1.run_id, ["failed"]);
    assert.equal(s1.error.code, "preflight_or_validation_failed");
    assert.ok(!s1.error.message.includes(SECRET_API_KEY), "error is redacted");
    assert.equal(w.serverSubmissions(), 0);

    // Fix server, new plan+apply succeeds -> pendingOperations was released.
    w.behavior.preflightError = null;
    const p1b = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r1b = await w.call("pdf2zh_apply", {
        plan_id: p1b.plan_id,
        user_approved: true,
    });
    await w.waitRun(r1b.run_id, ["succeeded"]);
    assert.equal(w.serverSubmissions(), 1);

    // 2. Translation failure: failed, no auto-retry of translation POST, redacted error.
    const wt = createWorld();
    wt.behavior.translateError = "boom";
    const pt = await wt.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const rt = await wt.call("pdf2zh_apply", {
        plan_id: pt.plan_id,
        user_approved: true,
    });
    const st = await wt.waitRun(rt.run_id, ["failed"]);
    assert.equal(st.error.code, "translation_failed");
    assert.ok(!JSON.stringify(st).includes(SECRET_API_KEY));
    assert.equal(wt.serverSubmissions(), 1);
    assert.equal(wt.parentA.getAttachments().length, 1);

    // 3. Import failure after generation -> generated_not_attached; manual placement recovers without retranslation.
    const wi = createWorld();
    wi.behavior.importFailure = true;
    const pi = await wi.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const ri = await wi.call("pdf2zh_apply", {
        plan_id: pi.plan_id,
        user_approved: true,
    });
    const si = await wi.waitRun(ri.run_id, ["generated_not_attached"]);
    assert.equal(si.state_label, "已生成未挂回");
    assert.equal(si.bilingual_attachment_key, null);
    assert.ok(!JSON.stringify(si).includes(SECRET_API_KEY));
    assert.equal(wi.serverSubmissions(), 1);

    // Repeated status or apply never retranslates this already-submitted run.
    await wi.call("pdf2zh_status", { run_id: ri.run_id });
    const riAgain = await wi.call("pdf2zh_apply", {
        plan_id: pi.plan_id,
        user_approved: true,
    });
    assert.equal(riAgain.run_id, ri.run_id);
    assert.equal(wi.serverSubmissions(), 1);

    // Simulate manual recovery by importing the Server-generated dual file to the same parent.
    wi.addAttachment({
        key: "RECOVER1",
        parentId: wi.parentA.id,
        fileName: "manual.zh-CN.dual.pdf",
        bytes: DUAL_PDF,
    });
    const siRecovered = await wi.call("pdf2zh_status", { run_id: ri.run_id });
    assert.equal(siRecovered.state, "succeeded");
    assert.equal(siRecovered.bilingual_attachment_key, "RECOVER1");
    assert.equal(
        wi.serverSubmissions(),
        1,
        "recovery never triggers a second translation",
    );
});

test("plugin reload converts running plans/runs safely and reconciles verified results", async () => {
    // Interrupted run -> new core reports needs_verification, old plan_id invalid, no auto-retry.
    const w = createWorld();
    w.behavior.delayMs = 3000;
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    // Allow async execution to reach server submission and persist.
    await new Promise((resolve) => setTimeout(resolve, 60));

    // New core instance sharing persisted storage (simulating plugin reload).
    const deps2 = { ...w.deps };
    const core2 = new w.Core(deps2);
    core2.setRunningState(true, "bridge-test-token-1234567890");
    await core2.loadPersistedRuns();
    const s2 = (await core2.callTool("pdf2zh_status", {
        run_id: r.run_id,
    })) as any;
    assert.equal(s2.state, "needs_verification");
    assert.equal(s2.state_label, "结果待核实");

    await assert.rejects(
        core2.callTool("pdf2zh_apply", {
            plan_id: p.plan_id,
            user_approved: true,
        }),
        (err: any) => err.code === "plan_not_found",
    );
    assert.equal(w.serverSubmissions(), 1);

    // Reload after import already happened in Zotero -> reconciliation confirms via Zotero readback.
    const wDone = createWorld();
    const pd = await wDone.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const rd = await wDone.call("pdf2zh_apply", {
        plan_id: pd.plan_id,
        user_approved: true,
    });
    await wDone.waitRun(rd.run_id, ["succeeded"]);
    // Simulate record state as interrupted-before-finish on disk to test recovery reconciliation.
    const core3 = new wDone.Core({ ...wDone.deps });
    core3.setRunningState(true, "tok3-1234567890abcdef");
    const persisted = JSON.parse(
        wDone.textFiles.get("/profile/pdf2zh-mcp-runs.json"),
    );
    persisted.runs[0].state = "needs_verification";
    persisted.runs[0].importedAttachmentKeys = [];
    persisted.runs[0].verification = null;
    wDone.textFiles.set(
        "/profile/pdf2zh-mcp-runs.json",
        JSON.stringify(persisted),
    );
    const core4 = new wDone.Core({ ...wDone.deps });
    core4.setRunningState(true, "tok4-1234567890abcdef");
    await core4.loadPersistedRuns();
    const rec = (await core4.callTool("pdf2zh_status", {
        run_id: rd.run_id,
    })) as any;
    assert.equal(
        rec.state,
        "succeeded",
        `expected reconciliation to succeed: ${JSON.stringify(rec)}`,
    );
    assert.ok(rec.bilingual_attachment_key);
});

test("MCP timeout does not attribute an unrelated late attachment without output proof", async () => {
    const w = createWorld({ runTimeoutMs: 80 });
    w.behavior.hang = true;
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    const s = await w.waitRun(r.run_id, ["needs_verification"], 3000);
    assert.equal(s.error.code, "run_timeout");
    assert.ok(s.error.recovery.includes("不要立即重发"));
    assert.equal(w.serverSubmissions(), 1);
    w.behavior.hang = false;

    // A new sibling alone does not prove it came from this run.
    w.addAttachment({
        key: "LATE0001",
        parentId: w.parentA.id,
        fileName: "late.zh-CN.dual.pdf",
        bytes: DUAL_PDF,
    });
    const late = await w.call("pdf2zh_status", { run_id: r.run_id });
    assert.equal(late.state, "needs_verification");
    assert.equal(late.bilingual_attachment_key, null);
    assert.equal(w.serverSubmissions(), 1);
});

test("a genuine late result is reconciled using captured output bytes", async () => {
    const w = createWorld({ runTimeoutMs: 80 });
    w.behavior.delayMs = 200;
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["needs_verification"]);
    const late = await w.waitRun(r.run_id, ["succeeded"]);
    assert.ok(late.bilingual_attachment_key);
    assert.equal(w.serverSubmissions(), 1);
});

test("verification catches wrong-parent misattachment and corrupted PDF output", async () => {
    // Imported item placed under wrong parent: never report succeeded.
    const w = createWorld();
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    // Add a decoy translated PDF under Paper B (selected item), unrelated to A.
    w.addAttachment({
        key: "DECOYD01",
        parentId: w.parentB.id,
        fileName: "decoy-dual.pdf",
        bytes: DUAL_PDF,
    });
    const done = await w.waitRun(r.run_id, ["succeeded", "needs_verification"]);
    // Normal run succeeded under A; decoy under B must never be returned as A's bilingual key.
    if (done.state === "succeeded") {
        const item = Array.from(w.byId.values()).find(
            (it: FakeItem) => it.key === done.bilingual_attachment_key,
        )!;
        assert.equal(item.parentItemID, w.parentA.id);
        assert.notEqual(done.bilingual_attachment_key, "DECOYD01");
    }
    assert.equal(w.parentB.getAttachments().length, 2);

    // Invalid non-PDF bytes from Server cannot be verified as a readable PDF.
    const w2 = createWorld();
    w2.behavior.invalidDownloadedPdf = true;
    const p2 = await w2.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r2 = await w2.call("pdf2zh_apply", {
        plan_id: p2.plan_id,
        user_approved: true,
    });
    const s2 = await w2.waitRun(r2.run_id, [
        "generated_not_attached",
        "needs_verification",
    ]);
    assert.notEqual(s2.state, "succeeded");
    assert.equal(w2.serverSubmissions(), 1);
});

test("preflight failure never leaks POSIX path into status, runs store, reload or logs", async () => {
    const w = createWorld();
    const logs: string[] = [];
    w.deps.log = (...args: unknown[]) => {
        logs.push(args.map(String).join(" "));
    };
    w.behavior.preflightError = "failed path=/home/synthetic/paper.pdf";
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["failed"]);
    const rpcRes = await w.rpc("pdf2zh_status", { run_id: r.run_id });
    assert.equal(rpcRes.status, 200);
    assert.equal(rpcRes.json.result.state, "failed");
    assert.equal(
        rpcRes.json.result.error.code,
        "preflight_or_validation_failed",
    );
    assert.ok(rpcRes.json.result.error.message);
    assert.ok(rpcRes.json.result.error.recovery);
    const runsRaw = w.textFiles.get("/profile/pdf2zh-mcp-runs.json") || "";
    const core2 = new w.Core({ ...w.deps });
    core2.setRunningState(true, "bridge-test-token-1234567890");
    await core2.loadPersistedRuns();
    const [s2, , b2] = await core2.handleHttpRequest({
        method: "POST",
        headers: {
            authorization: "Bearer bridge-test-token-1234567890",
            "content-type": "application/json",
        },
        data: {
            tool: "pdf2zh_status",
            arguments: { run_id: r.run_id },
        },
    });
    assert.equal(s2, 200);
    const combined = [rpcRes.raw, logs.join("\n"), runsRaw, b2].join("\n");
    for (const fragment of [
        "/home/synthetic/paper.pdf",
        "/home/synthetic",
        "synthetic",
        "paper.pdf",
    ]) {
        assert.ok(
            !combined.includes(fragment),
            `leaked ${fragment} in recovery case 1 output: ${combined.slice(0, 6000)}`,
        );
    }
    assert.equal(w.serverSubmissions(), 0);
});

test("preflight failure never leaks quoted Windows path into status, runs store, reload or logs", async () => {
    const w = createWorld();
    const logs: string[] = [];
    w.deps.log = (...args: unknown[]) => {
        logs.push(args.map(String).join(" "));
    };
    w.behavior.preflightError = String.raw`failed C:\Users\O'Brien\Synthetic\paper.pdf`;
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["failed"]);
    const rpcRes = await w.rpc("pdf2zh_status", { run_id: r.run_id });
    assert.equal(rpcRes.status, 200);
    assert.equal(rpcRes.json.result.state, "failed");
    assert.equal(
        rpcRes.json.result.error.code,
        "preflight_or_validation_failed",
    );
    assert.ok(rpcRes.json.result.error.message);
    assert.ok(rpcRes.json.result.error.recovery);
    const runsRaw = w.textFiles.get("/profile/pdf2zh-mcp-runs.json") || "";
    const core2 = new w.Core({ ...w.deps });
    core2.setRunningState(true, "bridge-test-token-1234567890");
    await core2.loadPersistedRuns();
    const [s2, , b2] = await core2.handleHttpRequest({
        method: "POST",
        headers: {
            authorization: "Bearer bridge-test-token-1234567890",
            "content-type": "application/json",
        },
        data: {
            tool: "pdf2zh_status",
            arguments: { run_id: r.run_id },
        },
    });
    assert.equal(s2, 200);
    const combined = [rpcRes.raw, logs.join("\n"), runsRaw, b2].join("\n");
    for (const fragment of [
        String.raw`C:\Users\O'Brien\Synthetic\paper.pdf`,
        String.raw`C:\Users`,
        String.raw`Users\O`,
        "O'Brien",
        "Brien",
        "Synthetic",
        "paper.pdf",
    ]) {
        assert.ok(
            !combined.includes(fragment),
            `leaked ${fragment} in recovery case 2 output: ${combined.slice(0, 6000)}`,
        );
    }
    assert.equal(w.serverSubmissions(), 0);
});

test("bridge internal exceptions, persist errors and unknown labels omit raw paths in responses and logs", async () => {
    const w = createWorld();
    const logs: string[] = [];
    w.deps.log = (...args: unknown[]) => {
        logs.push(args.map(String).join(" "));
    };
    const forbidden = [
        "/home/synthetic",
        "synthetic",
        "O'Brien",
        "Brien",
        "paper.pdf",
    ];
    w.deps.getItemByKeyAsync = async () => {
        const err: any = new Error(
            String.raw`ENOENT failed path=/home/synthetic/paper.pdf at C:/Users/O'Brien\Synthetic\paper.pdf`,
        );
        err.code = "EACCES";
        err.stack =
            "Error: stack at /home/synthetic/app.js:1:1\n at C://private//x.js:2:2";
        throw err;
    };
    const internal = await w.rpc("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(internal.status, 500);
    assert.equal(internal.json.ok, false);
    assert.equal(internal.json.error.code, "internal_error");
    assert.ok(internal.json.error.message);
    assert.ok(internal.json.error.recovery);
    const internalCombined = internal.raw + "\n" + logs.join("\n");
    for (const frag of forbidden)
        assert.ok(
            !internalCombined.includes(frag),
            `internal error leaked ${frag}: ${internalCombined}`,
        );
    assert.ok(
        logs.some((l) => l.includes("Error(EACCES)")),
        "log retains safe class and errno tag",
    );

    const unknownTool = await w.rpc(String.raw`C:/Users/O'Brien\tool`, {});
    assert.equal(unknownTool.status, 400);
    assert.equal(unknownTool.json.error.code, "unknown_tool");
    assert.ok(!unknownTool.raw.includes("O'Brien"));
    assert.ok(!unknownTool.raw.includes("Brien"));

    const [fieldStatus, , fieldBody] = await w.core.handleHttpRequest({
        method: "POST",
        headers: {
            authorization: "Bearer bridge-test-token-1234567890",
            "content-type": "application/json",
        },
        data: {
            tool: "pdf2zh_health",
            arguments: {},
            [String.raw`path=C:/Users/O'Brien\extra`]: true,
        },
    });
    assert.equal(fieldStatus, 400);
    assert.equal(JSON.parse(fieldBody).error.code, "unknown_field");
    assert.ok(!fieldBody.includes("O'Brien"));
    assert.ok(!fieldBody.includes("Brien"));

    const w2 = createWorld();
    const persistLogs: string[] = [];
    w2.deps.log = (...args: unknown[]) => {
        persistLogs.push(args.map(String).join(" "));
    };
    const origWrite = w2.deps.writeTextFile;
    let runsWrites = 0;
    w2.deps.writeTextFile = async (p: string, content: string) => {
        if (p.endsWith("pdf2zh-mcp-runs.json")) {
            runsWrites++;
            if (runsWrites > 1) {
                const err: any = new Error(
                    String.raw`EACCES open C:/Users/O'Brien\Synthetic\paper.pdf`,
                );
                err.code = "EACCES";
                throw err;
            }
        }
        return origWrite(p, content);
    };
    const p2 = await w2.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r2 = await w2.call("pdf2zh_apply", {
        plan_id: p2.plan_id,
        user_approved: true,
    });
    await w2.waitRun(r2.run_id, ["failed", "needs_verification"]);
    const status2 = await w2.rpc("pdf2zh_status", { run_id: r2.run_id });
    const persistCombined = persistLogs.join("\n") + "\n" + status2.raw;
    for (const frag of ["O'Brien", "Brien", "Synthetic", "paper.pdf"])
        assert.ok(
            !persistCombined.includes(frag),
            `persist failure leaked ${frag}: ${persistCombined}`,
        );
    assert.ok(
        persistLogs.some((l) => l.includes("Error(EACCES)")),
        "persist log keeps safe error tag",
    );
    assert.equal(w2.serverSubmissions(), 0);
});

test("legacy persisted error fields are normalized on reload while identity and state survive", async () => {
    const w = createWorld();
    w.behavior.preflightError = String.raw`failed C:/Users/O'Brien\Synthetic\paper.pdf`;
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["failed"]);

    const storePath = "/profile/pdf2zh-mcp-runs.json";
    const stored = JSON.parse(w.textFiles.get(storePath)!);
    const base = stored.runs[0];
    base.errorMessage = "failed path=/home/synthetic/paper.pdf";
    base.recovery =
        String.raw`open C:/Users/O'Brien\Synthetic\paper.pdf` +
        " https://api.example.com/v1?key=supersecret";
    base.phase = String.raw`phase C:/Users/O'Brien\phase`;
    base.serverTaskId = String.raw`task C:/Users/O'Brien\id`;
    base.serverOutputs = [
        String.raw`C:/Users/O'Brien\Synthetic\out-dual.pdf`,
        "/home/synthetic/second-dual.pdf",
    ];
    const second = {
        ...base,
        runId: "run-legacy-windows-2",
        state: "failed",
        errorCode: String.raw`E_\home\synthetic`,
        errorMessage: String.raw`failed C:/Users/O'Brien\Synthetic\paper.pdf`,
        recovery: "fixed recovery guidance",
        serverOutputs: [],
        startedAt: base.startedAt + 1000,
    };
    stored.runs.push(second);
    w.textFiles.set(storePath, JSON.stringify(stored));

    const logs: string[] = [];
    const core2 = new w.Core({
        ...w.deps,
        log: (...args: unknown[]) => logs.push(args.map(String).join(" ")),
    });
    core2.setRunningState(true, "bridge-test-token-1234567890");
    await core2.loadPersistedRuns();

    const readStatus = async (runId: string) => {
        const [status, , body] = await core2.handleHttpRequest({
            method: "POST",
            headers: {
                authorization: "Bearer bridge-test-token-1234567890",
                "content-type": "application/json",
            },
            data: {
                tool: "pdf2zh_status",
                arguments: { run_id: runId },
            },
        });
        assert.equal(status, 200);
        return { raw: body, result: JSON.parse(body).result };
    };
    const s1 = await readStatus(base.runId);
    const s2 = await readStatus(second.runId);

    assert.equal(s1.result.state, "failed");
    assert.equal(s1.result.run_id, base.runId);
    assert.equal(s1.result.source.item_key, "SRCA0001");
    assert.equal(s1.result.error.code, "preflight_or_validation_failed");
    assert.equal(s1.result.phase, "unknown_phase");
    assert.equal(s1.result.server_task_id, null);
    assert.deepEqual(s1.result.server_outputs, [
        "out-dual.pdf",
        "second-dual.pdf",
    ]);
    assert.ok(s1.result.error.message);
    assert.ok(s1.result.error.recovery);

    assert.equal(s2.result.state, "failed");
    assert.equal(s2.result.error.code, "unknown_run_error");
    assert.ok(!s2.result.error.message.includes("O'Brien"));
    assert.equal(
        s2.result.error.recovery,
        "请先人工核对目标父条目附件与 PDF2zh Server 任务状态；未确认结果前不要重复提交可能已发起的翻译。",
    );

    const combined = [s1.raw, s2.raw, logs.join("\n")].join("\n");
    for (const frag of [
        "synthetic",
        "O'Brien",
        "Brien",
        "api.example.com",
        "supersecret",
    ]) {
        assert.ok(
            !combined.includes(frag),
            `legacy record leaked ${frag}: ${combined}`,
        );
    }
});

test("positive metadata, attachment name, keys, states and diagnostics survive sanitization", async () => {
    const w = createWorld();
    const h = await w.call("pdf2zh_health", {});
    assert.equal(h.bridge.endpoint_path, "/pdf2zh-mcp/v1");
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(p.source.parent_title, "Paper A Title");
    assert.equal(p.source.file_name, "source-a.pdf");
    assert.equal(p.source.item_key, "SRCA0001");
    assert.equal(p.source.parent_key, "PARENTA1");
    assert.equal(p.executable, true);

    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    assert.ok(r.run_id.startsWith("run-"));
    const s = await w.waitRun(r.run_id, ["succeeded"]);
    assert.equal(s.state, "succeeded");
    assert.equal(s.state_label, "成功");
    assert.equal(s.phase, "verified_attached");
    assert.equal(s.error, null);
    assert.equal(s.source.item_key, "SRCA0001");
    assert.equal(s.source.parent_key, "PARENTA1");
    assert.match(s.bilingual_attachment_key, /^[A-Z0-9]{8}$/);
    assert.equal(w.serverSubmissions(), 1);
});

const FIXTURE_INPUT_A = "文件路径：/home/synthetic/paper.pdf";
const FIXTURE_INPUT_B = "open file:///C:/Users/O'Brien/Synthetic/paper.pdf";
const FIXTURE_STORE_PATH = "/profile/pdf2zh-mcp-runs.json";
const FIXTURE_BASE_FRAGMENTS = [
    "/home/synthetic",
    "synthetic",
    "Synthetic",
    "paper.pdf",
    "O'Brien",
    "Brien",
    "file://",
    "C:/Users",
    String.raw`C:\Users`,
];
const FIXTURE_EXPECT = {
    preflight:
        "预检或文件校验在提交翻译请求前失败，未产生模型计费且预约已释放。修复 Server 连通性或预检问题后重新 plan/apply。",
    translation: "请求可能已提交；请先核对 Server 任务和已有输出，勿盲目重发。",
    verification:
        "请人工打开目标父条目核对附件；确认没有正确挂回前不要重复发起翻译。已导入的文件可保留或手动处理。",
    timeout:
        "不要立即重发！后台翻译或 Server 任务可能仍在继续。请稍后再次调用 pdf2zh_status（若随后完成并正确挂回会自动转为成功）或人工检查父条目与 Server 任务状态。",
    fallback:
        "请先人工核对目标父条目附件与 PDF2zh Server 任务状态；未确认结果前不要重复提交可能已发起的翻译。",
    healthOk:
        "PDF2zh Server 健康检查通过（固定状态说明，未透传 Server 原始消息）",
    healthFail:
        "PDF2zh Server 健康检查未通过（连接不可达、超时或响应不符合协议）",
};

function assertNoPrivateFragments(
    label: string,
    combined: string,
    extra: string[] = [],
) {
    for (const frag of [...FIXTURE_BASE_FRAGMENTS, ...extra]) {
        assert.ok(
            !combined.includes(frag),
            `${label} leaked ${frag}: ${combined.slice(0, 2000)}`,
        );
    }
}

async function fixtureSeedWorld() {
    const w = createWorld();
    w.behavior.preflightError = "synthetic seed preflight failure";
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["failed"]);
    const stored = JSON.parse(w.textFiles.get(FIXTURE_STORE_PATH)!);
    return { w, base: stored.runs[0] as Record<string, any> };
}

function cloneFixtureRecord(
    base: Record<string, any>,
    runId: string,
    patch: Record<string, any>,
) {
    return {
        ...JSON.parse(JSON.stringify(base)),
        runId,
        planId: `plan-${runId}`,
        startedAt: Number(base.startedAt) + 1000,
        ...patch,
    };
}

async function fixtureLoadCore(w: any, depsPatch: Record<string, any> = {}) {
    const logs: string[] = [];
    const core = new w.Core({
        ...w.deps,
        ...depsPatch,
        log: (...args: unknown[]) => logs.push(args.map(String).join(" ")),
    });
    core.setRunningState(true, "bridge-test-token-1234567890");
    await core.loadPersistedRuns();
    const statusRaw = async (runId: string) => {
        const [status, , body] = await core.handleHttpRequest({
            method: "POST",
            headers: {
                authorization: "Bearer bridge-test-token-1234567890",
                "content-type": "application/json",
            },
            data: {
                tool: "pdf2zh_status",
                arguments: { run_id: runId },
            },
        });
        assert.equal(status, 200);
        return { raw: body, result: JSON.parse(body).result };
    };
    return { core, logs, statusRaw };
}

async function waitCoreRun(core: any, runId: string, states: string[]) {
    const deadline = Date.now() + 4000;
    let last: any = null;
    while (Date.now() < deadline) {
        last = await core.callTool("pdf2zh_status", { run_id: runId });
        if (states.includes(last.state)) return last;
        await new Promise((r) => setTimeout(r, 15));
    }
    throw new Error(
        `core run ${runId} did not reach ${states}: ${JSON.stringify(last)}`,
    );
}

test("first public success requires all six readable outputs", async () => {
    const w = createWorld();
    w.behavior.customFileList = [
        "paper.mono.pdf",
        "paper.TB_dual.pdf",
        "paper.mono-cut.pdf",
        "paper.dual-cut.pdf",
        "paper.crop-compare.pdf",
        "paper.compare.pdf",
    ];
    w.helper.downloadTranslatedFile = async (name: string) =>
        new TextEncoder().encode(`%PDF-1.4\n% ${name}\n%%EOF\n`);
    let release!: () => void;
    let reached!: () => void;
    const paused = new Promise<void>((resolve) => {
        reached = resolve;
    });
    const gate = new Promise<void>((resolve) => {
        release = resolve;
    });
    const originalImport = w.zoteroGlobal.Attachments.importFromFile;
    let count = 0;
    w.zoteroGlobal.Attachments.importFromFile = async (args: any) => {
        if (++count === 3) {
            reached();
            await gate;
        }
        return originalImport(args);
    };
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await paused;
    const during = await Promise.all(
        Array.from({ length: 8 }, () =>
            w.call("pdf2zh_status", { run_id: r.run_id }),
        ),
    );
    assert.ok(during.every((x: any) => x.state !== "succeeded"));
    assert.equal(w.parentA.getAttachments().length, 3);
    release();
    const done = await w.waitRun(r.run_id, ["succeeded"]);
    assert.equal(w.parentA.getAttachments().length, 7);
    assert.equal(done.server_outputs.length, 6);
    assert.equal(w.serverSubmissions(), 1);
    const changed = w.byId.get(w.parentA.getAttachments()[6]);
    w.files.delete(changed.filePath);
    const missing = await w.call("pdf2zh_status", { run_id: r.run_id });
    assert.notEqual(missing.state, "succeeded");
    assert.equal(w.serverSubmissions(), 1);
    const restarted = new w.Core({ ...w.deps, getProcessId: () => 1002 });
    restarted.setRunningState(true, "synthetic-token");
    await restarted.loadPersistedRuns();
    const rechecked = await restarted.callTool("pdf2zh_status", {
        run_id: r.run_id,
    });
    assert.notEqual(rechecked.state, "succeeded");
    assert.equal(w.serverSubmissions(), 1);
});

test("legacy paths-only multi-output cannot succeed after an interrupted import", async () => {
    const w = createWorld();
    const names = ["paper.mono.pdf", "paper.TB_dual.pdf", "paper.mono-cut.pdf"];
    w.behavior.taskExtras = {
        fileList: [],
        filePaths: names.map((n) => `/synthetic/${n}`),
        bilingualDocument: true,
    };
    w.helper.downloadTranslatedFile = async (name: string) =>
        new TextEncoder().encode(`%PDF-1.4\n% ${name}\n%%EOF\n`);
    let release!: () => void, reached!: () => void;
    const paused = new Promise<void>((resolve) => {
        reached = resolve;
    });
    const gate = new Promise<void>((resolve) => {
        release = resolve;
    });
    const originalImport = w.zoteroGlobal.Attachments.importFromFile;
    let count = 0;
    w.zoteroGlobal.Attachments.importFromFile = async (args: any) => {
        if (++count === 3) {
            reached();
            await gate;
        }
        return originalImport(args);
    };
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await paused;
    for (let i = 0; i < 100; i++) {
        const saved = JSON.parse(
            w.textFiles.get(FIXTURE_STORE_PATH) || '{"runs":[]}',
        ).runs.find((x: any) => x.runId === r.run_id);
        if (saved?.importedAttachmentKeys?.length >= 2) break;
        await new Promise((resolve) => setTimeout(resolve, 5));
    }
    const pending = JSON.parse(
        w.textFiles.get(FIXTURE_STORE_PATH) || '{"runs":[]}',
    ).runs.find((x: any) => x.runId === r.run_id);
    if (pending.serverOutputs.length !== names.length) {
        release();
        assert.equal(pending.serverOutputs.length, names.length);
    }
    const restarted = new w.Core({ ...w.deps, getProcessId: () => 1002 });
    restarted.setRunningState(true, "synthetic-token");
    await restarted.loadPersistedRuns();
    const after = await restarted.callTool("pdf2zh_status", {
        run_id: r.run_id,
    });
    release();
    assert.notEqual(after.state, "succeeded");
    assert.equal(w.serverSubmissions(), 1);
});

test("manual reattachment rejects ambiguous or unsupported candidates", async () => {
    for (const mode of [
        "duplicate",
        "wrong-parent",
        "wrong-content",
        "baseline",
        "no-proof",
    ]) {
        const w = createWorld();
        const bytes = new TextEncoder().encode(
            "%PDF-1.4\n% paper.compare.pdf\n%%EOF\n",
        );
        if (mode === "baseline")
            w.addAttachment({
                key: "BASE0001",
                parentId: w.parentA.id,
                fileName: "existing.pdf",
                bytes,
            });
        w.behavior.customFileList = [
            "paper.mono.pdf",
            "paper.TB_dual.pdf",
            "paper.compare.pdf",
        ];
        w.helper.downloadTranslatedFile = async (name: string) => {
            if (mode === "no-proof" && name === "paper.compare.pdf")
                throw new Error("synthetic missing output");
            return new TextEncoder().encode(`%PDF-1.4\n% ${name}\n%%EOF\n`);
        };
        const original = w.zoteroGlobal.Attachments.importFromFile;
        let count = 0;
        w.zoteroGlobal.Attachments.importFromFile = async (args: any) => {
            if (++count === 3) throw new Error("synthetic import failure");
            return original(args);
        };
        const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
        assert.equal(p.executable, true, mode);
        const r = await w.call("pdf2zh_apply", {
            plan_id: p.plan_id,
            user_approved: true,
        });
        let saved: any;
        for (let i = 0; i < 1000; i++) {
            saved = JSON.parse(
                w.textFiles.get(FIXTURE_STORE_PATH) || '{"runs":[]}',
            ).runs.find((x: any) => x.runId === r.run_id);
            if (saved?.workActive === false && saved.state !== "running") break;
            await new Promise((resolve) => setTimeout(resolve, 10));
        }
        assert.equal(saved?.workActive, false, mode);
        if (mode !== "baseline")
            w.addAttachment({
                key: "MANUAL01",
                parentId: mode === "wrong-parent" ? w.parentB.id : w.parentA.id,
                fileName: "manual.pdf",
                bytes:
                    mode === "wrong-content"
                        ? new TextEncoder().encode("%PDF-1.4\n% wrong\n%%EOF\n")
                        : bytes,
            });
        if (mode === "duplicate")
            w.addAttachment({
                key: "MANUAL02",
                parentId: w.parentA.id,
                fileName: "other.pdf",
                bytes,
            });
        const results = await Promise.all(
            Array.from({ length: 4 }, () =>
                w.call("pdf2zh_status", { run_id: r.run_id }),
            ),
        );
        assert.ok(
            results.every((x: any) => x.state !== "succeeded"),
            mode,
        );
        assert.equal(w.serverSubmissions(), 1, mode);
    }
});

test("a matching manual attachment is not claimed while import is active", async () => {
    const w = createWorld();
    w.behavior.customFileList = [
        "paper.mono.pdf",
        "paper.TB_dual.pdf",
        "paper.compare.pdf",
    ];
    w.helper.downloadTranslatedFile = async (name: string) =>
        new TextEncoder().encode(`%PDF-1.4\n% ${name}\n%%EOF\n`);
    let release!: () => void, reached!: () => void;
    const gate = new Promise<void>((r) => {
            release = r;
        }),
        paused = new Promise<void>((r) => {
            reached = r;
        });
    const original = w.zoteroGlobal.Attachments.importFromFile;
    let count = 0;
    w.zoteroGlobal.Attachments.importFromFile = async (args: any) => {
        if (++count === 3) {
            reached();
            await gate;
        }
        return original(args);
    };
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await paused;
    w.addAttachment({
        key: "MANUAL01",
        parentId: w.parentA.id,
        fileName: "manual.pdf",
        bytes: new TextEncoder().encode(
            "%PDF-1.4\n% paper.compare.pdf\n%%EOF\n",
        ),
    });
    const during = await w.call("pdf2zh_status", { run_id: r.run_id });
    assert.notEqual(during.state, "succeeded");
    const saved = JSON.parse(
        w.textFiles.get(FIXTURE_STORE_PATH) || '{"runs":[]}',
    ).runs.find((x: any) => x.runId === r.run_id);
    assert.ok(
        !saved.importedOutputs.find(
            (x: any) => x.fileName === "paper.compare.pdf",
        )?.imported,
    );
    release();
    for (let i = 0; i < 150; i++) {
        const v = JSON.parse(
            w.textFiles.get(FIXTURE_STORE_PATH) || '{"runs":[]}',
        ).runs.find((x: any) => x.runId === r.run_id);
        if (v?.workActive === false) break;
        await new Promise((resolve) => setTimeout(resolve, 10));
    }
    const after = await w.call("pdf2zh_status", { run_id: r.run_id });
    assert.notEqual(after.state, "succeeded");
    assert.equal(w.serverSubmissions(), 1);
});

test("manual reattachment of the uniquely evidenced final output is verified", async () => {
    const w = createWorld();
    w.behavior.customFileList = [
        "paper.mono.pdf",
        "paper.TB_dual.pdf",
        "paper.compare.pdf",
    ];
    w.helper.downloadTranslatedFile = async (name: string) =>
        new TextEncoder().encode(`%PDF-1.4\n% ${name}\n%%EOF\n`);
    const original = w.zoteroGlobal.Attachments.importFromFile;
    let count = 0;
    w.zoteroGlobal.Attachments.importFromFile = async (args: any) => {
        if (++count === 3) throw new Error("synthetic last import failure");
        return original(args);
    };
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    let saved: any;
    for (let i = 0; i < 100; i++) {
        saved = JSON.parse(
            w.textFiles.get(FIXTURE_STORE_PATH) || '{"runs":[]}',
        ).runs.find((x: any) => x.runId === r.run_id);
        if (
            saved?.workActive === false &&
            saved.importedOutputs?.some(
                (x: any) =>
                    x.fileName === "paper.compare.pdf" &&
                    x.sha256 &&
                    !x.imported,
            )
        )
            break;
        await new Promise((resolve) => setTimeout(resolve, 10));
    }
    assert.equal(saved?.workActive, false);
    assert.ok(
        saved.importedOutputs.some(
            (x: any) =>
                x.fileName === "paper.compare.pdf" && x.sha256 && !x.imported,
        ),
    );
    w.addAttachment({
        key: "MANUAL01",
        parentId: w.parentA.id,
        fileName: "user-renamed.pdf",
        bytes: new TextEncoder().encode(
            "%PDF-1.4\n% paper.compare.pdf\n%%EOF\n",
        ),
    });
    const results = await Promise.all(
        Array.from({ length: 8 }, () =>
            w.call("pdf2zh_status", { run_id: r.run_id }),
        ),
    );
    assert.ok(
        results.every((x: any) => x.state === "succeeded"),
        JSON.stringify(results[0]),
    );
    assert.equal(w.serverSubmissions(), 1);
    assert.equal(w.parentA.getAttachments().length, 4);
    const restart = new w.Core({ ...w.deps, getProcessId: () => 1002 });
    restart.setRunningState(true, "synthetic-token");
    await restart.loadPersistedRuns();
    const rechecked = await restart.callTool("pdf2zh_status", {
        run_id: r.run_id,
    });
    assert.equal(rechecked.state, "succeeded");
});

test("a missing final output remains unverified after status and restart", async () => {
    const w = createWorld();
    w.behavior.customFileList = [
        "paper.mono.pdf",
        "paper.TB_dual.pdf",
        "paper.mono-cut.pdf",
        "paper.dual-cut.pdf",
        "paper.crop-compare.pdf",
        "paper.compare.pdf",
    ];
    w.helper.downloadTranslatedFile = async (name: string) =>
        new TextEncoder().encode(`%PDF-1.4\n% ${name}\n%%EOF\n`);
    const originalImport = w.zoteroGlobal.Attachments.importFromFile;
    let calls = 0;
    w.zoteroGlobal.Attachments.importFromFile = async (args: any) => {
        if (++calls >= 6) throw new Error("synthetic last import failure");
        return originalImport(args);
    };
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    const partial = await w.waitRun(r.run_id, [
        "generated_not_attached",
        "needs_verification",
    ]);
    assert.notEqual(partial.state, "succeeded");
    for (let i = 0; i < 30 && calls < 6; i++)
        await new Promise((resolve) => setTimeout(resolve, 10));
    assert.ok(calls >= 6);
    const repeated = await Promise.all(
        Array.from({ length: 8 }, () =>
            w.call("pdf2zh_status", { run_id: r.run_id }),
        ),
    );
    assert.ok(repeated.every((s: any) => s.state !== "succeeded"));
    const restarted = new w.Core({ ...w.deps, getProcessId: () => 1002 });
    restarted.setRunningState(true, "synthetic-token");
    await restarted.loadPersistedRuns();
    const after = await restarted.callTool("pdf2zh_status", {
        run_id: r.run_id,
    });
    assert.notEqual(after.state, "succeeded");
    assert.equal(w.serverSubmissions(), 1);
    assert.ok(w.parentA.getAttachments().length < 7);
});

test("late completion after bridge timeout records final elapsed time", async () => {
    const w = createWorld({ runTimeoutMs: 40 });
    let release!: () => void;
    let reached!: () => void;
    const paused = new Promise<void>((resolve) => {
        reached = resolve;
    });
    const gate = new Promise<void>((resolve) => {
        release = resolve;
    });
    const originalImport = w.zoteroGlobal.Attachments.importFromFile;
    w.zoteroGlobal.Attachments.importFromFile = async (args: any) => {
        reached();
        await gate;
        return originalImport(args);
    };
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await paused;
    w.advance(1000);
    const timed = await w.waitRun(r.run_id, ["needs_verification"]);
    assert.equal(timed.error.code, "run_timeout");
    w.advance(2500);
    release();
    const done = await w.waitRun(r.run_id, ["succeeded"]);
    assert.equal(done.timing.end_to_end_seconds, 3.5);
    const again = await w.call("pdf2zh_status", { run_id: r.run_id });
    assert.equal(again.timing.end_to_end_seconds, 3.5);
    assert.equal(w.serverSubmissions(), 1);
    const restarted = new w.Core({ ...w.deps, getProcessId: () => 1002 });
    restarted.setRunningState(true, "synthetic-token");
    await restarted.loadPersistedRuns();
    const after = await restarted.callTool("pdf2zh_status", {
        run_id: r.run_id,
    });
    assert.equal(after.timing.end_to_end_seconds, 3.5);
});

test("multi-output recovery completes without duplicate submission or import", async () => {
    const w = createWorld();
    w.behavior.customFileList = [
        "paper.mono.pdf",
        "paper.TB_dual.pdf",
        "paper.mono-cut.pdf",
        "paper.dual-cut.pdf",
        "paper.crop-compare.pdf",
        "paper.compare.pdf",
    ];
    w.helper.downloadTranslatedFile = async (name: string) =>
        new TextEncoder().encode(`%PDF-1.4\n% ${name}\n%%EOF\n`);
    const original = w.helper.waitForAcceptedTask.bind(w.helper);
    let polls = 0;
    w.helper.waitForAcceptedTask = async (...args: any[]) => {
        if (++polls === 1) throw new Error("synthetic disconnect");
        return original(...args);
    };
    const plan = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const run = await w.call("pdf2zh_apply", {
        plan_id: plan.plan_id,
        user_approved: true,
    });
    let pending: any;
    for (let i = 0; i < 100; i++) {
        pending = JSON.parse(
            w.textFiles.get(FIXTURE_STORE_PATH) || '{"runs":[]}',
        ).runs.find((x: any) => x.runId === run.run_id);
        if (
            pending?.state === "needs_verification" &&
            pending.workActive === false
        )
            break;
        await new Promise((resolve) => setTimeout(resolve, 10));
    }
    assert.equal(pending?.state, "needs_verification");
    const restarted = new w.Core({ ...w.deps, getProcessId: () => 1002 });
    restarted.setRunningState(true, "synthetic-token");
    await restarted.loadPersistedRuns();
    await restarted.callTool("pdf2zh_status", { run_id: run.run_id });
    const done = await waitCoreRun(restarted, run.run_id, ["succeeded"]);
    assert.equal(done.state, "succeeded");
    assert.equal(w.parentA.getAttachments().length, 7);
    assert.equal(w.serverSubmissions(), 1);
});

test("changed recovery output blocks remaining imports", async () => {
    const w = createWorld();
    w.behavior.customFileList = [
        "paper.mono.pdf",
        "paper.TB_dual.pdf",
        "paper.mono-cut.pdf",
    ];
    w.helper.downloadTranslatedFile = async (name: string) =>
        new TextEncoder().encode(`%PDF-1.4\n% ${name}\n%%EOF\n`);
    const originalPoll = w.helper.waitForAcceptedTask.bind(w.helper);
    let polls = 0;
    w.helper.waitForAcceptedTask = async (...args: any[]) => {
        if (++polls === 1) throw new Error("synthetic disconnect");
        return originalPoll(...args);
    };
    const originalImport = w.zoteroGlobal.Attachments.importFromFile;
    w.zoteroGlobal.Attachments.importFromFile = async (args: any) => {
        const child = await originalImport(args);
        if (w.imports.length === 1)
            w.files.set(
                child.filePath,
                new TextEncoder().encode("%PDF-1.4\n% tampered\n%%EOF\n"),
            );
        return child;
    };
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    let pending: any;
    for (let i = 0; i < 100; i++) {
        pending = JSON.parse(
            w.textFiles.get(FIXTURE_STORE_PATH) || '{"runs":[]}',
        ).runs.find((x: any) => x.runId === r.run_id);
        if (
            pending?.state === "needs_verification" &&
            pending.workActive === false
        )
            break;
        await new Promise((resolve) => setTimeout(resolve, 10));
    }
    assert.equal(pending?.state, "needs_verification");
    const restarted = new w.Core({ ...w.deps, getProcessId: () => 1002 });
    restarted.setRunningState(true, "synthetic-token");
    await restarted.loadPersistedRuns();
    await restarted.callTool("pdf2zh_status", { run_id: r.run_id });
    for (let i = 0; i < 100 && w.imports.length < 1; i++)
        await new Promise((resolve) => setTimeout(resolve, 10));
    await new Promise((resolve) => setTimeout(resolve, 120));
    const status = await restarted.callTool("pdf2zh_status", {
        run_id: r.run_id,
    });
    assert.notEqual(status.state, "succeeded");
    assert.equal(w.parentA.getAttachments().length, 2);
    assert.equal(w.serverSubmissions(), 1);
});

test("accepted task recovers after reload with one submission and one attachment", async () => {
    const w = createWorld();
    const original = w.helper.waitForAcceptedTask.bind(w.helper);
    let polls = 0;
    w.helper.waitForAcceptedTask = async (...args: any[]) => {
        if (++polls === 1) throw new Error("synthetic poll disconnect");
        return original(...args);
    };
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    let saved: any;
    for (let i = 0; i < 100; i++) {
        saved = JSON.parse(
            w.textFiles.get(FIXTURE_STORE_PATH) || '{"runs":[]}',
        ).runs.find((x: any) => x.runId === r.run_id);
        if (saved?.state === "needs_verification" && saved.workActive === false)
            break;
        await new Promise((resolve) => setTimeout(resolve, 10));
    }
    assert.equal(saved?.state, "needs_verification");
    assert.equal(saved?.serverTaskId, "task-1");
    assert.match(saved?.approvedConfigHash, /^[a-f0-9]{64}$/);
    const restarted = new w.Core({ ...w.deps, getProcessId: () => 1002 });
    restarted.setRunningState(true, "synthetic-token");
    await restarted.loadPersistedRuns();
    await Promise.all(
        Array.from({ length: 8 }, () =>
            restarted.callTool("pdf2zh_status", { run_id: r.run_id }),
        ),
    );
    const done = await waitCoreRun(restarted, r.run_id, ["succeeded"]);
    assert.equal(done.source.parent_key, "PARENTA1");
    assert.equal(w.serverSubmissions(), 1);
    assert.equal(w.parentA.getAttachments().length, 2);
    await Promise.all(
        Array.from({ length: 8 }, () =>
            restarted.callTool("pdf2zh_status", { run_id: r.run_id }),
        ),
    );
    assert.equal(w.serverSubmissions(), 1);
    assert.equal(w.parentA.getAttachments().length, 2);
});

test("actual Zotero adapter forwards resume and accepted-task callbacks", async () => {
    const w = createWorld();
    let actual: any;
    w.helper.runSharedTasks = async (_tasks: any, options: any) => {
        actual = options;
        return {
            total: 1,
            succeeded: 1,
            failed: 0,
            cancelled: 0,
            errors: [],
            serverUrls: [],
        };
    };
    const helper = w.createZoteroDeps().helper;
    const beforeResume = () => {};
    const onTaskAccepted = () => {};
    const onTaskConfirmedFailure = () => {};
    await helper.runSharedTasks([], {
        resumeTaskId: "task-1",
        beforeResume,
        onTaskAccepted,
        onTaskConfirmedFailure,
    });
    assert.equal(actual.resumeTaskId, "task-1");
    assert.equal(actual.beforeResume, beforeResume);
    assert.equal(actual.onTaskAccepted, onTaskAccepted);
    assert.equal(actual.onTaskConfirmedFailure, onTaskConfirmedFailure);
});

test("an active timed-out worker is not duplicated by another core in the same process", async () => {
    const w = createWorld({ runTimeoutMs: 40 });
    w.behavior.hang = true;
    let waits = 0;
    const original = w.helper.waitForAcceptedTask.bind(w.helper);
    w.helper.waitForAcceptedTask = (...args: any[]) => {
        waits++;
        return original(...args);
    };
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await w.waitRun(r.run_id, ["needs_verification"]);
    const reloaded = new w.Core({ ...w.deps });
    reloaded.setRunningState(true, "synthetic-token");
    await reloaded.loadPersistedRuns();
    await reloaded.callTool("pdf2zh_status", { run_id: r.run_id });
    await new Promise((resolve) => setTimeout(resolve, 60));
    assert.equal(waits, 1);
    assert.equal(w.serverSubmissions(), 1);
    assert.equal(w.parentA.getAttachments().length, 1);
});

test("recovery fails closed on config, source, task identity or existing-output uncertainty", async () => {
    for (const drift of ["config", "source", "task", "sibling"]) {
        const w = createWorld();
        let polls = 0;
        w.helper.waitForAcceptedTask = async () => {
            polls++;
            throw new Error("synthetic poll disconnect");
        };
        const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
        const r = await w.call("pdf2zh_apply", {
            plan_id: p.plan_id,
            user_approved: true,
        });
        let store: any;
        for (let i = 0; i < 100; i++) {
            store = JSON.parse(
                w.textFiles.get(FIXTURE_STORE_PATH) || '{"runs":[]}',
            );
            if (
                store.runs[0]?.state === "needs_verification" &&
                store.runs[0]?.workActive === false
            )
                break;
            await new Promise((resolve) => setTimeout(resolve, 10));
        }
        assert.equal(store.runs[0]?.state, "needs_verification", drift);
        if (drift === "config") w.prefs.new_serverip = "http://127.0.0.1:18892";
        if (drift === "source")
            w.files.set(w.sourceA.filePath, new Uint8Array([1, 2, 3]));
        if (drift === "task") {
            store.runs[0].serverTaskId = null;
            w.textFiles.set(FIXTURE_STORE_PATH, JSON.stringify(store));
        }
        if (drift === "sibling")
            w.addAttachment({
                key: "UNPROVEN",
                parentId: w.parentA.id,
                fileName: "other.dual.pdf",
                bytes: DUAL_PDF,
            });
        const reloaded = new w.Core({ ...w.deps, getProcessId: () => 1002 });
        reloaded.setRunningState(true, "synthetic-token");
        await reloaded.loadPersistedRuns();
        const status = await reloaded.callTool("pdf2zh_status", {
            run_id: r.run_id,
        });
        await new Promise((resolve) => setTimeout(resolve, 40));
        assert.equal(status.state, "needs_verification", drift);
        assert.equal(polls, 1, drift);
        assert.equal(w.serverSubmissions(), 1, drift);
    }
});

test("a dropped resume argument cannot cause a second submission", async () => {
    const w = createWorld();
    let polls = 0;
    const originalWait = w.helper.waitForAcceptedTask.bind(w.helper);
    w.helper.waitForAcceptedTask = async (...args: any[]) => {
        if (++polls === 1) throw new Error("synthetic poll disconnect");
        return originalWait(...args);
    };
    const originalRun = w.helper.runSharedTasks.bind(w.helper);
    w.helper.runSharedTasks = (tasks: any, options: any) => {
        if (options.resumeTaskId) {
            const missingResume = { ...options };
            delete missingResume.resumeTaskId;
            return originalRun(tasks, missingResume);
        }
        return originalRun(tasks, options);
    };
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    for (let i = 0; i < 100; i++) {
        const stored = JSON.parse(
            w.textFiles.get(FIXTURE_STORE_PATH) || '{"runs":[]}',
        );
        if (
            stored.runs[0]?.state === "needs_verification" &&
            stored.runs[0]?.workActive === false
        )
            break;
        await new Promise((resolve) => setTimeout(resolve, 10));
    }
    await w.call("pdf2zh_status", { run_id: r.run_id });
    await new Promise((resolve) => setTimeout(resolve, 80));
    assert.equal(w.serverSubmissions(), 1);
    assert.equal(w.parentA.getAttachments().length, 1);
});

test("failed recovery claim preserves the pending run and can retry safely", async () => {
    const w = createWorld();
    const originalWait = w.helper.waitForAcceptedTask.bind(w.helper);
    let waits = 0;
    w.helper.waitForAcceptedTask = async (...args: any[]) => {
        if (++waits === 1) throw new Error("synthetic poll disconnect");
        return originalWait(...args);
    };
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    for (let i = 0; i < 100; i++) {
        const saved = JSON.parse(
            w.textFiles.get(FIXTURE_STORE_PATH) || '{"runs":[]}',
        );
        if (
            saved.runs[0]?.state === "needs_verification" &&
            saved.runs[0]?.workActive === false
        )
            break;
        await new Promise((resolve) => setTimeout(resolve, 10));
    }
    const originalWrite = w.deps.writeTextFile;
    let fail = true;
    const reloaded = new w.Core({
        ...w.deps,
        getProcessId: () => 1002,
        writeTextFile: async (path: string, text: string) => {
            if (
                fail &&
                path === FIXTURE_STORE_PATH &&
                text.includes('"resuming"')
            ) {
                fail = false;
                throw new Error("synthetic claim write failure");
            }
            return originalWrite(path, text);
        },
    });
    reloaded.setRunningState(true, "synthetic-token");
    await reloaded.loadPersistedRuns();
    const pending = await reloaded.callTool("pdf2zh_status", {
        run_id: r.run_id,
    });
    assert.equal(pending.state, "needs_verification");
    assert.equal(w.serverSubmissions(), 1);
    const done = await waitCoreRun(reloaded, r.run_id, ["succeeded"]);
    assert.equal(done.state, "succeeded");
    assert.equal(w.serverSubmissions(), 1);
    assert.equal(w.parentA.getAttachments().length, 2);
});

test("bridge HTTP serialization enforces numeric token paths and masks extra values", async () => {
    const w = createWorld();
    const { core, statusRaw } = await fixtureLoadCore(w);
    core.status = async () => ({
        usage: {
            input_tokens: 0,
            output_tokens: "synthetic_secret_value",
            total_tokens: Number.MAX_SAFE_INTEGER + 1,
            main_translator: {
                input_tokens: 3,
                extra: "synthetic_secret_extra",
            },
        },
        error: { input_tokens: "synthetic_secret_error" },
    });
    const { raw, result } = await statusRaw("run-fixture");
    assert.ok(!raw.includes("synthetic_secret"));
    assert.equal(result.usage.input_tokens, 0);
    assert.equal(result.usage.output_tokens, null);
    assert.equal(result.usage.total_tokens, null);
    assert.equal(result.usage.main_translator.input_tokens, 3);
    assert.equal(result.error.input_tokens, "[REDACTED]");
});

test("persisted run and reload do not retain malformed token values or invented zero", async () => {
    const { w, base } = await fixtureSeedWorld();
    const { core } = await fixtureLoadCore(w);
    const run = core.runs.get(base.runId);
    assert.ok(run);
    run.translationStats = {
        usage: {
            input_tokens: "synthetic_secret_persisted",
            cached_input_tokens: 0,
            output_tokens: Number.MAX_SAFE_INTEGER + 1,
            total_tokens: 3,
            main_translator: {
                input_tokens: { value: "synthetic_secret_nested" },
            },
            extra: "synthetic_secret_extra",
        },
        timing: {},
        cost: {},
        available: true,
    };
    await core.persistRuns(run);
    const raw = String(w.textFiles.get(FIXTURE_STORE_PATH));
    assert.ok(!raw.includes("synthetic_secret"));
    const stored = JSON.parse(raw).runs.find(
        (x: any) => x.runId === base.runId,
    );
    assert.equal(stored.translationStats.usage.input_tokens, null);
    assert.equal(stored.translationStats.usage.cached_input_tokens, 0);
    assert.equal(stored.translationStats.usage.output_tokens, null);
    assert.equal(stored.translationStats.usage.total_tokens, 3);
    const reloaded = await fixtureLoadCore(w);
    const after = await reloaded.core.callTool("pdf2zh_status", {
        run_id: base.runId,
    });
    assert.equal(after.usage.input_tokens, null);
    assert.equal(after.usage.cached_input_tokens, 0);
    assert.equal(after.usage.output_tokens, null);
});

test("isolated evidence reconciliation preserves ambiguity and never clears submission risk", () => {
    const w = createWorld();
    const local: any = {
        mayHaveSubmitted: false,
        outputSha256: "a".repeat(64),
        importedAttachmentKeys: ["ITEM0001"],
        importedOutputs: [],
        candidateAttachmentKeys: ["ITEM0001"],
        state: "failed",
        errorCode: "preflight_or_validation_failed",
    };
    const incoming = {
        mayHaveSubmitted: true,
        outputSha256: "b".repeat(64),
        importedAttachmentKeys: ["ITEM0001", "ITEM0002"],
        importedOutputs: [],
        candidateAttachmentKeys: ["ITEM0002"],
        serverConfirmedBilingual: true,
    };
    w.mergeRunEvidence(local, incoming, () => "synthetic uncertainty");
    assert.equal(local.mayHaveSubmitted, true);
    assert.equal(local.outputSha256, "a".repeat(64));
    assert.equal(local.outputAmbiguous, true);
    assert.deepEqual(Array.from(local.importedAttachmentKeys), [
        "ITEM0001",
        "ITEM0002",
    ]);
    assert.equal(local.state, "needs_verification");
    assert.equal(local.errorCode, "submission_uncertain");
});

test("isolated output evidence recognizes exact dual suffix without confusing compare in the stem", () => {
    const w = createWorld();
    const outputs = w.evidenceHelpers.responseBilingualOutputs({
        fileList: [
            "compare-study.zh-CN.dual.pdf",
            "study-mono.pdf",
            "study-compare.pdf",
        ],
    });
    assert.deepEqual(Array.from(outputs), ["compare-study.zh-CN.dual.pdf"]);
});

test("legacy recovery input A fullwidth-colon POSIX path never enters status, store or reload", async () => {
    const { w, base } = await fixtureSeedWorld();
    const rec = cloneFixtureRecord(base, "run-fixture-input-a", {
        state: "failed",
        errorCode: "preflight_or_validation_failed",
        errorMessage: "raw preflight failure with /home/synthetic/paper.pdf",
        recovery: FIXTURE_INPUT_A,
        mayHaveSubmitted: false,
    });
    w.textFiles.set(
        FIXTURE_STORE_PATH,
        JSON.stringify({ version: 1, runs: [rec] }),
    );
    const beforeStore = w.textFiles.get(FIXTURE_STORE_PATH)!;
    assert.ok(
        beforeStore.includes("/home/synthetic/paper.pdf"),
        "precondition: poisoned legacy store seeded",
    );

    const { core, logs, statusRaw } = await fixtureLoadCore(w);
    const s1 = await statusRaw(rec.runId);
    assert.equal(s1.result.error.recovery, FIXTURE_EXPECT.preflight);
    assert.equal(s1.result.error.code, "preflight_or_validation_failed");
    assert.equal(s1.result.error.message.includes("/home"), false);
    assert.equal(s1.result.state, "failed");
    assert.equal(s1.result.source.item_key, "SRCA0001");
    const storeAfterLoad = w.textFiles.get(FIXTURE_STORE_PATH)!;
    assertNoPrivateFragments(
        "status+store+logs after load",
        [s1.raw, storeAfterLoad, logs.join("\n")].join("\n"),
    );

    // Subsequent normal persistence write on another source must keep legacy record clean.
    w.behavior.preflightError = null;
    const p = await core.callTool("pdf2zh_plan", { item_key: "SRCB0001" });
    const ap: any = await core.callTool("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    await waitCoreRun(core, ap.run_id, ["succeeded"]);
    const storeAfterWrite = w.textFiles.get(FIXTURE_STORE_PATH)!;
    assertNoPrivateFragments(
        "store after normal persist write",
        storeAfterWrite,
    );

    const reloaded = await fixtureLoadCore(w);
    const s2 = await reloaded.statusRaw(rec.runId);
    assert.equal(s2.result.error.recovery, FIXTURE_EXPECT.preflight);
    assertNoPrivateFragments("status after second reload", s2.raw);
});

test("legacy recovery input B quoted file URI never enters status, store or reload", async () => {
    const { w, base } = await fixtureSeedWorld();
    const rec = cloneFixtureRecord(base, "run-fixture-input-b", {
        state: "needs_verification",
        errorCode: "translation_failed",
        errorMessage: "raw server failure",
        recovery: FIXTURE_INPUT_B,
        mayHaveSubmitted: true,
    });
    w.textFiles.set(
        FIXTURE_STORE_PATH,
        JSON.stringify({ version: 1, runs: [rec] }),
    );
    assert.ok(
        w.textFiles.get(FIXTURE_STORE_PATH)!.includes("Synthetic/paper.pdf"),
        "precondition: input B seeded",
    );

    const { core, logs, statusRaw } = await fixtureLoadCore(w);
    const s1 = await statusRaw(rec.runId);
    assert.equal(s1.result.error.recovery, FIXTURE_EXPECT.translation);
    assert.equal(s1.result.state, "needs_verification");
    assert.equal(s1.result.error.code, "translation_failed");
    assert.equal(s1.result.run_id, rec.runId);
    assert.equal(s1.result.source.item_key, "SRCA0001");
    assertNoPrivateFragments(
        "status+store+logs input B",
        [s1.raw, w.textFiles.get(FIXTURE_STORE_PATH)!, logs.join("\n")].join(
            "\n",
        ),
    );

    // Duplicate-submission protection and recovery judgment remain intact.
    const plan: any = await core.callTool("pdf2zh_plan", {
        item_key: "SRCA0001",
    });
    assert.equal(plan.executable, false);
    assert.equal(w.postBodies.length, 0);
});

test("legacy recovery ignores Windows, spaced, CJK, mixed paths and non-path random markers", async () => {
    const { w, base } = await fixtureSeedWorld();
    const marker = `R3NOMARK${Math.random().toString(36).slice(2)}${Date.now().toString(36)}`;
    const cases: Array<{ text: string; extra: string[] }> = [
        {
            text: String.raw`请检查 C:\Users\Jane Doe\秘密 目录\稿件.pdf 后重试`,
            extra: ["Jane", "Doe", "秘密", "稿件"],
        },
        {
            text: String.raw`处理 D:\论文\终稿 版本\output.pdf 失败`,
            extra: ["论文", "终稿", "output.pdf"],
        },
        {
            text: String.raw`fallback /mnt/data/O'Brien 论文/稿件.pdf and D:\backup\secret.pdf`,
            extra: [
                "mnt/data",
                "backup",
                "secret.pdf",
                "O'Brien",
                "Brien",
                "稿件",
            ],
        },
        {
            text: `untrusted note ${marker} has no path syntax at all`,
            extra: [marker],
        },
    ];
    const runs = cases.map((c, i) =>
        cloneFixtureRecord(base, `run-fixture-variant-${i}`, {
            state: "failed",
            errorCode: "verification_failed",
            recovery: c.text,
            startedAt: base.startedAt + i * 10,
        }),
    );
    w.textFiles.set(FIXTURE_STORE_PATH, JSON.stringify({ version: 1, runs }));
    const { core, logs, statusRaw } = await fixtureLoadCore(w);
    const outputs: string[] = [];
    for (const rec of runs) {
        const s = await statusRaw(rec.runId);
        assert.equal(s.result.error.recovery, FIXTURE_EXPECT.verification);
        outputs.push(s.raw);
    }
    const combined = [
        outputs.join("\n"),
        w.textFiles.get(FIXTURE_STORE_PATH)!,
        logs.join("\n"),
    ].join("\n");
    assertNoPrivateFragments(
        "variant outputs",
        combined,
        cases.flatMap((c) => c.extra),
    );
});

test("legacy recovery falls back for unknown/missing codes and non-string values and stays null for non-error runs", async () => {
    const { w, base } = await fixtureSeedWorld();
    const marker = `FALLBACKMARK${Math.random().toString(36).slice(2)}`;
    const records = [
        cloneFixtureRecord(base, "run-fixture-unknown-code", {
            state: "failed",
            errorCode: "future_unknown_code_9",
            recovery: `${FIXTURE_INPUT_B} ${marker}`,
            startedAt: base.startedAt + 1,
        }),
        cloneFixtureRecord(base, "run-fixture-unsafe-code", {
            state: "failed",
            errorCode: String.raw`E:\unsafe\code`,
            recovery: FIXTURE_INPUT_A,
            startedAt: base.startedAt + 2,
        }),
        cloneFixtureRecord(base, "run-fixture-missing-code", {
            state: "failed",
            errorCode: null,
            errorMessage: "",
            recovery: FIXTURE_INPUT_A,
            startedAt: base.startedAt + 3,
        }),
        cloneFixtureRecord(base, "run-fixture-nonstring-recovery", {
            state: "failed",
            errorCode: "run_timeout",
            recovery: { path: "/home/synthetic/paper.pdf", marker },
            startedAt: base.startedAt + 4,
        }),
    ];
    w.textFiles.set(
        FIXTURE_STORE_PATH,
        JSON.stringify({ version: 1, runs: records }),
    );
    const { statusRaw } = await fixtureLoadCore(w);

    const sUnknown = (await statusRaw("run-fixture-unknown-code")).result;
    assert.equal(sUnknown.error.code, "future_unknown_code_9");
    assert.equal(sUnknown.error.recovery, FIXTURE_EXPECT.fallback);

    const sUnsafe = (await statusRaw("run-fixture-unsafe-code")).result;
    assert.equal(sUnsafe.error.code, "unknown_run_error");
    assert.equal(sUnsafe.error.recovery, FIXTURE_EXPECT.fallback);

    const sMissing = (await statusRaw("run-fixture-missing-code")).result;
    assert.equal(sMissing.error.code, "unknown_run_error");
    assert.equal(sMissing.error.recovery, FIXTURE_EXPECT.fallback);
    assert.ok(sMissing.error.message);

    const sObj = (await statusRaw("run-fixture-nonstring-recovery")).result;
    assert.equal(sObj.error.code, "run_timeout");
    assert.equal(sObj.error.recovery, FIXTURE_EXPECT.timeout);

    // Stored running record still reconciles to interrupted_by_reload on reload with fixed catalog recovery.
    const running = cloneFixtureRecord(base, "run-fixture-running-null", {
        state: "running",
        phase: "submitting",
        errorCode: null,
        errorMessage: null,
        recovery: FIXTURE_INPUT_B,
        instanceId: "other-instance-keep",
        startedAt: 1700000000000,
        finishedAt: null,
    });
    w.textFiles.set(
        FIXTURE_STORE_PATH,
        JSON.stringify({ version: 1, runs: [...records, running] }),
    );
    const fresh = await fixtureLoadCore(w);
    const sRun = (await fresh.statusRaw(running.runId)).result;
    assert.equal(sRun.state, "needs_verification");
    assert.equal(sRun.error.code, "interrupted_by_reload");
    assert.equal(
        sRun.error.recovery,
        "查询本 run 并核对已有产物；无法证明归属时人工检查，切勿重复提交。",
    );
    const storedRunning = JSON.parse(
        w.textFiles.get(FIXTURE_STORE_PATH)!,
    ).runs.find((r: any) => r.runId === running.runId);
    assert.equal(
        storedRunning.recovery,
        "查询本 run 并核对已有产物；无法证明归属时人工检查，切勿重复提交。",
    );
    assertNoPrivateFragments(
        "fallback batch store",
        w.textFiles.get(FIXTURE_STORE_PATH)!,
        [marker],
    );

    // Normal success run keeps error/recovery null semantics.
    const clean = createWorld();
    const p = await clean.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const ap: any = await clean.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    const ok = await clean.waitRun(ap.run_id, ["succeeded"]);
    assert.equal(ok.error, null);
});

test("all known run error codes return catalog recovery and normal metadata survives", async () => {
    const { w, base } = await fixtureSeedWorld();
    const expected: Record<string, string> = {
        preflight_or_validation_failed: FIXTURE_EXPECT.preflight,
        translation_failed: FIXTURE_EXPECT.translation,
        import_or_partial_failure:
            "译文已生成或部分导入，不要直接重新翻译。请先在父条目附件和 PDF2zh Server 的 translated 目录中查找已有输出并手动挂回缺失文件，然后重新调用 pdf2zh_status 复核。",
        run_timeout: FIXTURE_EXPECT.timeout,
        run_timeout_unconfirmed:
            "请人工核对父条目与 Server 任务状态，不要直接重发",
        run_interrupted_or_error:
            "无法确认请求是否已完整结束；请先查询父条目附件和 Server 任务列表，避免重复计费。插件重载后本 run 状态会被保留并回读核对。",
        interrupted_by_reload:
            "查询本 run 并核对已有产物；无法证明归属时人工检查，切勿重复提交。",
        submission_uncertain:
            "记录提示可能已提交但结果未确认；请核对父条目附件与 Server 任务，切勿直接重发",
        unexpected_runner_error:
            "执行器出现异常，请先回读父条目确认是否已有双语附件，不要盲目重发",
        verification_failed: FIXTURE_EXPECT.verification,
        post_success_check_failed: "人工检查目标父条目下的附件键与文件路径",
        existing_reuse_failed:
            "人工检查父条目下该附件文件是否完整；需要翻译时重新 plan",
    };
    const codes = Object.keys(expected);
    const records = codes.map((code, i) =>
        cloneFixtureRecord(base, `run-fixture-known-${i}`, {
            state:
                code === "preflight_or_validation_failed" ||
                code === "translation_failed" ||
                code === "existing_reuse_failed"
                    ? "failed"
                    : "needs_verification",
            errorCode: code,
            recovery: `${FIXTURE_INPUT_A} | ${FIXTURE_INPUT_B}`,
            startedAt: base.startedAt + i * 10,
        }),
    );
    w.textFiles.set(
        FIXTURE_STORE_PATH,
        JSON.stringify({ version: 1, runs: records }),
    );
    const { core, statusRaw } = await fixtureLoadCore(w);
    for (let i = 0; i < codes.length; i++) {
        const s = await statusRaw(records[i].runId);
        assert.equal(s.result.error.code, codes[i]);
        assert.equal(
            s.result.error.recovery,
            expected[codes[i]],
            `code ${codes[i]}`,
        );
        assert.ok(s.result.error.message);
        assertNoPrivateFragments(`known code ${codes[i]}`, s.raw);
    }
    const plan: any = await core.callTool("pdf2zh_plan", {
        item_key: "SRCA0001",
    });
    assert.equal(plan.source.parent_title, "Paper A Title");
    assert.equal(plan.source.file_name, "source-a.pdf");
    assert.equal(plan.source.item_key, "SRCA0001");
    assert.equal(plan.source.parent_key, "PARENTA1");
    assert.equal(core.getInstanceId().startsWith("inst-"), true);
});

test("health input A fullwidth-colon POSIX message never leaks and preserves structured health", async () => {
    const w = createWorld();
    w.deps.discoverServerHealth = async (url: string) => ({
        serverUrl: url,
        version: "4.3.5-test",
        engines: ["pdf2zh_next"],
        message: FIXTURE_INPUT_A,
    });
    const r = await w.rpc("pdf2zh_health", {});
    assert.equal(r.status, 200);
    assert.equal(r.json.ok, true);
    const s = r.json.result.server;
    assert.equal(s.configured, true);
    assert.equal(s.reachable, true);
    assert.equal(s.version, "4.3.5-test");
    assert.deepEqual(s.engines, ["pdf2zh_next"]);
    assert.equal(s.is_loopback, true);
    assert.equal(s.message, FIXTURE_EXPECT.healthOk);
    assertNoPrivateFragments("health input A raw", r.raw);
});

test("health input B quoted file URI message never leaks and preserves structured health", async () => {
    const w = createWorld();
    w.deps.discoverServerHealth = async (url: string) => ({
        serverUrl: url,
        version: "4.3.5-test",
        engines: ["pdf2zh_next"],
        message: FIXTURE_INPUT_B,
    });
    const r = await w.rpc("pdf2zh_health", {});
    assert.equal(r.status, 200);
    assert.equal(r.json.ok, true);
    const s = r.json.result.server;
    assert.equal(s.configured, true);
    assert.equal(s.reachable, true);
    assert.equal(s.version, "4.3.5-test");
    assert.deepEqual(s.engines, ["pdf2zh_next"]);
    assert.equal(s.is_loopback, true);
    assert.equal(s.message, FIXTURE_EXPECT.healthOk);
    assertNoPrivateFragments("health input B raw", r.raw);
});

test("health ignores random non-path markers and non-string messages", async () => {
    const w = createWorld();
    const marker = `HEALTHMARK${Math.random().toString(36).slice(2)}${Date.now().toString(36)}`;
    w.deps.discoverServerHealth = async (url: string) => ({
        serverUrl: url,
        version: "4.3.5",
        engines: ["pdf2zh_next"],
        message: `server banner ${marker} without path syntax`,
    });
    const h1: any = await w.call("pdf2zh_health", {});
    assert.equal(h1.server.message, FIXTURE_EXPECT.healthOk);
    assert.ok(!JSON.stringify(h1).includes(marker));
    for (const odd of [{ text: marker }, 12345, true, ["pdf2zh"]]) {
        w.deps.discoverServerHealth = async (url: string) => ({
            serverUrl: url,
            version: "4.3.5",
            message: odd,
        });
        const h: any = await w.call("pdf2zh_health", {});
        assert.equal(h.server.message, FIXTURE_EXPECT.healthOk);
        assert.ok(!JSON.stringify(h).includes(marker));
    }
});

test(
    "health distinguishes reachable, failure, timeout and unconfigured without misreporting health",
    { timeout: 20000 },
    async () => {
        const w = createWorld();
        const okH: any = await w.call("pdf2zh_health", {});
        assert.equal(okH.ok, true);
        assert.equal(okH.server.configured, true);
        assert.equal(okH.server.reachable, true);
        assert.equal(okH.server.message, FIXTURE_EXPECT.healthOk);

        const marker = `PROBEERR${Math.random().toString(36).slice(2)}`;
        w.deps.discoverServerHealth = async () => {
            throw new Error(
                `connect failed ${FIXTURE_INPUT_A} ${FIXTURE_INPUT_B} ${marker}`,
            );
        };
        const failRaw = await w.rpc("pdf2zh_health", {});
        assert.equal(failRaw.json.result.ok, false);
        assert.equal(failRaw.json.result.server.configured, true);
        assert.equal(failRaw.json.result.server.reachable, false);
        assert.equal(
            failRaw.json.result.server.message,
            FIXTURE_EXPECT.healthFail,
        );
        assert.ok(failRaw.json.result.server.error);
        assertNoPrivateFragments("health probe rejection", failRaw.raw, [
            marker,
        ]);

        w.deps.discoverServerHealth = () => new Promise(() => {});
        const timeoutH: any = await w.call("pdf2zh_health", {});
        assert.equal(timeoutH.ok, false);
        assert.equal(timeoutH.server.configured, true);
        assert.equal(timeoutH.server.reachable, false);
        assert.equal(timeoutH.server.message, FIXTURE_EXPECT.healthFail);

        const wUnconfigured = createWorld();
        wUnconfigured.helper.getValidatedServerConfig = () => ({
            serverUrl: "",
            engine: "pdf2zh_next",
            next_service: "siliconflowfree",
            dual: "true",
        });
        const unconf: any = await wUnconfigured.call("pdf2zh_health", {});
        assert.equal(unconf.ok, false);
        assert.equal(unconf.server.configured, false);
        assert.equal(unconf.server.reachable, false);
        assert.equal(typeof unconf.server.message, "string");
        assert.notEqual(unconf.server.message, FIXTURE_EXPECT.healthOk);
    },
);

test("stdio MCP text and structuredContent from real Core bridge never leak recovery or health inputs", async () => {
    const { w, base } = await fixtureSeedWorld();
    const rA = cloneFixtureRecord(base, "run-fixture-stdio-a", {
        state: "failed",
        errorCode: "preflight_or_validation_failed",
        recovery: FIXTURE_INPUT_A,
        startedAt: base.startedAt + 1,
    });
    const rB = cloneFixtureRecord(base, "run-fixture-stdio-b", {
        state: "needs_verification",
        errorCode: "translation_failed",
        recovery: FIXTURE_INPUT_B,
        startedAt: base.startedAt + 2,
    });
    w.textFiles.set(
        FIXTURE_STORE_PATH,
        JSON.stringify({ version: 1, runs: [rA, rB] }),
    );
    const { core } = await fixtureLoadCore(w, {
        discoverServerHealth: async (url: string) => ({
            serverUrl: url,
            version: "4.3.5",
            engines: ["pdf2zh_next"],
            message: FIXTURE_INPUT_B,
        }),
    });

    const server = createServer((req, res) => {
        let raw = "";
        req.setEncoding("utf8");
        req.on("data", (c) => {
            raw += c;
        });
        req.on("end", () => {
            void (async () => {
                try {
                    const [status, , body] = await core.handleHttpRequest({
                        method: req.method || "POST",
                        headers: req.headers as Record<string, string>,
                        data: JSON.parse(raw || "{}"),
                    });
                    res.writeHead(status, {
                        "Content-Type": "application/json",
                    });
                    res.end(body);
                } catch {
                    res.writeHead(500, { "Content-Type": "application/json" });
                    res.end(JSON.stringify({ ok: false }));
                }
            })();
        });
    });
    const port = await new Promise<number>((resolve) => {
        server.listen(0, "127.0.0.1", () => {
            const addr = server.address();
            resolve(typeof addr === "object" && addr ? addr.port : 0);
        });
    });
    const tempDir = mkdtempSync(join(tmpdir(), "pdf2zh-mcp-test-"));
    const discPath = join(tempDir, "bridge.json");
    writeFileSync(
        discPath,
        JSON.stringify({
            service: "pdf2zh-mcp",
            schema_version: 1,
            instance_id: core.getInstanceId(),
            endpoint: `http://127.0.0.1:${port}/pdf2zh-mcp/v1`,
            token: "bridge-test-token-1234567890",
        }),
        "utf8",
    );
    const prevDisc = process.env.PDF2ZH_MCP_DISCOVERY_FILE;
    process.env.PDF2ZH_MCP_DISCOVERY_FILE = discPath;
    try {
        const call = async (name: string, args: unknown) => {
            const rpc: any = await handleRpcMessage({
                jsonrpc: "2.0",
                id: Math.floor(Math.random() * 100000) + 1,
                method: "tools/call",
                params: { name, arguments: args },
            });
            assert.ok(rpc.result, JSON.stringify(rpc));
            assert.equal(
                rpc.result.isError,
                false,
                rpc.result.content?.[0]?.text,
            );
            return rpc.result;
        };
        const stA = await call("pdf2zh_status", { run_id: rA.runId });
        const stB = await call("pdf2zh_status", { run_id: rB.runId });
        const hl = await call("pdf2zh_health", {});
        assert.equal(
            stA.structuredContent.error.recovery,
            FIXTURE_EXPECT.preflight,
        );
        assert.equal(
            stB.structuredContent.error.recovery,
            FIXTURE_EXPECT.translation,
        );
        assert.equal(
            hl.structuredContent.server.message,
            FIXTURE_EXPECT.healthOk,
        );
        assert.equal(hl.structuredContent.server.reachable, true);
        const combined = [
            stA.content[0].text,
            JSON.stringify(stA.structuredContent),
            stB.content[0].text,
            JSON.stringify(stB.structuredContent),
            hl.content[0].text,
            JSON.stringify(hl.structuredContent),
        ].join("\n");
        assertNoPrivateFragments(
            "stdio MCP text + structuredContent",
            combined,
        );
    } finally {
        if (prevDisc === undefined)
            delete process.env.PDF2ZH_MCP_DISCOVERY_FILE;
        else process.env.PDF2ZH_MCP_DISCOVERY_FILE = prevDisc;
        await new Promise<void>((resolve) => server.close(() => resolve()));
        rmSync(tempDir, { recursive: true, force: true });
    }
});

// ---------------------------------------------------------------------------
// Recovery regressions: SyntheticImaging renamed-bilingual evidence chain, reuse
// accounting, historical recovery and token/timing/cost statistics.
// ---------------------------------------------------------------------------

const FIXTURE_STATS = {
    usage: {
        model: "synthetic-model",
        input_tokens: 1200,
        cached_input_tokens: 0,
        output_tokens: 300,
        total_tokens: 1500,
        source: "engine_log",
        reason: null,
    },
    timing: {
        server_seconds: 4.5,
        end_to_end_seconds: 4.5,
        engine_seconds: 36.82,
        reason: null,
    },
    cost: {
        estimated_usd: 0.003,
        pricing_source: "pdf2zh_builtin_pricing",
        pricing_version: "fixture-v1",
        is_estimate: true,
        reason: null,
    },
    available: true,
};

function installZoteroAutoRename(w: any, leafName: string, title: string) {
    const orig = w.zoteroGlobal.Attachments.importFromFile;
    w.zoteroGlobal.Attachments.importFromFile = async (args: any) => {
        const att = await orig(args);
        if (!att) return att;
        const newPath = `/zotero/storage/${att.parentItemID}/${leafName}`;
        const bytes = w.files.get(att.filePath);
        if (bytes) {
            w.files.set(newPath, bytes);
            w.files.delete(att.filePath);
        }
        att.filePath = newPath;
        att.title = title;
        return att;
    };
}

async function runToDone(w: any, itemKey = "SRCA0001") {
    const p = await w.call("pdf2zh_plan", { item_key: itemKey });
    assert.equal(p.executable, true, JSON.stringify(p));
    const r = await w.call("pdf2zh_apply", {
        plan_id: p.plan_id,
        user_approved: true,
    });
    const st = await w.waitRun(r.run_id, ["succeeded", "needs_verification"]);
    return { p, r, st };
}

test("renamed manual bilingual target is blocked without history", async () => {
    const w = createWorld();
    const manual = w.addAttachment({
        key: "MANUAL02",
        parentId: w.parentA.id,
        fileName: "manual.pdf",
        bytes: DUAL_PDF,
    });
    manual.title = "paper-openai-dual";
    const siblingPlan = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(siblingPlan.blocked_reason, "ambiguous_existing_output");
    assert.ok(siblingPlan.existing_detail.suspected_keys.includes(manual.key));
    await assert.rejects(
        w.call("pdf2zh_plan", { item_key: manual.key }),
        (e: any) => e.code === "not_origin_pdf",
    );
    const { core } = await fixtureLoadCore(w);
    await assert.rejects(
        core.callTool("pdf2zh_plan", { item_key: manual.key }),
        (e: any) => e.code === "not_origin_pdf",
    );
    assert.equal(w.serverSubmissions(), 0);
    assert.equal(w.imports.length, 0);
});

test("old plan rejects target title changed to a bilingual marker", async () => {
    const w = createWorld();
    const plan = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(plan.executable, true);
    w.sourceA.title = "paper-openai-dual";
    await assert.rejects(
        w.call("pdf2zh_apply", { plan_id: plan.plan_id, user_approved: true }),
        (e: any) => e.code === "source_changed",
    );
    assert.equal(w.serverSubmissions(), 0);
    assert.equal(w.imports.length, 0);
});

test("canonical title variants are suspicious but not proof", async () => {
    for (const title of ["Paper_DUAL", "paper.dual.pdf", "Paper dual"]) {
        const w = createWorld();
        w.sourceA.title = title;
        await assert.rejects(
            w.call("pdf2zh_plan", { item_key: w.sourceA.key }),
            (e: any) =>
                e.code === "not_origin_pdf" && /人工核对/.test(e.recovery),
            title,
        );
        assert.equal(w.serverSubmissions(), 0);
        assert.equal(w.imports.length, 0);
    }
});

test("changed known output never becomes a new origin", async () => {
    const w = createWorld();
    installZoteroAutoRename(w, "source-a.pdf", "SyntheticImaging");
    w.behavior.customFileList = ["SyntheticImaging.TB_dual.pdf"];
    w.behavior.taskExtras = {
        bilingualDocument: true,
        bilingualOutputs: ["SyntheticImaging.TB_dual.pdf"],
    };
    const { st } = await runToDone(w);
    assert.equal(st.state, "succeeded");
    const output = w.getByKey(1, st.bilingual_attachment_key);
    const bytes = w.files.get(output.filePath);
    w.files.set(output.filePath, new Uint8Array([...bytes, 32]));
    const before = await w
        .call("pdf2zh_plan", { item_key: output.key })
        .catch((e: any) => e);
    assert.ok(before.code === "not_origin_pdf" || before.executable === false);
    const status = await w.call("pdf2zh_status", { run_id: st.run_id });
    assert.equal(status.state, "needs_verification");
    const { core } = await fixtureLoadCore(w);
    const after = await core
        .callTool("pdf2zh_plan", { item_key: output.key })
        .catch((e: any) => e);
    assert.ok(after.code === "not_origin_pdf" || after.executable === false);
    const original = await core.callTool("pdf2zh_plan", {
        item_key: "SRCA0001",
    });
    assert.equal(original.executable, false);
    assert.equal(w.serverSubmissions(), 1);
});

test("legacy imported key and title alone cannot prove bilingual", async () => {
    const seeded = await fixtureSeedWorld();
    for (const [title, name] of [
        ["Residual Networks", "copy.pdf"],
        ["SyntheticImaging-openai-dual", "copy.pdf"],
        ["copy", "copy-dual.pdf"],
    ]) {
        const w = createWorld();
        const out = w.addAttachment({
            key: "LEGACY01",
            parentId: w.parentA.id,
            fileName: name,
            bytes: SOURCE_PDF,
        });
        out.title = title;
        for (const k of seeded.w.textFiles.keys())
            if (k.startsWith(FIXTURE_STORE_PATH))
                w.textFiles.set(k, seeded.w.textFiles.get(k));
        const run = {
            ...JSON.parse(JSON.stringify(seeded.base)),
            runId: "run-legacy-unproven",
            state: "needs_verification",
            sourceItemId: w.sourceA.id,
            sourceKey: w.sourceA.key,
            sourceSha256: contract.sha256Hex(SOURCE_PDF),
            parentId: w.parentA.id,
            parentKey: w.parentA.key,
            libraryId: 1,
            baselineChildKeys: [w.sourceA.key],
            importedAttachmentKeys: [out.key],
            importedOutputs: [],
            serverOutputs: [],
            serverConfirmedBilingual: false,
            bilingualOutputName: null,
            outputSha256: null,
            verification: null,
        };
        w.textFiles.set(
            FIXTURE_STORE_PATH,
            JSON.stringify({ version: 1, runs: [run] }),
        );
        const { core } = await fixtureLoadCore(w);
        const result = await core.callTool("pdf2zh_status", {
            run_id: run.runId,
        });
        assert.equal(result.state, "needs_verification", title);
        assert.equal(result.bilingual_attachment_key, null);
        assert.equal(result.verification.serverBilingualConfirmed, false);
        assert.equal(result.verification.outputSha256Match, false);
        assert.equal(w.serverSubmissions(), 0);
    }
});

test("natural origin titles do not suggest bilingual output", async () => {
    for (const title of [
        "Residual Network",
        "Dual-Path Restoration",
        "Preprint PDF",
    ]) {
        const w = createWorld();
        w.sourceA.title = title;
        const plan = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
        assert.equal(plan.executable, true, title);
        assert.equal(plan.reuse_existing, false);
        assert.equal(w.serverSubmissions(), 0);
    }
});

test("separate original title and genuine manual dual are distinguished", async () => {
    const w = createWorld();
    const sibling = w.addAttachment({
        key: "ORIGIN02",
        parentId: w.parentA.id,
        fileName: "version2.pdf",
        bytes: DUAL_PDF,
    });
    sibling.title = "Dual-Path Restoration";
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(p.executable, true);
    assert.equal(p.reuse_existing, false);
    const manual = w.addAttachment({
        key: "MANUAL02",
        parentId: w.parentA.id,
        fileName: "manual.pdf",
        bytes: DUAL_PDF,
    });
    manual.title = "paper-openai-dual";
    const blocked = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(blocked.blocked_reason, "ambiguous_existing_output");
    assert.ok(blocked.existing_detail.suspected_keys.includes(manual.key));
    assert.equal(w.serverSubmissions(), 0);
});

test("approval rechecks output identities discovered after plan", async () => {
    const w = createWorld();
    const { st } = await runToDone(w);
    const candidate = w.addAttachment({
        key: "LATER001",
        parentId: w.parentB.id,
        fileName: "other.pdf",
        bytes: DUAL_PDF,
    });
    const p = await w.call("pdf2zh_plan", { item_key: candidate.key });
    assert.equal(p.executable, true);
    const store = JSON.parse(w.textFiles.get(FIXTURE_STORE_PATH));
    const old = store.runs.find((r: any) => r.runId === st.run_id);
    store.runs.push({
        ...old,
        runId: "run-foreign-new-proof",
        instanceId: "another-instance",
        importedAttachmentKeys: [candidate.key],
        candidateAttachmentKeys: [candidate.key],
    });
    w.textFiles.set(FIXTURE_STORE_PATH, JSON.stringify(store));
    await assert.rejects(
        w.call("pdf2zh_apply", { plan_id: p.plan_id, user_approved: true }),
        (e: any) => e.code === "source_changed",
    );
    assert.equal(w.serverSubmissions(), 1);
});

test("a source-byte copy never becomes a verified translation", async () => {
    const seeded = await fixtureSeedWorld();
    const w = createWorld();
    const out = w.addAttachment({
        key: "COPY0001",
        parentId: w.parentA.id,
        fileName: "same_dual.pdf",
        bytes: SOURCE_PDF,
    });
    for (const k of seeded.w.textFiles.keys())
        if (k.startsWith(FIXTURE_STORE_PATH))
            w.textFiles.set(k, seeded.w.textFiles.get(k));
    const run = {
        ...JSON.parse(JSON.stringify(seeded.base)),
        runId: "run-source-byte-copy",
        state: "needs_verification",
        sourceItemId: w.sourceA.id,
        sourceKey: w.sourceA.key,
        sourceSha256: contract.sha256Hex(SOURCE_PDF),
        outputSha256: contract.sha256Hex(SOURCE_PDF),
        parentId: w.parentA.id,
        parentKey: w.parentA.key,
        libraryId: 1,
        baselineChildKeys: [w.sourceA.key],
        importedAttachmentKeys: [out.key],
        serverOutputs: ["same.TB_dual.pdf"],
        serverConfirmedBilingual: true,
        outputAmbiguous: false,
        verification: null,
    };
    w.textFiles.set(
        FIXTURE_STORE_PATH,
        JSON.stringify({ version: 1, runs: [run] }),
    );
    const { core } = await fixtureLoadCore(w);
    const status = await core.callTool("pdf2zh_status", { run_id: run.runId });
    assert.equal(status.state, "needs_verification");
    assert.equal(status.bilingual_attachment_key, null);
    assert.equal(status.verification.outputSha256Match, true);
    assert.equal(w.serverSubmissions(), 0);
});

test("reservation lock rechecks identities learned during approval", async () => {
    const w = createWorld();
    const { st } = await runToDone(w);
    const candidate = w.addAttachment({
        key: "LOCK0001",
        parentId: w.parentB.id,
        fileName: "other.pdf",
        bytes: DUAL_PDF,
    });
    const p = await w.call("pdf2zh_plan", { item_key: candidate.key });
    assert.equal(p.executable, true);
    const originalLock = w.deps.withRunStoreLock;
    let injected = false;
    w.deps.withRunStoreLock = async (fn: any) => {
        if (!injected) {
            injected = true;
            const store = JSON.parse(w.textFiles.get(FIXTURE_STORE_PATH));
            const old = store.runs.find((r: any) => r.runId === st.run_id);
            store.runs.push({
                ...old,
                runId: "run-lock-proof",
                instanceId: "another-instance",
                importedAttachmentKeys: [candidate.key],
                candidateAttachmentKeys: [candidate.key],
            });
            w.textFiles.set(FIXTURE_STORE_PATH, JSON.stringify(store));
        }
        return originalLock(fn);
    };
    await assert.rejects(
        w.call("pdf2zh_apply", { plan_id: p.plan_id, user_approved: true }),
        (e: any) => e.code === "source_changed",
    );
    assert.equal(w.serverSubmissions(), 1);
});

test("renamed bilingual file with origin name and non-dual title passes full evidence chain and stats", async () => {
    const w = createWorld();
    installZoteroAutoRename(w, "source-a.pdf", "SyntheticImaging");
    w.behavior.customFileList = ["SyntheticImaging.TB_dual.pdf"];
    w.behavior.taskExtras = {
        bilingualDocument: true,
        bilingualOutputs: ["SyntheticImaging.TB_dual.pdf"],
        translationStats: FIXTURE_STATS,
    };
    const { st } = await runToDone(w);
    assert.equal(st.state, "succeeded", JSON.stringify(st.verification));
    assert.ok(st.bilingual_attachment_key);
    assert.equal(st.verification.serverBilingualConfirmed, true);
    assert.equal(st.verification.outputSha256Match, true);
    assert.equal(st.verification.importedAttachmentKeyRecorded, true);
    assert.equal(st.verification.uniqueCandidate, true);
    assert.equal(st.verification.bilingualMarkerOk, false);
    assert.equal(st.verification.attachmentUnderExpectedParent, true);
    assert.equal(st.verification.pdfReadable, true);
    assert.equal(st.verification.sourceUnchanged, true);
    assert.deepEqual(st.verification.failureReasons, []);

    // Server output basename + Zotero-imported attachment key are linked in store.
    const saved = JSON.parse(w.textFiles.get(FIXTURE_STORE_PATH));
    const rec = saved.runs.find((x: any) => x.runId === st.run_id);
    assert.ok(
        rec.importedOutputs.some(
            (e: any) =>
                e.fileName === "SyntheticImaging.TB_dual.pdf" &&
                e.attachmentKey === st.bilingual_attachment_key,
        ),
        JSON.stringify(rec.importedOutputs),
    );

    // Statistics flow: usage/timing/cost + top-level compatibility fields.
    assert.equal(st.server_task_id, rec.serverTaskId);
    assert.ok(st.server_task_id);
    assert.equal(st.usage.model, "synthetic-model");
    assert.equal(st.usage.input_tokens, 1200);
    assert.equal(st.usage.output_tokens, 300);
    assert.equal(st.usage.total_tokens, 1500);
    assert.equal(st.usage.source, "engine_log");
    assert.equal(st.timing.server_seconds, 4.5);
    assert.equal(typeof st.timing.end_to_end_seconds, "number");
    assert.equal(st.cost.estimated_usd, 0.003);
    assert.equal(st.cost.is_estimate, true);
    assert.equal(st.translation_stats.cost.estimated_usd, 0.003);
    assert.ok(String(st.cost_notice).length > 10);
    assert.ok(!st.raw?.includes?.("/profile/"));

    // Replan sees proven renamed bilingual as trusted/reusable; origin count excludes it.
    const p2 = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(p2.reuse_existing, true);
    assert.equal(p2.existing.status, "reusable");
    assert.equal(
        p2.existing.existing_bilingual_key,
        st.bilingual_attachment_key,
    );
    assert.equal(p2.source.origin_pdf_count_under_parent, 1);
    await assert.rejects(
        w.call("pdf2zh_plan", { item_key: st.bilingual_attachment_key }),
        (e: any) => e.code === "not_origin_pdf",
    );
});

test("legacy Server without translationStats or bilingualOutputs still translates and verifies", async () => {
    const w = createWorld();
    const { st } = await runToDone(w);
    assert.equal(st.state, "succeeded");
    assert.ok(st.server_task_id);
    assert.equal(st.usage.input_tokens, null);
    assert.equal(st.usage.output_tokens, null);
    assert.equal(st.usage.total_tokens, null);
    assert.equal(st.usage.source, "unavailable");
    assert.ok(st.usage.reason);
    assert.equal(st.cost.estimated_usd, null);
    assert.equal(st.cost.is_estimate, false);
    assert.ok(st.cost.reason);
    assert.equal(st.timing.server_seconds, null);
    assert.equal(typeof st.timing.end_to_end_seconds, "number");
});

test("desensitized SyntheticImaging historical needs_verification recovers via status without retranslation", async () => {
    const baseWorld = await fixtureSeedWorld();
    const base = baseWorld.base;
    for (const mode of [
        { importedKeys: ["ZXCV0003"], title: "SyntheticImaging-openai-dual" },
        { importedKeys: [], title: "SyntheticImaging" },
    ]) {
        const w = createWorld();
        const parent = w.addRegular("ZXCV0002", 1, "SyntheticImaging");
        const source = w.addAttachment({
            key: "ZXCV0001",
            parentId: parent.id,
            fileName: "SyntheticImaging.pdf",
            bytes: SOURCE_PDF,
        });
        const dual = w.addAttachment({
            key: "ZXCV0003",
            parentId: parent.id,
            fileName: "SyntheticImaging.pdf",
            bytes: DUAL_PDF,
        });
        dual.title = mode.title;
        assert.equal(
            attachmentUtils.classifyPDFFileName("SyntheticImaging.pdf"),
            "origin",
        );
        const store = {
            schemaVersion: 1,
            runs: [
                {
                    ...JSON.parse(JSON.stringify(base)),
                    runId: "run-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                    planId: "plan-bbbbbbbbbbbb",
                    instanceId: "old-instance",
                    state: "needs_verification",
                    phase: "verifying",
                    reused: false,
                    sourceItemId: source.id,
                    sourceKey: source.key,
                    sourceSha256: contract.sha256Hex(SOURCE_PDF),
                    outputSha256: contract.sha256Hex(DUAL_PDF),
                    outputAmbiguous: false,
                    mayHaveSubmitted: true,
                    parentId: parent.id,
                    parentKey: parent.key,
                    libraryId: 1,
                    baselineChildKeys: [source.key],
                    expectedBilingualKey: null,
                    importedAttachmentKeys: mode.importedKeys,
                    candidateAttachmentKeys: mode.importedKeys,
                    serverTaskId: "11111111-2222-4333-8444-555555555555",
                    serverOutputs: ["SyntheticImaging.TB_dual.pdf"],
                    serverConfirmedBilingual: undefined,
                    bilingualOutputName: undefined,
                    importedOutputs: undefined,
                    translationStats: undefined,
                    errorCode: "verification_failed",
                    errorMessage: "old false negative",
                    verification: null,
                },
            ],
        };
        for (const k of baseWorld.w.textFiles.keys()) {
            if (k.startsWith(FIXTURE_STORE_PATH))
                w.textFiles.set(k, baseWorld.w.textFiles.get(k));
        }
        w.textFiles.set(FIXTURE_STORE_PATH, JSON.stringify(store));
        const { core } = await fixtureLoadCore(w);
        const st = await core.callTool("pdf2zh_status", {
            run_id: "run-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        });
        assert.equal(st.state, "succeeded", JSON.stringify(st));
        assert.equal(st.bilingual_attachment_key, "ZXCV0003");
        assert.equal(st.error, null);
        assert.equal(st.verification.sourceUnchanged, true);
        assert.equal(st.verification.serverBilingualConfirmed, true);
        assert.equal(st.verification.outputSha256Match, true);
        assert.equal(st.verification.uniqueCandidate, true);
        assert.equal(
            st.verification.importedAttachmentKeyRecorded,
            mode.importedKeys.length > 0,
        );
        assert.equal(st.usage.input_tokens, null);
        assert.equal(st.usage.source, "unavailable");
        assert.equal(w.serverSubmissions(), 0);
    }
});

test("ambiguous two-candidate hash match or insufficient evidence stays needs_verification", async () => {
    const baseWorld = await fixtureSeedWorld();
    const base = baseWorld.base;
    const w = createWorld();
    const parent = w.addRegular("ZXCV0002", 1, "SyntheticImaging");
    const source = w.addAttachment({
        key: "ZXCV0001",
        parentId: parent.id,
        fileName: "SyntheticImaging.pdf",
        bytes: SOURCE_PDF,
    });
    const d1 = w.addAttachment({
        key: "DUPKEY01",
        parentId: parent.id,
        fileName: "SyntheticImaging.pdf",
        bytes: DUAL_PDF,
    });
    const d2 = w.addAttachment({
        key: "DUPKEY02",
        parentId: parent.id,
        fileName: "SyntheticImaging.pdf",
        bytes: DUAL_PDF,
    });
    d1.title = "one";
    d2.title = "two";
    const store = JSON.parse(baseWorld.w.textFiles.get(FIXTURE_STORE_PATH));
    for (const k of baseWorld.w.textFiles.keys()) {
        if (k.startsWith(FIXTURE_STORE_PATH))
            w.textFiles.set(k, baseWorld.w.textFiles.get(k));
    }
    store.runs.push({
        ...JSON.parse(JSON.stringify(base)),
        runId: "run-dup-hash-test",
        planId: "plan-dup-hash-test",
        state: "needs_verification",
        phase: "verifying",
        reused: false,
        sourceItemId: source.id,
        sourceKey: source.key,
        sourceSha256: contract.sha256Hex(SOURCE_PDF),
        outputSha256: contract.sha256Hex(DUAL_PDF),
        mayHaveSubmitted: true,
        parentId: parent.id,
        parentKey: parent.key,
        libraryId: 1,
        baselineChildKeys: [source.key],
        importedAttachmentKeys: [],
        candidateAttachmentKeys: [],
        serverTaskId: "task-dup",
        serverOutputs: ["SyntheticImaging.TB_dual.pdf"],
        errorCode: "verification_failed",
        verification: null,
    });
    w.textFiles.set(FIXTURE_STORE_PATH, JSON.stringify(store));
    const { core } = await fixtureLoadCore(w);
    const st = await core.callTool("pdf2zh_status", {
        run_id: "run-dup-hash-test",
    });
    assert.equal(st.state, "needs_verification");
    assert.equal(st.verification.uniqueCandidate, false);
    assert.equal(st.verification.bilingualItemKey, null);
    assert.ok(
        st.verification.failureReasons.includes("multiple_matching_candidates"),
    );
    assert.equal(w.serverSubmissions(), 0);
});

test("verification reports independent per-field evidence when source, library, output or attachment fails", async () => {
    // 1. Source bytes changed -> sourceUnchanged=false while serverBilingualConfirmed remains true.
    const w1 = createWorld();
    const { st: s1 } = await runToDone(w1);
    assert.equal(s1.state, "succeeded");
    w1.files.set(
        w1.sourceA.filePath,
        new TextEncoder().encode("%PDF-1.4\nmodified source\n%%EOF\n"),
    );
    const afterSourceChange = await w1.call("pdf2zh_status", {
        run_id: s1.run_id,
    });
    assert.equal(afterSourceChange.state, "needs_verification");
    assert.equal(afterSourceChange.verification.sourceUnchanged, false);
    assert.equal(afterSourceChange.verification.sourceOk, true);
    assert.equal(afterSourceChange.verification.libraryOk, true);
    assert.equal(afterSourceChange.verification.parentOk, true);
    assert.equal(afterSourceChange.verification.serverBilingualConfirmed, true);
    assert.ok(
        afterSourceChange.verification.failureReasons.includes(
            "source_changed",
        ),
    );

    // 2. Bilingual deleted -> post_success_check_failed, other fields still independently true.
    const w2 = createWorld();
    const { st: s2 } = await runToDone(w2);
    const bi2 = Array.from(w2.byId.values()).find(
        (it: any) => it.key === s2.bilingual_attachment_key,
    ) as any;
    bi2.deleted = true;
    const afterDelete = await w2.call("pdf2zh_status", { run_id: s2.run_id });
    assert.equal(afterDelete.state, "needs_verification");
    assert.equal(afterDelete.error.code, "post_success_check_failed");
    assert.equal(afterDelete.verification.sourceUnchanged, true);
    assert.equal(afterDelete.verification.uniqueCandidate, false);

    // 3. Wrong library in record -> libraryOk=false while source/parent checks independent.
    const w3 = createWorld();
    const { st: s3 } = await runToDone(w3);
    const persisted3 = JSON.parse(w3.textFiles.get(FIXTURE_STORE_PATH));
    persisted3.runs.find((r: any) => r.runId === s3.run_id).libraryId = 2;
    w3.textFiles.set(FIXTURE_STORE_PATH, JSON.stringify(persisted3));
    const { core: core3 } = await fixtureLoadCore(w3);
    const st3 = await core3.callTool("pdf2zh_status", { run_id: s3.run_id });
    assert.equal(st3.state, "needs_verification");
    assert.equal(st3.verification.libraryOk, false);
    assert.ok(st3.verification.failureReasons.includes("library_mismatch"));

    // 4. Output bytes replaced -> outputSha256Match=false while pdfReadable=true.
    const w4 = createWorld();
    const { st: s4 } = await runToDone(w4);
    const bi4 = Array.from(w4.byId.values()).find(
        (it: any) => it.key === s4.bilingual_attachment_key,
    ) as any;
    w4.files.set(
        bi4.getFilePath(),
        new TextEncoder().encode("%PDF-1.4\ntampered bilingual\n%%EOF\n"),
    );
    const afterTamper = await w4.call("pdf2zh_status", { run_id: s4.run_id });
    assert.equal(afterTamper.state, "needs_verification");
    assert.equal(afterTamper.verification.pdfReadable, true);
    assert.equal(afterTamper.verification.outputSha256Match, false);
    assert.equal(afterTamper.verification.sourceUnchanged, true);
});

test("multiple origin PDFs bind exact source key+hash and never cross-reuse", async () => {
    const w = createWorld();
    const secondOrigin = w.addAttachment({
        key: "SRCA0002",
        parentId: w.parentA.id,
        fileName: "version-2.pdf",
        bytes: new TextEncoder().encode("%PDF-1.4\nversion 2\n%%EOF\n"),
    });
    const { st } = await runToDone(w, "SRCA0001");
    assert.equal(st.state, "succeeded");
    const pForV1 = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(pForV1.reuse_existing, true);
    assert.equal(pForV1.source.origin_pdf_count_under_parent, 2);
    const pForV2 = await w.call("pdf2zh_plan", { item_key: secondOrigin.key });
    assert.equal(pForV2.reuse_existing, false);
    assert.equal(pForV2.existing.existing_bilingual_key, null);
    // Even a proven renamed bilingual run for v2 cannot be attributed to v1.
    assert.equal(w.serverSubmissions(), 1);
});

test("suspected and unconfirmable manual translations block silent duplicate submission", async () => {
    const w = createWorld();
    const manual = w.addAttachment({
        key: "MANUAL01",
        parentId: w.parentA.id,
        fileName: "paper-dual.pdf",
        bytes: DUAL_PDF,
    });
    const plan1 = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(plan1.executable, false);
    assert.equal(plan1.reuse_existing, false);
    assert.equal(plan1.blocked_reason, "ambiguous_existing_output");
    assert.equal(plan1.existing.status, "ambiguous");
    assert.ok(plan1.existing_detail.suspected_keys.includes(manual.key));
    await assert.rejects(
        w.call("pdf2zh_apply", {
            plan_id: plan1.plan_id,
            user_approved: true,
        }),
    );
    assert.equal(w.serverSubmissions(), 0);

    const w2 = createWorld();
    const broken = w2.addAttachment({
        key: "BROKEN01",
        parentId: w2.parentA.id,
        fileName: "paper.dual.pdf",
        bytes: new TextEncoder().encode("not a pdf"),
    });
    const plan2 = await w2.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(plan2.executable, false);
    assert.ok(plan2.existing_detail.unconfirmable_keys.includes(broken.key));
    assert.equal(w2.serverSubmissions(), 0);
});

test("hash conflict between stored bilingual bytes and prior proof is flagged and not reused", async () => {
    const w = createWorld();
    const { st } = await runToDone(w);
    assert.equal(st.state, "succeeded");
    const bi = Array.from(w.byId.values()).find(
        (it: any) => it.key === st.bilingual_attachment_key,
    ) as any;
    w.files.set(
        bi.getFilePath(),
        new TextEncoder().encode("%PDF-1.4\nconflicting hash bytes\n%%EOF\n"),
    );
    const p = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(p.reuse_existing, false);
    assert.equal(p.executable, false);
    assert.ok(p.existing_detail.invalid_dual_keys.includes(bi.key));
    assert.equal(w.serverSubmissions(), 1);
});

test("repeated and concurrent apply stay idempotent and reuse never double-bills", async () => {
    const w = createWorld();
    w.behavior.taskExtras = {
        bilingualDocument: true,
        bilingualOutputs: ["source-a.zh-CN.dual.pdf"],
        translationStats: FIXTURE_STATS,
    };
    const p1 = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    const [a1, a2] = await Promise.all([
        w.call("pdf2zh_apply", { plan_id: p1.plan_id, user_approved: true }),
        w.call("pdf2zh_apply", { plan_id: p1.plan_id, user_approved: true }),
    ]);
    assert.equal(a1.run_id, a2.run_id);
    const st = await w.waitRun(a1.run_id, ["succeeded"]);
    assert.equal(st.cost.estimated_usd, 0.003);
    assert.equal(w.serverSubmissions(), 1);

    const again = await w.call("pdf2zh_apply", {
        plan_id: p1.plan_id,
        user_approved: true,
    });
    assert.equal(again.run_id, a1.run_id);
    assert.equal(again.duplicate_apply, true);
    assert.equal(w.serverSubmissions(), 1);

    // Reuse via new plan + apply: zero new model cost, original stats shown separately.
    const p2 = await w.call("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(p2.reuse_existing, true);
    const r2 = await w.call("pdf2zh_apply", {
        plan_id: p2.plan_id,
        user_approved: true,
    });
    assert.equal(r2.reused, true);
    assert.equal(r2.state, "succeeded");
    assert.equal(r2.usage.input_tokens, null);
    assert.equal(r2.usage.total_tokens, null);
    assert.equal(r2.cost.estimated_usd, 0);
    const ra = r2.translation_stats.reuse_accounting;
    assert.ok(ra);
    assert.equal(ra.new_model_call, false);
    assert.equal(ra.no_double_billing, true);
    assert.equal(ra.new_cost.estimated_usd, 0);
    assert.equal(ra.original_run_id, a1.run_id);
    assert.equal(ra.original_translation_stats.cost.estimated_usd, 0.003);
    assert.equal(r2.reuse_of_run_id, a1.run_id);
    assert.equal(w.serverSubmissions(), 1);

    // Repeated status queries never mutate or accumulate cost.
    const q1 = await w.call("pdf2zh_status", { run_id: a1.run_id });
    const q2 = await w.call("pdf2zh_status", { run_id: a1.run_id });
    assert.equal(q1.cost.estimated_usd, q2.cost.estimated_usd);
    assert.equal(q2.cost.estimated_usd, 0.003);
    assert.equal(w.serverSubmissions(), 1);

    // Restart simulation: reload from durable store and reuse still avoids translation.
    const { core } = await fixtureLoadCore(w);
    const afterRestart = await core.callTool("pdf2zh_status", {
        run_id: a1.run_id,
    });
    assert.equal(afterRestart.state, "succeeded");
    assert.equal(afterRestart.cost.estimated_usd, 0.003);
    const pr = await core.callTool("pdf2zh_plan", { item_key: "SRCA0001" });
    assert.equal(pr.reuse_existing, true);
    const rr = await core.callTool("pdf2zh_apply", {
        plan_id: pr.plan_id,
        user_approved: true,
    });
    assert.equal(rr.reused, true);
    assert.equal(rr.state, "succeeded");
    assert.equal(w.serverSubmissions(), 1);
});

test("health exposes supports_translation_stats and keeps fixed health message", async () => {
    const w = createWorld();
    w.deps.discoverServerHealth = async (url: string) => ({
        serverUrl: url,
        version: "4.3.5",
        engines: ["pdf2zh_next"],
        message: "ok at C://private//server//logs//server.log",
        translationStatsSupport: {
            supported: true,
            pricingVersion: "fixture-v1",
        },
    });
    const h = await w.call("pdf2zh_health", {});
    assert.equal(h.server.supports_translation_stats, true);
    assert.ok(!JSON.stringify(h.server.message).includes("C://"));
    const wOld = createWorld();
    wOld.deps.discoverServerHealth = async (url: string) => ({
        serverUrl: url,
        version: "4.3.0",
        engines: ["pdf2zh_next"],
        message: "ok",
    });
    const hOld = await wOld.call("pdf2zh_health", {});
    assert.equal(hOld.server.supports_translation_stats, false);
});

test("legacy response accepts a dual filename containing compare in the paper stem", async () => {
    const w = createWorld();
    w.behavior.customFileList = ["compare-method.zh-CN.dual.pdf"];
    const { st } = await runToDone(w);
    assert.equal(st.state, "succeeded");
    assert.equal(w.serverSubmissions(), 1);
});

test("unrecognized underscore dual suffix is not trusted as bilingual proof", async () => {
    const w = createWorld();
    w.behavior.customFileList = ["paper_dual.pdf"];
    const { st } = await runToDone(w);
    assert.notEqual(st.state, "succeeded");
    assert.equal(w.serverSubmissions(), 1);
});
