import type { VisitHistoryFilters } from "./types.ts";

export function visitHistoryExportBody(
  filters: Partial<VisitHistoryFilters>,
): Record<string, string> {
  const body: Record<string, string> = {};
  for (const [key, value] of Object.entries(filters)) {
    if (typeof value !== "string" || value.trim().length === 0) {
      continue;
    }
    if (key === "check_in_from" || key === "check_in_to") {
      body[key] = new Date(value).toISOString();
    } else {
      body[key] = value;
    }
  }
  return body;
}