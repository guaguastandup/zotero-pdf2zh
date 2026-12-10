import assert from "node:assert/strict";
import test from "node:test";

// classifyErrorFromText 读取全局 Zotero.locale；测试环境注入 zh-CN。
(globalThis as Record<string, unknown>).Zotero = { locale: "zh-CN" };

const { classifyErrorFromText, presentableError } = await import(
    "../src/modules/errorCatalog.ts"
);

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
