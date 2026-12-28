/** Reconcile evidence for one run; caller owns locking, state storage and I/O. */
import { mergeImportedOutputs } from "./pdf2zhMcpEvidence";
import { normalizeStoredTranslationStatistics } from "./pdf2zhMcpContract";
import type { McpRunRecord } from "./pdf2zhMcpContract";

export function mergeRunEvidence(
    local: McpRunRecord,
    incoming: McpRunRecord,
    runErrorMessageFor: (code: string | null | undefined) => string,
): void {
    local.mayHaveSubmitted = Boolean(
        local.mayHaveSubmitted || incoming.mayHaveSubmitted,
    );
    if (
        incoming.outputSha256 &&
        local.outputSha256 &&
        incoming.outputSha256 !== local.outputSha256
    )
        local.outputAmbiguous = true;
    local.outputSha256 ||= incoming.outputSha256;
    local.outputAmbiguous ||= incoming.outputAmbiguous;
    local.importedAttachmentKeys = Array.from(
        new Set([
            ...local.importedAttachmentKeys,
            ...incoming.importedAttachmentKeys,
        ]),
    );
    local.importedOutputs = mergeImportedOutputs(
        local.importedOutputs,
        incoming.importedOutputs,
    );
    local.candidateAttachmentKeys = Array.from(
        new Set([
            ...(local.candidateAttachmentKeys || []),
            ...(incoming.candidateAttachmentKeys || []),
        ]),
    );
    if (
        local.serverConfirmedBilingual !== true &&
        incoming.serverConfirmedBilingual === true
    )
        local.serverConfirmedBilingual = true;
    local.bilingualOutputName =
        local.bilingualOutputName || incoming.bilingualOutputName || null;
    const localStats = local.translationStats
        ? normalizeStoredTranslationStatistics(local.translationStats)
        : null;
    const incomingStats = incoming.translationStats
        ? normalizeStoredTranslationStatistics(incoming.translationStats)
        : null;
    if (incomingStats && !localStats) {
        local.translationStats = incomingStats;
    } else if (localStats) {
        local.translationStats = localStats;
    }
    local.reuseOfRunId = local.reuseOfRunId || incoming.reuseOfRunId || null;
    if (
        local.mayHaveSubmitted &&
        local.state === "failed" &&
        local.errorCode === "preflight_or_validation_failed"
    ) {
        local.state = "needs_verification";
        local.errorCode = "submission_uncertain";
        local.errorMessage = runErrorMessageFor("submission_uncertain");
        local.recovery =
            "记录提示可能已提交但结果未确认；请核对父条目附件与 Server 任务，切勿直接重发";
    }
}
