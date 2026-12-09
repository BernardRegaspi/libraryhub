export const instant = false;

import { AccessDenied } from "@/components/layout/module-frame";
import { DashboardScreen } from "@/components/dashboard/dashboard-screen";
import { gatePage } from "@/lib/auth/session";
import type { CurrentUser } from "@/lib/auth/types";

function manilaHour(now: Date): number {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Manila",
    hour: "numeric",
    hour12: false,
  }).formatToParts(now);
  const hourPart = parts.find((part) => part.type === "hour");
  return Number(hourPart?.value ?? "0");
}

function dashboardTitle(displayName: string, now: Date): string {
  const hour = manilaHour(now);
  let salutation: string;
  if (hour < 12) {
    salutation = "Good morning";
  } else if (hour < 18) {
    salutation = "Good afternoon";
  } else {
    salutation = "Good evening";
  }
  const firstWord = displayName.trim().split(/\s+/)[0] ?? displayName;
  return `${salutation}, ${firstWord}`;
}

function overviewDepartmentName(me: CurrentUser): string {
  if (me.active_department_id === null) {
    return "All departments";
  }
  const active = me.departments.find(
    (department) => department.id === me.active_department_id,
  );
  return active?.name ?? "All departments";
}

function dashboardDescription(me: CurrentUser, now: Date): string {
  const name = overviewDepartmentName(me);
  const dateLabel = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Manila",
    weekday: "long",
    year: "numeric",
    month: "long",
    day: "numeric",
  }).format(now);
  return `Operational overview for ${name} · ${dateLabel}`;
}

export default async function DashboardPage() {
  const gate = await gatePage("dashboard.view");
  if (gate.denied) {
    return <AccessDenied roleName={gate.roleName} />;
  }

  const { me } = gate;
  const now = new Date();

  return (
    <DashboardScreen
      title={dashboardTitle(me.user.display_name, now)}
      description={dashboardDescription(me, now)}
      permissions={me.permissions}
      departmentId={me.active_department_id}
    />
  );
}