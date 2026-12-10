"use client";

import { useEffect, useMemo, useState } from "react";

import { CatalogPagination } from "@/components/catalog/catalog-pagination";
import type { LabelQueueEntry } from "@/components/labels/item-table";
import {
  StickerPreview,
  type StickerSheetEntry,
} from "@/components/labels/sticker-sheet";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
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

const QUEUE_PAGE_SIZE = 10;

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

function stickerDraft(
  entry: DeskQueueEntry,
  template: LabelTemplate,
  rules: LabelRule[],
): string {
  const override = (entry.override ?? "").trim();
  if (override !== "") {
    return entry.override ?? "";
  }
  return formatCallNumber({
    callNumber: entry.item.callNumber,
    collectionCode: collectionCodeForLabel(
      entry.item.callNumber,
      entry.item.collectionCode,
      rules,
    ),
    override: null,
    showCollection: template.showCollection,
    showYear: template.showYear,
  }).lines.join("\n");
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
      setDraft(stickerDraft(entry, template, rules));
    }
  }, [open, entry, template, rules]);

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
      <DialogContent className="overflow-hidden sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Edit label text</DialogTitle>
          <DialogDescription>
            This changes the sticker only. The Koha record is not modified.
          </DialogDescription>
        </DialogHeader>
        <div className="flex justify-center rounded-lg bg-muted p-4">
          <StickerPreview
            template={template}
            rules={rules}
            entry={previewEntry}
          />
        </div>
        <Field>
          <FieldLabel htmlFor="label-override-text">
            One component per line
          </FieldLabel>
          <Textarea
            id="label-override-text"
            rows={4}
            className="field-sizing-fixed font-mono"
            value={draft}
            onChange={(event) => {
              setDraft(event.target.value);
            }}
          />
          <FieldDescription>
            Each line is one row on the sticker.
          </FieldDescription>
        </Field>
        <DialogFooter className="sm:justify-between">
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
  const [page, setPage] = useState(1);
  const editingEntry =
    editingId !== null ? (entries.get(editingId) ?? null) : null;

  const visibleIds = orderedIds.filter((id) => entries.has(id));
  const pageCount = Math.max(1, Math.ceil(visibleIds.length / QUEUE_PAGE_SIZE));
  const currentPage = Math.min(page, pageCount);
  const pageIds = useMemo(() => {
    const start = (currentPage - 1) * QUEUE_PAGE_SIZE;
    return visibleIds.slice(start, start + QUEUE_PAGE_SIZE);
  }, [currentPage, visibleIds]);

  useEffect(() => {
    if (page > pageCount) {
      setPage(pageCount);
    }
  }, [page, pageCount]);

  if (visibleIds.length === 0) {
    return null;
  }

  return (
    <>
      <Table>
        <TableHeader>
          <TableRow className="bg-muted/40 hover:bg-muted/40">
            <TableHead className="w-8" />
            <TableHead>Call number</TableHead>
            <TableHead>Title</TableHead>
            <TableHead className="w-16">Qty</TableHead>
            <TableHead className="w-[9.5rem]">Actions</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {pageIds.map((itemId, pageIndex) => {
          const entry = entries.get(itemId);
          if (!entry) {
            return null;
          }
            const index = (currentPage - 1) * QUEUE_PAGE_SIZE + pageIndex;
            const collectionCode = collectionCodeForLabel(
            entry.item.callNumber,
            entry.item.collectionCode,
            rules,
          );
          const lines = queueLinePreview(entry, template, rules);
          const colorRule = matchColorRule(rules, collectionCode);
          return (
            <TableRow key={itemId}>
              <TableCell>
                <span
                  className="inline-block size-3.5 shrink-0 border border-border"
                  style={{
                    background: colorRule
                    ? colorRule.color
                    : "repeating-linear-gradient(45deg, #fff 0 1.2mm, #b8b8b8 1.2mm 2.4mm)",
                  }}
                  aria-hidden
                />
              </TableCell>
              <TableCell className="max-w-[16rem] font-mono">
                {lines.join(" ")}
                {entry.missing ? (
                  <span className="ml-2 text-destructive">Missing</span>
                ) : null}
              </TableCell>
              <TableCell className="max-w-[22rem] truncate">
                {entry.item.title ?? "—"}
              </TableCell>
              <TableCell>
                <Label className="sr-only" htmlFor={`qty-${itemId}`}>
                  Quantity
                </Label>
                <Input
                  id={`qty-${itemId}`}
                  type="number"
                  min={1}
                  max={99}
                  className="h-7 w-14"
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
              </TableCell>
              <TableCell>
                <div className="flex items-center gap-1">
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
                </TableCell>
              </TableRow>
          );
        })}
        </TableBody>
      </Table>
      {visibleIds.length > QUEUE_PAGE_SIZE ? (
        <div className="border-t border-border px-2 py-2">
          <CatalogPagination
            page={currentPage}
            total={visibleIds.length}
            perPage={QUEUE_PAGE_SIZE}
            hasNext={currentPage * QUEUE_PAGE_SIZE < visibleIds.length}
            onPage={setPage}
          />
        </div>
      ) : null}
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