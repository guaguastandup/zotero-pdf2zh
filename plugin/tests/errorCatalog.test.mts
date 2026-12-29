import assert from "node:assert/strict";
import test from "node:test";

// 测试通过 Zotero.locale 选择 Fluent 词条；测试环境注入 zh-CN。
(globalThis as Record<string, unknown>).Zotero = { locale: "zh-CN" };

import * as catalog from "../src/modules/errorCatalog.ts";
import { messages, locales } from "./pluginMessages.mts";
const bundles = new Map(locales.map((locale) => [locale, messages(locale)]));
function text(key: string) {
    const value = bundles.get((globalThis as any).Zotero.locale)?.get(key);
    assert.ok(value, key);
    return value;
}
const classifyErrorFromText = (message: string) =>
    catalog.classifyErrorFromText(message, text);
const presentableError = (message: string, data?: unknown) =>
    catalog.presentableError(message, data, text);
const errorDialogSummary = (message: string) =>
    catalog.errorDialogSummary(message, text);

test("scanned PDF errors classify with actionable hint", () => {
    for (const text of [
        "ERROR:babeldoc:This document contains no graphs",
        "scanned pdf detected",
    ]) {
        const r = classifyErrorFromText(text);
        assert.equal(r.errorCode, "PDF_UNREADABLE_TEXT");
        assert.ok(r.userMessage.includes("无法提取"));
        assert.ok(r.hint.includes("OCR"));
    }
});

test("CID chars error classifies (#363-style real log)", () => {
    const r = classifyErrorFromText(
        "Babeldoc translation error: The document contains too many CID chars.",
    );
    assert.equal(r.errorCode, "PDF_UNREADABLE_TEXT");
});

test("known API authentication and unknown balances are distinct", () => {
    // 只有明确的服务端鉴权错误才给出针对性的解读。
    assert.equal(
        classifyErrorFromText("Error code 401 - Incorrect API key provided")
            .errorCode,
        "API_AUTH_FAILED",
    );
    assert.equal(
        classifyErrorFromText("Balance is insufficient for the request")
            .errorCode,
        "UNKNOWN_ERROR",
    );
});

test("already-friendly server message passes through unchanged", () => {
    const friendly =
        "检测到扫描版 PDF：页面是图片，没有可提取的文字层，无法翻译。";
    // Server 新版已分类的中文消息本身不含英文关键词, 不应被二次加工。
    const r = classifyErrorFromText(friendly);
    assert.equal(r.userMessage, friendly);
});

test("presentableError prefers server userMessage/hint", () => {
    const out = presentableError("raw engine error", {
        userMessage: "扫描版 PDF。",
        hint: "请先 OCR。",
    });
    assert.equal(
        out,
        "扫描版 PDF。\n\n请先 OCR。\n\n原始错误：raw engine error",
    );
});

test("presentableError falls back to local classification", () => {
    const out = presentableError("The document contains no graphs");
    assert.ok(out.includes("无法提取"));
    assert.ok(out.includes("OCR"));
});

test("unknown errors keep original text", () => {
    assert.equal(
        presentableError("some brand new failure"),
        "some brand new failure",
    );
});

test("known BitStream and provider errors get specific codes", () => {
    const bitstring =
        "ImportError: cannot import name 'BitStream' from 'bitstring'";
    const limited = "Error: status code 429 - Too Many Requests";
    const unauthorized = "AuthenticationError: invalid_api_key";
    const unknown = "Unrelated failed operation";

    function codeOf(value: string) {
        return classifyErrorFromText(value).errorCode;
    }

    assert.equal(codeOf(bitstring), "BITSTRING_INCOMPATIBLE");
    assert.equal(codeOf(limited), "API_RATE_LIMIT");
    assert.equal(codeOf(unauthorized), "API_AUTH_FAILED");
    assert.equal(codeOf(unknown), "UNKNOWN_ERROR");
});

test("legacy Tencent SDK import failure is explained without guessing", () => {
    const log =
        "ImportError: cannot import name 'TextTranslateRequest' from 'tencentcloud.tmt.v20180321.models'";
    assert.equal(
        classifyErrorFromText(log).errorCode,
        "LEGACY_TENCENT_SDK_INCOMPATIBLE",
    );
    assert.equal(
        classifyErrorFromText("ImportError: some unrelated module").errorCode,
        "UNKNOWN_ERROR",
    );
});

test("known Server errors render once in the Zotero language and keep the raw detail", () => {
    const globals = globalThis as Record<string, unknown>;
    const original = globals.Zotero;
    globals.Zotero = { locale: "en-US" };
    try {
        const raw = "AuthenticationError: invalid_api_key";
        const out = presentableError(raw, {
            errorCode: "API_AUTH_FAILED",
            userMessage: "模型服务商拒绝了 API 认证。",
            hint: "在翻译服务配置中检查密钥。",
        });
        assert.equal(out.split("\n\n").length, 3);
        assert.match(out, /^The model provider rejected API authentication/);
        assert.match(
            out,
            /Technical details: AuthenticationError: invalid_api_key$/,
        );
        assert.doesNotMatch(out, /模型服务商/);
    } finally {
        globals.Zotero = original;
    }
});

test("expanded compound rules match real SDK exceptions without loose-keyword false positives", () => {
    const codeOf = (value: string) => classifyErrorFromText(value).errorCode;

    // 1. OpenAI 429 + insufficient_quota must classify as quota exceeded, not transient rate limit
    assert.equal(
        codeOf(
            "RateLimitError: Error code: 429 - {'error': {'code': 'insufficient_quota', 'message': 'You exceeded your current quota'}}",
        ),
        "API_QUOTA_EXCEEDED",
    );
    assert.equal(
        codeOf("HTTP status code: 402 Payment Required"),
        "API_QUOTA_EXCEEDED",
    );
    assert.equal(
        codeOf('{"code":"AccessDenied.Arrearage","message":"Account overdue"}'),
        "API_QUOTA_EXCEEDED",
    );

    // 2. Model not found matches explicit model errors, NEVER local file missing errors
    assert.equal(
        codeOf(
            "NotFoundError: Error code: 404 - {'error': {'code': 'model_not_found', 'message': 'The model `deepseek-v9` does not exist'}}",
        ),
        "API_MODEL_NOT_FOUND",
    );
    assert.equal(
        codeOf(
            "FileNotFoundError: [Errno 2] File /tmp/paper.pdf does not exist",
        ),
        "UNKNOWN_ERROR",
    );
    assert.equal(
        codeOf("404 page not found on local static asset"),
        "UNKNOWN_ERROR",
    );

    // 3. Invalid endpoint (HTML webpage returned instead of JSON API)
    assert.equal(
        codeOf(
            "JSONDecodeError: Expecting value: <!DOCTYPE html><html>openai proxy 404</html>",
        ),
        "API_ENDPOINT_INVALID",
    );

    // 4. Content filter, local Ollama offline, SSL/Proxy network failure
    assert.equal(
        codeOf(
            "BabelDOCException.ContentFilterError: content_filter triggered",
        ),
        "API_CONTENT_FILTERED",
    );
    assert.equal(
        codeOf("ConnectError: [Errno 61] Connection refused (ollama 11434)"),
        "LOCAL_SERVICE_UNREACHABLE",
    );
    assert.equal(
        codeOf(
            "ssl.SSLCertVerificationError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed",
        ),
        "NETWORK_CONNECTION_FAILED",
    );

    // 5. PDF-specific & disk/file lock exceptions
    assert.equal(
        codeOf("InputFileGeneratedByBabelDOCError: generated by BabelDOC"),
        "PDF_ALREADY_TRANSLATED",
    );
    assert.equal(
        codeOf(
            "pypdf.errors.FileNotDecryptedError: File has not been decrypted",
        ),
        "PDF_ENCRYPTED_OR_CORRUPTED",
    );
    assert.equal(
        codeOf(
            "PermissionError: [WinError 32] 另一个程序正在使用此文件，进程无法访问。",
        ),
        "DISK_OR_FILE_LOCKED",
    );
});

test("unknown error attaches server errorFingerprint for closed-loop diagnostics", () => {
    const out = presentableError("SomeNovelEngineError: unexpected token", {
        errorFingerprint: "a1b2c3d4",
    });
    assert.ok(out.includes("#a1b2c3d4"));
    assert.ok(out.includes("SomeNovelEngineError: unexpected token"));
});

test("missing provider key gives configuration guidance and concise dialog", () => {
    const raw = "KeyError: 'OPENAI_API_KEY'";
    const full = presentableError(raw);
    const summary = errorDialogSummary(full);
    assert.equal(classifyErrorFromText(raw).errorCode, "API_KEY_MISSING");
    assert.ok(summary.includes("未收到"));
    assert.ok(summary.includes("激活"));
    assert.ok(!summary.includes("KeyError"));
    assert.ok(full.includes(raw));
    assert.equal(
        classifyErrorFromText("KeyError: 'title'").errorCode,
        "UNKNOWN_ERROR",
    );
    assert.equal(
        classifyErrorFromText("OPENAI_API_KEY is configured").errorCode,
        "UNKNOWN_ERROR",
    );
});

test("unknown process exit does not pretend to know the cause", () => {
    const raw =
        "subprocess.CalledProcessError: Command ['pdf2zh.exe'] returned non-zero exit status 1.";
    const full = presentableError(raw, { errorFingerprint: "1234abcd" });
    const summary = errorDialogSummary(full);
    assert.ok(summary.includes("不足以确定原因"));
    assert.ok(summary.includes("本次任务的终端输出"));
    assert.ok(!summary.includes("pdf2zh.exe"));
    assert.ok(full.includes(raw));
    assert.ok(full.includes("1234abcd"));
});

test("an exit code without a command line still gets a localized summary", () => {
    const full = presentableError("Engine exit code 7", {
        errorType: "CalledProcessError",
    });
    assert.ok(errorDialogSummary(full).includes("不足以确定原因"));
    assert.ok(full.includes("Engine exit code 7"));
});

test("asset preparation failures are distinct from running download retries", () => {
    const raw =
        "httpx.ConnectTimeout: timed out\nBabelDOC assets 资源准备未完成，请检查本次任务日志后重试。";
    assert.equal(
        classifyErrorFromText(raw).errorCode,
        "ASSET_PREPARATION_FAILED",
    );
    assert.equal(
        classifyErrorFromText(
            "BabelDOC assets 资源准备超时，请检查网络后重试。",
        ).errorCode,
        "ASSET_PREPARATION_FAILED",
    );
    for (const progress of [
        "WARNING:babeldoc.assets.assets:Download file failed, retrying in 1.0 seconds... (Attempt 1/3)",
        "BabelDOC assets 资源准备已完成。",
        "BabelDOC assets download in progress",
    ]) {
        assert.equal(
            classifyErrorFromText(progress).errorCode,
            "UNKNOWN_ERROR",
        );
    }
    const globals = globalThis as Record<string, unknown>;
    const original = globals.Zotero;
    globals.Zotero = { locale: "en-US" };
    try {
        const message = presentableError(raw, {
            errorCode: "ASSET_PREPARATION_FAILED",
        });
        assert.match(
            message,
            /^Resources required for the first translation are not ready/,
        );
        assert.match(message, /Technical details:/);
    } finally {
        globals.Zotero = original;
    }
});

test("all engine errors and unknown Chinese diagnostics have localized summaries", () => {
    const user = (globalThis as any).Zotero;
    const initial = user.locale;
    try {
        for (const locale of locales) {
            user.locale = locale;
            for (const [key, label] of bundles.get(locale)!) {
                if (!/^engine-[A-Z_]+-title$/.test(key)) continue;
                const full = presentableError("provider failure", {
                    errorCode: key.split("-")[1],
                    userMessage: "服务端消息",
                });
                assert.equal(errorDialogSummary(full).split("\n")[0], label);
                assert.ok(full.includes("provider failure"));
                assert.ok(
                    !errorDialogSummary(full).includes("provider failure"),
                );
            }
            if (locale !== "zh-CN") {
                const full = presentableError("错误原因未知", {
                    errorFingerprint: "12345678",
                });
                assert.equal(errorDialogSummary(full), text("engine-unknown"));
                assert.match(full, /错误原因未知/);
                assert.match(full, /#12345678/);
            }
        }
    } finally {
        user.locale = initial;
    }
});

test("PyMuPDF import failure supersedes the legacy warmup wrapper", () => {
    const raw =
        "ImportError: cannot import name 'Document' from 'pymupdf' (unknown location)\nBabelDOC assets 资源准备未完成";
    for (const locale of locales) {
        (globalThis as any).Zotero.locale = locale;
        try {
            const message = presentableError(raw, {
                errorCode: "ASSET_PREPARATION_FAILED",
            });
            assert.match(errorDialogSummary(message), /PyMuPDF/);
            assert.ok(message.includes(raw));
        } finally {
            (globalThis as any).Zotero.locale = "zh-CN";
        }
    }
});

test("missing output summarizes the product without exposing the filename or guessing a cause", () => {
    const legacy =
        "翻译结果不完整。缺少文件：HTTP 401.no_watermark.zh-CN.dual.pdf。请先查看 Server 中的引擎日志。";
    assert.equal(classifyErrorFromText(legacy).errorCode, "OUTPUT_INCOMPLETE");
    assert.equal(
        classifyErrorFromText(
            legacy + "\n\n[引擎错误]\nKeyError: 'OPENAI_API_KEY'",
        ).errorCode,
        "API_KEY_MISSING",
    );
    const message = presentableError(legacy, {
        errorCode: "ENGINE_EXIT_WITHOUT_OUTPUT",
        exitCode: 0,
        outputCheck: { missing: ["HTTP 401.no_watermark.zh-CN.dual.pdf"] },
    });
    const summary = errorDialogSummary(message);
    assert.match(summary, /Dual/);
    assert.match(summary, /复制本次日志/);
    assert.doesNotMatch(summary, /HTTP 401|no_watermark|请先查看|下载|网络/);
    assert.match(message, /HTTP 401/);
});

test("provider, failure and next step stay visible without server internals", () => {
    for (const [serviceLabel, errorCode, reason] of [
        ["SiliconFlowFree", "FREE_RATE_LIMIT", "429"],
        ["Bing", "FREE_FORBIDDEN", "403"],
        ["Google", "FREE_RATE_LIMIT", "429"],
        ["DeepSeek", "API_QUOTA_EXCEEDED", "余额"],
        ["DeepSeek", "API_MODEL_NOT_FOUND", "模型"],
        ["SiliconFlow", "API_AUTH_FAILED", "认证"],
    ]) {
        const dialog = errorDialogSummary(
            presentableError("missing.dual.pdf", { serviceLabel, errorCode }),
        );
        assert.ok(
            dialog.includes(serviceLabel) && dialog.includes(reason),
            dialog,
        );
        assert.ok(dialog.includes(text("engine-" + errorCode + "-hint")));
        assert.doesNotMatch(dialog, /missing.dual.pdf|请查看/);
    }
});

test("a missing paragraph is not conclusive evidence of a scan", () => {
    for (const raw of [
        "The document contains no paragraphs.",
        "Document contents no paragraphs",
    ]) {
        const dialog = errorDialogSummary(presentableError(raw));
        assert.match(dialog, /页码/);
        assert.match(dialog, /OCR/);
    }
    assert.match(
        errorDialogSummary(presentableError("Scanned PDF detected.")),
        /扫描件/,
    );
});

test("OpenAI SDK import failure takes precedence over a generic warmup failure", () => {
    const raw =
        "ModuleNotFoundError: No module named 'openai.types.responses.response_computer_tool_call_output_screenshot_param'\nBabelDOC assets 资源准备未完成";
    const original = (globalThis as any).Zotero.locale;
    try {
        for (const locale of locales) {
            (globalThis as any).Zotero.locale = locale;
            for (const errorCode of [
                "ASSET_PREPARATION_FAILED",
                "OPENAI_SDK_INCOMPLETE",
            ]) {
                const message = presentableError(raw, { errorCode });
                assert.match(errorDialogSummary(message), /OpenAI/);
                assert.ok(message.includes(raw));
            }
        }
    } finally {
        (globalThis as any).Zotero.locale = original;
    }
});

test("old interpreter errors and new preflight failures have localized remedies", () => {
    assert.equal(
        classifyErrorFromText(
            "Cannot locate the Python interpreter beside pdf2zh_next",
        ).errorCode,
        "NEXT_PYTHON_MISMATCH",
    );
    for (const code of [
        "NEXT_ENGINE_MISSING",
        "NEXT_PYTHON_MISMATCH",
        "NEXT_PROBE_FAILED",
        "DEEPSEEK_THINKING_UNSUPPORTED",
        "API_MODEL_REQUIRED",
    ]) {
        for (const bundle of bundles.values()) {
            const msg = catalog.presentableError(
                "",
                { errorCode: code },
                (key) => {
                    assert.ok(bundle.get(key), key);
                    return bundle.get(key)!;
                },
            );
            assert.ok(msg.includes(bundle.get("engine-" + code + "-title")!));
            assert.ok(msg.includes(bundle.get("engine-" + code + "-hint")!));
        }
    }
});

test("Hy-MT3 uses the actual free RAM and commit sample in the dialog", () => {
    const summary = (memoryMiB?: unknown) =>
        errorDialogSummary(
            presentableError("exit code 1", {
                errorCode: "HYMT_MEMORY",
                memoryMiB,
            }),
        );
    const result = summary({ ram: 4100, commit: 0 });
    assert.match(result, /可用内存 4100 MiB · 系统提交余量 0 MiB/);
    assert.doesNotMatch(result, /exit code/);
    assert.doesNotMatch(summary({ ram: 900, commit: null }), /提交余量 null/);
    assert.doesNotMatch(summary({ ram: "untrusted" }), /untrusted/);
    assert.doesNotMatch(summary(), /MiB/);
});

test("A native Windows code survives the generic IPC trailer and a successful parent exit", () => {
    const msg =
        "Translation subprocess crashed with exit code 3221225477\nError type: SubprocessCrashError";
    assert.equal(
        classifyErrorFromText(msg).errorCode,
        "ENGINE_ACCESS_VIOLATION",
    );
    assert.match(
        presentableError(msg, {
            exitCode: 0,
            errorCode: "ENGINE_SUBPROCESS_CRASHED",
        }),
        /0xC0000005/,
    );
    assert.doesNotMatch(
        presentableError("IPCError", {
            errorCode: "ENGINE_SUBPROCESS_CRASHED",
        }),
        /内存|杀毒|拦截/,
    );
});

test("Only a matching system MSVCP fault gets a fixed Microsoft link", () => {
    const message = (override: Record<string, unknown>) =>
        presentableError("", {
            errorCode: "LAYOUT_ORT_CRASH",
            windowsRuntime: {
                module: "MSVCP140.dll",
                version: "14.36.32532.0",
                location: "system",
                arch: "x64",
                ...override,
            },
        });
    assert.match(message({}), /14\.36\.32532\.0/);
    assert.match(message({}), /https:\/\/aka\.ms\/vc14\/vc_redist\.x64\.exe/);
    for (const override of [
        { module: "unknown.dll" },
        { location: "package" },
        { arch: "bad" },
    ]) {
        assert.doesNotMatch(message(override), /aka\.ms/);
    }
});
