import { fetchApi } from "@/lib/api";

import type { AttendanceSessionLimits } from "./types";

export function fetchSessionLimits(): Promise<AttendanceSessionLimits> {
  return fetchApi<AttendanceSessionLimits>("/attendance/session-limits");
}

export function saveSessionLimits(body: {
  student_limit_hours: 4 | 5 | null;
  faculty_limit_hours: 4 | 5 | null;
}): Promise<AttendanceSessionLimits> {
  return fetchApi<AttendanceSessionLimits>("/attendance/session-limits", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}