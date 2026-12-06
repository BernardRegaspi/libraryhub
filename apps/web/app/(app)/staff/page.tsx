export const instant = false;

import { AccessDenied, ModuleFrame } from "@/components/layout/module-frame";
import { RoleAssignment } from "@/components/staff/role-assignment";
import { gatePage } from "@/lib/auth/session";
import type { CurrentUser } from "@/lib/auth/types";

const STAFF_FRAME = {
  eyebrow: "Administration",
  title: "Staff & roles",
  description:
    "Role-based access with department scope. Permissions are enforced on every API endpoint.",
};

function isSuperAdministrator(me: CurrentUser): boolean {
  return me.assignments.some(
    (assignment) =>
      assignment.role.name === "Super Administrator" &&
      assignment.department_id === null,
  );
}

export default async function StaffPage() {
  const gate = await gatePage("staff.view");
  if (gate.denied) {
    return <AccessDenied roleName={gate.roleName} />;
  }

  if (!isSuperAdministrator(gate.me)) {
    return (
      <>
        <ModuleFrame {...STAFF_FRAME} hideModuleSentence />
        <p className="px-4 pb-8 text-sm text-muted-foreground sm:px-6 lg:px-8">
          Only a super administrator can assign roles.
        </p>
      </>
    );
  }

  return <RoleAssignment me={gate.me} />;
}