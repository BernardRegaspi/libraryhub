"use client";

import {
  collectionCodeForLabel,
  formatCallNumber,
  fitFontSize,
} from "@/lib/labels/format";
import {
  gridSize,
  pageSlots,
  paperSize,
  sheetOrigin,
} from "@/lib/labels/layout";
import type { LabelItem, LabelRule, LabelTemplate } from "@/lib/labels/types";

export type StickerSheetEntry = {
  item: LabelItem;
  quantity: number;
  override: string | null;
  missing?: boolean;
};

export type StickerSheetProps = {
  template: LabelTemplate;
  rules: LabelRule[];
  entries: StickerSheetEntry[];
  pageIndex: number;
  mode: "preview" | "print";
};

export type ExpandedSticker = {
  item: LabelItem;
  override: string | null;
  missing?: boolean;
};

const HATCH =
  "repeating-linear-gradient(45deg, #fff 0 1.2mm, #b8b8b8 1.2mm 2.4mm)";

function matchColorRule(
  legend: LabelRule[],
  collectionCode: string | null,
): LabelRule | null {
  if (!collectionCode) {
    return null;
  }
  const target = collectionCode.toLowerCase();
  return (
    legend.find(
      (rule) => rule.enabled && rule.code.toLowerCase() === target,
    ) ?? null
  );
}

export function expandStickerEntries(
  entries: StickerSheetEntry[],
): ExpandedSticker[] {
  const stickers: ExpandedSticker[] = [];
  for (const entry of entries) {
    const count = Math.max(1, Math.min(99, Math.floor(entry.quantity)));
    for (let copy = 0; copy < count; copy += 1) {
      stickers.push({
        item: entry.item,
        override: entry.override,
        missing: entry.missing,
      });
    }
  }
  return stickers;
}

function stickerPosition(
  slotIndex: number,
  template: LabelTemplate,
): { leftMm: number; topMm: number } {
  const stepW = template.stickerWidthMm - template.borderMm;
  const stepH = template.stickerHeightMm - template.borderMm;
  const col = slotIndex % template.columns;
  const row = Math.floor(slotIndex / template.columns);
  return { leftMm: col * stepW, topMm: row * stepH };
}

function LabelSticker({
  sticker,
  template,
  rules,
  mode,
  leftMm,
  topMm,
}: {
  sticker: ExpandedSticker;
  template: LabelTemplate;
  rules: LabelRule[];
  mode: "preview" | "print";
  leftMm: number;
  topMm: number;
}) {
  const collectionCode = collectionCodeForLabel(
    sticker.item.callNumber,
    sticker.item.collectionCode,
    rules,
  );
  const formatted = formatCallNumber({
    callNumber: sticker.item.callNumber,
    collectionCode,
    override: sticker.override,
    showCollection: template.showCollection,
    showYear: template.showYear,
  });
  const colorRule = matchColorRule(rules, collectionCode);
  const unmapped = colorRule === null;
  const showBadge =
    mode === "preview" &&
    (formatted.state === "missing" || unmapped);
  const fontPt = fitFontSize(formatted.lines, {
    stickerWidthMm: template.stickerWidthMm,
    upperHeightMm: template.upperHeightMm,
    maxFontPt: template.maxFontPt,
    lineHeight: template.lineHeight,
  });
  const stripBackground = colorRule ? colorRule.color : HATCH;

  return (
    <div
      style={{
        position: "absolute",
        left: `${leftMm}mm`,
        top: `${topMm}mm`,
        width: `${template.stickerWidthMm}mm`,
        height: `${template.stickerHeightMm}mm`,
        border: `${template.borderMm}mm solid #000`,
        boxSizing: "border-box",
        background: "#fff",
        display: "flex",
        flexDirection: "column",
        overflow: "hidden",
        fontFamily: template.fontFamily,
      }}
    >
      <div
        style={{
          height: `${template.upperHeightMm}mm`,
          flex: "none",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          textAlign: "center",
          fontWeight: 700,
          fontSize: `${fontPt}pt`,
          lineHeight: template.lineHeight,
          padding: "0 1.2mm",
          overflow: "hidden",
          color: "#000",
          position: "relative",
        }}
      >
        {formatted.lines.map((line, lineIndex) => (
          <div
            key={`${lineIndex}-${line}`}
            style={{ maxWidth: "100%", overflowWrap: "anywhere" }}
          >
            {line}
          </div>
        ))}
        {showBadge ? (
          <span
            title={
              formatted.state === "missing"
                ? "Missing call number"
                : "Unmapped collection code"
            }
            style={{
              position: "absolute",
              top: "0.8mm",
              right: "0.8mm",
              width: "4.2mm",
              height: "4.2mm",
              borderRadius: "50%",
              background: "#FAA61A",
              color: "#2E080A",
              font: '700 3mm/4.2mm Inter, sans-serif',
              textAlign: "center",
            }}
          >
            !
          </span>
        ) : null}
      </div>
      <div
        style={{
          flex: 1,
          borderTop: `${template.borderMm}mm solid #000`,
          background: stripBackground,
        }}
      />
    </div>
  );
}

export function StickerSheet({
  template,
  rules,
  entries,
  pageIndex,
  mode,
}: StickerSheetProps) {
  const stickers = expandStickerEntries(entries);
  const slots = pageSlots(stickers, pageIndex, template);
  const paper = paperSize(template);
  const grid = gridSize(template);
  const origin = sheetOrigin(template);

  return (
    <div
      className="label-sheet"
      style={{
        width: `${paper.widthMm}mm`,
        height: `${paper.heightMm}mm`,
        background: "#fff",
        position: "relative",
        boxSizing: "border-box",
      }}
    >
      <div
        style={{
          position: "absolute",
          left: `${origin.leftMm}mm`,
          top: `${origin.topMm}mm`,
          width: `${grid.widthMm}mm`,
          height: `${grid.heightMm}mm`,
        }}
      >
        {slots.map((sticker, index) => {
          if (!sticker) {
            return null;
          }
          const { leftMm, topMm } = stickerPosition(index, template);
          return (
            <LabelSticker
              key={`${sticker.item.itemId}-${index}-${pageIndex}`}
              sticker={sticker}
              template={template}
              rules={rules}
              mode={mode}
              leftMm={leftMm}
              topMm={topMm}
            />
          );
        })}
      </div>
    </div>
  );
}