/* eslint-disable no-restricted-globals */
/* global appendSelectOption, t, Zotero, DEFAULT_SERVICES, bindInputSelectValue, currentData, document, fetch, findExtraFieldRow, mergedServices, navigator, removeExtraFieldRow, updateDeepSeekReasoningEffortState, updateModelOptions, window */

(() => {
    "use strict";

    const DEPRECATED_DEEPSEEK_MODELS = new Set([
        "deepseek-chat",
        "deepseek-reasoner",
    ]);

    const GO_URL = "https://opencode.ai/inference/go/openai/v1";
    // Offline defaults for known models. Refresh from Go's public model list.
    const efforts = ["none", "low", "medium", "high", "xhigh", "max"];
    const goCapabilities = new Map();
    const goModels = new Map();
    const ranges = {
        temperature: [0, 2],
        top_p: [0, 1],
        top_k: [1, 2147483647],
        max_tokens: [1, 2147483647],
        frequency_penalty: [-2, 2],
        presence_penalty: [-2, 2],
        seed: [-2147483648, 2147483647],
    };
    function goFields(model) {
        const id = model.trim().toLowerCase();
        const caps = goModels.get(id)?.capabilities;
        const off = [
            "kimi-k3",
            "kimi-k3.1-pro",
            "minimax-m4",
            "iceman-contributor-free",
        ].includes(id);
        const fields = [...Object.keys(ranges), "stop"]
            .filter((key) => {
                if (!["temperature", "top_p", "top_k"].includes(key))
                    return true;
                if (caps) return caps[key] === true;
                if (off) return false;
                if (key === "temperature" && id === "longcat-2.5") return false;
                return !(key === "top_k" && id === "minimax-m3.1-flash");
            })
            .map((key) => ({ key, labelKey: "go_" + key }));
        fields.push({ key: "openai_timeout", labelKey: "timeout" });
        if (caps?.structured_output !== false)
            fields.push({
                key: "openai_enable_json_mode",
                type: "bool",
                labelKey: "json",
            });
        return fields;
    }
    function goParameters(model, extra) {
        const allowed = new Set(goFields(model).map((field) => field.key));
        const result = {};
        for (const [key, raw] of Object.entries(extra)) {
            if (raw === "" || key === "go_reasoning") continue;
            const invalid = () => new Error(t("goInvalid", key));
            if (!allowed.has(key)) throw invalid();
            if (key === "openai_timeout") {
                if (!Number.isFinite(Number(raw)) || Number(raw) <= 0)
                    throw invalid();
                result[key] = String(Number(raw));
                continue;
            }
            if (key === "openai_enable_json_mode") {
                if (!["true", "false"].includes(String(raw))) throw invalid();
                result[key] = String(raw) === "true";
                continue;
            }
            if (key === "stop") {
                let stop = raw;
                if (typeof raw === "string" && raw.trim().startsWith("[")) {
                    try {
                        stop = JSON.parse(raw);
                    } catch {
                        throw invalid();
                    }
                }
                const list = Array.isArray(stop) ? stop : [stop];
                if (
                    !list.length ||
                    list.length > 4 ||
                    list.some((v) => typeof v !== "string" || !v.length)
                )
                    throw invalid();
                result.stop = stop;
                continue;
            }
            const [min, max] = ranges[key];
            const n = Number(raw);
            const bound =
                key === "max_tokens"
                    ? (goModels.get(model.toLowerCase())?.limit?.output ?? max)
                    : max;
            if (
                !String(raw).trim() ||
                !Number.isFinite(n) ||
                n < min ||
                n > bound ||
                (["seed", "top_k", "max_tokens"].includes(key) &&
                    !Number.isInteger(n))
            )
                throw invalid();
            result[key] = n;
        }
        return result;
    }
    function goChoices(model) {
        const capability = goCapabilities.get(model);
        const deepseek = model.startsWith("deepseek-v4");
        let levels = capability?.effort;
        if (!capability) {
            if (model === "deepseek-v4-pro") levels = ["high", "max"];
            else if (
                [
                    "deepseek-v4.1-flash",
                    "glm-5.3",
                    "glm-5.3-flash",
                    "glm-5.4",
                    "kimi-k3.1-pro",
                ].includes(model)
            )
                levels = ["low", "high", "max"];
            else if (
                [
                    "minimax-m3.1-flash",
                    "minimax-m4",
                    "step-5",
                    "beam-contributor",
                ].includes(model)
            )
                levels = efforts.slice(1);
            else if (model === "kimi-k3") levels = ["max"];
            else if (["hy4", "hy4-flash"].includes(model))
                levels = ["none", "high"];
        }
        const choices = ["provider"];
        if (
            deepseek ||
            capability?.toggle ||
            (!capability && model === "longcat-2.5")
        )
            choices.push("disabled", "enabled");
        return choices.concat(
            efforts.filter((level) => levels?.includes(level)),
        );
    }

    function refreshGoReasoning(service, saved) {
        const group = document.getElementById("go-options");
        group.hidden = service !== "opencode-go";
        if (group.hidden) return;
        const select = document.getElementById("go-reasoning");
        const model = document
            .getElementById("model")
            .value.trim()
            .toLowerCase();
        const previous =
            saved ?? (select.dataset.model === model ? select.value : "");
        const choices = goChoices(model);
        // Preserve a saved setting for a newer model when the list is offline.
        if (
            !goCapabilities.has(model) &&
            (efforts.includes(previous) ||
                ["disabled", "enabled"].includes(previous)) &&
            !choices.includes(previous)
        )
            choices.push(previous);
        select.dataset.model = model;
        select.replaceChildren();
        document.getElementById("go-label").textContent =
            t("thinkingMode") + " · OpenCode Go";
        document.getElementById("go-hint").textContent = t("goReasoningHint");
        for (const choice of choices) {
            const label =
                choice === "provider"
                    ? t("siliconflowDefault")
                    : choice === "none"
                      ? t("disabled")
                      : efforts.includes(choice)
                        ? t("thinkingEffort") + " · " + choice
                        : t(choice);
            appendSelectOption(select, choice, label);
        }
        select.value = choices.includes(previous)
            ? previous
            : model.startsWith("deepseek-v4")
              ? "disabled"
              : "provider";
    }

    function goOptions(model, choice) {
        const deepseek = model.toLowerCase().startsWith("deepseek-v4");
        choice ||= deepseek ? "disabled" : "provider";
        if (choice === "provider") return {};
        if (["enabled", "disabled"].includes(choice))
            return { thinking: { type: choice } };
        if (!efforts.includes(choice))
            throw new Error("Invalid OpenCode Go reasoning setting");
        return {
            reasoning_effort: choice,
            ...(deepseek && choice !== "none"
                ? { thinking: { type: "enabled" } }
                : {}),
        };
    }

    const DEFAULT_CHAT_URLS = {
        "opencode-go": GO_URL,
        deepseek: "https://api.deepseek.com/v1",
        openai: "https://api.openai.com/v1",
        silicon: "https://api.siliconflow.cn/v1",
        zhipu: "https://open.bigmodel.cn/api/paas/v4",
        AliyunDashScope: "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "qwen-mt": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        modelscope: "https://api-inference.modelscope.cn/v1",
        grok: "https://api.x.ai/v1",
        groq: "https://api.groq.com/openai/v1",
    };

    const SKIPPED_PROBE_SERVICES = new Set([
        "tencent",
        "azure",
        "azure-openai",
        "dify",
        "anythingllm",
        "claudecode",
        "argos",
    ]);

    function normalizeBaseUrl(value) {
        return String(value || "")
            .trim()
            .replace(/\/+$/, "");
    }

    function modelRequestSpec(service, baseUrl, apiKey) {
        const serviceConfig = DEFAULT_SERVICES[service] || {};
        const defaultBase = serviceConfig.urls?.[0] || "";
        const base = normalizeBaseUrl(baseUrl || defaultBase);

        if (service === "deepseek") {
            if (!apiKey) throw new Error(t("apiKeyRequired"));
            return {
                url: "https://api.deepseek.com/models",
                headers: { Authorization: `Bearer ${apiKey}` },
            };
        }

        if (service === "opencode-go")
            return {
                url: "https://opencode.ai/inference/go/v1/models",
                headers: {},
            };
        if (service === "openai") {
            if (!apiKey) throw new Error(t("apiKeyRequired"));
            return {
                url: `${base || "https://api.openai.com/v1"}/models`,
                headers: { Authorization: `Bearer ${apiKey}` },
            };
        }

        if (service === "gemini") {
            if (!apiKey) throw new Error(t("apiKeyRequired"));
            const geminiBase =
                base || "https://generativelanguage.googleapis.com/v1beta";
            return {
                url: `${geminiBase}/models?key=${encodeURIComponent(apiKey)}`,
                headers: {},
            };
        }

        if (service === "ollama") {
            const ollamaBase = base || "http://localhost:11434";
            return { url: `${ollamaBase}/api/tags`, headers: {} };
        }

        if (!base) throw new Error(t("baseUrlRequired"));
        return {
            url: base.endsWith("/models") ? base : `${base}/models`,
            headers: apiKey ? { Authorization: `Bearer ${apiKey}` } : {},
        };
    }

    async function requestRaw(method, url, headers = {}, bodyObj = undefined) {
        const reqHeaders = { ...headers };
        let bodyStr;
        if (bodyObj !== undefined) {
            reqHeaders["Content-Type"] = "application/json";
            bodyStr = JSON.stringify(bodyObj);
        }

        if (typeof Zotero !== "undefined" && Zotero?.HTTP?.request) {
            try {
                const xhr = await Zotero.HTTP.request(method, url, {
                    headers: reqHeaders,
                    body: bodyStr,
                    timeout: 15000,
                    successCodes: false,
                });
                const rawText = String(xhr.responseText ?? "");
                let json = null;
                try {
                    json = rawText ? JSON.parse(rawText) : null;
                } catch {
                    json = null;
                }
                return { status: xhr.status || 0, rawText, json };
            } catch (err) {
                const status = err?.status || err?.xmlhttp?.status || 0;
                const rawText = String(
                    err?.xmlhttp?.responseText || err?.message || err || "",
                );
                let json = null;
                try {
                    json = rawText ? JSON.parse(rawText) : null;
                } catch {
                    json = null;
                }
                if (status > 0) {
                    return { status, rawText, json };
                }
                throw err;
            }
        }

        const response = await fetch(url, {
            method,
            headers: reqHeaders,
            body: bodyStr,
        });
        const rawText = await response.text();
        let json = null;
        try {
            json = rawText ? JSON.parse(rawText) : null;
        } catch {
            json = null;
        }
        return { status: response.status, rawText, json };
    }

    function redactProbeSecrets(text) {
        return String(text || "")
            .replace(/\bBearer\s+[A-Za-z0-9._~+/=-]+/gi, "Bearer [REDACTED]")
            .replace(/\bsk-[A-Za-z0-9_-]{10,}\b/g, "sk-***");
    }

    function extractProbeErrorText(rawText, parsedJson = null) {
        let obj = parsedJson;
        if (obj === null || obj === undefined) {
            const trimmed = String(rawText || "").trim();
            if (trimmed.startsWith("{") || trimmed.startsWith("[")) {
                try {
                    obj = JSON.parse(trimmed);
                } catch {
                    obj = null;
                }
            }
        }
        let extracted = "";
        if (obj && typeof obj === "object") {
            const err = obj.error;
            if (err && typeof err === "object" && !Array.isArray(err)) {
                const msg = String(
                    err.message ?? err.msg ?? err.detail ?? "",
                ).trim();
                const meta = [err.code, err.type, err.param]
                    .filter(
                        (v) =>
                            (typeof v === "string" || typeof v === "number") &&
                            String(v).trim() &&
                            !msg
                                .toLowerCase()
                                .includes(String(v).trim().toLowerCase()),
                    )
                    .map((v) => String(v).trim());
                extracted = msg
                    ? meta.length
                        ? `${msg} (${meta.join(", ")})`
                        : msg
                    : meta.join(", ");
            } else if (typeof err === "string" && err.trim()) {
                const extraMsg =
                    typeof obj.message === "string" &&
                    obj.message.trim() &&
                    obj.message.trim() !== err.trim()
                        ? `: ${obj.message.trim()}`
                        : "";
                extracted = `${err.trim()}${extraMsg}`;
            }
            if (!extracted) {
                for (const key of ["message", "msg", "error_msg"]) {
                    if (typeof obj[key] === "string" && obj[key].trim()) {
                        extracted = obj[key].trim();
                        break;
                    }
                }
            }
            if (!extracted) {
                if (typeof obj.detail === "string" && obj.detail.trim()) {
                    extracted = obj.detail.trim();
                } else if (Array.isArray(obj.detail) && obj.detail.length) {
                    extracted = obj.detail
                        .map((item) => {
                            if (typeof item === "string") return item.trim();
                            if (!item || typeof item !== "object") return "";
                            const loc = Array.isArray(item.loc)
                                ? item.loc
                                      .filter((part) => part !== "body")
                                      .join(".")
                                : "";
                            const msg = String(
                                item.msg ?? item.message ?? "",
                            ).trim();
                            return loc && msg
                                ? `${loc}: ${msg}`
                                : msg || JSON.stringify(item);
                        })
                        .filter(Boolean)
                        .join("; ");
                }
            }
        }
        const candidate = extracted || String(rawText || "");
        return redactProbeSecrets(candidate).replace(/\s+/g, " ").trim();
    }

    async function requestJson(url, headers) {
        const res = await requestRaw("GET", url, headers);
        if (res.status < 200 || res.status >= 300) {
            const detail = extractProbeErrorText(res.rawText, res.json).slice(
                0,
                320,
            );
            throw new Error(
                detail ? `HTTP ${res.status}: ${detail}` : `HTTP ${res.status}`,
            );
        }
        if (res.json !== null) return res.json;
        return JSON.parse(res.rawText || "{}");
    }

    function diagnoseProbeFailure(
        status,
        rawText,
        model,
        service,
        parsedJson = null,
    ) {
        if (service === "opencode-go" && status === 403) return t("goDenied");
        const readable = extractProbeErrorText(rawText, parsedJson);
        const lower = `${status} ${rawText || ""} ${readable}`.toLowerCase();
        if (
            status === 402 ||
            lower.includes("insufficient_quota") ||
            lower.includes("insufficient_balance") ||
            lower.includes("account_overdue") ||
            lower.includes("arrearage") ||
            lower.includes("余额不足") ||
            lower.includes("欠费")
        ) {
            return t("testQuotaFailed");
        }
        if (
            status === 401 ||
            lower.includes("invalid_api_key") ||
            lower.includes("invalid api key") ||
            lower.includes("incorrect api key") ||
            lower.includes("authentication_error")
        ) {
            return t("testAuthFailed");
        }
        if (status === 429 || lower.includes("rate_limit_exceeded")) {
            return t("testRateLimit");
        }
        if (
            lower.includes("model_not_found") ||
            lower.includes("modelnotfound") ||
            lower.includes("model can not be found") ||
            /\bthe model [`'"]?[a-z0-9._:/-]+[`'"]? does not exist\b/.test(
                lower,
            ) ||
            lower.includes("model not exist") ||
            lower.includes("does not exist or you do not have access") ||
            lower.includes("not supported for generatecontent") ||
            (status === 404 && service === "gemini" && Boolean(model))
        ) {
            return t("testModelNotFound", model || service);
        }
        if (lower.includes("<!doctype html") || lower.includes("<html")) {
            return t("testHtmlEndpoint");
        }
        const compact =
            readable.length > 360 ? `${readable.slice(0, 357)}...` : readable;
        return t(
            "testNetworkFailed",
            status
                ? `HTTP ${status}${compact ? ": " + compact : ""}`
                : compact || "Network error",
        );
    }

    async function runAdvisoryConnectionProbe(opts = {}) {
        const service =
            opts.service ?? document.getElementById("service")?.value ?? "";
        const model =
            opts.model ?? document.getElementById("model")?.value ?? "";
        const baseUrl =
            opts.baseUrl ??
            opts.apiUrl ??
            document.getElementById("apiUrl")?.value ??
            "";
        const apiKey =
            opts.apiKey ?? document.getElementById("apiKey")?.value ?? "";
        const cleanService = String(service || "").trim();
        const lowerService = cleanService.toLowerCase();
        if (!cleanService) {
            throw new Error(t("baseUrlRequired"));
        }
        if (
            SKIPPED_PROBE_SERVICES.has(cleanService) ||
            SKIPPED_PROBE_SERVICES.has(lowerService)
        ) {
            return { kind: "skipped", message: t("testSkipped") };
        }

        const started = Date.now();

        if (lowerService === "ollama") {
            let base = normalizeBaseUrl(baseUrl || "http://localhost:11434");
            if (base.endsWith("/v1")) base = base.slice(0, -3);
            let res;
            try {
                res = await requestRaw("GET", `${base}/api/tags`);
            } catch {
                return { kind: "error", message: t("testOllamaOffline") };
            }
            if (res.status < 200 || res.status >= 300 || !res.json) {
                return {
                    kind: "error",
                    message: diagnoseProbeFailure(
                        res.status,
                        res.rawText,
                        model,
                        lowerService,
                    ),
                };
            }
            const installed = extractModelIds(res.json);
            if (model) {
                const hit = installed.some(
                    (item) =>
                        item === model ||
                        item === `${model}:latest` ||
                        item.split(":")[0] === model,
                );
                if (!hit) {
                    return {
                        kind: "error",
                        message: t("testOllamaMissingModel", model),
                    };
                }
            }
            return {
                kind: "ok",
                message: t("testOk", Math.max(1, Date.now() - started)),
            };
        }

        if (lowerService === "xinference") {
            const base = normalizeBaseUrl(baseUrl || "http://127.0.0.1:9997");
            const url = base.endsWith("/models")
                ? base
                : `${base.replace(/\/v1$/, "")}/v1/models`;
            const res = await requestRaw("GET", url);
            if (res.status >= 200 && res.status < 300) {
                return {
                    kind: "ok",
                    message: t("testOk", Math.max(1, Date.now() - started)),
                };
            }
            return {
                kind: "error",
                message: diagnoseProbeFailure(
                    res.status,
                    res.rawText,
                    model,
                    lowerService,
                ),
            };
        }

        if (lowerService === "deepl") {
            if (!apiKey) return { kind: "error", message: t("apiKeyRequired") };
            const host = apiKey.endsWith(":fx")
                ? "https://api-free.deepl.com"
                : "https://api.deepl.com";
            const base = normalizeBaseUrl(baseUrl || host);
            const res = await requestRaw("GET", `${base}/v2/usage`, {
                Authorization: `DeepL-Auth-Key ${apiKey}`,
            });
            if (res.status === 200) {
                return {
                    kind: "ok",
                    message: t("testOk", Math.max(1, Date.now() - started)),
                };
            }
            return {
                kind: "error",
                message: diagnoseProbeFailure(
                    res.status,
                    res.rawText,
                    model,
                    lowerService,
                ),
            };
        }

        if (lowerService === "gemini") {
            if (!apiKey) return { kind: "error", message: t("apiKeyRequired") };
            const base = normalizeBaseUrl(
                baseUrl || "https://generativelanguage.googleapis.com/v1beta",
            );
            const cleanModel = model.startsWith("models/")
                ? model.slice("models/".length)
                : model;
            const path = cleanModel
                ? `/models/${encodeURIComponent(cleanModel)}`
                : "/models";
            const res = await requestRaw(
                "GET",
                `${base}${path}?key=${encodeURIComponent(apiKey)}`,
            );
            if (res.status >= 200 && res.status < 300 && res.json) {
                return {
                    kind: "ok",
                    message: t("testOk", Math.max(1, Date.now() - started)),
                };
            }
            return {
                kind: "error",
                message: diagnoseProbeFailure(
                    res.status,
                    res.rawText,
                    cleanModel,
                    "gemini",
                ),
            };
        }

        const defaultBase =
            DEFAULT_CHAT_URLS[cleanService] ||
            DEFAULT_CHAT_URLS[lowerService] ||
            DEFAULT_SERVICES[cleanService]?.urls?.[0] ||
            "";
        const base = normalizeBaseUrl(baseUrl || defaultBase);
        if (!base) {
            return { kind: "error", message: t("baseUrlRequired") };
        }
        if (!/^https?:\/\//i.test(base)) {
            return { kind: "error", message: t("testInvalidUrl") };
        }
        if (!apiKey) {
            return { kind: "error", message: t("apiKeyRequired") };
        }
        const targetModel =
            model || DEFAULT_SERVICES[cleanService]?.models?.[0] || "";
        if (!targetModel) {
            return { kind: "error", message: t("modelRequired") };
        }

        const hasTrailingCompletions = /\/chat\/completions$/i.test(base);
        const endpoint = hasTrailingCompletions
            ? base
            : `${base}/chat/completions`;
        const payload = {
            model: targetModel,
            messages: [{ role: "user", content: "Hi" }],
            ...(lowerService === "qwen-mt"
                ? {
                      translation_options: {
                          source_lang: "English",
                          target_lang: "Chinese",
                      },
                  }
                : lowerService === "openai" &&
                    /^https:\/\/api\.openai\.com\/v1\/chat\/completions$/i.test(
                        endpoint,
                    ) &&
                    /^gpt-6-luna(?:-\d{4}-\d{2}-\d{2})?$/.test(targetModel)
                  ? { max_completion_tokens: 16 }
                  : { max_tokens: 1 }),
        };
        if (
            lowerService === "deepseek" &&
            (targetModel === "deepseek-flash" ||
                targetModel.startsWith("deepseek-v4-"))
        ) {
            payload.thinking = { type: "disabled" };
        }
        if (cleanService === "silicon" && !opts.useProviderDefault) {
            // A connectivity check never needs paid reasoning.
            payload.enable_thinking = false;
        }

        const headers = { Authorization: `Bearer ${apiKey}` };
        if (cleanService === "opencode-go") {
            if (base !== GO_URL)
                return { kind: "error", message: t("testInvalidUrl") };
            headers["User-Agent"] = "Zotero-PDF2zh/4.3.2";
            headers["x-opencode-session"] = window.crypto.randomUUID();
            const controls = goParameters(targetModel, opts.goExtra || {});
            // Never turn a connection check into a full generation.
            delete controls.max_tokens;
            // These are translator settings, not Chat Completions body keys.
            delete controls.openai_timeout;
            delete controls.openai_enable_json_mode;
            Object.assign(
                payload,
                controls,
                goOptions(targetModel, opts.goReasoning),
            );
        }
        let res = await requestRaw("POST", endpoint, headers, payload);
        const error = res.json?.error ?? res.json;
        const errorMessage = error?.message ?? res.rawText;
        if (
            payload.max_tokens !== undefined &&
            lowerService !== "qwen-mt" &&
            res.status === 400 &&
            ((error?.code === "unsupported_parameter" &&
                error.param === "max_tokens") ||
                /unsupported parameter:\s*['"`]?max_tokens\b|\bmax_tokens['"`]?\s+(?:is\s+)?(?:not supported|unsupported)|\buse\s+['"`]?max_completion_tokens['"`]?\s+instead\b/i.test(
                    errorMessage,
                ))
        ) {
            delete payload.max_tokens;
            // Reasoning tokens count toward this cap and may leave no visible text.
            payload.max_completion_tokens = 16;
            res = await requestRaw("POST", endpoint, headers, payload);
        }
        const elapsed = Math.max(1, Date.now() - started);
        if (
            res.status >= 200 &&
            res.status < 300 &&
            res.json &&
            !res.json.error
        ) {
            return {
                kind: "ok",
                message: hasTrailingCompletions
                    ? t("testOkTrailingWarning", elapsed)
                    : t("testOk", elapsed),
            };
        }
        const errBody =
            typeof res.json?.error === "object"
                ? JSON.stringify(res.json.error)
                : res.rawText;
        return {
            kind: "error",
            message: diagnoseProbeFailure(
                res.status,
                errBody,
                targetModel,
                lowerService,
                res.json,
            ),
        };
    }

    function extractModelIds(payload) {
        let list = [];
        if (Array.isArray(payload)) list = payload;
        else if (Array.isArray(payload?.data)) list = payload.data;
        else if (Array.isArray(payload?.models)) list = payload.models;
        else if (Array.isArray(payload?.result?.data))
            list = payload.result.data;
        else if (Array.isArray(payload?.result)) list = payload.result;

        return [
            ...new Set(
                list
                    .map((item) => {
                        if (typeof item === "string") return item;
                        return (
                            item?.id ||
                            item?.name ||
                            item?.model ||
                            item?.model_name ||
                            ""
                        );
                    })
                    .map((value) => {
                        const normalized = String(value);
                        return normalized.startsWith("models/")
                            ? normalized.slice("models/".length)
                            : normalized;
                    })
                    .filter(Boolean),
            ),
        ];
    }

    function setStatusFeedback(statusEl, message, kind = "info", tooltip = "") {
        if (!statusEl) return;
        statusEl.classList.remove("error", "ok");
        if (kind === "error") statusEl.classList.add("error");
        if (kind === "ok") statusEl.classList.add("ok");
        statusEl.textContent = message;
        statusEl.title =
            tooltip && tooltip !== message
                ? message
                    ? `${message}\n${tooltip}`
                    : tooltip
                : message;
    }

    function installModelFetchControls() {
        const footer = document.querySelector(".button-container");
        const link = document.getElementById("service-doc-link");
        if (!footer || !link || document.getElementById("fetch-models-btn"))
            return;

        const left = document.createElement("div");
        left.className = "model-list-actions";
        footer.insertBefore(left, link);
        left.appendChild(link);

        const testBtn = document.createElement("button");
        testBtn.type = "button";
        testBtn.id = "test-connection-btn";
        testBtn.className = "btn btn-secondary btn-compact";
        testBtn.textContent = t("testConn");
        testBtn.title = t("testAdvisoryHint");
        left.insertBefore(testBtn, link);

        const button = document.createElement("button");
        button.type = "button";
        button.id = "fetch-models-btn";
        button.className = "btn btn-secondary btn-compact";
        button.textContent = t("fetchModels");
        left.insertBefore(button, link);

        const status = document.createElement("div");
        status.id = "fetch-models-status";
        status.className = "model-fetch-status";
        status.setAttribute("role", "status");
        if (footer.parentNode) {
            footer.parentNode.insertBefore(status, footer.nextSibling);
        } else {
            left.appendChild(status);
        }

        const style = document.createElement("style");
        style.textContent = `
            .model-list-actions {
                display: flex;
                align-items: center;
                gap: 8px;
                min-width: 0;
                flex-wrap: wrap;
            }
            .model-list-actions .btn-compact {
                margin-left: 0;
                padding: 6px 10px;
                font-size: 12px;
                white-space: nowrap;
            }
            .model-fetch-status {
                margin-top: 10px;
                padding: 8px 11px;
                border-radius: 6px;
                border: 1px solid #e2e8f0;
                background-color: #f8fafc;
                color: #475569;
                font-size: 12.5px;
                line-height: 1.5;
                white-space: pre-wrap;
                overflow-wrap: anywhere;
                word-break: break-word;
                max-height: 120px;
                overflow-y: auto;
                user-select: text;
                -moz-user-select: text;
                cursor: text;
            }
            .model-fetch-status:empty {
                display: none;
            }
            .model-fetch-status.error {
                background-color: #fdf2f2;
                border-color: #f5c6cb;
                color: #b42318;
            }
            .model-fetch-status.ok {
                background-color: #eefbf3;
                border-color: #c3e6cb;
                color: #166534;
                font-weight: 600;
            }
        `;
        document.head.appendChild(style);

        testBtn.addEventListener("click", async () => {
            const service = document.getElementById("service").value.trim();
            const model = document.getElementById("model").value.trim();
            const baseUrl = document.getElementById("apiUrl").value.trim();
            const apiKey = document.getElementById("apiKey").value.trim();

            testBtn.disabled = true;
            setStatusFeedback(status, t("testingConn"), "info");
            try {
                const outcome = await runAdvisoryConnectionProbe({
                    service,
                    model,
                    baseUrl,
                    apiKey,
                    goExtra:
                        service === "opencode-go"
                            ? window.readExtraFields()
                            : {},
                    goReasoning: document.getElementById("go-reasoning")?.value,
                    useProviderDefault:
                        document.getElementById("siliconflow-thinking")
                            ?.value === "provider",
                });
                setStatusFeedback(
                    status,
                    outcome.message,
                    outcome.kind === "error" ? "error" : "ok",
                    t("testAdvisoryHint"),
                );
            } catch (error) {
                const detail =
                    error?.message || String(error || "Network error");
                setStatusFeedback(
                    status,
                    t("testNetworkFailed", detail),
                    "error",
                    t("testAdvisoryHint"),
                );
            } finally {
                testBtn.disabled = false;
            }
        });

        button.addEventListener("click", async () => {
            const service = document.getElementById("service").value.trim();
            const baseUrl = document.getElementById("apiUrl").value.trim();
            const apiKey = document.getElementById("apiKey").value.trim();

            button.disabled = true;
            setStatusFeedback(status, t("fetching"), "info");
            try {
                const spec = modelRequestSpec(service, baseUrl, apiKey);
                const payload = await requestJson(spec.url, spec.headers);
                if (service === "opencode-go") {
                    for (const item of payload?.data || []) {
                        if (
                            item.api?.["chat-completions"]?.base_url === GO_URL
                        ) {
                            goModels.set(item.id, item);
                            goCapabilities.set(
                                item.id,
                                item.capabilities?.reasoning || {},
                            );
                        }
                    }
                    window.refreshExtraFieldSuggestions();
                    window.refreshGoReasoning(
                        document.getElementById("service").value,
                    );
                }
                let models = extractModelIds(
                    service === "opencode-go"
                        ? (payload?.data || []).filter(
                              (item) =>
                                  item.api?.["chat-completions"]?.base_url ===
                                  GO_URL,
                          )
                        : payload,
                );
                if (service === "deepseek") {
                    models = models.filter(
                        (model) => !DEPRECATED_DEEPSEEK_MODELS.has(model),
                    );
                }
                if (!models.length) throw new Error(t("noModels"));

                if (!mergedServices[service]) {
                    mergedServices[service] = {
                        name: service,
                        models: [],
                        urls: baseUrl ? [baseUrl] : [],
                        apiKeys: [],
                    };
                }
                const defaults = DEFAULT_SERVICES[service]?.models || [];
                const existing = mergedServices[service].models || [];
                mergedServices[service].models = [
                    ...new Set([...defaults, ...existing, ...models.sort()]),
                ];
                updateModelOptions(service);
                setStatusFeedback(status, t("fetched", models.length), "ok");
            } catch (error) {
                const message =
                    error?.message || String(error || "Unknown error");
                setStatusFeedback(
                    status,
                    t("failed", message),
                    "error",
                    t("unsupported"),
                );
            } finally {
                button.disabled = false;
            }
        });
    }

    function setExtraSelectValue(key, value) {
        const row = findExtraFieldRow(key);
        const select = row?.querySelector(".extra-value");
        if (select) select.value = value;
    }

    function migrateLegacyDeepSeekModel() {
        const service = document.getElementById("service").value;
        const modelInput = document.getElementById("model");
        if (
            service !== "deepseek" ||
            !DEPRECATED_DEEPSEEK_MODELS.has(modelInput.value)
        ) {
            return;
        }

        const legacyModel = modelInput.value;
        const explicitMode = Object.prototype.hasOwnProperty.call(
            currentData?.extraData || {},
            "deepseek_thinking_mode",
        );

        bindInputSelectValue("deepseek-v4-flash", "model");
        updateModelOptions("deepseek");

        // Match preferenceScript.ts: retire both aliases without inferring
        // thinking from the old model name. Preserve an explicit saved choice.
        if (!explicitMode) {
            setExtraSelectValue("deepseek_thinking_mode", "disabled");
            updateDeepSeekReasoningEffortState();
        }

        const status = document.getElementById("fetch-models-status");
        if (status) {
            status.textContent = t("legacyModel", legacyModel);
        }
    }

    if (typeof window !== "undefined") {
        window.goFields = goFields;
        window.goParameters = goParameters;
        window.refreshGoReasoning = refreshGoReasoning;
        window.__pdf2zhRunAdvisoryConnectionProbe = runAdvisoryConnectionProbe;
    }

    document.addEventListener("DOMContentLoaded", () => {
        installModelFetchControls();
        migrateLegacyDeepSeekModel();
        // Compatibility cleanup only: opening the editor must not reset a
        // saved mode just because this obsolete private marker is absent.
        removeExtraFieldRow("deepseek_thinking_explicit_opt_in");
    });
})();
