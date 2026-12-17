import assert from "node:assert/strict";
import test from "node:test";
import fs from "node:fs";
import vm from "node:vm";
import ts from "typescript";

const source = fs.readFileSync(
    new URL("../src/modules/preferenceScript.ts", import.meta.url),
    "utf8",
);
const body = source.slice(
    source.indexOf("function updateServiceConfigHint()"),
    source.indexOf("function refreshServiceOptions()"),
);
function visible(
    service: string,
    api?: { activate: boolean; apiKey: string },
    engine = "pdf2zh_next",
    rates?: { style: { display: string } },
    poolEnableLocal = false,
) {
    const hint = { style: { display: "" } };
    const prefs = { engine, service, next_service: service, poolEnableLocal };
    const context = vm.createContext({
        addon: {
            data: {
                prefs: {
                    window: {
                        document: {
                            getElementById: (id: string) =>
                                id.endsWith("-hymt-rate") ? rates : hint,
                        },
                    },
                },
            },
        },
        config: { addonRef: "pdf2zh" },
        renderComponents() {},
        getPref: (key: string) => prefs[key],
        llmApiManager: {
            getActiveLLMApiByService: (name: string) =>
                name === service && api?.activate ? api : undefined,
        },
    });
    vm.runInContext(
        ts.transpileModule(body + "\nupdateServiceConfigHint();", {})
            .outputText,
        context,
    );
    return hint.style.display === "block";
}
test("missing, blank and inactive keys show a reminder; active keys hide it", () => {
    for (const service of [
        "deepseek",
        "zhipu",
        "openailiked",
        "custom-provider",
    ]) {
        assert.equal(visible(service), true);
        assert.equal(visible(service, { activate: true, apiKey: "  " }), true);
        assert.equal(
            visible(service, { activate: false, apiKey: "synthetic" }),
            true,
        );
        assert.equal(
            visible(service, { activate: true, apiKey: "synthetic" }),
            false,
        );
    }
});
test("keyless services do not ask for an API key", () => {
    for (const service of [
        "siliconflowfree",
        "bing",
        "bing-edge",
        "hybrid-free",
        "hymt-local",
        "google",
        "ollama",
        "xinference",
        "claudecode",
    ])
        assert.equal(visible(service), false);
});
test("legacy and Wenyi engines check their own selected service", () => {
    assert.equal(visible("deepseek", undefined, "wenyi"), true);
    assert.equal(visible("deepl", undefined, "pdf2zh"), true);
});

test("Local rate inputs appear for standalone and opted-in Hybrid Free only", () => {
    const rates = { style: { display: "none" } };
    for (const [service, enabled, expected] of [
        ["hymt-local", false, ""],
        ["hybrid-free", false, "none"],
        ["hybrid-free", true, ""],
        ["bing", true, "none"],
    ] as const) {
        visible(service, undefined, "pdf2zh_next", rates, enabled);
        assert.equal(rates.style.display, expected);
    }
});
