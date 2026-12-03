import type { ReactNode } from "react";

export const instant = false;

export default function KioskLayout({ children }: { children: ReactNode }) {
  return <div className="ulms min-h-screen">{children}</div>;
}