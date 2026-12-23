import assert from "node:assert/strict";
import test from "node:test";
import {
    tableModeFromPref,
    supportsTableMode,
} from "../src/modules/pdf2zhTableMode.ts";
import { probeServerHealth } from "../src/modules/pdf2zhServerErrors.ts";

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

test("probeServerHealth preserves tableModes for preserve capability checks", async () => {
    const health = await probeServerHealth(
        "http://127.0.0.1:8890",
        async () => ({
            status: 200,
            data: {
                status: "ok",
                version: "4.3.5",
                message: "PDF2zh Server is running",
                tableModes: ["preserve", "fixed"],
            },
        }),
    );
    assert.deepEqual(health.tableModes, ["preserve", "fixed"]);
    assert.equal(supportsTableMode("preserve", health), true);
    assert.equal(supportsTableMode("fixed", health), true);
});
