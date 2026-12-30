import * as omni from "../src/modules/omniPaper.ts";
import * as quickConfigShortcut from "../src/modules/quickConfigShortcut.ts";
import { errorDialogSummary } from "../src/modules/errorCatalog.ts";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { locales, messages } from "./pluginMessages.mts";
import { runInNewContext } from "node:vm";
import ts from "typescript";
import * as tableMode from "../src/modules/pdf2zhTableMode.ts";
import * as referenceSkip from "../src/modules/pdf2zhReferenceSkip.ts";
import * as flash from "../src/modules/pdf2zhDeepSeekFlash.ts";
import * as titleFormat from "../src/modules/pdf2zhTitleFormat.ts";
import * as wenyi from "../src/modules/wenyiConfig.ts";

import * as attachmentUtils from "../src/modules/pdf2zhAttachmentUtils.ts";
import * as serverErrors from "../src/modules/pdf2zhServerErrors.ts";

// Execute the actual helper with Zotero/UI and network boundaries replaced.
// This verifies that guidance is wired into translation, not only a formatter.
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
const serverHealth = {
    status: "ok",
    version: "4.1.8",
    message: "PDF2zh Server is running",
};

function harness(
    get: (url: string) => Promise<unknown>,
    fetchImpl?: (options: RequestInit) => Promise<unknown>,
    glossary?: string,
    version = "test",
) {
    // glossary 参数同时充当「设置里已存的内容」(新流程) 与旧路径 pref 的值:
    // 新流程下 helper 直接读 glossaryCsv pref, 不再触达 readGlossaryFile。
    const alerts: string[] = [];
    const logs: unknown[][] = [];
    const notices: Array<{ text: string; type: string }> = [];
    let now = 0;
    const selectedItems = [1, 2, 3].map((id) => ({ id }));
    const localFile = { bytes: new Uint8Array(), removed: [] as string[] };
    const calls = { batch: 0, files: 0, posts: 0, health: 0 };
    const translate = (
        key: string,
        options?: { args?: Record<string, unknown> },
    ) => `${key}${options?.args ? ` ${JSON.stringify(options.args)}` : ""}`;
    const prefs: Record<string, unknown> = { glossaryCsv: glossary };
    const dependencies: Record<string, unknown> = {
        "../utils/prefs": {
            getPref: (key: string) => (key in prefs ? prefs[key] : false),
            setPref: (key: string, value: unknown) => {
                prefs[key] = value;
            },
            clearPref: (key: string) => {
                delete prefs[key];
            },
        },
        "../utils/locale": { getString: translate },
        "../../package.json": { version },
        "./pdf2zhFileProcessor": {
            FileProcessor: {
                getInstance: () => ({
                    processBatch: async (
                        tasks: Parameters<typeof helper.processSingleFile>[0][],
                    ) => {
                        calls.batch++;
                        if (glossary) {
                            for (const task of tasks)
                                await helper.processSingleFile(task);
                        }
                        return {
                            total: tasks.length,
                            succeeded: tasks.length,
                            failed: 0,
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
        "./omniPaper": omni,
        "./wenyiConfig": wenyi,
        "./errorCatalog": {
            errorDialogSummary,
            presentableError: (message: string) => message,
        },
        "./pdf2zhGlossary": {
            readGlossaryFile: async () => "source,target\nattention,注意力\n",
        },
        "./pdf2zhWenyiSupport": { supportsWenyi: () => true },
        "./pdf2zhTypes": {
            PDFType: {
                MONO: "mono",
                BILINGUAL: "bilingual",
                DUAL: "dual",
                MONO_CUT: "mono-cut",
                DUAL_CUT: "dual-cut",
                CROP_COMPARE: "crop-compare",
                COMPARE: "compare",
                ORIGIN_CUT: "origin-cut",
                ORIGIN: "origin",
                UNKNOWN: "unknown",
            },
        },
        "./preferenceScript": { loadLLMApisFromPrefs: () => {} },
        "./pdf2zhServerErrors": serverErrors,
        axios: {
            default: {
                get: async (url: string) => {
                    if (url.endsWith("/health")) calls.health++;
                    return get(url);
                },
            },
        },
    };
    const context = {
        addon: {
            data: { alive: true, llmApis: { map: new Map<string, any>() } },
        },
        exports: {} as Record<string, any>,
        require: (name: string) => {
            assert.ok(name in dependencies, `Unmocked dependency: ${name}`);
            return dependencies[name];
        },
        IOUtils: {
            read: async () => localFile.bytes,
            remove: async (path: string) => {
                localFile.removed.push(path);
            },
        },
        Error,
        TypeError,
        setTimeout,
        fetch: async (_url: string, options: RequestInit) => {
            calls.posts++;
            return fetchImpl?.(options);
        },
        PathUtils: { filename: () => "paper.pdf" },
        Date: { now: () => now },
        Zotero: {
            getMainWindow: () => ({
                confirm: () => assert.fail("Unexpected confirmation"),
            }),
            Promise: {
                delay: async (ms: number) => {
                    now += ms;
                },
            },
        },
        ztoolkit: {
            log: (...args: unknown[]) => logs.push(args),
            ProgressWindow: class {
                createLine(line: { text: string; type: string }) {
                    notices.push(line);
                    return this;
                }
                show() {}
            },
            getGlobal: (key: string) =>
                key === "alert"
                    ? (message: string) => alerts.push(message)
                    : { getSelectedItems: () => selectedItems },
        },
    };
    runInNewContext(source, context);
    const helper = context.exports.PDF2zhHelperFactory;
    const readServerConfig = helper.getServerConfig;
    helper.getServerConfig = () => ({
        serverUrl: "http://localhost:8890/",
        engine: "pdf2zh_next",
        mono: "true",
    });
    const validatePDFAttachment = helper.validatePDFAttachment.bind(helper);
    helper.validatePDFAttachment = async (attachment: { id: number }) => ({
        attachment,
        filepath: "/tmp/paper.pdf",
    });
    helper.getFileType = () => "origin";
    helper.getOperationValidationError = () => null;
    const getActiveLLMApiConfig = helper.getActiveLLMApiConfig;
    helper.getActiveLLMApiConfig = () => null;
    const handleResponse = helper.handleResponse.bind(helper);
    helper.handleResponse = async () => {};
    helper.prepareFileData = async () => {
        calls.files++;
        return { fileName: "paper.pdf", base64: "test-pdf" };
    };
    return {
        context,
        helper,
        readServerConfig,
        prefs,
        alerts,
        logs,
        notices,
        calls,
        handleResponse,
        getActiveLLMApiConfig,
        validatePDFAttachment,
        selectedItems,
        localFile,
        apis: context.addon.data.llmApis.map,
    };
}

test("Server off: one popup for a batch, no PDF read or translation POST", async () => {
    const { helper, calls, alerts } = harness(async () => {
        throw new TypeError("NetworkError when attempting to fetch resource.");
    });
    await helper.processWorker("translate");
    assert.deepEqual(calls, { batch: 0, files: 0, posts: 0, health: 1 });
    assert.equal(alerts.length, 1);
    assert.match(alerts[0], /server-error-unreachable-help/);
    assert.match(alerts[0], /server-error-phase-check/);
});

test("automatic term extraction is opt-in and only saves results when enabled", () => {
    const { readServerConfig, prefs } = harness(async () => ({}));
    runInNewContext(
        readFileSync(new URL("../addon/prefs.js", import.meta.url), "utf8"),
        {
            pref: (key: string, value: unknown) => {
                prefs[key.replace("__prefsPrefix__.", "")] = value;
            },
        },
    );
    assert.equal(prefs.disableGlossary, true);
    assert.equal(prefs.saveGlossary, false);
    prefs.saveGlossary = true;
    for (const input of [true, undefined, "", "true", false, "false"]) {
        prefs.disableGlossary = input;
        const config = readServerConfig();
        const optIn = input === false || input === "false";
        assert.equal(config.disableGlossary, String(!optIn));
        assert.equal(config.saveGlossary, String(optIn));
        assert.equal(prefs.saveGlossary, true);
    }
});

test("custom glossary is included in translation requests only on a supporting Server", async () => {
    const bodies: Record<string, unknown>[] = [];
    const connected = harness(
        async () => ({
            status: 200,
            data: {
                ...serverHealth,
                supportsGlossaryUpload: true,
            },
        }),
        async (options) => {
            bodies.push(JSON.parse(String(options.body)));
            return {
                ok: true,
                status: 200,
                text: async () => '{"status":"success"}',
            };
        },
        "source,target\nattention,注意力\n",
    );
    connected.prefs.disableGlossary = true;
    const baseConfig = connected.helper.getServerConfig();
    connected.helper.getServerConfig = () => ({
        ...connected.readServerConfig(),
        ...baseConfig,
    });
    await connected.helper.processWorker("translate");
    assert.equal(bodies.length, 3);
    assert.equal(connected.calls.health, 1);
    for (const body of bodies) {
        // 新流程: glossaryCsv pref 里存的就是选取时读入的内容,
        // 请求体原样携带, 全程不读磁盘。
        assert.equal(body.glossaryCsv, "source,target\nattention,注意力\n");
        assert.equal(body.disableGlossary, "true");
    }
    bodies.length = 0;
    await connected.helper.processWorker("crop");
    assert.equal(bodies.length, 3);
    assert.ok(bodies.every((body) => !("glossaryCsv" in body)));

    const old = harness(
        async () => ({
            status: 200,
            data: { ...serverHealth, version: "4.1.7" },
        }),
        undefined,
        "source,target\nattention,注意力\n",
    );
    await old.helper.processWorker("translate");
    assert.equal(old.calls.posts, 0);
    assert.match(old.alerts[0], /glossary-error-server/);
});

test("selecting a parent and its PDF submits the attachment once and keeps distinct same-name attachments", async () => {
    const submitted: number[] = [];
    const { helper, selectedItems, validatePDFAttachment, calls } = harness(
        async () => ({
            status: 200,
            data: {
                ...serverHealth,
                supportsGlossaryUpload: true,
            },
        }),
        async () => ({
            ok: true,
            text: async () => '{"status":"success","fileList":["out.pdf"]}',
        }),
        "source,target\na,b",
    );
    const attachment = (id: number) => ({
        id,
        isAttachment: () => true,
        getFilePath: () => "/tmp/paper.pdf",
    });
    const first = attachment(11);
    const second = attachment(12);
    const parent = {
        id: 10,
        isAttachment: () => false,
        isRegularItem: () => true,
        getBestAttachment: async () => first,
    };
    selectedItems.splice(0, selectedItems.length, parent, first, second);
    helper.validatePDFAttachment = validatePDFAttachment;
    helper.safeExists = async () => true;
    helper.prepareFileData = async (item: { id: number }) => {
        submitted.push(item.id);
        return { fileName: "paper.pdf", base64: "test-pdf" };
    };
    await helper.processWorker("translate");
    assert.deepEqual(submitted, [11, 12]);
    assert.equal(calls.posts, 2);
});

test("overlapping menu actions submit each queued attachment once, including through preflight", async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
        release = resolve;
    });
    let ready!: () => void;
    const started = new Promise<void>((resolve) => {
        ready = resolve;
    });
    let first = true;
    const { helper, calls, selectedItems } = harness(
        async () => {
            if (first) {
                first = false;
                ready();
                await gate;
            }
            return {
                status: 200,
                data: { ...serverHealth, supportsGlossaryUpload: true },
            };
        },
        async () => ({
            ok: true,
            text: async () => '{"status":"success","fileList":["out.pdf"]}',
        }),
        "source,target\na,b",
    );
    selectedItems.splice(0, selectedItems.length, { id: 1 }, { id: 2 });
    const firstRun = helper.processWorker("translate");
    await started;
    selectedItems.splice(0, selectedItems.length, { id: 2 }, { id: 3 });
    await helper.processWorker("translate");
    release();
    await firstRun;
    assert.equal(calls.posts, 3);
    await helper.processWorker("translate");
    assert.equal(calls.posts, 5, "allow explicit translation after completion");
});

test("failed preflight releases reservations for an explicit retry", async () => {
    let offline = true;
    const { helper, calls } = harness(async () => {
        if (offline) throw new TypeError("NetworkError");
        return { status: 200, data: serverHealth };
    });
    await helper.processWorker("translate");
    offline = false;
    await helper.processWorker("translate");
    assert.equal(calls.batch, 1);
});

test("invalid translation output choices stop the whole batch before preflight, but cropping needs no translation output selection", async () => {
    const { helper, alerts, calls } = harness(async () => ({
        status: 200,
        data: serverHealth,
    }));
    const config = {
        engine: "pdf2zh",
        serverUrl: "http://localhost:8890",
        babeldoc: "true",
        compare: "false",
    };
    helper.getServerConfig = () => config;
    await helper.processWorker("translate");
    assert.deepEqual(alerts, ["operation-error-no-output-selected"]);
    config.compare = "true";
    await helper.processWorker("translate");
    assert.deepEqual(alerts, ["operation-error-no-output-selected"]);
    assert.equal(calls.batch, 1);
    assert.equal(calls.health, 1);
    await helper.processWorker("crop");
    assert.equal(calls.batch, 2);
});

test("pdf2zh BabelDOC can request a side-by-side comparison", async () => {
    const { helper, alerts, calls, selectedItems } = harness(async () => ({
        status: 200,
        data: serverHealth,
    }));
    selectedItems.splice(0, selectedItems.length, { id: 1 });
    helper.getServerConfig = () => ({
        engine: "pdf2zh",
        serverUrl: "http://localhost:8890",
        babeldoc: "true",
        compare: "true",
    });
    await helper.processWorker("compare");
    assert.deepEqual(alerts, []);
    assert.equal(calls.batch, 1);
    helper.getFileType = () => "dual";
    await helper.processWorker("compare");
    assert.deepEqual(alerts, []);
    assert.equal(calls.batch, 2);
});

test("a mixed batch counts cancelled, failed and successful files separately and continues in order", async () => {
    const processed: string[] = [];
    const context = {
        exports: {} as Record<string, any>,
        require(name: string) {
            assert.equal(name, "./pdf2zhHelper");
            return {
                PDF2zhHelperFactory: {
                    async processSingleFile(task: { fileName: string }) {
                        processed.push(task.fileName);
                        if (task.fileName === "cancel.pdf") return "cancelled";
                        if (task.fileName === "fail.pdf")
                            throw new Error("failed");
                    },
                },
            };
        },
    };
    runInNewContext(moduleSource("pdf2zhFileProcessor.ts"), context);
    const processor = context.exports.FileProcessor.getInstance();
    let completed;
    processor.addEventListener((name: string, result: unknown) => {
        if (name === "batchCompleted") completed = result;
    });
    const names = ["cancel.pdf", "fail.pdf", "ok.pdf"];
    const result = await processor.processBatch(
        names.map((fileName) => ({ fileName })),
    );
    assert.deepEqual(processed, names);
    assert.deepEqual(
        { ...result },
        { total: 3, succeeded: 1, failed: 1, cancelled: 1 },
    );
    assert.equal(completed, result);
});

test("cancellation in either task list ends polling without an import or error alert", async () => {
    for (const fromHistory of [true, false]) {
        const record = {
            taskId: "t1",
            status: fromHistory ? "cancelled" : "已取消",
            finished: true,
        };
        const { helper, alerts } = harness(
            async (url) => ({
                status: 200,
                data: url.endsWith("/history")
                    ? { history: [record] }
                    : { tasks: fromHistory ? [] : [record] },
            }),
            async () => ({
                ok: true,
                text: async () => '{"status":"accepted","taskId":"t1"}',
            }),
        );
        helper.handleResponse = () =>
            assert.fail("cancelled task imported files");
        const phases: string[] = [];
        const result = await helper.processSingleFile(
            {
                fileName: "paper.pdf",
                item: {},
                config: helper.getServerConfig(),
                endpoint: "translate",
            },
            ({ phase }: { phase: string }) => phases.push(phase),
        );
        assert.equal(result, "cancelled");
        assert.deepEqual(phases, ["submitting", "accepted", "file-cancelled"]);
        assert.deepEqual(alerts, []);
    }
});

test("an unrelated service cannot receive the selected PDFs", async () => {
    const { helper, calls, alerts } = harness(async () => ({
        status: 200,
        data: "<html>Login</html>",
    }));
    await helper.processWorker("translate");
    assert.equal(calls.batch, 0);
    assert.equal(calls.posts, 0);
    assert.match(alerts[0], /server-error-unexpected-response/);
});

test("a healthy Server is checked only once before starting the batch", async () => {
    const { helper, calls, alerts } = harness(async () => ({
        status: 200,
        data: { ...serverHealth, version: "4.1.7" },
    }));
    await helper.processWorker("translate");
    assert.equal(calls.health, 1);
    assert.equal(calls.batch, 1);
    assert.equal(alerts.length, 0);
});

test("disconnect during submission shows uncertain-submission guidance, without resubmitting", async () => {
    const { helper, calls, alerts } = harness(
        async () => ({}),
        async () => {
            throw new TypeError("Failed to fetch");
        },
    );
    await assert.rejects(
        helper.processSingleFile({
            fileName: "paper.pdf",
            item: {},
            config: helper.getServerConfig(),
            endpoint: "translate",
        }),
    );
    assert.equal(calls.posts, 1);
    assert.equal(alerts.length, 1);
    assert.match(alerts[0], /server-error-phase-submit/);
    assert.match(alerts[0], /server-error-unreachable-help/);
});

test("a real Server's provider error retains its original explanation", async () => {
    const { helper, alerts } = harness(
        async () => ({}),
        async () => ({
            ok: false,
            status: 500,
            text: async () =>
                JSON.stringify({
                    status: "error",
                    message: "Invalid API key for translation provider",
                }),
        }),
    );
    await assert.rejects(
        helper.processSingleFile({
            fileName: "paper.pdf",
            item: {},
            config: helper.getServerConfig(),
            endpoint: "translate",
        }),
        /Invalid API key/,
    );
    assert.match(alerts[0], /Invalid API key/);
    assert.doesNotMatch(alerts[0], /server-error-unreachable/);
});

test("repeated polling failures stop waiting and preserve the submitted-task context", async () => {
    let checks = 0;
    const { helper, calls } = harness(async () => {
        checks++;
        throw { code: "ETIMEDOUT", message: "timeout" };
    });
    await assert.rejects(
        helper.waitForAcceptedTask(helper.getServerConfig(), "task-1"),
        (error: unknown) => {
            assert.ok(error instanceof serverErrors.ServerRequestError);
            assert.equal(error.phase, "poll");
            return true;
        },
    );
    assert.equal(checks, 3);
    assert.equal(calls.posts, 0);
});

test("rate limiting stays in progress until the same task delivers its file", async () => {
    const retryNotice = "SiliconFlowFree HTTP 429 · 120 s";
    const updates: string[] = [];
    let polls = 0;
    const { helper, calls } = harness(async () => {
        const task =
            ++polls === 1
                ? { status: "running", retryNotice, progress: 0 }
                : { status: "success", finished: true, fileList: ["done.pdf"] };
        return { status: 200, data: { tasks: [{ taskId: "retry", ...task }] } };
    });
    const result = await helper.waitForAcceptedTask(
        helper.getServerConfig(),
        "retry",
        ({ message }: { message: string }) => updates.push(message),
    );
    assert.deepEqual(updates, [retryNotice + " engine-retrying"]);
    assert.equal(result.status, "success");
    assert.equal(polls, 2);
    assert.equal(calls.posts, 0);
});

test("one interrupted poll recovers without losing or resubmitting the task", async () => {
    let checks = 0;
    const { helper, calls } = harness(async () => {
        if (++checks === 1) throw new TypeError("Failed to fetch");
        return {
            status: 200,
            data: {
                tasks: [
                    {
                        taskId: "task-1",
                        finished: true,
                        status: "success",
                        fileList: ["done.pdf"],
                    },
                ],
            },
        };
    });
    const result = await helper.waitForAcceptedTask(
        helper.getServerConfig(),
        "task-1",
    );
    assert.equal(result.status, "success");
    assert.equal(checks, 2);
    assert.equal(calls.posts, 0);
});

test("an accepted task missing from both lists stops after a grace period without resubmission", async () => {
    let checks = 0;
    const { helper, calls } = harness(
        async (url) => {
            if (url.endsWith("/tasks")) checks++;
            return { status: 200, data: { tasks: [], history: [] } };
        },
        async () => ({
            ok: true,
            text: async () => '{"status":"accepted","taskId":"gone"}',
        }),
    );
    await assert.rejects(
        helper.sendRequest(
            { fileName: "paper.pdf", base64: "fixture" },
            helper.getServerConfig(),
            "translate",
        ),
        /operation-error-task-missing/,
    );
    assert.equal(checks, 21);
    assert.equal(calls.posts, 1);
});

test("an active task or a failed read breaks a streak of missing task records", async () => {
    let checks = 0;
    const { helper } = harness(async (url) => {
        if (url.endsWith("/tasks")) {
            checks++;
            const tasks =
                checks === 18 ? [{ taskId: "t", status: "running" }] : [];
            return { status: 200, data: { tasks } };
        }
        if (checks === 35) throw new Error("NetworkError");
        const history =
            checks === 52
                ? [{ taskId: "t", status: "success", fileList: ["done.pdf"] }]
                : [];
        return { status: 200, data: { history } };
    });
    const result = await helper.waitForAcceptedTask(
        helper.getServerConfig(),
        "t",
    );
    assert.equal(result.fileList[0], "done.pdf");
});

test("older Servers can still provide completed tasks through history", async () => {
    let checks = 0;
    const { helper } = harness(async (url) =>
        url.endsWith("/tasks")
            ? { status: 404, data: {} }
            : {
                  status: 200,
                  data: {
                      history:
                          ++checks <= 30
                              ? []
                              : [
                                    {
                                        taskId: "task-1",
                                        finished: true,
                                        status: "success",
                                        fileList: ["done.pdf"],
                                    },
                                ],
                  },
              },
    );
    const result = await helper.waitForAcceptedTask(
        helper.getServerConfig(),
        "task-1",
    );
    assert.equal(result.status, "success");
});

test("a cancelled POST is terminal even if the Server uses HTTP 499", async () => {
    for (const status of [200, 499]) {
        const { helper, calls } = harness(
            async () => assert.fail("cancelled tasks must not poll"),
            async () => ({
                status,
                ok: status === 200,
                text: async () => '{"status":"cancelled","taskId":"t"}',
            }),
        );
        const result = await helper.sendRequest(
            { fileName: "paper.pdf", base64: "test" },
            helper.getServerConfig(),
            "translate",
        );
        assert.equal(result.status, "cancelled");
        assert.equal(calls.posts, 1);
    }
});

test("path-only and split history records preserve the actual result filenames and local fallback", async () => {
    const { helper, handleResponse } = harness(async () => ({}));
    const config = helper.getServerConfig();
    const received: string[][] = [];
    helper.fetchAndAttachPDF = async ({ fileName, localPath }: any) => {
        received.push([fileName, localPath]);
    };
    const folder = "C:\\Output\\";
    const first = "job-" + "1".repeat(32) + ".paper%2F.zh.mono.pdf";
    const second = "paper.dual.pdf";
    const record = {
        taskId: "t",
        status: "完成",
        filePaths: [folder + first, "/out/" + second],
    };
    await handleResponse(helper.completedTaskPayload(record, "t"), {}, config);
    await handleResponse(
        helper.completedTaskPayload(
            {
                ...record,
                fileList: [second, first, second],
                result: { status: "success" },
            },
            "t",
        ),
        {},
        config,
    );
    assert.deepEqual(received, [
        [first, folder + first],
        [second, "/out/" + second],
        [second, "/out/" + second],
        [first, folder + first],
    ]);
});

test("Windows output names survive HTTP and import, and reader failures never repeat imports", async () => {
    const { context, helper, handleResponse } = harness(async () => ({}));
    const folder = "D:\\zotero-pdf2zh\\server\\translated\\";
    const files = ["mono", "dual"].map(
        (type) => "Example 等 - 2019 - Case report.zh-CN." + type + ".pdf",
    );
    const requests: string[] = [],
        imports: string[] = [];
    const env = context as any;
    env.fetch = async (url: string) => {
        requests.push(url);
        return new Response("%PDF-1.7 test body\n%%EOF");
    };
    env.Zotero.File = { getValidFileName: (s: string) => s };
    env.Zotero.Attachments = {
        importFromFile: async ({ fileBaseName, file }: any) => {
            assert.equal(file, "/tmp/transfer.pdf");
            imports.push(fileBaseName);
            return { id: imports.length };
        },
    };
    env.Zotero.Reader = {
        open: async (id: number) => {
            if (id === 2) throw Error("viewer unavailable");
        },
    };
    helper.getPDFOptions = () => ({ openAfterProcess: true });
    helper.writeTempPdf = async () => "/tmp/transfer.pdf";
    const item = { id: 11, isAttachment: () => false, getField: () => "" };
    const payload = helper.completedTaskPayload(
        {
            taskId: "t",
            status: "完成",
            fileList: files,
            filePaths: files.map((f) => folder + f),
        },
        "t",
    );
    const detail = await handleResponse(
        payload,
        item,
        helper.getServerConfig(),
    );
    assert.deepEqual(
        requests,
        files.map(
            (f) =>
                "http://localhost:8890/translatedFile/" + encodeURIComponent(f),
        ),
    );
    assert.deepEqual(
        imports,
        files.map((f) => f.slice(0, -4)),
    );
    assert.match(
        detail,
        /operation-reader-opened.*"count":1.*operation-reader-failed.*"count":1/,
    );
});

test("download retries never repeat Zotero imports or try an unrelated local result", async () => {
    const { helper, localFile } = harness(async () => ({}));
    helper.RETRY_DELAY = 0;
    let imports = 0;
    let downloads = 0;
    const bytes = new TextEncoder().encode("%PDF-1.7 test body\n%%EOF");
    localFile.bytes = bytes;
    helper.downloadTranslatedFile = async () => {
        if (++downloads === 1) throw new Error("interrupted");
        return bytes;
    };
    helper.writeTempPdf = async () => "/tmp/test.pdf";
    helper.safeExists = async () => true;
    helper.addAttachment = async () => {
        imports++;
        throw new Error("import result unknown");
    };
    await assert.rejects(
        helper.fetchAndAttachPDF({
            fileName: "result.pdf",
            localPath: "/output/result.pdf",
            config: helper.getServerConfig(),
            options: {},
            attachKeys: new Set(),
        }),
        /operation-error-import-file/,
    );
    assert.equal(imports, 1);
    assert.equal(downloads, 2);
    assert.deepEqual(localFile.removed, ["/tmp/test.pdf"]);
    assert.equal(
        helper.localPathCandidates("one.pdf", "/out/two.pdf").length,
        0,
    );
});

test("task logs omit provider URLs, credentials and complete task records", async () => {
    const { helper, logs } = harness(
        async () => ({
            status: 200,
            data: {
                tasks: [
                    {
                        taskId: "test-id",
                        status: "failed",
                        error: "unavailable",
                        config: { nested: "private-task-data" },
                    },
                ],
            },
        }),
        async () => ({
            ok: true,
            text: async () => '{"status":"accepted","taskId":"test-id"}',
        }),
    );
    helper.getActiveLLMApiConfig = () => ({
        service: "openai",
        apiUrl: "https://example.test/v1?key=sensitive-value",
        apiKey: "secret-api-key",
    });
    await assert.rejects(
        helper.sendRequest(
            { fileName: "paper.pdf", base64: "fixture" },
            helper.getServerConfig(),
            "translate",
        ),
        /unavailable/,
    );
    assert.doesNotMatch(
        JSON.stringify(logs),
        /private-task-data|sensitive-value|secret-api-key/,
    );
});

test("custom provider snapshots replace the selected configuration, including removed fields", () => {
    const { getActiveLLMApiConfig, apis } = harness(async () => ({}));
    const active = {
        service: "Lab Gateway",
        apiType: "openai-compatible",
        activate: true,
        apiKey: "test-only",
        apiUrl: "https://example.test/v1",
        model: "test-model",
        extraData: { one: 1, two: 2, three: 3, four: 4, five: 5 },
    };
    apis.set("lab", active);
    assert.equal(
        Object.keys(getActiveLLMApiConfig("Lab Gateway").extraData).length,
        5,
    );
    apis.set("lab", { ...active, extraData: { one: false, two: 0 } });
    const snapshot = getActiveLLMApiConfig("Lab Gateway");
    assert.equal(snapshot.configMode, "replace");
    assert.equal(snapshot.apiType, "openai-compatible");
    assert.deepEqual(snapshot.extraData, { one: false, two: 0 });
});

test("SiliconFlow defaults apply to existing profiles without mutating them or other engines", async () => {
    const submitted: any[] = [];
    const { helper } = harness(
        async () => ({
            status: 200,
            data: { ...serverHealth, customServices: true },
        }),
        async (options) => {
            submitted.push(JSON.parse(String(options.body)));
            return { ok: true, text: async () => '{"status":"success"}' };
        },
    );
    async function send(
        extraData: object,
        service = "silicon",
        engine = "pdf2zh_next",
        apiType?: string,
    ) {
        helper.getActiveLLMApiConfig = () => ({
            service,
            apiType,
            model: "deepseek-ai/DeepSeek-V3.2",
            extraData,
        });
        await helper.sendRequest(
            { fileName: "paper.pdf", base64: "offline-fixture" },
            {
                ...helper.getServerConfig(),
                engine,
                service,
                next_service: service,
            },
            "translate",
        );
        return submitted.pop().llm_api.extraData;
    }
    const saved = Object.freeze({ siliconflow_enable_json_mode: "true" });
    const off = {
        siliconflow_enable_thinking: "false",
        siliconflow_send_enable_thinking_param: "true",
    };
    assert.deepEqual(await send(saved), { ...saved, ...off });
    assert.deepEqual(await send({ siliconflow_enable_thinking: "" }), off);
    assert.deepEqual(await send({ siliconflow_enable_thinking: true }), {
        ...off,
        siliconflow_enable_thinking: true,
    });
    assert.deepEqual(
        await send({ siliconflow_send_enable_thinking_param: false }),
        {
            ...off,
            siliconflow_send_enable_thinking_param: false,
        },
    );
    assert.deepEqual(await send(off, "silicon", "pdf2zh"), {});
    assert.deepEqual(await send({}, "siliconflowfree"), {});
    assert.deepEqual(
        await send({}, "siliconflow", "pdf2zh_next", "openai-compatible"),
        {},
    );
});

test("Hybrid incomplete results notify once per document without reporting a failed job", () => {
    const { helper, notices } = harness(async () => ({}));
    for (let i = 0; i < 2; i++) {
        helper.notifyServerWarnings(
            {
                warnings: [
                    "Hybrid Free 有部分请求未取得有效译文，请检查文件中是否有段落保留原文。",
                ],
            },
            helper.getServerConfig(),
        );
    }
    assert.equal(notices.length, 2);
    assert.ok(
        notices.every(
            (n) => n.text === "hybrid-check-result" && n.type === "default",
        ),
    );
});

test("Hybrid Free respects persistent switches across a batch without prompts", async () => {
    const submitted: any[] = [];
    const { helper, prefs } = harness(
        async () => ({
            status: 200,
            data: {
                ...serverHealth,
                chatProviders: ["hybrid-free"],
                hybridPool: ["hymt", "glmFlash"],
            },
        }),
        async ({ body }) => {
            submitted.push(JSON.parse(String(body)));
            return { ok: true, text: async () => '{"status":"success"}' };
        },
    );
    prefs.poolAskLocal = prefs.poolAskFlash = true;
    prefs.poolEnableLocal = prefs.poolEnableFlash = true;
    prefs.hymtQps = 2;
    prefs.hymtPoolSize = 3;
    let reads = 0;
    helper.getActiveLLMApiConfig = (id: string) => {
        if (id !== "zhipu") return null;
        reads++;
        return { apiKey: "fixture" };
    };
    const submit = async (fileName: string) => {
        await helper.sendRequest(
            { fileName, base64: "fixture" },
            {
                ...helper.getServerConfig(),
                serverUrl: "http://127.0.0.1:8890",
                engine: "pdf2zh_next",
                next_service: "hybrid-free",
                hybridPool: { apiKey: "stale" },
            },
            "translate",
        );
    };
    await submit("first.pdf");
    await submit("second.pdf");
    prefs.poolEnableFlash = false;
    await submit("local.pdf");
    prefs.poolEnableLocal = false;
    prefs.poolEnableFlash = true;
    await submit("flash.pdf");
    prefs.poolEnableFlash = false;
    await submit("legacy.pdf");
    assert.deepEqual(
        submitted.map((body) => body.hybridPool),
        [
            {
                hymt: true,
                qps: "2",
                poolSize: "3",
                glmFlash: true,
                apiKey: "fixture",
            },
            {
                hymt: true,
                qps: "2",
                poolSize: "3",
                glmFlash: true,
                apiKey: "fixture",
            },
            { hymt: true, qps: "2", poolSize: "3" },
            { glmFlash: true, apiKey: "fixture" },
            undefined,
        ],
    );
    assert.equal(reads, 3);
});

test("Hybrid Free ignores old GLM opt-ins and sends no key or glossary", async () => {
    for (const enabled of [true, false]) {
        const submitted: any[] = [];
        const { helper, prefs } = harness(
            async () => ({
                status: 200,
                data: {
                    ...serverHealth,
                    chatProviders: enabled ? ["hybrid-free"] : [],
                },
            }),
            async ({ body }) => {
                submitted.push(JSON.parse(String(body)));
                return { ok: true, text: async () => '{"status":"success"}' };
            },
        );
        prefs.hybridUseGLM = true;
        helper.getActiveLLMApiConfig = (service: string) => {
            assert.notEqual(service, "zhipu");
            return null;
        };
        const send = helper.sendRequest(
            { fileName: "paper.pdf", base64: "offline-fixture" },
            {
                ...helper.getServerConfig(),
                engine: "pdf2zh_next",
                next_service: "hybrid-free",
                llm_api: { apiKey: "private" },
                glossaryCsv: "hidden",
            },
            "translate",
        );
        if (!enabled) {
            await assert.rejects(send, /chat-provider-server-required/);
            assert.equal(submitted.length, 0);
        } else {
            await send;
            assert.equal(submitted[0].next_service, "hybrid-free");
            assert.equal(submitted[0].llm_api, undefined);
            assert.equal(submitted[0].glossaryCsv, undefined);
            assert.equal(submitted[0].disableGlossary, "true");
        }
    }
});

test("Hy-MT3 warnings remain visible on each successful PDF", () => {
    const { helper, notices } = harness(async () => ({}));
    for (let i = 0; i < 2; i++) {
        helper.notifyServerWarnings(
            { warnings: ["[HYMT_PARTIAL] Local inference failed"] },
            helper.getServerConfig(),
        );
    }
    assert.equal(notices.length, 2);
    assert.ok(
        notices.every((n) => n.text === "hymt-partial" && n.type === "default"),
    );
});

test("Every PDF kept after memory protection has a localized warning", () => {
    const { helper, notices } = harness(async () => ({}));
    for (let i = 0; i < 2; i++) {
        helper.notifyServerWarnings(
            { warnings: ["[HYMT_MEMORY] Low RAM stopped Hy-MT3. PDF kept."] },
            helper.getServerConfig(),
        );
    }
    assert.equal(notices.length, 2);
    assert.ok(
        notices.every(
            (n) => n.text === "hymt-partial-memory" && n.type === "default",
        ),
    );
});

test("Local Hy-MT3 checks the Server first, keeps the CSV and never reads a cloud key", async () => {
    for (const enabled of [true, false]) {
        const submitted: any[] = [];
        const { helper, prefs } = harness(
            async () => ({
                status: 200,
                data: {
                    ...serverHealth,
                    chatProviders: enabled ? ["hymt-local"] : [],
                },
            }),
            async ({ body }) => {
                submitted.push(JSON.parse(String(body)));
                return { ok: true, text: async () => '{"status":"success"}' };
            },
        );
        prefs.hymtQps = 5;
        prefs.hymtPoolSize = 16;
        helper.getActiveLLMApiConfig = () => {
            assert.fail("local jobs must not look up saved API keys");
        };
        const send = helper.sendRequest(
            { fileName: "paper.pdf", base64: "offline-fixture" },
            {
                ...helper.getServerConfig(),
                engine: "pdf2zh_next",
                next_service: "hymt-local",
                llm_api: { apiKey: "private" },
                glossaryCsv: "hidden",
            },
            "translate",
        );
        if (!enabled) {
            await assert.rejects(send, /hymt-required/);
            assert.equal(submitted.length, 0);
        } else {
            await send;
            assert.equal(submitted[0].next_service, "hymt-local");
            assert.equal(submitted[0].llm_api, undefined);
            assert.equal(submitted[0].glossaryCsv, "hidden");
            assert.equal(submitted[0].qps, "5");
            assert.equal(submitted[0].poolSize, "16");
            assert.equal(submitted[0].disableGlossary, "true");
        }
    }
});

test("both Bing aliases require the matching Edge hook before upload", async () => {
    for (const engine of ["pdf2zh_next", "pdf2zh"]) {
        for (const supported of [false, true]) {
            const submitted: string[] = [];
            const next = engine === "pdf2zh_next";
            const key = next ? "next_service" : "service";
            const { helper } = harness(
                async () => ({
                    status: 200,
                    data: {
                        ...serverHealth,
                        bingEdge: next ? supported : !supported,
                        bingEdgeLegacy: next ? !supported : supported,
                    },
                }),
                async ({ body }) => {
                    submitted.push(JSON.parse(String(body))[key]);
                    return {
                        ok: true,
                        text: async () => '{"status":"success"}',
                    };
                },
            );
            for (const service of ["bing", "bing-edge"]) {
                const config = {
                    ...helper.getServerConfig(),
                    engine,
                    [key]: service,
                };
                const send = helper.sendRequest(
                    { fileName: "paper.pdf", base64: "offline-fixture" },
                    config,
                    "translate",
                );
                if (supported) await send;
                else await assert.rejects(send, /bing-edge-server-required/);
                assert.equal(config[key], service);
            }
            const wire = next ? "bing-edge" : "bing";
            assert.deepEqual(submitted, supported ? [wire, wire] : []);
        }
    }
});

test("custom providers are blocked before translation on old Servers and submitted to capable ones", async () => {
    for (const supported of [false, true]) {
        const submitted: any[] = [];
        const { helper } = harness(
            async () => ({
                status: 200,
                data: {
                    status: "ok",
                    version: "4.1.8",
                    customServices: supported,
                },
            }),
            async (options) => {
                submitted.push(JSON.parse(String(options.body)));
                return { ok: true, text: async () => '{"status":"success"}' };
            },
        );
        helper.getActiveLLMApiConfig = () => ({
            service: "Lab Gateway",
            apiType: "openai-compatible",
            configMode: "replace",
            apiKey: "test-only",
            apiUrl: "https://example.test/v1",
            model: "test-model",
            extraData: {},
        });
        const send = () =>
            helper.sendRequest(
                { fileName: "paper.pdf", base64: "offline-fixture" },
                { ...helper.getServerConfig(), next_service: "Lab Gateway" },
                "translate",
            );
        if (supported) {
            await send();
            assert.equal(submitted.length, 1);
            assert.equal(submitted[0].llm_api.configMode, "replace");
        } else {
            await assert.rejects(send(), /custom-service-server-required/);
            assert.equal(submitted.length, 0);
        }
    }
});

test("local attachment fallback validates PDF bytes before importing into Zotero", async () => {
    const { helper, localFile } = harness(async () => ({}));
    let writes = 0;
    let imports = 0;
    helper.safeExists = async () => true;
    helper.writeTempPdf = async () => {
        writes++;
        return "/tmp/test.pdf";
    };
    helper.addAttachment = async () => {
        imports++;
        return true;
    };
    const params = {
        localPath: "/output/result.pdf",
        fileName: "result.pdf",
        item: {},
        config: helper.getServerConfig(),
        options: {},
        type: "mono",
        attachKeys: new Set(),
    };
    for (const data of [
        "",
        "<html>Gateway error</html>",
        "%PDF-1.7 truncated",
    ]) {
        localFile.bytes = new TextEncoder().encode(data);
        await assert.rejects(
            helper.attachFromLocalPath(params),
            /不是完整 PDF/,
        );
    }
    assert.equal(writes, 0);
    assert.equal(imports, 0);
    localFile.bytes = new TextEncoder().encode("%PDF-1.7 test body\n%%EOF");
    assert.equal(await helper.attachFromLocalPath(params), true);
    assert.equal(imports, 1);
    assert.deepEqual(localFile.removed, ["/tmp/test.pdf"]);
});

test("a capability-check outage is reported before sending the PDF", async () => {
    const { helper, calls } = harness(async () => ({ status: 503, data: {} }));
    await assert.rejects(
        helper.sendRequest(
            { fileName: "paper.pdf", base64: "offline-fixture" },
            { ...helper.getServerConfig(), skipReferences: "true" },
            "translate",
        ),
        (error: unknown) => {
            assert.ok(error instanceof serverErrors.ServerRequestError);
            assert.equal(error.phase, "check");
            assert.equal(error.status, 503);
            return true;
        },
    );
    assert.equal(calls.posts, 0);
});

test("missing and non-PDF attachments produce different preparation messages", async () => {
    const { helper, validatePDFAttachment } = harness(async () => ({}));
    const item = {};
    helper.getAttachmentItem = async () => false;
    await assert.rejects(
        validatePDFAttachment(item),
        /operation-error-no-attachment/,
    );
    helper.getAttachmentItem = async () => ({ getFilePath: () => false });
    await assert.rejects(
        validatePDFAttachment(item),
        /operation-error-source-missing/,
    );
    helper.getAttachmentItem = async () => ({
        getFilePath: () => "/tmp/notes.html",
    });
    await assert.rejects(
        validatePDFAttachment(item),
        /operation-error-not-pdf/,
    );
});

test("a JSON proxy response still explains an upload-size rejection", async () => {
    const { helper, alerts } = harness(
        async () => ({}),
        async () => ({
            ok: false,
            status: 413,
            text: async () =>
                '{"status":"error","message":"Request Entity Too Large"}',
        }),
    );
    await assert.rejects(
        helper.processSingleFile({
            fileName: "paper.pdf",
            item: {},
            config: helper.getServerConfig(),
            endpoint: "translate",
        }),
    );
    assert.match(alerts[0], /server-error-file-too-large/);
    assert.match(alerts[0], /server-error-phase-rejected/);
    assert.doesNotMatch(alerts[0], /server-error-phase-submit/);
});

test("multi-file batch suppresses modal alerts on single-file errors and keeps progress popup open", async () => {
    const alerts: string[] = [];
    let closedCount = 0;
    const lineUpdates: Array<Record<string, any>> = [];
    let delayCallbacks: Array<() => void> = [];

    const helperExports: Record<string, any> = {};
    const processorExports: Record<string, any> = {};

    const sharedDeps: Record<string, unknown> = {
        "../utils/prefs": {
            getPref: (k: string) => (k === "showProgress" ? true : ""),
        },
        "../utils/locale": {
            getString: (k: string, opts?: any) =>
                `${k}${opts?.args ? ":" + JSON.stringify(opts.args) : ""}`,
        },
        "../../package.json": { version: "test" },
        "./pdf2zhFileProcessor": processorExports,
        "./pdf2zhHelper": helperExports,
        "./pdf2zhAttachmentUtils": attachmentUtils,
        "./pdf2zhTableMode": tableMode,
        "./pdf2zhReferenceSkip": referenceSkip,
        "./pdf2zhDeepSeekFlash": flash,
        "./pdf2zhTitleFormat": titleFormat,
        "./omniPaper": omni,
        "./wenyiConfig": wenyi,
        "./errorCatalog": {
            errorDialogSummary,
            presentableError: (m: string) => m,
        },
        "./pdf2zhGlossary": { readGlossaryFile: async () => "" },
        "./pdf2zhWenyiSupport": { supportsWenyi: () => true },
        "./pdf2zhTypes": {
            PDFType: {
                MONO: "mono",
                BILINGUAL: "bilingual",
                DUAL: "dual",
                MONO_CUT: "mono-cut",
                DUAL_CUT: "dual-cut",
                CROP_COMPARE: "crop-compare",
                COMPARE: "compare",
                ORIGIN_CUT: "origin-cut",
                ORIGIN: "origin",
                UNKNOWN: "unknown",
            },
        },
        "./preferenceScript": { loadLLMApisFromPrefs: () => {} },
        "./pdf2zhServerErrors": serverErrors,
        axios: {
            default: {
                get: async () => ({
                    status: 200,
                    data: serverHealth,
                }),
            },
        },
    };

    class MockProgressWindow {
        createLine(line: any) {
            lineUpdates.push({ op: "create", ...line });
            return this;
        }
        changeLine(line: any) {
            lineUpdates.push({ op: "change", ...line });
            return this;
        }
        show() {
            return this;
        }
        close() {
            closedCount++;
        }
    }

    const selectedItems = [
        { id: 1, path: "/tmp/bad.pdf" },
        { id: 2, path: "/tmp/good.pdf" },
    ];
    const makeContext = (exportsObj: Record<string, any>) => ({
        exports: exportsObj,
        require: (name: string) => {
            assert.ok(name in sharedDeps, `Unmocked dependency: ${name}`);
            return sharedDeps[name];
        },
        addon: { data: { llmApis: { map: new Map() } } },
        Error,
        TypeError,
        setTimeout,
        fetch: async (_url: string, options: RequestInit) => {
            const body = JSON.parse(String(options.body));
            if (body.fileName === "bad.pdf") {
                return {
                    ok: false,
                    status: 500,
                    text: async () =>
                        JSON.stringify({
                            status: "error",
                            message: "Quota exceeded",
                        }),
                };
            }
            return {
                ok: true,
                status: 200,
                text: async () =>
                    JSON.stringify({
                        status: "success",
                        fileList: ["good.mono.pdf"],
                    }),
            };
        },
        PathUtils: { filename: (p: string) => p.split("/").pop()! },
        Zotero: {
            Promise: {
                delay: () => ({
                    then: (cb: () => void) => {
                        delayCallbacks.push(cb);
                    },
                }),
            },
        },
        ztoolkit: {
            log: () => {},
            ProgressWindow: MockProgressWindow,
            getGlobal: (k: string) =>
                k === "alert"
                    ? (msg: string) => alerts.push(msg)
                    : { getSelectedItems: () => selectedItems },
        },
    });

    runInNewContext(
        moduleSource("pdf2zhFileProcessor.ts"),
        makeContext(processorExports),
    );
    runInNewContext(source, makeContext(helperExports));

    const helper = helperExports.PDF2zhHelperFactory;
    helper.getServerConfig = () => ({
        serverUrl: "http://localhost:8890",
        engine: "pdf2zh_next",
        mono: "true",
    });
    helper.validatePDFAttachment = async (item: any) => ({
        attachment: item,
        filepath: item.path,
    });
    helper.prepareFileData = async (item: any) => ({
        fileName: item.path.split("/").pop()!,
        base64: "pdf-bytes",
    });
    helper.handleResponse = async () => {};

    // Multi-file batch: 1 failure + 1 success -> no blocking modal alert, popup stays open
    await helper.processWorker("translate");
    assert.equal(alerts.length, 0);
    assert.ok(
        lineUpdates.some(
            (u) => u.type === "error" && String(u.text).includes("bad.pdf"),
        ),
    );
    for (const cb of delayCallbacks) cb();
    assert.equal(closedCount, 0);

    // Single-file batch: 1 failure -> shows 1 alert
    delayCallbacks = [];
    selectedItems.splice(0, selectedItems.length, {
        id: 3,
        path: "/tmp/bad.pdf",
    });
    await helper.processWorker("translate");
    assert.equal(alerts.length, 1);
    assert.match(alerts[0], /Quota exceeded/);

    // All-success batch -> auto-closes when 8s timer fires
    alerts.length = 0;
    delayCallbacks = [];
    selectedItems.splice(0, selectedItems.length, {
        id: 4,
        path: "/tmp/good.pdf",
    });
    await helper.processWorker("translate");
    assert.equal(alerts.length, 0);
    assert.equal(delayCallbacks.length, 1);
    delayCallbacks[0]();
    assert.equal(closedCount, 1);
});

test("preference UI masks credentials, syncs active service, and opens Web Monitor", () => {
    const prefs: Record<string, any> = {
        engine: "pdf2zh_next",
        service: "bing",
        next_service: "siliconflowfree",
        new_serverip: "http://localhost:8890/",
    };
    const alerts: string[] = [];
    const opened: string[] = [];
    const elements = new Map<string, any>();

    const makeMenuList = (values: string[]) => {
        const items = values.map((v) => ({
            value: v,
            attrs: new Map<string, string>(),
            setAttribute(k: string, val: string) {
                this.attrs.set(k, val);
            },
        }));
        return {
            value: values[0] || "",
            get itemCount() {
                return items.length;
            },
            getItemAtIndex(i: number) {
                return items[i];
            },
            appendItem(_label: string, value: string) {
                const item = {
                    value,
                    attrs: new Map<string, string>(),
                    setAttribute(k: string, val: string) {
                        this.attrs.set(k, val);
                    },
                };
                items.push(item);
                return item;
            },
            querySelectorAll(selector: string) {
                if (selector === "[data-custom-service]") {
                    return items
                        .filter((it) => it.attrs.get("data-custom-service"))
                        .map((it) => ({
                            remove() {
                                const idx = items.indexOf(it);
                                if (idx >= 0) items.splice(idx, 1);
                            },
                        }));
                }
                return [];
            },
        };
    };

    elements.set(
        "zotero-prefpane-pdf2zh-serviceSelect",
        makeMenuList(["bing", "google", "deepseek", "openai", "zhipu"]),
    );
    elements.set(
        "zotero-prefpane-pdf2zh-next_serviceSelect",
        makeMenuList([
            "siliconflowfree",
            "bing",
            "AliyunDashScope",
            "deepseek",
            "openai",
            "zhipu",
        ]),
    );
    elements.set("zotero-prefpane-pdf2zh-service", { value: prefs.service });
    elements.set("zotero-prefpane-pdf2zh-next_service", {
        value: prefs.next_service,
    });
    elements.set("zotero-prefpane-pdf2zh-serviceConfigHint", {
        style: { display: "block" },
    });
    elements.set("zotero-prefpane-pdf2zh-new_serverip", {
        value: prefs.new_serverip,
    });

    const activeApis = new Map<string, any>();
    const prefExports: Record<string, any> = {};
    const prefDeps: Record<string, unknown> = {
        "./pdf2zhTitleFormat": titleFormat,
        "../../package.json": { config: { addonRef: "pdf2zh" } },
        "../utils/prefs": {
            getPref: (k: string) => prefs[k],
            setPref: (k: string, v: any) => {
                prefs[k] = v;
            },
        },
        "./llmApiManager": {
            emptyLLMApi: {
                key: "",
                service: "",
                model: "",
                apiUrl: "",
                apiKey: "",
                activate: false,
                extraData: {},
            },
            formatExtraDataForDisplay: () => "",
            llmApiManager: {
                getActiveLLMApiByService: (svc: string) =>
                    Array.from(activeApis.values()).find(
                        (a) => a.activate && a.service === svc,
                    ),
                clear: () => activeApis.clear(),
                updateLLMApi: (api: any) => activeApis.set(api.key, api),
            },
        },
        axios: { default: { get: async () => ({}), post: async () => ({}) } },
        "./omniPaper": omni,
        "./quickConfigShortcut": quickConfigShortcut,
        "./wenyiConfig": wenyi,
        "../utils/locale": { getString: (k: string) => k },
        "./pdf2zhGlossary": { readGlossaryFile: async () => "" },
        "./pdf2zhServerErrors": serverErrors,
    };

    runInNewContext(moduleSource("preferenceScript.ts"), {
        exports: prefExports,
        require: (name: string) => {
            assert.ok(name in prefDeps, `Unmocked dependency: ${name}`);
            return prefDeps[name];
        },
        addon: {
            data: {
                prefs: {
                    window: {
                        closed: false,
                        document: {
                            getElementById: (id: string) =>
                                elements.get(id) ?? null,
                        },
                    },
                },
                llmApis: { map: activeApis, cachedKeys: [] },
            },
        },
        Zotero: {
            locale: "zh-CN",
            isMac: true,
            launchURL: (url: string) => opened.push(url),
        },
        ztoolkit: {
            log: () => {},
            getGlobal: (k: string) =>
                k === "alert" ? (msg: string) => alerts.push(msg) : undefined,
        },
        setTimeout,
    });

    assert.equal(prefExports.maskApiKeyForDisplay(""), "");
    assert.equal(prefExports.maskApiKeyForDisplay("abcd"), "****");
    assert.equal(prefExports.maskApiKeyForDisplay("12345678"), "1****78");
    const prefixed = ["s" + "k", "demo", "cdef"].join("-");
    assert.equal(
        prefExports.maskApiKeyForDisplay(prefixed),
        ["s" + "k-", "****", "cdef"].join(""),
    );
    assert.equal(
        prefExports.maskApiKeyForDisplay("custom_sample_0xyz"),
        "cus****0xyz",
    );

    prefs.next_service = "bing-edge";
    prefExports.syncSelectedServiceOnActivate("not-in-menu");
    assert.equal(prefs.next_service, "bing");
    assert.equal(
        elements.get("zotero-prefpane-pdf2zh-next_serviceSelect").value,
        "bing",
    );

    activeApis.set("k1", {
        key: "k1",
        service: "deepseek",
        apiKey: "test-only",
        activate: true,
    });
    assert.equal(prefExports.syncSelectedServiceOnActivate("deepseek"), true);
    assert.equal(prefs.next_service, "deepseek");
    assert.equal(
        elements.get("zotero-prefpane-pdf2zh-next_service").value,
        "deepseek",
    );
    assert.equal(
        elements.get("zotero-prefpane-pdf2zh-next_serviceSelect").value,
        "deepseek",
    );
    assert.equal(
        elements.get("zotero-prefpane-pdf2zh-serviceConfigHint").style.display,
        "none",
    );

    activeApis.set("k2", {
        key: "k2",
        service: "LabGateway",
        apiType: "openai-compatible",
        apiKey: "test-only",
        activate: true,
    });
    assert.equal(
        prefExports.syncSelectedServiceOnActivate(
            "LabGateway",
            "openai-compatible",
        ),
        true,
    );
    assert.equal(prefs.next_service, "LabGateway");

    prefs.engine = "pdf2zh";
    prefs.service = "bing";
    assert.equal(
        prefExports.syncSelectedServiceOnActivate("AliyunDashScope"),
        false,
    );
    assert.equal(prefs.service, "bing");
    assert.equal(prefExports.syncSelectedServiceOnActivate("zhipu"), true);
    assert.equal(prefs.service, "zhipu");

    prefExports.openServerWebDashboard();
    assert.deepEqual(opened, ["http://localhost:8890/"]);
    elements.get("zotero-prefpane-pdf2zh-new_serverip").value = "invalid-addr";
    prefExports.openServerWebDashboard();
    assert.equal(alerts.length, 1);
    assert.match(alerts[0], /server-error-invalid-address-title/);
});

test("Server progress is localized without losing queue length or third-party status", () => {
    const { helper } = harness(async () => ({}));
    assert.equal(
        helper.localizedStage(
            "正在下载首次翻译所需资源，耗时取决于网络。请保持 Server 窗口打开。",
        ),
        "stage-download",
    );
    assert.equal(
        helper.localizedStage("排队等待中（前方还有 12 个任务）..."),
        'stage-queue {"count":"12"}',
    );
    assert.equal(helper.localizedStage("Parsing page 17"), "Parsing page 17");
});

test("progress is monotonic per file and batch, supports details and isolates cancellation", async () => {
    const lines: any[] = [];
    const controls: any[] = [];
    let shows = 0,
        resizes = 0;
    const calls: any[] = [];
    let resolve: (value: any) => void = () => {};
    const doc = {
        createElementNS(_: string, type: string) {
            const element: any = {
                style: {},
                setAttribute() {},
                appendChild() {},
                append() {},
                addEventListener(name: string, cb: any) {
                    this[name] = cb;
                },
            };
            if (type === "button") controls.push(element);
            return element;
        },
    };
    const box = {
        ownerDocument: doc,
        ownerGlobal: {
            addEventListener() {},
            sizeToContent() {
                resizes++;
            },
        },
        parentNode: { insertBefore() {} },
    };
    class Popup {
        lines: any[] = [];
        createLine() {
            this.lines.push({ _hbox: box });
        }
        changeLine(line: any) {
            lines.push(line);
        }
        show() {
            shows++;
        }
    }
    const fake = {
        getPref: () => true,
        getString: (k: string, o: any) => k + JSON.stringify(o?.args || {}),
        default: {
            post: (url: string, body: any) => {
                calls.push([url, body.taskId]);
                return new Promise((r) => (resolve = r));
            },
        },
    };
    const api: any = {};
    runInNewContext(source + "\nexports.Popup = JobProgressPopup;", {
        exports: api,
        require: () => fake,
        ztoolkit: { ProgressWindow: Popup, log() {} },
        Zotero: { locale: "zh-CN" },
    });
    const popup = api.Popup.open(
        ["a", "b", "c", "d"],
        Array(4).fill("http://localhost:8891/"),
    );
    assert.equal(popup.window.lines.length, 2);
    const update = (phase: string, percent = 0, current = 1, taskId = "A") =>
        popup.updateFile({
            phase,
            current,
            total: 4,
            fileName: current === 1 ? "a" : "b",
            endpoint: "translate",
            percent,
            taskId,
        });
    update("accepted");
    popup.updateFile({
        phase: "running",
        current: 1,
        total: 4,
        fileName: "a",
        endpoint: "translate",
        percent: 0,
        detail: "Hy-MT3 · Downloading model · 35%",
    });
    const download = lines.find((line) =>
        line.text.includes("Downloading model"),
    );
    assert.match(download.text, /35%/);
    assert.doesNotMatch(download.text, /12%/);
    update("running", 80);
    assert.equal(lines.at(-2).progress, 70);
    assert.match(lines.at(-2).text, /70%/);
    assert.equal(lines.at(-1).progress, 18);
    assert.match(lines.at(-1).text, /18%/);
    const old = resizes;
    update("running", 0);
    assert.equal(resizes, old);
    assert.equal(shows, 1);
    controls[0].click();
    assert.match(popup.controls.detail.textContent, /waiting.*"d"/);
    const cancel = popup.cancelCurrent();
    await popup.cancelCurrent();
    assert.deepEqual(calls, [["http://localhost:8891/api/task/cancel", "A"]]);
    update("file-cancelled");
    update("accepted", 0, 2, "B");
    resolve({ status: 409 });
    await cancel;
    assert.equal(popup.controls.cancel.disabled, false);
    assert.equal(popup.controls.notice.textContent, "");
    update("importing", 0, 2);
    assert.equal(popup.controls.cancel.hidden, true);
    popup.updateFile({
        phase: "file-done",
        current: 2,
        total: 4,
        fileName: "b",
        endpoint: "translate",
        effects: {
            references: { status: "applied", count: 8 },
            math: { status: "none" },
        },
    });
    assert.match(
        popup.controls.detail.textContent,
        /effect-references-applied.*"count":8/,
    );
    assert.match(popup.controls.detail.textContent, /effect-none/);
    assert.equal(lines.at(-1).progress, 50);
});

test("failed translations copy only their own log and keep a fallback when logs are unavailable", async () => {
    for (const mode of ["ok", "legacy", "wrong-task", "offline"]) {
        const urls: string[] = [];
        const { helper, calls } = harness(
            async (url) => {
                urls.push(url);
                if (url.endsWith("/api/tasks"))
                    return {
                        status: 200,
                        data: {
                            tasks: [
                                {
                                    taskId: "task-1",
                                    status: "failed",
                                    result: {
                                        status: "error",
                                        message: "missing dual",
                                        config: { apiKey: "private" },
                                    },
                                },
                            ],
                        },
                    };
                if (mode === "offline") throw new Error("unreachable");
                return {
                    status: 200,
                    data: {
                        status: "success",
                        taskId: mode === "wrong-task" ? "task-2" : "task-1",
                        logText:
                            mode === "legacy"
                                ? undefined
                                : "first\n    repeated\n    repeated\nlast",
                        lines: ["    oldest", "last", "last"],
                        reportText: "redacted task log",
                    },
                };
            },
            async () => ({
                ok: true,
                text: async () => '{"status":"accepted","taskId":"task-1"}',
            }),
        );
        const config = helper.getServerConfig();
        const failure = await helper
            .sendRequest(
                { fileName: "paper.pdf", base64: "fixture" },
                config,
                "compare",
            )
            .catch((error: Error) => error);
        assert.equal(failure.message, "missing dual");
        const copied = await helper.taskCopyText(
            config.serverUrl,
            failure,
            "paper.pdf",
            failure.message,
        );
        if (mode === "ok") {
            assert.equal(copied, "first\n    repeated\n    repeated\nlast");
        } else if (mode === "legacy") {
            assert.match(
                copied,
                /dialog-log-partial.*\n {4}oldest\nlast\nlast$/,
            );
        } else {
            assert.match(copied, /dialog-log-unavailable/);
            assert.match(copied, /missing dual/);
            assert.match(copied, /Task ID: task-1/);
            assert.doesNotMatch(copied, /oldest/);
        }
        assert.doesNotMatch(copied, /private|redacted task log/);
        assert.equal(calls.posts, 1);
        assert.equal(
            urls.at(-1),
            "http://localhost:8890/api/task/task-1/log?full=1&lang=en",
        );
    }
});

test("component status separates old Server features from engine readiness", async () => {
    const url = "http://localhost:8890";
    const check = (data: object) =>
        serverErrors.probeServerHealth(url, async () => ({
            status: 200,
            data: {
                ...serverHealth,
                message: "PDF2zh Server is running",
                ...data,
            },
        }));
    const old = await check({});
    assert.equal(
        serverErrors.componentStatus(old, "4.3.3", "bing").hint,
        "components-mismatch",
    );
    assert.equal(
        serverErrors.componentStatus(old, "4.3.3", "hybrid-free").hint,
        "components-unsupported",
    );
    for (const [state, key] of [
        ["ready", "components-ready"],
        ["warmup-error", "components-assets"],
        ["environment-error", "components-dependency"],
        ["checking", "components-checking"],
        ["assets", "components-preparing"],
        ["layout", "components-layout"],
        ["layout-error", "components-layout-error"],
        ["constructor", "components-unknown"],
    ]) {
        const health = await check({
            version: "4.3.3",
            chatProviders: ["hybrid-free"],
            nextRuntime: {
                state,
                pdf2zhNext: "2.10.2",
                babeldoc: "0.8.2",
                path: "private",
            },
        });
        const info = serverErrors.componentStatus(
            health,
            "4.3.3",
            "hybrid-free",
        );
        assert.equal(info.hint, "");
        assert.equal(info.state, key);
        assert.equal(info.versions.babel, "0.8.2");
        assert.ok(!JSON.stringify(health).includes("private"));
    }
});

test("4.3.2 diagnostics supply installed versions without copying logs or claiming warmup passed", async () => {
    const health = { serverUrl: "http://localhost:8890", version: "4.3.2" };
    const data = {
        status: "success",
        system: { serverVersion: "4.3.2" },
        engines: [
            { engine: "pdf2zh", versions: { BabelDOC: "0.6.0" } },
            {
                engine: "pdf2zh_next",
                versions: {
                    "pdf2zh-next": "2.10.2",
                    BabelDOC: "0.8.2",
                    secret: "private",
                },
            },
        ],
        reportText: "private",
        logTail: ["private"],
    };
    const read = (body: unknown) =>
        serverErrors.readLegacyComponents(health, async (url) => {
            assert.equal(url, health.serverUrl + "/api/doctor");
            return { status: 200, data: body };
        });
    const result = await read(data);
    assert.deepEqual(result.nextRuntime, {
        state: "detected",
        pdf2zhNext: "2.10.2",
        babeldoc: "0.8.2",
    });
    const info = serverErrors.componentStatus(result, "4.3.3", "hybrid-free");
    assert.equal(info.hint, "components-unsupported");
    assert.equal(info.state, "components-detected");
    assert.ok(!JSON.stringify(result).includes("private"));
    assert.equal(
        await read({ ...data, system: { serverVersion: "4.3.1" } }),
        health,
    );
    assert.equal(
        await read({
            ...data,
            engines: [
                {
                    engine: "pdf2zh_next",
                    versions: { BabelDOC: "secret/path" },
                },
            ],
        }),
        health,
    );
    assert.equal(
        await serverErrors.readLegacyComponents(health, async () => {
            throw Error("timeout");
        }),
        health,
    );
    let calls = 0;
    await serverErrors.readLegacyComponents(
        { ...health, nextRuntime: { state: "checking" } },
        async () => {
            calls++;
            return { status: 500, data: null };
        },
    );
    assert.equal(calls, 0);
});

test("the changelog, upgrade links and Server notices are localized", () => {
    const pane = readFileSync(
        new URL("../addon/content/preferences.xhtml", import.meta.url),
        "utf8",
    );
    const section = pane
        .split('id="zotero-prefpane-__addonRef__-changelog"')[1]
        .split("</html:details>")[0];
    assert.match(section, /zotero-pdf2zh#update"/);
    assert.match(section, /zotero-pdf2zh\/releases"/);
    for (const locale of locales) {
        const labels = messages(locale, "preferences");
        for (const [, id] of section.matchAll(/data-l10n-id="([^"]+)"/g)) {
            assert.ok(labels.get(id), locale + " missing " + id);
        }
        const notices = messages(locale);
        for (const key of [
            "components-prompt-upgrade",
            "components-transition",
            "components-update-remote",
        ]) {
            assert.ok(notices.get(key), locale + " missing " + key);
        }
    }
});

test("Server update guidance follows launcher support and compares releases numerically", () => {
    const local = "http://127.0.0.1:8890";
    const hint = (version: unknown) =>
        serverErrors.serverUpdateHint(local, version, "4.3.5");
    for (const version of [
        "4.1.8",
        "4.2.0",
        "4.2.1",
        "4.3.0",
        "4.3.1",
        "4.3.2",
    ]) {
        assert.equal(hint(version), "components-transition");
    }
    for (const version of ["4.3.3", "4.3.4", "v4.3.4"]) {
        assert.equal(hint(version), "components-prompt-upgrade");
    }
    assert.equal(
        serverErrors.serverUpdateHint("https://example.org", "4.3.3", "4.3.5"),
        "components-update-remote",
    );
    for (const version of [
        "4.3.5",
        "4.3.10",
        "5.0.0",
        "dev",
        "4.3.3-beta",
        undefined,
    ]) {
        assert.equal(hint(version), "");
    }
    assert.equal(
        serverErrors.serverUpdateHint(local, "4.3.5", "4.3.10"),
        "components-prompt-upgrade",
    );
});

test("a plugin-only upgrade sends one nonblocking notice across batches", async () => {
    for (const version of ["4.3.4", "4.3.5", "4.3.10"]) {
        const { helper, calls, notices, alerts } = harness(
            async () => ({ status: 200, data: { ...serverHealth, version } }),
            undefined,
            undefined,
            "4.3.5",
        );
        await helper.processWorker("translate");
        await helper.processWorker("translate");
        assert.equal(calls.batch, 2);
        assert.equal(alerts.length, 0);
        assert.deepEqual(
            notices.map((line) => line.text),
            version === "4.3.4" ? ["components-prompt-upgrade"] : [],
        );
    }
});

test("OpenAI-compatible requests with a blank model never upload the PDF", async () => {
    let calls = 0;
    const { helper } = harness(
        async () => ({}),
        async () => {
            calls++;
            throw new Error("unexpected upload");
        },
    );
    for (const service of ["openailiked", "openaicompatible", "My Gateway"]) {
        helper.getActiveLLMApiConfig = () => ({
            service,
            model: "   ",
            apiType: service === "My Gateway" ? "openai-compatible" : undefined,
        });
        await assert.rejects(
            helper.sendRequest(
                { fileName: "paper.pdf", base64: "fixture" },
                {
                    ...helper.getServerConfig(),
                    engine: "pdf2zh_next",
                    next_service: service,
                },
                "crop-compare",
            ),
            /engine-API_MODEL_REQUIRED/,
        );
    }
    assert.equal(calls, 0);
});

test("Omni shortcut deduplicates parent and PDF, skips uploads and imports a native PDF", async (t) => {
    const {
        context,
        helper,
        prefs,
        readServerConfig,
        apis,
        selectedItems,
        calls,
        alerts,
        logs,
        localFile,
    } = harness(
        async () => assert.fail("no PDF server probe"),
        undefined,
        "enabled",
    );
    Object.assign(prefs, {
        engine: "pdf2zh_next",
        next_service: "openailiked",
        mono: true,
        targetLang: "zh-CN",
    });
    const parent = {
        id: 11,
        libraryID: 2,
        key: "ABC12345",
        isRegularItem: () => true,
        isAttachment: () => false,
        getField: (key: string) =>
            key === "DOI" ? "10.48550/arXiv.1706.03762v3" : "",
        getAttachments: () => [],
    };
    selectedItems.splice(0, 3, parent, {
        id: 12,
        parentItemID: 11,
        isRegularItem: () => false,
        isAttachment: () => true,
    });
    const pair = { token: "a".repeat(43), proof: "b".repeat(43) };
    Object.assign(context, { _globalThis: { omniHome: "/test" } });
    Object.assign(context.Zotero, {
        Items: { get: () => parent },
        getMainWindow: () => globalThis,
        Utilities: { Internal: { md5Async: async () => "hash" } },
        Libraries: { userLibraryID: 1 },
        Groups: { getGroupIDFromLibraryID: () => 123 },
    });
    Object.assign(context.PathUtils, {
        join: (...args: string[]) => args.join("/"),
    });
    Object.assign(context.IOUtils, { readJSON: async () => pair });
    apis.set("sample", {
        activate: true,
        service: "openailiked",
        apiKey: "fixture-key",
        apiUrl: "https://example.test/v1",
        model: "test",
    });
    Object.assign(prefs, {
        sourceLang: "ja",
        skipReferences: true,
        translateTableText: true,
        poolSize: 3,
        qps: 5,
    });
    helper.getServerConfig = readServerConfig;
    const imports: any[] = [];
    helper.writeTempPdf = async (bytes: Uint8Array) => {
        assert.equal(bytes[0], 37);
        return "/test/temp.pdf";
    };
    helper.addAttachment = async (p: any) => {
        p.onImported(100 + imports.length);
        imports.push(p);
        return true;
    };
    let requests = 0,
        job = "";
    t.mock.method(
        globalThis,
        "fetch",
        async (url: string, options: RequestInit) => {
            requests++;
            if (url.endsWith("/delivery")) {
                assert.deepEqual(JSON.parse(String(options.body)), {
                    job,
                    attachment: "groups/123/items/ABC12345",
                });
                return Response.json({ ok: true });
            }
            assert.ok(url.startsWith(omni.OMNI_URL + "/"));
            assert.equal(options.redirect, "error");
            const data = JSON.parse(String(options.body || "{}"));
            if (url.endsWith("/session"))
                return Response.json({
                    proof: pair.proof,
                    paperPreferences: true,
                });
            if (url.endsWith("/preview")) {
                assert.deepEqual(data, { arxiv: "1706.03762v3" });
                return Response.json({ ticket: "d".repeat(40), passages: 12 });
            }
            if (url.endsWith("/translate")) {
                assert.equal(data.api.apiKey, "fixture-key");
                assert.equal(data.source, "ja");
                assert.equal(data.skipReferences, true);
                assert.equal(data.translateTableText, true);
                assert.equal(data.concurrency, 3);
                assert.equal(data.qps, 5);
                assert.equal(data.bilingual, prefs.omniBilingual === true);
                assert.equal(data.limit, 0);
                assert.equal(data.target, "zh-CN");
                assert.equal(data.background, true);
                job = data.job;
                assert.match(job, /^[a-f0-9]{40}$/);
                return Response.json({ job, running: true }, { status: 202 });
            }
            if (url.endsWith("/result")) {
                assert.equal(data.job, job);
                assert.ok(Object.values(prefs).includes(job));
                return Response.json({
                    job,
                    state: "complete",
                    bilingual: prefs.omniBilingual === true,
                    done: 12,
                    total: 12,
                    issues: {},
                    files: {
                        pdf:
                            "/paper/files/" +
                            "e".repeat(32) +
                            "/translated.pdf",
                    },
                });
            }
            return new Response("%PDF-1.4\n%%EOF");
        },
    );
    await helper.processWorker("translate", true);
    assert.deepEqual(alerts, []);
    assert.equal(requests, 6);
    assert.ok(
        !Object.keys(prefs).some(
            (k) => k.startsWith("omniPending.") && prefs[k] === job,
        ),
    );
    assert.equal(imports.length, 1);
    assert.equal(imports[0].item, parent);
    assert.equal(imports[0].service, "openailiked");
    assert.deepEqual(localFile.removed, ["/test/temp.pdf"]);
    assert.equal(calls.files, 0);
    assert.equal(prefs.engine, "pdf2zh_next");
    assert.ok(!JSON.stringify(logs).includes("fixture-key"));
    assert.equal(imports[0].type, "mono");
    prefs.mono = false;
    prefs.omniBilingual = true;
    await helper.processWorker("translate", true);
    assert.equal(imports[1].type, "bilingual");
    assert.match(imports[1].fileName, /\.bilingual\.pdf$/);
});

test("OmniPaper distinguishes legacy and disabled servers before sending credentials", async () => {
    for (const [extra, message] of [
        [{}, "omni-update-server"],
        [
            { omniPaper: false, omniPaperStatus: "local-only" },
            "omni-local-only",
        ],
    ] as const) {
        const { helper, calls } = harness(async () => ({
            status: 200,
            data: { ...serverHealth, version: "4.3.6", ...extra },
        }));
        assert.match(
            (await helper.omniConnectionError()).message,
            new RegExp(message),
        );
        assert.equal(calls.posts, 0);
    }
});

test("OmniPaper coexistence: non-arXiv fallback to pdf2zh_next, crop/bilingual routing, Wenyi auto-resolution, and /paper workbench links", async (t) => {
    // 1. showActionableErrorDialog opens /paper#<job> with dialog-open-omni label and rejects unsafe custom URLs
    const openedUrls: string[] = [];
    const seenLabels: string[] = [];
    const promptMock = {
        BUTTON_POS_0: 1,
        BUTTON_POS_1: 256,
        BUTTON_POS_2: 65536,
        BUTTON_TITLE_IS_STRING: 127,
        confirmEx: (
            _parent: unknown,
            _title: string,
            _msg: string,
            _flags: number,
            _b0: string | null,
            b1: string | null,
        ) => {
            seenLabels.push(String(b1));
            return 1; // Click openWebLabel
        },
    };
    const jobHash = "a".repeat(40);
    assert.equal(
        serverErrors.showActionableErrorDialog({
            text: (k) => k,
            message: "omni-compile",
            serverUrl: "http://127.0.0.1:8890",
            webUrl: `http://127.0.0.1:8890/paper#${jobHash}`,
            openWebLabel: "dialog-open-omni",
            promptService: promptMock,
            openUrl: (u) => openedUrls.push(u),
        }),
        "open-web",
    );
    assert.deepEqual(seenLabels, ["dialog-open-omni"]);
    assert.deepEqual(openedUrls, [`http://127.0.0.1:8890/paper#${jobHash}`]);

    // Unsafe custom webUrl falls back to 2-button dialog (Close + Copy) without calling openUrl
    const copied: string[] = [];
    assert.equal(
        serverErrors.showActionableErrorDialog({
            text: (k) => k,
            message: "unsafe",
            webUrl: "javascript:alert(1)",
            promptService: promptMock,
            openUrl: (u) => openedUrls.push(u),
            copyToClipboard: (s) => copied.push(s),
        }),
        "copy",
    );
    assert.equal(openedUrls.length, 1);
    assert.deepEqual(copied, ["unsafe"]);

    // 2. JobProgressPopup monitor button launches /paper on unified port 8890 for omni_paper tasks
    const monitorOpened: string[] = [];
    const createdButtons: any[] = [];
    const box = {
        ownerDocument: {
            createElementNS(_: string, tag: string) {
                const el: any = {
                    style: {},
                    setAttribute() {},
                    appendChild() {},
                    append() {},
                    addEventListener(ev: string, cb: any) {
                        if (ev === "click") el.onClick = cb;
                    },
                };
                if (tag === "button") createdButtons.push(el);
                return el;
            },
        },
        ownerGlobal: { addEventListener() {}, sizeToContent() {} },
        parentNode: { insertBefore() {} },
    };
    class PopupDouble {
        lines: any[] = [];
        createLine() {
            this.lines.push({ _hbox: box });
        }
        changeLine() {}
        show() {}
    }
    const popupExports: any = {};
    runInNewContext(source + "\nexports.Popup = JobProgressPopup;", {
        exports: popupExports,
        require: () => ({
            getPref: () => true,
            getString: (k: string) => k,
        }),
        ztoolkit: { ProgressWindow: PopupDouble, log() {} },
        Zotero: {
            locale: "en-US",
            launchURL: (u: string) => monitorOpened.push(u),
        },
    });
    popupExports.Popup.open(
        ["arXiv-2401.12345.zh-CN.mono.pdf"],
        ["http://127.0.0.1:8890"],
        ["omni_paper"],
    );
    const monitorBtn = createdButtons.find(
        (b) => b.textContent === "progress-monitor",
    );
    assert.ok(monitorBtn);
    monitorBtn.onClick();
    assert.deepEqual(monitorOpened, ["http://127.0.0.1:8890/paper"]);

    // 3. Non-arXiv fallback, crop/compare routing under omni_paper, and Wenyi DeepSeek auto-resolution
    let submittedTasks: any[] = [];
    const {
        context,
        helper,
        prefs,
        readServerConfig,
        validatePDFAttachment,
        apis,
        selectedItems,
        alerts,
    } = harness(async () => ({
        status: 200,
        data: {
            ...serverHealth,
            version: "4.3.6",
            supportsGlossaryUpload: true,
        },
    }));
    helper.getServerConfig = readServerConfig;
    helper.validatePDFAttachment = validatePDFAttachment;
    helper.getFileType = attachmentUtils.classifyPDFFileName;
    Object.assign(context.PathUtils, {
        filename: (p: string) => p.split("/").pop() || "",
    });
    Object.assign(context.IOUtils, {
        exists: async () => true,
    });

    // Intercept runBatch to inspect constructed tasks while running full preflight
    const origRunBatch = helper.runBatch.bind(helper);
    helper.runBatch = async (tasks: any[], serverUrl: string) => {
        submittedTasks = tasks.map((tk) => ({
            fileName: tk.fileName,
            endpoint: tk.endpoint,
            engine: tk.config.engine,
            mono: tk.config.mono,
            noMono: tk.config.noMono,
            targetLang: tk.config.targetLang,
            omniService: tk.config.omniService,
            itemId: tk.item.id,
        }));
        await origRunBatch(tasks, serverUrl);
    };

    const translatedSibling = {
        id: 201,
        parentItemID: 200,
        attachmentContentType: "application/pdf",
        attachmentFilename: "paper.zh-CN.mono.pdf",
        isRegularItem: () => false,
        isAttachment: () => true,
        getField: () => "paper.zh-CN.mono.pdf",
        getFilePath: () => "/tmp/paper.zh-CN.mono.pdf",
    };
    const originalPdf = {
        id: 202,
        parentItemID: 200,
        attachmentContentType: "application/pdf",
        attachmentFilename: "ieee_conference_paper.pdf",
        isRegularItem: () => false,
        isAttachment: () => true,
        getField: () => "ieee_conference_paper.pdf",
        getFilePath: () => "/tmp/ieee_conference_paper.pdf",
    };
    const nonArxivParent = {
        id: 200,
        isRegularItem: () => true,
        isAttachment: () => false,
        getField: (k: string) => (k === "title" ? "IEEE Non-arXiv Study" : ""),
        getAttachments: () => [201, 202],
        getBestAttachment: async () => translatedSibling,
    };

    const promptsSeen: string[] = [];
    const confirmsSeen: string[] = [];
    let confirmAnswer = true;
    Object.assign(context.Zotero, {
        Items: {
            get: (id: number) =>
                id === 200
                    ? nonArxivParent
                    : id === 201
                      ? translatedSibling
                      : id === 202
                        ? originalPdf
                        : null,
        },
        getMainWindow: () => ({
            prompt: (msg: string) => {
                promptsSeen.push(msg);
                return confirmAnswer ? "PDF" : null; // Explicit choice; Cancel does nothing
            },
            confirm: (msg: string) => {
                confirmsSeen.push(msg);
                return confirmAnswer;
            },
        }),
    });

    Object.assign(prefs, {
        new_serverip: "http://localhost:8890",
        engine: "omni_paper",
        omniService: "hymt-local",
        next_service: "siliconflowfree",
        targetLang: "zh-CN",
        mono: false,
        dual: false,
        omniBilingual: true,
        noMono: true,
    });
    selectedItems.splice(0, selectedItems.length, nonArxivParent as any);

    await helper.processWorker("translate", false);
    assert.deepEqual(alerts, []);
    assert.equal(promptsSeen.length, 1);
    assert.match(promptsSeen[0], /omni-no-arxiv/);
    assert.match(promptsSeen[0], /omni-no-arxiv-pdf-hint/);
    assert.equal(confirmsSeen.length, 0);

    assert.equal(submittedTasks.length, 1);
    assert.deepEqual(submittedTasks[0], {
        fileName: "ieee_conference_paper.pdf",
        endpoint: "translate",
        engine: "pdf2zh_next",
        mono: "true", // Auto-enabled because both mono & dual were false!
        noMono: "false", // Cleared so noMono cannot suppress the fallback mono PDF!
        targetLang: "zh-CN",
        omniService: undefined,
        itemId: 202, // Found original PDF even though getBestAttachment returned .mono.pdf!
    });
    assert.equal(prefs.engine, "omni_paper"); // Saved engine preference untouched!

    // Standalone top-level PDF attachment (no parentItemID) also falls back cleanly without self-deduplication drop
    submittedTasks = [];
    promptsSeen.length = 0;
    confirmsSeen.length = 0;
    const standalonePdf = {
        id: 250,
        parentItemID: undefined,
        attachmentContentType: "application/pdf",
        attachmentFilename: "standalone_local_report.pdf",
        isRegularItem: () => false,
        isAttachment: () => true,
        getField: (k: string) =>
            k === "title" ? "standalone_local_report.pdf" : "",
        getFilePath: () => "/tmp/standalone_local_report.pdf",
    };
    selectedItems.splice(0, selectedItems.length, standalonePdf as any);
    await helper.processWorker("translate", false);
    assert.equal(promptsSeen.length, 1);
    assert.equal(confirmsSeen.length, 0);
    assert.equal(submittedTasks.length, 1);
    assert.equal(submittedTasks[0].fileName, "standalone_local_report.pdf");
    assert.equal(submittedTasks[0].engine, "pdf2zh_next");
    assert.equal(submittedTasks[0].itemId, 250);

    // Cropping an OmniPaper mono PDF while engine === "omni_paper" routes directly via pdf2zh_next without prompts
    submittedTasks = [];
    confirmsSeen.length = 0;
    selectedItems.splice(0, selectedItems.length, translatedSibling as any);
    await helper.processWorker("crop", false);
    assert.deepEqual(alerts, []);
    assert.equal(confirmsSeen.length, 0);
    assert.equal(submittedTasks.length, 1);
    assert.equal(submittedTasks[0].endpoint, "crop");
    assert.equal(submittedTasks[0].engine, "pdf2zh_next");
    assert.equal(prefs.engine, "omni_paper");

    submittedTasks = [];
    selectedItems.splice(0, selectedItems.length, {
        ...translatedSibling,
        getFilePath: () => "/tmp/test.zh-CN.TB_dual.pdf",
    } as any);
    await helper.processWorker("compare", false);
    assert.equal(confirmsSeen.length, 0);
    assert.equal(submittedTasks.length, 1);
    assert.equal(submittedTasks[0].endpoint, "compare");

    // Bilingual compare while engine === "omni_paper" (even with targetLang="ru" outside OmniPaper's supported targets!)
    // preserves raw targetLang="ru" instead of blanking it via omniTarget("ru") -> ""
    submittedTasks = [];
    confirmsSeen.length = 0;
    prefs.targetLang = "ru";
    selectedItems.splice(0, selectedItems.length, originalPdf as any);
    confirmAnswer = false;
    await helper.processWorker("compare", false);
    assert.equal(confirmsSeen.length, 1);
    assert.match(confirmsSeen[0], /omni-bilingual-fallback/);
    assert.equal(submittedTasks.length, 0);

    confirmAnswer = true;
    await helper.processWorker("compare", false);
    assert.equal(submittedTasks.length, 1);
    assert.equal(submittedTasks[0].endpoint, "compare");
    assert.equal(submittedTasks[0].engine, "pdf2zh_next");
    assert.equal(submittedTasks[0].targetLang, "ru");
    assert.equal(prefs.engine, "omni_paper");

    // Translate while engine === "omni_paper" and targetLang="ru" offers 1-click pdf2zh_next fallback when local PDF exists,
    // and alerts omni-target when no local PDF attachment exists
    submittedTasks = [];
    confirmsSeen.length = 0;
    selectedItems.splice(0, selectedItems.length, nonArxivParent as any);
    await helper.processWorker("translate", false);
    assert.deepEqual(alerts, []);
    assert.equal(confirmsSeen.length, 1);
    assert.match(confirmsSeen[0], /omni-target/);
    assert.match(confirmsSeen[0], /omni-fallback-pdf2zh/);
    assert.equal(submittedTasks.length, 1);
    assert.equal(submittedTasks[0].engine, "pdf2zh_next");
    assert.equal(submittedTasks[0].targetLang, "ru");
    assert.equal(submittedTasks[0].mono, "true");
    assert.equal(submittedTasks[0].noMono, "false");
    assert.equal(submittedTasks[0].itemId, 202);

    const metadataOnlyArxiv = {
        id: 299,
        isRegularItem: () => true,
        isAttachment: () => false,
        getField: (k: string) =>
            k === "DOI" ? "10.48550/arXiv.2401.12345" : "",
        getAttachments: () => [],
        getBestAttachment: async () => null,
    };
    selectedItems.splice(0, selectedItems.length, metadataOnlyArxiv as any);
    await helper.processWorker("translate", false);
    assert.deepEqual(alerts, ["omni-target"]);
    alerts.length = 0;

    // Wenyi user with multiple active profiles (deepseek + zhipu) right-clicking "Translate arXiv paper with OmniPaper" keeps the selected provider
    submittedTasks = [];
    apis.set("ds", {
        key: "ds",
        activate: true,
        service: "deepseek",
        apiKey: "sk-ds",
        apiUrl: "https://api.deepseek.com/v1",
        model: "deepseek-v4-flash",
    });
    apis.set("zp", {
        key: "zp",
        activate: true,
        service: "zhipu",
        apiKey: "sk-zp",
        apiUrl: "https://open.bigmodel.cn/api/paas/v4",
        model: "glm-4.7-flash",
    });
    Object.assign(prefs, {
        engine: "wenyi",
        omniService: "",
        next_service: "zhipu",
        service: "bing",
        targetLang: "zh-CN",
    });
    const arxivPaper = {
        id: 300,
        isRegularItem: () => true,
        isAttachment: () => false,
        getField: (k: string) =>
            k === "DOI" ? "10.48550/arXiv.2401.12345" : "",
        getAttachments: () => [],
    };
    const pair = { token: "a".repeat(43), proof: "b".repeat(43), port: 8890 };
    Object.assign(context, { _globalThis: { omniHome: "/test" } });
    Object.assign(context.PathUtils, {
        join: (...args: string[]) => args.join("/"),
    });
    Object.assign(context.IOUtils, { readJSON: async () => pair });
    t.mock.method(globalThis, "fetch", async () =>
        Response.json({ proof: pair.proof }),
    );
    selectedItems.splice(0, selectedItems.length, arxivPaper as any);
    await helper.processWorker("translate", true);
    assert.deepEqual(alerts, []);
    assert.equal(submittedTasks.length, 1);
    assert.equal(submittedTasks[0].engine, "omni_paper");
    assert.equal(submittedTasks[0].omniService, "zhipu");
    assert.equal(prefs.engine, "wenyi");
});

test("pdf2zh_next prefers verified arXiv source per PDF, without changing the saved service or retrying a submitted translation", async (t) => {
    let available = true;
    const { context, helper, prefs, apis, selectedItems, calls, alerts } =
        harness(
            async () => ({
                status: 200,
                data: {
                    ...serverHealth,
                    version: "4.4.0",
                    omniPaper: available,
                    supportsGlossaryUpload: true,
                },
            }),
            undefined,
            "source,target\na,b",
        );
    Object.assign(prefs, {
        engine: "pdf2zh_next",
        omniBilingual: true,
        omniService: "deepseek",
    });
    const config = {
        ...helper.getServerConfig(),
        targetLang: "zh-CN",
        next_service: "openailiked",
        skipLastPages: "0",
        ocr: "false",
    };
    helper.getServerConfig = () => ({ ...config });
    const pair = { token: "a".repeat(43), proof: "b".repeat(43), port: 8890 };
    Object.assign(context, { URL, _globalThis: { omniHome: "/test" } });
    const parent = {
        id: 100,
        getAttachments: () => [],
        key: "P",
        libraryID: 1,
        getField: (key: string) =>
            key === "DOI" ? "10.48550/arXiv.1706.03762v3" : "",
    };
    Object.assign(context.Zotero, {
        Items: { get: () => parent },
        getMainWindow: () => globalThis,
        Utilities: { Internal: { md5Async: async () => "hash" } },
        Libraries: { userLibraryID: 1 },
    });
    Object.assign(context.PathUtils, {
        join: (...args: string[]) => args.join("/"),
    });
    Object.assign(context.IOUtils, { readJSON: async () => pair });
    const pdf = {
        id: 11,
        parentItemID: 100,
        isAttachment: () => true,
        attachmentContentType: "application/pdf",
    };
    selectedItems.splice(0, 3, pdf);
    for (const service of ["openailiked", "deepseek"])
        apis.set(service, {
            service,
            activate: true,
            apiKey: service,
            apiUrl: "https://example.test/v1",
            model: "test",
        });
    const imports: any[] = [];
    helper.writeTempPdf = async () => "/test/temp.pdf";
    helper.addAttachment = async (p: any) => {
        p.onImported(100 + imports.length);
        imports.push(p);
        return true;
    };
    const uploads: string[] = [];
    helper.sendRequest = async (_: any, cfg: any) => {
        uploads.push(cfg.next_service);
        return { fileList: ["out.pdf"] };
    };
    let mode = "success",
        job = "";
    const requests: string[] = [];
    t.mock.method(
        globalThis,
        "fetch",
        async (url: string, options: RequestInit) => {
            const action = url.split("/").pop()!;
            requests.push(action);
            if (action === "delivery") return Response.json({ ok: true });
            const data = JSON.parse(String(options.body || "{}"));
            if (action === "session")
                return Response.json({
                    proof: pair.proof,
                    nextServices: true,
                    pdfOutputs: true,
                });
            if (action === "preview") {
                assert.deepEqual(data, { arxiv: "1706.03762v3" });
                if (mode === "timeout") throw new Error("network");
                if (mode === "pdf")
                    return Response.json(
                        { error: "paper_pdf_only" },
                        { status: 400 },
                    );
                return Response.json({
                    ticket: "d".repeat(40),
                    native: mode !== "no-source",
                    roots: mode === "roots" ? ["a.tex", "b.tex"] : undefined,
                    passages: 12,
                });
            }
            if (action === "translate") {
                if (config.next_service === "hybrid-free") {
                    assert.equal(data.api.apiKey, "");
                    assert.equal(data.api.service, "hybrid-free");
                } else assert.equal(data.api.apiKey, "openailiked");
                assert.equal(data.bilingual, true);
                assert.deepEqual(data.pdfOutput.kinds, ["mono", "bilingual"]);
                job = data.job;
                if (mode === "rejected")
                    return Response.json({ error: "api" }, { status: 422 });
                return Response.json({ job, running: true }, { status: 202 });
            }
            if (action === "result" && mode === "rejected")
                return Response.json({ error: "missing" }, { status: 404 });
            if (action === "result")
                return Response.json({
                    job,
                    state: "complete",
                    done: 12,
                    total: 12,
                    pdfOutput: {
                        kinds: ["mono", "bilingual"],
                        dualMode: "LR",
                        transFirst: false,
                    },
                    bilingual: false,
                    issues: {},
                    files: {
                        bilingual:
                            "/paper/files/" + "e".repeat(32) + "/bilingual.pdf",
                        pdf:
                            "/paper/files/" +
                            "e".repeat(32) +
                            "/translated.pdf",
                    },
                });
            return new Response("%PDF-1.4\n%%EOF");
        },
    );
    await helper.processWorker("translate");
    assert.deepEqual(requests, []);
    prefs.preferOmniPaper = true;
    available = false;
    await helper.processWorker("translate");
    available = true;
    config.next_service = "hybrid-free";
    await helper.processWorker("translate");
    assert.deepEqual(requests, [
        "session",
        "preview",
        "translate",
        "result",
        "translated.pdf",
        "bilingual.pdf",
        "delivery",
    ]);
    requests.length = 0;
    config.next_service = "openailiked";
    await helper.processWorker("compare");
    pair.port = 8891;
    await helper.processWorker("translate");
    pair.port = 8890;
    assert.deepEqual(requests, []);
    assert.deepEqual(uploads, [
        "openailiked",
        "openailiked",
        "openailiked",
        "openailiked",
    ]);
    const plainCount = uploads.length;
    config.ocr = "true";
    await helper.processWorker("translate");
    config.ocr = "false";
    config.skipLastPages = "2";
    await helper.processWorker("translate");
    config.skipLastPages = "0";
    const originalField = parent.getField;
    parent.getField = (key) =>
        key === "url" ? "https://arxiv.org/abs/2401.01234" : originalField(key);
    await helper.processWorker("translate");
    parent.getField = originalField;
    assert.deepEqual(requests, []);
    assert.equal(uploads.length, plainCount + 3);
    for (mode of ["pdf", "timeout", "no-source", "roots"]) {
        requests.length = 0;
        const before = uploads.length;
        await helper.processWorker("translate");
        assert.deepEqual(requests, ["session", "preview"]);
        assert.equal(uploads.length, before + 1);
    }
    requests.length = 0;
    mode = "success";
    selectedItems.push({
        id: 12,
        isAttachment: () => true,
        getField: () => "",
    } as any);
    const before = calls.files;
    await helper.processWorker("translate");
    assert.deepEqual(requests, [
        "session",
        "preview",
        "translate",
        "result",
        "translated.pdf",
        "bilingual.pdf",
        "delivery",
    ]);
    assert.equal(calls.files, before + 1);
    assert.equal(imports[0].item, parent);
    assert.equal(imports[0].fileName, "arXiv-1706.03762v3.zh-CN.mono.pdf");
    assert.equal(imports[1].fileName, "arXiv-1706.03762v3.zh-CN.bilingual.pdf");
    assert.equal(prefs.engine, "pdf2zh_next");
    assert.deepEqual(alerts, []);
    selectedItems.pop();
    mode = "rejected";
    requests.length = 0;
    await assert.rejects(helper.processWorker("translate"));
    assert.deepEqual(requests, ["session", "preview", "translate", "result"]);
    assert.equal(alerts.length, 1);
    assert.equal(calls.files, before + 1);
});
