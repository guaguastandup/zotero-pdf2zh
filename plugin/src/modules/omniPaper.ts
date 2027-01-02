import type { ServerConfig } from "./pdf2zhTypes";
import type { LLMApiData } from "./llmApiManager";

export const OMNI_URL = "http://127.0.0.1:8920";
export type OmniPair = { token: string; proof: string; port?: number };
export function omniBase(pair: OmniPair) {
    const port = pair.port;
    if (port === undefined) return OMNI_URL; // Legacy dedicated launcher
    if (!Number.isInteger(port) || port < 1 || port > 65535)
        throw new Error("Invalid local port");
    return "http://127.0.0.1:" + port;
}

const idPattern =
    /(?:\d{2}(?:0[1-9]|1[012])\.\d{4,5}|[a-z][a-z.-]{0,31}\/\d{7})(?:v[1-9]\d{0,4})?/i;
const exact = new RegExp("^(" + idPattern.source + ")(?:\\.pdf)?$", "i");
const tagged = new RegExp(
    "(?:\\b(?:www\\.|export\\.)?arxiv\\.org/(?:abs|pdf|html|src|e-print)/|\\b10\\.48550/arxiv\\.|\\barxiv(?:\\s*id)?[\\s:_-]+)(" +
        idPattern.source +
        ")(?=\\.pdf\\b|$|[^\\w.])",
    "gi",
);

export function arxivCandidates(metadata: string[], names: string[] = []) {
    const ids = new Set<string>();
    const collect = (raw: string, filename: boolean) => {
        const text = raw.trim();
        for (const match of text.matchAll(tagged)) ids.add(match[1]);
        const bare =
            exact.exec(text) ||
            (filename &&
                new RegExp(
                    "^(" + idPattern.source + ")(?:\\s+-\\s+|\\s+\\[)",
                    "i",
                ).exec(text));
        if (bare) ids.add(bare[1]);
    };
    metadata.forEach((text) => collect(text, false));
    if (!ids.size) names.forEach((text) => collect(text, true));
    const list = Array.from(ids);
    return list.filter(
        (id) => !list.some((other) => other.startsWith(id + "v")),
    );
}

const defaults = new Map([
    ["openai", "https://api.openai.com/v1"],
    ["deepseek", "https://api.deepseek.com/v1"],
    ["gemini", "https://generativelanguage.googleapis.com/v1beta/openai"],
    ["silicon", "https://api.siliconflow.cn/v1"],
    ["siliconflow", "https://api.siliconflow.cn/v1"],
    ["zhipu", "https://open.bigmodel.cn/api/paas/v4"],
    ["AliyunDashScope", "https://dashscope.aliyuncs.com/compatible-mode/v1"],
    ["qwen-mt", "https://dashscope.aliyuncs.com/compatible-mode/v1"],
    ["modelscope", "https://api-inference.modelscope.cn/v1"],
    ["ModelScope", "https://api-inference.modelscope.cn/v1"],
    ["grok", "https://api.x.ai/v1"],
    ["groq", "https://api.groq.com/openai/v1"],
    ["openrouter", "https://openrouter.ai/api/v1"],
    ["opencode-go", "https://opencode.ai/inference/go/openai/v1"],
    ["ollama", "http://127.0.0.1:11434/v1"],
    ["xinference", "http://127.0.0.1:9997/v1"],
]);

const defaultModels = new Map([
    ["deepseek", "deepseek-v4-flash"],
    ["openai", "gpt-5-mini"],
    ["gemini", "gemini-2.5-flash"],
    ["silicon", "deepseek-ai/DeepSeek-V3.2"],
    ["siliconflow", "deepseek-ai/DeepSeek-V3.2"],
    ["zhipu", "glm-4-flash"],
    ["AliyunDashScope", "qwen-plus"],
    ["qwen-mt", "qwen-mt-plus"],
    ["modelscope", "Qwen/Qwen3-8B"],
    ["ModelScope", "Qwen/Qwen3-8B"],
    ["grok", "grok-3-mini"],
    ["groq", "llama-3.3-70b-versatile"],
]);

// Never reinterpret a retired free selection as a saved paid profile.
export function excludedOmniService(service?: string) {
    return ["siliconflowfree", "google"].includes(
        service?.trim().toLowerCase() || "",
    );
}
export const omniFree = new Map([
    ["hybrid-free", "Hybrid Free"],
    ["index-translate", "Bilibili Index-Translate"],
    ["bing", "Bing Edge"],
]);
export const SERVICES_PDF2X: ReadonlyArray<[string, string]> = [
    ["siliconflowfree", "SiliconFlow Free"],
    ["hymt-local", "Hy-MT3 Local"],
    ["hybrid-free", "Hybrid Free"],
    ["index-translate", "Bilibili Index-Translate"],
    ["opencode-go", "OpenCode Go"],
    ["bing", "Bing"],
    ["google", "Google"],
    ["deepseek", "DeepSeek"],
    ["openai", "OpenAI"],
    ["gemini", "Gemini"],
    ["silicon", "SiliconFlow"],
    ["zhipu", "Zhipu"],
    ["AliyunDashScope", "AliyunDashScope"],
    ["qwen-mt", "Qwen-MT"],
    ["modelscope", "ModelScope"],
    ["openailiked", "OpenAI-compatible"],
    ["grok", "Grok"],
    ["groq", "Groq"],
    ["ollama", "Ollama"],
    ["xinference", "XInference"],
    ["anythingllm", "AnythingLLM"],
    ["dify", "Dify"],
    ["deepl", "DeepL"],
    ["tencent", "Tencent"],
    ["azure-openai", "Azure OpenAI"],
    ["azure", "Azure"],
    ["claudecode", "claudecode"],
];

export function omniServiceOptions(
    apis: LLMApiData[],
    autoLabel: string,
    localLabel: string,
    preferred: string[],
    chooseLabel: string,
) {
    const options = new Map(
        SERVICES_PDF2X.filter(([id]) => !excludedOmniService(id)),
    );
    options.set("hymt-local", localLabel);
    for (const api of apis)
        if (!options.has(api.service) && omniApi(api))
            options.set(api.service, api.service);
    const route = preferred[0] === "bing-edge" ? "bing" : preferred[0];
    const current = options.get(route);
    return Array.from(
        new Map<string, string>([
            ["", current ? autoLabel + " · " + current : chooseLabel],
            ...options,
        ]),
    );
}

export function omniApi(api?: LLMApiData | null) {
    if (api?.service === "hymt-local")
        return {
            provider: "hymt-local",
            model: "Hy-MT3-1.8B-Q8_0",
            apiUrl: "",
            apiKey: "",
            extraData: {},
        };
    if (!api?.activate || excludedOmniService(api.service)) return;
    const service = api.service;
    if (omniFree.has(service) || service === "bing-edge")
        return {
            provider: "pdf2zh_next",
            service,
            model: service,
            apiUrl: "",
            apiKey: "",
            extraData: {},
        };
    if (
        [
            "deepl",
            "tencent",
            "azure",
            "azure-openai",
            "dify",
            "anythingllm",
            "claudecode",
        ].includes(service)
    ) {
        const apiKey = service === "claudecode" ? "" : api.apiKey?.trim() || "";
        const apiUrl = api.apiUrl?.trim() || "";
        if (service !== "claudecode" && !apiKey) return;
        if (["tencent", "azure-openai"].includes(service) && !api.model?.trim())
            return;
        if (
            ["azure", "azure-openai", "dify", "anythingllm"].includes(
                service,
            ) &&
            !apiUrl
        )
            return;
        return {
            provider: "pdf2zh_next",
            service,
            apiKey,
            apiUrl,
            model:
                service === "claudecode"
                    ? api.model?.trim() || "sonnet"
                    : service === "azure-openai"
                      ? api.model.trim()
                      : service,
            ...(service === "tencent" ? { secretId: api.model.trim() } : {}),
            nextOptions: {
                azure_openai_api_version:
                    api.extraData?.azure_openai_api_version,
            },
            extraData: {},
        };
    }
    const resolvedModel =
        api.model?.trim() ||
        (api.apiType !== "openai-compatible"
            ? defaultModels.get(api.service) || ""
            : "");
    if (!resolvedModel) return;
    if (
        !defaults.has(api.service) &&
        api.apiType !== "openai-compatible" &&
        ![
            "openailiked",
            "openaliked",
            "opencode-go",
            "openrouter",
            "ollama",
        ].includes(api.service)
    )
        return;
    const apiUrl = api.apiUrl?.trim() || defaults.get(api.service) || "";
    const apiKey = api.apiKey?.trim() || "";
    const local =
        /^https?:\/\/(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?(?:\/|$)/i.test(
            apiUrl,
        );
    if (!local && (!/^https:\/\//i.test(apiUrl) || !apiKey)) return;
    if (/[?#\s]/.test(apiUrl) || /^https?:\/\/[^/]*@/i.test(apiUrl)) return;
    const extraData: Record<string, number | boolean | string> = {};
    for (const k of [
        "temperature",
        "top_p",
        "max_tokens",
        "max_completion_tokens",
    ]) {
        const value = api.extraData?.[k];
        if (
            (typeof value === "number" ||
                (typeof value === "string" && value.trim())) &&
            Number.isFinite(Number(value))
        )
            extraData[k] = Number(value);
    }
    const fields = api.extraData || {};
    if (extraData.temperature === undefined) {
        const mappedTemp =
            String(fields.openai_send_temprature) === "true"
                ? fields.openai_temperature
                : String(fields.openai_compatible_send_temperature) === "true"
                  ? fields.openai_compatible_temperature
                  : String(fields.aliyun_dashscope_send_temperature) === "true"
                    ? fields.aliyun_dashscope_temperature
                    : undefined;
        if (
            (typeof mappedTemp === "number" ||
                (typeof mappedTemp === "string" && mappedTemp.trim())) &&
            Number.isFinite(Number(mappedTemp))
        )
            extraData.temperature = Number(mappedTemp);
    }
    const goChoice =
        api.service === "opencode-go" && typeof fields.go_reasoning === "string"
            ? fields.go_reasoning
            : "";
    const rawMode =
        fields.deepseek_thinking_mode ??
        fields.thinking?.type ??
        fields.thinking ??
        (goChoice === "disabled" || goChoice === "enabled"
            ? goChoice
            : undefined);
    const mode =
        rawMode ??
        (api.service === "deepseek" &&
        (resolvedModel === "deepseek-flash" ||
            /^deepseek-v4-/i.test(resolvedModel))
            ? "disabled"
            : undefined);
    if (mode === "disabled" || mode === "enabled") extraData.thinking = mode;
    else {
        const toggle =
            fields.enable_thinking ??
            (String(fields.siliconflow_send_enable_thinking_param) === "true"
                ? fields.siliconflow_enable_thinking
                : undefined);
        if (["true", "false"].includes(String(toggle)))
            extraData.enable_thinking = String(toggle) === "true";
    }
    const effort =
        fields.deepseek_reasoning_effort ??
        fields.reasoning_effort ??
        (["none", "low", "medium", "high", "xhigh", "max"].includes(goChoice)
            ? goChoice
            : String(fields.openai_send_reasoning_effort) === "true"
              ? fields.openai_reasoning_effort
              : String(fields.openai_compatible_send_reasoning_effort) ===
                  "true"
                ? fields.openai_compatible_reasoning_effort
                : undefined);
    if (
        mode !== "disabled" &&
        extraData.enable_thinking !== false &&
        typeof effort === "string" &&
        effort
    )
        extraData.reasoning_effort = effort;
    return {
        apiUrl,
        apiKey,
        model: resolvedModel,
        extraData,
        ...(["qwen-mt", "opencode-go"].includes(service)
            ? {
                  provider: "pdf2zh_next",
                  service,
                  nextOptions: {
                      ali_domains: fields.ali_domains,
                      go_reasoning: fields.go_reasoning,
                  },
              }
            : {}),
    };
}

export function omniService(
    apis: LLMApiData[],
    selected: string,
    preferred: string[],
) {
    const route = selected || preferred[0];
    if (excludedOmniService(route)) return;
    if (omniFree.has(route) || route === "bing-edge")
        return {
            service: route,
            model: route,
            activate: true,
            key: "",
            apiKey: "",
            apiUrl: "",
        } as LLMApiData;
    if (route === "hymt-local")
        return {
            service: route,
            model: "Hy-MT3-1.8B-Q8_0",
            activate: true,
            key: "",
            apiKey: "",
            apiUrl: "",
        } as LLMApiData;
    const active = apis.filter(
        (api) => api.service !== "hymt-local" && !!omniApi(api),
    );
    if (route === "claudecode" && !active.some((a) => a.service === route))
        return {
            service: route,
            model: "sonnet",
            activate: true,
            key: "",
            apiKey: "",
            apiUrl: "",
        } as LLMApiData;
    return active.find((api) => api.service === route);
}

export function omniTarget(target: string) {
    const lang = target.trim().toLowerCase();
    if (["zh", "zh-cn", "zh-hans"].includes(lang)) return "zh-CN";
    if (["zh-tw", "zh-hant"].includes(lang)) return "zh-TW";
    if (lang === "pt-br") return "pt-BR";
    return [
        "en",
        "fr",
        "de",
        "es",
        "ja",
        "ko",
        "it",
        "pt",
        "nl",
        "sv",
    ].includes(lang)
        ? lang
        : "";
}

export type OmniControls = {
    state: string;
    run: (action: "pause" | "stop" | "resume") => Promise<void>;
};
const outputPrefs = {
    mono: "mono",
    dual: "dual",
    "mono-cut": "mono_cut",
    "dual-cut": "dual_cut",
    compare: "compare",
    "crop-compare": "crop_compare",
    bilingual: "omniBilingual",
} as const;
type OutputKind = keyof typeof outputPrefs;
const outputKinds = Object.keys(outputPrefs) as OutputKind[];
type PdfOutput = {
    attachmentService?: string;
    kinds: OutputKind[];
    dualMode: "LR" | "TB";
    transFirst: boolean;
};

export function omniOutput(config: Partial<ServerConfig>): PdfOutput {
    const enabled = (value: unknown) => value === true || value === "true";
    return {
        ...(config.omniService
            ? { attachmentService: config.omniService }
            : {}),
        kinds: outputKinds.filter((k) => enabled(config[outputPrefs[k]])),
        dualMode: config.dualMode === "TB" ? "TB" : "LR",
        transFirst: enabled(config.transFirst),
    };
}

type Task = {
    job: string;
    state: string;
    revision: number;
    running: boolean;
    bilingual?: boolean;
    preflight?: boolean;
    checkOnly?: boolean;
    checkedOnly?: boolean;
    canRecheck?: boolean;
    canFallback?: boolean;
    installation?: { stage: string; percent?: number };
    compileOnly?: boolean;
    texSetup?: string;
    installing?: boolean;
    missingFile?: string;
    error?: string;
    done: number;
    total: number;
    pending: number[];
    options?: { qps: number; concurrency: number; timeoutSec: number };
    parameters?: Record<string, unknown>;
    issues: Record<
        string,
        { reason: string; status?: number; uncertain: boolean }
    >;
    usage: {
        requests: number;
        reused: number;
        reportedRequests: number;
        promptTokens?: number;
        completionTokens?: number;
    };
    pdfOutput?: PdfOutput;
    files?: Record<string, string>;
};
// Only a new job's read-only source check may hand control back to pdf2zh_next.
export class OmniSourceUnavailable extends Error {}

type Options = {
    source?: string;
    skipReferences?: boolean;
    translateTableText?: boolean;
    hybridPool?: { hymt?: boolean; glmFlash?: boolean; apiKey?: string };

    automatic?: boolean;
    // Zotero's bootstrap scope lacks some browser globals.
    host?: Pick<
        typeof globalThis,
        "AbortController" | "fetch" | "setTimeout" | "clearTimeout"
    >;
    diagnose?: () => Promise<Error>;
    pdfOutput?: PdfOutput;
    limits?: {
        rpm: number;
        tpm: number;
        timeoutSec: number;
        retries: number;
        stream: boolean;
    };
    previous?: string;
    // Pending attachment recovery is read-only, even for stale or paused jobs.
    downloadOnly?: boolean;
    identify?: (job: string) => void;
    retry?: { job: string; revision: number; compileOnly: boolean };
    offer?: (
        retry: NonNullable<Options["retry"]>,
        setup?: (notice: (value: string) => void) => Promise<string>,
        fallback?: () => Promise<void>,
    ) => void;
    remember?: (job: string) => void;
    confirm?: (message: string) => boolean;
    saved?: (message: string) => void;
    makeId?: () => string;

    arxiv: string;
    target: string;
    font?: "sans" | "serif" | "kai";
    bilingual?: boolean;
    ignoreCache: boolean;
    glossaryCsv?: string;
    qps?: number;
    concurrency?: number;
    api: ReturnType<typeof omniApi>;
    pair: OmniPair;
    text: (key: string) => string;
    choose: (roots: string[]) => string | undefined;
    progress: (
        done: number,
        total: number,
        detail?: string,
        controls?: OmniControls,
    ) => void;
};

export async function translateArxiv({
    automatic = false,
    source = "en",
    skipReferences,
    translateTableText,
    hybridPool,
    arxiv,
    target,
    font,
    bilingual,
    ignoreCache,
    glossaryCsv,
    qps,
    concurrency,
    api,
    pair,
    text,
    choose,
    progress,
    diagnose,
    pdfOutput,
    limits,
    previous,
    downloadOnly,
    identify,
    retry,
    offer,
    remember,
    confirm,
    saved,
    makeId,
    host = globalThis,
}: Options) {
    const failure = (key: string) =>
        Object.assign(new Error(text("omni-" + key)), { omniReason: key });
    if (!/^[\w-]{43}$/.test(pair.token) || !/^[\w-]{43}$/.test(pair.proof))
        throw failure("offline");
    if (!api && !retry?.compileOnly && !downloadOnly) throw failure("api");
    const base = omniBase(pair);
    async function request(path: string, body?: object) {
        const controller = new host.AbortController();
        const isFile = path.startsWith("/paper/files/");
        const waitMs = path.endsWith("/preview")
            ? 90000
            : isFile
              ? 60000
              : 15000;
        const timeout = host.setTimeout(() => controller.abort(), waitMs);
        try {
            return await host.fetch(base + path, {
                signal: controller.signal,
                method: body ? "POST" : "GET",
                redirect: "error",
                credentials: "omit",
                cache: "no-store",
                headers: {
                    "X-Omni-Client": "zotero-pdf2zh",
                    "X-Omni-Session": pair.token,
                    "Content-Type": "application/json",
                },
                body: body ? JSON.stringify(body) : undefined,
            });
        } catch {
            throw failure(
                isFile
                    ? "download"
                    : path.endsWith("/translate")
                      ? "interrupted"
                      : "offline",
            );
        } finally {
            host.clearTimeout(timeout);
        }
    }
    async function sessionRequest() {
        // Retry only the initial read-only handshake during loopback startup.
        const start = Date.now();
        for (let attempt = 0; ; attempt++) {
            try {
                const response = await request("/api/omni-paper/session");
                if (
                    response.status !== 503 ||
                    attempt >= 2 ||
                    Date.now() - start >= 2000
                )
                    return response;
            } catch (err) {
                if (attempt >= 2 || Date.now() - start >= 2000) throw err;
            }
            await new Promise((resolve) =>
                host.setTimeout(resolve, 350 * (attempt + 1)),
            );
        }
    }
    async function call(action: string, body?: object) {
        const response =
            action === "session" && !body
                ? await sessionRequest()
                : await request("/api/omni-paper/" + action, body);
        const data = (await response.json().catch(() => null)) as unknown as
            | ({
                  error?: string;
                  reason?: string;
                  proof?: string;
                  nextServices?: boolean;
                  paperPreferences?: boolean;
                  pdfOutputs?: boolean;
                  stage: string;
                  percent: number;
                  native?: boolean;
                  ticket: string;
                  roots?: string[];
                  done: number;
                  total: number;
                  passages: number;
              } & Task)
            | null;
        if (!response.ok || !data) {
            if (
                response.status === 404 &&
                data?.error === "missing" &&
                action === "result"
            ) {
                throw failure("missing");
            }
            if (data?.error === "paper_pdf_only") throw failure("pdf-only");
            if (data?.error === "paper_plain_tex") throw failure("plain-tex");
            if (data?.error === "hymt_unavailable") throw failure("hy-error");
            if (data?.error === "profile") throw failure("profile");
            if (data?.error === "api" && response.status === 400)
                throw failure("api");
            if (data?.error === "settings") throw failure("settings");
            if (data?.error === "storage") throw failure("storage");
            if (response.status === 409) throw failure("busy");
            if (response.status === 403 || !body) throw failure("offline");
            if (response.status === 422) {
                const code = /^LLM HTTP (\d{3})/.exec(data?.error || "")?.[1];
                throw new Error(
                    text(
                        data?.reason === "protected"
                            ? "omni-protected"
                            : "omni-model",
                    ) + (code ? " (HTTP " + code + ")" : ""),
                );
            }
            throw failure(action === "translate" ? "interrupted" : "source");
        }
        return data;
    }
    let supportsOutputs = false;
    try {
        const session = await call("session");
        supportsOutputs = session.pdfOutputs === true;
        if (session.proof !== pair.proof) throw failure("offline");
        if (
            !downloadOnly &&
            !retry?.compileOnly &&
            !session.paperPreferences &&
            (source !== "en" || hybridPool || skipReferences)
        )
            throw failure("update-server");
        if (
            api?.provider === "pdf2zh_next" &&
            !session.nextServices &&
            !retry?.compileOnly
        )
            throw failure("update-server");
    } catch (error) {
        if (automatic && !previous && !retry)
            throw new OmniSourceUnavailable("session");
        if (
            diagnose &&
            (error as { omniReason?: string })?.omniReason === "offline"
        )
            throw await diagnose();
        throw error;
    }
    let job = previous && /^[a-f0-9]{40}$/.test(previous) ? previous : "";
    if (retry && (!job || retry.job !== job)) throw failure("missing");
    if (downloadOnly && !job) throw failure("missing");
    if (job) identify?.(job);
    const recovering = !!job;
    let submittedPlan: PdfOutput | undefined;
    async function submitNew() {
        if (pdfOutput && !pdfOutput.kinds.length)
            throw new Error(text("operation-error-no-output-selected"));
        if (
            !supportsOutputs &&
            pdfOutput &&
            (pdfOutput.kinds.length !== 1 ||
                !["mono", "bilingual"].includes(pdfOutput.kinds[0]))
        ) {
            if (automatic) throw new OmniSourceUnavailable("update-server");
            throw failure("update-outputs");
        }
        const preview = await call("preview", { arxiv }).catch((err) => {
            if (automatic)
                throw new OmniSourceUnavailable(
                    (err as { omniReason?: string })?.omniReason || "preview",
                );
            throw err;
        });
        if (
            automatic &&
            (!/^[a-f0-9]{40}$/.test(preview.ticket) ||
                preview.native !== true ||
                preview.roots ||
                !(preview.passages > 0))
        )
            throw new OmniSourceUnavailable("source");
        let paper = preview;
        const ticket = paper.ticket;
        if (!/^[a-f0-9]{40}$/.test(ticket)) throw failure("source");
        if (Array.isArray(paper.roots)) {
            const main = choose(paper.roots);
            if (!main) return;
            if (!paper.roots.includes(main)) throw failure("source");
            paper = await call("select", { ticket, main });
        }
        if (!paper.passages || paper.roots) throw failure("source");
        progress(0, paper.passages);

        job =
            makeId?.() ||
            Array.from(
                crypto.getRandomValues(new Uint8Array(20)) as Uint8Array,
                (v) => v.toString(16).padStart(2, "0"),
            ).join("");
        identify?.(job);
        remember?.(job);
        submittedPlan = supportsOutputs ? pdfOutput : undefined;
        try {
            const payload: Record<string, unknown> = {
                ticket,
                source,
                skipReferences,
                translateTableText,
                ...(hybridPool ? { hybridPool } : {}),
                ...(automatic ? { allowPdfFallback: true } : {}),
                target,
                font,
                bilingual,
                ...(submittedPlan ? { pdfOutput: submittedPlan } : {}),
                ...limits,
                api,
                ignoreCache,
                limit: 0,
                background: true,
                job,
            };
            if (glossaryCsv?.trim()) payload.glossaryCsv = glossaryCsv;
            if (
                typeof qps === "number" &&
                Number.isInteger(qps) &&
                qps >= 1 &&
                qps <= 20
            )
                payload.qps = qps;
            if (
                typeof concurrency === "number" &&
                Number.isInteger(concurrency) &&
                concurrency >= 1 &&
                concurrency <= 20
            )
                payload.concurrency = concurrency;
            await call("translate", payload);
        } catch (error) {
            // Recover an accepted request even when the response was lost.
            try {
                await call("result", { job });
            } catch {
                throw error;
            }
        }
        return true;
    }
    if (!job && !(await submitNew())) return;
    let result: Task;
    let first = recovering,
        failures = 0;
    const sleep = () =>
        new Promise((resolve) => host.setTimeout(resolve, 1250));
    while (true) {
        try {
            result = await call("result", { job });
            failures = 0;
        } catch (err) {
            if (downloadOnly) throw err;
            if ((err as { omniReason?: string })?.omniReason === "missing") {
                // A different Server may still be running the original job.
                // Never replay a submission, a retry, or a task we already saw.
                if (!first || retry || failures) throw err;
                if (!confirm?.(text("omni-restart-missing"))) {
                    saved?.(text("omni-missing"));
                    return;
                }
                first = false;
                if (!(await submitNew())) return;
                continue;
            }
            if (++failures >= 4) throw err;
            await sleep();
            continue;
        }
        const r = result;
        if (r.job !== job || !r.state) throw failure("interrupted");
        if (downloadOnly && r.state !== "complete") return;
        const compileOnly = r.state === "compile_failed" || !!r.compileOnly;
        const preflightFailure =
            r.canRecheck ??
            (r.state === "failed" &&
                r.done === 0 &&
                r.usage.requests === 0 &&
                !r.pending.length &&
                !Object.keys(r.issues).length &&
                r.error?.startsWith("native_"));
        if (r.state === "pdf_fallback") {
            remember?.("");
            throw failure("interrupted");
        }
        if (
            first &&
            retry &&
            (r.revision !== retry.revision ||
                r.running ||
                compileOnly !== retry.compileOnly ||
                (!compileOnly && !preflightFailure))
        )
            throw failure("interrupted");
        if (r.state === "complete") break;
        const stats = r.usage;
        const detail = [
            r.installing
                ? text("omni-preparing-tex") +
                  (r.installation?.percent != null
                      ? " " + r.installation.percent + "%"
                      : "")
                : r.checkOnly || (r.preflight && r.state === "running")
                  ? text("omni-checking")
                  : r.state === "compiling"
                    ? text("omni-typeset")
                    : r.state === "paused" || r.state === "pausing"
                      ? text("omni-" + r.state)
                      : "OmniPaper",
            r.done + "/" + r.total,
            ...(r.pending.length ? ["… " + r.pending.length] : []),
            ...(r.options
                ? [
                      r.options.qps +
                          " QPS · ∥ " +
                          r.options.concurrency +
                          " · " +
                          r.options.timeoutSec +
                          "s",
                  ]
                : []),
            text("omni-reused") + " " + stats.reused,
            "Token " +
                (stats.reportedRequests
                    ? (stats.promptTokens || 0) +
                      (stats.completionTokens || 0) +
                      (stats.reportedRequests < stats.requests ? " + ?" : "")
                    : "—"),
        ].join(" · ");
        const resume = async (confirmed = false) => {
            if ((await call("session")).proof !== pair.proof)
                throw failure("offline");
            await call("resume", {
                ...(confirmed ? { confirm: true } : {}),
                job,
                font,
                bilingual,
                ...(compileOnly
                    ? { compileOnly: true }
                    : {
                          api,
                          qps,
                          concurrency,
                          ...limits,
                          ...(hybridPool ? { hybridPool } : {}),
                      }),
                background: true,
                revision: r.revision,
            });
        };
        const controls: OmniControls = {
            state: r.checkOnly ? "compiling" : r.state,
            run: async (action) => {
                if (action === "resume") await resume();
                else await call(action, { job, revision: r.revision });
            },
        };
        progress(r.done, r.total, detail, controls);
        const needsSetup =
            r.texSetup &&
            !["disabled", "bubblewrap", "ready"].includes(r.texSetup);
        // A successful check is also eligible for recheck/fallback. When the
        // user explicitly translates again, use the normal resume confirmation.
        const readyToResume =
            first &&
            r.state === "paused" &&
            r.checkedOnly &&
            !compileOnly &&
            !needsSetup &&
            !r.error;
        if (!r.running && first && retry) {
            await resume();
        } else if (
            !r.running &&
            offer &&
            !readyToResume &&
            (compileOnly || preflightFailure)
        ) {
            const token = { job, revision: r.revision, compileOnly };
            const firstSetup =
                !compileOnly &&
                r.texSetup === "idle" &&
                r.error !== "native_setup_failed";
            saved?.(
                [
                    firstSetup
                        ? text("omni-need-tex")
                        : compileOnly
                          ? text("omni-compile")
                          : r.texSetup
                            ? text("omni-preflight-saved")
                            : "",
                    firstSetup
                        ? ""
                        : r.checkedOnly
                          ? text("omni-checked")
                          : preflightFailure && !r.texSetup
                            ? text("omni-preflight")
                            : r.error,
                    r.missingFile,
                ]
                    .filter(Boolean)
                    .join(" · "),
            );
            offer(
                token,
                needsSetup
                    ? async (notice) => {
                          let status = await call("tex-setup", {
                              ...token,
                              start: true,
                          });
                          if (status.stage === "checking") {
                              const revision = token.revision + 1;
                              notice(text("omni-checking"));
                              for (;;) {
                                  const current = await call("result", { job });
                                  if (
                                      current.job !== job ||
                                      current.revision !== revision
                                  )
                                      throw failure("interrupted");
                                  if (!current.running) {
                                      if (!current.canRecheck)
                                          throw failure("interrupted");
                                      token.revision = revision;
                                      if (current.checkedOnly)
                                          return text("omni-checked");
                                      if (
                                          current.error ===
                                          "native_setup_failed"
                                      )
                                          throw new Error(
                                              text("omni-install-failed"),
                                          );
                                      return [
                                          text("omni-preflight"),
                                          current.missingFile,
                                      ]
                                          .filter(Boolean)
                                          .join(" · ");
                                  }
                                  if (current.installation?.percent != null)
                                      notice(
                                          "TinyTeX " +
                                              current.installation.percent +
                                              "%",
                                      );
                                  else notice(text("omni-checking"));
                                  await sleep();
                              }
                          }
                          while (
                              ["download", "extract", "fonts"].includes(
                                  status.stage,
                              )
                          ) {
                              notice(
                                  status.stage === "extract"
                                      ? text("omni-extract")
                                      : status.stage === "fonts"
                                        ? text("omni-preparing-tex")
                                        : "TinyTeX " + status.percent + "%",
                              );
                              await sleep();
                              status = await call("tex-setup", {});
                          }
                          if (status.stage !== "ready")
                              throw new Error(
                                  text("omni-install-failed") +
                                      " · " +
                                      (status.reason || status.stage),
                              );
                          // Legacy servers install TeX without verifying this paper.
                          return text("omni-saved");
                      }
                    : undefined,
                automatic && r.canFallback && preflightFailure && !compileOnly
                    ? async () => {
                          const result = await call("pdf-fallback", {
                              job,
                              revision: token.revision,
                          });
                          if (
                              result.job !== job ||
                              result.state !== "pdf_fallback" ||
                              result.revision !== token.revision + 1
                          )
                              throw failure("interrupted");
                          remember?.("");
                      }
                    : undefined,
            );
            return;
        } else if (r.state === "review") {
            // Only a manual return to a versioned job may authorize another charge.
            if (first && !r.running && Number.isInteger(r.revision)) {
                if (
                    !confirm?.(
                        text(
                            Object.values(r.issues).some((i) => i.uncertain)
                                ? "omni-review-confirm"
                                : "omni-recover",
                        ) +
                            " " +
                            r.done +
                            "/" +
                            r.total,
                    )
                )
                    return;
                await resume(true);
                first = false;
                await sleep();
                continue;
            }
            const issue = Object.entries(r.issues)[0];
            const code = issue?.[1].status;
            const reason = issue?.[1].reason || "";
            const key = [
                "timeout",
                "length",
                "stream",
                "network",
                "empty",
            ].includes(reason)
                ? reason
                : "unknown";
            saved?.(
                [
                    r.done + "/" + r.total,
                    issue ? "#" + issue[0] : "",
                    code ? "HTTP " + code : text("omni-" + key),
                    text("omni-saved"),
                ]
                    .filter(Boolean)
                    .join(" · "),
            );
            return;
        } else if (!r.running && first) {
            if (
                !confirm?.(
                    (readyToResume ? text("omni-checked") + "\n" : "") +
                        text("omni-recover") +
                        " " +
                        r.done +
                        "/" +
                        r.total +
                        " · " +
                        job.slice(0, 8),
                )
            )
                return;
            await resume();
        } else if (r.state === "stopped") return;
        else if (!r.running && r.state !== "paused") {
            const entries = Object.entries(r.issues);
            const issue = entries.find(([, v]) => !v.uncertain) || entries[0];
            const reason = issue?.[1].reason || "";
            const connectionReasons = [
                "tls_eof",
                "certificate",
                "dns",
                "connect_timeout",
                "refused",
                "proxy",
                "tls",
            ];
            const failureCode = connectionReasons.includes(reason)
                ? reason.replace("_", "-")
                : "connect";
            if (r.error === "next_environment" || r.error === "next_config")
                throw Object.assign(
                    failure(
                        r.error === "next_environment"
                            ? "next-environment"
                            : "api",
                    ),
                    { omniJob: job },
                );
            if (r.error === "transport_missing")
                throw Object.assign(failure("transport"), { omniJob: job });
            if (r.error?.startsWith("hymt_"))
                throw Object.assign(
                    new Error(
                        text(
                            r.error === "hymt_memory"
                                ? "omni-hy-memory"
                                : "omni-hy-error",
                        ) +
                            " · " +
                            r.error,
                    ),
                    { omniJob: job },
                );
            const code =
                r.state === "compile_failed"
                    ? "compile"
                    : r.error?.startsWith("native_runtime_") ||
                        r.error === "native_compiler_unavailable"
                      ? "runtime"
                      : r.error === "native_bwrap_userns"
                        ? "bwrap"
                        : r.error === "native_cjk_missing"
                          ? "cjk"
                          : r.error === "native_eps_unavailable" ||
                              r.error === "native_eps_failed"
                            ? "eps"
                            : r.error === "native_font_missing"
                              ? "font"
                              : r.error === "native_biber_missing" ||
                                  r.error === "native_bibtex_missing" ||
                                  r.error === "native_bibliography_failed"
                                ? "bib"
                                : r.state === "failed" &&
                                    r.error?.startsWith("native_")
                                  ? "preflight"
                                  : [
                                          "storage",
                                          "budget",
                                          "rate",
                                          "timeout",
                                          "auth",
                                          "quota",
                                          "connect",
                                          "source",
                                      ].includes(r.error || "")
                                    ? r.error
                                    : reason === "auth" ||
                                        reason === "quota" ||
                                        reason === "empty"
                                      ? reason
                                      : "model";
            throw Object.assign(
                new Error(
                    text("omni-" + (code === "connect" ? failureCode : code)) +
                        (r.missingFile ? " · " + r.missingFile : "") +
                        " · " +
                        job.slice(0, 8) +
                        " · " +
                        r.done +
                        "/" +
                        r.total +
                        (issue
                            ? " · #" +
                              issue[0] +
                              (issue[1].status
                                  ? " HTTP " + issue[1].status
                                  : "")
                            : ""),
                ),
                { omniJob: job },
            );
        }
        first = false;
        await sleep();
    }
    if (result.done !== result.total || Object.keys(result.issues).length)
        throw failure("interrupted");
    const plan = result.pdfOutput;
    const kinds: OutputKind[] = plan?.kinds ?? [
        result.bilingual ? "bilingual" : "mono",
    ];
    if (
        !Array.isArray(kinds) ||
        !kinds.length ||
        kinds.some((k) => !outputKinds.includes(k)) ||
        new Set(kinds).size !== kinds.length
    )
        throw failure("download");
    if (
        submittedPlan &&
        (!plan ||
            plan.dualMode !== submittedPlan.dualMode ||
            plan.transFirst !== submittedPlan.transFirst ||
            kinds.length !== submittedPlan.kinds.length ||
            kinds.some((k) => !submittedPlan!.kinds.includes(k)))
    )
        throw failure("download");
    const outputs = [];
    let group = "";
    for (const type of kinds) {
        const key =
            !plan || type === "mono"
                ? "pdf"
                : type === "dual"
                  ? plan.dualMode === "TB"
                      ? "TB_dual"
                      : "LR_dual"
                  : type;
        const filename = key === "pdf" ? "translated" : key;
        const path = result.files?.[key];
        const match =
            /^\/paper\/files\/([a-f0-9]{32})\/([a-zA-Z_-]+)\.pdf$/.exec(
                path || "",
            );
        if (!match || match[2] !== filename || (group && group !== match[1]))
            throw failure("download");
        group = match[1];
        const response = await request(path!);
        if (!response.ok) throw failure("download");
        outputs.push({
            type,
            suffix: type === "dual" ? key : type,
            bytes: new Uint8Array(await response.arrayBuffer()),
        });
    }
    return outputs;
}

export async function findOmniPair(
    homes: string[],
    read: (home: string, file: string) => Promise<OmniPair>,
) {
    for (const home of homes) {
        for (const file of ["omni-active.json", "omni-8920.json"]) {
            try {
                const pair = await read(home, file);
                if (
                    /^[\w-]{43}$/.test(pair?.token) &&
                    /^[\w-]{43}$/.test(pair?.proof)
                ) {
                    omniBase(pair);
                    return pair;
                }
            } catch {
                /* legacy local launcher may still be in use */
            }
        }
    }
}
