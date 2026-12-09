import type { LabelTemplate } from "./types.ts";

export const PAPERS = {
  A4: [210, 297],
  Letter: [215.9, 279.4],
  Legal: [215.9, 355.6],
  A5: [148, 210],
} as const;

export const DEFAULT_TEMPLATE: LabelTemplate = {
  paper: "A4",
  orientation: "portrait",
  columns: 5,
  rows: 4,
  stickerWidthMm: 38,
  stickerHeightMm: 60,
  upperHeightMm: 39,
  horizontalAlign: "center",
  verticalAlign: "center",
  marginLeftMm: 10,
  marginTopMm: 20,
  offsetXMm: 0,
  offsetYMm: 0,
  fontFamily: 'Georgia, "Times New Roman", serif',
  maxFontPt: 15,
  lineHeight: 1.15,
  borderMm: 0.3,
  showCollection: true,
  showYear: true,
  startPosition: 1,
};

export function paperSize(template: LabelTemplate): { widthMm: number; heightMm: number } {
  const [shortSide, longSide] = PAPERS[template.paper];
  if (template.orientation === "landscape") {
    return { widthMm: longSide, heightMm: shortSide };
  }
  return { widthMm: shortSide, heightMm: longSide };
}

export function gridSize(template: LabelTemplate): { widthMm: number; heightMm: number } {
  const border = template.borderMm;
  return {
    widthMm: template.columns * (template.stickerWidthMm - border) + border,
    heightMm: template.rows * (template.stickerHeightMm - border) + border,
  };
}

export function sheetOrigin(template: LabelTemplate): {
  leftMm: number;
  topMm: number;
  fits: boolean;
} {
  const paper = paperSize(template);
  const grid = gridSize(template);
  const left =
    (template.horizontalAlign === "center"
      ? (paper.widthMm - grid.widthMm) / 2
      : template.marginLeftMm) + template.offsetXMm;
  const top =
    (template.verticalAlign === "center"
      ? (paper.heightMm - grid.heightMm) / 2
      : template.marginTopMm) + template.offsetYMm;
  const fits =
    grid.widthMm <= paper.widthMm + 0.01 &&
    grid.heightMm <= paper.heightMm + 0.01 &&
    left >= -0.01 &&
    top >= -0.01 &&
    left + grid.widthMm <= paper.widthMm + 0.01 &&
    top + grid.heightMm <= paper.heightMm + 0.01;
  return { leftMm: left, topMm: top, fits };
}

export function perPage(template: LabelTemplate): number {
  return template.columns * template.rows;
}

export function pageCount(stickerCount: number, template: LabelTemplate): number {
  const slots = template.startPosition - 1 + stickerCount;
  return Math.max(1, Math.ceil(slots / perPage(template)));
}

export function pageSlots<T>(
  stickers: T[],
  pageIndex: number,
  template: LabelTemplate,
): (T | null)[] {
  const size = perPage(template);
  const padded: (T | null)[] = [
    ...Array.from({ length: template.startPosition - 1 }, () => null),
    ...stickers,
  ];
  const slice = padded.slice(pageIndex * size, (pageIndex + 1) * size);
  while (slice.length < size) {
    slice.push(null);
  }
  return slice;
}