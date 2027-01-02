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
    useProviderDefault = false,
    goReasoning?: string,
    goExtra?: Record<string, unknown>,
) {
    const requests: object[] = [];
    const window = {
        crypto: globalThis.crypto,
        __pdf2zhRunAdvisoryConnectionProbe: async (_opts: object) => ({
            kind: "",
            message: "",
        }),
    };
    runInNewContext(source, {
        window,
        DEFAULT_SERVICES: {},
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
        useProviderDefault,
        goReasoning,
        goExtra,
    });
    return { result, requests };
}

test("Official Luna uses completion tokens immediately, gateways retain their probe", async () => {
    for (const url of [
        "https://api.openai.com/v1",
        "https://example.test/v1",
    ]) {
        const { requests } = await probe(
            "gpt-6-luna",
            [[200, completion]],
            url,
        );
        const limit = url.includes("api.openai.com")
            ? { max_completion_tokens: 16 }
            : { max_tokens: 1 };
        assert.deepEqual(requests, [chatRequest(url, "gpt-6-luna", limit)]);
    }
});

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

test("SiliconFlow probes keep thinking off across token-limit retries", async () => {
    const url = "https://api.siliconflow.cn/v1";
    const model = "deepseek-ai/DeepSeek-V3.2";
    const { requests } = await probe(
        model,
        [
            [400, unsupported],
            [200, completion],
        ],
        url,
        "silicon",
    );
    assert.deepEqual(requests, [
        chatRequest(url, model, { max_tokens: 1, enable_thinking: false }),
        chatRequest(url, model, {
            max_completion_tokens: 16,
            enable_thinking: false,
        }),
    ]);
    for (const service of ["silicon", "openailiked"]) {
        const result = await probe(
            model,
            [[200, completion]],
            url,
            service,
            service === "silicon",
        );
        assert.deepEqual(result.requests, [
            chatRequest(url, model, { max_tokens: 1 }),
        ]);
    }
});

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

test("DashScope workspace chat and Qwen-MT probes use distinct payloads", async () => {
    const base =
        "https://example.cn-beijing.maas.aliyuncs.com/compatible-mode/v1";
    const chat = await probe(
        "qwen3-max",
        [[404, { error: { code: "ModelNotFound" } }]],
        base,
        "AliyunDashScope",
    );
    assert.deepEqual(chat.requests, [
        chatRequest(base, "qwen3-max", { max_tokens: 1 }),
    ]);
    assert.equal(chat.result.message, "testModelNotFound qwen3-max");
    const mt = await probe(
        "qwen-mt-flash",
        [[200, completion]],
        base,
        "qwen-mt",
    );
    assert.deepEqual(mt.requests, [
        chatRequest(base, "qwen-mt-flash", {
            translation_options: {
                source_lang: "English",
                target_lang: "Chinese",
            },
        }),
    ]);
    assert.equal(mt.result.kind, "ok");
});

test("OpenCode Go uses its own client ID and refuses unrelated endpoints", async () => {
    const base = "https://opencode.ai/inference/go/openai/v1";
    const service = "opencode-go";
    const model = "deepseek-v4.1-flash";
    const { requests, result } = await probe(
        model,
        [[401, { error: "invalid_api_key" }]],
        base,
        service,
    );
    assert.equal(result.message, "testAuthFailed");
    assert.equal(requests.length, 1);
    const req = requests[0] as {
        headers: Record<string, string>;
        body: { thinking: { type: string } };
    };
    assert.match(req.headers["User-Agent"], /^Zotero-PDF2zh/);
    assert.ok(req.headers["x-opencode-session"]);
    assert.equal(req.body.thinking.type, "disabled");
    assert.equal(
        (await probe(model, [], "https://other.example", service)).requests
            .length,
        0,
    );
});

test("Go probe respects saved mode and model effort", async () => {
    for (const [model, choice, mode, effort] of [
        ["deepseek-v4.1-flash", "low", "enabled", "low"],
        ["deepseek-v4-pro", "max", "enabled", "max"],
        ["deepseek-v4-pro", "provider", undefined, undefined],
        ["glm-5.3", "high", undefined, "high"],
        ["hy4", "none", undefined, "none"],
        ["longcat-2.5", "disabled", "disabled", undefined],
    ] as const) {
        const { requests } = await probe(
            model,
            [[200, completion]],
            "https://opencode.ai/inference/go/openai/v1",
            "opencode-go",
            false,
            choice,
        );
        const { body } = requests[0] as {
            body: { thinking?: { type: string }; reasoning_effort?: string };
        };
        assert.equal(body.thinking?.type, mode);
        assert.equal(body.reasoning_effort, effort);
    }
});

test("Go editor restores the choice and updates levels on model change", () => {
    const select = {
        dataset: {},
        value: "",
        replaceChildren() {
            values.length = 0;
        },
    };
    const values: string[] = [];
    const model = { value: "deepseek-v4.1-flash" };
    const elements: Record<string, object> = {
        "go-options": {},
        "go-label": {},
        "go-hint": {},
        "go-reasoning": select,
        model,
    };
    const window = { refreshGoReasoning: (_s: string, _v?: string) => {} };
    runInNewContext(source, {
        window,
        document: {
            addEventListener: () => {},
            getElementById: (id: string) => elements[id],
        },
        t: (s: string) => s,
        appendSelectOption: (_: object, v: string) => values.push(v),
    });
    window.refreshGoReasoning("opencode-go");
    assert.equal(select.value, "disabled");
    window.refreshGoReasoning("opencode-go", "low");
    window.refreshGoReasoning("opencode-go");
    assert.equal(select.value, "low");
    model.value = "deepseek-v4-pro";
    window.refreshGoReasoning("opencode-go");
    assert.equal(select.value, "disabled");
    assert.deepEqual(values, [
        "provider",
        "disabled",
        "enabled",
        "high",
        "max",
    ]);
    model.value = "glm-5.3";
    window.refreshGoReasoning("opencode-go");
    assert.deepEqual(values, ["provider", "low", "high", "max"]);
});

test("Go connection check sends validated sampling parameters with a short output cap", async () => {
    const extra = {
        temperature: "0",
        top_p: "0.7",
        top_k: "30",
        max_tokens: "4096",
        presence_penalty: "-0.2",
        frequency_penalty: "0.1",
        seed: "0",
        stop: '["END","DONE"]',
        openai_timeout: "45",
        openai_enable_json_mode: "false",
    };
    const run = (model: string, params: Record<string, unknown>) =>
        probe(
            model,
            [[200, completion]],
            "https://opencode.ai/inference/go/openai/v1",
            "opencode-go",
            false,
            "provider",
            params,
        );
    const { requests } = await run("deepseek-v4.1-flash", extra);
    const { body } = requests[0] as { body: Record<string, unknown> };
    const { messages, model, ...controls } = body;
    assert.ok(messages && model);
    assert.deepEqual(controls, {
        temperature: 0,
        top_p: 0.7,
        top_k: 30,
        max_tokens: 1,
        presence_penalty: -0.2,
        frequency_penalty: 0.1,
        seed: 0,
        stop: ["END", "DONE"],
    });
    for (const invalid of [
        { seed: "1.2" },
        { temperature: "3" },
        { stop: "[]" },
        { top_p: "NaN" },
        { model: "other" },
        { openai_timeout: 0 },
    ])
        await assert.rejects(run("glm-5.3", invalid), /goInvalid/);
    await assert.rejects(run("kimi-k3", { temperature: 1 }), /goInvalid/);
});

test("HTTP 422 gateway and Pydantic errors extract full readable details and redact secrets", async () => {
    const longMsg =
        "Model qwen3.5 requires thinking mode disabled or max_tokens >= 16 when calling chat/completions on uni-api gateway (auth Bearer test-key)";
    const cst = await probe(
        "qwen3.5",
        [[422, { code: 422, message: longMsg }]],
        "https://uni-api.cstcloud.cn/v1",
        "openailiked",
    );
    assert.equal(cst.result.kind, "error");
    assert.match(cst.result.message, /HTTP 422: Model qwen3\.5 requires/);
    assert.match(cst.result.message, /uni-api gateway/);
    assert.doesNotMatch(cst.result.message, /\{"code":422/);
    assert.doesNotMatch(cst.result.message, /Bearer test-key/);
    assert.match(cst.result.message, /Bearer \[REDACTED\]/);

    const pydantic = await probe(
        "qwen3.5",
        [
            [
                422,
                {
                    detail: [
                        {
                            loc: ["body", "max_tokens"],
                            msg: "Input should be greater than or equal to 16",
                            type: "greater_than_equal",
                        },
                    ],
                },
            ],
        ],
        "https://uni-api.cstcloud.cn/v1",
        "openailiked",
    );
    assert.equal(pydantic.result.kind, "error");
    assert.match(
        pydantic.result.message,
        /HTTP 422: max_tokens: Input should be greater than or equal to 16/,
    );
});
