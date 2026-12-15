import type { UploadProgress } from "@/lib/api-upload";

const CSRF_COOKIE = "libraryhub_csrf";

const MUTATING_METHODS = new Set(["POST", "PATCH", "PUT", "DELETE"]);

export type ApiErrorDetail = {
  code?: string;
  message?: string;
  [key: string]: unknown;
};

export class ApiError extends Error {
  readonly status: number;
  readonly detail: ApiErrorDetail | undefined;

  constructor(status: number, detail: ApiErrorDetail | undefined) {
    super(detail?.message ?? `API request failed: ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function getApiBaseUrl(): string {
  if (typeof window !== "undefined") {
    return "";
  }
  return process.env.API_PROXY_TARGET ?? "http://127.0.0.1:8000";
}

function normalizePath(path: string): string {
  const trimmed = path.startsWith("/") ? path : `/${path}`;
  return trimmed.startsWith("/api/v1") ? trimmed : `/api/v1${trimmed}`;
}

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

function buildHeaders(init?: RequestInit): Headers {
  const headers = new Headers(init?.headers);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }

  const method = (init?.method ?? "GET").toUpperCase();
  if (MUTATING_METHODS.has(method)) {
    const csrf = readCsrfCookie();
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  return headers;
}

export async function parseErrorDetail(
  response: Response,
): Promise<ApiErrorDetail | undefined> {
  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.includes("application/json")) {
    return undefined;
  }
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (body.detail !== undefined && typeof body.detail === "object") {
      return body.detail as ApiErrorDetail;
    }
    return undefined;
  } catch {
    return undefined;
  }
}

export async function fetchApi<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const url = `${getApiBaseUrl()}${normalizePath(path)}`;
  const headers = buildHeaders(init);
  const isBrowser = typeof window !== "undefined";

  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers,
      credentials: isBrowser ? "include" : init?.credentials,
    });
  } catch (error) {
    throw error;
  }

  if (!response.ok) {
    const detail = await parseErrorDetail(response);
    throw new ApiError(response.status, detail);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    return (await response.json()) as T;
  }

  return undefined as T;
}

export function uploadApi<T>(
  path: string,
  body: FormData,
  onProgress: (progress: UploadProgress) => void,
): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${getApiBaseUrl()}${normalizePath(path)}`);
    xhr.withCredentials = true;
    const headers = buildHeaders({ method: "POST" });
    headers.forEach((value, key) => {
      if (key.toLowerCase() === "content-type") {
        return;
      }
      xhr.setRequestHeader(key, value);
    });
    let lastLoaded = 0;
    let lastTotal = 0;
    xhr.upload.onprogress = (event) => {
      lastLoaded = event.loaded;
      lastTotal = event.lengthComputable ? event.total : 0;
      onProgress({
        loaded: lastLoaded,
        total: lastTotal,
        complete: false,
      });
    };
    xhr.upload.onloadend = (event) => {
      if (event instanceof ProgressEvent) {
        lastLoaded = event.loaded;
        if (event.lengthComputable) {
          lastTotal = event.total;
        }
        onProgress({
          loaded: lastLoaded,
          total: lastTotal,
          complete: true,
        });
        return;
      }
      onProgress({ loaded: 0, total: 0, complete: true });
    };
    xhr.onerror = () => {
      reject(new TypeError("Network request failed"));
    };
    xhr.onload = () => {
      const response = new Response(xhr.responseText, {
        status: xhr.status,
        headers: {
          "content-type": xhr.getResponseHeader("content-type") ?? "",
        },
      });
      void (async () => {
        if (!xhr.status || xhr.status < 200 || xhr.status >= 300) {
          reject(new ApiError(xhr.status, await parseErrorDetail(response)));
          return;
        }
        if (xhr.status === 204) {
          resolve(undefined as T);
          return;
        }
        const contentType = xhr.getResponseHeader("content-type") ?? "";
        if (contentType.includes("application/json")) {
          resolve(JSON.parse(xhr.responseText) as T);
          return;
        }
        resolve(undefined as T);
      })().catch(reject);
    };
    xhr.send(body);
  });
}