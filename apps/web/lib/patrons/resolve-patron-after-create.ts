import type { ApiErrorDetail } from "@/lib/api";
import { fetchApi } from "@/lib/api";
import type { PatronSearchResponse } from "@/lib/patrons/types";

function patronIdFromDetail(detail: ApiErrorDetail | undefined): number | null {
  const raw = detail?.patron_id;
  if (typeof raw === "number" && Number.isInteger(raw) && raw > 0) {
    return raw;
  }
  if (typeof raw === "string" && /^\d+$/.test(raw)) {
    return Number.parseInt(raw, 10);
  }
  return null;
}

export async function resolvePatronIdAfterFailedCreate(
  detail: ApiErrorDetail | undefined,
  cardnumber: string,
): Promise<number | null> {
  const fromDetail = patronIdFromDetail(detail);
  if (fromDetail != null) {
    return fromDetail;
  }

  const trimmed = cardnumber.trim();
  if (trimmed === "") {
    return null;
  }

  try {
    const params = new URLSearchParams({
      q: trimmed,
      page: "1",
      per_page: "20",
    });
    const response = await fetchApi<PatronSearchResponse>(`/patrons?${params}`);
    const match = response.items.find(
      (item) => item.cardnumber?.trim() === trimmed,
    );
    return match?.patron_id ?? null;
  } catch {
    return null;
  }
}