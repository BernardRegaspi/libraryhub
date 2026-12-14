const KIOSK_CSRF_COOKIE = "libraryhub_kiosk_csrf";

export type KioskSession = {
  active: boolean;
  library_name: string;
  department_name: string;
  location: string;
  device_name: string;
  expires_at: string;
  can_submit: boolean;
};

export type ScanResult = "checked_in" | "checked_out" | "unable" | "library_closed";

export type ScanOutcome = {
  result: ScanResult;
  patron_label?: string;
};

export class KioskApiError extends Error {
  readonly status: number;
  readonly code: string | undefined;

  constructor(status: number, code: string | undefined) {
    super(`Kiosk API request failed: ${status}`);
    this.name = "KioskApiError";
    this.status = status;
    this.code = code;
  }
}

function readKioskCsrfCookie(): string | undefined {
  if (typeof document === "undefined") {
    return undefined;
  }
  const match = document.cookie.match(
    new RegExp(`(?:^|; )${KIOSK_CSRF_COOKIE}=([^;]*)`),
  );
  if (!match) {
    return undefined;
  }
  return decodeURIComponent(match[1]);
}

function kioskPostHeaders(): HeadersInit {
  const csrf = readKioskCsrfCookie();
  return {
    Accept: "application/json",
    "Content-Type": "application/json",
    ...(csrf ? { "X-CSRF-Token": csrf } : {}),
  };
}

async function readErrorCode(response: Response): Promise<string | undefined> {
  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.includes("application/json")) {
    return undefined;
  }
  try {
    const body = (await response.json()) as {
      detail?: { code?: string };
    };
    return body.detail?.code;
  } catch {
    return undefined;
  }
}

export async function fetchKioskSession(): Promise<KioskSession> {
  const response = await fetch("/api/v1/attendance/kiosk/session", {
    credentials: "include",
  });
  if (!response.ok) {
    const code = await readErrorCode(response);
    throw new KioskApiError(response.status, code);
  }
  return (await response.json()) as KioskSession;
}

export async function postKioskHeartbeat(): Promise<void> {
  const response = await fetch("/api/v1/attendance/kiosk/heartbeat", {
    method: "POST",
    headers: kioskPostHeaders(),
    credentials: "include",
  });
  if (!response.ok) {
    const code = await readErrorCode(response);
    throw new KioskApiError(response.status, code);
  }
}

export async function submitKioskScan(
  cardnumber: string,
  idempotencyKey: string,
): Promise<ScanOutcome> {
  const response = await fetch("/api/v1/attendance/scans", {
    method: "POST",
    headers: kioskPostHeaders(),
    credentials: "include",
    body: JSON.stringify({
      cardnumber,
      idempotency_key: idempotencyKey,
    }),
  });
  if (!response.ok) {
    const code = await readErrorCode(response);
    throw new KioskApiError(response.status, code);
  }
  return (await response.json()) as ScanOutcome;
}

export async function unlockKioskStation(
  username: string,
  password: string,
): Promise<void> {
  const response = await fetch("/api/v1/attendance/kiosk/unlock", {
    method: "POST",
    headers: kioskPostHeaders(),
    credentials: "include",
    body: JSON.stringify({ username, password }),
  });
  if (!response.ok) {
    const code = await readErrorCode(response);
    throw new KioskApiError(response.status, code);
  }
}