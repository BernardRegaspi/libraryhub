export type AnalyticsPreset =
  | "today"
  | "yesterday"
  | "this_week"
  | "this_month"
  | "custom";

export const ANALYTICS_PRESET_OPTIONS: {
  value: AnalyticsPreset;
  label: string;
}[] = [
  { value: "today", label: "Today" },
  { value: "yesterday", label: "Yesterday" },
  { value: "this_week", label: "This Week" },
  { value: "this_month", label: "This Month" },
  { value: "custom", label: "Custom" },
];

const PRESET_LABELS: Record<Exclude<AnalyticsPreset, "custom">, string> = {
  today: "Today",
  yesterday: "Yesterday",
  this_week: "This Week",
  this_month: "This Month",
};

export function presetLabel(preset: AnalyticsPreset): string {
  if (preset === "custom") {
    return "Custom";
  }
  return PRESET_LABELS[preset];
}

export type AnalyticsQueryInput = {
  preset: AnalyticsPreset;
  start?: string;
  end?: string;
  location?: string;
};

export function analyticsQuery(input: AnalyticsQueryInput): string {
  const params = new URLSearchParams();
  params.set("preset", input.preset);
  if (input.preset === "custom") {
    if (input.start) {
      params.set("start", input.start);
    }
    if (input.end) {
      params.set("end", input.end);
    }
  }
  const location = input.location?.trim();
  if (location && location !== "all") {
    params.set("location", location);
  }
  return params.toString();
}