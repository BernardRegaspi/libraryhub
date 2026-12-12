export const instant = false;

import { AccessDenied, ModuleFrame } from "@/components/layout/module-frame";
import { gatePage } from "@/lib/auth/session";

export default async function AnalyticsPage() {
  const gate = await gatePage("attendance.analytics.view");
  if (gate.denied) {
    return <AccessDenied roleName={gate.roleName} />;
  }

  return (
    <ModuleFrame
      eyebrow="Insights"
      title="Visitor statistics"
      description="Visit counts, open visits, and completed hours from attendance records."
    />
  );
}