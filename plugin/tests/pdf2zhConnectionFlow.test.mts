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

function harness(
    get: (url: string) => Promise<unknown>,
    fetchImpl?: (options: RequestInit) => Promise<unknown>,
    glossary?: string,
) {
    // glossary 参数同时充当「设置里已存的内容」(新流程) 与旧路径 pref 的值:
    // 新流程下 helper 直接读 glossaryCsv pref, 不再触达 readGlossaryFile。
    const alerts: string[] = [];
    const selectedItems = [1, 2, 3].map((id) => ({ id }));
    const localFile = { bytes: new Uint8Array(), removed: [] as string[] };
    const calls = { batch: 0, files: 0, posts: 0, health: 0 };
    const translate = (
        key: string,
        options?: { args?: Record<string, unknown> },
    ) => `${key}${options?.args ? ` ${JSON.stringify(options.args)}` : ""}`;
    const dependencies: Record<string, unknown> = {
        "../utils/prefs": {
            getPref: (key: string) =>
                key === "glossaryCsv" ? glossary : false,
        },
        "../utils/locale": { getString: translate },
        "../../package.json": { version: "test" },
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
        "./wenyiConfig": wenyi,
        "./errorCatalog": { presentableError: (message: string) => message },
        "./pdf2zhGlossary": {
            readGlossaryFile: async () => "source,target\nattention,注意力\n",
        },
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
        addon: { data: { llmApis: { map: new Map<string, any>() } } },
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
        Zotero: { Promise: { delay: async () => {} } },
        ztoolkit: {
            log: () => {},
            getGlobal: (key: string) =>
                key === "alert"
                    ? (message: string) => alerts.push(message)
                    : { getSelectedItems: () => selectedItems },
        },
    };
    runInNewContext(source, context);
    const helper = context.exports.PDF2zhHelperFactory;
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
    helper.handleResponse = async () => {};
    helper.prepareFileData = async () => {
        calls.files++;
        return { fileName: "paper.pdf", base64: "test-pdf" };
    };
    return {
        helper,
        alerts,
        calls,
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

test("custom glossary is included in translation requests only on a supporting Server", async () => {
    const bodies: Record<string, unknown>[] = [];
    const connected = harness(
        async () => ({
            status: 200,
            data: {
                status: "ok",
                version: "4.1.8",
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
    await connected.helper.processWorker("translate");
    assert.equal(bodies.length, 3);
    assert.equal(connected.calls.health, 1);
    for (const body of bodies) {
        // 新流程: glossaryCsv pref 里存的就是选取时读入的内容,
        // 请求体原样携带, 全程不读磁盘。
        assert.equal(body.glossaryCsv, "source,target\nattention,注意力\n");
    }
    bodies.length = 0;
    await connected.helper.processWorker("crop");
    assert.equal(bodies.length, 3);
    assert.ok(bodies.every((body) => !("glossaryCsv" in body)));

    const old = harness(
        async () => ({ status: 200, data: { status: "ok", version: "4.1.7" } }),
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
                status: "ok",
                version: "4.1.8",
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

test("invalid translation output choices stop the whole batch before preflight, but cropping needs no translation output selection", async () => {
    const { helper, alerts, calls } = harness(async () => ({
        status: 200,
        data: { status: "ok", version: "4.1.8" },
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
        data: { status: "ok", version: "4.1.8" },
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
        data: { status: "ok", version: "4.1.7" },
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

test("older Servers can still provide completed tasks through history", async () => {
    const { helper } = harness(async (url) =>
        url.endsWith("/tasks")
            ? { status: 404, data: {} }
            : {
                  status: 200,
                  data: {
                      history: [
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
