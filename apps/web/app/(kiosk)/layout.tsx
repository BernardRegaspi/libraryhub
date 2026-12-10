import type { ReactNode } from "react";
import { EB_Garamond, Source_Sans_3 } from "next/font/google";

import { cn } from "@/lib/utils";

const kioskDisplay = EB_Garamond({
  subsets: ["latin"],
  weight: ["500", "600", "700"],
  variable: "--font-kiosk-display",
});

const kioskBody = Source_Sans_3({
  subsets: ["latin"],
  weight: ["400", "600", "700"],
  variable: "--font-kiosk-body",
});

export const instant = false;

export default function KioskLayout({ children }: { children: ReactNode }) {
  return (
    <div className={cn("ulms min-h-screen", kioskDisplay.variable, kioskBody.variable)}>
      {children}
    </div>
  );
}