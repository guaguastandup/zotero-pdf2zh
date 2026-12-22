import assert from "node:assert/strict";
import test from "node:test";
import {
    tableModeFromPref,
    supportsTableMode,
} from "../src/modules/pdf2zhTableMode.ts";

test("translating table text always requests cell-stable layout", () => {
    for (const value of [
        undefined,
        null,
        "",
        "unknown",
        false,
        "fixed",
        "preserve",
        "adaptive",
        "true",
        true,
    ]) {
        assert.equal(tableModeFromPref(value, true), "fixed");
    }
});

test("leaving table translation off keeps the source glyphs", () => {
    for (const master of [false, undefined, null, "true"]) {
        assert.equal(tableModeFromPref(true, master), "preserve");
    }
    assert.equal(tableModeFromPref(false, true), "fixed");
});

test("capabilities distinguish legacy servers from malformed responses", () => {
    assert.equal(supportsTableMode("fixed", {}), false);
    assert.equal(supportsTableMode("fixed", { tableModes: [] }), false);
    assert.equal(
        supportsTableMode("fixed", { tableModes: ["preserve", "fixed"] }),
        true,
    );
    for (const payload of [
        null,
        [],
        "invalid",
        { tableModes: null },
        { tableModes: [1] },
    ]) {
        assert.throws(() => supportsTableMode("fixed", payload));
    }
});
