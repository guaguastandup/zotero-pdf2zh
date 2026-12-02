/**
 * 用户错误提示目录（与 server/utils/error_catalog.py 规则对齐的插件端兜底）。
 *
 * 优先使用 Server 响应里的 userMessage/hint；Server 未分类（如旧版本）时，
 * 在插件侧对原始错误文本做一次本地分类，避免把引擎的技术报错直接甩给用户。
 */

export type ClassifiedError = {
    errorCode: string;
    userMessage: string;
    hint: string;
};

function isEnglishUi(): boolean {
    const locale =
        typeof Zotero === "undefined" ? "" : String(Zotero.locale || "");
    return !locale.toLowerCase().startsWith("zh");
}

const COPY: Record<string, { zh: [string, string]; en: [string, string] }> = {
    PDF_UNREADABLE_TEXT: {
        zh: [
            "这份 PDF 的文字无法提取。",
            "请换一份可选中文字的 PDF，或先做 OCR 再翻译。",
        ],
        en: [
            "Text could not be extracted from this PDF.",
            "Use a PDF with selectable text, or run OCR before translating.",
        ],
    },
    BITSTRING_INCOMPATIBLE: {
        zh: [
            "翻译引擎无法加载 bitstring。",
            "在 Server 目录运行 python manage_packages.py doctor，检查引擎环境。",
        ],
        en: [
            "The translation engine could not load bitstring.",
            "Run python manage_packages.py doctor in the Server folder to check the engine environment.",
        ],
    },
    API_RATE_LIMIT: {
        zh: [
            "模型服务商限制了这次请求（HTTP 429）。",
            "先检查服务商额度。额度充足时，降低 QPS 或并发数后再试。",
        ],
        en: [
            "The model provider limited this request (HTTP 429).",
            "Check your provider quota first. If quota is available, lower the request rate or concurrency and try again.",
        ],
    },
    API_AUTH_FAILED: {
        zh: [
            "模型服务商拒绝了 API 认证。",
            "在「翻译服务配置」中核对当前服务商、API Key 和所选模型的权限。",
        ],
        en: [
            "The model provider rejected API authentication.",
            "In Translation Service Configuration, check the active provider, API key, and access to the selected model.",
        ],
    },
    LEGACY_TENCENT_SDK_INCOMPATIBLE: {
        zh: [
            "旧版 pdf2zh 的腾讯云翻译 SDK 不兼容。",
            "在 Server 目录运行 python manage_packages.py doctor，检查旧版引擎环境。",
        ],
        en: [
            "The Tencent Cloud translation SDK is incompatible with legacy pdf2zh.",
            "Run python manage_packages.py doctor in the Server folder to check the legacy engine environment.",
        ],
    },
};
type Rule = { code: string; test: (l: string) => boolean };

// 与 server 端 ERROR_RULES 对齐。起步原则: 只收录经真实报错验证过的
// 案例, 宁缺勿滥; 新规则先拿到真实错误文本再添加。
const RULES: Rule[] = [
    {
        code: "LEGACY_TENCENT_SDK_INCOMPATIBLE",
        test: (l) =>
            l.includes("cannot import name 'texttranslaterequest'") &&
            l.includes("tencentcloud"),
    },
    {
        code: "BITSTRING_INCOMPATIBLE",
        test: (l) =>
            (l.includes("cannot import name 'bitstream'") &&
                l.includes("bitstring")) ||
            l.includes("no module named 'bitstring'"),
    },
    {
        code: "API_RATE_LIMIT",
        test: (l) =>
            /\b(?:http|status(?:\s+code)?|error\s+code)\s*[:=]?\s*429\b/.test(
                l,
            ) ||
            l.includes("429 too many requests") ||
            l.includes("rate_limit_exceeded"),
    },
    {
        code: "API_AUTH_FAILED",
        test: (l) =>
            l.includes("invalid_api_key") ||
            l.includes("invalid api key") ||
            l.includes("incorrect api key provided") ||
            l.includes("401 unauthorized"),
    },
    {
        code: "PDF_UNREADABLE_TEXT",
        test: (l) =>
            /(too many cid chars|contains no graphs|no extractable text|scanned pdf|no text layer|without text layer)/.test(
                l,
            ),
    },
];

export function classifyErrorFromText(message: string): ClassifiedError {
    const raw = message.trim();
    const lower = raw.toLowerCase();
    const rule = RULES.find(({ test }) => test(lower));
    if (!rule) {
        return { errorCode: "UNKNOWN_ERROR", userMessage: raw, hint: "" };
    }
    const [userMessage, hint] = COPY[rule.code][isEnglishUi() ? "en" : "zh"];
    return { errorCode: rule.code, userMessage, hint };
}

export function presentableError(message: string, payload?: unknown): string {
    const data =
        payload && typeof payload === "object"
            ? (payload as Record<string, unknown>)
            : null;
    const raw = message.trim();
    const en = isEnglishUi();
    // A recognized Server code is authoritative. Reclassify only older
    // responses without a usable explanation.
    const code = String(data?.errorCode || "");
    const serverMessage =
        typeof data?.userMessage === "string" ? data.userMessage.trim() : "";
    const serverHint = typeof data?.hint === "string" ? data.hint.trim() : "";
    const knownCopy = Object.prototype.hasOwnProperty.call(COPY, code)
        ? COPY[code]
        : undefined;
    let [title, action] = knownCopy?.[en ? "en" : "zh"] ?? [
        serverMessage,
        serverHint,
    ];
    if (!title) {
        const classified = classifyErrorFromText(raw);
        if (classified.errorCode !== "UNKNOWN_ERROR") {
            title = classified.userMessage;
            action = classified.hint;
        }
    }
    if (!title) {
        return (
            raw ||
            (en
                ? "The task ended without an error message. Check the PDF2zh Server log."
                : "任务失败，Server 未提供原因。请查看 Server 日志。")
        );
    }
    const parts = [title];
    if (action && action !== title) parts.push(action);
    if (raw && raw !== title && raw !== action) {
        parts.push((en ? "Technical details: " : "原始错误：") + raw);
    }
    return parts.join("\n\n");
}
