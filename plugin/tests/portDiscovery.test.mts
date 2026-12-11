import assert from "node:assert/strict";
import test from "node:test";
import { discoverLocalServerHealth as discover } from "../src/modules/pdf2zhServerErrors.ts";
const get = (ports: number[]) => async (url: string) => {
    if (!ports.includes(Number(new URL(url).port))) throw new Error("offline");
    return {
        status: 200,
        data: {
            status: "ok",
            version: "4.1.9",
            message: "PDF2zh Server is running",
        },
    };
};
test("finds alternate port and preserves healthy configured instance", async () => {
    assert.equal(
        (await discover("http://localhost:8890", get([8892]))).serverUrl,
        "http://localhost:8892",
    );
    assert.equal(
        (await discover("http://localhost:8890", get([8890, 8892]))).autoSynced,
        false,
    );
});
test("multiple instances require explicit choice", async () => {
    await assert.rejects(
        discover("http://localhost:8890", get([8891, 8892])),
        /Multiple PDF2zh/,
    );
});
test("remote, TLS, paths and credentials are not rewritten", async () => {
    for (const url of [
        "https://localhost:8890",
        "http://localhost:8890/proxy",
        "http://user:pass@localhost:8890",
        "http://example.com:8890",
    ]) {
        let calls = 0;
        await assert.rejects(
            discover(url, async () => {
                calls++;
                throw new Error("offline");
            }),
        );
        assert.equal(calls, 1);
    }
});
test("unreadable discovery file falls back to pool", async () => {
    assert.equal(
        (
            await discover("http://localhost:8890", get([8893]), {
                readDiscoveryPort: async () => {
                    throw new Error("denied");
                },
            })
        ).serverUrl,
        "http://localhost:8893",
    );
});
