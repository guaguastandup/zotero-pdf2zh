/**
 * 翻译附件标题格式化 (#310)。
 *
 * 纯函数实现, 不依赖 Zotero 运行时, 便于单测:
 * - shortTitle: 短标题-服务-类型 (历史默认, 输出与旧逻辑逐字一致)
 * - shortTitleOrPrefix: 默认优先使用短标题，缺失时取完整标题的前 N 个词
 * - titlePrefix: 标题前N个词-年份-服务-类型 (#310 设想格式)
 * - fullTitle: 完整标题-服务-类型
 * - custom: 自定义模板, 占位符 {title} {titlePrefix} {shortTitle} {year} {service} {type}
 */

export type RenameStyle =
    | "shortTitle"
    | "shortTitleOrPrefix"
    | "titlePrefix"
    | "fullTitle"
    | "custom";

export const RENAME_STYLES: readonly RenameStyle[] = [
    "shortTitle",
    "shortTitleOrPrefix",
    "titlePrefix",
    "fullTitle",
    "custom",
];

export const RENAME_TEMPLATE_PLACEHOLDERS = [
    "title",
    "firstCreator",
    "author",
    "titlePrefix",
    "shortTitle",
    "year",
    "service",
    "type",
] as const;

export interface TitleFormatInput {
    title: string;
    shortTitle: string;
    /** Zotero firstCreator display value, including multi-author formatting. */
    firstCreator?: string;
    /** 条目日期字段的原始值, 如 "2023-05-01" / "2023年5月" / "May 2023" */
    date: string;
    service: string;
    type: string;
    style: string;
    prefixLength: number;
    template: string;
}

export function normalizeRenameStyle(value: unknown): RenameStyle {
    return RENAME_STYLES.includes(value as RenameStyle)
        ? (value as RenameStyle)
        : "shortTitleOrPrefix";
}

/** 从 Zotero 条目的日期字段提取四位年份, 兼容 ISO/中文/英文月份写法。 */
export function extractYear(date: string): string {
    const match = /(?:19|20)\d{2}/.exec(String(date || ""));
    return match ? match[0] : "";
}

function collapseWhitespace(text: string): string {
    return String(text || "")
        .replace(/\s+/g, " ")
        .trim();
}

/**
 * 截取标题前 X 个单词; 不足 X 个时取全部(不报错), 超出时以省略号结尾。
 * 无空格分词的标题(如中文)整体视为一个词, 全部保留。
 */
export function titlePrefixOf(title: string, length: number): string {
    const clean = collapseWhitespace(title);
    const limit = Math.max(1, Math.floor(Number(length) || 20));
    const words = clean.split(/\s+/);
    if (words.length <= limit) return clean;
    return `${words.slice(0, limit).join(" ")}…`;
}

function joinParts(parts: (string | undefined)[]): string {
    return parts
        .filter((part): part is string => Boolean(part && part.trim()))
        .join("-");
}

function renderTemplate(
    template: string,
    values: Record<string, string>,
): string {
    const rendered = String(template || "").replace(
        /\{(title|titlePrefix|shortTitle|firstCreator|author|year|service|type)\}(?:\[\$(\d+)\])?/g,
        (match, key: string, count: string | undefined) => {
            if (count !== undefined) {
                const limit = Number(count);
                if (
                    key !== "titlePrefix" ||
                    !Number.isSafeInteger(limit) ||
                    limit < 1
                ) {
                    return match;
                }
                return titlePrefixOf(values.title, limit);
            }
            return values[key] ?? "";
        },
    );
    return collapseWhitespace(rendered);
}

export function buildAttachmentTitle(input: TitleFormatInput): string {
    const service = collapseWhitespace(input.service);
    const type = collapseWhitespace(input.type);
    const fallback = joinParts([service, type]);
    const title = collapseWhitespace(input.title);
    const shortTitle = collapseWhitespace(input.shortTitle);
    const year = extractYear(input.date);
    const prefix = titlePrefixOf(title, input.prefixLength);
    const values = {
        title,
        titlePrefix: prefix,
        firstCreator: collapseWhitespace(input.firstCreator || ""),
        author: collapseWhitespace(input.firstCreator || ""),
        shortTitle,
        year,
        service,
        type,
    };

    switch (normalizeRenameStyle(input.style)) {
        case "shortTitleOrPrefix":
            return joinParts([shortTitle || prefix, service, type]);
        case "titlePrefix":
            // 无标题条目退回短标题/默认行为, 避免出现 "-年份-服务-类型" 开头。
            return title
                ? joinParts([prefix, year, service, type])
                : joinParts([shortTitle, year, service, type]) || fallback;
        case "fullTitle":
            return title
                ? joinParts([title, service, type])
                : joinParts([shortTitle, service, type]) || fallback;
        case "custom": {
            const rendered = renderTemplate(input.template, values);
            return rendered || fallback;
        }
        case "shortTitle":
        default:
            // 与历史行为逐字一致: 短标题-服务-类型, 无短标题则 服务-类型。
            return shortTitle
                ? joinParts([shortTitle, service, type])
                : fallback;
    }
}

const KNOWN_ATTACHMENT_TYPE_SUFFIXES = [
    "crop-compare",
    "dual-cut",
    "mono-cut",
    "origin-cut",
    "compare",
    "dual",
    "mono",
    "bilingual",
] as const;

const KNOWN_HYPHENATED_SERVICES = [
    "azure-openai",
    "qwen-mt",
    "opencode-go",
    "hymt-local",
    "index-translate",
    "hybrid-free",
    "bing-edge",
] as const;

/**
 * 从已翻译附件的 Zotero 标题中提取原翻译服务名 (如 "Paper-deepseek-dual" -> "deepseek")。
 * 用于对已有译文执行裁剪 / 对照时保留原翻译服务名, 避免被当前偏好服务覆盖。
 * 未重命名(.pdf 结尾)、无标准类型后缀或无法可靠识别时返回空字符串。
 */
export function extractServiceFromAttachmentTitle(
    title: string,
    excludeNames: string[] = [],
): string {
    const clean = collapseWhitespace(title);
    if (!clean || /\.pdf$/i.test(clean)) {
        return "";
    }
    const lower = clean.toLowerCase();
    let prefix = "";
    for (const suffix of KNOWN_ATTACHMENT_TYPE_SUFFIXES) {
        const needle = `-${suffix}`;
        if (lower.endsWith(needle)) {
            prefix = clean.slice(0, clean.length - needle.length).trim();
            break;
        }
    }
    if (!prefix) {
        return "";
    }
    const excluded = new Set(
        excludeNames
            .map((name) => collapseWhitespace(name).toLowerCase())
            .filter(Boolean),
    );
    if (excluded.has(prefix.toLowerCase())) {
        return "";
    }
    const prefixLower = prefix.toLowerCase();
    for (const service of KNOWN_HYPHENATED_SERVICES) {
        if (prefixLower === service) {
            return prefix;
        }
        if (prefixLower.endsWith(`-${service}`)) {
            return prefix.slice(prefix.length - service.length);
        }
    }
    const lastDash = prefix.lastIndexOf("-");
    const candidate = (
        lastDash >= 0 ? prefix.slice(lastDash + 1) : prefix
    ).trim();
    if (
        !candidate ||
        candidate.length > 48 ||
        /^(?:19|20)\d{2}$/.test(candidate) ||
        excluded.has(candidate.toLowerCase())
    ) {
        return "";
    }
    return candidate;
}
