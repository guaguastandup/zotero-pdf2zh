import * as omni from "../src/modules/omniPaper.ts";
import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";
import {
    wenyiExportOptions,
    wenyiPipelineOptions,
    wenyiPromptGenre,
    WENYI_DEFAULTS,
} from "../src/modules/wenyiConfig.ts";

const xhtml = fs.readFileSync(
    new URL("../addon/content/preferences.xhtml", import.meta.url),
    "utf8",
);
const js = ts.transpileModule(
    fs.readFileSync(
        new URL("../src/modules/preferenceScript.ts", import.meta.url),
        "utf8",
    ),
    {
        compilerOptions: {
            module: ts.ModuleKind.CommonJS,
            target: ts.ScriptTarget.ES2022,
        },
    },
).outputText;

function setup(saved: Record<string, unknown> = {}) {
    const prefs: Record<string, unknown> = {
        engine: "wenyi",
        mono: false,
        dual: true,
        "mono-cut": true,
        skipLastPages: 3,
        ...Object.fromEntries(
            Object.entries(WENYI_DEFAULTS).map(([key, value]) => [
                `wenyi.${key}`,
                value,
            ]),
        ),
        ...saved,
    };
    const classes = new Map(
        [
            "pdf1x-config",
            "pdf2x-config",
            "wenyi-config",
            "legacy-pdf-config",
        ].map((name) => [name, [{ style: { display: "" } }]]),
    );
    const listeners = new Map<
        string,
        (event: {
            currentTarget?: { value: string };
            target: { checked: boolean; value: string };
        }) => void
    >();
    const names = [
        ...Object.keys(WENYI_DEFAULTS).map((key) => `wenyi-${key}`),
        "disableGlossary",
        "saveGlossary",
    ];
    const controls = new Map(
        names.map((key) => [
            key,
            {
                disabled: false,
                checked: false,
                value: "",
                addEventListener: (
                    event: string,
                    listener: (event: {
                        currentTarget?: { value: string };
                        target: { checked: boolean; value: string };
                    }) => void,
                ) => listeners.set(`${key}:${event}`, listener),
            },
        ]),
    );
    const document = {
        getElementById: (id: string) =>
            controls.get(id.replace(/^zotero-prefpane-pdf2zh-/, "")) ?? null,
        createElementNS: (namespace: string) => {
            assert.equal(namespace, "http://www.w3.org/1999/xhtml");
            return {};
        },
        querySelectorAll: (selector: string) =>
            classes.get(selector.slice(1)) ?? [],
        querySelector: (selector: string) =>
            controls.get(selector.replace(/^#zotero-prefpane-pdf2zh-/, "")) ??
            null,
    };
    const context = vm.createContext({
        addon: { data: { prefs: { window: { document } } } },
        ztoolkit: { log() {} },
    });
    const exports: any = {};
    const imports: Record<string, any> = {
        "../../package.json": { config: { addonRef: "pdf2zh" } },
        "../utils/prefs": {
            getPref: (key: string) => prefs[key],
            setPref: (key: string, value: unknown) => {
                prefs[key] = value;
            },
        },
        "./omniPaper": omni,
        "./wenyiConfig": {
            wenyiExportOptions,
            wenyiPipelineOptions,
            wenyiPromptGenre,
        },
    };
    vm.runInContext(
        `(function(require, exports) {${js}
        exports.changeEngine = handleEngineChange;
        exports.bindEvents = bindPrefEvents;})`,
        context,
    )((name: string) => imports[name] ?? {}, exports);
    exports.bindEvents();
    const control = (name: string) => controls.get(name)!;
    const visible = (name: string) =>
        classes.get(name)![0].style.display !== "none";
    const check = (name: string, checked: boolean) => {
        const listener = listeners.get(`${name}:command`);
        assert.ok(listener, `${name} command listener`);
        assert.equal(control(name).disabled, false);
        control(name).checked = checked;
        listener({ target: control(name), currentTarget: control(name) });
    };
    const select = (name: string, value: string) => {
        const listener = listeners.get(`${name}:command`);
        assert.ok(listener, `${name} command listener`);
        assert.equal(control(name).disabled, false);
        control(name).value = value;
        listener({ target: control(name), currentTarget: control(name) });
    };
    return {
        change: exports.changeEngine,
        control,
        visible,
        prefs,
        check,
        select,
    };
}

test("saving extracted terms follows the extraction switch without erasing the saved choice", () => {
    const ui = setup({
        engine: "pdf2zh_next",
        disableGlossary: true,
        saveGlossary: true,
    });
    const save = ui.control("saveGlossary");
    assert.equal(save.disabled, true);
    ui.check("disableGlossary", false);
    assert.equal(save.disabled, false);
    ui.check("disableGlossary", true);
    assert.equal(save.disabled, true);
    assert.equal(ui.prefs.saveGlossary, true);
    assert.equal(
        setup({ disableGlossary: false }).control("saveGlossary").disabled,
        false,
    );
});

test("prompt genre defaults to academic and the dropdown retains either CLI style", () => {
    const dropdown = xhtml.match(
        /<menulist\s+id="zotero-prefpane-__addonRef__-wenyi-prompt_genre"[^>]*>([\s\S]*?)<\/menulist>/,
    );
    assert.ok(dropdown);
    assert.deepEqual(
        Array.from(
            dropdown[1].matchAll(/value="([^"]+)"/g),
            ([, value]) => value,
        ),
        ["academic", "literary"],
    );
    for (const saved of [undefined, ""]) {
        const ui = setup({ "wenyi.prompt_genre": saved });
        const before = { ...ui.prefs };
        ui.change("wenyi");
        assert.equal(ui.control("wenyi-prompt_genre").value, "academic");
        assert.deepEqual(ui.prefs, before);
        for (const genre of ["literary", "academic"]) {
            ui.select("wenyi-prompt_genre", genre);
            assert.deepEqual(ui.prefs, {
                ...before,
                "wenyi.prompt_genre": genre,
            });
            ui.change("pdf2zh_next");
            ui.change("wenyi");
            assert.equal(ui.control("wenyi-prompt_genre").value, genre);
            const reopened = setup(ui.prefs);
            reopened.change("wenyi");
            assert.equal(reopened.control("wenyi-prompt_genre").value, genre);
        }
    }
});

test("alignment and bilingual export default off; order is enabled only for bilingual output", () => {
    const ui = setup();
    ui.change("wenyi");
    assert.equal(ui.control("wenyi-annotation_alignment").checked, false);
    assert.equal(ui.control("wenyi-mono").checked, true);
    assert.equal(ui.control("wenyi-bilingual").checked, false);
    assert.equal(ui.control("wenyi-bilingual_order").disabled, true);
    assert.equal(ui.control("wenyi-bilingual_order").value, "target_first");
    ui.check("wenyi-bilingual", true);
    assert.equal(ui.control("wenyi-bilingual_order").disabled, false);
    ui.select("wenyi-bilingual_order", "source_first");
    ui.check("wenyi-annotation_alignment", true);
    ui.check("wenyi-mono", false);
    ui.check("wenyi-bilingual", false);
    assert.equal(ui.control("wenyi-bilingual_order").disabled, true);
    assert.equal(ui.prefs["wenyi.bilingual_order"], "source_first");
    ui.change("pdf2zh_next");
    ui.change("wenyi");
    ui.check("wenyi-bilingual", true);
    const reopened = setup(ui.prefs);
    reopened.change("wenyi");
    assert.equal(
        reopened.control("wenyi-bilingual_order").value,
        "source_first",
    );
    assert.equal(reopened.control("wenyi-bilingual_order").disabled, false);
    assert.equal(reopened.control("wenyi-annotation_alignment").checked, true);
    assert.equal(reopened.control("wenyi-mono").checked, false);
    assert.equal(reopened.prefs.mono, false);
    assert.equal(reopened.prefs.dual, true);
});

test("Wenyi editions reuse PDF2zh's per-type open behavior, not its generation preferences", () => {
    for (const type of ["mono", "dual"]) {
        assert.match(
            xhtml,
            new RegExp(
                `<checkbox\\s+id="zotero-prefpane-__addonRef__-wenyi-${type}-open"\\s+preference="extensions.zotero.__addonRef__.${type}-open"\\s*/>`,
            ),
        );
    }
    const dropdown = xhtml.match(
        /<menulist\s+id="zotero-prefpane-__addonRef__-wenyi-bilingual_order"[^>]*>([\s\S]*?)<\/menulist>/,
    );
    assert.ok(dropdown);
    assert.deepEqual(
        Array.from(
            dropdown[1].matchAll(/value="([^"]+)"/g),
            ([, value]) => value,
        ),
        ["target_first", "source_first"],
    );
});

test("engine switches show only the matching settings and preserve saved preferences", () => {
    const section = xhtml.match(
        /<vbox\b[^>]*class="legacy-pdf-config"[^>]*>[\s\S]*?<\/vbox>/,
    );
    assert.ok(section);
    assert.match(section[0], /data-l10n-id="pref-gen"/);
    assert.match(section[0], /id="zotero-prefpane-__addonRef__-mono"/);
    assert.match(section[0], /id="zotero-prefpane-__addonRef__-mono-open"/);
    const ui = setup();
    const before = { ...ui.prefs };
    for (const [engine, selected] of [
        ["wenyi", "wenyi-config"],
        ["pdf2zh_next", "pdf2x-config"],
        ["pdf2zh", "pdf1x-config"],
    ]) {
        ui.change(engine);
        for (const name of ["wenyi-config", "pdf1x-config", "pdf2x-config"]) {
            assert.equal(
                ui.visible(name),
                name === selected,
                `${engine}: ${name}`,
            );
        }
        assert.equal(ui.visible("legacy-pdf-config"), engine !== "wenyi");
        assert.deepEqual(ui.prefs, before);
    }
});

test("three-draft precision defaults off and restores the saved polish choice when disabled", () => {
    const ui = setup();
    ui.prefs.engine = "wenyi";
    ui.prefs["wenyi.translation_mode"] = "";
    ui.prefs["wenyi.polish"] = "false";
    ui.change("wenyi");
    assert.equal(ui.control("wenyi-translation_mode").checked, false);
    assert.equal(ui.control("wenyi-polish").checked, false);
    assert.equal(ui.control("wenyi-polish").disabled, false);
    ui.check("wenyi-translation_mode", true);
    assert.equal(ui.prefs["wenyi.translation_mode"], "three_draft_synthesis");
    assert.equal(ui.control("wenyi-translation_mode").checked, true);
    assert.equal(ui.control("wenyi-polish").checked, true);
    assert.equal(ui.control("wenyi-polish").disabled, true);
    assert.equal(ui.prefs["wenyi.polish"], "false");
    ui.change("pdf2zh_next");
    ui.change("wenyi");
    assert.equal(ui.control("wenyi-translation_mode").checked, true);
    const reopened = setup(ui.prefs);
    reopened.change("wenyi");
    assert.equal(reopened.control("wenyi-polish").checked, true);
    assert.equal(reopened.control("wenyi-polish").disabled, true);
    ui.check("wenyi-translation_mode", false);
    assert.equal(ui.prefs["wenyi.translation_mode"], "standard");
    assert.equal(ui.control("wenyi-polish").checked, false);
    assert.equal(ui.control("wenyi-polish").disabled, false);
});

for (const key of [
    "book_understanding",
    "polish",
    "review",
    "annotation_alignment",
    "mono",
    "bilingual",
]) {
    test(`${key} checkbox saves both states and restores them when reopened`, () => {
        const ui = setup();
        ui.change("wenyi");
        const before = { ...ui.prefs };
        for (const checked of [false, true]) {
            ui.check(`wenyi-${key}`, checked);
            assert.deepEqual(ui.prefs, {
                ...before,
                [`wenyi.${key}`]: String(checked),
            });
            const reopened = setup(ui.prefs);
            reopened.change("wenyi");
            assert.equal(reopened.control(`wenyi-${key}`).checked, checked);
        }
    });
}

test("each optional Wenyi stage has an explanatory description", () => {
    for (const key of [
        "book-understanding",
        "translation-mode",
        "polish",
        "review",
        "annotation-alignment",
    ]) {
        assert.ok(
            xhtml.includes(`data-l10n-id="pref-wenyi-${key}-description"`),
        );
    }
});

test("model controls stay in the shared LLM API editor", () => {
    assert.doesNotMatch(xhtml, /wenyi-thinking|wenyi-reasoning_effort/);
    const editor = fs.readFileSync(
        new URL("../addon/content/llmApiEditor.xhtml", import.meta.url),
        "utf8",
    );
    assert.match(editor, /deepseek_thinking_mode/);
    assert.match(editor, /deepseek_reasoning_effort/);
});

test("empty preferences display defaults without rewriting saved values", () => {
    const ui = setup();
    ui.prefs["wenyi.review"] = "";
    ui.prefs["wenyi.polish"] = "false";
    ui.prefs["wenyi.book_understanding"] = "";
    const before = { ...ui.prefs };
    ui.change("wenyi");
    assert.equal(ui.control("wenyi-review").checked, false);
    assert.equal(ui.control("wenyi-polish").checked, false);
    assert.equal(ui.control("wenyi-book_understanding").checked, false);
    assert.deepEqual(ui.prefs, before);
});

test("Wenyi controls use native checkboxes with localized labels and compatible defaults", () => {
    const registered = new Map<string, unknown>();
    vm.runInNewContext(
        fs.readFileSync(new URL("../addon/prefs.js", import.meta.url), "utf8"),
        { pref: (key: string, value: unknown) => registered.set(key, value) },
    );
    for (const [key, value] of Object.entries(WENYI_DEFAULTS)) {
        assert.equal(
            registered.get(`__prefsPrefix__.wenyi.${key}`),
            value,
            key,
        );
        if (key === "prompt_genre" || key === "bilingual_order") continue;
        const checkbox = xhtml.match(
            new RegExp(
                `<checkbox\\s+id="zotero-prefpane-__addonRef__-wenyi-${key}"[^>]*/>`,
            ),
        );
        assert.ok(checkbox, key);
        // String-valued preferences must not use Zotero's boolean checkbox binding.
        assert.doesNotMatch(checkbox[0], /\bpreference=/);
        assert.match(
            xhtml,
            new RegExp(
                `<html:label\\s+for="zotero-prefpane-__addonRef__-wenyi-${key}"\\s+data-l10n-id="pref-[^"]+"\\s*/>`,
            ),
        );
    }
    for (const key of ["thinking", "reasoning_effort", "max_concurrency"]) {
        assert.equal(registered.has(`__prefsPrefix__.wenyi.${key}`), false);
    }
    const ids = Array.from(
        xhtml.matchAll(/data-l10n-id="(pref-wenyi-[^"]+)"/g),
    );
    for (const language of ["en-US", "zh-CN"]) {
        const messages = fs.readFileSync(
            new URL(
                `../addon/locale/${language}/preferences.ftl`,
                import.meta.url,
            ),
            "utf8",
        );
        for (const [, id] of ids) {
            assert.match(messages, new RegExp(`^${id}\\s*=`, "m"));
        }
    }
});

test("language menus select the saved code once and keep an unknown code unchanged", () => {
    function createMenu() {
        const items: Array<{ label: string; value: string }> = [];
        const menu = {
            value: "",
            attrs: {} as Record<string, string>,
            get itemCount() {
                return items.length;
            },
            appendItem(label: string, value: string) {
                items.push({ label, value });
                return { label, value };
            },
            getItemAtIndex(index: number) {
                return items[index];
            },
            getAttribute(name: string) {
                return menu.attrs[name] ?? null;
            },
            setAttribute(name: string, value: string) {
                menu.attrs[name] = value;
            },
            addEventListener() {},
            items,
        };
        return menu;
    }
    const menus = new Map([
        ["sourceLangSelect", createMenu()],
        ["targetLangSelect", createMenu()],
    ]);
    const prefs: Record<string, unknown> = {
        sourceLang: "en",
        targetLang: "zh-CN",
    };
    const document = {
        getElementById: () => null,
        querySelectorAll: () => [],
        querySelector: (selector: string) =>
            menus.get(selector.replace(/^#zotero-prefpane-pdf2zh-/, "")) ??
            null,
    };
    const context = vm.createContext({
        addon: { data: { prefs: { window: { document } } } },
        ztoolkit: { log() {} },
    });
    const exports: { bindEvents?: () => void } = {};
    vm.runInContext(
        `(function(require, exports) {${js}
        exports.bindEvents = bindPrefEvents;})`,
        context,
    )(
        (name: string) =>
            ({
                "../../package.json": { config: { addonRef: "pdf2zh" } },
                "../utils/prefs": {
                    getPref: (key: string) => prefs[key],
                    setPref: (key: string, value: unknown) => {
                        prefs[key] = value;
                    },
                },
                "./pdf2zhTitleFormat": {
                    titlePrefixOf: () => "",
                    normalizeRenameStyle: () => "shortTitleOrPrefix",
                },
                "./omniPaper": omni,
                "./wenyiConfig": {
                    wenyiExportOptions,
                    wenyiPipelineOptions,
                    wenyiPromptGenre,
                },
            })[name] ?? {},
        exports,
    );
    exports.bindEvents?.();
    exports.bindEvents?.();
    assert.equal(menus.get("sourceLangSelect")?.value, "en");
    assert.equal(menus.get("targetLangSelect")?.value, "zh-CN");
    assert.equal(
        menus
            .get("targetLangSelect")
            ?.items.filter((item) => item.value === "zh-CN").length,
        1,
    );
    assert.deepEqual(prefs, { sourceLang: "en", targetLang: "zh-CN" });

    const custom = createMenu();
    menus.set("targetLangSelect", custom);
    prefs.targetLang = "zh-Hans";
    const fresh = {
        getElementById: () => null,
        querySelectorAll: () => [],
        querySelector: (selector: string) =>
            selector.endsWith("targetLangSelect")
                ? custom
                : selector.endsWith("sourceLangSelect")
                  ? menus.get("sourceLangSelect")
                  : null,
    };
    const customContext = vm.createContext({
        addon: { data: { prefs: { window: { document: fresh } } } },
        ztoolkit: { log() {} },
    });
    const customExports: { bindEvents?: () => void } = {};
    vm.runInContext(
        `(function(require, exports) {${js}
        exports.bindEvents = bindPrefEvents;})`,
        customContext,
    )(
        (name: string) =>
            ({
                "../../package.json": { config: { addonRef: "pdf2zh" } },
                "../utils/prefs": {
                    getPref: (key: string) => prefs[key],
                    setPref() {
                        throw new Error(
                            "language menu must not rewrite a custom code",
                        );
                    },
                },
                "./pdf2zhTitleFormat": {
                    titlePrefixOf: () => "",
                    normalizeRenameStyle: () => "shortTitleOrPrefix",
                },
                "./omniPaper": omni,
                "./wenyiConfig": {
                    wenyiExportOptions,
                    wenyiPipelineOptions,
                    wenyiPromptGenre,
                },
            })[name] ?? {},
        customExports,
    );
    customExports.bindEvents?.();
    assert.equal(custom.value, "");
    assert.equal(prefs.targetLang, "zh-Hans");
});
