export const instant = false;

import { Suspense } from "react";

import { VisitorStatistics } from "@/components/analytics/visitor-statistics";
import { AccessDenied } from "@/components/layout/module-frame";
import { gatePage } from "@/lib/auth/session";

export default async function AnalyticsPage() {
  const gate = await gatePage("attendance.analytics.view");
  if (gate.denied) {
    return <AccessDenied roleName={gate.roleName} />;
  }

  return (
    <Suspense fallback={null}>
      <VisitorStatistics permissions={gate.me.permissions} />
    </Suspense>
  );
}