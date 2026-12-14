export const instant = false;

import { Suspense } from "react";

import { ImportExportDesk } from "@/components/import-export/import-export-desk";
import { AccessDenied } from "@/components/layout/module-frame";
import { gatePage } from "@/lib/auth/session";

export default async function ImportExportPage() {
  const gate = await gatePage("imports.view");
  if (gate.denied) {
    return <AccessDenied roleName={gate.roleName} />;
  }

  return (
    <Suspense fallback={null}>
      <ImportExportDesk permissions={gate.me.permissions} />
    </Suspense>
  );
}