/**
 * 用户错误提示目录（与 server/utils/error_catalog.py 规则对齐的插件端兜底）。
 *
 * 优先使用 Server 返回的 errorCode 查找本地译文。Server 未分类（如旧版本）时，
 * 在插件侧对原始错误文本做一次本地分类，避免把引擎的技术报错直接甩给用户。
 */

export type ClassifiedError = {
    errorCode: string;
    userMessage: string;
    hint: string;
};

type Translate = (key: string) => string;
type Rule = { code: string; test: (l: string) => boolean };

// 与 server 端 ERROR_RULES 严格对齐，只使用高置信度强组合特征，宁漏不误判。
const RULES: Rule[] = [
    {
        code: "NEXT_PYTHON_MISMATCH",
        test: (l) =>
            l.includes(
                "cannot locate the python interpreter beside pdf2zh_next",
            ),
    },
    {
        code: "PYMUPDF_IMPORT_FAILED",
        test: (l) =>
            l.includes("cannot import name 'document' from 'pymupdf'") ||
            l.includes("no module named 'pymupdf'"),
    },
    {
        code: "OPENAI_SDK_INCOMPLETE",
        test: (l) => l.includes("no module named 'openai.types."),
    },
    {
        code: "ASSET_PREPARATION_FAILED",
        test: (l) => /babeldoc assets 资源准备(?:未完成|超时)/.test(l),
    },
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
        code: "API_QUOTA_EXCEEDED",
        test: (l) =>
            /\b(?:http|status(?:\s+code)?|error\s+code)\s*[:=]?\s*402\b/.test(
                l,
            ) ||
            l.includes("402 payment required") ||
            l.includes("insufficient_quota") ||
            l.includes("insufficient_balance") ||
            l.includes("account_overdue") ||
            l.includes("accessdenied.arrearage") ||
            l.includes('"arrearage"') ||
            l.includes("'arrearage'") ||
            l.includes("账户余额不足") ||
            l.includes("账号已欠费") ||
            (l.includes("1113") && l.includes("余额")),
    },
    {
        code: "API_RATE_LIMIT",
        test: (l) =>
            /\b(?:http|status(?:\s+code)?|error\s+code)\s*[:=]?\s*429\b/.test(
                l,
            ) ||
            l.includes("rpm limit exceeded") ||
            l.includes("429 client error") ||
            l.includes("429 too many requests") ||
            l.includes("rate_limit_exceeded") ||
            l.includes("ratelimiterror"),
    },
    {
        code: "API_KEY_MISSING",
        test: (t) =>
            /\bKeyError:\s*['"](?:OPENAI|DEEPSEEK|SILICON|SILICONFLOW|GEMINI|ZHIPU|AZURE_OPENAI)_API_KEY['"]/i.test(
                t,
            ),
    },
    {
        code: "API_CONFIG_MISSING",
        test: (l) =>
            /(translateenginesettingerror|api key is required|auth key is required|host is required)/.test(
                l,
            ),
    },
    {
        code: "API_AUTH_FAILED",
        test: (l) =>
            l.includes("invalid_api_key") ||
            l.includes("invalid api key") ||
            l.includes("incorrect api key provided") ||
            l.includes("401 unauthorized") ||
            /\b(?:http|status(?:\s+code)?|error\s+code)\s*[:=]?\s*401\b/.test(
                l,
            ) ||
            (l.includes("authentication_error") &&
                (l.includes("api") ||
                    l.includes("key") ||
                    l.includes("token"))),
    },
    {
        code: "API_MODEL_NOT_FOUND",
        test: (l) =>
            l.includes("model_not_found") ||
            l.includes("modelnotfound") ||
            l.includes("model can not be found") ||
            l.includes("model not exist") ||
            l.includes("does not exist or you do not have access to it") ||
            l.includes("not supported for generatecontent") ||
            /\bthe model [`'"]?[a-z0-9._:/-]+[`'"]? does not exist\b/.test(l) ||
            /\bmodel [`'"]?[a-z0-9._:/-]+[`'"]? is not (?:found|supported|available)\b/.test(
                l,
            ),
    },
    {
        code: "API_ENDPOINT_INVALID",
        test: (l) =>
            ((l.includes("<!doctype html") || l.includes("<html")) &&
                /(404|405|json|openai|httpx|api)/.test(l)) ||
            (l.includes("405 method not allowed") &&
                /(http|openai|api|post)/.test(l)) ||
            (l.includes("unsupportedprotocol") &&
                (l.includes("http://") || l.includes("https://"))),
    },
    {
        code: "API_CONTENT_FILTERED",
        test: (l) =>
            /(contentfiltererror|content_filter|data_inspection_failed|包含不安全或敏感内容)/.test(
                l,
            ),
    },
    {
        code: "LOCAL_SERVICE_UNREACHABLE",
        test: (l) =>
            /(11434|ollama|9997|xinference)/.test(l) &&
            /(connection refused|connecterror|failed to establish a new connection|winerror 10061|actively refused)/.test(
                l,
            ),
    },
    {
        code: "NETWORK_CONNECTION_FAILED",
        test: (l) =>
            /(sslerror|sslcertverificationerror|certificate_verify_failed|proxyerror|connecttimeout|readtimeout|apiconnectionerror|apitimeouterror|connection reset by peer|remotedisconnected|servernotavailableerror)/.test(
                l,
            ),
    },
    {
        code: "PDF_ALREADY_TRANSLATED",
        test: (l) =>
            /(inputfilegeneratedbybabeldocerror|input file must be an original pdf|generated by babeldoc)/.test(
                l,
            ),
    },
    {
        code: "PDF_OPERATOR_INVALID",
        test: (l) =>
            /\b[a-z*]{1,3}\s+expected\s+\d+\s+operands?,\s*got\s+\d+\b/.test(l),
    },
    {
        code: "ENGINE_STOP_TIMEOUT",
        test: (l) => l.includes("translate process did not finish in time"),
    },
    {
        code: "FREE_POOL_UNAVAILABLE",
        test: (l) => l.includes("hybridfreeunavailable"),
    },
    {
        code: "FREE_INVALID_RESPONSE",
        test: (l) =>
            l.includes("bingedgeinvalidresponse") ||
            l.includes("googleinvalidresponse"),
    },
    {
        code: "PDF_RESOURCE_LIMIT",
        test: (l) => l.includes("parserresourcelimiterror"),
    },
    {
        code: "PDF_ENCRYPTED_OR_CORRUPTED",
        test: (l) =>
            /(filenotdecryptederror|file has not been decrypted|pdfreaderror|emptyfileerror|filedataerror|cannot open broken document|eof marker not found|unsupportedoperatorerror|tokenizererror|pdftypeerror|pdfexception)/.test(
                l,
            ),
    },
    {
        code: "PDF_NO_PARAGRAPHS",
        test: (l) =>
            /(?:contains|contents) no paragraphs?|no paragraphs (?:found|detected)/.test(
                l,
            ),
    },
    {
        code: "PDF_UNREADABLE_TEXT",
        test: (l) =>
            /(scannedpdferror|extracttexterror|too many cid chars|contains no graphs|no extractable text|scanned pdf|no text layer|without text layer)/.test(
                l,
            ),
    },
    {
        code: "DISK_OR_FILE_LOCKED",
        test: (l) =>
            /(no space left on device|enospc|winerror 32|另一个程序正在使用此文件|being used by another process)/.test(
                l,
            ),
    },
    {
        code: "ENGINE_ACCESS_VIOLATION",
        test: (l) =>
            /(?:\[zotero:worker-exit\]|subprocess\s+crashed\s+with\s+exit\s+code|\(exit\s+code:)\s*(?:3221225477|-1073741819|0xc0000005)\b/.test(
                l,
            ),
    },
    {
        code: "ENGINE_SUBPROCESS_CRASHED",
        test: (l) => /(subprocesscrasherror|ipcerror)/.test(l),
    },
    {
        code: "ENGINE_EXIT_WITHOUT_OUTPUT",
        test: (l) => l === "engine_exit_without_output",
    },
    {
        code: "OUTPUT_INCOMPLETE",
        test: (l) =>
            l.startsWith("翻译结果不完整。") || l === "output_incomplete",
    },
];

function localizedError(code: string, text: Translate): ClassifiedError {
    return {
        errorCode: code,
        userMessage: text("engine-" + code + "-title"),
        hint: text("engine-" + code + "-hint"),
    };
}

export function classifyErrorFromText(
    message: string,
    text: Translate,
): ClassifiedError {
    const raw = message.trim();
    // Old Servers put the PDF title in the first line. It may look like
    // an API error. Only classify the actual engine section when present.
    const missing = raw.startsWith("翻译结果不完整。");
    const lower = (
        missing ? raw.split("[引擎错误]")[1] || "" : raw
    ).toLowerCase();
    const rule = RULES.find(({ test }) => test(lower));
    return rule
        ? localizedError(rule.code, text)
        : missing
          ? localizedError("OUTPUT_INCOMPLETE", text)
          : { errorCode: "UNKNOWN_ERROR", userMessage: raw, hint: "" };
}

/** Use known Server codes first, then recognize older engine errors.
 * Keep untranslated technical details available via the Copy button. */
export function presentableError(
    message: string,
    payload: unknown,
    text: Translate,
): string {
    const data =
        payload && typeof payload === "object"
            ? (payload as Record<string, unknown>)
            : {};
    const raw = message.trim();
    let code = String(data.errorCode || "");
    const serverMessage =
        typeof data.userMessage === "string" ? data.userMessage.trim() : "";
    const serverHint = typeof data.hint === "string" ? data.hint.trim() : "";
    const fingerprint =
        typeof data.errorFingerprint === "string"
            ? data.errorFingerprint.trim()
            : "";
    const chinese =
        typeof Zotero !== "undefined" && /^zh/i.test(Zotero.locale || "");
    const needsTranslation =
        !chinese && /[\u4e00-\u9fff]/.test(serverMessage + serverHint);
    // 4.3.0 wrapped import errors in a generic asset failure.
    if (code === "ASSET_PREPARATION_FAILED") {
        const cause = classifyErrorFromText(raw, text).errorCode;
        if (
            cause === "PYMUPDF_IMPORT_FAILED" ||
            cause === "OPENAI_SDK_INCOMPLETE"
        ) {
            code = cause;
        }
    }
    if (code === "ENGINE_SUBPROCESS_CRASHED" || code === "OUTPUT_INCOMPLETE") {
        if (
            data.workerExitCode === 3221225477 ||
            data.workerExitCode === -1073741819 ||
            classifyErrorFromText(raw, text).errorCode ===
                "ENGINE_ACCESS_VIOLATION"
        )
            code = "ENGINE_ACCESS_VIOLATION";
    }
    const known =
        RULES.some((rule) => rule.code === code) ||
        [
            "NEXT_ENGINE_MISSING",
            "NEXT_PROBE_FAILED",
            "API_MODEL_REQUIRED",
            "DEEPSEEK_THINKING_UNSUPPORTED",
            "FREE_RATE_LIMIT",
            "FREE_FORBIDDEN",
            "API_GO_FORBIDDEN",
            "ASSET_NETWORK_FAILED",
            "ASSET_TIMEOUT",
            "LAYOUT_TIMEOUT",
            "LAYOUT_ORT_CRASH",
            "LAYOUT_IMPORT",
            "LAYOUT_TEMP",
            "LAYOUT_MODEL",
            "ASSET_DISK_FULL",
            "ASSET_PERMISSION_DENIED",
            "HYMT_RUNTIME",
            "HYMT_DEPENDENCY",
            "HYMT_DOWNLOAD",
            "HYMT_VERIFY",
            "HYMT_STORAGE",
            "HYMT_MEMORY",
            "HYMT_START",
            "HYMT_INFERENCE",
            "HYMT_LANGUAGE",
        ].includes(code);
    const classified = known
        ? localizedError(code, text)
        : serverMessage && !needsTranslation
          ? { userMessage: serverMessage, hint: serverHint, errorCode: code }
          : classifyErrorFromText(raw, text);
    const detail = text("engine-detail") + (chinese ? "" : " ");
    if (
        classified.errorCode !== "UNKNOWN_ERROR" ||
        (serverMessage && !needsTranslation)
    ) {
        const label =
            typeof data.serviceLabel === "string" &&
            /^(SiliconFlow ?Free|Bing(?: \(Edge\))?|Google|DeepSeek|OpenAI|SiliconFlow|Hybrid Free|Bilibili Index-Translate|OpenCode Go|(?:AliyunDashScope|Qwen-MT)(?: \(qwen[0-9.-][a-z0-9.-]{0,58}\))?)$/.test(
                data.serviceLabel,
            )
                ? data.serviceLabel
                : "";
        const parts = [
            label && known
                ? label + " · " + classified.userMessage
                : classified.userMessage,
        ];
        if (classified.errorCode === "HYMT_MEMORY") {
            const sample = data.memoryMiB as
                | { ram?: number; commit?: number }
                | undefined;
            const { ram, commit } = sample ?? {};
            if (
                typeof ram === "number" &&
                Number.isSafeInteger(ram) &&
                ram >= 0
            ) {
                parts[0] += "\n" + text("hymt-free-ram") + ` ${ram} MiB`;
                if (
                    typeof commit === "number" &&
                    Number.isSafeInteger(commit) &&
                    commit >= 0
                )
                    parts[0] +=
                        " · " + text("hymt-free-commit") + ` ${commit} MiB`;
            }
        }
        if (
            classified.errorCode === "FREE_POOL_UNAVAILABLE" &&
            typeof data.hybridReason === "string" &&
            /^Bilibili=(?:HTTP-\d{3}|timeout|network|invalid) Bing=(?:HTTP-\d{3}|timeout|network|invalid)$/.test(
                data.hybridReason,
            )
        ) {
            parts[0] += "\n" + data.hybridReason;
        }
        if (["LAYOUT_ORT_CRASH", "ENGINE_ACCESS_VIOLATION"].includes(code)) {
            const win = data.windowsRuntime as
                | {
                      arch?: string;
                      module?: string;
                      version?: string;
                      location?: string;
                  }
                | undefined;
            if (
                win &&
                typeof win.module === "string" &&
                /^[a-z0-9_.-]{1,96}\.(dll|pyd|exe)$/i.test(win.module)
            ) {
                const version =
                    typeof win.version === "string" &&
                    /^\d{1,5}(\.\d{1,5}){3}$/.test(win.version)
                        ? win.version
                        : "";
                parts.push([win.module, version].filter(Boolean).join(" · "));
                if (
                    win.module.toLowerCase() === "msvcp140.dll" &&
                    win.location === "system" &&
                    win.arch &&
                    ["x64", "x86", "arm64"].includes(win.arch)
                ) {
                    parts.push(`https://aka.ms/vc14/vc_redist.${win.arch}.exe`);
                }
            }
        }
        const missing = (data.outputCheck as { missing?: unknown })?.missing;
        if (
            Array.isArray(missing) &&
            ["ENGINE_EXIT_WITHOUT_OUTPUT", "OUTPUT_INCOMPLETE"].includes(
                classified.errorCode,
            )
        ) {
            if (missing.length === 1 && typeof missing[0] === "string") {
                const product = missing[0].match(/[.-](mono|dual)\.pdf$/i)?.[1];
                if (product)
                    parts[0] = text("engine-output-" + product.toLowerCase());
            }
        }
        if (classified.hint && classified.hint !== classified.userMessage)
            parts.push(classified.hint);
        if (raw && !parts.includes(raw)) parts.push(detail + raw);
        return parts.join("\n\n");
    }
    const diagnostic = [
        ...new Set([serverMessage, serverHint, raw].filter(Boolean)),
    ].join("\n");
    const processFailure =
        data.errorType === "CalledProcessError" ||
        /CalledProcessError|returned non-zero exit status|^Engine exit code -?\d+$/i.test(
            raw,
        );
    const needsSummary =
        processFailure ||
        !diagnostic ||
        (!chinese && /[\u4e00-\u9fff]/.test(diagnostic));
    const parts = needsSummary
        ? [text(processFailure ? "engine-exit" : "engine-unknown")]
        : [];
    if (diagnostic) parts.push((needsSummary ? detail : "") + diagnostic);
    if (fingerprint)
        parts.push(text("engine-fingerprint") + " #" + fingerprint);
    return parts.join("\n\n");
}

export function errorDialogSummary(message: string, text: Translate): string {
    const boundary = message.indexOf("\n\n" + text("engine-detail"));
    return boundary < 0 ? message : message.slice(0, boundary).trimEnd();
}
