/* eslint-disable no-restricted-globals */
/* global Zotero, DEFAULT_SERVICES, bindInputSelectValue, currentData, document, fetch, findExtraFieldRow, mergedServices, navigator, removeExtraFieldRow, updateDeepSeekReasoningEffortState, updateModelOptions, window */

(() => {
    "use strict";

    const DEPRECATED_DEEPSEEK_MODELS = new Set([
        "deepseek-chat",
        "deepseek-reasoner",
    ]);

    const DEFAULT_CHAT_URLS = {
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

    const TEXT = {
        zh: {
            fetchModels: "获取模型列表",
            fetching: "正在获取模型列表…",
            fetched: (count) => `已获取 ${count} 个模型；默认模型仍保留`,
            noModels: "接口返回成功，但没有识别到模型列表",
            baseUrlRequired: "请先填写 Base URL",
            apiKeyRequired: "该服务需要填写 API Key",
            modelRequired: "请先选择或填写模型名称",
            failed: (message) => `获取失败：${message}`,
            testConn: "测试连接",
            testingConn: "正在测试连接…",
            testOk: (ms) => `✓ 连接正常 (${ms} ms)`,
            testOkTrailingWarning: (ms) =>
                `✓ 连接正常 (${ms} ms)；建议把 Base URL 末尾的 /chat/completions 去掉`,
            testSkipped: "该服务无需在线探针，可直接保存后通过翻译验证",
            testAuthFailed:
                "认证失败 (401)：请核对 API Key 是否有效、是否对应当前服务商",
            testQuotaFailed:
                "余额或额度不足 (402)：请检查服务商控制台余额/免费额度",
            testRateLimit:
                "请求受限 (429)：请检查额度，或在设置中调低 QPS 后重试",
            testModelNotFound: (m) =>
                `模型不存在或无权限：请核对模型名 "${m}" 拼写`,
            testOllamaMissingModel: (m) =>
                `Ollama 已连接，但本地未拉取 "${m}"（请执行 ollama pull ${m}）`,
            testOllamaOffline:
                "无法连接本地 Ollama：请确认 Ollama 已启动且端口一致",
            testHtmlEndpoint:
                "Base URL 返回了网页而非 API：请检查地址（通常以 /v1 结尾）",
            testInvalidUrl: "Base URL 必须以 http:// 或 https:// 开头",
            testNetworkFailed: (detail) =>
                `连接失败：${detail}（若开启了代理/VPN 请检查规则，仍可直接保存）`,
            testAdvisoryHint:
                "测试结果仅供参考，不会阻止保存配置；部分中转站不支持探针时可直接保存使用",
            legacyChat:
                "旧 deepseek-chat 已迁移为 deepseek-v4-flash；未设置思考模式时默认关闭，已有设置保持不变",
            legacyReasoner:
                "旧 deepseek-reasoner 已迁移为 deepseek-v4-flash；未设置思考模式时默认关闭，已有设置保持不变",
            unsupported:
                "当前服务可能没有兼容的模型列表接口；默认模型选项不会受影响",
            disabled: "关闭",
            enabled: "开启",
            high: "高",
            max: "最大",
        },
        en: {
            fetchModels: "Fetch Model List",
            fetching: "Fetching model list…",
            fetched: (count) =>
                `Fetched ${count} models; built-in defaults are still available`,
            noModels: "The request succeeded, but no model list was recognized",
            baseUrlRequired: "Enter a Base URL first",
            apiKeyRequired: "An API Key is required for this service",
            modelRequired: "Select or enter a model name first",
            failed: (message) => `Fetch failed: ${message}`,
            testConn: "Test Connection",
            testingConn: "Testing connection…",
            testOk: (ms) => `✓ Connected (${ms} ms)`,
            testOkTrailingWarning: (ms) =>
                `✓ Connected (${ms} ms); consider trimming /chat/completions from Base URL`,
            testSkipped:
                "Online probe is not required for this service; save and verify via translation",
            testAuthFailed:
                "Authentication failed (401): check your API Key and provider",
            testQuotaFailed:
                "Insufficient balance/quota (402): check billing in provider console",
            testRateLimit:
                "Rate limited (429): check quota or lower QPS in settings",
            testModelNotFound: (m) =>
                `Model not found or unauthorized: check spelling of "${m}"`,
            testOllamaMissingModel: (m) =>
                `Ollama is running, but "${m}" is not pulled locally (run ollama pull ${m})`,
            testOllamaOffline:
                "Could not connect to local Ollama: make sure Ollama is running",
            testHtmlEndpoint:
                "Base URL returned an HTML webpage instead of JSON API (usually ends with /v1)",
            testInvalidUrl: "Base URL must start with http:// or https://",
            testNetworkFailed: (detail) =>
                `Test failed: ${detail} (advisory only; you can still save)`,
            testAdvisoryHint:
                "Connection test is advisory only and never blocks saving",
            legacyChat:
                "Legacy deepseek-chat migrated to deepseek-v4-flash; thinking defaults to disabled, preserving any saved choice",
            legacyReasoner:
                "Legacy deepseek-reasoner migrated to deepseek-v4-flash; thinking defaults to disabled, preserving any saved choice",
            unsupported:
                "This provider may not expose a compatible model-list endpoint; built-in defaults are unchanged",
            disabled: "Disabled",
            enabled: "Enabled",
            high: "High",
            max: "Max",
        },
    };

    function languageKey() {
        const lang = String(
            document.documentElement.lang ||
                (typeof navigator !== "undefined" && navigator.language) ||
                "en",
        ).toLowerCase();
        return lang.startsWith("zh") ? "zh" : "en";
    }

    function text(key, ...args) {
        const value = TEXT[languageKey()][key] ?? TEXT.en[key] ?? key;
        return typeof value === "function" ? value(...args) : value;
    }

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
            if (!apiKey) throw new Error(text("apiKeyRequired"));
            return {
                url: "https://api.deepseek.com/models",
                headers: { Authorization: `Bearer ${apiKey}` },
            };
        }

        if (service === "openai") {
            if (!apiKey) throw new Error(text("apiKeyRequired"));
            return {
                url: `${base || "https://api.openai.com/v1"}/models`,
                headers: { Authorization: `Bearer ${apiKey}` },
            };
        }

        if (service === "gemini") {
            if (!apiKey) throw new Error(text("apiKeyRequired"));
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

        if (!base) throw new Error(text("baseUrlRequired"));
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

    async function requestJson(url, headers) {
        const res = await requestRaw("GET", url, headers);
        if (res.status < 200 || res.status >= 300) {
            throw new Error(`HTTP ${res.status}`);
        }
        if (res.json !== null) return res.json;
        return JSON.parse(res.rawText || "{}");
    }

    function diagnoseProbeFailure(status, rawText, model, service) {
        const lower = `${status} ${rawText || ""}`.toLowerCase();
        if (
            status === 402 ||
            lower.includes("insufficient_quota") ||
            lower.includes("insufficient_balance") ||
            lower.includes("account_overdue") ||
            lower.includes("arrearage") ||
            lower.includes("余额不足") ||
            lower.includes("欠费")
        ) {
            return text("testQuotaFailed");
        }
        if (
            status === 401 ||
            lower.includes("invalid_api_key") ||
            lower.includes("invalid api key") ||
            lower.includes("incorrect api key") ||
            lower.includes("authentication_error")
        ) {
            return text("testAuthFailed");
        }
        if (status === 429 || lower.includes("rate_limit_exceeded")) {
            return text("testRateLimit");
        }
        if (
            lower.includes("model_not_found") ||
            lower.includes("model not exist") ||
            lower.includes("does not exist or you do not have access") ||
            lower.includes("not supported for generatecontent") ||
            (status === 404 && service === "gemini" && Boolean(model))
        ) {
            return text("testModelNotFound", model || service);
        }
        if (lower.includes("<!doctype html") || lower.includes("<html")) {
            return text("testHtmlEndpoint");
        }
        const compact = String(rawText || "")
            .replace(/\s+/g, " ")
            .trim()
            .slice(0, 90);
        return text(
            "testNetworkFailed",
            status
                ? `HTTP ${status}${compact ? " " + compact : ""}`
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
            throw new Error(text("baseUrlRequired"));
        }
        if (
            SKIPPED_PROBE_SERVICES.has(cleanService) ||
            SKIPPED_PROBE_SERVICES.has(lowerService)
        ) {
            return { kind: "skipped", message: text("testSkipped") };
        }

        const started = Date.now();

        if (lowerService === "ollama") {
            let base = normalizeBaseUrl(baseUrl || "http://localhost:11434");
            if (base.endsWith("/v1")) base = base.slice(0, -3);
            let res;
            try {
                res = await requestRaw("GET", `${base}/api/tags`);
            } catch {
                return { kind: "error", message: text("testOllamaOffline") };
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
                        message: text("testOllamaMissingModel", model),
                    };
                }
            }
            return {
                kind: "ok",
                message: text("testOk", Math.max(1, Date.now() - started)),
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
                    message: text("testOk", Math.max(1, Date.now() - started)),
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
            if (!apiKey)
                return { kind: "error", message: text("apiKeyRequired") };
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
                    message: text("testOk", Math.max(1, Date.now() - started)),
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
            if (!apiKey)
                return { kind: "error", message: text("apiKeyRequired") };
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
                    message: text("testOk", Math.max(1, Date.now() - started)),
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
            return { kind: "error", message: text("baseUrlRequired") };
        }
        if (!/^https?:\/\//i.test(base)) {
            return { kind: "error", message: text("testInvalidUrl") };
        }
        if (!apiKey) {
            return { kind: "error", message: text("apiKeyRequired") };
        }
        const targetModel =
            model || DEFAULT_SERVICES[cleanService]?.models?.[0] || "";
        if (!targetModel) {
            return { kind: "error", message: text("modelRequired") };
        }

        const hasTrailingCompletions = /\/chat\/completions$/i.test(base);
        const endpoint = hasTrailingCompletions
            ? base
            : `${base}/chat/completions`;
        const payload = {
            model: targetModel,
            messages: [{ role: "user", content: "Hi" }],
            max_tokens: 1,
        };
        if (
            lowerService === "deepseek" &&
            (targetModel === "deepseek-flash" ||
                targetModel.startsWith("deepseek-v4-"))
        ) {
            payload.thinking = { type: "disabled" };
        }

        const headers = { Authorization: `Bearer ${apiKey}` };
        let res = await requestRaw("POST", endpoint, headers, payload);
        const error = res.json?.error ?? res.json;
        const errorMessage = error?.message ?? res.rawText;
        if (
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
                    ? text("testOkTrailingWarning", elapsed)
                    : text("testOk", elapsed),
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
        statusEl.title = tooltip || message;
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
        testBtn.textContent = text("testConn");
        testBtn.title = text("testAdvisoryHint");
        left.insertBefore(testBtn, link);

        const button = document.createElement("button");
        button.type = "button";
        button.id = "fetch-models-btn";
        button.className = "btn btn-secondary btn-compact";
        button.textContent = text("fetchModels");
        left.insertBefore(button, link);

        const status = document.createElement("span");
        status.id = "fetch-models-status";
        status.className = "model-fetch-status";
        left.appendChild(status);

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
                max-width: 340px;
                overflow: hidden;
                text-overflow: ellipsis;
                white-space: nowrap;
                color: #666;
                font-size: 12px;
            }
            .model-fetch-status.error {
                color: #c0392b;
            }
            .model-fetch-status.ok {
                color: #1e8449;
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
            setStatusFeedback(status, text("testingConn"), "info");
            try {
                const outcome = await runAdvisoryConnectionProbe({
                    service,
                    model,
                    baseUrl,
                    apiKey,
                });
                setStatusFeedback(
                    status,
                    outcome.message,
                    outcome.kind === "error" ? "error" : "ok",
                    text("testAdvisoryHint"),
                );
            } catch (error) {
                const detail =
                    error?.message || String(error || "Network error");
                setStatusFeedback(
                    status,
                    text("testNetworkFailed", detail),
                    "error",
                    text("testAdvisoryHint"),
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
            setStatusFeedback(status, text("fetching"), "info");
            try {
                const spec = modelRequestSpec(service, baseUrl, apiKey);
                const payload = await requestJson(spec.url, spec.headers);
                let models = extractModelIds(payload);
                if (service === "deepseek") {
                    models = models.filter(
                        (model) => !DEPRECATED_DEEPSEEK_MODELS.has(model),
                    );
                }
                if (!models.length) throw new Error(text("noModels"));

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
                setStatusFeedback(status, text("fetched", models.length), "ok");
            } catch (error) {
                const message =
                    error?.message || String(error || "Unknown error");
                setStatusFeedback(
                    status,
                    text("failed", message),
                    "error",
                    text("unsupported"),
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

    function localizeDeepSeekSelectLabels() {
        const labels = {
            disabled: text("disabled"),
            enabled: text("enabled"),
            high: text("high"),
            max: text("max"),
        };
        for (const key of [
            "deepseek_thinking_mode",
            "deepseek_reasoning_effort",
        ]) {
            const select =
                findExtraFieldRow(key)?.querySelector(".extra-value");
            if (!select || select.tagName.toLowerCase() !== "select") continue;
            for (const option of select.options) {
                if (labels[option.value])
                    option.textContent = labels[option.value];
            }
        }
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
            status.textContent =
                legacyModel === "deepseek-reasoner"
                    ? text("legacyReasoner")
                    : text("legacyChat");
        }
    }

    if (typeof window !== "undefined") {
        window.__pdf2zhRunAdvisoryConnectionProbe = runAdvisoryConnectionProbe;
    }

    document.addEventListener("DOMContentLoaded", () => {
        installModelFetchControls();
        migrateLegacyDeepSeekModel();
        localizeDeepSeekSelectLabels();
        // Compatibility cleanup only: opening the editor must not reset a
        // saved mode just because this obsolete private marker is absent.
        removeExtraFieldRow("deepseek_thinking_explicit_opt_in");
    });
})();
