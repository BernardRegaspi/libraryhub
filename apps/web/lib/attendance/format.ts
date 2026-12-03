export function formatAttendanceTimestamp(
  value: string | null | undefined,
): string {
  if (!value) {
    return "—";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Manila",
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

export function formatElapsed(checkInAt: string, nowMs = Date.now()): string {
  const start = new Date(checkInAt).getTime();
  if (Number.isNaN(start)) {
    return "—";
  }
  const diffMs = Math.max(0, nowMs - start);
  const hours = Math.floor(diffMs / 3_600_000);
  const minutes = Math.floor((diffMs % 3_600_000) / 60_000);
  if (hours > 0) {
    return `${hours}h ${minutes}m`;
  }
  return `${minutes}m`;
}

export function visitDisplayName(
  patronLabel: string | null | undefined,
  kohaPatronId: string,
): string {
  const label = patronLabel?.trim();
  if (label) {
    return label;
  }
  return `Patron ${kohaPatronId}`;
}