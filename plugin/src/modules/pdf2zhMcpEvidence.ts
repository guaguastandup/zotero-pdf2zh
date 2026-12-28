/** Pure attachment and output evidence helpers used by the single bridge state machine. */
import { classifyPDFFileName, isPDFPath } from "./pdf2zhAttachmentUtils";
import type { McpImportedOutput, McpRunRecord } from "./pdf2zhMcpContract";

export function leafName(fileNameOrPath: string): string {
    return String(fileNameOrPath || "")
        .replace(/^.*[/\\]/, "")
        .trim();
}

export function isBilingualOutputName(name: string): boolean {
    const leaf = leafName(name).toLowerCase();
    if (!leaf.endsWith(".pdf")) return false;
    return classifyPDFFileName(leaf) === "dual";
}

export function responseBilingualOutputs(
    response: Record<string, unknown>,
): string[] {
    const explicit: string[] = [];
    const pushName = (value: unknown) => {
        if (typeof value !== "string") return;
        const leaf = leafName(value);
        if (leaf && leaf.length <= 240 && isPDFPath(leaf)) explicit.push(leaf);
    };
    if (Array.isArray(response.bilingualOutputs)) {
        for (const value of response.bilingualOutputs) {
            if (typeof value === "string") pushName(value);
            else if (value && typeof value === "object") {
                const obj = value as Record<string, unknown>;
                pushName(obj.fileName ?? obj.name ?? obj.file);
            }
        }
    }
    pushName(response.bilingualOutput);
    if (explicit.length) return explicit;
    if (response.bilingualDocument === false) return [];
    const fileList = Array.isArray(response.fileList)
        ? response.fileList.filter((f): f is string => typeof f === "string")
        : [];
    return fileList.map((f) => leafName(f)).filter(isBilingualOutputName);
}

export function normalizeImportedOutputEntries(
    value: unknown,
): McpImportedOutput[] {
    if (!Array.isArray(value)) return [];
    const out: McpImportedOutput[] = [];
    for (const raw of value) {
        if (!raw || typeof raw !== "object") continue;
        const entry = raw as Record<string, unknown>;
        if (typeof entry.fileName !== "string") continue;
        const fileName = leafName(entry.fileName);
        if (
            !fileName ||
            fileName.length > 240 ||
            fileName.includes("/") ||
            fileName.includes("\\")
        )
            continue;
        if (out.some((existing) => existing.fileName === fileName)) continue;
        const key =
            typeof entry.attachmentKey === "string" &&
            /^[A-Za-z0-9]{8}$/.test(entry.attachmentKey)
                ? entry.attachmentKey
                : null;
        const sha =
            typeof entry.sha256 === "string" &&
            /^[0-9a-f]{64}$/.test(entry.sha256)
                ? entry.sha256
                : null;
        out.push({
            fileName,
            attachmentKey: key,
            sha256: sha,
            bilingual: entry.bilingual === true,
            imported: entry.imported === true && key !== null,
        });
        if (out.length >= 20) break;
    }
    return out;
}

export function mergeImportedOutputs(
    first: McpImportedOutput[] | undefined,
    second: McpImportedOutput[] | undefined,
): McpImportedOutput[] {
    const merged = new Map<string, McpImportedOutput>();
    for (const entry of [
        ...normalizeImportedOutputEntries(first),
        ...normalizeImportedOutputEntries(second),
    ]) {
        const existing = merged.get(entry.fileName);
        if (!existing) {
            merged.set(entry.fileName, { ...entry });
            continue;
        }
        merged.set(entry.fileName, {
            fileName: entry.fileName,
            attachmentKey: existing.attachmentKey ?? entry.attachmentKey,
            sha256: existing.sha256 ?? entry.sha256,
            bilingual: existing.bilingual || entry.bilingual,
            imported: existing.imported || entry.imported,
        });
    }
    return Array.from(merged.values()).slice(0, 20);
}

export function recordKey(run: McpRunRecord, key: string): boolean {
    if (run.importedAttachmentKeys?.includes(key)) return true;
    if (
        Array.isArray(run.importedOutputs) &&
        run.importedOutputs.some(
            (entry) => entry && entry.attachmentKey === key,
        )
    )
        return true;
    return false;
}

export function titleSuggestsBilingual(title: string): boolean {
    return /(?:^|[\s._-])dual(?:\.pdf)?$/i.test(title.trim());
}

function suffixProvenNames(run: McpRunRecord): string[] {
    const names = Array.isArray(run.serverOutputs)
        ? run.serverOutputs.filter(isBilingualOutputName)
        : [];
    for (const entry of Array.isArray(run.importedOutputs)
        ? run.importedOutputs
        : []) {
        if (entry && entry.bilingual && isBilingualOutputName(entry.fileName))
            names.push(entry.fileName);
    }
    return names;
}

export function runConfirmedBilingual(run: McpRunRecord): boolean {
    return (
        run.serverConfirmedBilingual === true ||
        Boolean(
            run.bilingualOutputName &&
                isBilingualOutputName(run.bilingualOutputName),
        ) ||
        suffixProvenNames(run).length > 0
    );
}

export function bilingualOutputNameFor(run: McpRunRecord): string | null {
    if (
        typeof run.bilingualOutputName === "string" &&
        run.bilingualOutputName &&
        isPDFPath(run.bilingualOutputName) &&
        !run.bilingualOutputName.includes("/") &&
        !run.bilingualOutputName.includes("\\")
    )
        return leafName(run.bilingualOutputName);
    const found = suffixProvenNames(run)[0];
    return found ? leafName(found) : null;
}
