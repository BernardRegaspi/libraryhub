import type {
  ExportJobCounts,
  ImportExportCounts,
  PreviewTab,
  TransferDirection,
} from "./types.ts";

export function formatImportCountsSummary(counts: ImportExportCounts): string {
  const parts = [
    `${counts.processed} processed`,
    `${counts.valid} valid`,
    `${counts.matched} matched`,
    `${counts.to_update} to update`,
    `${counts.unmatched} unmatched`,
    `${counts.duplicate} duplicate`,
    `${counts.invalid} invalid`,
    `${counts.missing_academic_information} missing academic information`,
    `${counts.conflicts} conflicts`,
    `${counts.successfully_written_rows} successfully written rows`,
  ];
  return parts.join(", ");
}

export function formatExportCountsSummary(counts: ExportJobCounts): string {
  return `${counts.exported_rows} rows exported`;
}

export function historyRowsSummary(
  direction: TransferDirection,
  counts: ImportExportCounts | ExportJobCounts,
): string {
  if (direction === "export") {
    return formatExportCountsSummary(counts as ExportJobCounts);
  }
  return formatImportCountsSummary(counts as ImportExportCounts);
}

export function formatCountsForJob(
  direction: TransferDirection,
  counts: ImportExportCounts | ExportJobCounts,
): string {
  return historyRowsSummary(direction, counts);
}

export function countExpectedInserts(tabs: PreviewTab[] | undefined): number {
  if (!tabs?.length) {
    return 0;
  }
  const sourceTab =
    tabs.find((tab) => tab.key === "valid") ??
    tabs.find((tab) => tab.key === "all");
  if (!sourceTab) {
    return 0;
  }
  let inserts = 0;
  for (const row of sourceTab.rows) {
    if (row.classification === "valid") {
      inserts += 1;
    }
  }
  return inserts;
}