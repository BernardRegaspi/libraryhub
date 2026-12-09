export type FormatState = "manual" | "missing" | "split" | "preserved";

export type FormattedCallNumber = {
  lines: string[];
  state: FormatState;
};

export type FormatInput = {
  callNumber: string | null;
  collectionCode: string | null;
  override: string | null;
  showCollection: boolean;
  showYear: boolean;
};

export type FitOptions = {
  stickerWidthMm: number;
  upperHeightMm: number;
  maxFontPt: number;
  lineHeight: number;
};

export type LegendCode = {
  code: string;
  enabled: boolean;
};

export function collectionCodeForLabel(
  callNumber: string | null,
  collectionCode: string | null,
  rules: LegendCode[],
): string | null {
  const enabled = new Map<string, string>();
  for (const rule of rules) {
    const code = rule.code.trim();
    if (rule.enabled && code !== "") {
      enabled.set(code.toLowerCase(), code);
    }
  }

  const raw = (collectionCode ?? "").trim();
  const fromField = raw ? enabled.get(raw.toLowerCase()) : undefined;
  if (fromField) {
    return fromField;
  }

  const call = (callNumber ?? "").trim();
  const first = call.split(/\s+/)[0] ?? "";
  const fromCall = first ? enabled.get(first.toLowerCase()) : undefined;
  if (fromCall) {
    return fromCall;
  }

  return raw || null;
}

export function formatCallNumber(input: FormatInput): FormattedCallNumber {
  const override = (input.override ?? "").trim();
  if (override !== "") {
    return {
      state: "manual",
      lines: override.split("\n").map((line) => line.trim()).filter(Boolean),
    };
  }

  const call = (input.callNumber ?? "").trim();
  if (call === "") {
    return { state: "missing", lines: ["NO CALL", "NUMBER"] };
  }

  const code = (input.collectionCode ?? "").trim();
  if (code !== "" && call.toUpperCase().startsWith(`${code.toUpperCase()} `)) {
    const rest = call.slice(code.length).trim().split(/\s+/);
    if (rest.length === 3) {
      const lines: string[] = [];
      if (input.showCollection) {
        lines.push(code);
      }
      lines.push(rest[0], rest[1]);
      if (input.showYear) {
        lines.push(rest[2]);
      }
      return { state: "split", lines };
    }
  }

  return { state: "preserved", lines: [call] };
}

function wrapCount(text: string, charactersPerLine: number): number {
  const words = text.split(" ");
  let rows = 1;
  let length = 0;
  for (const word of words) {
    const extra = (length === 0 ? 0 : 1) + word.length;
    if (length + extra > charactersPerLine && length > 0) {
      rows += 1;
      length = word.length;
    } else {
      length += extra;
    }
    if (word.length > charactersPerLine) {
      rows += Math.floor(word.length / charactersPerLine);
    }
  }
  return rows;
}

export function fitFontSize(lines: string[], options: FitOptions): number {
  const widthPt = (options.stickerWidthMm - 3) * 2.835;
  const heightPt = (options.upperHeightMm - 3) * 2.835;
  for (let size = options.maxFontPt; size >= 5; size -= 0.5) {
    const charactersPerLine = Math.max(1, Math.floor(widthPt / (size * 0.62)));
    const rows = lines.reduce(
      (total, line) => total + wrapCount(line, charactersPerLine),
      0,
    );
    if (rows * size * options.lineHeight <= heightPt) {
      return size;
    }
  }
  return 5;
}