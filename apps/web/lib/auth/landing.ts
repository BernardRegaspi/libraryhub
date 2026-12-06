import { STAFF_NAV } from "@/lib/auth/nav";

export function landingPath(permissions: string[], next: string | null): string {
  if (next) {
    const requested = STAFF_NAV.find((entry) => entry.href === next);
    if (requested && permissions.includes(requested.permission)) {
      return requested.href;
    }
  }
  const first = STAFF_NAV.find((entry) => permissions.includes(entry.permission));
  return first?.href ?? "/welcome";
}