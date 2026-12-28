import assert from "node:assert/strict";
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer, type Server } from "node:http";
import { homedir, tmpdir } from "node:os";
import { join } from "node:path";
import process from "node:process";
import test from "node:test";

import {
    MCP_BRIDGE_DISCOVERY_FILENAME,
    validateToolArguments,
} from "../src/modules/pdf2zhMcpContract.ts";
import {
    McpClientError,
    errorResultPayload,
    handleRpcMessage,
    loadBridgeDiscovery,
    discoveryFilePath,
    redactPublic,
} from "../mcp/pdf2zh-mcp.mjs";

test("stdio masks paths and quoted credentials containing spaces", () => {
    const raw = `open C:\\Users\\Jane Doe\\private.pdf failed; apiKey="alpha beta"`;
    const output = JSON.stringify(redactPublic({ error: raw }));
    for (const part of ["Jane", "Doe", "private.pdf", "alpha", "beta"])
        assert.ok(!output.includes(part));
    const nested: any = redactPublic({
        apiKey: "not-labeled-secret",
        nested: { extraData: { custom: "private" } },
        hasApiKey: true,
    });
    assert.equal(nested.apiKey, "[REDACTED]");
    assert.equal(nested.nested.extraData, "[REDACTED]");
    assert.equal(nested.hasApiKey, true);
});

const GOOD_TOKEN = "test-bridge-token-0123456789abcdef";
const INSTANCE_ID = "inst-stdio-test";

function createStdioClient(proc: ChildProcessWithoutNullStreams) {
    let nextId = 0;
    let buffer = "";
    const pending = new Map<
        number,
        { resolve: (v: any) => void; timer: any }
    >();
    const methods: string[] = [];

    proc.stdout.on("data", (chunk: Buffer) => {
        buffer += chunk.toString("utf8");
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";
        for (const line of lines) {
            if (!line.trim()) continue;
            const msg = JSON.parse(line);
            if (
                msg.id !== undefined &&
                msg.id !== null &&
                pending.has(msg.id)
            ) {
                const p = pending.get(msg.id)!;
                clearTimeout(p.timer);
                pending.delete(msg.id);
                p.resolve(msg);
            } else if (typeof msg.method === "string") {
                methods.push(msg.method);
            }
        }
    });

    const raw = (obj: unknown) => {
        proc.stdin.write(`${JSON.stringify(obj)}\n`);
    };

    const request = (method: string, params?: unknown) =>
        new Promise<any>((resolve, reject) => {
            const id = ++nextId;
            const timer = setTimeout(() => {
                pending.delete(id);
                reject(
                    new Error(`Timed out waiting for RPC ${method} (#${id})`),
                );
            }, 6000);
            pending.set(id, { resolve, timer });
            raw({
                jsonrpc: "2.0",
                id,
                method,
                ...(params !== undefined ? { params } : {}),
            });
        });

    return {
        request,
        raw,
        methods: () => methods.slice(),
        pendingCount: () => pending.size,
    };
}

function parseToolJson(resp: any) {
    assert.ok(resp.result, `Expected MCP result, got ${JSON.stringify(resp)}`);
    assert.equal(Array.isArray(resp.result.content), true);
    return JSON.parse(resp.result.content[0].text);
}

function listen(server: Server): Promise<number> {
    return new Promise((resolve) => {
        server.listen(0, "127.0.0.1", () => {
            const addr = server.address();
            assert.ok(addr && typeof addr === "object");
            resolve(addr.port);
        });
    });
}

function closeServer(server: Server): Promise<void> {
    return new Promise((resolve) => server.close(() => resolve()));
}

async function spawnMcp(env: Record<string, string>) {
    const proc = spawn(process.execPath, ["mcp/pdf2zh-mcp.mjs"], {
        cwd: process.cwd(),
        env: { ...process.env, ...env },
        stdio: ["pipe", "pipe", "pipe"],
    });
    let stderr = "";
    proc.stderr.on("data", (d: Buffer) => {
        stderr += d.toString("utf8");
    });
    return { proc, client: createStdioClient(proc), getStderr: () => stderr };
}

test("real stdio child completes initialize, tools/list and all four tool calls with strict errors", async (t) => {
    const tempDir = mkdtempSync(join(tmpdir(), "pdf2zh-mcp-stdio-"));
    const discPath = join(tempDir, "bridge.json");
    let applyCount = 0;
    const receivedBodies: any[] = [];
    const authHeaders: string[] = [];

    const server = createServer((req, res) => {
        let raw = "";
        req.setEncoding("utf8");
        req.on("data", (c) => {
            raw += c;
        });
        req.on("end", () => {
            authHeaders.push(String(req.headers.authorization || ""));
            const body = JSON.parse(raw || "{}");
            receivedBodies.push(body);

            if (
                req.headers.origin ||
                String(req.headers["user-agent"] || "").startsWith("Mozilla/")
            ) {
                res.writeHead(403, { "Content-Type": "application/json" });
                res.end(
                    JSON.stringify({
                        ok: false,
                        error: {
                            code: "forbidden_origin",
                            message: "origin blocked",
                        },
                    }),
                );
                return;
            }
            if (req.headers.authorization !== `Bearer ${GOOD_TOKEN}`) {
                res.writeHead(401, { "Content-Type": "application/json" });
                res.end(
                    JSON.stringify({
                        instance_id: INSTANCE_ID,
                        ok: false,
                        error: {
                            code: "unauthorized",
                            message: "Invalid bridge token",
                            recovery: "重启本机桥生成新令牌",
                        },
                    }),
                );
                return;
            }
            const replyOk = (result: unknown) => {
                res.writeHead(200, { "Content-Type": "application/json" });
                res.end(
                    JSON.stringify({
                        instance_id: INSTANCE_ID,
                        ok: true,
                        tool: body.tool,
                        result,
                    }),
                );
            };
            const replyErr = (err: any, status = err.bridgeStatus || 400) => {
                res.writeHead(status, { "Content-Type": "application/json" });
                res.end(
                    JSON.stringify({
                        instance_id: INSTANCE_ID,
                        ok: false,
                        error: {
                            code: err.code,
                            message: err.message,
                            recovery: err.recovery || null,
                        },
                    }),
                );
            };
            try {
                if (body.tool === "pdf2zh_health") {
                    return replyOk({
                        ok: true,
                        bridge: { running: true },
                        plugin: { alive: true },
                        server: { reachable: true, version: "synthetic" },
                    });
                }
                if (body.tool === "pdf2zh_plan") {
                    if (body.arguments?.item_key === "SLOW0001") {
                        // Simulate a slow bridge beyond client timeout; respond after 1.5s.
                        setTimeout(() => {
                            try {
                                replyOk({ late: true });
                            } catch {
                                // response already closed
                            }
                        }, 1500);
                        return;
                    }
                    const args = validateToolArguments(
                        "pdf2zh_plan",
                        body.arguments,
                    );
                    return replyOk({
                        plan_id: "plan-stdio-1",
                        item_key: args.item_key,
                        executable: true,
                    });
                }
                if (body.tool === "pdf2zh_apply") {
                    validateToolArguments("pdf2zh_apply", body.arguments);
                    applyCount++;
                    return replyOk({
                        run_id:
                            applyCount > 1
                                ? `run-stdio-${applyCount}`
                                : "run-stdio-1",
                        state: "running",
                    });
                }
                if (body.tool === "pdf2zh_status") {
                    validateToolArguments("pdf2zh_status", body.arguments);
                    return replyOk({
                        run_id: body.arguments.run_id,
                        state: "succeeded",
                        bilingual_attachment_key: "DUALST01",
                    });
                }
                return replyErr({
                    code: "unknown_tool",
                    message: "unknown tool",
                    bridgeStatus: 400,
                });
            } catch (err) {
                return replyErr(err);
            }
        });
    });
    const port = await listen(server);
    writeFileSync(
        discPath,
        JSON.stringify({
            service: "pdf2zh-mcp",
            schema_version: 1,
            instance_id: INSTANCE_ID,
            endpoint: `http://127.0.0.1:${port}/pdf2zh-mcp/v1`,
            token: GOOD_TOKEN,
        }),
        "utf8",
    );

    const { proc, client, getStderr } = await spawnMcp({
        PDF2ZH_MCP_DISCOVERY_FILE: discPath,
        PDF2ZH_MCP_TIMEOUT_MS: "400",
    });

    try {
        const init = await client.request("initialize", {
            protocolVersion: "2025-06-18",
            capabilities: {},
            clientInfo: { name: "pdf2zh-test-client", version: "1.0" },
        });
        assert.equal(init.result.protocolVersion, "2025-06-18");
        assert.equal(init.result.serverInfo.name, "zotero-pdf2zh-mcp");
        assert.ok(init.result.capabilities.tools);

        // Notification produces no JSON-RPC response.
        const beforeMethods = client.methods().length;
        client.raw({ jsonrpc: "2.0", method: "notifications/initialized" });
        await new Promise((r) => setTimeout(r, 60));
        assert.equal(client.methods().length, beforeMethods);

        const list = await client.request("tools/list");
        const names = list.result.tools.map((tool: any) => tool.name);
        assert.deepEqual(names, [
            "pdf2zh_health",
            "pdf2zh_plan",
            "pdf2zh_apply",
            "pdf2zh_status",
        ]);
        for (const tool of list.result.tools) {
            assert.equal(tool.inputSchema.additionalProperties, false);
        }

        const healthResp = await client.request("tools/call", {
            name: "pdf2zh_health",
            arguments: {},
        });
        assert.equal(healthResp.result.isError, false);
        assert.equal(parseToolJson(healthResp).bridge.running, true);

        const planResp = await client.request("tools/call", {
            name: "pdf2zh_plan",
            arguments: { item_key: "SRCA0001" },
        });
        assert.equal(planResp.result.isError, false);
        assert.equal(parseToolJson(planResp).plan_id, "plan-stdio-1");

        // Invalid plan arguments reach bridge contract and return structured error.
        const badPlan = await client.request("tools/call", {
            name: "pdf2zh_plan",
            arguments: { item_key: "../etc" },
        });
        assert.equal(badPlan.result.isError, true);
        assert.equal(parseToolJson(badPlan).error.code, "invalid_item_key");

        // Unapproved apply is rejected; bridge never received a valid apply.
        const unapproved = await client.request("tools/call", {
            name: "pdf2zh_apply",
            arguments: { plan_id: "plan-stdio-1", user_approved: false },
        });
        assert.equal(unapproved.result.isError, true);
        assert.equal(parseToolJson(unapproved).error.code, "approval_required");
        assert.equal(applyCount, 0);

        // Explicitly approved apply + status roundtrip.
        const apply = await client.request("tools/call", {
            name: "pdf2zh_apply",
            arguments: { plan_id: "plan-stdio-1", user_approved: true },
        });
        assert.equal(apply.result.isError, false);
        assert.equal(parseToolJson(apply).run_id, "run-stdio-1");
        assert.equal(applyCount, 1);

        const status = await client.request("tools/call", {
            name: "pdf2zh_status",
            arguments: { run_id: "run-stdio-1" },
        });
        assert.equal(status.result.isError, false);
        assert.equal(
            parseToolJson(status).bilingual_attachment_key,
            "DUALST01",
        );

        // Timeout on slow call: exactly ONE request reaches server (never auto-retried).
        const beforeSlow = receivedBodies.filter(
            (b) => b.arguments?.item_key === "SLOW0001",
        ).length;
        const slow = await client.request("tools/call", {
            name: "pdf2zh_plan",
            arguments: { item_key: "SLOW0001" },
        });
        assert.equal(slow.result.isError, true);
        assert.equal(parseToolJson(slow).error.code, "bridge_timeout");
        const afterSlow = receivedBodies.filter(
            (b) => b.arguments?.item_key === "SLOW0001",
        ).length;
        assert.equal(afterSlow - beforeSlow, 1);

        assert.ok(authHeaders.every((h) => h === `Bearer ${GOOD_TOKEN}`));
        assert.ok(
            !getStderr().includes(GOOD_TOKEN),
            "token not logged to stderr",
        );
    } finally {
        proc.kill("SIGKILL");
        await closeServer(server);
        rmSync(tempDir, { recursive: true, force: true });
    }
});

test("default discovery path matches the filename written by the bridge", () => {
    const prev = process.env.PDF2ZH_MCP_DISCOVERY_FILE;
    delete process.env.PDF2ZH_MCP_DISCOVERY_FILE;
    try {
        const expected = join(
            homedir(),
            ".pdf2zh-mcp",
            MCP_BRIDGE_DISCOVERY_FILENAME,
        );
        assert.equal(discoveryFilePath(), expected);
        const syntheticMissing = join(
            tmpdir(),
            "pdf2zh-mcp-does-not-exist",
            "discovery.json",
        );
        assert.throws(
            () => loadBridgeDiscovery(syntheticMissing),
            (err: any) =>
                err.code === "bridge_discovery_missing" &&
                !String(err.message).includes(syntheticMissing),
        );
    } finally {
        if (prev === undefined) delete process.env.PDF2ZH_MCP_DISCOVERY_FILE;
        else process.env.PDF2ZH_MCP_DISCOVERY_FILE = prev;
    }
});

test("default-off or missing bridge: health reports offline cleanly, plan/apply fail safely without network", async () => {
    const tempDir = mkdtempSync(join(tmpdir(), "pdf2zh-mcp-offline-"));
    const missingPath = join(tempDir, "does-not-exist.json");
    const prev = process.env.PDF2ZH_MCP_DISCOVERY_FILE;
    process.env.PDF2ZH_MCP_DISCOVERY_FILE = missingPath;
    try {
        const health = (await handleRpcMessage({
            jsonrpc: "2.0",
            id: 1,
            method: "tools/call",
            params: { name: "pdf2zh_health", arguments: {} },
        })) as any;
        assert.equal(health.result.isError, false);
        const healthPayload = JSON.parse(health.result.content[0].text);
        assert.equal(healthPayload.ok, false);
        assert.equal(healthPayload.bridge.running, false);
        assert.ok(healthPayload.recovery.includes("Zotero"));

        const plan = (await handleRpcMessage({
            jsonrpc: "2.0",
            id: 2,
            method: "tools/call",
            params: {
                name: "pdf2zh_plan",
                arguments: { item_key: "SRCA0001" },
            },
        })) as any;
        assert.equal(plan.result.isError, true);
        assert.equal(
            JSON.parse(plan.result.content[0].text).error.code,
            "bridge_discovery_missing",
        );

        // Also verify through a spawned stdio child with default-off configuration.
        const { proc, client } = await spawnMcp({
            PDF2ZH_MCP_DISCOVERY_FILE: missingPath,
        });
        try {
            await client.request("initialize", {
                protocolVersion: "2024-11-05",
            });
            const resp = await client.request("tools/call", {
                name: "pdf2zh_apply",
                arguments: { plan_id: "plan-1", user_approved: true },
            });
            assert.equal(resp.result.isError, true);
            assert.equal(
                parseToolJson(resp).error.code,
                "bridge_discovery_missing",
            );
        } finally {
            proc.kill("SIGKILL");
        }
    } finally {
        if (prev === undefined) delete process.env.PDF2ZH_MCP_DISCOVERY_FILE;
        else process.env.PDF2ZH_MCP_DISCOVERY_FILE = prev;
        rmSync(tempDir, { recursive: true, force: true });
    }
});

test("client refuses non-loopback discovery URLs and never leaks tokens on 401", async () => {
    const tempDir = mkdtempSync(join(tmpdir(), "pdf2zh-mcp-sec-"));
    const discPath = join(tempDir, "bridge.json");
    const secretWrongToken = "secret-wrong-token-abcdef123456";
    try {
        // Non-loopback discovery must be rejected locally before sending any packet.
        writeFileSync(
            discPath,
            JSON.stringify({
                service: "pdf2zh-mcp",
                schema_version: 1,
                instance_id: INSTANCE_ID,
                endpoint: "http://evil.example:23119/pdf2zh-mcp/v1",
                token: GOOD_TOKEN,
            }),
            "utf8",
        );
        assert.throws(
            () => loadBridgeDiscovery(discPath),
            (err: any) => err.code === "bridge_endpoint_rejected",
        );

        // Non-default path in discovery is rejected too (prevents redirecting token).
        writeFileSync(
            discPath,
            JSON.stringify({
                service: "pdf2zh-mcp",
                schema_version: 1,
                instance_id: INSTANCE_ID,
                endpoint: "http://127.0.0.1:23119/other/path",
                token: GOOD_TOKEN,
            }),
            "utf8",
        );
        assert.throws(() => loadBridgeDiscovery(discPath));

        // Wrong token against a live local server: 401 surfaces structured code without token text.
        const server = createServer((_req, res) => {
            res.writeHead(401, { "Content-Type": "application/json" });
            res.end(
                JSON.stringify({
                    instance_id: INSTANCE_ID,
                    ok: false,
                    error: {
                        code: "unauthorized",
                        message: "Invalid bridge token",
                        recovery: "重新启用桥",
                    },
                }),
            );
        });
        const port = await listen(server);
        writeFileSync(
            discPath,
            JSON.stringify({
                service: "pdf2zh-mcp",
                schema_version: 1,
                instance_id: INSTANCE_ID,
                endpoint: `http://127.0.0.1:${port}/pdf2zh-mcp/v1`,
                token: secretWrongToken,
            }),
            "utf8",
        );
        const prev = process.env.PDF2ZH_MCP_DISCOVERY_FILE;
        process.env.PDF2ZH_MCP_DISCOVERY_FILE = discPath;
        try {
            const plan = (await handleRpcMessage({
                jsonrpc: "2.0",
                id: 9,
                method: "tools/call",
                params: {
                    name: "pdf2zh_plan",
                    arguments: { item_key: "SRCA0001" },
                },
            })) as any;
            assert.equal(plan.result.isError, true);
            const text = plan.result.content[0].text;
            assert.equal(JSON.parse(text).error.code, "unauthorized");
            assert.ok(!text.includes(secretWrongToken));
        } finally {
            if (prev === undefined)
                delete process.env.PDF2ZH_MCP_DISCOVERY_FILE;
            else process.env.PDF2ZH_MCP_DISCOVERY_FILE = prev;
            await closeServer(server);
        }
    } finally {
        rmSync(tempDir, { recursive: true, force: true });
    }
});

test("errorResultPayload and redactPublic safely wrap unknown, nested and credential errors", () => {
    const forbidden = [
        "/home/synthetic",
        "synthetic",
        "O'Brien",
        "Brien",
        "Synthetic",
        "paper.pdf",
        "sk-supersecret99",
        "top-secret-api-value",
    ];
    const cases = [
        errorResultPayload(
            new Error(String.raw`failed C:/Users/O'Brien\Synthetic\paper.pdf`),
        ),
        errorResultPayload("failed path=/home/synthetic/paper.pdf"),
        errorResultPayload(
            new McpClientError(
                String.raw`bad code path=/home/synthetic`,
                String.raw`failed C:/Users/O'Brien\Synthetic\paper.pdf`,
                String.raw`inspect /home/synthetic/dir/paper.pdf or https://api.example.com/v1?key=sk-supersecret99`,
                {
                    nested: {
                        reason: String.raw`path=/home/synthetic/paper.pdf`,
                        list: [
                            String.raw`C:/Users/O'Brien\Synthetic\paper.pdf`,
                            "file:///home/synthetic/paper.pdf",
                        ],
                    },
                    apiKey: "top-secret-api-value",
                },
            ),
        ),
        errorResultPayload(
            new McpClientError(
                "bridge_timeout",
                "调用本机桥超时",
                String.raw`若提示 C:/Users/O'Brien\Synthetic\paper.pdf 请忽略路径`,
            ),
        ),
    ];
    for (const payload of cases) {
        const text = JSON.stringify(payload);
        for (const frag of forbidden)
            assert.ok(!text.includes(frag), `payload leaked ${frag}: ${text}`);
        assert.ok(payload.error.code);
        assert.ok(payload.error.message);
        assert.ok(payload.error.recovery !== "");
    }
    assert.equal(cases[0].error.code, "mcp_client_error");
    assert.equal(cases[2].error.code, "mcp_client_error");
    assert.equal(cases[2].error.details.apiKey, "[REDACTED]");
    assert.equal(cases[3].error.code, "bridge_timeout");
});

test("handleRpcMessage sanitizes unknown tool and method labels including exact counterexample strings", async () => {
    const inputs = [
        "failed path=/home/synthetic/paper.pdf",
        String.raw`failed C:/Users/O'Brien\Synthetic\paper.pdf`,
    ];
    for (const input of inputs) {
        const toolResp: any = await handleRpcMessage({
            jsonrpc: "2.0",
            id: 101,
            method: "tools/call",
            params: { name: input, arguments: {} },
        });
        assert.equal(toolResp.error.code, -32602);
        assert.ok(toolResp.error.message.includes("<invalid-name>"));
        const methodResp: any = await handleRpcMessage({
            jsonrpc: "2.0",
            id: 102,
            method: input,
        });
        assert.equal(methodResp.error.code, -32601);
        assert.ok(methodResp.error.message.includes("<invalid-name>"));
        for (const resp of [toolResp, methodResp]) {
            const raw = JSON.stringify(resp);
            for (const frag of [
                "/home/synthetic",
                "synthetic",
                "O'Brien",
                "Brien",
                "Synthetic",
                "paper.pdf",
            ])
                assert.ok(!raw.includes(frag), `RPC echo leaked ${frag}`);
        }
    }
    const nonStringMethod: any = await handleRpcMessage({
        jsonrpc: "2.0",
        id: 103,
        method: 123 as any,
    });
    assert.equal(nonStringMethod.error.code, -32600);

    const goodToolLabel: any = await handleRpcMessage({
        jsonrpc: "2.0",
        id: 104,
        method: "tools/call",
        params: { name: "pdf2zh_unknown", arguments: {} },
    });
    assert.ok(goodToolLabel.error.message.includes("pdf2zh_unknown"));
    const goodMethodLabel: any = await handleRpcMessage({
        jsonrpc: "2.0",
        id: 105,
        method: "tools/unknown",
    });
    assert.ok(goodMethodLabel.error.message.includes("tools/unknown"));
});

test("stdio child redacts path-bearing bridge, health and discovery errors across text and structured results", async () => {
    const tempDir = mkdtempSync(join(tmpdir(), "pdf2zh-stdio-test-"));
    const discPath = join(tempDir, "bridge.json");
    let mode = "path_error";
    const server = createServer((req, res) => {
        let raw = "";
        req.setEncoding("utf8");
        req.on("data", (c) => {
            raw += c;
        });
        req.on("end", () => {
            const body = JSON.parse(raw || "{}");
            if (body.tool === "pdf2zh_health") {
                res.writeHead(503, { "Content-Type": "application/json" });
                res.end(
                    JSON.stringify({
                        instance_id: INSTANCE_ID,
                        ok: false,
                        error: {
                            code: "mcp_disabled",
                            message: String.raw`bridge failed at C:/Users/O'Brien\Synthetic\paper.pdf`,
                            recovery: "在 PDF2zh 设置中启用 MCP 本机桥后重试",
                        },
                    }),
                );
                return;
            }
            if (mode === "non_json") {
                res.writeHead(502, { "Content-Type": "text/plain" });
                res.end(
                    String.raw`upstream failed path=/home/synthetic/paper.pdf C:/Users/O'Brien\Synthetic\paper.pdf`,
                );
                return;
            }
            res.writeHead(400, { "Content-Type": "application/json" });
            res.end(
                JSON.stringify({
                    instance_id: INSTANCE_ID,
                    ok: false,
                    error: {
                        code: "preflight_or_validation_failed",
                        message: "failed path=/home/synthetic/paper.pdf",
                        recovery:
                            String.raw`检查 C:/Users/O'Brien\Synthetic\paper.pdf` +
                            " token=sk-supersecret99",
                        details: {
                            path: String.raw`C:/Users/O'Brien\Synthetic`,
                            apiKey: "top-secret-api-value",
                        },
                    },
                }),
            );
        });
    });
    const port = await listen(server);
    writeFileSync(
        discPath,
        JSON.stringify({
            service: "pdf2zh-mcp",
            schema_version: 1,
            instance_id: INSTANCE_ID,
            endpoint: `http://127.0.0.1:${port}/pdf2zh-mcp/v1`,
            token: GOOD_TOKEN,
        }),
        "utf8",
    );

    const { proc, client, getStderr } = await spawnMcp({
        PDF2ZH_MCP_DISCOVERY_FILE: discPath,
        PDF2ZH_MCP_TIMEOUT_MS: "1500",
    });
    const forbidden = [
        "/home/synthetic",
        "synthetic",
        "O'Brien",
        "Brien",
        "Synthetic",
        "paper.pdf",
        "sk-supersecret99",
        "top-secret-api-value",
    ];
    try {
        await client.request("initialize", {
            protocolVersion: "2025-06-18",
        });
        const plan = await client.request("tools/call", {
            name: "pdf2zh_plan",
            arguments: { item_key: "SRCA0002" },
        });
        assert.equal(plan.result.isError, true);
        const planRaw = plan.result.content[0].text;
        const planPayload = JSON.parse(planRaw);
        assert.equal(planPayload.error.code, "preflight_or_validation_failed");
        assert.ok(planPayload.error.message);
        assert.ok(typeof planPayload.error.recovery === "string");

        const health = await client.request("tools/call", {
            name: "pdf2zh_health",
            arguments: {},
        });
        assert.equal(health.result.isError, false);
        assert.equal(health.result.structuredContent.ok, false);
        assert.equal(health.result.structuredContent.bridge.running, false);
        const healthText = health.result.content[0].text;

        mode = "non_json";
        const badJson = await client.request("tools/call", {
            name: "pdf2zh_plan",
            arguments: { item_key: "SRCA0001" },
        });
        assert.equal(badJson.result.isError, true);
        assert.equal(parseToolJson(badJson).error.code, "bridge_bad_response");
        const badJsonRaw = badJson.result.content[0].text;

        const combined = [
            planRaw,
            JSON.stringify(planPayload),
            healthText,
            JSON.stringify(health.result.structuredContent),
            badJsonRaw,
            getStderr(),
        ].join("\n");
        for (const frag of forbidden)
            assert.ok(!combined.includes(frag), `stdio child leaked ${frag}`);
        assert.ok(!getStderr().includes(GOOD_TOKEN));
    } finally {
        proc.kill("SIGKILL");
        await closeServer(server);
    }

    const prev = process.env.PDF2ZH_MCP_DISCOVERY_FILE;
    process.env.PDF2ZH_MCP_DISCOVERY_FILE = String.raw`C:/Users/O'Brien\Synthetic\missing-discovery.json`;
    try {
        const missingResp: any = await handleRpcMessage({
            jsonrpc: "2.0",
            id: 77,
            method: "tools/call",
            params: {
                name: "pdf2zh_plan",
                arguments: { item_key: "SRCA0001" },
            },
        });
        assert.equal(missingResp.result.isError, true);
        const payload = JSON.parse(missingResp.result.content[0].text);
        assert.equal(payload.error.code, "bridge_discovery_missing");
        const raw = missingResp.result.content[0].text;
        for (const frag of [
            "O'Brien",
            "Brien",
            "Synthetic",
            "missing-discovery.json",
        ])
            assert.ok(!raw.includes(frag), `discovery error leaked ${frag}`);
    } finally {
        if (prev === undefined) delete process.env.PDF2ZH_MCP_DISCOVERY_FILE;
        else process.env.PDF2ZH_MCP_DISCOVERY_FILE = prev;
        rmSync(tempDir, { recursive: true, force: true });
    }
});

test("redactPublic also redacts path-shaped object keys and fullwidth-bracket POSIX paths", () => {
    const value = {
        [String.raw`C:/Users/O'Brien\Synthetic\paper.pdf`]: {
            note: String.raw`path=（/opt/内参/稿件.pdf）`,
        },
        normal_key: "ok",
        "/pdf2zh-mcp/v1": "endpoint",
    };
    const out = redactPublic(value);
    const text = JSON.stringify(out);
    for (const frag of [
        "O'Brien",
        "Brien",
        "Synthetic",
        "paper.pdf",
        "/opt",
        "内参",
        "稿件.pdf",
    ])
        assert.ok(!text.includes(frag), `key/nested leak ${frag}: ${text}`);
    assert.equal(out.normal_key, "ok");
    assert.equal(out["/pdf2zh-mcp/v1"], "endpoint");
});

test("redactPublic keeps numeric token usage fields while masking secrets and bearer tokens", () => {
    const syntheticApiKey = ["sk", "abcdef123456"].join("-");
    const cleaned = redactPublic({
        usage: {
            input_tokens: 1200,
            cached_input_tokens: 120,
            output_tokens: 300,
            total_tokens: 1500,
            note: "auth token=abc123456 Bearer abcdef123456",
        },
        token: "bridge-secret-token",
        apiKey: syntheticApiKey,
        total_token_usage: { input_tokens: 10, total_tokens: 20 },
    });
    assert.deepEqual(cleaned.usage, {
        input_tokens: 1200,
        cached_input_tokens: 120,
        output_tokens: 300,
        total_tokens: 1500,
        note: "[REDACTED]",
    });
    assert.equal(cleaned.token, "[REDACTED]");
    assert.equal(cleaned.apiKey, "[REDACTED]");
    assert.equal(cleaned.total_token_usage, "[REDACTED]");
});

test("real stdio child passes pdf2zh_status usage/timing/cost numbers without redacting token keys", async () => {
    const tempDir = mkdtempSync(join(tmpdir(), "pdf2zh-mcp-stdio-stats-"));
    const discPath = join(tempDir, "bridge.json");
    const server = createServer((req, res) => {
        let raw = "";
        req.setEncoding("utf8");
        req.on("data", (c) => (raw += c));
        req.on("end", () => {
            res.writeHead(200, { "Content-Type": "application/json" });
            res.end(
                JSON.stringify({
                    instance_id: INSTANCE_ID,
                    ok: true,
                    tool: "pdf2zh_status",
                    result: {
                        run_id: "run-stdio-stats",
                        state: "succeeded",
                        bilingual_attachment_key: "ZXCV0003",
                        server_task_id: "11111111-2222-4333-8444-555555555555",
                        usage: {
                            model: "synthetic-model",
                            input_tokens: 1200,
                            cached_input_tokens: 0,
                            output_tokens: 300,
                            total_tokens: 1500,
                            source: "engine_log",
                            main_translator: {
                                input_tokens: "synthetic_secret_count",
                                extra: "synthetic_secret_extra",
                            },
                        },
                        error: { input_tokens: "synthetic_secret_wrong_path" },
                        timing: {
                            server_seconds: 4.5,
                            end_to_end_seconds: 61.13,
                        },
                        cost: { estimated_usd: 0.003, is_estimate: true },
                        token: GOOD_TOKEN,
                        message: `Bearer ${GOOD_TOKEN} C://private//paper.pdf`,
                    },
                }),
            );
        });
    });
    const port = await listen(server);
    writeFileSync(
        discPath,
        JSON.stringify({
            service: "pdf2zh-mcp",
            schema_version: 1,
            instance_id: INSTANCE_ID,
            endpoint: `http://127.0.0.1:${port}/pdf2zh-mcp/v1`,
            token: GOOD_TOKEN,
        }),
        "utf8",
    );
    const { proc, client } = await spawnMcp({
        PDF2ZH_MCP_DISCOVERY_FILE: discPath,
        PDF2ZH_MCP_TIMEOUT_MS: "4000",
    });
    try {
        await client.request("initialize", {
            protocolVersion: "2024-11-05",
            capabilities: {},
            clientInfo: { name: "stats-test", version: "1.0" },
        });
        const resp = await client.request("tools/call", {
            name: "pdf2zh_status",
            arguments: { run_id: "run-stdio-stats" },
        });
        const payload = parseToolJson(resp);
        assert.equal(payload.state, "succeeded");
        assert.equal(payload.usage.input_tokens, 1200);
        assert.equal(payload.usage.cached_input_tokens, 0);
        assert.equal(payload.usage.output_tokens, 300);
        assert.equal(payload.usage.total_tokens, 1500);
        assert.equal(payload.usage.main_translator.input_tokens, null);
        assert.equal(payload.error.input_tokens, "[REDACTED]");
        assert.equal(payload.timing.server_seconds, 4.5);
        assert.equal(payload.cost.estimated_usd, 0.003);
        const combined = JSON.stringify(resp);
        assert.ok(!combined.includes(GOOD_TOKEN), combined);
        assert.ok(!combined.includes("private"), combined);
        assert.ok(!combined.includes("synthetic_secret"), combined);
    } finally {
        proc.kill();
        await closeServer(server);
        rmSync(tempDir, { recursive: true, force: true });
    }
});
