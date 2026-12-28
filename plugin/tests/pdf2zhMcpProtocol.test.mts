import assert from "node:assert/strict";
import { mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import {
    callBridgeTool,
    handleRpcMessage,
    loadBridgeDiscovery,
} from "../mcp/pdf2zh-mcp.mjs";

test("request IDs and bridge envelopes fail closed without replay", async () => {
    const dir = mkdtempSync(join(tmpdir(), "mcp-protocol-"));
    const discovery = join(dir, "discovery.json");
    const saved = process.env.PDF2ZH_MCP_DISCOVERY_FILE;
    let count = 0;
    let code = 200;
    let rawResponse = false;
    let reply: any = {
        instance_id: "fixture-instance",
        ok: true,
        tool: "pdf2zh_apply",
        result: { run_id: "run-fixture" },
    };
    const server = createServer((req, res) => {
        count += 1;
        req.resume();
        req.on("end", () => {
            res.writeHead(code, { "Content-Type": "application/json" });
            res.end(rawResponse ? "invalid JSON" : JSON.stringify(reply));
        });
    });
    await new Promise<void>((resolve) =>
        server.listen(0, "127.0.0.1", resolve),
    );
    const addr = server.address();
    assert.ok(addr && typeof addr === "object");
    const entry: any = {
        service: "pdf2zh-mcp",
        schema_version: 1,
        token: "fixture-token-0123456789",
        instance_id: "fixture-instance",
        endpoint: `http://127.0.0.1:${addr.port}/pdf2zh-mcp/v1`,
    };
    const write = () => writeFileSync(discovery, JSON.stringify(entry));
    write();
    process.env.PDF2ZH_MCP_DISCOVERY_FILE = discovery;
    try {
        const call: any = {
            jsonrpc: "2.0",
            method: "tools/call",
            params: { name: "pdf2zh_apply", arguments: {} },
        };
        assert.equal(await handleRpcMessage(call), null);
        for (const id of [null, true, 1.5, {}, []]) {
            const result = await handleRpcMessage({ ...call, id });
            assert.equal(result?.error?.code, -32600);
        }
        assert.equal(count, 0);
        const nullArguments = await handleRpcMessage({
            ...call,
            id: 7,
            params: { name: "pdf2zh_apply", arguments: null },
        });
        assert.equal(nullArguments?.error?.code, -32602);
        assert.equal(count, 0);
        const validApply = await handleRpcMessage({ ...call, id: 0 });
        assert.equal(validApply?.id, 0);
        assert.equal(validApply?.result?.isError, false);
        assert.equal(
            validApply?.result?.structuredContent?.run_id,
            "run-fixture",
        );
        assert.equal((await handleRpcMessage({ ...call, id: "ok" }))?.id, "ok");
        assert.equal(count, 2);
        assert.equal(
            await handleRpcMessage({
                jsonrpc: "2.0",
                method: "notifications/initialized",
            }),
            null,
        );
        const init = await handleRpcMessage({
            jsonrpc: "2.0",
            id: 3,
            method: "initialize",
            params: { protocolVersion: "9999-01-01" },
        });
        assert.equal(init?.result?.protocolVersion, "2025-06-18");
        assert.equal(
            (
                await handleRpcMessage({
                    jsonrpc: "2.0",
                    id: 4,
                    method: "initialize",
                    params: { protocolVersion: "2024-11-05" },
                })
            )?.result?.protocolVersion,
            "2024-11-05",
        );
        for (const bad of ["", " ", 7, null]) {
            entry.instance_id = bad;
            write();
            assert.throws(() => loadBridgeDiscovery(), /discovery/);
        }
        entry.instance_id = "fixture-instance";
        write();
        const badResponses = [
            {
                instance_id: "fixture-instance",
                ok: true,
                tool: "pdf2zh_apply",
                result: {},
            },
            {
                instance_id: "fixture-instance",
                ok: true,
                tool: "pdf2zh_apply",
                result: { run_id: "" },
            },
            {
                instance_id: "fixture-instance",
                ok: true,
                tool: "pdf2zh_apply",
                result: { run_id: 123 },
            },
            {
                instance_id: "fixture-instance",
                ok: true,
                tool: "pdf2zh_apply",
                result: { run_id: "wrong" },
            },
            { ok: true, tool: "pdf2zh_apply", result: {} },
            { instance_id: "", ok: true, tool: "pdf2zh_apply", result: {} },
            { instance_id: 5, ok: true, tool: "pdf2zh_apply", result: {} },
            {
                instance_id: "other",
                ok: true,
                tool: "pdf2zh_apply",
                result: {},
            },
            { instance_id: "fixture-instance", ok: true, tool: "pdf2zh_apply" },
            {
                instance_id: "fixture-instance",
                ok: true,
                tool: "pdf2zh_health",
                result: {},
            },
            {
                instance_id: "fixture-instance",
                ok: false,
                error: { code: "bad" },
            },
            {
                instance_id: "fixture-instance",
                ok: false,
                error: { code: "bad", message: "valid", recovery: {} },
            },
        ];
        for (const response of badResponses) {
            reply = response;
            code = response.ok === false ? 400 : 200;
            const before = count;
            await assert.rejects(
                callBridgeTool("pdf2zh_apply", {}),
                (err: any) => /核实|确认/.test(err.recovery),
            );
            assert.equal(count, before + 1);
        }
        reply = {
            instance_id: "fixture-instance",
            ok: true,
            tool: "pdf2zh_apply",
            result: {},
        };
        code = 500;
        await assert.rejects(callBridgeTool("pdf2zh_apply", {}), (err: any) =>
            /核实/.test(err.recovery),
        );
        rawResponse = true;
        code = 200;
        await assert.rejects(callBridgeTool("pdf2zh_apply", {}), (err: any) =>
            /核实/.test(err.recovery),
        );
        rawResponse = false;
        reply = {
            instance_id: "fixture-instance",
            ok: false,
            error: { code: "denied", message: "synthetic denied" },
        };
        code = 400;
        await assert.rejects(
            callBridgeTool("pdf2zh_apply", {}),
            (err: any) => err.code === "denied",
        );
        const sensitive = ["private", "fixture", "value"].join("-");
        reply.error.message = `failed at C:\\Users\\Example\\paper.pdf; token=${sensitive}`;
        const sanitized = JSON.stringify(
            await handleRpcMessage({ ...call, id: 12 }),
        );
        assert.ok(!sanitized.includes(sensitive));
        assert.ok(!sanitized.includes("Example"));
    } finally {
        if (saved === undefined) delete process.env.PDF2ZH_MCP_DISCOVERY_FILE;
        else process.env.PDF2ZH_MCP_DISCOVERY_FILE = saved;
        await new Promise<void>((resolve, reject) =>
            server.close((err) => (err ? reject(err) : resolve())),
        );
        rmSync(dir, { recursive: true, force: true });
    }
});
