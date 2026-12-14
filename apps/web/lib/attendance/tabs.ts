export type AttendanceTabId =
  | "active"
  | "history"
  | "exceptions"
  | "devices"
  | "kiosk"
  | "limits";

export type AttendanceTab = {
  id: AttendanceTabId;
  label: string;
  permission: string;
};

const ALL_TABS: AttendanceTab[] = [
  { id: "active", label: "Active", permission: "attendance.records.view" },
  { id: "history", label: "History", permission: "attendance.records.view" },
  {
    id: "exceptions",
    label: "Exceptions",
    permission: "attendance.records.view",
  },
  { id: "devices", label: "Devices", permission: "attendance.devices.view" },
  { id: "kiosk", label: "Kiosk", permission: "attendance.kiosk.access" },
  {
    id: "limits",
    label: "Session limits",
    permission: "attendance.session_limits.manage",
  },
];

const TAB_IDS = new Set<AttendanceTabId>(ALL_TABS.map((tab) => tab.id));

export function attendanceTabs(permissions: string[]): AttendanceTab[] {
  const allowed = new Set(permissions);
  return ALL_TABS.filter((tab) => allowed.has(tab.permission));
}

export function parseAttendanceTab(
  params: URLSearchParams,
  permissions: string[],
): AttendanceTabId {
  const visible = attendanceTabs(permissions);
  if (visible.length === 0) {
    return "active";
  }
  const requested = params.get("tab");
  if (requested && TAB_IDS.has(requested as AttendanceTabId)) {
    const match = visible.find((tab) => tab.id === requested);
    if (match) {
      return match.id;
    }
  }
  return visible[0]!.id;
}