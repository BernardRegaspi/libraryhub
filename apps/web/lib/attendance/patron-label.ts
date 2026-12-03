export type PatronFilterLabelInput = {
  preferred_name?: string | null;
  firstname?: string | null;
  surname?: string | null;
  patron_id: number;
};

function nonBlank(value: string | null | undefined): string | null {
  if (value == null) {
    return null;
  }
  const trimmed = value.trim();
  return trimmed.length > 0 ? trimmed : null;
}

export function patronFilterLabel(patron: PatronFilterLabelInput): string {
  const preferred = nonBlank(patron.preferred_name);
  let namePart: string | null = null;
  if (preferred) {
    namePart = preferred;
  } else {
    const parts = [nonBlank(patron.firstname), nonBlank(patron.surname)].filter(
      (part): part is string => part !== null,
    );
    if (parts.length > 0) {
      namePart = parts.join(" ");
    }
  }
  if (namePart) {
    return `${namePart} · ID ${patron.patron_id}`;
  }
  return `ID ${patron.patron_id}`;
}