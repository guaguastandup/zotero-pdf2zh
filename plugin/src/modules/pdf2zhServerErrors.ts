export type ServerRequestPhase = "check" | "submit" | "poll" | "download";
type ServerErrorKind =
    | "missing-address"
    | "invalid-address"
    | "unreachable"
    | "timeout"
    | "unexpected-response"
    | "http";

export const LOCAL_PORT_POOL = [
    8890, 8891, 8892, 8893, 8894, 8895, 8896, 8897, 8898, 8899,
] as const;

export interface ServerHealthResult {
    serverUrl: string;
    version: string;
    message?: string;
    supportsGlossaryUpload?: true;
    engines?: string[];
}

export interface DiscoveredServerHealthResult extends ServerHealthResult {
    autoSynced: boolean;
    previousServerUrl?: string;
}

export class ServerRequestError extends Error {
    readonly kind: ServerErrorKind;
    readonly serverUrl: string;
    readonly phase: ServerRequestPhase;
    readonly status?: number;

    constructor(
        kind: ServerErrorKind,
        serverUrl: string,
        phase: ServerRequestPhase,
        detail: string,
        status?: number,
    ) {
        super(detail);
        this.name = "ServerRequestError";
        this.kind = kind;
        this.serverUrl = serverUrl;
        this.phase = phase;
        this.status = status;
    }
}

export function errorMessage(error: unknown): string {
    // Zotero errors can cross window/sandbox boundaries: instanceof Error alone
    // does not reliably recognize DOMException or another window's Error.
    if (error && typeof error === "object" && "message" in error) {
        return String(error.message);
    }
    return String(error ?? "Unknown error");
}

export function normalizeServerAddress(value: string): string {
    const address = value.trim().replace(/\/+$/, "");
    if (!address) {
        throw new ServerRequestError("missing-address", "", "check", "");
    }
    try {
        const URLConstructor =
            typeof URL === "undefined" ? ztoolkit.getGlobal("URL") : URL;
        const parsed = new URLConstructor(address);
        if (
            !/^https?:\/\//i.test(address) ||
            !parsed.hostname ||
            parsed.search ||
            parsed.hash
        ) {
            throw new Error("Expected an HTTP(S) Server base address");
        }
        return address;
    } catch {
        throw new ServerRequestError("invalid-address", address, "check", "");
    }
}

export function isLocalServerUrl(value: string): boolean {
    try {
        const URLConstructor =
            typeof URL === "undefined" ? ztoolkit.getGlobal("URL") : URL;
        const parsed = new URLConstructor(value.trim());
        const host = parsed.hostname.toLowerCase();
        return (
            host === "localhost" ||
            host === "127.0.0.1" ||
            host === "::1" ||
            host === "[::1]"
        );
    } catch {
        return false;
    }
}

function buildUrlWithPort(baseUrl: string, port: number): string {
    const URLConstructor =
        typeof URL === "undefined" ? ztoolkit.getGlobal("URL") : URL;
    const parsed = new URLConstructor(baseUrl);
    parsed.port = String(port);
    return parsed.origin;
}

export async function withServerTransport<T>(
    serverUrl: string,
    phase: ServerRequestPhase,
    request: () => Promise<T>,
): Promise<T> {
    try {
        return await request();
    } catch (error) {
        if (error instanceof ServerRequestError) throw error;
        const fields = (error || {}) as {
            code?: string;
            name?: string;
            response?: { status?: number };
        };
        const message = errorMessage(error);
        const status = fields.response?.status;
        if (status) {
            throw new ServerRequestError(
                "http",
                serverUrl,
                phase,
                `HTTP ${status}`,
                status,
            );
        }
        const timeout =
            fields.code === "ECONNABORTED" ||
            fields.code === "ETIMEDOUT" ||
            fields.name === "TimeoutError" ||
            /timed?\s*out|timeout/i.test(message);
        throw new ServerRequestError(
            timeout ? "timeout" : "unreachable",
            serverUrl,
            phase,
            message,
        );
    }
}

// A short GET probe is safe to repeat. Translation POSTs are never retried here.
// The transport is injected so this module works with Zotero's existing Axios
// adapter, without requiring AbortController in the plugin sandbox.
export async function probeServerHealth(
    value: string,
    get: (url: string) => Promise<{ status: number; data: unknown }>,
): Promise<ServerHealthResult> {
    const serverUrl = normalizeServerAddress(value);
    const response = await withServerTransport(serverUrl, "check", () =>
        get(`${serverUrl}/health`),
    );
    if (response.status < 200 || response.status >= 300) {
        throw new ServerRequestError(
            "http",
            serverUrl,
            "check",
            `HTTP ${response.status}`,
            response.status,
        );
    }
    const data = response.data as {
        status?: unknown;
        version?: unknown;
        message?: unknown;
        supportsGlossaryUpload?: unknown;
        engines?: unknown;
    } | null;
    if (
        !data ||
        data.status !== "ok" ||
        typeof data.version !== "string" ||
        !data.version.trim()
    ) {
        throw new ServerRequestError(
            "unexpected-response",
            serverUrl,
            "check",
            "Unexpected health response",
        );
    }
    return {
        serverUrl,
        version: data.version,
        ...(typeof data.message === "string" ? { message: data.message } : {}),
        ...(data.supportsGlossaryUpload === true
            ? { supportsGlossaryUpload: true as const }
            : {}),
        ...(Array.isArray(data.engines)
            ? { engines: data.engines.filter((e) => typeof e === "string") }
            : {}),
    };
}

/**
 * Probe the configured Server URL first. If it fails AND the configured URL is
 * a local loopback address (localhost / 127.0.0.1 / ::1), automatically probe
 * the discovery file port and local port pool (8890-8899) to recover from port
 * conflicts without asking the user to edit port numbers manually.
 * Remote server addresses are never scanned.
 */
export async function discoverLocalServerHealth(
    value: string,
    get: (url: string) => Promise<{ status: number; data: unknown }>,
    options?: {
        probeGet?: (url: string) => Promise<{ status: number; data: unknown }>;
        readDiscoveryPort?: () => Promise<number | null>;
        portPool?: readonly number[];
    },
): Promise<DiscoveredServerHealthResult> {
    const configuredUrl = normalizeServerAddress(value);
    try {
        const direct = await probeServerHealth(configuredUrl, get);
        return { ...direct, autoSynced: false };
    } catch (primaryError) {
        if (!isLocalServerUrl(configuredUrl)) {
            throw primaryError;
        }
        const URLConstructor =
            typeof URL === "undefined" ? ztoolkit.getGlobal("URL") : URL;
        const parsed = new URLConstructor(configuredUrl);
        // Explicit proxy paths, credentials and TLS endpoints must not be rewritten.
        if (
            parsed.protocol !== "http:" ||
            parsed.pathname !== "/" ||
            parsed.username ||
            parsed.password
        ) {
            throw primaryError;
        }
        const configuredPort = parsed.port ? Number(parsed.port) : 80;

        const candidates: number[] = [];
        if (options?.readDiscoveryPort) {
            try {
                const discoveredPort = await options.readDiscoveryPort();
                if (
                    typeof discoveredPort === "number" &&
                    Number.isInteger(discoveredPort) &&
                    discoveredPort >= 1 &&
                    discoveredPort <= 65535 &&
                    discoveredPort !== configuredPort
                ) {
                    candidates.push(discoveredPort);
                }
            } catch {
                // Ignore unreadable discovery file; fall back to local port pool.
            }
        }
        for (const port of options?.portPool ?? LOCAL_PORT_POOL) {
            if (port !== configuredPort && !candidates.includes(port)) {
                candidates.push(port);
            }
        }

        const probe = options?.probeGet ?? get;
        const results = await Promise.all(
            candidates.map(async (port) => {
                const candidateUrl = buildUrlWithPort(configuredUrl, port);
                try {
                    const health = await probeServerHealth(candidateUrl, probe);
                    return health.message === "PDF2zh Server is running"
                        ? health
                        : null;
                } catch {
                    return null;
                }
            }),
        );
        const matches = results.filter(
            (health): health is ServerHealthResult => health !== null,
        );
        if (matches.length === 1) {
            return {
                ...matches[0],
                autoSynced: true,
                previousServerUrl: configuredUrl,
            };
        }
        if (matches.length > 1) {
            throw new ServerRequestError(
                "unexpected-response",
                configuredUrl,
                "check",
                `Multiple PDF2zh Servers found on ports ${matches.map((h) => new URLConstructor(h.serverUrl).port).join(", ")}. Select the intended Server address in settings.`,
            );
        }
        throw primaryError;
    }
}

type Translate = (key: string, args?: Record<string, unknown>) => string;

export function formatServerRequestError(
    error: unknown,
    text: Translate,
    context: "task" | "connection-test" = "task",
): string | null {
    if (!(error instanceof ServerRequestError)) return null;
    let kind: string = error.kind;
    if (kind === "http") {
        if (error.status === 401 || error.status === 403)
            kind = "access-denied";
        else if (error.status === 404) {
            kind =
                error.phase === "download"
                    ? "file-missing"
                    : "unexpected-response";
        } else if (error.status === 413) kind = "file-too-large";
    }
    const parts = [
        text(`server-error-${kind}-title`, { status: error.status ?? "" }),
        text(`server-error-${kind}-help`),
    ];
    if (context === "task") {
        const rejected =
            error.phase === "submit" &&
            (kind === "file-too-large" || kind === "access-denied");
        if (kind !== "file-missing") {
            parts.push(
                text(
                    rejected
                        ? "server-error-phase-rejected"
                        : `server-error-phase-${error.phase}`,
                ),
            );
        }
    }
    const alreadyShown =
        kind === "http" && error.message === `HTTP ${error.status}`;
    if (error.message && !alreadyShown) {
        const detail = error.message
            .replace(/https?:\/\/[^\s]+/gi, "[URL]")
            .replace(/\s+/g, " ")
            .slice(0, 300);
        parts.push(text("server-error-details", { detail }));
    }
    return parts.join("\n\n");
}

export interface ActionableErrorDialogOptions {
    title?: string;
    message: string;
    serverUrl?: string;
    copyText?: string;
    locale?: string;
    promptService?: {
        BUTTON_POS_0: number;
        BUTTON_POS_1: number;
        BUTTON_POS_2: number;
        BUTTON_TITLE_IS_STRING: number;
        confirmEx: (
            parent: unknown,
            dialogTitle: string,
            text: string,
            buttonFlags: number,
            button0Title: string | null,
            button1Title: string | null,
            button2Title: string | null,
            checkMsg: string | null,
            checkState: { value: boolean },
        ) => number;
    };
    openUrl?: (url: string) => void;
    copyToClipboard?: (text: string) => void;
    fallbackAlert?: (message: string) => void;
}

export type ActionableErrorDialogAction =
    | "close"
    | "open-web"
    | "copy"
    | "fallback";

function isChineseLocale(locale?: string): boolean {
    const raw =
        locale ??
        (typeof Zotero !== "undefined" ? String(Zotero.locale || "") : "");
    return raw.toLowerCase().startsWith("zh");
}

function validWebDoctorUrl(serverUrl?: string): string | null {
    if (!serverUrl || !serverUrl.trim()) return null;
    try {
        return `${normalizeServerAddress(serverUrl)}/#doctor`;
    } catch {
        return null;
    }
}

function defaultCopyToClipboard(text: string): void {
    try {
        const cc = (globalThis as any).Components?.classes;
        const ci = (globalThis as any).Components?.interfaces;
        if (cc && ci) {
            const helper = cc[
                "@mozilla.org/widget/clipboardhelper;1"
            ].getService(ci.nsIClipboardHelper);
            helper.copyString(text);
            return;
        }
    } catch {
        // Fall through to navigator.clipboard if available.
    }
    try {
        const nav = (globalThis as any).navigator;
        if (nav?.clipboard?.writeText) {
            void nav.clipboard.writeText(text);
        }
    } catch {
        // Best effort only.
    }
}

function defaultOpenUrl(url: string): void {
    try {
        if (
            typeof Zotero !== "undefined" &&
            typeof Zotero.launchURL === "function"
        ) {
            Zotero.launchURL(url);
        }
    } catch {
        // Best effort only.
    }
}

function defaultAlert(message: string): void {
    try {
        if (typeof ztoolkit !== "undefined") {
            ztoolkit.getGlobal("alert")(message);
            return;
        }
    } catch {
        // Fall through.
    }
    if (typeof (globalThis as any).alert === "function") {
        (globalThis as any).alert(message);
    }
}

/**
 * Show an actionable error dialog with Close / Copy Error / Open Web Logs & Doctor
 * buttons using Zotero's native Services.prompt.confirmEx. Falls back cleanly to
 * alert() if Services.prompt is unavailable.
 */
export function showActionableErrorDialog(
    options: ActionableErrorDialogOptions,
): ActionableErrorDialogAction {
    const zh = isChineseLocale(options.locale);
    const title = options.title || "Zotero PDF2zh";
    const doctorUrl = validWebDoctorUrl(options.serverUrl);
    const copyPayload = options.copyText ?? options.message;

    const promptService =
        options.promptService ?? (globalThis as any).Services?.prompt;
    const openUrl = options.openUrl ?? defaultOpenUrl;
    const copyToClipboard = options.copyToClipboard ?? defaultCopyToClipboard;
    const fallbackAlert = options.fallbackAlert ?? defaultAlert;

    if (!promptService || typeof promptService.confirmEx !== "function") {
        fallbackAlert(options.message);
        return "fallback";
    }

    const closeLabel = zh ? "关闭" : "Close";
    const copyLabel = zh ? "复制错误信息" : "Copy Error";
    const openWebLabel = zh ? "打开网页日志与自检" : "Open Web Logs & Doctor";

    try {
        const parent =
            typeof Zotero !== "undefined" &&
            typeof Zotero.getMainWindow === "function"
                ? Zotero.getMainWindow()
                : null;
        if (doctorUrl) {
            const flags =
                (promptService.BUTTON_POS_0 *
                    promptService.BUTTON_TITLE_IS_STRING) |
                (promptService.BUTTON_POS_1 *
                    promptService.BUTTON_TITLE_IS_STRING) |
                (promptService.BUTTON_POS_2 *
                    promptService.BUTTON_TITLE_IS_STRING);
            const clicked = promptService.confirmEx(
                parent,
                title,
                options.message,
                flags,
                closeLabel,
                openWebLabel,
                copyLabel,
                null,
                { value: false },
            );
            if (clicked === 1) {
                openUrl(doctorUrl);
                return "open-web";
            }
            if (clicked === 2) {
                copyToClipboard(copyPayload);
                return "copy";
            }
            return "close";
        }

        const flags =
            (promptService.BUTTON_POS_0 *
                promptService.BUTTON_TITLE_IS_STRING) |
            (promptService.BUTTON_POS_1 * promptService.BUTTON_TITLE_IS_STRING);
        const clicked = promptService.confirmEx(
            parent,
            title,
            options.message,
            flags,
            closeLabel,
            copyLabel,
            null,
            null,
            { value: false },
        );
        if (clicked === 1) {
            copyToClipboard(copyPayload);
            return "copy";
        }
        return "close";
    } catch {
        fallbackAlert(options.message);
        return "fallback";
    }
}

/**
 * Best-effort reader for ~/.zotero-pdf2zh/server-port.json in Zotero's runtime.
 * Returns null if the file does not exist or cannot be parsed.
 */
export async function readLocalPortDiscoveryFile(): Promise<number | null> {
    try {
        const env = (globalThis as any).Services?.env;
        const home = env?.get?.("HOME") || env?.get?.("USERPROFILE") || "";
        if (
            !home ||
            typeof PathUtils === "undefined" ||
            typeof IOUtils === "undefined"
        ) {
            return null;
        }
        const path = PathUtils.join(home, ".zotero-pdf2zh", "server-port.json");
        if (!(await IOUtils.exists(path))) {
            return null;
        }
        const data = (await IOUtils.readJSON(path)) as {
            port?: unknown;
        } | null;
        const port = Number(data?.port);
        if (Number.isInteger(port) && port >= 1 && port <= 65535) {
            return port;
        }
    } catch {
        // Silently ignore missing/unreadable discovery file.
    }
    return null;
}
