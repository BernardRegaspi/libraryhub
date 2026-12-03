export const instant = false;

import { Suspense } from "react";

import { AttendanceDesk } from "@/components/attendance/attendance-desk";
import { AccessDenied, ModuleFrame } from "@/components/layout/module-frame";
import {
  Card,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { gatePage } from "@/lib/auth/session";

export default async function AttendancePage() {
  const gate = await gatePage("attendance.records.view");
  if (gate.denied) {
    return <AccessDenied roleName={gate.roleName} />;
  }

  const { me } = gate;
  const needsDepartment = me.active_department_id === null;

  if (needsDepartment) {
    return (
      <>
        <ModuleFrame
          eyebrow="Library"
          title="Attendance desk"
          description="Open visits, history, exceptions, and kiosk stations for the active department."
          hideModuleSentence
        />
        <div className="flex justify-center px-6 pb-8 lg:px-8">
          <Card className="w-full max-w-md text-center">
            <CardHeader className="items-center">
              <CardTitle className="text-base font-semibold">
                Choose a department
              </CardTitle>
              <CardDescription className="text-balance">
                Attendance lists run against one department at a time. Use the
                department selector in the top bar.
              </CardDescription>
            </CardHeader>
          </Card>
        </div>
      </>
    );
  }

  return (
    <Suspense fallback={null}>
      <AttendanceDesk permissions={me.permissions} />
    </Suspense>
  );
}