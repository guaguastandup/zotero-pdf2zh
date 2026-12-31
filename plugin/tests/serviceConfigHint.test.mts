import { omniApi, omniService } from "../src/modules/omniPaper.ts";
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
    source.indexOf("function currentApiService()"),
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

test("the API shortcut and OmniPaper hint use the selected route, including follow mode", () => {
    const prefs = {
        engine: "omni_paper",
        omniService: "",
        next_service: "bing",
        service: "deepseek",
    };
    const button = { hidden: false };
    const hint = {
        style: { display: "" },
        message: "",
        setAttribute(key: string, value: string) {
            if (key === "data-l10n-id") this.message = value;
        },
    };
    const doc = {
        getElementById(id: string) {
            if (id === "pdf2zh-configure-service") return button;
            if (id.endsWith("serviceConfigHint")) return hint;
            return null;
        },
    };
    const context = vm.createContext({
        addon: {
            data: {
                prefs: { window: { document: doc } },
                llmApis: { map: new Map() },
            },
        },
        config: { addonRef: "pdf2zh" },
        renderComponents() {},
        renderOmniServices() {},
        getPref: (name: keyof typeof prefs) => prefs[name],
        llmApiManager: { getActiveLLMApiByService: () => undefined },
        omniApi,
        omniService,
    });
    vm.runInContext(ts.transpileModule(body, {}).outputText, context);
    for (const [engine, next, omni, expected, visibleButton, showHint] of [
        ["omni_paper", "bing", "", "bing", false, false],
        ["omni_paper", "deepseek", "bing", "bing", false, false],
        ["omni_paper", "bing", "deepseek", "deepseek", true, true],
        ["omni_paper", "deepseek", "ollama", "ollama", true, true],
        ["omni_paper", "google", "", "google", false, false],
        ["omni_paper", "deepseek", "", "deepseek", true, true],
        ["pdf2zh_next", "ollama", "deepseek", "ollama", true, false],
        ["pdf2zh", "bing", "", "deepseek", true, true],
        ["wenyi", "bing", "", "deepseek", true, true],
    ] as const) {
        Object.assign(prefs, { engine, next_service: next, omniService: omni });
        assert.equal(
            vm.runInContext(
                "updateServiceConfigHint();currentApiService()",
                context,
            ),
            expected,
        );
        assert.equal(!button.hidden, visibleButton);
        assert.equal(hint.style.display === "block", showHint);
        if (showHint)
            assert.equal(
                hint.message,
                engine === "omni_paper"
                    ? "pdf2zh-pref-omni-service-config-hint"
                    : "pdf2zh-pref-service-config-hint",
            );
    }
});
