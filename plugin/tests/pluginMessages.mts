import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

export const locales = fs
    .readdirSync(new URL("../addon/locale/", import.meta.url), {
        withFileTypes: true,
    })
    .filter((d) => d.isDirectory())
    .map((d) => d.name)
    .sort();

// Check the message contract without pulling another localization runtime into the plugin.
export function messages(locale: string, file = "addon") {
    const source = fs.readFileSync(
        new URL(
            "../addon/locale/" + locale + "/" + file + ".ftl",
            import.meta.url,
        ),
        "utf8",
    );
    const result = new Map<string, string>();
    for (const block of source.split(/\n(?=[a-zA-Z#])/)) {
        if (block.startsWith("#") || !block.trim()) continue;
        const m = block.match(/^([\w-]+)\s*=\s*([\s\S]+)$/);
        assert.ok(m, block);
        const key = m[1];
        assert.ok(!result.has(key), locale + " duplicates " + key);
        result.set(key, m[2].trim());
    }
    return result;
}

export function editorText(locale: string) {
    const labels = messages(locale);
    const source = fs.readFileSync(
        new URL("../addon/content/llmApiEditor.xhtml", import.meta.url),
        "utf8",
    );
    const start = source.indexOf("function t(");
    return vm.runInNewContext(
        source.slice(
            start,
            source.indexOf("function maskApiKeyOptionText", start),
        ) + "\nt",
        {
            window: {
                arguments: [
                    {
                        getString(id: string, options: any) {
                            const label = labels.get(id);
                            assert.ok(label, locale + " missing " + id);
                            return label.replace(
                                "{ $value }",
                                () => options.args.value,
                            );
                        },
                    },
                ],
            },
        },
    );
}
