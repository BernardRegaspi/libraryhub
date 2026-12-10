export const instant = false;

import { Suspense } from "react";

import { LabelsDesk } from "@/components/labels/labels-desk";
import { AccessDenied } from "@/components/layout/module-frame";
import { gatePage } from "@/lib/auth/session";

export default async function LabelsPage() {
  const gate = await gatePage("labels.view");
  if (gate.denied) {
    return <AccessDenied roleName={gate.roleName} />;
  }

  const { me } = gate;

  return (
    <Suspense fallback={null}>
      <LabelsDesk
        permissions={me.permissions}
        departmentId={me.active_department_id}
        canSelectAll={me.can_select_all_departments}
      />
    </Suspense>
  );
}