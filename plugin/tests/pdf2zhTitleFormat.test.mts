import assert from "node:assert/strict";
import test from "node:test";
import ts from "typescript";
import fs from "node:fs";
import vm from "node:vm";

import {
    buildAttachmentTitle,
    extractServiceFromAttachmentTitle,
    extractYear,
    normalizeRenameStyle,
    titlePrefixOf,
} from "../src/modules/pdf2zhTitleFormat.ts";

// 直接 ESM 导入 + 兜底 vm 编译各跑一遍核心断言, 保证两种加载路径一致。
function loadViaVm() {
    const source = fs.readFileSync(
        new URL("../src/modules/pdf2zhTitleFormat.ts", import.meta.url),
        "utf8",
    );
    const js = ts.transpileModule(source, {
        compilerOptions: {
            module: ts.ModuleKind.CommonJS,
            target: ts.ScriptTarget.ES2022,
        },
    }).outputText;
    const exports = {};
    vm.runInContext(
        `(function(require, exports, module) {${js}\n})`,
        vm.createContext({}),
    )({}, exports, {});
    return exports as any;
}

function baseInput(overrides: Record<string, unknown> = {}) {
    return {
        title: "A Survey of Large Language Models",
        shortTitle: "LLM Survey",
        date: "2023-05-01",
        service: "siliconflowfree",
        type: "mono",
        style: "shortTitle",
        prefixLength: 20,
        template: "",
        ...overrides,
    };
}

test("shortTitle style keeps the historical output byte-for-byte", () => {
    assert.equal(
        buildAttachmentTitle(baseInput()),
        "LLM Survey-siliconflowfree-mono",
    );
    // 无短标题时退回 服务-类型 (旧行为)
    assert.equal(
        buildAttachmentTitle(baseInput({ shortTitle: "" })),
        "siliconflowfree-mono",
    );
});

test("shortTitleOrPrefix uses the saved short title before counting title words", () => {
    const format = (overrides: Record<string, unknown>) =>
        buildAttachmentTitle(
            baseInput({
                style: "shortTitleOrPrefix",
                prefixLength: 2,
                ...overrides,
            }),
        );
    assert.equal(
        format({ shortTitle: "A Long Short Title" }),
        "A Long Short Title-siliconflowfree-mono",
    );
    assert.equal(
        format({ shortTitle: "   " }),
        "A Survey…-siliconflowfree-mono",
    );
    assert.equal(
        format({ shortTitle: "", title: "Deep Learning" }),
        "Deep Learning-siliconflowfree-mono",
    );
    assert.equal(format({ shortTitle: "", title: "" }), "siliconflowfree-mono");
});

test("titlePrefix style builds prefix-year-service-type (#310)", () => {
    const out = buildAttachmentTitle(
        baseInput({ style: "titlePrefix", prefixLength: 20 }),
    );
    assert.equal(
        out,
        "A Survey of Large Language Models-2023-siliconflowfree-mono",
    );
    // 无年份时省略该段
    assert.equal(
        buildAttachmentTitle(
            baseInput({ style: "titlePrefix", date: "undated" }),
        ),
        "A Survey of Large Language Models-siliconflowfree-mono",
    );
    // 无标题条目退回短标题
    assert.equal(
        buildAttachmentTitle(baseInput({ style: "titlePrefix", title: "" })),
        "LLM Survey-2023-siliconflowfree-mono",
    );
    // 中文标题按字符截断
    assert.equal(
        buildAttachmentTitle(
            baseInput({
                style: "titlePrefix",
                title: "面向低资源场景的大模型高效推理方法综述",
                prefixLength: 10,
                date: "2024年3月",
            }),
        ),
        "面向低资源场景的大模型高效推理方法综述-2024-siliconflowfree-mono",
    );
});

test("fullTitle style uses the complete title", () => {
    assert.equal(
        buildAttachmentTitle(baseInput({ style: "fullTitle" })),
        "A Survey of Large Language Models-siliconflowfree-mono",
    );
});

test("custom template renders placeholders and falls back when empty", () => {
    assert.equal(
        buildAttachmentTitle(
            baseInput({
                style: "custom",
                template: "{year} {type} [{service}]",
            }),
        ),
        "2023 mono [siliconflowfree]",
    );
    // 未知占位符原样保留; 已知占位符缺值时置空
    assert.equal(
        buildAttachmentTitle(
            baseInput({ style: "custom", template: "{nope}-{year}", date: "" }),
        ),
        "{nope}-",
    );
    // 模板渲染为空时退回 服务-类型
    assert.equal(
        buildAttachmentTitle(
            baseInput({ style: "custom", template: "{year}", date: "n/a" }),
        ),
        "siliconflowfree-mono",
    );
});

test("missing styles prefer short titles with a prefix fallback and respect explicit choices", () => {
    assert.equal(normalizeRenameStyle("shortTitle"), "shortTitle");
    assert.equal(normalizeRenameStyle("titlePrefix"), "titlePrefix");
    assert.equal(normalizeRenameStyle("bogus"), "shortTitleOrPrefix");
    assert.equal(normalizeRenameStyle(undefined), "shortTitleOrPrefix");
    assert.equal(
        buildAttachmentTitle(
            baseInput({ style: "", shortTitle: "", prefixLength: 2 }),
        ),
        "A Survey…-siliconflowfree-mono",
    );
});

test("extractYear handles ISO, Chinese and English month formats", () => {
    assert.equal(extractYear("2023-05-01"), "2023");
    assert.equal(extractYear("2024年3月"), "2024");
    assert.equal(extractYear("May 2021"), "2021");
    assert.equal(extractYear("no year here"), "");
});

test("titlePrefixOf works per word and never errors on short titles", () => {
    assert.equal(titlePrefixOf("short", 20), "short");
    assert.equal(titlePrefixOf("   a  b   ", 20), "a b");
    // 不足 X 个单词: 取全部, 不报错
    assert.equal(titlePrefixOf("one two three", 10), "one two three");
    // 超出 X 个单词: 截断加省略号
    assert.equal(titlePrefixOf("one two three four", 3), "one two three…");
    // 无空格分词的标题(中文/单词)整体视为一个词, 全部保留
    assert.equal(
        titlePrefixOf("面向低资源场景的大模型综述", 5),
        "面向低资源场景的大模型综述",
    );
    // 0 视为无效输入, 回退默认长度 20
    assert.equal(titlePrefixOf("abcdef", 0), "abcdef");
});

test("vm-compiled module matches ESM behavior", () => {
    const vmMod = loadViaVm();
    assert.equal(
        vmMod.buildAttachmentTitle(baseInput({ style: "titlePrefix" })),
        buildAttachmentTitle(baseInput({ style: "titlePrefix" })),
    );
    assert.equal(vmMod.extractYear("2023年5月"), "2023");
});

test("custom prefix counts override the default independently and preserve title text", () => {
    const format = (template: string, extra = {}) =>
        buildAttachmentTitle(
            baseInput({
                style: "custom",
                prefixLength: 2,
                template,
                ...extra,
            }),
        );
    assert.equal(
        format("{titlePrefix}[$5]-{year}"),
        "A Survey of Large Language…-2023",
    );
    assert.equal(
        format("{titlePrefix}[$1] / {titlePrefix}[$3] / {titlePrefix}"),
        "A… / A Survey of… / A Survey…",
    );
    assert.equal(
        format("{titlePrefix}[$20]"),
        "A Survey of Large Language Models",
    );
    assert.equal(
        format("{titlePrefix}[$5]", { title: "" }),
        "siliconflowfree-mono",
    );
    assert.equal(format("{titlePrefix}[$0]"), "{titlePrefix}[$0]");
    assert.equal(format("{year}[$5]"), "{year}[$5]");
    assert.equal(format("{title}", { title: "{year} [$5]" }), "{year} [$5]");
});

test("custom author aliases use Zotero creator text without reparsing it", () => {
    const format = (
        firstCreator: string,
        template = "{author}-{year}-{titlePrefix}[$3]-{service}-{type}",
    ) =>
        buildAttachmentTitle(
            baseInput({ style: "custom", firstCreator, template }),
        );
    assert.equal(
        format("Doe and Smith"),
        "Doe and Smith-2023-A Survey of…-siliconflowfree-mono",
    );
    assert.equal(
        format("中国科学院", "{firstCreator}-{type}"),
        "中国科学院-mono",
    );
    assert.equal(format("", "{author}"), "siliconflowfree-mono");
    assert.equal(format("{year}", "{author}"), "{year}");
});

test("custom prefix without a count preserves the saved count and defaults to twenty", () => {
    const title = Array.from({ length: 25 }, (_, i) => `word${i + 1}`).join(
        " ",
    );
    for (const count of [5, 20]) {
        assert.equal(
            buildAttachmentTitle(
                baseInput({
                    title,
                    style: "custom",
                    template: "{titlePrefix}",
                    prefixLength: count,
                }),
            ),
            title.split(" ").slice(0, count).join(" ") + "…",
        );
    }
});

test("extractServiceFromAttachmentTitle preserves original service for derived attachments", () => {
    assert.equal(
        extractServiceFromAttachmentTitle("LLM Survey-deepseek-dual"),
        "deepseek",
    );
    assert.equal(
        extractServiceFromAttachmentTitle(
            "A Survey of Large Language Models-2023-openailiked-dual-cut",
        ),
        "openailiked",
    );
    assert.equal(
        extractServiceFromAttachmentTitle("Zero-Shot Paper-azure-openai-mono"),
        "azure-openai",
    );
    assert.equal(
        extractServiceFromAttachmentTitle("Paper-qwen-mt-crop-compare"),
        "qwen-mt",
    );
    assert.equal(
        extractServiceFromAttachmentTitle("deepseek-dual"),
        "deepseek",
    );
    // 未重命名的 .pdf 附件 / 无类型后缀 / 年份占位 / 命中父标题时回退为空
    assert.equal(extractServiceFromAttachmentTitle("paper-dual.pdf"), "");
    assert.equal(extractServiceFromAttachmentTitle("Plain Title"), "");
    assert.equal(extractServiceFromAttachmentTitle("LLM Survey-2024-dual"), "");
    assert.equal(
        extractServiceFromAttachmentTitle("LLM Survey-dual", ["LLM Survey"]),
        "",
    );
});

test("The import callback cannot change the title chosen by Zotero naming preferences", async () => {
    const source = fs.readFileSync(
        new URL("../src/modules/pdf2zhHelper.ts", import.meta.url),
        "utf8",
    );
    const js = ts.transpileModule(source, {
        compilerOptions: {
            module: ts.ModuleKind.CommonJS,
            target: ts.ScriptTarget.ES2022,
        },
    }).outputText;
    const prefs = {
        renameStyle: "shortTitleOrPrefix",
        renameTemplate: "{shortTitle} / {type}",
    };
    const titles: string[] = [];
    const exports: any = {};
    vm.runInNewContext(js, {
        exports,
        require: () => ({
            buildAttachmentTitle,
            getPref: (k: keyof typeof prefs) => prefs[k],
        }),
        ztoolkit: { log() {} },
        Zotero: {
            Attachments: {
                importFromFile: ({ title }: { title: string }) => {
                    titles.push(title);
                    return { id: 42 };
                },
            },
        },
    });
    const helper = exports.PDF2zhHelperFactory;
    helper.getParentItemID = () => 1;
    helper.safeStorageLeafName = (name: string) => name;
    helper.storageFileBaseName = () => "file";
    const fields = {
        title: "Draft Calibration: a longer paper",
        shortTitle: "Draft Calibration",
    };
    const item = {
        isAttachment: () => false,
        getField: (k: keyof typeof fields) => fields[k],
    };
    const add = (rename: boolean, onImported?: (id: number) => void) =>
        helper.addAttachment({
            item,
            options: { rename },
            onImported,
            attachKeys: new Set(),
            service: "bing",
            type: "crop-compare",
            fileName: "paper.pdf",
        });
    let seen;
    await add(true);
    await add(true, (id) => (seen = id));
    assert.equal(seen, 42);
    prefs.renameStyle = "custom";
    await add(true, () => {});
    await add(false, () => {});
    assert.deepEqual(titles, [
        "Draft Calibration-bing-crop-compare",
        "Draft Calibration-bing-crop-compare",
        "Draft Calibration / crop-compare",
        "paper.pdf",
    ]);
});

test("Derived attachments preserve hyphenated service names", () => {
    for (const service of [
        "index-translate",
        "hybrid-free",
        "opencode-go",
        "hymt-local",
        "bing-edge",
    ]) {
        assert.equal(
            extractServiceFromAttachmentTitle("Draft-" + service + "-dual-cut"),
            service,
        );
    }
});
