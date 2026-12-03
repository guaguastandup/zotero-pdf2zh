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
    "UI_TEXT",
]) {
    vm.runInContext(`var ${name} = ${definition(name)};`, context);
}

test("API editor translations cover both languages and literal lookups", () => {
    const messages = context.UI_TEXT;
    assert.deepEqual(
        Object.keys(messages.zh).sort(),
        Object.keys(messages.en).sort(),
    );
    for (const match of source.matchAll(/\bt\("([^"]+)"\)/g)) {
        assert.ok(
            messages.zh[match[1]],
            `Missing editor translation: ${match[1]}`,
        );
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
            zh: string;
            en: string;
        }[]) {
            assert.ok(
                nextMap.includes(`"${field.key}"`),
                `Unmapped field: ${field.key}`,
            );
            assert.ok(
                field.zh && field.en,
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
