"use client";

import { useCallback, useMemo, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ApiError } from "@/lib/api";
import { saveLabelColors } from "@/lib/labels/api";
import { gridSize, paperSize, sheetOrigin } from "@/lib/labels/layout";
import type { LabelRule, LabelTemplate } from "@/lib/labels/types";
import { Delete02Icon } from "@hugeicons/core-free-icons";
import { HugeiconsIcon } from "@hugeicons/react";

const GROUP_ORDER: LabelRule["group"][] = ["general", "master", "under"];

const COLOR_PRESET = "#FFC000";

export type LegendPanelProps = {
  rules: LabelRule[];
  canManage: boolean;
  onRulesSaved: (rules: LabelRule[]) => void;
};

function groupTitle(rules: LabelRule[], group: LabelRule["group"]): string {
  return (
    rules.find((rule) => rule.group === group)?.groupName ??
    {
      general: "General Library Collections",
      master: "Masteral Thesis",
      under: "Undergrad Thesis",
    }[group]
  );
}

export function LegendPrintPage({
  template,
  rules,
}: {
  template: LabelTemplate;
  rules: LabelRule[];
}) {
  const paper = paperSize(template);

  const blocks = GROUP_ORDER.map((group) => {
    const enabled = rules.filter((rule) => rule.group === group && rule.enabled);
    if (enabled.length === 0) {
      return null;
    }
    return (
      <div key={group} style={{ marginBottom: "8mm" }}>
        <div
          style={{
            font: '700 11pt Georgia, "Times New Roman", serif',
            marginBottom: "2mm",
            borderBottom: "0.4mm solid #000",
            paddingBottom: "1mm",
          }}
        >
          {groupTitle(rules, group)}
        </div>
        <table
          style={{
            borderCollapse: "collapse",
            width: "100%",
            font: '700 10pt Georgia, "Times New Roman", serif',
          }}
        >
          <tbody>
            {enabled.map((rule) => (
              <tr key={rule.id}>
                <td
                  style={{
                    border: "0.3mm solid #000",
                    padding: "1.2mm 3mm",
                  }}
                >
                  {rule.code}
                </td>
                <td
                  style={{
                    border: "0.3mm solid #000",
                    width: "30mm",
                    background: rule.color,
                  }}
                />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  });

  return (
    <div
      className="label-sheet"
      style={{
        width: `${paper.widthMm}mm`,
        height: `${paper.heightMm}mm`,
        background: "#fff",
        boxSizing: "border-box",
        padding: "20mm",
      }}
    >
      <div
        style={{
          font: '700 16pt Georgia, "Times New Roman", serif',
          marginBottom: "8mm",
        }}
      >
        Call Number Label Color Legend
      </div>
      {blocks}
    </div>
  );
}

export function LegendPanel({
  rules,
  canManage,
  onRulesSaved,
}: LegendPanelProps) {
  const [manageOpen, setManageOpen] = useState(false);
  const [draft, setDraft] = useState<LabelRule[]>([]);
  const [saveBusy, setSaveBusy] = useState(false);

  const openManage = useCallback(() => {
    setDraft(rules.map((rule) => ({ ...rule })));
    setManageOpen(true);
  }, [rules]);

  const updateDraftRule = useCallback(
    (id: string, patch: Partial<LabelRule>) => {
      setDraft((previous) =>
        previous.map((rule) => (rule.id === id ? { ...rule, ...patch } : rule)),
      );
    },
    [],
  );

  const addRule = useCallback(() => {
    setDraft((previous) => [
      ...previous,
      {
        id: crypto.randomUUID(),
        group: "general",
        groupName: groupTitle(previous, "general"),
        code: "NEW",
        displayName: "New code",
        color: COLOR_PRESET,
        enabled: true,
      },
    ]);
  }, []);

  const removeRule = useCallback((id: string) => {
    setDraft((previous) => previous.filter((rule) => rule.id !== id));
  }, []);

  const handleSave = useCallback(async () => {
    setSaveBusy(true);
    try {
      const saved = await saveLabelColors(draft);
      onRulesSaved(saved);
      setManageOpen(false);
      toast.success("Color mappings saved.");
    } catch (error) {
      if (error instanceof ApiError) {
        toast.error(error.detail?.message ?? error.message);
      } else {
        toast.error("Could not save color mappings.");
      }
    } finally {
      setSaveBusy(false);
    }
  }, [draft, onRulesSaved]);

  const grouped = useMemo(() => {
    return GROUP_ORDER.map((group) => ({
      group,
      title: groupTitle(rules, group),
      rules: rules.filter((rule) => rule.group === group),
    }));
  }, [rules]);

  return (
    <>
      <section
        className="rounded-lg border border-border bg-card"
        aria-label="Color legend"
      >
        <div className="flex items-center gap-2 border-b border-border px-4 py-3">
          <h2 className="text-sm font-semibold text-foreground">Color legend</h2>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="ml-auto"
            disabled={!canManage}
            title={
              canManage ? undefined : "Requires labels.manage_colors"
            }
            onClick={openManage}
          >
            Manage
          </Button>
        </div>
        <div className="p-4">
          <div className="overflow-hidden rounded-md border border-foreground">
            {grouped.map(({ group, title, rules: groupRules }, index) => (
              <div key={group}>
                <div
                  className="bg-muted/50 px-3 py-1.5 text-xs font-semibold uppercase tracking-wide"
                  style={index > 0 ? { borderTop: "1px solid #000" } : undefined}
                >
                  {title}
                </div>
                {groupRules.map((rule) => (
                  <div
                    key={rule.id}
                    className="flex items-center justify-between border-t border-foreground/20 px-3 py-1.5 text-xs"
                    style={{ opacity: rule.enabled ? 1 : 0.4 }}
                    title={`${rule.displayName} · ${rule.color}${
                      rule.enabled ? "" : " (disabled)"
                    }`}
                  >
                    <span className="font-mono font-semibold">{rule.code}</span>
                    <span
                      className="inline-block h-5 w-8 border border-foreground"
                      style={{ background: rule.color }}
                      aria-hidden
                    />
                  </div>
                ))}
              </div>
            ))}
          </div>
          <p className="mt-2 text-xs text-muted-foreground">
            The legend is not on the sticker sheet unless the legend page is
            included when you print.
          </p>
        </div>
      </section>

      <Dialog open={manageOpen} onOpenChange={setManageOpen}>
        <DialogContent className="max-h-[90vh] max-w-4xl overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Manage label colors</DialogTitle>
          </DialogHeader>
          <div className="overflow-x-auto rounded-md border border-border">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/40">
                <tr>
                  <th className="px-2 py-2 font-semibold">Code</th>
                  <th className="px-2 py-2 font-semibold">Display name</th>
                  <th className="px-2 py-2 font-semibold">Group</th>
                  <th className="px-2 py-2 font-semibold">Color</th>
                  <th className="px-2 py-2 text-center font-semibold">On</th>
                  <th className="px-2 py-2" />
                </tr>
              </thead>
              <tbody>
                {GROUP_ORDER.flatMap((group) => [
                  <tr key={`${group}-hdr`} className="bg-muted/30">
                    <td
                      colSpan={6}
                      className="px-2 py-1.5 text-[11px] font-bold uppercase tracking-wide"
                    >
                      {groupTitle(draft, group)}
                    </td>
                  </tr>,
                  ...draft
                    .filter((rule) => rule.group === group)
                    .map((rule) => (
                      <tr key={rule.id} className="border-t border-border/60">
                        <td className="px-2 py-1.5 align-top">
                          <Input
                            className="h-8 font-mono"
                            value={rule.code}
                            onChange={(event) => {
                              updateDraftRule(rule.id, {
                                code: event.target.value,
                              });
                            }}
                          />
                        </td>
                        <td className="px-2 py-1.5 align-top">
                          <Input
                            className="h-8"
                            value={rule.displayName}
                            onChange={(event) => {
                              updateDraftRule(rule.id, {
                                displayName: event.target.value,
                              });
                            }}
                          />
                        </td>
                        <td className="px-2 py-1.5 align-top">
                          <Select
                            value={rule.group}
                            onValueChange={(value) => {
                              const nextGroup = value as LabelRule["group"];
                              updateDraftRule(rule.id, {
                                group: nextGroup,
                                groupName: groupTitle(draft, nextGroup),
                              });
                            }}
                          >
                            <SelectTrigger className="h-8">
                              <SelectValue />
                            </SelectTrigger>
                            <SelectContent>
                              {GROUP_ORDER.map((groupKey) => (
                                <SelectItem key={groupKey} value={groupKey}>
                                  {groupTitle(draft, groupKey)}
                                </SelectItem>
                              ))}
                            </SelectContent>
                          </Select>
                        </td>
                        <td className="px-2 py-1.5 align-top">
                          <div className="flex items-center gap-2">
                            <input
                              type="color"
                              value={rule.color}
                              aria-label={`Color for ${rule.code}`}
                              className="h-8 w-10 cursor-pointer rounded border border-border"
                              onChange={(event) => {
                                updateDraftRule(rule.id, {
                                  color: event.target.value.toUpperCase(),
                                });
                              }}
                            />
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-8 px-2 text-[10px]"
                              onClick={() => {
                                updateDraftRule(rule.id, { color: COLOR_PRESET });
                              }}
                            >
                              {COLOR_PRESET}
                            </Button>
                          </div>
                        </td>
                        <td className="px-2 py-1.5 text-center align-top">
                          <input
                            type="checkbox"
                            className="accent-primary"
                            checked={rule.enabled}
                            aria-label={`Enable ${rule.code}`}
                            onChange={(event) => {
                              updateDraftRule(rule.id, {
                                enabled: event.target.checked,
                              });
                            }}
                          />
                        </td>
                        <td className="px-2 py-1.5 align-top">
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon-sm"
                            aria-label="Remove rule"
                            onClick={() => {
                              removeRule(rule.id);
                            }}
                          >
                            <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} />
                          </Button>
                        </td>
                      </tr>
                    )),
                ])}
              </tbody>
            </table>
          </div>
          <DialogFooter className="flex-col gap-2 sm:flex-row sm:justify-between">
            <Button type="button" variant="outline" onClick={addRule}>
              Add classification code
            </Button>
            <div className="flex gap-2">
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  setManageOpen(false);
                }}
              >
                Cancel
              </Button>
              <Button type="button" disabled={saveBusy} onClick={() => void handleSave()}>
                Save mappings
              </Button>
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

export function LabelTestSheet({ template }: { template: LabelTemplate }) {
  const paper = paperSize(template);
  const grid = gridSize(template);
  const origin = sheetOrigin(template);

  const caption = `PRINT TEST PAGE — grid ${template.columns}×${template.rows}, sticker ${template.stickerWidthMm}×${template.stickerHeightMm} mm — measure grid width: ${grid.widthMm.toFixed(1)} mm`;

  return (
    <div
      className="label-sheet"
      style={{
        width: `${paper.widthMm}mm`,
        height: `${paper.heightMm}mm`,
        background: "#fff",
        position: "relative",
        boxSizing: "border-box",
        overflow: "hidden",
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
        {Array.from({ length: template.columns * template.rows }, (_, index) => {
          const column = index % template.columns;
          const row = Math.floor(index / template.columns);
          const stepW = template.stickerWidthMm - template.borderMm;
          const stepH = template.stickerHeightMm - template.borderMm;
          return (
            <div
              key={index}
              style={{
                position: "absolute",
                left: `${column * stepW}mm`,
                top: `${row * stepH}mm`,
                width: `${template.stickerWidthMm}mm`,
                height: `${template.stickerHeightMm}mm`,
                boxSizing: "border-box",
                border: `${template.borderMm}mm dashed #000`,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                font: '700 9pt Arial, Helvetica, sans-serif',
                color: "#000",
              }}
            >
              <span
                style={{
                  position: "absolute",
                  left: "1mm",
                  top: "1mm",
                  fontSize: "6pt",
                }}
              >
                +
              </span>
              <span
                style={{
                  position: "absolute",
                  right: "1mm",
                  bottom: "1mm",
                  fontSize: "6pt",
                }}
              >
                +
              </span>
              {index + 1}
            </div>
          );
        })}
      </div>
      <div
        style={{
          position: "absolute",
          left: `${origin.leftMm}mm`,
          top: `${origin.topMm + grid.heightMm + 4}mm`,
          width: `${grid.widthMm}mm`,
          font: '600 7pt Arial, Helvetica, sans-serif',
          textAlign: "center",
          color: "#000",
        }}
      >
        {caption}
      </div>
    </div>
  );
}

export function setLabelPageSizeStyle(template: LabelTemplate): void {
  const paper = paperSize(template);
  let el = document.getElementById("label-page-size");
  if (!el) {
    el = document.createElement("style");
    el.id = "label-page-size";
    document.head.appendChild(el);
  }
  el.textContent = `@page { size: ${paper.widthMm}mm ${paper.heightMm}mm; margin: 0; }`;
}