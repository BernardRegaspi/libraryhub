export type ImportDataset =
  | "student_academic"
  | "academic_departments"
  | "academic_programs"
  | "academic_structure";

export type EducationalLevelCode =
  | "PRESCHOOL"
  | "GRADE"
  | "JHS"
  | "SHS"
  | "COLLEGE"
  | "GRADUATE";

export type ExportFormat = "csv" | "xlsx";

export type TransferDirection = "import" | "export";

export type ImportExportCounts = {
  processed: number;
  valid: number;
  matched: number;
  to_update: number;
  unmatched: number;
  duplicate: number;
  invalid: number;
  missing_academic_information: number;
  conflicts: number;
  successfully_written_rows: number;
};

export type ExportJobCounts = {
  exported_rows: number;
};

export type JobCounts = ImportExportCounts | ExportJobCounts;

export type ImportExportActor = {
  id: string;
  display_name: string;
};

export type ImportExportHistoryItem = {
  id: string;
  direction: TransferDirection;
  dataset: string;
  filename: string | null;
  status: string;
  counts: JobCounts;
  actor: ImportExportActor | null;
  created_at: string;
};

export type ImportExportSummary = {
  preview_jobs: number;
  completed_jobs: number;
  last_job: ImportExportHistoryItem | null;
};

export type ImportExportHistoryResponse = {
  items: ImportExportHistoryItem[];
};

export type PreviewRowError = {
  source_file: string;
  row_number: number;
  student_id: string;
  field: string;
  reason: string;
};

export type PreviewTabRow = {
  row_number: number;
  classification: string;
  student_id?: string | null;
  patron_id?: number | null;
  preview?: Record<string, unknown> | null;
  errors: PreviewRowError[];
};

export type PreviewTab = {
  key: string;
  count: number;
  rows: PreviewTabRow[];
};

export type ImportJobDetail = {
  id: string;
  direction: TransferDirection;
  dataset: string;
  filename: string | null;
  status: string;
  educational_level: string | null;
  academic_year: string | null;
  mapping: Record<string, string>;
  headers: string[];
  counts: JobCounts;
  created_at: string;
  preview_expires_at: string | null;
  tabs?: PreviewTab[];
};

export const DATASET_OPTIONS: {
  id: ImportDataset;
  label: string;
  description: string;
}[] = [
  {
    id: "student_academic",
    label: "Student academic information",
    description: "Overlay rows matched to Koha card numbers.",
  },
  {
    id: "academic_departments",
    label: "Academic departments",
    description: "College and school academic units.",
  },
  {
    id: "academic_programs",
    label: "Academic programs",
    description: "Degree programs and the Caregiving NC II row.",
  },
  {
    id: "academic_structure",
    label: "Years, grades, and strands",
    description: "Program years, grade levels, and SHS strands.",
  },
];

export const EDUCATIONAL_LEVEL_OPTIONS: {
  code: EducationalLevelCode;
  label: string;
}[] = [
  { code: "PRESCHOOL", label: "Pre-School" },
  { code: "GRADE", label: "Grade School" },
  { code: "JHS", label: "Junior High School" },
  { code: "SHS", label: "Senior High School" },
  { code: "COLLEGE", label: "College" },
  { code: "GRADUATE", label: "Graduate School" },
];

export const MAPPING_FIELDS: Record<ImportDataset, string[]> = {
  student_academic: [
    "student_id",
    "firstname",
    "middlename",
    "lastname",
    "educational_level",
    "department",
    "course_code",
    "course_name",
    "year_level",
    "grade_level",
    "strand",
    "academic_year",
  ],
  academic_departments: ["code", "name", "educational_level"],
  academic_programs: ["code", "name", "educational_level", "department"],
  academic_structure: [
    "educational_level",
    "department",
    "course_code",
    "year_level",
    "grade_level",
    "strand",
  ],
};

export const PREVIEW_TAB_LABELS: Record<string, string> = {
  all: "All",
  valid: "Valid",
  to_update: "To update",
  duplicate: "Duplicate",
  invalid: "Invalid",
  unmatched: "Unmatched",
  conflict: "Conflicts",
};

export function datasetLabel(dataset: string): string {
  return DATASET_OPTIONS.find((row) => row.id === dataset)?.label ?? dataset;
}

export function isImportCounts(counts: JobCounts): counts is ImportExportCounts {
  return "processed" in counts;
}