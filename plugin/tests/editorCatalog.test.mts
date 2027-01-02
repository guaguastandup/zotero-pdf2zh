import { editorText, messages, locales } from "./pluginMessages.mts";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import test from "node:test";
import ts from "typescript";

const editor = fs.readFileSync(
    new URL("../addon/content/llmApiEditor.xhtml", import.meta.url),
    "utf8",
);
const source = [...editor.matchAll(/<script>([\s\S]*?)<\/script>/g)]
    .map((match) => match[1])
    .join("\n");
const ast = ts.createSourceFile(
    "editor.js",
    source,
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.JS,
);
function definition(name: string): string {
    let result = "";
    function visit(node: ts.Node) {
        if (
            ts.isVariableDeclaration(node) &&
            node.name.getText(ast) === name &&
            node.initializer
        )
            result = node.initializer.getText(ast);
        ts.forEachChild(node, visit);
    }
    visit(ast);
    assert.ok(result, `Missing definition: ${name}`);
    return result;
}
const context = vm.createContext({});
for (const name of [
    "REASONING_EFFORT_VALUES",
    "PDF2ZH_NEXT_SERVICE_ALIASES",
    "PDF2ZH_NEXT_EXTRA_FIELDS",
    "DEEPSEEK_THINKING_FIELDS",
]) {
    vm.runInContext(`var ${name} = ${definition(name)};`, context);
}

test("SiliconFlow editor round-trips off, on and explicit provider defaults", () => {
    const readMode = source.slice(
        source.indexOf("function siliconFlowThinkingMode"),
        source.indexOf("function syncThinkingFields"),
    );
    const save = source.slice(
        source.indexOf("function saveLLMApi()"),
        source.indexOf("window.saveLLMApi = saveLLMApi;"),
    );
    for (const [extra, mode, enabled, send] of [
        [{}, "disabled", "false", "true"],
        [{ siliconflow_enable_thinking: false }, "disabled", "false", "true"],
        [{ siliconflow_enable_thinking: "true" }, "enabled", "true", "true"],
        [
            { siliconflow_send_enable_thinking_param: false },
            "provider",
            "false",
            "false",
        ],
    ] as const) {
        const value = vm.runInNewContext(
            readMode + "\nsiliconFlowThinkingMode(extra)",
            { extra },
        );
        assert.equal(value, mode);
        const fields = {
            service: { value: "silicon" },
            model: { value: "deepseek-ai/DeepSeek-V3.2" },
            apiKey: { value: "fixture" },
            apiUrl: { value: "https://example.test/v1" },
            activate: { checked: true },
            "siliconflow-thinking": { value },
            "extra-fields-container": { getElementsByClassName: () => [] },
        };
        const output: any = {};
        vm.runInNewContext(save + "\nsaveLLMApi();", {
            document: {
                getElementById: (id: keyof typeof fields) => fields[id],
            },
            window: { arguments: [output], close: () => {} },
            DEFAULT_SERVICES: { silicon: {} },
            saveUserHistory: () => {},
            isEditMode: true,
            currentData: { extraData: extra },
        });
        assert.deepEqual(
            { ...output.result.data.extraData },
            {
                siliconflow_enable_thinking: enabled,
                siliconflow_send_enable_thinking_param: send,
            },
        );
    }
});

test("all locales include the same messages, variables, select arms and menu attributes", () => {
    for (const locale of ["en-US", "zh-CN", "fr-FR", "ja-JP", "ko-KR"])
        assert.ok(locales.includes(locale));
    const pane = fs.readFileSync(
        new URL("../addon/content/preferences.xhtml", import.meta.url),
        "utf8",
    );
    for (const file of ["addon", "preferences"]) {
        const reference = messages("en-US", file);
        const shape = (text: string) =>
            [...new Set(text.match(/\$\w+|\.\w+\s*=|\*?\[\w+\]/g))].sort();
        for (const locale of locales) {
            const actual = messages(locale, file);
            assert.deepEqual(
                [...actual.keys()].sort(),
                [...reference.keys()].sort(),
                locale + " " + file,
            );
            for (const [key, value] of actual) {
                assert.deepEqual(
                    shape(value),
                    shape(reference.get(key)!),
                    locale + " " + key,
                );
            }
            if (file === "preferences")
                for (const [, key] of pane.matchAll(
                    /\bdata-l10n-id="([^"]+)"/g,
                )) {
                    assert.ok(actual.has(key), locale + " " + key);
                }
        }
    }
});

test("API editor and connection tests share Fluent messages in all languages", () => {
    const probes = fs.readFileSync(
        new URL(
            "../addon/content/llmApiEditorEnhancements.js",
            import.meta.url,
        ),
        "utf8",
    );
    for (const locale of locales) {
        const t = editorText(locale);
        for (const [, key] of (source + "\n" + probes).matchAll(
            /\bt\(\s*"([^"]+)"/g,
        ))
            assert.ok(t(key));
        for (const { titleKey, values } of Object.values(
            context.DEEPSEEK_THINKING_FIELDS,
        ) as any[]) {
            assert.ok(t(titleKey));
            for (const option of values) assert.ok(t(option));
        }
        for (const key of [
            "customServiceChoice",
            "openaiCompatible",
            "getApiKey",
            "openModelList",
            "showApiKey",
            "hideApiKey",
            "editTitle",
            "addTitle",
            "cannotDelete",
        ])
            assert.ok(t(key));
        assert.match(t("testModelNotFound", "my-model"), /my-model/);
        assert.match(t("testQuotaFailed"), /402/);
    }
});

test("editor preset extra fields and service aliases exist in the Server map", () => {
    const server = fs.readFileSync(
        new URL("../../server/utils/config_map.py", import.meta.url),
        "utf8",
    );
    const nextMap = server.slice(server.indexOf("pdf2zh_next_config_map ="));
    for (const [service, fields] of Object.entries(
        context.PDF2ZH_NEXT_EXTRA_FIELDS,
    )) {
        assert.ok(
            nextMap.includes(`"${service}"`),
            `Unknown service: ${service}`,
        );
        for (const field of fields as {
            key: string;
            labelKey: string;
        }[]) {
            assert.ok(
                nextMap.includes(`"${field.key}"`),
                `Unmapped field: ${field.key}`,
            );
            assert.ok(
                messages("en-US").has("editor-" + field.labelKey),
                `Missing field label: ${field.key}`,
            );
        }
    }
    for (const canonical of Object.values(
        context.PDF2ZH_NEXT_SERVICE_ALIASES,
    )) {
        assert.ok(
            nextMap.includes(`"${canonical}"`),
            `Unknown alias target: ${canonical}`,
        );
    }
});

test("DashScope chat presets omit retired and translation-only models", () => {
    const services = vm.runInNewContext(
        "(" + definition("DEFAULT_SERVICES") + ")",
    );
    assert.ok(services.AliyunDashScope.models.includes("qwen-plus"));
    assert.ok(
        !services.AliyunDashScope.models.some(
            (id: string) => id === "qwen3-max" || id.startsWith("qwen-mt-"),
        ),
    );
    assert.deepEqual(
        [...services["qwen-mt"].models],
        ["qwen-mt-plus", "qwen-mt-flash", "qwen-mt-lite"],
    );
    assert.deepEqual(
        [...services.groq.urls],
        ["https://api.groq.com/openai/v1"],
    );
    assert.ok(services.groq?.models?.includes("llama-3.3-70b-versatile"));
    assert.deepEqual([...services.grok.urls], ["https://api.x.ai/v1"]);
});

test("choosing a custom API never interrupts typing or validates before save", () => {
    const update = source.slice(
        source.indexOf("function checkAllDeleteButtons()"),
        source.indexOf("function toggleBtn("),
    );
    for (const name of ["", "Lab ", "Lab Model"]) {
        const service = { value: name };
        const context = vm.createContext({
            document: {
                getElementById: (id: string) =>
                    id === "service" ? service : { value: "" },
            },
            DEFAULT_SERVICES: {},
            toggleBtn() {},
            alert: () => assert.fail("unexpected alert while editing"),
        });
        vm.runInContext(update + "\ncheckAllDeleteButtons()", context);
        assert.equal(service.value, name);
    }
});

test("new presets use provider defaults and editing a profile preserves its URL", () => {
    const form = source.slice(
        source.indexOf("function initializeForm()"),
        source.indexOf("function bindEvents()"),
    );
    for (const [isEdit, apiUrl, expected] of [
        [false, "", "https://provider.test/v1"],
        [true, "", ""],
        [true, "https://custom.test/v1", "https://custom.test/v1"],
    ] as const) {
        const vals: Record<string, { value: string }> = {};
        const el = (id: string) => (vals[id] ??= { value: "" });
        const context = vm.createContext({
            document: { getElementById: el },
            window: {
                arguments: [{ isEdit, data: { service: "provider", apiUrl } }],
            },
            t: (key: string) => key,
            bindInputSelectValue: (value: string, key: string) =>
                (el(key).value = value),
            DEFAULT_SERVICES: {
                provider: { urls: ["https://provider.test/v1"] },
            },
            populateServiceOptions() {},
            updateModelOptions() {},
            updateUrlSelectOptions() {},
            updateApiKeyOptions() {},
            updateDocLink() {},
            updateCustomServiceHint() {},
            syncThinkingFields() {},
            refreshExtraFieldSuggestions() {},
            checkAllDeleteButtons() {},
        });
        vm.runInContext(form + "\ninitializeForm()", context);
        assert.equal(el("apiUrl").value, expected);
    }
});
