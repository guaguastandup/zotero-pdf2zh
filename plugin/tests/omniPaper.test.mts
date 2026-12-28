import assert from "node:assert/strict";
import test from "node:test";
import {
    arxivCandidates,
    omniApi,
    omniService,
    translateArxiv,
    omniTarget,
} from "../src/modules/omniPaper.ts";

test("Identify modern and legacy arXiv records with version and ambiguity checks", () => {
    assert.deepEqual(
        arxivCandidates([
            "https://arxiv.org/pdf/2401.12345v2.pdf?x",
            "arXiv: 2401.12345",
        ]),
        ["2401.12345v2"],
    );
    assert.deepEqual(arxivCandidates(["arXiv ID: hep-th/9901001v3"]), [
        "hep-th/9901001v3",
    ]);
    assert.deepEqual(
        arxivCandidates(["https://export.arxiv.org/abs/math.GT/0309136"]),
        ["math.GT/0309136"],
    );
    assert.deepEqual(
        arxivCandidates(["10.1000/2401.23456", "arxiv:2313.11111"]),
        [],
    );
    assert.deepEqual(arxivCandidates([], ["1706.03762.pdf"]), ["1706.03762"]);
    assert.deepEqual(arxivCandidates(["arXiv:1706.03762\narXiv:2301.12345"]), [
        "1706.03762",
        "2301.12345",
    ]);
    assert.deepEqual(arxivCandidates(["2402.1234"], ["2403.1234.pdf"]), [
        "2402.1234",
    ]);
});
const profile = {
    key: "1",
    service: "deepseek",
    apiKey: "fake",
    apiUrl: "",
    model: "test",
    activate: true,
};
test("Honor explicit profile and reject unsafe or ambiguous defaults", () => {
    const second = { ...profile, service: "openai" };
    assert.equal(omniApi(profile)?.apiUrl, "https://api.deepseek.com/v1");
    assert.equal(
        omniApi({ ...profile, apiUrl: "http://example.com" }),
        undefined,
    );
    assert.equal(omniApi({ ...profile, activate: false }), undefined);
    assert.equal(omniService([profile, second], "", []), undefined);
    assert.equal(omniService([profile, second], "", ["openai"]), second);
    assert.equal(
        omniService([profile, second], "deepseek", ["openai"]),
        profile,
    );
    assert.equal(omniService([profile], "removed", ["deepseek"]), undefined);
    assert.equal(omniTarget("zh"), "zh-CN");
    assert.equal(omniTarget("unsupported"), "");
});
const opts = {
    arxiv: "1706.03762",
    target: "zh-CN",
    api: omniApi(profile)!,
    pair: { token: "a".repeat(43), proof: "b".repeat(43) },
    text: (s: string) => s,
    progress: () => {},
    choose: () => undefined,
    ignoreCache: false,
};
test("An unrelated listener never receives model credentials", async (t) => {
    const mock = t.mock.method(globalThis, "fetch", async () =>
        Response.json({ proof: "wrong" }),
    );
    await assert.rejects(translateArxiv(opts), /omni-offline/);
    assert.equal(mock.mock.calls.length, 1);
    assert.equal(mock.mock.calls[0].arguments[1]?.body, undefined);
});
test("Only offline sessions trigger the compatibility check", async (t) => {
    let status = 403;
    t.mock.method(globalThis, "fetch", async () =>
        Response.json({}, { status }),
    );
    const diagnose = async () => new Error("legacy-server");
    await assert.rejects(
        translateArxiv({ ...opts, diagnose }),
        /legacy-server/,
    );
    status = 409;
    await assert.rejects(translateArxiv({ ...opts, diagnose }), /omni-busy/);
});
test("Cancel root selection without issuing model requests", async (t) => {
    const mock = t.mock.method(globalThis, "fetch", async (url: string) =>
        url.endsWith("/session")
            ? Response.json({ proof: opts.pair.proof })
            : Response.json({
                  ticket: "f".repeat(40),
                  roots: ["a.tex", "b.tex"],
              }),
    );
    assert.equal(await translateArxiv(opts), undefined);
    assert.equal(mock.mock.calls.length, 2);
});
test("Forward reasoning preferences without forwarding unrelated fields", () => {
    assert.deepEqual(
        omniApi({
            ...profile,
            extraData: {
                deepseek_thinking_mode: "enabled",
                deepseek_reasoning_effort: "high",
                max_completion_tokens: "512",
                unsafe: "private",
            },
        })?.extraData,
        {
            thinking: "enabled",
            reasoning_effort: "high",
            max_completion_tokens: 512,
        },
    );
});
test("Reconnect to an accepted job without resubmitting it or retrying uncertain passages", async (t) => {
    const job = "e".repeat(40);
    const actions: string[] = [];
    const remember: string[] = [];
    const issue = {
        job,
        state: "review",
        revision: 0,
        done: 423,
        total: 424,
        running: false,
        issues: { "6": { status: 499, uncertain: true } },
        pending: [],
        usage: { requests: 424, reused: 0 },
    };
    t.mock.method(globalThis, "fetch", async (url: string) => {
        const action = url.split("/").pop()!;
        actions.push(action);
        if (action === "session")
            return Response.json({ proof: opts.pair.proof });
        if (action === "preview")
            return Response.json({ ticket: "f".repeat(40), passages: 424 });
        if (action === "translate") throw Error("lost receipt");
        return Response.json(issue);
    });
    let saved = "";
    const out = await translateArxiv({
        ...opts,
        makeId: () => job,
        remember: (j) => remember.push(j),
        confirm: () => assert.fail("no billing modal"),
        saved: (m) => {
            saved = m;
        },
    });
    assert.equal(out, undefined);
    assert.match(saved, /423\/424.*#6.*HTTP 499.*omni-saved/);
    assert.deepEqual(remember, [job]);
    assert.deepEqual(actions, [
        "session",
        "preview",
        "translate",
        "result",
        "result",
    ]);
});
test("Use paired main Server port and surface TLS failure with job context", async (t) => {
    const job = "1".repeat(40);
    const urls: string[] = [];
    t.mock.method(globalThis, "fetch", async (url: string) => {
        urls.push(url);
        if (url.endsWith("/preview"))
            return Response.json({ ticket: "a".repeat(40), passages: 110 });
        if (url.endsWith("/translate"))
            return Response.json({ job, running: true }, { status: 202 });
        if (url.endsWith("/session"))
            return Response.json({ proof: opts.pair.proof });
        return Response.json({
            job,
            state: "failed",
            revision: 0,
            done: 0,
            total: 110,
            running: false,
            error: "connect",
            issues: { "1": { reason: "tls_eof", uncertain: false } },
            pending: [],
            usage: { requests: 3, reused: 0 },
        });
    });
    await assert.rejects(
        translateArxiv({
            ...opts,
            pair: { ...opts.pair, port: 8893 },
            makeId: () => job,
        }),
        /omni-tls-eof.*0\/110.*#1/,
    );
    assert.deepEqual(urls, [
        "http://127.0.0.1:8893/api/omni-paper/session",
        "http://127.0.0.1:8893/api/omni-paper/preview",
        "http://127.0.0.1:8893/api/omni-paper/translate",
        "http://127.0.0.1:8893/api/omni-paper/result",
    ]);
});

test("An old format review never opens a modal or resends a model request", async (t) => {
    const job = "a".repeat(40);
    const actions: string[] = [];
    t.mock.method(globalThis, "fetch", async (url: string) => {
        const action = url.split("/").pop()!;
        actions.push(action);
        if (action === "session")
            return Response.json({ proof: opts.pair.proof });
        return Response.json({
            job,
            state: "review",
            done: 109,
            total: 110,
            issues: { "31": { reason: "format" } },
            pending: [],
            usage: { requests: 131, reused: 6 },
        });
    });
    let saved = "";
    await translateArxiv({
        ...opts,
        previous: job,
        confirm: () => assert.fail("unexpected prompt"),
        saved: (msg) => {
            saved = msg;
        },
    });
    assert.match(saved, /109\/110.*#31.*omni-saved/);
    assert.deepEqual(actions, ["session", "result"]);
});

test("Local Hy-MT3 is opt-in and cannot inherit a cloud key or URL", () => {
    const local = omniService([profile], "hymt-local", []);
    assert.equal(local?.service, "hymt-local");
    assert.equal(omniService([local!], "", ["hymt-local"]), undefined);
    assert.equal(omniService([local!, profile], "", ["hymt-local"]), profile);
    const api = omniApi({
        ...profile,
        service: "hymt-local",
        apiUrl: "https://example.org",
    });
    assert.equal(api?.apiKey, "");
    assert.equal(api?.apiUrl, "");
    assert.equal(api?.provider, "hymt-local");
});

test("Distinguish missing local TeX before and after model requests", async (t) => {
    const job = "2".repeat(40);
    let state = "failed";
    t.mock.method(globalThis, "fetch", async (url: string) => {
        if (url.endsWith("/session"))
            return Response.json({ proof: opts.pair.proof });
        if (url.endsWith("/preview"))
            return Response.json({ ticket: "a".repeat(40), passages: 1 });
        if (url.endsWith("/translate"))
            return Response.json({ job, running: true }, { status: 202 });
        const done = Number(state === "compile_failed");
        return Response.json({
            job,
            state,
            revision: 0,
            done,
            total: 1,
            running: false,
            error: "native_compiler_unavailable",
            issues: {},
            pending: [],
            usage: { requests: done, reused: 0 },
        });
    });
    const run = () => translateArxiv({ ...opts, makeId: () => job });
    await assert.rejects(run(), /omni-runtime/);
    state = "compile_failed";
    await assert.rejects(run(), /omni-compile/);
});

test("Support major OpenAI-compatible presets and surface actionable auth/quota/eps errors", async (t) => {
    assert.equal(
        omniApi({ ...profile, service: "zhipu" })?.apiUrl,
        "https://open.bigmodel.cn/api/paas/v4",
    );
    assert.equal(
        omniApi({ ...profile, service: "AliyunDashScope" })?.apiUrl,
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
    );
    assert.equal(
        omniApi({ ...profile, service: "ollama", apiKey: "" })?.apiUrl,
        "http://127.0.0.1:11434/v1",
    );
    assert.equal(
        omniApi({ ...profile, service: "gemini" })?.apiUrl,
        "https://generativelanguage.googleapis.com/v1beta/openai",
    );
    assert.equal(
        omniApi({ ...profile, service: "qwen-mt" })?.apiUrl,
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
    );
    assert.equal(
        omniApi({ ...profile, service: "ModelScope" })?.apiUrl,
        "https://api-inference.modelscope.cn/v1",
    );
    assert.equal(
        omniApi({ ...profile, service: "xinference", apiKey: "" })?.apiUrl,
        "http://127.0.0.1:9997/v1",
    );
    assert.deepEqual(
        omniApi({
            ...profile,
            service: "opencode-go",
            extraData: { go_reasoning: "high" },
        })?.extraData,
        { reasoning_effort: "high" },
    );
    assert.deepEqual(
        omniApi({
            ...profile,
            service: "openai",
            extraData: {
                openai_send_temprature: "true",
                openai_temperature: "0.3",
                openai_send_reasoning_effort: "true",
                openai_reasoning_effort: "low",
            },
        })?.extraData,
        { temperature: 0.3, reasoning_effort: "low" },
    );

    const job = "3".repeat(40);
    let currentError = "auth";
    t.mock.method(globalThis, "fetch", async (url: string) => {
        if (url.endsWith("/session"))
            return Response.json({ proof: opts.pair.proof });
        if (url.endsWith("/preview"))
            return Response.json({ ticket: "a".repeat(40), passages: 2 });
        if (url.endsWith("/translate"))
            return Response.json({ job, running: true }, { status: 202 });
        return Response.json({
            job,
            state: "failed",
            revision: 0,
            done: 0,
            total: 2,
            running: false,
            error: currentError,
            issues: {},
            pending: [],
            usage: { requests: 0, reused: 0 },
        });
    });
    for (const [errCode, pattern] of [
        ["auth", /omni-auth/],
        ["quota", /omni-quota/],
        ["native_eps_unavailable", /omni-eps/],
        ["native_font_missing", /omni-font/],
    ] as const) {
        currentError = errCode;
        await assert.rejects(
            translateArxiv({ ...opts, makeId: () => job }),
            pattern,
        );
    }
});

test("TeX installation is opt-in, tied to the failed revision and never submits an API key", async (t) => {
    const job = "d".repeat(40);
    const calls: string[] = [];
    let setup;
    t.mock.method(
        globalThis,
        "fetch",
        async (url: string, init: RequestInit) => {
            const action = url.split("/").pop()!;
            calls.push(action);
            if (action === "session")
                return Response.json({ proof: opts.pair.proof });
            if (action === "result")
                return Response.json({
                    job,
                    state: "failed",
                    error: "native_compiler_unavailable",
                    texSetup: "idle",
                    revision: 5,
                    done: 0,
                    total: 2,
                    pending: [],
                    issues: {},
                    usage: { requests: 0 },
                });
            assert.equal(action, "tex-setup");
            assert.deepEqual(JSON.parse(String(init.body)), {
                job,
                revision: 5,
                compileOnly: false,
                start: true,
            });
            return Response.json({ stage: "ready" });
        },
    );
    await translateArxiv({
        ...opts,
        previous: job,
        confirm: () => assert.fail("modal"),
        offer: (_, install) => {
            setup = install;
        },
    });
    assert.deepEqual(calls, ["session", "result"]);
    assert.ok(setup);
    await setup(() => {});
    assert.deepEqual(calls, ["session", "result", "tex-setup"]);
});
test("Only the saved job can be recompiled and stale actions never start a translation", async (t) => {
    const job = "e".repeat(40);
    let calls = 0;
    t.mock.method(
        globalThis,
        "fetch",
        async (url: string, init: RequestInit) => {
            const action = url.split("/").pop();
            if (action === "session")
                return Response.json({ proof: opts.pair.proof });
            if (action === "result")
                return Response.json({
                    job,
                    state: "compile_failed",
                    revision: 4,
                    done: 2,
                    total: 2,
                    pending: [],
                    issues: {},
                    usage: { requests: 2 },
                });
            assert.equal(action, "resume");
            calls++;
            assert.deepEqual(JSON.parse(String(init.body)), {
                job,
                revision: 4,
                font: "serif",
                bilingual: true,
                compileOnly: true,
                background: true,
            });
            return Response.json({ error: "profile" }, { status: 400 });
        },
    );
    const retry = { job, revision: 4, compileOnly: true };
    await assert.rejects(
        translateArxiv({ ...opts, previous: "", retry }),
        /omni-missing/,
    );
    await assert.rejects(
        translateArxiv({
            ...opts,
            previous: job,
            retry: { ...retry, revision: 3 },
        }),
        /omni-interrupted/,
    );
    assert.equal(calls, 0);
    await assert.rejects(
        translateArxiv({
            ...opts,
            font: "serif",
            bilingual: true,
            api: undefined,
            previous: job,
            retry,
        }),
        /omni-profile/,
    );
    assert.equal(calls, 1);
});
