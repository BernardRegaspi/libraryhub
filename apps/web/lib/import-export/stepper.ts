export const IMPORT_STEP_ORDER = [
  "choose",
  "upload",
  "map",
  "validate",
  "preview",
  "confirm",
  "completed",
] as const;

export type ImportStep = (typeof IMPORT_STEP_ORDER)[number];

export const IMPORT_STEP_LABELS: Record<ImportStep, string> = {
  choose: "Choose dataset",
  upload: "Upload",
  map: "Map columns",
  validate: "Validate",
  preview: "Preview",
  confirm: "Confirm",
  completed: "Done",
};

export function nextImportStep(current: ImportStep, target: ImportStep): ImportStep {
  if (!IMPORT_STEP_ORDER.includes(target)) {
    return current;
  }
  if (target === "completed" && current !== "confirm") {
    return current;
  }
  const currentIndex = IMPORT_STEP_ORDER.indexOf(current);
  const targetIndex = IMPORT_STEP_ORDER.indexOf(target);
  if (targetIndex < 0 || currentIndex < 0) {
    return current;
  }
  if (targetIndex <= currentIndex + 1) {
    return target;
  }
  return current;
}