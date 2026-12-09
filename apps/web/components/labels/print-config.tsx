"use client";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { LabelTemplate, Orientation, PaperName } from "@/lib/labels/types";

export const ALLOWED_FONT_FAMILIES = [
  'Georgia, "Times New Roman", serif',
  '"Times New Roman", Times, serif',
  '"Playfair Display", Georgia, serif',
  "Arial, Helvetica, sans-serif",
] as const;

const FONT_LABELS: Record<(typeof ALLOWED_FONT_FAMILIES)[number], string> = {
  'Georgia, "Times New Roman", serif': "Georgia",
  '"Times New Roman", Times, serif': "Times New Roman",
  '"Playfair Display", Georgia, serif': "Playfair Display",
  "Arial, Helvetica, sans-serif": "Arial (sans)",
};

const PAPERS: PaperName[] = ["A4", "Letter", "Legal", "A5"];

export type PrintConfigProps = {
  template: LabelTemplate;
  disabled: boolean;
  canSaveTemplate: boolean;
  saveBusy: boolean;
  onChange: (template: LabelTemplate) => void;
  onReset: () => void;
  onSaveTemplate: () => void;
};

function clampNumber(value: number, min: number, max: number): number {
  if (Number.isNaN(value)) {
    return min;
  }
  return Math.min(max, Math.max(min, value));
}

function patchTemplate(
  template: LabelTemplate,
  patch: Partial<LabelTemplate>,
): LabelTemplate {
  return { ...template, ...patch };
}

function NumberField({
  id,
  label,
  unit,
  min,
  max,
  step,
  value,
  disabled,
  onChange,
}: {
  id: string;
  label: string;
  unit?: string;
  min: number;
  max: number;
  step: number;
  value: number;
  disabled: boolean;
  onChange: (value: number) => void;
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id} className="text-xs">
        {label}
        {unit ? (
          <span className="font-normal text-muted-foreground"> ({unit})</span>
        ) : null}
      </Label>
      <Input
        id={id}
        type="number"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(event) => {
          onChange(clampNumber(parseFloat(event.target.value), min, max));
        }}
      />
    </div>
  );
}

export function PrintConfig({
  template,
  disabled,
  canSaveTemplate,
  saveBusy,
  onChange,
  onReset,
  onSaveTemplate,
}: PrintConfigProps) {
  const stripHeight = Math.max(
    0,
    template.stickerHeightMm - template.upperHeightMm - template.borderMm,
  );
  const stripPercent = Math.round(
    ((template.stickerHeightMm - template.upperHeightMm) / template.stickerHeightMm) *
      100,
  );

  const set = (patch: Partial<LabelTemplate>) => {
    onChange(patchTemplate(template, patch));
  };

  return (
    <section
      className="rounded-lg border border-border bg-card"
      aria-label="Print layout"
    >
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3">
        <h2 className="text-sm font-semibold text-foreground">Print layout</h2>
        {disabled ? (
          <span className="text-xs text-muted-foreground">Read-only</span>
        ) : null}
        <div className="ml-auto flex gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={disabled}
            onClick={onReset}
          >
            Reset
          </Button>
          {canSaveTemplate ? (
            <Button
              type="button"
              size="sm"
              disabled={saveBusy}
              onClick={onSaveTemplate}
            >
              Save default
            </Button>
          ) : null}
        </div>
      </div>

      <div className="grid gap-3 p-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor="cfg-paper" className="text-xs">
            Paper size
          </Label>
          <Select
            value={template.paper}
            disabled={disabled}
            onValueChange={(value) => {
              set({ paper: value as PaperName });
            }}
          >
            <SelectTrigger id="cfg-paper" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {PAPERS.map((paper) => (
                <SelectItem key={paper} value={paper}>
                  {paper}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="cfg-orient" className="text-xs">
            Orientation
          </Label>
          <Select
            value={template.orientation}
            disabled={disabled}
            onValueChange={(value) => {
              set({ orientation: value as Orientation });
            }}
          >
            <SelectTrigger id="cfg-orient" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="portrait">Portrait</SelectItem>
              <SelectItem value="landscape">Landscape</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <NumberField
          id="cfg-cols"
          label="Columns"
          min={1}
          max={12}
          step={1}
          value={template.columns}
          disabled={disabled}
          onChange={(value) => {
            set({ columns: Math.round(value) });
          }}
        />
        <NumberField
          id="cfg-rows"
          label="Rows"
          min={1}
          max={12}
          step={1}
          value={template.rows}
          disabled={disabled}
          onChange={(value) => {
            set({ rows: Math.round(value) });
          }}
        />
        <NumberField
          id="cfg-sw"
          label="Sticker width"
          unit="mm"
          min={10}
          max={150}
          step={0.5}
          value={template.stickerWidthMm}
          disabled={disabled}
          onChange={(value) => {
            set({ stickerWidthMm: value });
          }}
        />
        <NumberField
          id="cfg-sh"
          label="Sticker height"
          unit="mm"
          min={10}
          max={200}
          step={0.5}
          value={template.stickerHeightMm}
          disabled={disabled}
          onChange={(value) => {
            set({ stickerHeightMm: value });
          }}
        />
        <NumberField
          id="cfg-upper"
          label="Upper text section"
          unit="mm"
          min={5}
          max={190}
          step={0.5}
          value={template.upperHeightMm}
          disabled={disabled}
          onChange={(value) => {
            set({ upperHeightMm: value });
          }}
        />
        <div className="space-y-1.5">
          <Label className="text-xs">
            Lower color strip{" "}
            <span className="font-normal text-muted-foreground">(auto)</span>
          </Label>
          <Input
            readOnly
            disabled
            value={`${stripHeight.toFixed(1)} mm · ${stripPercent}%`}
            className="bg-muted/40"
          />
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="cfg-halign" className="text-xs">
            Horizontal align
          </Label>
          <Select
            value={template.horizontalAlign}
            disabled={disabled}
            onValueChange={(value) => {
              set({ horizontalAlign: value as LabelTemplate["horizontalAlign"] });
            }}
          >
            <SelectTrigger id="cfg-halign" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="center">Center</SelectItem>
              <SelectItem value="start">Use left margin</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="cfg-valign" className="text-xs">
            Vertical align
          </Label>
          <Select
            value={template.verticalAlign}
            disabled={disabled}
            onValueChange={(value) => {
              set({ verticalAlign: value as LabelTemplate["verticalAlign"] });
            }}
          >
            <SelectTrigger id="cfg-valign" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="center">Center</SelectItem>
              <SelectItem value="start">Use top margin</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <NumberField
          id="cfg-ml"
          label="Left margin"
          unit="mm"
          min={0}
          max={100}
          step={0.5}
          value={template.marginLeftMm}
          disabled={disabled}
          onChange={(value) => {
            set({ marginLeftMm: value });
          }}
        />
        <NumberField
          id="cfg-mt"
          label="Top margin"
          unit="mm"
          min={0}
          max={100}
          step={0.5}
          value={template.marginTopMm}
          disabled={disabled}
          onChange={(value) => {
            set({ marginTopMm: value });
          }}
        />
        <NumberField
          id="cfg-ox"
          label="Horizontal offset"
          unit="mm"
          min={-10}
          max={10}
          step={0.1}
          value={template.offsetXMm}
          disabled={disabled}
          onChange={(value) => {
            set({ offsetXMm: value });
          }}
        />
        <NumberField
          id="cfg-oy"
          label="Vertical offset"
          unit="mm"
          min={-10}
          max={10}
          step={0.1}
          value={template.offsetYMm}
          disabled={disabled}
          onChange={(value) => {
            set({ offsetYMm: value });
          }}
        />

        <div className="space-y-1.5 sm:col-span-2">
          <Label htmlFor="cfg-font" className="text-xs">
            Font family
          </Label>
          <Select
            value={template.fontFamily}
            disabled={disabled}
            onValueChange={(value) => {
              if (value) {
                set({ fontFamily: value });
              }
            }}
          >
            <SelectTrigger id="cfg-font" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {ALLOWED_FONT_FAMILIES.map((family) => (
                <SelectItem key={family} value={family}>
                  {FONT_LABELS[family]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <NumberField
          id="cfg-fs"
          label="Max font size"
          unit="pt"
          min={5}
          max={40}
          step={0.5}
          value={template.maxFontPt}
          disabled={disabled}
          onChange={(value) => {
            set({ maxFontPt: value });
          }}
        />
        <NumberField
          id="cfg-lh"
          label="Line spacing"
          unit="×"
          min={0.8}
          max={2}
          step={0.05}
          value={template.lineHeight}
          disabled={disabled}
          onChange={(value) => {
            set({ lineHeight: value });
          }}
        />
        <NumberField
          id="cfg-border"
          label="Border thickness"
          unit="mm"
          min={0.1}
          max={1.5}
          step={0.05}
          value={template.borderMm}
          disabled={disabled}
          onChange={(value) => {
            set({ borderMm: value });
          }}
        />
        <NumberField
          id="cfg-start"
          label="Starting label position"
          unit="#"
          min={1}
          max={200}
          step={1}
          value={template.startPosition}
          disabled={disabled}
          onChange={(value) => {
            set({ startPosition: Math.round(value) });
          }}
        />

        <div className="space-y-2 sm:col-span-2">
          <label className="flex items-center gap-2 text-xs">
            <input
              type="checkbox"
              className="accent-primary"
              checked={template.showCollection}
              disabled={disabled}
              onChange={(event) => {
                set({ showCollection: event.target.checked });
              }}
            />
            Show collection code line
          </label>
          <label className="flex items-center gap-2 text-xs">
            <input
              type="checkbox"
              className="accent-primary"
              checked={template.showYear}
              disabled={disabled}
              onChange={(event) => {
                set({ showYear: event.target.checked });
              }}
            />
            Show publication year line
          </label>
        </div>

        <p className="text-xs text-muted-foreground sm:col-span-2">
          Font size auto-shrinks per sticker so text never overflows. Starting
          position lets you reuse a partly used sheet (row-by-row from
          top-left). Session layout changes are not saved until Save default.
        </p>
      </div>
    </section>
  );
}