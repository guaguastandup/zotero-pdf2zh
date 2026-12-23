import assert from "node:assert/strict";
import test from "node:test";
import {
    tableModeFromPref,
    supportsTableMode,
} from "../src/modules/pdf2zhTableMode.ts";

test("prettier tables request cell-stable layout only while table text is on", () => {
    assert.equal(tableModeFromPref(true, true), "fixed");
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
    ]) {
        assert.equal(tableModeFromPref(value, true), "");
    }
});

test("leaving table translation off keeps the source glyphs", () => {
    for (const prettier of [true, false, undefined, null, "true"]) {
        for (const master of [false, undefined, null, "true"]) {
            assert.equal(tableModeFromPref(prettier, master), "preserve");
        }
    }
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
