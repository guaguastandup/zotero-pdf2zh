import { editorText } from "./pluginMessages.mts";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

// Run the actual editor startup handler with a minimal DOM. No Zotero or
// network access is required to reproduce saved-setting migration bugs.
function openEditor(model: string, saved: Record<string, string> = {}) {
    const controls = new Map(
        Object.entries({
            deepseek_thinking_mode: "disabled",
            deepseek_reasoning_effort: "high",
            ...saved,
        }).map(([key, value]) => [
            key,
            { value, tagName: "SELECT", options: [], disabled: false },
        ]),
    );
    const elements = {
        service: { value: "deepseek" },
        model: { value: model },
        "fetch-models-status": { textContent: "" },
    };
    const handlers = new Map<string, () => void>();
    runInNewContext(
        readFileSync(
            new URL(
                "../addon/content/llmApiEditorEnhancements.js",
                import.meta.url,
            ),
            "utf8",
        ),
        {
            t: editorText("en-US"),
            document: {
                documentElement: { lang: "en" },
                querySelector: () => null,
                getElementById: (id: keyof typeof elements) => elements[id],
                addEventListener: (event: string, callback: () => void) =>
                    handlers.set(event, callback),
            },
            currentData: { extraData: saved },
            findExtraFieldRow: (key: string) =>
                controls.has(key)
                    ? { querySelector: () => controls.get(key), style: {} }
                    : undefined,
            removeExtraFieldRow: (key: string) => controls.delete(key),
            addExtraFieldRow: (key: string, value: string) =>
                controls.set(key, {
                    value,
                    tagName: "INPUT",
                    options: [],
                    disabled: false,
                }),
            bindInputSelectValue: (value: string) => {
                elements.model.value = value;
            },
            updateModelOptions: () => {},
            updateDeepSeekReasoningEffortState: () => {
                controls.get("deepseek_reasoning_effort")!.disabled =
                    controls.get("deepseek_thinking_mode")!.value !== "enabled";
            },
        },
    );
    handlers.get("DOMContentLoaded")!();
    return { controls, elements };
}

test("opening an enabled configuration preserves the user's saved choice", () => {
    const { controls } = openEditor("deepseek-v4-flash", {
        deepseek_thinking_mode: "enabled",
        deepseek_reasoning_effort: "max",
    });
    assert.equal(controls.get("deepseek_thinking_mode")?.value, "enabled");
    assert.equal(controls.get("deepseek_reasoning_effort")?.value, "max");
});

test("obsolete opt-in metadata is removed without changing the mode", () => {
    for (const mode of ["enabled", "disabled"]) {
        const { controls } = openEditor("deepseek-v4-flash", {
            deepseek_thinking_mode: mode,
            deepseek_thinking_explicit_opt_in: "true",
        });
        assert.equal(controls.get("deepseek_thinking_mode")?.value, mode);
        assert.equal(controls.has("deepseek_thinking_explicit_opt_in"), false);
    }
});

test("a new V4 configuration defaults to thinking disabled", () => {
    const { controls } = openEditor("deepseek-v4-flash");
    assert.equal(controls.get("deepseek_thinking_mode")?.value, "disabled");
});

test("retired aliases migrate to V4 with thinking disabled by default", () => {
    for (const [model, expected] of [
        ["deepseek-chat", "disabled"],
        ["deepseek-reasoner", "disabled"],
    ]) {
        const { controls, elements } = openEditor(model);
        assert.equal(elements.model.value, "deepseek-v4-flash");
        assert.equal(controls.get("deepseek_thinking_mode")?.value, expected);
        assert.equal(
            controls.get("deepseek_reasoning_effort")?.disabled,
            expected !== "enabled",
        );
    }
});

test("an explicit saved mode takes priority over legacy model defaults", () => {
    for (const [model, mode] of [
        ["deepseek-reasoner", "disabled"],
        ["deepseek-chat", "enabled"],
    ]) {
        const { controls, elements } = openEditor(model, {
            deepseek_thinking_mode: mode,
        });
        assert.equal(elements.model.value, "deepseek-v4-flash");
        assert.equal(controls.get("deepseek_thinking_mode")?.value, mode);
    }
});

// Execute the XHTML's real save handler: this catches reassignment of a const
// after accepting the compatibility prompt (#399), not just migration logic.
function saveEditor(model: string, supported: boolean, accept = true) {
    const source = readFileSync(
        new URL("../addon/content/llmApiEditor.xhtml", import.meta.url),
        "utf8",
    );
    const handler = source.slice(
        source.indexOf("function saveLLMApi()"),
        source.indexOf("window.saveLLMApi = saveLLMApi;"),
    );
    const elements = {
        service: { value: "deepseek" },
        model: { value: model },
        apiKey: { value: "test-key" },
        apiUrl: { value: "https://api.deepseek.com" },
        activate: { checked: true },
        "extra-fields-container": { getElementsByClassName: () => [] },
    };
    const state = {
        confirmations: 0,
        alerts: [] as string[],
        history: [] as string[][],
        closed: false,
        result: undefined as
            | {
                  success: boolean;
                  data: { model: string; extraData: Record<string, string> };
              }
            | undefined,
    };
    runInNewContext(handler + "\nsaveLLMApi();", {
        document: {
            getElementById: (id: keyof typeof elements) => elements[id],
        },
        window: { arguments: [state], close: () => (state.closed = true) },
        DEPRECATED_DEEPSEEK_MODELS: new Set([
            "deepseek-chat",
            "deepseek-reasoner",
        ]),
        DEFAULT_SERVICES: { deepseek: {} },
        serverSupportsFlashHook: () => supported,
        confirm: () => {
            state.confirmations++;
            return accept;
        },
        alert: (message: string) => state.alerts.push(message),
        t: (key: string) => key,
        saveUserHistory: (...values: string[]) => state.history.push(values),
        isEditMode: false,
        currentData: {},
    });
    return { state, elements };
}

// 能力字段优先的 flash hook 判定: 直接执行 XHTML 里的真实函数,
// 防止"hook 已合入但版本号没 bump"这类发版节奏把自家人拦在门外。
function flashHookDecision(
    capability: boolean | null,
    version: string | null,
): boolean {
    const source = readFileSync(
        new URL("../addon/content/llmApiEditor.xhtml", import.meta.url),
        "utf8",
    );
    const start = source.indexOf("function serverSupportsFlashHook");
    const end = source.indexOf("function saveLLMApi");
    const body = source.slice(start, end) + "\nserverSupportsFlashHook();";
    return runInNewContext(body, {
        cachedFlashHookCapability: capability,
        cachedServerVersion: version,
    });
}

test("health capability flag overrides the server version gate", () => {
    // hook 已随代码合入但版本仍为 4.1.8: 能力字段 true 必须放行。
    assert.equal(flashHookDecision(true, "4.1.8"), true);
    // 明确报告不支持时, 即使版本号再高也拦截(老 build 误报场景)。
    assert.equal(flashHookDecision(false, "9.9.9"), false);
});

test("without the capability flag the version gate still applies", () => {
    assert.equal(flashHookDecision(null, "4.1.8"), false);
    assert.equal(flashHookDecision(null, "4.1.9"), true);
    assert.equal(flashHookDecision(null, "v4.1.9"), true);
    assert.equal(flashHookDecision(null, "4.1.9-beta.1"), false);
    assert.equal(flashHookDecision(null, "4.2.0"), true);
    assert.equal(flashHookDecision(null, "5.0.0"), true);
    // 缺版本号/不可达: fail-closed。
    assert.equal(flashHookDecision(null, ""), false);
    assert.equal(flashHookDecision(null, null), false);
});

test("accepting the old/unknown server correction saves V4 and closes the editor", () => {
    const { state, elements } = saveEditor("deepseek-flash", false);
    assert.equal(state.confirmations, 1);
    assert.equal(state.result?.success, true);
    assert.equal(state.result?.data.model, "deepseek-v4-flash");
    assert.equal(
        state.result?.data.extraData.deepseek_thinking_mode,
        "disabled",
    );
    assert.equal(elements.model.value, "deepseek-v4-flash");
    assert.equal(state.history[0][1], "deepseek-v4-flash");
    assert.equal(state.closed, true);
});

test("declining correction leaves the editor open without saving or mutating the model", () => {
    const { state, elements } = saveEditor("deepseek-flash", false, false);
    assert.equal(state.result, undefined);
    assert.equal(state.closed, false);
    assert.equal(state.history.length, 0);
    assert.equal(elements.model.value, "deepseek-flash");
});

test("a supported server saves flash without a correction prompt", () => {
    const { state } = saveEditor("deepseek-flash", true);
    assert.equal(state.confirmations, 0);
    assert.equal(state.result?.data.model, "deepseek-flash");
    assert.equal(state.closed, true);
});

test("V4 saves on an older server while unknown DeepSeek spellings stay editable", () => {
    const valid = saveEditor("deepseek-v4-flash", false).state;
    assert.equal(valid.confirmations, 0);
    assert.equal(valid.result?.success, true);
    const invalid = saveEditor("deepseek-flahs", true).state;
    assert.equal(invalid.result, undefined);
    assert.equal(invalid.closed, false);
    assert.deepEqual(invalid.alerts, ["deepseekNonFlashSpellingAlert"]);
});

test("advisory probe disables DeepSeek V4 thinking and diagnoses common errors without blocking save", async () => {
    const recordedBodies: string[] = [];
    let mockResponse = {
        status: 200,
        responseText: '{"id":"1","choices":[]}',
    };
    const fields: Record<string, { value: string }> = {
        service: { value: "deepseek" },
        model: { value: "deepseek-v4-flash" },
        apiKey: { value: "placeholder" },
        apiUrl: { value: "" },
    };
    const win: Record<string, unknown> = {};
    runInNewContext(
        readFileSync(
            new URL(
                "../addon/content/llmApiEditorEnhancements.js",
                import.meta.url,
            ),
            "utf8",
        ),
        {
            window: win,
            t: editorText("zh-CN"),
            document: {
                documentElement: { lang: "zh-CN" },
                querySelector: () => null,
                getElementById: (id: string) => fields[id] || null,
                addEventListener: () => {},
            },
            fetch: async (_target: string, init?: { body?: string }) => {
                recordedBodies.push(init?.body || "");
                return {
                    status: mockResponse.status,
                    text: async () => mockResponse.responseText,
                };
            },
        },
    );

    const runProbe = win.__pdf2zhRunAdvisoryConnectionProbe as (
        opts?: Record<string, string>,
    ) => Promise<{ kind: string; message: string }>;
    assert.equal(typeof runProbe, "function");

    // 1. DeepSeek V4 probe disables reasoning tokens and succeeds
    const okRes = await runProbe();
    assert.equal(okRes.kind, "ok");
    assert.match(okRes.message, /连接正常/);
    const sent = JSON.parse(recordedBodies[0] || "{}");
    assert.equal(sent.max_tokens, 1);
    assert.deepEqual(sent.thinking, { type: "disabled" });

    // 2. Quota exceeded returns friendly quota guidance
    mockResponse = {
        status: 429,
        responseText: '{"error":{"code":"insufficient_quota"}}',
    };
    fields.service.value = "openai";
    fields.model.value = "gpt-4o-mini";
    const quotaRes = await runProbe();
    assert.equal(quotaRes.kind, "error");
    assert.match(quotaRes.message, /余额或额度不足/);

    // 3. HTML page returned on wrong Base URL
    mockResponse = {
        status: 200,
        responseText: "<!DOCTYPE html><html><body>Console</body></html>",
    };
    const htmlRes = await runProbe();
    assert.equal(htmlRes.kind, "error");
    assert.match(htmlRes.message, /网页而非 API/);

    // 4. Ollama local service checks whether model is pulled
    mockResponse = {
        status: 200,
        responseText: '{"models":[{"name":"qwen2.5:7b"}]}',
    };
    fields.service.value = "ollama";
    fields.model.value = "llama3.1:8b";
    const ollamaMissing = await runProbe();
    assert.equal(ollamaMissing.kind, "error");
    assert.match(ollamaMissing.message, /ollama pull/);
});
