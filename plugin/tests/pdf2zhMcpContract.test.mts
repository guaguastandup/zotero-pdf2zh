import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import test from "node:test";

import {
    MCP_RUN_STATES,
    McpBridgeError,
    cleanServerUrl,
    evaluateExistingBilingual,
    isTruthyFlag,
    normalizeStoredTranslationStatistics,
    normalizeTranslationStatistics,
    redactText,
    serverUrlIsLoopback,
    serviceRiskSummary,
    sha256Hex,
    summarizeServerConfig,
    validateToolArguments,
} from "../src/modules/pdf2zhMcpContract.ts";

test("sha256Hex matches Node crypto for vectors and binary inputs", () => {
    assert.equal(
        sha256Hex(new Uint8Array(0)),
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    );
    assert.equal(
        sha256Hex(new TextEncoder().encode("abc")),
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    );
    for (const size of [63, 64, 65, 1000, 65537, 1048576]) {
        const buf = new Uint8Array(size);
        for (let i = 0; i < size; i++) buf[i] = (i * 31 + 7) & 0xff;
        assert.equal(
            sha256Hex(buf),
            createHash("sha256").update(buf).digest("hex"),
        );
    }
});

test("redactText masks bearer tokens, API keys and URL credentials", () => {
    const bearer = ["abc", "def1234567890"].join("");
    const token = ["super", "Secret99"].join("");
    const apiKey = ["sk", "test123456789"].join("-");
    const raw = `Authorization: Bearer ${bearer} token="${token}" apiKey=${apiKey} url=http://user:pw@example.com/path  extra`;
    const out = redactText(raw);
    for (const secret of [bearer, token, apiKey, "user:pw", "pw@"]) {
        assert.ok(!out.includes(secret), `leaked secret ${secret}: ${out}`);
    }
    assert.ok(out.includes("[REDACTED]"));
    assert.ok(redactText("x".repeat(500), 40).length <= 40);
});

test("redaction removes paths and quoted credentials containing spaces", () => {
    const raw = `open C:\\Users\\Jane Doe\\private.pdf failed; apiKey="alpha beta"; token='gamma delta'`;
    const sanitized = redactText(raw);
    for (const part of [
        "Jane",
        "Doe",
        "private.pdf",
        "alpha",
        "beta",
        "gamma",
        "delta",
    ])
        assert.ok(!sanitized.includes(part));
});

test("cleanServerUrl and serverUrlIsLoopback restrict to local http hosts", () => {
    assert.equal(
        cleanServerUrl("http://user:pass@localhost:8890/api?x=1#y"),
        "http://localhost:8890/api",
    );
    assert.equal(
        cleanServerUrl("http://127.0.0.1:8890/"),
        "http://127.0.0.1:8890",
    );
    for (const good of [
        "http://localhost:8890",
        "https://localhost",
        "http://127.0.0.1:18891",
        "http://127.10.20.30:8080",
        "http://[::1]:8890",
    ]) {
        assert.equal(serverUrlIsLoopback(good), true, good);
    }
    for (const bad of [
        "http://127.0.0.1.evil.com:8890",
        "http://192.168.1.10:8890",
        "http://evil.com",
        "http://user:pw@evil.com",
        "ftp://localhost/x",
        "not a url",
        "",
    ]) {
        assert.equal(serverUrlIsLoopback(bad), false, bad);
    }
});

test("summarizeServerConfig never exposes secrets, raw paths or glossary text", () => {
    const summary = summarizeServerConfig(
        {
            engine: "pdf2zh_next",
            next_service: "siliconflowfree",
            service: "bing",
            sourceLang: "en",
            targetLang: "zh-CN",
            dual: "true",
            mono: "false",
            noDual: "false",
            noMono: "true",
            serverUrl: "http://user:pw@127.0.0.1:18891?token=abc",
            apiKey: "sk-live-supersecret",
            apiUrl: "https://internal-secret.invalid/v1",
            glossaryCsv: "confidential glossary contents",
            fontFile: "/home/user/private/font.ttf",
            extraData: { secret: "hidden-value" },
        },
        {
            service: "siliconflowfree",
            model: "test-model",
            apiType: "openai-compatible",
            hasApiKey: true,
        },
    );
    const json = JSON.stringify(summary);
    for (const secret of [
        "sk-live-supersecret",
        "internal-secret.invalid",
        "confidential glossary contents",
        "/home/user/private",
        "hidden-value",
        "user:pw",
        "token=abc",
    ]) {
        assert.ok(!json.includes(secret), `summary leaked ${secret}`);
    }
    assert.equal(summary.serverUrl, "[redacted]");
    assert.equal(summary.server_is_loopback, true);
    assert.equal(summary.mono, false);
    assert.equal(summary.noDual, false);
    assert.deepEqual(summary.llm, {
        service: "siliconflowfree",
        model: "test-model",
        apiType: "openai-compatible",
        hasApiKey: true,
    });
});

test("serviceRiskSummary flags external text send and non-loopback upload", () => {
    const local = serviceRiskSummary(
        "pdf2zh_next",
        "hymt-local",
        { serverUrl: "http://127.0.0.1:18891" },
        null,
    ) as Record<string, any>;
    assert.equal(local.sends_text_to_external_model, false);
    assert.equal(local.uploads_pdf_to_non_loopback_server, false);
    assert.equal(local.cost_level, "local_model_no_model_api_fee");

    const remote = serviceRiskSummary(
        "pdf2zh_next",
        "siliconflow",
        { serverUrl: "http://192.168.5.20:8890" },
        { service: "siliconflow", model: "m", apiType: null, hasApiKey: true },
    ) as Record<string, any>;
    assert.equal(remote.sends_text_to_external_model, true);
    assert.equal(remote.uploads_pdf_to_non_loopback_server, true);
    assert.equal(remote.cost_level, "paid_or_metered_api_possible");
});

test("evaluateExistingBilingual reuses only a unique, valid, attributable bilingual", () => {
    const validDual = {
        key: "DUAL0001",
        fileName: "paper.zh-CN.dual.pdf",
        title: "Paper 双语",
        valid: true,
    };
    assert.equal(evaluateExistingBilingual([], 1).reusable, false);
    assert.equal(evaluateExistingBilingual([validDual], 1).reusable, true);
    assert.equal(evaluateExistingBilingual([validDual], 2).ambiguous, true);
    assert.equal(evaluateExistingBilingual([validDual], 2).reusable, false);
    assert.equal(
        evaluateExistingBilingual(
            [
                validDual,
                { ...validDual, key: "DUAL0002", fileName: "other-dual.pdf" },
            ],
            1,
        ).ambiguous,
        true,
    );
    assert.equal(
        evaluateExistingBilingual(
            [{ ...validDual, fileName: "Supplementary Material-dual.pdf" }],
            1,
        ).reusable,
        false,
    );
    assert.equal(
        evaluateExistingBilingual([{ ...validDual, valid: false }], 1).reusable,
        false,
    );
});

test("validateToolArguments enforces strict four-tool V1 schemas", () => {
    assert.equal(MCP_RUN_STATES.length, 5);
    assert.ok(MCP_RUN_STATES.includes("generated_not_attached"));
    assert.ok(MCP_RUN_STATES.includes("needs_verification"));

    assert.deepEqual(validateToolArguments("pdf2zh_health", {}), {});
    assert.deepEqual(
        validateToolArguments("pdf2zh_plan", { item_key: "Ab12Cd34" }),
        { item_key: "Ab12Cd34" },
    );
    assert.deepEqual(
        validateToolArguments("pdf2zh_apply", {
            plan_id: "plan-abc",
            user_approved: true,
        }),
        { plan_id: "plan-abc", user_approved: true },
    );
    assert.deepEqual(
        validateToolArguments("pdf2zh_status", { run_id: "run-1" }),
        {
            run_id: "run-1",
        },
    );

    const expectCode = (fn: () => unknown, code: string) => {
        try {
            fn();
            assert.fail(`Expected McpBridgeError ${code}`);
        } catch (err) {
            assert.ok(err instanceof McpBridgeError, `unexpected: ${err}`);
            assert.equal(err.code, code);
        }
    };

    for (const badKey of ["PARENT1", "../a.pdf", "ABCD", "ABCD123!", ""])
        expectCode(
            () => validateToolArguments("pdf2zh_plan", { item_key: badKey }),
            "invalid_item_key",
        );
    for (const extra of [
        "path",
        "parent_key",
        "server_url",
        "library_id",
        "force",
    ]) {
        expectCode(
            () =>
                validateToolArguments("pdf2zh_plan", {
                    item_key: "Ab12Cd34",
                    [extra]: "anything",
                }),
            "unknown_field",
        );
    }
    for (const badApproval of [undefined, false, "true", 1, null]) {
        expectCode(
            () =>
                validateToolArguments("pdf2zh_apply", {
                    plan_id: "plan-1",
                    user_approved: badApproval,
                }),
            "approval_required",
        );
    }
    for (const override of [
        "item_key",
        "service",
        "engine",
        "server_url",
        "model",
        "url",
    ]) {
        expectCode(
            () =>
                validateToolArguments("pdf2zh_apply", {
                    plan_id: "plan-1",
                    user_approved: true,
                    [override]: "override",
                }),
            "unknown_field",
        );
    }
    expectCode(
        () => validateToolArguments("pdf2zh_status", {}),
        "invalid_run_id",
    );
    expectCode(
        () => validateToolArguments("pdf2zh_health" as any, "string" as any),
        "invalid_arguments",
    );
});

test("isTruthyFlag handles plugin stringified booleans", () => {
    for (const v of [true, 1, "true", "True", "TRUE", "1"])
        assert.equal(isTruthyFlag(v), true);
    for (const v of [false, 0, "false", "0", "", null, undefined])
        assert.equal(isTruthyFlag(v), false);
});

test("redactText covers discriminating path, URL and credential variants", () => {
    const variants = [
        String.raw`failed path=/home/synthetic/paper.pdf`,
        String.raw`failed C:/Users/O'Brien\Synthetic\paper.pdf`,
        String.raw`open 'C:/Users/Jane Doe\Synthetic\paper.pdf' failed`,
        String.raw`ENOENT C:/Users/O'Brien/Synthetic/paper.pdf`,
        String.raw`at (\\fileserver\O'Brien\share\paper.pdf)`,
        "fetch file:///home/synthetic/paper.pdf failed",
        "GET https://api.example.com/v1/chat?api_key=topsecret123 failed",
    ];
    for (const v of variants) {
        const out = redactText(v);
        for (const frag of [
            "synthetic",
            "O'Brien",
            "Brien",
            "Jane",
            "Doe",
            "paper.pdf",
            "fileserver",
            "topsecret123",
            "api.example.com",
        ]) {
            assert.ok(
                !out.includes(frag),
                `variant leaked ${frag} for ${v}: ${out}`,
            );
        }
    }
});

test("redaction and label helpers preserve normal titles, names, keys, states and endpoint", () => {
    const normal =
        "Deep Learning Paper Title paper-dual.pdf SRCA0001 DUALST01 succeeded verified_attached /pdf2zh-mcp/v1";
    assert.equal(redactText(normal), normal);
    assert.equal(
        redactText("failed path=/home/synthetic/paper.pdf"),
        "failed path=[PATH]",
    );
    assert.throws(
        () =>
            validateToolArguments("pdf2zh_plan", {
                [String.raw`C:/Users/O'Brien\paper.pdf`]: 1,
                item_key: "SRCA0001",
            }),
        (err: any) => {
            assert.equal(err.code, "unknown_field");
            assert.ok(!err.message.includes("O'Brien"));
            assert.ok(err.message.includes("<invalid-field>"));
            return true;
        },
    );
    assert.throws(
        () =>
            validateToolArguments(String.raw`C:/Users/O'Brien\tool` as any, {}),
        (err: any) => {
            assert.equal(err.code, "unknown_tool");
            assert.ok(!err.message.includes("O'Brien"));
            assert.ok(err.message.includes("<invalid-tool>"));
            return true;
        },
    );
});

test("fullwidth-bracket POSIX paths are redacted while bracket text stays readable", () => {
    const out = redactText(String.raw`path=（/opt/内参/稿件.pdf）`);
    for (const frag of ["/opt", "内参", "稿件.pdf"])
        assert.ok(!out.includes(frag), `fullwidth path leaked ${frag}: ${out}`);
    assert.ok(out.startsWith("path=（"));
});

test("translation statistics normalize numeric usage without summing sections and never invent zero cost", () => {
    const full = normalizeTranslationStatistics({
        usage: {
            model: "synthetic-model",
            input_tokens: 1200,
            cached_input_tokens: 0,
            output_tokens: 300,
            total_tokens: 1500,
            source: "engine_log",
            main_translator: {
                input_tokens: 1200,
                output_tokens: 300,
                total_tokens: 1500,
            },
            total_token_usage: {
                input_tokens: 1200,
                output_tokens: 300,
                total_tokens: 1500,
            },
        },
        timing: {
            server_seconds: 4.5,
            end_to_end_seconds: 61.13,
            engine_seconds: 36.82,
        },
        cost: {
            estimated_usd: 0.003,
            pricing_source: "pdf2zh_builtin_pricing",
            pricing_version: "fixture-v1",
            is_estimate: true,
        },
        available: true,
    });
    assert.equal(full.available, true);
    assert.equal(full.usage.total_tokens, 1500);
    assert.equal(full.usage.input_tokens, 1200);
    assert.equal(full.usage.main_translator?.total_tokens, 1500);
    assert.equal(full.usage.total_token_usage?.total_tokens, 1500);
    assert.equal(full.timing.server_seconds, 4.5);
    assert.equal(full.timing.end_to_end_seconds, 61.13);
    assert.equal(full.cost.estimated_usd, 0.003);

    const missing = normalizeTranslationStatistics(null);
    assert.equal(missing.available, false);
    assert.equal(missing.usage.input_tokens, null);
    assert.equal(missing.usage.output_tokens, null);
    assert.equal(missing.usage.total_tokens, null);
    assert.ok(missing.usage.reason);
    assert.equal(missing.cost.estimated_usd, null);
    assert.equal(missing.cost.is_estimate, false);
    assert.ok(missing.cost.reason);

    // Unknown model cost is null, never coerced to zero; unsafe labels dropped.
    const unknown = normalizeTranslationStatistics({
        usage: {
            model: "unknown-model",
            input_tokens: 10,
            output_tokens: 5,
            total_tokens: 15,
            source: "engine_log",
        },
        cost: {
            estimated_usd: null,
            pricing_source: "C://secret//price.json",
            pricing_version: "v1",
            is_estimate: false,
            reason: "model_pricing_not_configured",
        },
    });
    assert.equal(unknown.cost.estimated_usd, null);
    assert.equal(unknown.cost.pricing_source, null);
    assert.equal(unknown.cost.reason, "model_pricing_not_configured");
    assert.equal(normalizeStoredTranslationStatistics("not-object"), null);

    const reuse = normalizeTranslationStatistics({
        usage: {},
        cost: {
            estimated_usd: 0,
            is_estimate: false,
            reason: "no_new_model_call",
        },
        reuse_accounting: {
            original_run_id: "run-orig123",
            original_translation_stats: full,
            new_model_call: false,
            new_usage: null,
            new_cost: {
                estimated_usd: 0,
                is_estimate: false,
                reason: "no_new_model_call",
            },
            no_double_billing: true,
            billing_note: "No new translation charge.",
        },
    });
    assert.ok(reuse.reuse_accounting);
    assert.equal(reuse.reuse_accounting?.new_model_call, false);
    assert.equal(reuse.reuse_accounting?.new_usage, null);
    assert.equal(reuse.reuse_accounting?.new_cost.estimated_usd, 0);
    assert.equal(
        reuse.reuse_accounting?.original_translation_stats?.cost.estimated_usd,
        0.003,
    );
});
