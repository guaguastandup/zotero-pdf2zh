/** Defensive output boundary. Paths below are protocol locations, not key-name exceptions. */
const TOKEN_COUNTS = new Set([
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "total_tokens",
]);
const USAGE_SECTIONS = new Set(["main_translator", "total_token_usage"]);
const USAGE_FIELDS = new Set([
    ...TOKEN_COUNTS,
    ...USAGE_SECTIONS,
    "model",
    "source",
    "reason",
]);
const STATS_FIELDS = new Set([
    "usage",
    "timing",
    "cost",
    "available",
    "reuse_accounting",
]);
const REUSE_FIELDS = new Set([
    "original_run_id",
    "original_translation_stats",
    "new_model_call",
    "new_usage",
    "new_cost",
    "no_double_billing",
    "billing_note",
]);
const TIMING_FIELDS = new Set([
    "server_seconds",
    "end_to_end_seconds",
    "engine_seconds",
    "reason",
]);
const COST_FIELDS = new Set([
    "estimated_usd",
    "pricing_source",
    "pricing_version",
    "is_estimate",
    "reason",
]);
const STATS_ROOTS = new Set([
    "translation_stats",
    "translationStats",
    "translation_stats.reuse_accounting.original_translation_stats",
    "translationStats.reuse_accounting.original_translation_stats",
]);
const USAGE_ROOTS = new Set([
    "usage",
    "translation_stats.usage",
    "translationStats.usage",
    "translation_stats.reuse_accounting.original_translation_stats.usage",
    "translationStats.reuse_accounting.original_translation_stats.usage",
    "translation_stats.reuse_accounting.new_usage",
    "translationStats.reuse_accounting.new_usage",
]);

function canonicalPath(path: string[]): string {
    const parts = [...path];
    if (parts[0] === "result") parts.shift();
    if (parts[0] === "structuredContent") parts.shift();
    return parts.join(".");
}

function isObject(value: unknown): value is Record<string, unknown> {
    return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

/** Valid counters are non-negative safe integers at a specific usage path. */
export function sanitizePublicValue(
    input: unknown,
    redact: (value: string, maxLength: number) => string,
): unknown {
    const walk = (value: unknown, path: string[]): unknown => {
        if (value === "/pdf2zh-mcp/v1") return value;
        if (typeof value === "string") return redact(value, 2000);
        if (Array.isArray(value))
            return value.map((item) => walk(item, [...path, "*"]));
        if (!isObject(value)) return value;
        const parent = canonicalPath(path);
        const isUsage = USAGE_ROOTS.has(parent);
        const isSection = [...USAGE_SECTIONS].some(
            (name) =>
                parent.endsWith("." + name) &&
                USAGE_ROOTS.has(parent.slice(0, -name.length - 1)),
        );
        const isStats = STATS_ROOTS.has(parent);
        const isReuse =
            parent.endsWith(".reuse_accounting") &&
            STATS_ROOTS.has(parent.slice(0, -".reuse_accounting".length));
        const isTiming =
            parent.endsWith(".timing") &&
            STATS_ROOTS.has(parent.slice(0, -".timing".length));
        const isCost =
            (parent.endsWith(".cost") &&
                STATS_ROOTS.has(parent.slice(0, -".cost".length))) ||
            (parent.endsWith(".reuse_accounting.new_cost") &&
                STATS_ROOTS.has(
                    parent.slice(0, -".reuse_accounting.new_cost".length),
                ));
        return Object.fromEntries(
            Object.entries(value).map(([key, item]) => {
                const safeKey = redact(key, 120);
                const child = canonicalPath([...path, key]);
                if (
                    (isUsage && !USAGE_FIELDS.has(key)) ||
                    (isSection && !TOKEN_COUNTS.has(key)) ||
                    (isStats && !STATS_FIELDS.has(key)) ||
                    (isReuse && !REUSE_FIELDS.has(key)) ||
                    (isTiming && !TIMING_FIELDS.has(key)) ||
                    (isCost && !COST_FIELDS.has(key))
                )
                    return [safeKey, "[REDACTED]"];
                if ((isUsage || isTiming || isCost) && key === "reason")
                    return [
                        safeKey,
                        typeof item === "string" &&
                        /^[a-z0-9_]{1,80}$/.test(item)
                            ? item
                            : null,
                    ];
                if (
                    (isUsage && (key === "model" || key === "source")) ||
                    (isCost &&
                        (key === "pricing_source" || key === "pricing_version"))
                ) {
                    return [
                        safeKey,
                        typeof item === "string" &&
                        /^[A-Za-z0-9][A-Za-z0-9._:@+/-]{0,119}$/.test(item) &&
                        !item.includes("..")
                            ? redact(item, 120)
                            : null,
                    ];
                }
                if (
                    (isStats && key === "available") ||
                    (isCost && key === "is_estimate") ||
                    (isReuse &&
                        (key === "new_model_call" ||
                            key === "no_double_billing"))
                )
                    return [safeKey, typeof item === "boolean" ? item : null];
                if (TOKEN_COUNTS.has(key)) {
                    if (!isUsage && !isSection) return [safeKey, "[REDACTED]"];
                    return [
                        safeKey,
                        typeof item === "number" &&
                        Number.isSafeInteger(item) &&
                        item >= 0
                            ? item
                            : null,
                    ];
                }
                if (USAGE_SECTIONS.has(key)) {
                    if (!isUsage) return [safeKey, "[REDACTED]"];
                    return [
                        safeKey,
                        item === null || isObject(item)
                            ? walk(item, [...path, key])
                            : null,
                    ];
                }
                if (key === "usage" || key === "new_usage") {
                    if (!USAGE_ROOTS.has(child)) return [safeKey, "[REDACTED]"];
                    return [
                        safeKey,
                        item === null || isObject(item)
                            ? walk(item, [...path, key])
                            : null,
                    ];
                }
                if (
                    key === "translation_stats" ||
                    key === "translationStats" ||
                    key === "original_translation_stats"
                ) {
                    if (!STATS_ROOTS.has(child)) return [safeKey, "[REDACTED]"];
                    return [
                        safeKey,
                        item === null || isObject(item)
                            ? walk(item, [...path, key])
                            : null,
                    ];
                }
                if (
                    (isStats &&
                        (key === "timing" ||
                            key === "cost" ||
                            key === "reuse_accounting")) ||
                    (isReuse && key === "new_cost")
                )
                    return [
                        safeKey,
                        item === null || isObject(item)
                            ? walk(item, [...path, key])
                            : null,
                    ];
                if (
                    (isTiming && key !== "reason") ||
                    (isCost && key === "estimated_usd")
                )
                    return [
                        safeKey,
                        typeof item === "number" &&
                        Number.isFinite(item) &&
                        item >= 0
                            ? item
                            : null,
                    ];
                if (
                    /(?:api.?key|api.?url|token|password|secret|authorization|extraData)/i.test(
                        key,
                    ) &&
                    typeof item !== "boolean" &&
                    item !== null
                )
                    return [safeKey, "[REDACTED]"];
                return [safeKey, walk(item, [...path, key])];
            }),
        );
    };
    return walk(input, []);
}
