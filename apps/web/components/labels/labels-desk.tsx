"use client";

import "@fontsource/playfair-display/700.css";
import "@/app/(app)/labels/labels.css";

import {
  useCallback,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { createPortal } from "react-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { ItemTable } from "@/components/labels/item-table";
import { LegendPanel } from "@/components/labels/legend-panel";
import { PrintConfig } from "@/components/labels/print-config";
import {
  PrintActions,
  type PrintActionsHandle,
} from "@/components/labels/print-actions";
import {
  PrintQueue,
  type DeskQueueEntry,
} from "@/components/labels/print-queue";
import {
  expandStickerEntries,
  StickerSheet,
} from "@/components/labels/sticker-sheet";
import { ModuleFrame } from "@/components/layout/module-frame";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api";
import {
  fetchLabelConfig,
  fetchLabelItems,
  recordLabelPrint,
  resolveLabelItems,
  saveLabelTemplate,
  type LabelItemsQueryParams,
} from "@/lib/labels/api";
import {
  gridSize,
  pageCount,
  paperSize,
  sheetOrigin,
} from "@/lib/labels/layout";
import type { LabelItem, LabelRule, LabelTemplate } from "@/lib/labels/types";

const MM_TO_PX = 3.7795;
const ZOOM_MIN = 0.3;
const ZOOM_MAX = 2.5;
const SELECT_ALL_CAP = 200;

type LabelsDeskProps = {
  permissions: string[];
  departmentId: string | null;
  canSelectAll: boolean;
};

function clampZoom(value: number): number {
  return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, value));
}

function clampQuantity(value: number): number {
  return Math.min(99, Math.max(1, Math.floor(value)));
}

function copyTemplate(template: LabelTemplate): LabelTemplate {
  return { ...template };
}

function subscribePrintHost(): () => void {
  return () => {};
}

function getPrintHostSnapshot(): HTMLElement | null {
  return document.body;
}

function getPrintHostServerSnapshot(): null {
  return null;
}

export function LabelsDesk({
  permissions,
  departmentId,
}: LabelsDeskProps) {
  const [selected, setSelected] = useState<Map<number, DeskQueueEntry>>(
    () => new Map(),
  );
  const [order, setOrder] = useState<number[]>([]);
  const [previewPage, setPreviewPage] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [selectAllBusy, setSelectAllBusy] = useState(false);
  const [refreshBusy, setRefreshBusy] = useState(false);
  const previewPaneRef = useRef<HTMLDivElement>(null);
  const printActionsRef = useRef<PrintActionsHandle>(null);
  const [sessionTemplate, setSessionTemplate] = useState<LabelTemplate | null>(
    null,
  );
  const [legendRules, setLegendRules] = useState<LabelRule[] | null>(null);
  const [legendPage, setLegendPage] = useState(false);
  const [printRoot, setPrintRoot] = useState<React.ReactNode>(null);
  const printHost = useSyncExternalStore(
    subscribePrintHost,
    getPrintHostSnapshot,
    getPrintHostServerSnapshot,
  );
  const printRootReadyRef = useRef<null | (() => void)>(null);
  const [saveTemplateBusy, setSaveTemplateBusy] = useState(false);
  const [itemsQueryParams, setItemsQueryParams] =
    useState<LabelItemsQueryParams | null>(null);

  useLayoutEffect(() => {
    if (printRootReadyRef.current === null) {
      return;
    }
    const ready = printRootReadyRef.current;
    printRootReadyRef.current = null;
    ready();
  }, [printRoot]);

  const canPrint = permissions.includes("labels.print");
  const canBuildQueue = canPrint;
  const canManageColors = permissions.includes("labels.manage_colors");
  const canManageTemplates = permissions.includes("labels.manage_templates");

  const queryClient = useQueryClient();

  const configQuery = useQuery({
    queryKey: ["labels", "config"],
    queryFn: fetchLabelConfig,
  });

  const templateFromConfig = configQuery.data?.template;
  const configTemplate = useMemo(
    () => (templateFromConfig ? copyTemplate(templateFromConfig) : null),
    [templateFromConfig],
  );

  const template = sessionTemplate ?? configTemplate;
  const legend = legendRules ?? configQuery.data?.legend ?? [];

  const queueEntries = useMemo(() => {
    return order
      .filter((id) => selected.has(id))
      .map((id) => selected.get(id)!);
  }, [order, selected]);

  const stickerCount = useMemo(
    () => expandStickerEntries(queueEntries).length,
    [queueEntries],
  );

  const pages = template ? pageCount(stickerCount, template) : 1;
  const maxPreviewPage = Math.max(0, pages - 1);
  const safePreviewPage = Math.min(previewPage, maxPreviewPage);

  const scrollToItems = useCallback(() => {
    document
      .getElementById("label-items")
      ?.scrollIntoView({ behavior: "smooth" });
  }, []);

  const onToggle = useCallback((item: LabelItem, checked: boolean) => {
    if (checked) {
      setSelected((previous) => {
        if (previous.has(item.itemId)) {
          return previous;
        }
        if (previous.size >= SELECT_ALL_CAP) {
          toast.message("200 items selected.");
          return previous;
        }
        const next = new Map(previous);
        next.set(item.itemId, { item, quantity: 1, override: null });
        return next;
      });
      setOrder((previous) => {
        if (previous.includes(item.itemId) || previous.length >= SELECT_ALL_CAP) {
          return previous;
        }
        return [...previous, item.itemId];
      });
    } else {
      setSelected((previous) => {
        const next = new Map(previous);
        next.delete(item.itemId);
        return next;
      });
      setOrder((previous) => previous.filter((id) => id !== item.itemId));
    }
  }, []);

  const onSelectPage = useCallback((items: LabelItem[], checked: boolean) => {
    if (checked) {
      let capped = false;
      setSelected((previous) => {
        const next = new Map(previous);
        for (const item of items) {
          if (next.has(item.itemId)) {
            continue;
          }
          if (next.size >= SELECT_ALL_CAP) {
            capped = true;
            break;
          }
          next.set(item.itemId, { item, quantity: 1, override: null });
        }
        if (capped) {
          toast.message("200 items selected.");
        }
        return next;
      });
      setOrder((previous) => {
        const merged = [...previous];
        for (const item of items) {
          if (merged.length >= SELECT_ALL_CAP) {
            break;
          }
          if (!merged.includes(item.itemId)) {
            merged.push(item.itemId);
          }
        }
        return merged;
      });
    } else {
      const ids = new Set(items.map((item) => item.itemId));
      setSelected((previous) => {
        const next = new Map(previous);
        for (const item of items) {
          next.delete(item.itemId);
        }
        return next;
      });
      setOrder((previous) => previous.filter((id) => !ids.has(id)));
    }
  }, []);

  const handleClearSelection = useCallback(() => {
    setSelected(new Map());
    setOrder([]);
    setPreviewPage(0);
  }, []);

  const handleSelectAll = useCallback(async () => {
    if (!itemsQueryParams || selectAllBusy) {
      return;
    }
    setSelectAllBusy(true);
    try {
      let page = 1;
      let total = 0;
      const toAdd: DeskQueueEntry[] = [];
      const idsToAppend: number[] = [];
      const seen = new Set(selected.keys());
      let queueTotal = selected.size;

      while (queueTotal < SELECT_ALL_CAP) {
        const result = await fetchLabelItems({
          ...itemsQueryParams,
          page,
        });
        total = result.total;
        if (result.items.length === 0) {
          break;
        }
        for (const item of result.items) {
          if (queueTotal >= SELECT_ALL_CAP) {
            break;
          }
          if (!seen.has(item.itemId)) {
            toAdd.push({ item, quantity: 1, override: null });
            idsToAppend.push(item.itemId);
            seen.add(item.itemId);
            queueTotal += 1;
          }
        }
        if (page * result.perPage >= total) {
          break;
        }
        page += 1;
      }

      if (toAdd.length === 0 && queueTotal >= SELECT_ALL_CAP && total === 0) {
        const firstPage = await fetchLabelItems({
          ...itemsQueryParams,
          page: 1,
        });
        total = firstPage.total;
      }

      if (toAdd.length > 0) {
        setSelected((previous) => {
          const next = new Map(previous);
          for (const entry of toAdd) {
            next.set(entry.item.itemId, entry);
          }
          return next;
        });
        setOrder((previous) => {
          const merged = [...previous];
          for (const id of idsToAppend) {
            if (!merged.includes(id)) {
              merged.push(id);
            }
          }
          return merged;
        });
      }

      if (queueTotal >= SELECT_ALL_CAP && total > SELECT_ALL_CAP) {
        toast.message(
          `200 items selected. ${total - SELECT_ALL_CAP} more match this search.`,
        );
      }
    } catch {
      toast.error("Could not select items. Try again.");
    } finally {
      setSelectAllBusy(false);
    }
  }, [itemsQueryParams, selectAllBusy, selected]);

  const handleRefresh = useCallback(async () => {
    const ids = order
      .filter((id) => selected.has(id))
      .slice(0, SELECT_ALL_CAP);
    if (ids.length === 0 || refreshBusy) {
      return;
    }
    setRefreshBusy(true);
    try {
      const { items, missingIds } = await resolveLabelItems(ids);
      const updated = new Map(items.map((item) => [item.itemId, item]));
      const missing = new Set(missingIds);
      setSelected((previous) => {
        const next = new Map(previous);
        for (const id of ids) {
          const entry = next.get(id);
          if (!entry) {
            continue;
          }
          const fresh = updated.get(id);
          if (fresh) {
            next.set(id, {
              ...entry,
              item: fresh,
              missing: false,
            });
          } else if (missing.has(id)) {
            next.set(id, { ...entry, missing: true });
          }
        }
        return next;
      });
    } catch {
      toast.error("Could not refresh items from Koha. Try again.");
    } finally {
      setRefreshBusy(false);
    }
  }, [order, selected, refreshBusy]);

  const handleFitZoom = useCallback(() => {
    const pane = previewPaneRef.current;
    if (!template || !pane) {
      return;
    }
    const paper = paperSize(template);
    const start = safePreviewPage - (safePreviewPage % 2);
    const columns = Math.min(2, Math.max(1, pages - start));
    const style = getComputedStyle(pane);
    const pad =
      parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
    const gap = columns > 1 ? 16 : 0;
    const available = Math.max(1, pane.clientWidth - pad - gap);
    const next = available / (paper.widthMm * MM_TO_PX * columns);
    setZoom(clampZoom(next));
  }, [template, safePreviewPage, pages]);

  const handleMoveUp = useCallback((itemId: number) => {
    setOrder((previous) => {
      const index = previous.indexOf(itemId);
      if (index <= 0) {
        return previous;
      }
      const next = [...previous];
      const swap = next[index - 1]!;
      next[index - 1] = itemId;
      next[index] = swap;
      return next;
    });
  }, []);

  const handleMoveDown = useCallback((itemId: number) => {
    setOrder((previous) => {
      const index = previous.indexOf(itemId);
      if (index < 0 || index >= previous.length - 1) {
        return previous;
      }
      const next = [...previous];
      const swap = next[index + 1]!;
      next[index + 1] = itemId;
      next[index] = swap;
      return next;
    });
  }, []);

  const handleQuantityChange = useCallback((itemId: number, quantity: number) => {
    const clamped = clampQuantity(quantity);
    setSelected((previous) => {
      const entry = previous.get(itemId);
      if (!entry) {
        return previous;
      }
      const next = new Map(previous);
      next.set(itemId, { ...entry, quantity: clamped });
      return next;
    });
  }, []);

  const handleApplyOverride = useCallback((itemId: number, override: string) => {
    setSelected((previous) => {
      const entry = previous.get(itemId);
      if (!entry) {
        return previous;
      }
      const next = new Map(previous);
      next.set(itemId, { ...entry, override });
      return next;
    });
  }, []);

  const handleRevertOverride = useCallback((itemId: number) => {
    setSelected((previous) => {
      const entry = previous.get(itemId);
      if (!entry) {
        return previous;
      }
      const next = new Map(previous);
      next.set(itemId, { ...entry, override: null });
      return next;
    });
  }, []);

  const handleRemove = useCallback((itemId: number) => {
    setSelected((previous) => {
      const next = new Map(previous);
      next.delete(itemId);
      return next;
    });
    setOrder((previous) => previous.filter((id) => id !== itemId));
  }, []);

  const layoutWarnings = useMemo(() => {
    if (!template) {
      return [];
    }
    const warnings: string[] = [];
    const origin = sheetOrigin(template);
    const grid = gridSize(template);
    const paper = paperSize(template);
    if (!origin.fits) {
      warnings.push(
        `Layout exceeds the paper. Grid is ${grid.widthMm.toFixed(1)}×${grid.heightMm.toFixed(1)} mm on a ${paper.widthMm}×${paper.heightMm} mm page.`,
      );
    }
    if (template.upperHeightMm >= template.stickerHeightMm - 1) {
      warnings.push("Upper section leaves no room for the color strip.");
    }
    return warnings;
  }, [template]);

  const hasQueue = queueEntries.length > 0;
  const paperDims = template ? paperSize(template) : null;
  const scaledWidthPx = paperDims ? paperDims.widthMm * MM_TO_PX * zoom : 0;
  const scaledHeightPx = paperDims ? paperDims.heightMm * MM_TO_PX * zoom : 0;
  const spreadStart = safePreviewPage - (safePreviewPage % 2);
  const spreadIndexes = Array.from(
    { length: Math.min(2, Math.max(0, pages - spreadStart)) },
    (_, offset) => spreadStart + offset,
  );
  const spreadEnd = spreadIndexes[spreadIndexes.length - 1] ?? spreadStart;
  const previewPageLabel =
    spreadIndexes.length > 1
      ? `Pages ${spreadStart + 1}–${spreadEnd + 1} of ${pages}`
      : `Page ${spreadStart + 1} of ${pages}`;

  const configReady = configQuery.isSuccess && template != null;
  const layoutFits = template ? sheetOrigin(template).fits : true;

  const handleResetLayout = useCallback(() => {
    if (!configTemplate || !canPrint) {
      return;
    }
    setSessionTemplate(null);
    toast.message("Layout reset to the saved organization template.");
  }, [canPrint, configTemplate]);

  const handleSaveTemplate = useCallback(async () => {
    if (!template || !canManageTemplates) {
      return;
    }
    setSaveTemplateBusy(true);
    try {
      const saved = await saveLabelTemplate(template);
      const next = copyTemplate(saved);
      setSessionTemplate({ ...next, startPosition: template.startPosition });
      void queryClient.invalidateQueries({ queryKey: ["labels", "config"] });
      toast.success("Organization template saved.");
    } catch (error) {
      if (error instanceof ApiError) {
        toast.error(error.detail?.message ?? error.message);
      } else {
        toast.error("Could not save the template.");
      }
    } finally {
      setSaveTemplateBusy(false);
    }
  }, [canManageTemplates, queryClient, template]);

  const handlePrintJob = useCallback(
    async (content: React.ReactNode, options: { audit: boolean }) => {
      if (!template) {
        return;
      }
      if (options.audit) {
        try {
          await recordLabelPrint({
            stickerCount,
            pageCount: pages,
            paper: template.paper,
            orientation: template.orientation,
          });
        } catch (error) {
          if (error instanceof ApiError) {
            toast.error(error.detail?.message ?? error.message);
          } else {
            toast.error("Could not record the print.");
          }
          throw error;
        }
      }
      await new Promise<void>((resolve) => {
        printRootReadyRef.current = resolve;
        setPrintRoot(content);
      });
    },
    [pages, stickerCount, template],
  );

  return (
    <>
      <ModuleFrame
        eyebrow="Catalog"
        title="Call Number Labels & Sticker Printing"
        description="Select Koha items, verify stickers, print. Original Koha records are never modified."
        hideModuleSentence
      />

      <div className="flex flex-col gap-4 px-4 pb-8 sm:px-6 lg:px-8">
        <div
          className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-card p-2"
          role="toolbar"
          aria-label="Label actions"
        >
          <Button type="button" variant="outline" onClick={scrollToItems}>
            Add Items
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={
              !canBuildQueue ||
              !configReady ||
              !itemsQueryParams ||
              selectAllBusy
            }
            onClick={() => {
              void handleSelectAll();
            }}
          >
            Select All
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={!hasQueue}
            onClick={handleClearSelection}
          >
            Clear Selection
          </Button>
          <span className="mx-1 hidden h-6 w-px bg-border sm:block" aria-hidden />
          <Button
            type="button"
            variant="outline"
            disabled={!configReady || !canPrint}
            onClick={handleResetLayout}
          >
            Reset Layout
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={!canBuildQueue || !hasQueue || refreshBusy}
            onClick={() => {
              void handleRefresh();
            }}
          >
            Refresh Preview
          </Button>
          <div className="ml-auto flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={!hasQueue}
              onClick={() => {
                printActionsRef.current?.openPreviewAll();
              }}
            >
              Print Preview
            </Button>
            <Button
              type="button"
              disabled={!canPrint || !hasQueue}
              onClick={() => {
                printActionsRef.current?.startPrint();
              }}
            >
              Print Labels
            </Button>
          </div>
        </div>

        {configReady && template ? (
          <div className="grid gap-4 lg:grid-cols-3">
            <PrintConfig
              template={template}
              disabled={!canPrint}
              canSaveTemplate={canManageTemplates}
              saveBusy={saveTemplateBusy}
              onChange={setSessionTemplate}
              onReset={handleResetLayout}
              onSaveTemplate={() => {
                void handleSaveTemplate();
              }}
            />
            <LegendPanel
              rules={legend}
              canManage={canManageColors}
              onRulesSaved={(rules) => {
                setLegendRules(rules);
                void queryClient.invalidateQueries({
                  queryKey: ["labels", "config"],
                });
              }}
            />
            <PrintActions
              ref={printActionsRef}
              template={template}
              rules={legend}
              entries={queueEntries}
              stickerCount={stickerCount}
              pageCount={pages}
              layoutFits={layoutFits}
              canPrint={canPrint}
              hasQueue={hasQueue}
              legendPage={legendPage}
              onLegendPageChange={setLegendPage}
              onPrintJob={handlePrintJob}
            />
          </div>
        ) : null}

        <section
          className="overflow-hidden rounded-lg border border-border bg-card"
          aria-label="Sticker preview"
        >
          <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-2">
            <h2 className="text-sm font-semibold text-foreground">
              Sticker preview
            </h2>
            {hasQueue && template ? (
              <div className="ml-auto flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={spreadStart <= 0}
                  onClick={() => {
                    setPreviewPage((page) => {
                      const start = page - (page % 2);
                      return Math.max(0, start - 2);
                    });
                  }}
                >
                  Previous
                </Button>
                <span className="text-xs text-muted-foreground">
                  {previewPageLabel}
                </span>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={spreadEnd >= pages - 1}
                  onClick={() => {
                    setPreviewPage((page) => {
                      const start = page - (page % 2);
                      return Math.min(pages - 1, start + 2);
                    });
                  }}
                >
                  Next
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setZoom((value) => clampZoom(value - 0.1));
                  }}
                >
                  Zoom out
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleFitZoom}
                >
                  Fit
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setZoom((value) => clampZoom(value + 0.1));
                  }}
                >
                  Zoom in
                </Button>
              </div>
            ) : null}
          </div>

          {layoutWarnings.length > 0 ? (
            <div className="space-y-1 border-b border-border bg-amber-50/80 px-3 py-2 text-xs text-amber-950">
              {layoutWarnings.map((warning) => (
                <p key={warning}>{warning}</p>
              ))}
            </div>
          ) : null}

          <div
            ref={previewPaneRef}
            className="min-h-[320px] overflow-auto bg-muted/40 p-4"
          >
            {!hasQueue || !template ? (
              <div className="flex min-h-[288px] items-center justify-center">
                <p className="text-sm text-muted-foreground">No stickers yet</p>
              </div>
            ) : (
              <div className="flex w-max items-start gap-4">
                {spreadIndexes.map((pageIndex) => (
                  <div key={pageIndex} className="shrink-0">
                    <p className="mb-2 text-xs text-muted-foreground">
                      Page {pageIndex + 1}
                    </p>
                    <div
                      style={{
                        width: `${scaledWidthPx}px`,
                        height: `${scaledHeightPx}px`,
                      }}
                    >
                      <div
                        style={{
                          transform: `scale(${zoom})`,
                          transformOrigin: "top left",
                          width: `${paperDims!.widthMm}mm`,
                          height: `${paperDims!.heightMm}mm`,
                        }}
                      >
                        <StickerSheet
                          template={template}
                          rules={legend}
                          entries={queueEntries}
                          pageIndex={pageIndex}
                          mode="preview"
                        />
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>

        {hasQueue && template ? (
          <section
            className="overflow-hidden rounded-lg border border-border bg-card"
            aria-label="Print queue"
          >
            <div className="border-b border-border px-4 py-3">
              <h2 className="text-sm font-semibold text-foreground">
                Print queue
              </h2>
              <p className="text-xs text-muted-foreground">
                {stickerCount} sticker{stickerCount === 1 ? "" : "s"} in queue
                order
              </p>
            </div>
            <PrintQueue
              template={template}
              rules={legend}
              orderedIds={order}
              entries={selected}
              readOnly={!canBuildQueue}
              onMoveUp={handleMoveUp}
              onMoveDown={handleMoveDown}
              onQuantityChange={handleQuantityChange}
              onApplyOverride={handleApplyOverride}
              onRevertOverride={handleRevertOverride}
              onRemove={handleRemove}
            />
          </section>
        ) : null}

        <section
          id="label-items"
          className="scroll-mt-6 overflow-hidden rounded-lg border border-border bg-card"
          aria-label="Item selection"
        >
          <div className="border-b border-border px-4 py-3">
            <h2 className="text-sm font-semibold text-foreground">
              Item selection
            </h2>
          </div>
          <ItemTable
            departmentId={departmentId}
            selected={selected}
            selectionDisabled={!canBuildQueue}
            onQueryParamsChange={setItemsQueryParams}
            onToggle={onToggle}
            onSelectPage={onSelectPage}
          />
        </section>
      </div>
      {printHost
        ? createPortal(
            <div id="label-print-root" aria-hidden>{printRoot}</div>,
            printHost,
          )
        : null}
    </>
  );
}