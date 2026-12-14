import { ApiError, getApiBaseUrl, parseErrorDetail } from "@/lib/api";

import type { ExportFormat, ImportDataset } from "./types";

function normalizePath(path: string): string {
  const trimmed = path.startsWith("/") ? path : `/${path}`;
  return trimmed.startsWith("/api/v1") ? trimmed : `/api/v1${trimmed}`;
}

function readCsrfCookie(): string | undefined {
  if (typeof document === "undefined") {
    return undefined;
  }
  const match = document.cookie.match(/(?:^|; )libraryhub_csrf=([^;]*)/);
  if (!match) {
    return undefined;
  }
  return decodeURIComponent(match[1]);
}

function triggerBlobDownload(blob: Blob, filename: string): void {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
}

function filenameFromDisposition(disposition: string, fallback: string): string {
  const match = disposition.match(/filename="([^"]+)"/);
  return match?.[1] ?? fallback;
}

async function fetchBlob(
  path: string,
  init?: RequestInit,
): Promise<{ blob: Blob; filename: string; exportCount?: number }> {
  const url = `${getApiBaseUrl()}${normalizePath(path)}`;
  const headers = new Headers(init?.headers);
  if (!headers.has("Accept")) {
    headers.set("Accept", "*/*");
  }
  const csrf = readCsrfCookie();
  if (csrf) {
    headers.set("X-CSRF-Token", csrf);
  }
  const response = await fetch(url, {
    ...init,
    headers,
    credentials: "include",
  });
  if (!response.ok) {
    const detail = await parseErrorDetail(response);
    throw new ApiError(response.status, detail);
  }
  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const fallback = "download";
  const filename = filenameFromDisposition(disposition, fallback);
  const countHeader = response.headers.get("X-Export-Count");
  const exportCount = countHeader ? Number.parseInt(countHeader, 10) : undefined;
  return { blob, filename, exportCount };
}

export async function downloadImportTemplate(
  dataset: ImportDataset,
  format: ExportFormat,
): Promise<void> {
  const params = new URLSearchParams({ format });
  const { blob, filename } = await fetchBlob(
    `/import-export/templates/${dataset}?${params}`,
  );
  triggerBlobDownload(blob, filename);
}

export async function downloadImportErrorReport(jobId: string): Promise<void> {
  const { blob, filename } = await fetchBlob(`/import-export/jobs/${jobId}/errors`);
  triggerBlobDownload(blob, filename);
}

export type ExportRequestFilters = {
  academic_level?: string;
  academic_department?: string;
  program_code?: string;
  year_or_grade?: string;
  strand?: string;
  category_id?: string;
  library_id?: string;
  status?: string;
};

export async function downloadAcademicExport(options: {
  dataset: ImportDataset;
  format: ExportFormat;
  filters?: ExportRequestFilters;
}): Promise<number | undefined> {
  const { blob, filename, exportCount } = await fetchBlob("/import-export/exports", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      dataset: options.dataset,
      format: options.format,
      filters: options.filters ?? {},
    }),
  });
  triggerBlobDownload(blob, filename);
  return exportCount;
}