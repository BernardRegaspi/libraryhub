"use client";

import { useEffect, useState } from "react";

import type { LabelQueueEntry } from "@/components/labels/item-table";
import {
  StickerSheet,
  type StickerSheetEntry,
} from "@/components/labels/sticker-sheet";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { collectionCodeForLabel, formatCallNumber } from "@/lib/labels/format";
import type { LabelRule, LabelTemplate } from "@/lib/labels/types";
import {
  ArrowDown01Icon,
  ArrowUp01Icon,
  Delete02Icon,
  PencilEdit02Icon,
} from "@hugeicons/core-free-icons";
import { HugeiconsIcon } from "@hugeicons/react";

export type DeskQueueEntry = LabelQueueEntry & { missing?: boolean };

export type PrintQueueProps = {
  template: LabelTemplate;
  rules: LabelRule[];
  orderedIds: number[];
  entries: Map<number, DeskQueueEntry>;
  readOnly?: boolean;
  onMoveUp: (itemId: number) => void;
  onMoveDown: (itemId: number) => void;
  onQuantityChange: (itemId: number, quantity: number) => void;
  onApplyOverride: (itemId: number, override: string) => void;
  onRevertOverride: (itemId: number) => void;
  onRemove: (itemId: number) => void;
};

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

function queueLinePreview(
  entry: DeskQueueEntry,
  template: LabelTemplate,
  rules: LabelRule[],
): string[] {
  return formatCallNumber({
    callNumber: entry.item.callNumber,
    collectionCode: collectionCodeForLabel(
      entry.item.callNumber,
      entry.item.collectionCode,
      rules,
    ),
    override: entry.override,
    showCollection: template.showCollection,
    showYear: template.showYear,
  }).lines;
}

function EditStickerDialog({
  open,
  entry,
  template,
  rules,
  onOpenChange,
  onApply,
  onRevert,
}: {
  open: boolean;
  entry: DeskQueueEntry | null;
  template: LabelTemplate;
  rules: LabelRule[];
  onOpenChange: (open: boolean) => void;
  onApply: (text: string) => void;
  onRevert: () => void;
}) {
  const [draft, setDraft] = useState("");

  useEffect(() => {
    if (open && entry) {
      setDraft(entry.override ?? entry.item.callNumber ?? "");
    }
  }, [open, entry]);

  if (!entry) {
    return null;
  }

  const previewEntry: StickerSheetEntry = {
    item: entry.item,
    quantity: 1,
    override: draft,
    missing: entry.missing,
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Edit label text</DialogTitle>
        </DialogHeader>
        <div className="flex flex-col gap-4">
          <div
            className="overflow-auto rounded-md border border-border bg-muted/30 p-3"
            style={{ maxHeight: "220px" }}
          >
            <div className="origin-top-left" style={{ transform: "scale(0.55)" }}>
              <StickerSheet
                template={template}
                rules={rules}
                entries={[previewEntry]}
                pageIndex={0}
                mode="preview"
              />
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="label-override-text">One component per line</Label>
            <Textarea
              id="label-override-text"
              rows={5}
              value={draft}
              onChange={(event) => {
                setDraft(event.target.value);
              }}
            />
          </div>
          <p className="text-xs text-muted-foreground">
            This changes the sticker only. The Koha record is not modified.
          </p>
        </div>
        <DialogFooter className="flex-col gap-2 sm:flex-row sm:justify-between">
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              onRevert();
              onOpenChange(false);
            }}
          >
            Revert to Koha call number
          </Button>
          <div className="flex gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                onOpenChange(false);
              }}
            >
              Cancel
            </Button>
            <Button
              type="button"
              onClick={() => {
                onApply(draft);
                onOpenChange(false);
              }}
            >
              Apply
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function PrintQueue({
  template,
  rules,
  orderedIds,
  entries,
  readOnly = false,
  onMoveUp,
  onMoveDown,
  onQuantityChange,
  onApplyOverride,
  onRevertOverride,
  onRemove,
}: PrintQueueProps) {
  const [editingId, setEditingId] = useState<number | null>(null);
  const editingEntry =
    editingId !== null ? (entries.get(editingId) ?? null) : null;

  const visibleIds = orderedIds.filter((id) => entries.has(id));

  if (visibleIds.length === 0) {
    return null;
  }

  return (
    <>
      <ul className="flex flex-col divide-y divide-border">
        {visibleIds.map((itemId, index) => {
          const entry = entries.get(itemId);
          if (!entry) {
            return null;
          }
          const collectionCode = collectionCodeForLabel(
            entry.item.callNumber,
            entry.item.collectionCode,
            rules,
          );
          const lines = queueLinePreview(entry, template, rules);
          const colorRule = matchColorRule(rules, collectionCode);
          return (
            <li
              key={itemId}
              className="flex flex-wrap items-start gap-3 px-4 py-3"
            >
              <span
                className="mt-0.5 inline-block size-4 shrink-0 border border-border"
                style={{
                  background: colorRule
                    ? colorRule.color
                    : "repeating-linear-gradient(45deg, #fff 0 1.2mm, #b8b8b8 1.2mm 2.4mm)",
                }}
                aria-hidden
              />
              <div className="min-w-0 flex-1">
                <div className="font-mono text-sm font-semibold">
                  {lines.map((line, lineIndex) => (
                    <div key={`${lineIndex}-${line}`}>{line}</div>
                  ))}
                </div>
                <p className="truncate text-sm text-muted-foreground">
                  {entry.item.title ?? "—"}
                </p>
                {entry.missing ? (
                  <p className="text-xs text-destructive">
                    This item is no longer in Koha.
                  </p>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center gap-1">
                <Label className="sr-only" htmlFor={`qty-${itemId}`}>
                  Quantity
                </Label>
                <Input
                  id={`qty-${itemId}`}
                  type="number"
                  min={1}
                  max={99}
                  className="h-8 w-14"
                  disabled={readOnly}
                  value={entry.quantity}
                  onChange={(event) => {
                    const raw = Number.parseInt(event.target.value, 10);
                    if (Number.isNaN(raw)) {
                      return;
                    }
                    onQuantityChange(itemId, raw);
                  }}
                />
                <Button
                  type="button"
                  variant="outline"
                  size="icon-sm"
                  disabled={readOnly || index === 0}
                  aria-label="Move up"
                  onClick={() => {
                    onMoveUp(itemId);
                  }}
                >
                  <HugeiconsIcon icon={ArrowUp01Icon} strokeWidth={2} />
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="icon-sm"
                  disabled={readOnly || index === visibleIds.length - 1}
                  aria-label="Move down"
                  onClick={() => {
                    onMoveDown(itemId);
                  }}
                >
                  <HugeiconsIcon icon={ArrowDown01Icon} strokeWidth={2} />
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="icon-sm"
                  disabled={readOnly}
                  aria-label="Edit label text"
                  onClick={() => {
                    setEditingId(itemId);
                  }}
                >
                  <HugeiconsIcon icon={PencilEdit02Icon} strokeWidth={2} />
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="icon-sm"
                  disabled={readOnly}
                  aria-label="Remove from queue"
                  onClick={() => {
                    onRemove(itemId);
                  }}
                >
                  <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} />
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
      <EditStickerDialog
        open={editingId !== null}
        entry={editingEntry}
        template={template}
        rules={rules}
        onOpenChange={(open) => {
          if (!open) {
            setEditingId(null);
          }
        }}
        onApply={(text) => {
          if (editingId !== null) {
            onApplyOverride(editingId, text);
          }
        }}
        onRevert={() => {
          if (editingId !== null) {
            onRevertOverride(editingId);
          }
        }}
      />
    </>
  );
}