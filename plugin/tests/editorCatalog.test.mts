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
