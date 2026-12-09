"use client";

import { useCallback } from "react";

import { ModuleFrame } from "@/components/layout/module-frame";
import { Button } from "@/components/ui/button";

type LabelsDeskProps = {
  permissions: string[];
  departmentId: string | null;
  canSelectAll: boolean;
};

export function LabelsDesk({
  permissions: _permissions,
  departmentId: _departmentId,
  canSelectAll: _canSelectAll,
}: LabelsDeskProps) {
  const scrollToItems = useCallback(() => {
    document.getElementById("label-items")?.scrollIntoView({ behavior: "smooth" });
  }, []);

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
          <Button type="button" variant="outline" disabled>
            Select All
          </Button>
          <Button type="button" variant="outline" disabled>
            Clear Selection
          </Button>
          <span className="mx-1 hidden h-6 w-px bg-border sm:block" aria-hidden />
          <Button type="button" variant="outline" disabled>
            Reset Layout
          </Button>
          <Button type="button" variant="outline" disabled>
            Refresh Preview
          </Button>
          <div className="ml-auto flex flex-wrap gap-2">
            <Button type="button" variant="outline" disabled>
              Print Preview
            </Button>
            <Button type="button" disabled>
              Print Labels
            </Button>
          </div>
        </div>

        <section
          className="overflow-hidden rounded-lg border border-border bg-card"
          aria-label="Sticker preview"
        >
          <div className="border-b border-border px-3 py-2">
            <h2 className="text-sm font-semibold text-foreground">Sticker preview</h2>
          </div>
          <div className="flex min-h-[320px] items-center justify-center bg-muted/40 p-8">
            <p className="text-sm text-muted-foreground">No stickers yet</p>
          </div>
        </section>

        <section
          id="label-items"
          className="scroll-mt-6 overflow-hidden rounded-lg border border-border bg-card"
          aria-label="Item selection"
        >
          <div className="border-b border-border px-4 py-3">
            <h2 className="text-sm font-semibold text-foreground">Item selection</h2>
          </div>
        </section>
      </div>
    </>
  );
}