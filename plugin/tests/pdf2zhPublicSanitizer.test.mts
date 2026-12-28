import assert from "node:assert/strict";
import test from "node:test";
import { sanitizePublicValue } from "../src/modules/pdf2zhPublicSanitizer.ts";
import {
    normalizeTranslationStatistics,
    redactText,
} from "../src/modules/pdf2zhMcpContract.ts";
// The stdio script must remain independently runnable; it carries its own boundary.
// @ts-expect-error standalone JavaScript intentionally has no declaration file
import { redactPublic } from "../mcp/pdf2zh-mcp.mjs";

const boundaries: Array<[string, (value: unknown) => unknown]> = [
    ["bridge", (value) => sanitizePublicValue(value, redactText)],
    ["stdio", redactPublic],
];

for (const [name, sanitize] of boundaries) {
    test(`${name}: counters survive only in recognized usage containers`, () => {
        const sample = {
            usage: {
                input_tokens: 0,
                cached_input_tokens: 2,
                output_tokens: Number.MAX_SAFE_INTEGER,
                total_tokens: null,
                source: "engine_log",
                reason: "not_reported",
                main_translator: { input_tokens: 3, total_tokens: 4 },
                total_token_usage: { input_tokens: 5, total_tokens: 6 },
            },
            translation_stats: {
                usage: { input_tokens: 7 },
                timing: { server_seconds: 0.2 },
                cost: { estimated_usd: 0.01, is_estimate: true },
                available: true,
                reuse_accounting: {
                    original_run_id: "run-fixture",
                    original_translation_stats: { usage: { total_tokens: 9 } },
                    new_model_call: false,
                    new_usage: null,
                    new_cost: { estimated_usd: 0, is_estimate: false },
                    no_double_billing: true,
                },
            },
        };
        const out: any = JSON.parse(JSON.stringify(sanitize(sample)));
        assert.equal(out.usage.input_tokens, 0);
        assert.equal(out.usage.output_tokens, Number.MAX_SAFE_INTEGER);
        assert.equal(out.usage.total_tokens, null);
        assert.equal(out.usage.main_translator.total_tokens, 4);
        assert.equal(
            out.translation_stats.reuse_accounting.original_translation_stats
                .usage.total_tokens,
            9,
        );
        assert.equal(
            out.translation_stats.reuse_accounting.new_cost.estimated_usd,
            0,
        );
        assert.equal(
            out.translation_stats.reuse_accounting.new_model_call,
            false,
        );
        assert.equal(
            out.translation_stats.reuse_accounting.no_double_billing,
            true,
        );
    });

    test(`${name}: invalid counts and injected nested payloads cannot escape`, () => {
        const sample = {
            usage: {
                input_tokens: "synthetic_hidden_input",
                cached_input_tokens: -1,
                output_tokens: ["synthetic_hidden_array"],
                total_tokens: Number.MAX_SAFE_INTEGER + 1,
                main_translator: {
                    input_tokens: true,
                    total_tokens: { note: "synthetic_hidden_object" },
                    extra: "synthetic_hidden_extra",
                },
                note: "synthetic_hidden_note",
            },
            error: {
                input_tokens: "synthetic_hidden_error",
                total_token_usage: { note: "synthetic_hidden_nested" },
                usage: { input_tokens: 1 },
            },
            translation_stats: {
                extra: "synthetic_hidden_stats",
                usage: { input_tokens: Infinity, reason: "usage_missing" },
                timing: { extra: "synthetic_hidden_timing" },
                cost: { extra: "synthetic_hidden_cost" },
            },
        };
        const encoded = JSON.stringify(sanitize(sample));
        assert.ok(!encoded.includes("synthetic_hidden"));
        const out = JSON.parse(encoded);
        for (const key of [
            "input_tokens",
            "cached_input_tokens",
            "output_tokens",
            "total_tokens",
        ])
            assert.equal(out.usage[key], null);
        assert.equal(out.usage.main_translator.input_tokens, null);
        assert.equal(out.usage.main_translator.total_tokens, null);
        assert.equal(out.error.input_tokens, "[REDACTED]");
        assert.equal(out.error.total_token_usage, "[REDACTED]");
        assert.equal(out.translation_stats.usage.input_tokens, null);
        assert.equal(out.translation_stats.usage.reason, "usage_missing");
    });

    test(`${name}: protocol wrapper and stored record have explicit paths`, () => {
        const wrapped: any = sanitize({
            result: { structuredContent: { usage: { input_tokens: 21 } } },
        });
        assert.equal(wrapped.result.structuredContent.usage.input_tokens, 21);
        const record: any = sanitize({
            translationStats: { usage: { total_tokens: 22 } },
        });
        assert.equal(record.translationStats.usage.total_tokens, 22);
        const wrong: any = sanitize({
            error: { result: { usage: { input_tokens: 23 } } },
        });
        assert.notEqual(wrong.error.result.usage?.input_tokens, 23);
    });

    test(`${name}: every malformed counter becomes null without coercion`, () => {
        for (const value of [
            undefined,
            null,
            "0",
            false,
            [],
            {},
            -1,
            0.5,
            NaN,
            Infinity,
            -Infinity,
            Number.MAX_SAFE_INTEGER + 1,
        ]) {
            const out: any = sanitize({ usage: { input_tokens: value } });
            assert.equal(out.usage.input_tokens, null);
        }
        const malformed: any = sanitize({
            translation_stats: ["synthetic_hidden_array"],
        });
        assert.equal(malformed.translation_stats, null);
    });
}

test("normalizer rejects unsafe integer counts without inventing zero", () => {
    const out = normalizeTranslationStatistics({
        usage: { input_tokens: Number.MAX_SAFE_INTEGER + 1, total_tokens: 0 },
    });
    assert.equal(out.usage.input_tokens, null);
    assert.equal(out.usage.total_tokens, 0);
});
