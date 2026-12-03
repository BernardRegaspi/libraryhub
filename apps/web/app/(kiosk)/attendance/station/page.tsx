import { Suspense } from "react";

import { StationScreen } from "@/components/attendance/station-screen";

export const instant = false;

export default function AttendanceStationPage() {
  return (
    <Suspense fallback={null}>
      <StationScreen />
    </Suspense>
  );
}