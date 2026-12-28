import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import {
    bindShortcutRecorderInput,
    DEFAULT_QUICK_CONFIG_SHORTCUT,
    DISABLED_QUICK_CONFIG_SHORTCUT,
    formatShortcutForDisplay,
    matchesShortcutEvent,
    normalizeShortcutSetting,
    recordShortcutFromEvent,
} from "../src/modules/quickConfigShortcut.ts";
import { locales, messages } from "./pluginMessages.mts";

test("default 2-key Alt+P matches Windows Alt+P and macOS Option+P (KeyP producing π)", () => {
    assert.equal(DEFAULT_QUICK_CONFIG_SHORTCUT, "Alt+P");
    // Windows / Linux Alt+P
    assert.equal(
        matchesShortcutEvent(
            { code: "KeyP", key: "p", altKey: true },
            undefined,
            false,
        ),
        true,
    );
    // macOS Option+P sets event.key = "π" while physical event.code = "KeyP"
    assert.equal(
        matchesShortcutEvent(
            { code: "KeyP", key: "π", altKey: true },
            "Alt+P",
            true,
        ),
        true,
    );
    // 3-key Ctrl+Alt+P must NOT match 2-key Alt+P
    assert.equal(
        matchesShortcutEvent(
            { code: "KeyP", key: "p", altKey: true, ctrlKey: true },
            "Alt+P",
            false,
        ),
        false,
    );
    assert.equal(formatShortcutForDisplay("Alt+P", false), "Alt+P");
    assert.equal(formatShortcutForDisplay("Alt+P", true), "Option+P");
    assert.equal(formatShortcutForDisplay("Meta+E", true), "Cmd+E");
});

test("editable fields, repeated keys, IME composition, and disabled setting never fire shortcut", () => {
    assert.equal(
        matchesShortcutEvent(
            {
                code: "KeyP",
                key: "p",
                altKey: true,
                target: { tagName: "INPUT" },
            },
            "Alt+P",
            false,
        ),
        false,
    );
    assert.equal(
        matchesShortcutEvent(
            {
                code: "KeyP",
                key: "p",
                altKey: true,
                target: {
                    tagName: "DIV",
                    parentNode: { isContentEditable: true },
                },
            },
            "Alt+P",
            false,
        ),
        false,
    );
    assert.equal(
        matchesShortcutEvent(
            { code: "KeyP", key: "p", altKey: true, repeat: true },
            "Alt+P",
            false,
        ),
        false,
    );
    assert.equal(
        matchesShortcutEvent(
            { code: "KeyP", key: "p", altKey: true, isComposing: true },
            "Alt+P",
            false,
        ),
        false,
    );
    assert.equal(
        matchesShortcutEvent(
            { code: "KeyP", key: "p", altKey: true },
            DISABLED_QUICK_CONFIG_SHORTCUT,
            false,
        ),
        false,
    );
});

test("recorder captures 2-key combos, rejects bare typing, cancels on Escape, and disables on Backspace", () => {
    assert.equal(
        recordShortcutFromEvent({ code: "KeyE", key: "e", ctrlKey: true }),
        "Ctrl+E",
    );
    assert.equal(
        recordShortcutFromEvent({ code: "KeyP", key: "π", altKey: true }),
        "Alt+P",
    );
    assert.equal(recordShortcutFromEvent({ code: "F8", key: "F8" }), "F8");
    assert.equal(recordShortcutFromEvent({ code: "KeyA", key: "a" }), null);
    assert.equal(
        recordShortcutFromEvent({ code: "KeyA", key: "A", shiftKey: true }),
        null,
    );
    assert.equal(
        recordShortcutFromEvent({ code: "AltLeft", key: "Alt", altKey: true }),
        null,
    );
    assert.equal(
        recordShortcutFromEvent({ code: "Escape", key: "Escape" }),
        "cancel",
    );
    assert.equal(
        recordShortcutFromEvent({ code: "Backspace", key: "Backspace" }),
        DISABLED_QUICK_CONFIG_SHORTCUT,
    );
    assert.equal(normalizeShortcutSetting("invalid-combo"), "Alt+P");
});

test("bindShortcutRecorderInput updates, resets, and clears saved shortcut cleanly", () => {
    const handlers = new Map<string, (e?: any) => void>();
    let blurred = false;
    const input: any = {
        value: "",
        addEventListener: (ev: string, fn: (e?: any) => void) =>
            handlers.set(ev, fn),
        blur: () => {
            blurred = true;
            handlers.get("blur")?.();
        },
    };
    const resetHandlers = new Map<string, () => void>();
    const clearHandlers = new Map<string, () => void>();
    const resetBtn: any = {
        addEventListener: (ev: string, fn: () => void) =>
            resetHandlers.set(ev, fn),
    };
    const clearBtn: any = {
        addEventListener: (ev: string, fn: () => void) =>
            clearHandlers.set(ev, fn),
    };
    let saved = "Alt+P";
    bindShortcutRecorderInput({
        input,
        resetBtn,
        clearBtn,
        isMac: false,
        getText: (k) => k,
        getValue: () => saved,
        setValue: (v) => {
            saved = v;
        },
    });
    assert.equal(input.value, "Alt+P");

    handlers.get("focus")?.();
    assert.equal(input.value, "quick-shortcut-recording");
    handlers.get("keydown")?.({
        code: "KeyE",
        key: "e",
        ctrlKey: true,
        preventDefault() {},
        stopPropagation() {},
    });
    assert.equal(saved, "Ctrl+E");
    assert.equal(input.value, "Ctrl+E");
    assert.equal(blurred, true);

    clearHandlers.get("click")?.();
    assert.equal(saved, "none");
    assert.equal(input.value, "quick-shortcut-disabled");

    resetHandlers.get("click")?.();
    assert.equal(saved, "Alt+P");
    assert.equal(input.value, "Alt+P");
});

test("all Quick Config dialog messages exist in every supported locale and quickConfig.xhtml is well-formed", () => {
    const xhtml = fs.readFileSync(
        new URL("../addon/content/quickConfig.xhtml", import.meta.url),
        "utf8",
    );
    const tsSource = fs.readFileSync(
        new URL("../src/modules/quickConfig.ts", import.meta.url),
        "utf8",
    );
    for (const [, domId] of tsSource.matchAll(
        /byId(?:<[^>]+>)?\("([^"]+)"\)/g,
    )) {
        assert.match(
            xhtml,
            new RegExp(`id="${domId}"`),
            `quickConfig.xhtml missing #${domId}`,
        );
    }
    const keys = Array.from(
        tsSource.matchAll(
            /\bt\(\s*"(quick-[^"]+|omni-[^"]+|operation-[^"]+)"/g,
        ),
        ([, key]) => key,
    );
    assert.ok(keys.length >= 25);
    for (const locale of locales) {
        const dict = messages(locale, "addon");
        for (const key of keys) {
            assert.ok(dict.get(key), `${locale} missing ${key}`);
        }
    }
});
