export const DEFAULT_QUICK_CONFIG_SHORTCUT = "Alt+P";
export const DISABLED_QUICK_CONFIG_SHORTCUT = "none";

export interface ParsedShortcut {
    ctrl: boolean;
    alt: boolean;
    shift: boolean;
    meta: boolean;
    accel: boolean;
    key: string;
}

export interface ShortcutKeyEventLike {
    code?: string;
    key?: string;
    ctrlKey?: boolean;
    altKey?: boolean;
    shiftKey?: boolean;
    metaKey?: boolean;
    repeat?: boolean;
    isComposing?: boolean;
    defaultPrevented?: boolean;
    target?: unknown;
}

const CODE_PUNCTUATION: Record<string, string> = {
    Backquote: "`",
    Minus: "-",
    Equal: "=",
    BracketLeft: "[",
    BracketRight: "]",
    Backslash: "\\",
    Semicolon: ";",
    Quote: "'",
    Comma: ",",
    Period: ".",
    Slash: "/",
};

const MODIFIER_ONLY_KEYS = new Set([
    "Control",
    "Shift",
    "Alt",
    "Meta",
    "OS",
    "AltGraph",
    "CapsLock",
    "NumLock",
    "ScrollLock",
    "Fn",
    "Hyper",
    "Super",
    "Dead",
    "Process",
    "Unidentified",
    "Tab",
    "Enter",
    "Escape",
]);

export function isMacPlatform(nav?: { platform?: string } | null): boolean {
    try {
        const services = (globalThis as any).Services;
        const os = services?.appinfo?.OS;
        if (typeof os === "string" && os) {
            return os === "Darwin";
        }
        const zot = (globalThis as any).Zotero;
        if (typeof zot?.isMac === "boolean") {
            return zot.isMac;
        }
        const plat =
            nav?.platform ??
            (typeof navigator !== "undefined" ? navigator.platform : "");
        return /Mac|iPhone|iPod|iPad/i.test(String(plat || ""));
    } catch {
        return false;
    }
}

export function extractShortcutKey(event: {
    code?: string;
    key?: string;
}): string | null {
    const rawKey = String(event.key ?? "");
    if (MODIFIER_ONLY_KEYS.has(rawKey)) return null;

    const code = String(event.code ?? "");
    const letterMatch = /^Key([A-Z])$/.exec(code);
    if (letterMatch) return letterMatch[1];

    const digitMatch = /^Digit([0-9])$/.exec(code);
    if (digitMatch) return digitMatch[1];

    const fnCodeMatch = /^F([1-9]|1[0-2])$/.exec(code);
    if (fnCodeMatch) return `F${fnCodeMatch[1]}`;

    if (code && Object.prototype.hasOwnProperty.call(CODE_PUNCTUATION, code)) {
        return CODE_PUNCTUATION[code];
    }

    const fnKeyMatch = /^F([1-9]|1[0-2])$/i.exec(rawKey);
    if (fnKeyMatch) return `F${fnKeyMatch[1]}`;

    if (/^[A-Za-z0-9]$/.test(rawKey)) {
        return rawKey.toUpperCase();
    }
    if (Object.values(CODE_PUNCTUATION).includes(rawKey)) {
        return rawKey;
    }
    return null;
}

export function normalizeShortcutSetting(raw: unknown): string {
    if (raw === undefined || raw === null) {
        return DEFAULT_QUICK_CONFIG_SHORTCUT;
    }
    const trimmed = String(raw).trim();
    if (!trimmed || trimmed.toLowerCase() === DISABLED_QUICK_CONFIG_SHORTCUT) {
        return DISABLED_QUICK_CONFIG_SHORTCUT;
    }
    const parsed = parseShortcut(trimmed);
    if (!parsed) {
        return DEFAULT_QUICK_CONFIG_SHORTCUT;
    }
    return serializeParsedShortcut(parsed);
}

export function parseShortcut(raw: unknown): ParsedShortcut | null {
    if (raw === undefined || raw === null) {
        return parseShortcut(DEFAULT_QUICK_CONFIG_SHORTCUT);
    }
    const trimmed = String(raw).trim();
    if (!trimmed || trimmed.toLowerCase() === DISABLED_QUICK_CONFIG_SHORTCUT) {
        return null;
    }
    const tokens = trimmed
        .split("+")
        .map((t) => t.trim())
        .filter(Boolean);
    // Handle trailing '+' when '+'/'=' isn't used; we map '=' for Equal.
    if (!tokens.length) return null;

    let ctrl = false;
    let alt = false;
    let shift = false;
    let meta = false;
    let accel = false;
    let key = "";

    for (const token of tokens) {
        const low = token.toLowerCase();
        if (low === "ctrl" || low === "control") {
            ctrl = true;
        } else if (low === "alt" || low === "option" || low === "opt") {
            alt = true;
        } else if (low === "shift") {
            shift = true;
        } else if (
            low === "meta" ||
            low === "cmd" ||
            low === "command" ||
            low === "win" ||
            low === "super"
        ) {
            meta = true;
        } else if (low === "accel") {
            accel = true;
        } else {
            if (key) return null;
            const fn = /^f([1-9]|1[0-2])$/i.exec(token);
            if (fn) {
                key = `F${fn[1]}`;
            } else if (/^[A-Za-z0-9]$/.test(token)) {
                key = token.toUpperCase();
            } else if (Object.values(CODE_PUNCTUATION).includes(token)) {
                key = token;
            } else {
                return null;
            }
        }
    }

    if (!key) return null;
    const isFnKey = /^F([1-9]|1[0-2])$/.test(key);
    if (!ctrl && !alt && !meta && !accel && !isFnKey) {
        return null;
    }
    return { ctrl, alt, shift, meta, accel, key };
}

export function serializeParsedShortcut(parsed: ParsedShortcut): string {
    const parts: string[] = [];
    if (parsed.accel) parts.push("Accel");
    if (parsed.ctrl) parts.push("Ctrl");
    if (parsed.alt) parts.push("Alt");
    if (parsed.shift) parts.push("Shift");
    if (parsed.meta) parts.push("Meta");
    parts.push(parsed.key);
    return parts.join("+");
}

export function recordShortcutFromEvent(
    event: ShortcutKeyEventLike,
): "cancel" | string | null {
    const rawKey = String(event.key ?? "");
    const hasMod = Boolean(
        event.ctrlKey || event.altKey || event.shiftKey || event.metaKey,
    );
    if (rawKey === "Escape" && !hasMod) {
        return "cancel";
    }
    if ((rawKey === "Backspace" || rawKey === "Delete") && !hasMod) {
        return DISABLED_QUICK_CONFIG_SHORTCUT;
    }
    const key = extractShortcutKey(event);
    if (!key) return null;
    const isFnKey = /^F([1-9]|1[0-2])$/.test(key);
    if (!event.ctrlKey && !event.altKey && !event.metaKey && !isFnKey) {
        // Require Ctrl, Alt/Option, or Cmd/Meta (unless F1..F12) so normal typing/Shift isn't captured.
        return null;
    }
    return serializeParsedShortcut({
        accel: false,
        ctrl: Boolean(event.ctrlKey),
        alt: Boolean(event.altKey),
        shift: Boolean(event.shiftKey),
        meta: Boolean(event.metaKey),
        key,
    });
}

export function formatShortcutForDisplay(
    raw: unknown,
    isMac = isMacPlatform(),
): string {
    const normalized = normalizeShortcutSetting(raw);
    if (normalized === DISABLED_QUICK_CONFIG_SHORTCUT) {
        return "";
    }
    const parsed = parseShortcut(normalized);
    if (!parsed) return "";
    const parts: string[] = [];
    const wantCtrl = parsed.ctrl || (!isMac && parsed.accel);
    const wantMeta = parsed.meta || (isMac && parsed.accel);
    if (wantCtrl) parts.push("Ctrl");
    if (parsed.alt) parts.push(isMac ? "Option" : "Alt");
    if (parsed.shift) parts.push("Shift");
    if (wantMeta) parts.push(isMac ? "Cmd" : "Win");
    parts.push(parsed.key);
    return parts.join("+");
}

export function isEditableEventTarget(target: unknown): boolean {
    let node = target as {
        tagName?: unknown;
        localName?: unknown;
        isContentEditable?: unknown;
        getAttribute?: (attr: string) => string | null;
        parentNode?: unknown;
        host?: unknown;
    } | null;
    let depth = 0;
    while (node && depth < 12) {
        depth++;
        if (node.isContentEditable === true) return true;
        const ce =
            typeof node.getAttribute === "function"
                ? node.getAttribute("contenteditable")
                : null;
        if (ce === "" || ce === "true" || ce === "plaintext-only") return true;
        const tag = String(node.localName || node.tagName || "")
            .toLowerCase()
            .replace(/^(?:html|xul):/, "");
        if (
            tag === "input" ||
            tag === "textarea" ||
            tag === "select" ||
            tag === "textbox" ||
            tag === "search-textbox"
        ) {
            return true;
        }
        node = (node.parentNode || node.host || null) as typeof node;
    }
    return false;
}

export function matchesShortcutEvent(
    event: ShortcutKeyEventLike,
    rawSetting: unknown,
    isMac = isMacPlatform(),
): boolean {
    if (event.repeat || event.isComposing || event.defaultPrevented) {
        return false;
    }
    const normalized = normalizeShortcutSetting(rawSetting);
    if (normalized === DISABLED_QUICK_CONFIG_SHORTCUT) {
        return false;
    }
    const parsed = parseShortcut(normalized);
    if (!parsed) return false;
    if (isEditableEventTarget(event.target)) {
        return false;
    }
    const wantCtrl = parsed.ctrl || (!isMac && parsed.accel);
    const wantMeta = parsed.meta || (isMac && parsed.accel);
    if (Boolean(event.ctrlKey) !== wantCtrl) return false;
    if (Boolean(event.altKey) !== parsed.alt) return false;
    if (Boolean(event.shiftKey) !== parsed.shift) return false;
    if (Boolean(event.metaKey) !== wantMeta) return false;

    const key = extractShortcutKey(event);
    return key === parsed.key;
}

export function bindShortcutRecorderInput(params: {
    input: HTMLInputElement;
    resetBtn?: HTMLElement | null;
    clearBtn?: HTMLElement | null;
    isMac?: boolean;
    getText: (key: string, args?: Record<string, unknown>) => string;
    getValue: () => string;
    setValue: (shortcut: string) => void;
}): () => void {
    const isMac = params.isMac ?? isMacPlatform();
    let recording = false;

    const render = () => {
        const formatted = formatShortcutForDisplay(params.getValue(), isMac);
        params.input.value =
            formatted || params.getText("quick-shortcut-disabled");
    };

    params.input.addEventListener("focus", () => {
        recording = true;
        params.input.value = params.getText("quick-shortcut-recording");
    });

    params.input.addEventListener("blur", () => {
        recording = false;
        render();
    });

    params.input.addEventListener("keydown", (event: KeyboardEvent) => {
        if (!recording) return;
        if (event.key === "Tab") return;
        event.preventDefault();
        event.stopPropagation();
        const recorded = recordShortcutFromEvent(event);
        if (recorded === null) return;
        recording = false;
        if (recorded !== "cancel") {
            params.setValue(recorded);
        }
        render();
        params.input.blur();
    });

    params.resetBtn?.addEventListener("click", () => {
        recording = false;
        params.setValue(DEFAULT_QUICK_CONFIG_SHORTCUT);
        render();
    });

    params.clearBtn?.addEventListener("click", () => {
        recording = false;
        params.setValue(DISABLED_QUICK_CONFIG_SHORTCUT);
        render();
    });

    render();
    return render;
}
