"use client";

import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useState,
} from "react";

import type { DeskQueueEntry } from "@/components/labels/print-queue";
import {
  LabelTestSheet,
  LegendPrintPage,
  setLabelPageSizeStyle,
} from "@/components/labels/legend-panel";
import {
  expandStickerEntries,
  StickerSheet,
} from "@/components/labels/sticker-sheet";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { collectionCodeForLabel, formatCallNumber } from "@/lib/labels/format";
import { paperSize } from "@/lib/labels/layout";
import type { LabelRule, LabelTemplate } from "@/lib/labels/types";

const MM_TO_PX = 3.7795;
const PREVIEW_CHROME_PX = 200;

function fitPreviewScale(
  paper: { widthMm: number; heightMm: number },
  viewportWidth: number,
  viewportHeight: number,
): number {
  const maxWidth = Math.max(240, viewportWidth - 48);
  const maxHeight = Math.max(240, viewportHeight - PREVIEW_CHROME_PX);
  const pageWidth = paper.widthMm * MM_TO_PX;
  const pageHeight = paper.heightMm * MM_TO_PX;
  return Math.min(1, maxWidth / pageWidth, maxHeight / pageHeight);
}

export type PrintActionsHandle = {
  openPreviewAll: () => void;
  startPrint: () => void;
};

export type PrintActionsProps = {
  template: LabelTemplate;
  rules: LabelRule[];
  entries: DeskQueueEntry[];
  stickerCount: number;
  pageCount: number;
  layoutFits: boolean;
  canPrint: boolean;
  hasQueue: boolean;
  legendPage: boolean;
  onLegendPageChange: (value: boolean) => void;
  onPrintJob: (
    content: React.ReactNode,
    options: { audit: boolean },
  ) => Promise<void>;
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

function stickerWarningCount(
  template: LabelTemplate,
  rules: LabelRule[],
  entries: DeskQueueEntry[],
): number {
  const stickers = expandStickerEntries(entries);
  let count = 0;
  for (const sticker of stickers) {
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
    const rule = matchColorRule(rules, collectionCode);
    if (formatted.state === "missing" || rule === null) {
      count += 1;
    }
  }
  return count;
}

function buildLabelPages(
  template: LabelTemplate,
  rules: LabelRule[],
  entries: DeskQueueEntry[],
  totalPages: number,
  includeLegend: boolean,
): React.ReactNode {
  const pages: React.ReactNode[] = [];
  for (let pageIndex = 0; pageIndex < totalPages; pageIndex += 1) {
    pages.push(
      <StickerSheet
        key={`sheet-${pageIndex}`}
        template={template}
        rules={rules}
        entries={entries}
        pageIndex={pageIndex}
        mode="print"
      />,
    );
  }
  if (includeLegend) {
    pages.push(
      <LegendPrintPage
        key="legend"
        template={template}
        rules={rules}
      />,
    );
  }
  return <>{pages}</>;
}

export const PrintActions = forwardRef<PrintActionsHandle, PrintActionsProps>(
  function PrintActions(
    {
      template,
      rules,
      entries,
      stickerCount,
      pageCount,
      layoutFits,
      canPrint,
      hasQueue,
      legendPage,
      onLegendPageChange,
      onPrintJob,
    },
    ref,
  ) {
    const [confirmOpen, setConfirmOpen] = useState(false);
    const [previewOpen, setPreviewOpen] = useState(false);
    const [printBusy, setPrintBusy] = useState(false);

    const warningCount = useMemo(
      () => stickerWarningCount(template, rules, entries),
      [template, rules, entries],
    );

    const runBrowserPrint = useCallback(
      async (content: React.ReactNode, audit: boolean) => {
        setPrintBusy(true);
        try {
          setLabelPageSizeStyle(template);
          try {
            await onPrintJob(content, { audit });
          } catch {
            return;
          }
          window.print();
        } finally {
          setPrintBusy(false);
        }
      },
      [onPrintJob, template],
    );

    const startPrint = useCallback(() => {
      if (!canPrint || !hasQueue) {
        return;
      }
      setConfirmOpen(true);
    }, [canPrint, hasQueue]);

    const openPreviewAll = useCallback(() => {
      if (!hasQueue) {
        return;
      }
      setPreviewOpen(true);
    }, [hasQueue]);

    useImperativeHandle(ref, () => ({ openPreviewAll, startPrint }), [
      openPreviewAll,
      startPrint,
    ]);

    const previewPages = useMemo(() => {
      if (!hasQueue) {
        return [];
      }
      const nodes: React.ReactNode[] = [];
      for (let pageIndex = 0; pageIndex < pageCount; pageIndex += 1) {
        nodes.push(
          <StickerSheet
            key={`preview-${pageIndex}`}
            template={template}
            rules={rules}
            entries={entries}
            pageIndex={pageIndex}
            mode="preview"
          />,
        );
      }
      if (legendPage) {
        nodes.push(
          <LegendPrintPage
            key="preview-legend"
            template={template}
            rules={rules}
          />,
        );
      }
      return nodes;
    }, [
      entries,
      hasQueue,
      legendPage,
      pageCount,
      rules,
      template,
    ]);

    const previewPaper = useMemo(() => paperSize(template), [template]);
    const [previewScale, setPreviewScale] = useState(() =>
      fitPreviewScale(
        previewPaper,
        typeof window === "undefined" ? 1280 : window.innerWidth,
        typeof window === "undefined" ? 800 : window.innerHeight,
      ),
    );

    useEffect(() => {
      if (!previewOpen) {
        return;
      }
      const update = () => {
        setPreviewScale(
          fitPreviewScale(
            previewPaper,
            window.innerWidth,
            window.innerHeight,
          ),
        );
      };
      update();
      window.addEventListener("resize", update);
      return () => window.removeEventListener("resize", update);
    }, [previewOpen, previewPaper]);

    return (
      <>
        <section
          className="rounded-lg border border-border bg-card"
          aria-label="Print actions"
        >
          <div className="border-b border-border px-4 py-3">
            <h2 className="text-sm font-semibold text-foreground">Print</h2>
          </div>
          <div className="space-y-3 p-4">
            <label className="flex items-center gap-2 text-xs">
              <input
                type="checkbox"
                className="accent-primary"
                checked={legendPage}
                disabled={!canPrint}
                onChange={(event) => {
                  onLegendPageChange(event.target.checked);
                }}
              />
              Include a separate legend page when printing
            </label>

            <div className="grid grid-cols-2 gap-2">
              <Button
                type="button"
                variant="outline"
                disabled={!canPrint || printBusy}
                onClick={() => {
                  void runBrowserPrint(
                    <LabelTestSheet template={template} />,
                    false,
                  );
                }}
              >
                Print test page
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={!hasQueue}
                onClick={openPreviewAll}
              >
                Preview all pages
              </Button>
            </div>

            <Button
              type="button"
              className="w-full"
              disabled={!canPrint || !hasQueue || printBusy}
              onClick={startPrint}
            >
              Print {stickerCount} label{stickerCount === 1 ? "" : "s"} ·{" "}
              {pageCount} page{pageCount === 1 ? "" : "s"}
              {legendPage ? " + legend" : ""}
            </Button>

            {!canPrint ? (
              <p className="text-xs text-destructive">
                Your role does not include labels.print.
              </p>
            ) : null}

            <div className="rounded-lg border border-amber-200/80 bg-amber-50/80 p-2.5 text-[11px] leading-relaxed text-amber-950">
              <span className="font-semibold">Printer settings:</span> enable{" "}
              <span className="italic">Background graphics</span>, scale{" "}
              <span className="italic">100% / Actual size</span>, margins{" "}
              <span className="italic">None</span>, paper{" "}
              <span className="font-medium">{template.paper}</span>. Run a test
              page on plain paper first and hold it against a sticker sheet to
              check alignment.
            </div>
          </div>
        </section>

        <Dialog open={confirmOpen} onOpenChange={setConfirmOpen}>
          <DialogContent className="sm:max-w-lg">
            <DialogHeader>
              <DialogTitle>Before you print</DialogTitle>
            </DialogHeader>
            <p className="text-sm text-muted-foreground">
              {stickerCount} sticker{stickerCount === 1 ? "" : "s"} on{" "}
              {pageCount} page{pageCount === 1 ? "" : "s"} · {template.paper}{" "}
              {template.orientation}
            </p>

            {stickerCount > 40 ? (
              <div className="rounded-lg border border-amber-300/70 bg-amber-50 p-3 text-sm text-amber-950">
                <span className="font-semibold">Large batch.</span> This will use{" "}
                {pageCount} sticker sheets. Please confirm before continuing.
              </div>
            ) : null}

            {!layoutFits ? (
              <div className="rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive">
                The current layout is larger than the paper. Stickers may be cut
                off.
              </div>
            ) : null}

            {warningCount > 0 ? (
              <div className="rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive">
                {warningCount} sticker{warningCount === 1 ? " has" : "s have"}{" "}
                warnings (unmapped color or missing call number).
              </div>
            ) : null}

            <ul className="space-y-2 text-sm text-foreground/80">
              <li>
                Turn on <span className="font-semibold">Background graphics</span>{" "}
                so the color strips print.
              </li>
              <li>
                Set scale to{" "}
                <span className="font-semibold">100% / Actual size</span> — not
                “Fit to page”.
              </li>
              <li>
                Set margins to <span className="font-semibold">None</span> and
                choose paper{" "}
                <span className="font-semibold">{template.paper}</span>.
              </li>
              <li>Load sticker sheets with the correct side facing the printer.</li>
            </ul>

            <DialogFooter className="gap-2 sm:justify-end">
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  setConfirmOpen(false);
                }}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={!canPrint}
                onClick={() => {
                  setConfirmOpen(false);
                  void runBrowserPrint(
                    <LabelTestSheet template={template} />,
                    false,
                  );
                }}
              >
                Print test page first
              </Button>
              <Button
                type="button"
                disabled={printBusy}
                onClick={() => {
                  setConfirmOpen(false);
                  void runBrowserPrint(
                    buildLabelPages(
                      template,
                      rules,
                      entries,
                      pageCount,
                      legendPage,
                    ),
                    true,
                  );
                }}
              >
                Print now
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        <Dialog open={previewOpen} onOpenChange={setPreviewOpen}>
          <DialogContent className="flex w-max max-h-[calc(100dvh-1.5rem)] max-w-[calc(100vw-1.5rem)] flex-col gap-3 overflow-y-auto sm:max-w-[calc(100vw-1.5rem)]">
            <DialogHeader>
              <DialogTitle>Print preview</DialogTitle>
            </DialogHeader>
            <p className="text-xs text-muted-foreground">
              {previewPages.length} page{previewPages.length === 1 ? "" : "s"} ·{" "}
              {template.paper} {template.orientation} · actual positions, scaled
              to fit
            </p>
            <div className="space-y-4 rounded-lg bg-muted/50 p-4">
              {previewPages.map((page, index) => (
                <div
                  key={index}
                  className="relative mx-auto"
                  style={{
                    width: `${previewPaper.widthMm * MM_TO_PX * previewScale}px`,
                    height: `${previewPaper.heightMm * MM_TO_PX * previewScale}px`,
                  }}
                >
                  <div
                    className="absolute left-0 top-0 shadow-md"
                    style={{
                      transform: `scale(${previewScale})`,
                      transformOrigin: "top left",
                    }}
                  >
                    {page}
                  </div>
                  <span className="absolute left-0 top-0 rounded-b bg-primary px-1.5 py-0.5 text-[10px] text-primary-foreground">
                    {index + 1}
                  </span>
                </div>
              ))}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setPreviewOpen(false)}>
                Close
              </Button>
              <Button
                type="button"
                disabled={!canPrint}
                onClick={() => {
                  setPreviewOpen(false);
                  startPrint();
                }}
              >
                Print
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </>
    );
  },
);