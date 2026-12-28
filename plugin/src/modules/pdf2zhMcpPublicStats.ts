/** One normalization and one projection for all public run-statistics fields. */
import {
    emptyCostStats,
    emptyTimingStats,
    emptyUsageStats,
    normalizeTranslationStatistics,
} from "./pdf2zhMcpContract";
import type { McpRunRecord } from "./pdf2zhMcpContract";

export function publicStatsForRun(run: McpRunRecord): Record<string, unknown> {
    const stats = run.translationStats
        ? normalizeTranslationStatistics(run.translationStats)
        : {
              usage: emptyUsageStats("statistics_not_reported_for_this_run"),
              timing: emptyTimingStats("timing_not_reported_for_this_run"),
              cost: emptyCostStats("cost_not_reported_for_this_run"),
              available: false,
          };
    return {
        translation_stats: stats,
        usage: stats.usage,
        timing: stats.timing,
        cost: stats.cost,
        reuse_of_run_id: run.reuseOfRunId ?? null,
        cost_notice: stats.reuse_accounting
            ? stats.reuse_accounting.billing_note
            : "estimated_usd is an estimate from token usage and configured prices, not the provider actual charge",
    };
}
