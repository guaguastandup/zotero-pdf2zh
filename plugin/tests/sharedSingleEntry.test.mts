import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

import * as tableMode from "../src/modules/pdf2zhTableMode.ts";
import * as referenceSkip from "../src/modules/pdf2zhReferenceSkip.ts";
import * as flash from "../src/modules/pdf2zhDeepSeekFlash.ts";
import * as titleFormat from "../src/modules/pdf2zhTitleFormat.ts";
import * as wenyi from "../src/modules/wenyiConfig.ts";
import * as attachmentUtils from "../src/modules/pdf2zhAttachmentUtils.ts";
import * as serverErrors from "../src/modules/pdf2zhServerErrors.ts";
import {
    errorDialogSummary,
    presentableError,
} from "../src/modules/errorCatalog.ts";

function moduleSource(filename: string) {
    return ts.transpileModule(
        readFileSync(
            new URL("../src/modules/" + filename, import.meta.url),
            "utf8",
        ),
        {
            compilerOptions: {
                module: ts.ModuleKind.CommonJS,
                target: ts.ScriptTarget.ES2022,
            },
        },
    ).outputText;
}

const source = moduleSource("pdf2zhHelper.ts");
const VALID_PDF = new TextEncoder().encode(
    "%PDF-1.4\n1 0 obj <<>> endobj\ntrailer <<>>\n%%EOF\n",
);

function setupHarness(
    options: {
        slowMs?: number;
        failImport?: boolean;
        healthOffline?: boolean;
    } = {},
) {
    const prefs: Record<string, unknown> = {
        engine: "pdf2zh_next",
        next_service: "siliconflowfree",
        service: "bing",
        serverUrl: undefined,
        new_serverip: "http://127.0.0.1:18890",
        mono: "true",
        dual: "true",
        dual_open: undefined,
        "dual-open": true,
        rename: true,
        renameStyle: "shortTitleOrPrefix",
        showProgress: true,
    };
    const setPrefCalls: Array<[string, unknown]> = [];
    const healthUrls: string[] = [];
    let discoveryReads = 0;
    const alerts: string[] = [];
    const progressWindows: unknown[] = [];
    const readerOpens: number[] = [];
    const posts: Array<{ url: string; body: any }> = [];
    const imports: Array<Record<string, unknown>> = [];
    const selectedItems = [{ id: 55, key: "SELECTB1" }];
    let taskCompleted = false;
    let postsInFlight = 0;
    let maxConcurrentPosts = 0;
    let taskSeq = 0;

    const makePdfResponse = (status: number, body: unknown) => ({
        ok: status >= 200 && status < 300,
        status,
        text: async () => JSON.stringify(body),
        arrayBuffer: async () => VALID_PDF.buffer.slice(0),
    });

    const parentItem = {
        id: 10,
        key: "PARENTK1",
        libraryID: 1,
        getField: (field: string) =>
            field === "title" ? "Shared Entry Paper" : "",
    };
    const attachmentItem = {
        id: 20,
        key: "ATTACHA1",
        libraryID: 1,
        parentItemID: 10,
        isAttachment: () => true,
        isRegularItem: () => false,
        getFilePath: () => "/tmp/source-a.pdf",
        getField: (field: string) => (field === "title" ? "source-a.pdf" : ""),
        getCollections: () => [],
    };

    const dependencies: Record<string, unknown> = {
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
                    processBatch: async (tasks: any[]) => {
                        let succeeded = 0;
                        for (const task of tasks) {
                            try {
                                await dependenciesHelper.processSingleFile(
                                    task,
                                    undefined,
                                    { suppressAlert: tasks.length > 1 },
                                );
                                succeeded++;
                            } catch {
                                // counted below
                            }
                        }
                        return {
                            total: tasks.length,
                            succeeded,
                            failed: tasks.length - succeeded,
                            cancelled: 0,
                        };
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
        "./pdf2zhServerErrors": {
            ...serverErrors,
            readLocalPortDiscoveryFile: async () => {
                discoveryReads++;
                return 18891;
            },
        },
        axios: {
            default: {
                get: async (url: string) => {
                    if (url.endsWith("/health")) {
                        healthUrls.push(url);
                        if (options.healthOffline && !url.includes(":18891/"))
                            throw new Error("synthetic offline");
                        return {
                            status: 200,
                            data: {
                                status: "ok",
                                version: "4.3.5",
                                message: "PDF2zh Server is running",
                            },
                        };
                    }
                    if (url.includes("/api/tasks")) {
                        return {
                            status: 200,
                            data: {
                                tasks: taskCompleted
                                    ? []
                                    : [
                                          {
                                              taskId: "task-shared-1",
                                              finished: false,
                                              status: "running",
                                              progress: 40,
                                          },
                                      ],
                            },
                        };
                    }
                    if (url.includes("/api/history")) {
                        return {
                            status: 200,
                            data: {
                                history: taskCompleted
                                    ? [
                                          {
                                              taskId: "task-shared-1",
                                              finished: true,
                                              status: "success",
                                              fileList: [
                                                  "source-a.zh-CN.dual.pdf",
                                              ],
                                              filePaths: [],
                                          },
                                      ]
                                    : [],
                            },
                        };
                    }
                    return { status: 200, data: {} };
                },
            },
        },
    };

    const context: any = {
        Services: {},
        addon: { data: { llmApis: { map: new Map() } } },
        exports: {},
        require: (name: string) => {
            assert.ok(name in dependencies, `Unmocked dependency: ${name}`);
            return dependencies[name];
        },
        console,
        TextEncoder,
        Blob: class {
            parts: any[];
            constructor(parts: any[]) {
                this.parts = parts;
            }
            arrayBuffer() {
                return Promise.resolve(
                    this.parts[0] instanceof Uint8Array
                        ? this.parts[0].buffer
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
        Promise,
        URL,
        PathUtils: {
            filename: (p: string) => p.split(/[\\/]/).pop() || p,
            join: (...parts: string[]) => parts.join("/"),
            tempDir: "/tmp",
        },
        IOUtils: {
            exists: async () => true,
            read: async () => VALID_PDF,
            write: async () => {},
            remove: async () => {},
        },
        fetch: async (url: string, init?: any) => {
            if (init?.method === "POST") {
                postsInFlight++;
                maxConcurrentPosts = Math.max(
                    maxConcurrentPosts,
                    postsInFlight,
                );
                posts.push({ url, body: JSON.parse(init.body) });
                taskSeq++;
                await new Promise((resolve) =>
                    setTimeout(resolve, options.slowMs ?? 20),
                );
                postsInFlight--;
                taskCompleted = false;
                setTimeout(() => {
                    taskCompleted = true;
                }, options.slowMs ?? 30);
                return makePdfResponse(200, {
                    status: "accepted",
                    taskId: `task-shared-${taskSeq}`,
                });
            }
            return {
                ok: true,
                status: 200,
                arrayBuffer: async () => VALID_PDF.buffer.slice(0),
            };
        },
        Zotero: {
            locale: "zh-CN",
            Promise: {
                delay: (ms: number) =>
                    new Promise((r) => setTimeout(r, Math.min(ms, 10))),
            },
            Items: {
                get: (id: number) => (id === 10 ? parentItem : attachmentItem),
            },
            Attachments: {
                importFromFile: async (args: Record<string, unknown>) => {
                    imports.push(args);
                    if (options.failImport) {
                        throw new Error("synthetic import failure");
                    }
                    return {
                        id: 900 + imports.length,
                        key: `DUALKEY${imports.length}`,
                        parentItemID: 10,
                    };
                },
            },
            Reader: { open: async (id: number) => readerOpens.push(id) },
            File: { getValidFileName: (s: string) => s },
            launchURL: () => {
                throw new Error("launchURL must not be called");
            },
            getMainWindow: () => ({
                document: {
                    createElement: () => ({}),
                    querySelector: () => null,
                },
            }),
        },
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
    runInNewContext(source, context);
    const helper = context.exports.PDF2zhHelperFactory;
    const dependenciesHelper = helper;

    // Override slow polling delay to keep tests fast and deterministic.
    helper.waitForAcceptedTask = async (_config: any, taskId: string) => {
        const start = Date.now();
        while (Date.now() - start < (options.slowMs ?? 40)) {
            await new Promise((resolve) => setTimeout(resolve, 5));
        }
        taskCompleted = true;
        return {
            status: "success",
            taskId,
            fileList: ["source-a.zh-CN.dual.pdf"],
            filePaths: [],
            outputDir: "",
        };
    };
    helper.getServerConfig = () => ({
        serverUrl: "http://127.0.0.1:18890",
        engine: "pdf2zh_next",
        next_service: "siliconflowfree",
        service: "bing",
        sourceLang: "en",
        targetLang: "zh-CN",
        mono: "true",
        dual: "true",
    });

    return {
        helper,
        attachmentItem,
        parentItem,
        posts,
        imports,
        prefs,
        setPrefCalls,
        alerts,
        progressWindows,
        readerOpens,
        healthUrls,
        getDiscoveryReads: () => discoveryReads,
        getMaxConcurrentPosts: () => maxConcurrentPosts,
    };
}

test("runSharedTasks runs headless single attachment through original chain without opening reader, dialogs, or writing prefs", async () => {
    const h = setupHarness();
    const importedItems: any[] = [];
    const responses: any[] = [];
    const phases: string[] = [];
    const task = await h.helper.buildTaskForItem(
        h.attachmentItem,
        "translate",
        h.helper.getServerConfig(),
    );
    const result = await h.helper.runSharedTasks([task], {
        importedItems,
        onResponse: (r: any) => responses.push(r),
        onProgress: (u: any) => phases.push(u.phase),
    });
    assert.equal(result.succeeded, 1);
    assert.equal(result.failed, 0);
    assert.equal(h.posts.length, 1);
    assert.equal(h.posts[0].url, "http://127.0.0.1:18890/translate");
    assert.equal(h.imports.length, 1);
    assert.equal(h.imports[0].parentItemID, 10);
    assert.equal(importedItems.length, 1);
    assert.equal(responses.length, 1);
    assert.deepEqual(Array.from(responses[0].fileList), [
        "source-a.zh-CN.dual.pdf",
    ]);
    assert.ok(phases.includes("submitting"));
    assert.ok(phases.includes("importing"));
    assert.ok(phases.includes("file-done"));
    assert.deepEqual(h.readerOpens, [], "must not auto-open reader");
    assert.deepEqual(h.alerts, [], "must not alert");
    assert.equal(
        h.progressWindows.length,
        0,
        "must not create ProgressWindow popups",
    );
    assert.deepEqual(
        h.setPrefCalls,
        [],
        "must not write preferences on headless run",
    );
    assert.equal(h.prefs.new_serverip, "http://127.0.0.1:18890");
});

test("runSharedTasks rejects concurrent duplicate reservation and blocks manual overlap via pendingOperations", async () => {
    const h = setupHarness({ slowMs: 150 });
    const config = h.helper.getServerConfig();
    const task = await h.helper.buildTaskForItem(
        h.attachmentItem,
        "translate",
        config,
    );
    const first = h.helper.runSharedTasks([task]);
    // Let the first run register its reservation before overlapping.
    await new Promise((resolve) => setTimeout(resolve, 10));
    await assert.rejects(
        h.helper.runSharedTasks([task]),
        /Task already in progress/,
    );
    // Manual menu path for a different selected item uses same pendingOperations key only if same attachment id.
    h.helper.validatePDFAttachment = async () => ({
        attachment: h.attachmentItem,
        filepath: "/tmp/source-a.pdf",
    });
    await h.helper.processWorker("translate");
    await first;
    assert.equal(
        h.posts.length,
        1,
        "overlapping shared/manual runs must not submit duplicate translations",
    );
    assert.equal(h.getMaxConcurrentPosts(), 1);
});

test("runSharedTasks surfaces preflight failure without modal dialog and releases reservations", async () => {
    const h = setupHarness();
    h.helper.runPreflight = async () => {
        throw new Error("server offline preflight");
    };
    const config = h.helper.getServerConfig();
    const task = await h.helper.buildTaskForItem(
        h.attachmentItem,
        "translate",
        config,
    );
    // Preflight throws inside runSharedTasks; pendingOperations must be released.
    await assert.rejects(
        h.helper.runSharedTasks([task]),
        /server offline preflight/,
    );
    h.helper.runPreflight = async () => {};
    const result = await h.helper.runSharedTasks([task]);
    assert.equal(result.succeeded, 1, "reservation released after failure");
    assert.deepEqual(h.alerts, []);
});

test("runSharedTasks reports import failure with partial importedItems and never opens modal alert", async () => {
    const h = setupHarness({ failImport: true });
    const importedItems: any[] = [];
    const task = await h.helper.buildTaskForItem(
        h.attachmentItem,
        "translate",
        h.helper.getServerConfig(),
    );
    const result = await h.helper.runSharedTasks([task], { importedItems });
    assert.equal(result.succeeded, 0);
    assert.equal(result.failed, 1);
    assert.equal(result.errors.length, 1);
    assert.match(result.errors[0], /operation-error-import-file/);
    assert.equal(h.imports.length, 1);
    assert.deepEqual(h.alerts, []);
    assert.deepEqual(h.readerOpens, []);
});

test("headless preflight never scans another port when the reviewed server is unavailable", async () => {
    const h = setupHarness({ healthOffline: true });
    const task = await h.helper.buildTaskForItem(
        h.attachmentItem,
        "translate",
        h.helper.getServerConfig(),
    );
    await assert.rejects(h.helper.runSharedTasks([task]));
    assert.equal(h.posts.length, 0);
    assert.equal(h.getDiscoveryReads(), 0);
    assert.deepEqual(h.healthUrls, ["http://127.0.0.1:18890/health"]);
});

test("manual preflight keeps existing local port recovery", async () => {
    const h = setupHarness({ healthOffline: true });
    const task = await h.helper.buildTaskForItem(
        h.attachmentItem,
        "translate",
        h.helper.getServerConfig(),
    );
    await h.helper.runPreflight([task], { suppressUi: false });
    assert.equal(h.getDiscoveryReads(), 1);
    assert.ok(h.healthUrls.includes("http://127.0.0.1:18891/health"));
    assert.equal(h.posts.length, 0);
});
