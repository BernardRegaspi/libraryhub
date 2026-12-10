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
import type { CSSProperties } from "react";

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

function Rule({ style }: { style: CSSProperties }) {
  return (
    <div
      style={{
        position: "absolute",
        background: "#000",
        zIndex: 2,
        ...style,
      }}
    />
  );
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
  const border = `${template.borderMm}mm`;

  return (
    <div
      className="label-sticker"
      style={{
        position: "absolute",
        left: `${leftMm}mm`,
        top: `${topMm}mm`,
        width: `${template.stickerWidthMm}mm`,
        height: `${template.stickerHeightMm}mm`,
        background: stripBackground,
        fontFamily: template.fontFamily,
      }}
    >
      <div
        style={{
          position: "absolute",
          left: border,
          right: border,
          top: border,
          height: `${template.upperHeightMm}mm`,
          zIndex: 1,
          background: "#fff",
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
              lineHeight: "4.2mm",
            }}
          >
            !
          </span>
        ) : null}
      </div>
      <Rule style={{ left: 0, top: 0, width: "100%", height: border }} />
      <Rule style={{ left: 0, bottom: 0, width: "100%", height: border }} />
      <Rule style={{ left: 0, top: 0, width: border, height: "100%" }} />
      <Rule style={{ right: 0, top: 0, width: border, height: "100%" }} />
      <Rule
        style={{
          left: 0,
          width: "100%",
          height: border,
          top: `${template.borderMm + template.upperHeightMm}mm`,
        }}
      />
    </div>
  );
}

export function StickerPreview({
  template,
  rules,
  entry,
}: {
  template: LabelTemplate;
  rules: LabelRule[];
  entry: StickerSheetEntry;
}) {
  const sticker: ExpandedSticker = {
    item: entry.item,
    override: entry.override,
    missing: entry.missing,
  };

  return (
    <div
      className="relative shrink-0"
      style={{
        width: `${template.stickerWidthMm}mm`,
        height: `${template.stickerHeightMm}mm`,
      }}
    >
      <LabelSticker
        sticker={sticker}
        template={template}
        rules={rules}
        mode="preview"
        leftMm={0}
        topMm={0}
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
          const column = index % template.columns;
          const row = Math.floor(index / template.columns);
          const stepW = template.stickerWidthMm - template.borderMm;
          const stepH = template.stickerHeightMm - template.borderMm;
          return (
            <LabelSticker
              key={`${sticker.item.itemId}-${index}-${pageIndex}`}
              sticker={sticker}
              template={template}
              rules={rules}
              mode={mode}
              leftMm={column * stepW}
              topMm={row * stepH}
            />
          );
        })}
      </div>
    </div>
  );
}