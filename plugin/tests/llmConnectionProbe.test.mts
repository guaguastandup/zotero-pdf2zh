import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

const source = readFileSync(
    new URL("../addon/content/llmApiEditorEnhancements.js", import.meta.url),
    "utf8",
);
const unsupported = {
    message:
        "Unsupported parameter: 'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead.",
};
const completion = {
    choices: [{ message: { content: "" }, finish_reason: "length" }],
};

async function probe(
    model: string,
    responses: [number, object][],
    baseUrl = "https://api.openai.com/v1",
    service = "openai",
) {
    const requests: object[] = [];
    const window = {
        __pdf2zhRunAdvisoryConnectionProbe: async (_opts: object) => ({
            kind: "",
            message: "",
        }),
    };
    runInNewContext(source, {
        window,
        t: (...args: unknown[]) => args.join(" "),
        document: {
            documentElement: { lang: "en" },
            addEventListener: () => {},
        },
        Zotero: {
            HTTP: {
                request: async (
                    method: string,
                    url: string,
                    opts: { headers: object; body: string },
                ) => {
                    requests.push({
                        method,
                        url,
                        headers: { ...opts.headers },
                        body: JSON.parse(opts.body),
                    });
                    const [status, body] = responses[requests.length - 1];
                    return { status, responseText: JSON.stringify(body) };
                },
            },
        },
    });
    const result = await window.__pdf2zhRunAdvisoryConnectionProbe({
        service,
        apiKey: "test-key",
        baseUrl,
        model,
    });
    return { result, requests };
}

function chatRequest(baseUrl: string, model: string, limits: object) {
    return {
        method: "POST",
        url: `${baseUrl}/chat/completions`,
        headers: {
            Authorization: "Bearer test-key",
            "Content-Type": "application/json",
        },
        body: { model, messages: [{ role: "user", content: "Hi" }], ...limits },
    };
}

test("legacy OpenAI and compatible endpoints receive the one-token probe", async () => {
    for (const baseUrl of [
        "https://api.openai.com/v1",
        "https://provider.example/v1",
    ]) {
        const { result, requests } = await probe(
            "gpt-4o-mini",
            [[200, completion]],
            baseUrl,
        );
        assert.equal(result.kind, "ok");
        assert.deepEqual(requests, [
            chatRequest(baseUrl, "gpt-4o-mini", { max_tokens: 1 }),
        ]);
    }
});

for (const [model, rejection] of [
    ["gpt-6.2-sol", unsupported],
    ["gpt-5-mini", { error: unsupported }],
    ["o3", { error: { code: "unsupported_parameter", param: "max_tokens" } }],
] as const) {
    test(`retries the rejected token limit for ${model}`, async () => {
        const { result, requests } = await probe(model, [
            [400, rejection],
            [200, completion],
        ]);
        assert.equal(result.kind, "ok", result.message);
        assert.deepEqual(requests, [
            chatRequest("https://api.openai.com/v1", model, { max_tokens: 1 }),
            chatRequest("https://api.openai.com/v1", model, {
                max_completion_tokens: 16,
            }),
        ]);
    });
}

test("unrelated failures report the original error without retrying", async () => {
    for (const [status, body, message] of [
        [
            400,
            { error: { message: "Invalid max_tokens value" } },
            /Invalid max_tokens value/,
        ],
        [500, unsupported, /HTTP 500/],
    ] as const) {
        const { result, requests } = await probe("gpt-5-mini", [
            [status, body],
        ]);
        assert.equal(result.kind, "error");
        assert.match(result.message, message);
        assert.equal(requests.length, 1);
    }
});

test("a failed retry is reported after two requests", async () => {
    const { result, requests } = await probe("o3", [
        [400, unsupported],
        [400, { message: "Invalid max_completion_tokens value" }],
    ]);
    assert.equal(result.kind, "error");
    assert.match(result.message, /Invalid max_completion_tokens value/);
    assert.equal(requests.length, 2);
});

test("authentication and rate-limit failures never trigger fallback", async () => {
    for (const status of [401, 403, 429]) {
        const { result, requests } = await probe("o3", [[status, unsupported]]);
        assert.equal(result.kind, "error");
        assert.equal(requests.length, 1);
    }
});

test("DeepSeek probe keeps thinking disabled across fallback", async () => {
    const url = "https://api.deepseek.com/v1";
    const model = "deepseek-v4-flash";
    const { result, requests } = await probe(
        model,
        [
            [400, unsupported],
            [200, completion],
        ],
        url,
        "deepseek",
    );
    assert.equal(result.kind, "ok");
    const thinking = { type: "disabled" };
    assert.deepEqual(requests, [
        chatRequest(url, model, { max_tokens: 1, thinking }),
        chatRequest(url, model, { max_completion_tokens: 16, thinking }),
    ]);
});
