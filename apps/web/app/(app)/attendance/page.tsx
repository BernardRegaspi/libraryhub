export const instant = false;

import { Suspense } from "react";

import { AttendanceDesk } from "@/components/attendance/attendance-desk";
import { AccessDenied } from "@/components/layout/module-frame";
import { gatePage } from "@/lib/auth/session";

export default async function AttendancePage() {
  const gate = await gatePage("attendance.records.view");
  if (gate.denied) {
    return <AccessDenied roleName={gate.roleName} />;
  }

  return (
    <Suspense fallback={null}>
      <AttendanceDesk permissions={gate.me.permissions} />
    </Suspense>
  );
}