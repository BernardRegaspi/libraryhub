import { fetchApi } from "@/lib/api";
import type { LabelItem, LabelRule, LabelTemplate } from "@/lib/labels/types";

type LabelTemplatePayload = {
  paper: LabelTemplate["paper"];
  orientation: LabelTemplate["orientation"];
  columns: number;
  rows: number;
  sticker_width_mm: number;
  sticker_height_mm: number;
  upper_height_mm: number;
  horizontal_align: LabelTemplate["horizontalAlign"];
  vertical_align: LabelTemplate["verticalAlign"];
  margin_left_mm: number;
  margin_top_mm: number;
  offset_x_mm: number;
  offset_y_mm: number;
  font_family: string;
  max_font_pt: number;
  line_height: number;
  border_mm: number;
  show_collection: boolean;
  show_year: boolean;
};

type LabelRulePayload = {
  id: string;
  group: LabelRule["group"];
  group_name: string;
  code: string;
  display_name: string;
  color: string;
  enabled: boolean;
};

type LabelItemPayload = {
  item_id: number;
  barcode: string | null;
  call_number: string | null;
  collection_code: string | null;
  title: string | null;
  author: string | null;
  isbn: string | null;
  item_type_id: string | null;
  item_type_label: string | null;
  material: string | null;
  location: string | null;
  publication_year: number | null;
  home_library_id: string | null;
  department_name: string | null;
};

type LabelConfigPayload = {
  template: LabelTemplatePayload;
  legend: LabelRulePayload[];
  fields: {
    search: string[];
    filters: string[];
    sort: string[];
  };
};

type LabelItemsPagePayload = {
  items: LabelItemPayload[];
  page: number;
  per_page: number;
  total: number;
  sorted_on_page: boolean;
};

type ItemsResolvePayload = {
  items: LabelItemPayload[];
  missing_ids: number[];
};

export type LabelConfig = {
  template: LabelTemplate;
  legend: LabelRule[];
  fields: {
    search: string[];
    filters: string[];
    sort: string[];
  };
};

export type LabelItemsPage = {
  items: LabelItem[];
  page: number;
  perPage: number;
  total: number;
  sortedOnPage: boolean;
};

export type LabelItemsQueryParams = {
  page: number;
  field: string;
  q: string;
  sort: string;
  direction: "asc" | "desc";
  filters: Record<string, string>;
  allowedFilters: string[];
};

export type LabelItemsResolveResult = {
  items: LabelItem[];
  missingIds: number[];
};

function mapTemplate(payload: LabelTemplatePayload): LabelTemplate {
  return {
    paper: payload.paper,
    orientation: payload.orientation,
    columns: payload.columns,
    rows: payload.rows,
    stickerWidthMm: payload.sticker_width_mm,
    stickerHeightMm: payload.sticker_height_mm,
    upperHeightMm: payload.upper_height_mm,
    horizontalAlign: payload.horizontal_align,
    verticalAlign: payload.vertical_align,
    marginLeftMm: payload.margin_left_mm,
    marginTopMm: payload.margin_top_mm,
    offsetXMm: payload.offset_x_mm,
    offsetYMm: payload.offset_y_mm,
    fontFamily: payload.font_family,
    maxFontPt: payload.max_font_pt,
    lineHeight: payload.line_height,
    borderMm: payload.border_mm,
    showCollection: payload.show_collection,
    showYear: payload.show_year,
    startPosition: 1,
  };
}

function mapRule(payload: LabelRulePayload): LabelRule {
  return {
    id: payload.id,
    group: payload.group,
    groupName: payload.group_name,
    code: payload.code,
    displayName: payload.display_name,
    color: payload.color,
    enabled: payload.enabled,
  };
}

export function mapLabelItem(payload: LabelItemPayload): LabelItem {
  return {
    itemId: payload.item_id,
    barcode: payload.barcode,
    callNumber: payload.call_number,
    collectionCode: payload.collection_code,
    title: payload.title,
    author: payload.author,
    isbn: payload.isbn,
    itemTypeId: payload.item_type_id,
    itemTypeLabel: payload.item_type_label,
    material: payload.material,
    location: payload.location,
    publicationYear: payload.publication_year,
    homeLibraryId: payload.home_library_id,
    departmentName: payload.department_name,
  };
}

function mapConfig(payload: LabelConfigPayload): LabelConfig {
  return {
    template: mapTemplate(payload.template),
    legend: payload.legend.map(mapRule),
    fields: payload.fields,
  };
}

function mapItemsPage(payload: LabelItemsPagePayload): LabelItemsPage {
  return {
    items: payload.items.map(mapLabelItem),
    page: payload.page,
    perPage: payload.per_page,
    total: payload.total,
    sortedOnPage: payload.sorted_on_page,
  };
}

export async function fetchLabelConfig(): Promise<LabelConfig> {
  const payload = await fetchApi<LabelConfigPayload>("/labels/config");
  return mapConfig(payload);
}

export async function fetchLabelItems(
  params: LabelItemsQueryParams,
): Promise<LabelItemsPage> {
  const searchParams = new URLSearchParams();
  searchParams.set("page", String(params.page));
  searchParams.set("field", params.field);
  searchParams.set("q", params.q);
  if (params.sort) {
    searchParams.set("sort", params.sort);
    searchParams.set("direction", params.direction);
  }
  for (const key of params.allowedFilters) {
    const value = params.filters[key]?.trim();
    if (value) {
      searchParams.set(key, value);
    }
  }
  const payload = await fetchApi<LabelItemsPagePayload>(
    `/labels/items?${searchParams.toString()}`,
  );
  return mapItemsPage(payload);
}

export async function resolveLabelItems(
  itemIds: number[],
): Promise<LabelItemsResolveResult> {
  const payload = await fetchApi<ItemsResolvePayload>("/labels/items/resolve", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ item_ids: itemIds }),
  });
  return {
    items: payload.items.map(mapLabelItem),
    missingIds: payload.missing_ids,
  };
}

export function templateToPayload(
  template: LabelTemplate,
): LabelTemplatePayload {
  return {
    paper: template.paper,
    orientation: template.orientation,
    columns: template.columns,
    rows: template.rows,
    sticker_width_mm: template.stickerWidthMm,
    sticker_height_mm: template.stickerHeightMm,
    upper_height_mm: template.upperHeightMm,
    horizontal_align: template.horizontalAlign,
    vertical_align: template.verticalAlign,
    margin_left_mm: template.marginLeftMm,
    margin_top_mm: template.marginTopMm,
    offset_x_mm: template.offsetXMm,
    offset_y_mm: template.offsetYMm,
    font_family: template.fontFamily,
    max_font_pt: template.maxFontPt,
    line_height: template.lineHeight,
    border_mm: template.borderMm,
    show_collection: template.showCollection,
    show_year: template.showYear,
  };
}

function rulesToPayload(rules: LabelRule[]): LabelRulePayload[] {
  return rules.map((rule) => ({
    id: rule.id,
    group: rule.group,
    group_name: rule.groupName,
    code: rule.code,
    display_name: rule.displayName,
    color: rule.color,
    enabled: rule.enabled,
  }));
}

export async function saveLabelTemplate(
  template: LabelTemplate,
): Promise<LabelTemplate> {
  const response = await fetchApi<{ template: LabelTemplatePayload }>(
    "/labels/template",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(templateToPayload(template)),
    },
  );
  return mapTemplate(response.template);
}

export async function saveLabelColors(
  rules: LabelRule[],
): Promise<LabelRule[]> {
  const response = await fetchApi<{ legend: LabelRulePayload[] }>(
    "/labels/colors",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(rulesToPayload(rules)),
    },
  );
  return response.legend.map(mapRule);
}

export type LabelPrintRequest = {
  stickerCount: number;
  pageCount: number;
  paper: LabelTemplate["paper"];
  orientation: LabelTemplate["orientation"];
};

export async function recordLabelPrint(body: LabelPrintRequest): Promise<void> {
  await fetchApi("/labels/prints", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      sticker_count: body.stickerCount,
      page_count: body.pageCount,
      paper: body.paper,
      orientation: body.orientation,
    }),
  });
}