import { ApiError } from "@/lib/api";
import type { VisitHistoryFilters } from "./types";

export { visitHistoryExportBody } from "./visit-history-export-body";

import { visitHistoryExportBody } from "./visit-history-export-body";

const CSRF_COOKIE = "libraryhub_csrf";

function readCsrfCookie(): string | undefined {
  if (typeof document === "undefined") {
    return undefined;
  }
  const match = document.cookie.match(
    new RegExp(`(?:^|; )${CSRF_COOKIE}=([^;]*)`),
  );
  if (!match) {
    return undefined;
  }
  return decodeURIComponent(match[1]);
}

export async function exportAttendanceVisits(
  filters: Partial<VisitHistoryFilters>,
): Promise<Blob> {
  const body = visitHistoryExportBody(filters);

  const csrf = readCsrfCookie();
  const response = await fetch("/api/v1/attendance/visits/export", {
    method: "POST",
    headers: {
      Accept: "text/csv",
      "Content-Type": "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    credentials: "include",
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    let detail: { message?: string } | undefined;
    const contentType = response.headers.get("content-type") ?? "";
    if (contentType.includes("application/json")) {
      try {
        const parsed = (await response.json()) as { detail?: { message?: string } };
        detail = parsed.detail;
      } catch {
        // Non-JSON error bodies are ignored.
      }
    }
    throw new ApiError(response.status, detail);
  }

  return response.blob();
}