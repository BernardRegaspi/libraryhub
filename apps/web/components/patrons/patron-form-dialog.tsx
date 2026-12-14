"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, fetchApi, type ApiErrorDetail } from "@/lib/api";
import { clearDependentAcademicFilters } from "@/lib/academic/dependent-filters";
import {
  hasAcademicInput,
  validateAcademicForSubmit,
  type AcademicFormSlice,
} from "@/lib/academic/form-validation";
import {
  PROGRAM_LEVEL_CODES,
  type AcademicOptionsResponse,
} from "@/lib/academic/types";
import { resolvePatronIdAfterFailedCreate } from "@/lib/patrons/resolve-patron-after-create";
import type {
  PatronDetail,
  PatronOptionsResponse,
} from "@/lib/patrons/types";

export type PatronWrite = {
  surname?: string | null;
  firstname?: string | null;
  preferred_name?: string | null;
  cardnumber?: string | null;
  userid?: string | null;
  email?: string | null;
  phone?: string | null;
  mobile?: string | null;
  library_id?: string | null;
  category_id?: string | null;
  expiry_date?: string | null;
  date_of_birth?: string | null;
  address?: string | null;
  address2?: string | null;
  city?: string | null;
  state?: string | null;
  postal_code?: string | null;
  country?: string | null;
  staff_notes?: string | null;
  confirm_duplicate?: boolean;
  educational_level?: string | null;
  department?: string | null;
  course_code?: string | null;
  year_level?: number | null;
  grade_level?: string | null;
  strand?: string | null;
  academic_year?: string | null;
};

export type PatronFormDialogProps = {
  mode: "create" | "edit";
  patronId?: number;
  initial?: PatronDetail;
  canUpdate: boolean;
  canSensitive: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

type FormFields = {
  surname: string;
  firstname: string;
  preferred_name: string;
  cardnumber: string;
  userid: string;
  email: string;
  phone: string;
  mobile: string;
  library_id: string;
  category_id: string;
  expiry_date: string;
  date_of_birth: string;
  address: string;
  address2: string;
  city: string;
  state: string;
  postal_code: string;
  country: string;
  staff_notes: string;
};

type AcademicFormFields = AcademicFormSlice;

const EMPTY_ACADEMIC: AcademicFormFields = {
  educational_level: "",
  department: "",
  course_code: "",
  year_level: "",
  grade_level: "",
  strand: "",
  academic_year: "",
};

const EMPTY_FORM: FormFields = {
  surname: "",
  firstname: "",
  preferred_name: "",
  cardnumber: "",
  userid: "",
  email: "",
  phone: "",
  mobile: "",
  library_id: "",
  category_id: "",
  expiry_date: "",
  date_of_birth: "",
  address: "",
  address2: "",
  city: "",
  state: "",
  postal_code: "",
  country: "",
  staff_notes: "",
};

function str(value: string | null | undefined): string {
  return value ?? "";
}

function academicFromPatron(patron: PatronDetail | undefined): AcademicFormFields {
  if (!patron?.academic) {
    return { ...EMPTY_ACADEMIC };
  }
  const overlay = patron.academic;
  return {
    educational_level: str(overlay.educational_level),
    department: str(overlay.department),
    course_code: str(overlay.course_code),
    year_level:
      overlay.year_level != null ? String(overlay.year_level) : "",
    grade_level: str(overlay.grade_level),
    strand: str(overlay.strand),
    academic_year: str(overlay.academic_year),
  };
}

function academicFilterSlice(academic: AcademicFormFields) {
  return {
    academicLevel: academic.educational_level,
    academicDepartment: academic.department,
    programCode: academic.course_code,
    yearOrGrade: academic.year_level || academic.grade_level,
    strand: academic.strand,
  };
}

function mergeAcademicClears(
  academic: AcademicFormFields,
  cleared: ReturnType<typeof clearDependentAcademicFilters>,
): AcademicFormFields {
  return {
    ...academic,
    department: cleared.academicDepartment,
    course_code: cleared.programCode,
    year_level: "",
    grade_level: "",
    strand: cleared.strand,
  };
}

function buildAcademicOptionsQuery(academic: AcademicFormFields): string {
  const params = new URLSearchParams();
  if (academic.educational_level) {
    params.set("level", academic.educational_level);
  }
  if (academic.department) {
    params.set("department", academic.department);
  }
  if (academic.course_code) {
    params.set("program", academic.course_code);
  }
  return params.toString();
}

function formFromPatron(patron: PatronDetail | undefined): FormFields {
  if (!patron) {
    return { ...EMPTY_FORM };
  }
  return {
    surname: str(patron.surname),
    firstname: str(patron.firstname),
    preferred_name: str(patron.preferred_name),
    cardnumber: str(patron.cardnumber),
    userid: str(patron.userid),
    email: str(patron.email),
    phone: str(patron.phone),
    mobile: str(patron.mobile),
    library_id: str(patron.library_id),
    category_id: str(patron.category_id),
    expiry_date: str(patron.expiry_date),
    date_of_birth: str(patron.date_of_birth),
    address: str(patron.address),
    address2: str(patron.address2),
    city: str(patron.city),
    state: str(patron.state),
    postal_code: str(patron.postal_code),
    country: str(patron.country),
    staff_notes: str(patron.staff_notes),
  };
}

function appendAcademicPayload(
  body: PatronWrite,
  academic: AcademicFormFields,
): void {
  body.educational_level = academic.educational_level || null;
  body.department = academic.department || null;
  body.course_code = academic.course_code || null;
  const year = Number.parseInt(academic.year_level, 10);
  body.year_level =
    academic.year_level !== "" && Number.isFinite(year) ? year : null;
  body.grade_level = academic.grade_level || null;
  body.strand = academic.strand || null;
  body.academic_year = academic.academic_year || null;
}

function buildWritePayload(
  fields: FormFields,
  academic: AcademicFormFields,
  canSensitive: boolean,
  canUpdate: boolean,
): PatronWrite {
  const body: PatronWrite = {
    surname: fields.surname || null,
    firstname: fields.firstname || null,
    preferred_name: fields.preferred_name || null,
    cardnumber: fields.cardnumber || null,
    userid: fields.userid || null,
    email: fields.email || null,
    phone: fields.phone || null,
    mobile: fields.mobile || null,
    library_id: fields.library_id || null,
    category_id: fields.category_id || null,
    expiry_date: fields.expiry_date || null,
  };
  if (canSensitive) {
    body.date_of_birth = fields.date_of_birth || null;
    body.address = fields.address || null;
    body.address2 = fields.address2 || null;
    body.city = fields.city || null;
    body.state = fields.state || null;
    body.postal_code = fields.postal_code || null;
    body.country = fields.country || null;
    body.staff_notes = fields.staff_notes || null;
  }
  if (canUpdate && hasAcademicInput(academic)) {
    appendAcademicPayload(body, academic);
  }
  return body;
}

function fieldErrorsFromDetail(
  detail: Record<string, unknown> | undefined,
): Record<string, string> {
  const raw = detail?.fields;
  if (!Array.isArray(raw)) {
    return {};
  }
  const map: Record<string, string> = {};
  for (const entry of raw) {
    if (
      entry &&
      typeof entry === "object" &&
      "name" in entry &&
      "message" in entry
    ) {
      map[String((entry as { name: string }).name)] = String(
        (entry as { message: string }).message,
      );
    }
  }
  return map;
}

function FormField({
  id,
  label,
  required,
  error,
  children,
}: {
  id: string;
  label: string;
  required?: boolean;
  error?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id} className="text-foreground">
        {label}
        {required ? (
          <span className="text-destructive" aria-hidden>
            {" "}
            *
          </span>
        ) : null}
      </Label>
      {children}
      {error ? (
        <p className="text-xs text-destructive" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}

export function PatronFormDialog({
  open,
  onOpenChange,
  mode,
  patronId,
  initial,
  ...rest
}: PatronFormDialogProps) {
  const [promotedEdit, setPromotedEdit] = useState<{
    patronId: number;
    initial?: PatronDetail;
  } | null>(null);

  function handleOpenChange(nextOpen: boolean) {
    if (!nextOpen) {
      setPromotedEdit(null);
    }
    onOpenChange(nextOpen);
  }

  const effectiveMode = promotedEdit ? "edit" : mode;
  const effectivePatronId = promotedEdit?.patronId ?? patronId;
  const effectiveInitial = promotedEdit?.initial ?? initial;
  const mountKey =
    mode === "edit" && patronId != null ? `edit-${patronId}` : "create";

  async function promoteToEdit(nextPatronId: number) {
    try {
      const detail = await fetchApi<PatronDetail>(`/patrons/${nextPatronId}`);
      setPromotedEdit({ patronId: nextPatronId, initial: detail });
    } catch {
      setPromotedEdit({ patronId: nextPatronId });
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      {open ? (
        <PatronFormDialogContent
          key={mountKey}
          mode={effectiveMode}
          patronId={effectivePatronId}
          initial={effectiveInitial}
          onOpenChange={handleOpenChange}
          onPromoteToEdit={promoteToEdit}
          {...rest}
        />
      ) : null}
    </Dialog>
  );
}

function PatronFormDialogContent({
  mode,
  patronId,
  initial,
  canUpdate,
  canSensitive,
  onOpenChange,
  onPromoteToEdit,
}: Omit<PatronFormDialogProps, "open"> & {
  onPromoteToEdit: (patronId: number) => Promise<void>;
}) {
  const queryClient = useQueryClient();
  const [fields, setFields] = useState(() => formFromPatron(initial));
  const [academic, setAcademic] = useState(() => academicFromPatron(initial));
  const [confirming, setConfirming] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [topMessage, setTopMessage] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [duplicateConflict, setDuplicateConflict] = useState(false);

  const optionsQuery = useQuery({
    queryKey: ["patrons", "options"],
    queryFn: () => fetchApi<PatronOptionsResponse>("/patrons/options"),
  });

  const academicOptionsQueryString = buildAcademicOptionsQuery(academic);
  const academicOptionsQuery = useQuery({
    queryKey: ["academic", "options", "form", academicOptionsQueryString],
    queryFn: () =>
      fetchApi<AcademicOptionsResponse>(
        academicOptionsQueryString
          ? `/academic/options?${academicOptionsQueryString}`
          : "/academic/options",
      ),
    enabled: canUpdate,
  });

  const categories = optionsQuery.data?.categories ?? null;
  const libraries = optionsQuery.data?.libraries ?? null;
  const optionsPending = optionsQuery.isPending;
  const optionsUnavailable =
    optionsQuery.isError ||
    categories === null ||
    libraries === null;

  const academicLevels = academicOptionsQuery.data?.levels ?? [];
  const academicDepartments = academicOptionsQuery.data?.departments ?? [];
  const academicPrograms = academicOptionsQuery.data?.programs ?? [];
  const academicYears = academicOptionsQuery.data?.years ?? [];
  const academicGrades = academicOptionsQuery.data?.grades ?? [];
  const academicStrands = academicOptionsQuery.data?.strands ?? [];
  const academicOptionsUnavailable =
    canUpdate && academicOptionsQuery.isError;
  const showFormDepartment = academic.educational_level !== "";
  const showFormProgram = academicPrograms.length > 0;
  const showFormYear = academicYears.length > 0;
  const showFormGrade = academicGrades.length > 0;
  const showFormStrand = academic.educational_level === "SHS";
  const usesProgramYears =
    academic.educational_level !== "" &&
    PROGRAM_LEVEL_CODES.has(academic.educational_level);

  function setField<K extends keyof FormFields>(key: K, value: FormFields[K]) {
    setFields((prev) => ({ ...prev, [key]: value }));
    setFieldErrors((prev) => {
      if (!(key in prev)) {
        return prev;
      }
      const next = { ...prev };
      delete next[key];
      return next;
    });
  }

  async function handleAcademicErrorAfterKohaWrite(detail: ApiErrorDetail | undefined) {
    await queryClient.invalidateQueries({ queryKey: ["patrons"] });
    if (mode !== "create") {
      return;
    }
    const nextPatronId = await resolvePatronIdAfterFailedCreate(
      detail,
      fields.cardnumber,
    );
    if (nextPatronId != null) {
      await onPromoteToEdit(nextPatronId);
    }
  }

  async function runSubmit(confirmDuplicate: boolean) {
    setSubmitting(true);
    setTopMessage(null);
    if (!confirmDuplicate) {
      setFieldErrors({});
    }
    if (canUpdate) {
      const academicErrors = validateAcademicForSubmit(academic);
      if (Object.keys(academicErrors).length > 0) {
        setFieldErrors(academicErrors);
        setTopMessage("Complete the academic fields or clear them before saving.");
        setConfirming(false);
        setSubmitting(false);
        return;
      }
    }
    try {
      const body = buildWritePayload(
        fields,
        academic,
        canSensitive,
        canUpdate,
      );
      if (mode === "create") {
        if (confirmDuplicate) {
          body.confirm_duplicate = true;
        }
        await fetchApi<PatronDetail>("/patrons", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
      } else {
        if (patronId == null) {
          throw new Error("Patron id is required for edit.");
        }
        await fetchApi<PatronDetail>(`/patrons/${patronId}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
      }
      await queryClient.invalidateQueries({ queryKey: ["patrons"] });
      onOpenChange(false);
    } catch (error) {
      if (error instanceof ApiError) {
        const code = error.detail?.code;
        if (error.status === 409 && code === "patron_duplicate") {
          setDuplicateConflict(true);
          setTopMessage("Koha already has a patron with that identifier.");
          setConfirming(false);
        } else if (
          code === "validation_error" ||
          code === "patron_rejected" ||
          code === "invalid_academic"
        ) {
          setTopMessage(error.detail?.message ?? error.message);
          setFieldErrors(fieldErrorsFromDetail(error.detail));
          setConfirming(false);
          if (code === "invalid_academic") {
            await handleAcademicErrorAfterKohaWrite(error.detail);
          }
        } else if (code === "academic_conflict") {
          setTopMessage(error.detail?.message ?? error.message);
          setConfirming(false);
          await handleAcademicErrorAfterKohaWrite(error.detail);
        } else {
          setTopMessage(error.detail?.message ?? error.message);
          setConfirming(false);
        }
      } else if (error instanceof Error) {
        setTopMessage(error.message);
        setConfirming(false);
      }
    } finally {
      setSubmitting(false);
    }
  }

  function handleSaveClick() {
    if (!confirming) {
      setConfirming(true);
      setDuplicateConflict(false);
      setTopMessage(null);
      return;
    }
    void runSubmit(false);
  }

  function handleConfirmDuplicate() {
    void runSubmit(true);
  }

  const title = mode === "create" ? "Add patron" : "Edit patron";
  const isCreate = mode === "create";

  return (
      <DialogContent
        className="flex max-h-[min(90vh,720px)] flex-col gap-0 overflow-hidden p-0 sm:max-w-lg"
        showCloseButton={!submitting}
      >
        <DialogHeader className="border-b border-border px-4 py-3">
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>

        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
          {topMessage ? (
            <div className="mb-4 flex flex-col gap-1 rounded-md border border-border bg-muted/40 px-3 py-2">
              <p className="text-sm text-foreground">{topMessage}</p>
              {duplicateConflict && mode === "edit" ? (
                <p className="text-sm text-muted-foreground">
                  Enter a different card number or userid.
                </p>
              ) : null}
            </div>
          ) : null}

          <div className="grid gap-4 sm:grid-cols-2">
            <FormField
              id="patron-surname"
              label="Surname"
              required={isCreate}
              error={fieldErrors.surname}
            >
              <Input
                id="patron-surname"
                value={fields.surname}
                onChange={(e) => setField("surname", e.target.value)}
                aria-invalid={fieldErrors.surname != null}
                disabled={submitting}
              />
            </FormField>
            <FormField
              id="patron-firstname"
              label="First name"
              error={fieldErrors.firstname}
            >
              <Input
                id="patron-firstname"
                value={fields.firstname}
                onChange={(e) => setField("firstname", e.target.value)}
                aria-invalid={fieldErrors.firstname != null}
                disabled={submitting}
              />
            </FormField>
            <FormField
              id="patron-preferred-name"
              label="Preferred name"
              error={fieldErrors.preferred_name}
            >
              <Input
                id="patron-preferred-name"
                value={fields.preferred_name}
                onChange={(e) => setField("preferred_name", e.target.value)}
                aria-invalid={fieldErrors.preferred_name != null}
                disabled={submitting}
              />
            </FormField>
            <FormField
              id="patron-cardnumber"
              label="Card number"
              error={fieldErrors.cardnumber}
            >
              <Input
                id="patron-cardnumber"
                value={fields.cardnumber}
                onChange={(e) => setField("cardnumber", e.target.value)}
                aria-invalid={fieldErrors.cardnumber != null}
                disabled={submitting}
              />
            </FormField>
            <FormField
              id="patron-userid"
              label="Userid"
              error={fieldErrors.userid}
            >
              <Input
                id="patron-userid"
                value={fields.userid}
                onChange={(e) => setField("userid", e.target.value)}
                aria-invalid={fieldErrors.userid != null}
                disabled={submitting}
              />
            </FormField>
            <FormField
              id="patron-email"
              label="Email"
              error={fieldErrors.email}
            >
              <Input
                id="patron-email"
                type="email"
                value={fields.email}
                onChange={(e) => setField("email", e.target.value)}
                aria-invalid={fieldErrors.email != null}
                disabled={submitting}
              />
            </FormField>
            <FormField
              id="patron-phone"
              label="Phone"
              error={fieldErrors.phone}
            >
              <Input
                id="patron-phone"
                value={fields.phone}
                onChange={(e) => setField("phone", e.target.value)}
                aria-invalid={fieldErrors.phone != null}
                disabled={submitting}
              />
            </FormField>
            <FormField
              id="patron-mobile"
              label="Mobile"
              error={fieldErrors.mobile}
            >
              <Input
                id="patron-mobile"
                value={fields.mobile}
                onChange={(e) => setField("mobile", e.target.value)}
                aria-invalid={fieldErrors.mobile != null}
                disabled={submitting}
              />
            </FormField>
            <FormField
              id="patron-library"
              label="Library"
              required={isCreate}
              error={fieldErrors.library_id}
            >
              <Select
                value={fields.library_id}
                disabled={submitting || optionsPending || optionsUnavailable}
                onValueChange={(value) => {
                  if (value != null) {
                    setField("library_id", value);
                  }
                }}
              >
                <SelectTrigger
                  id="patron-library"
                  className="w-full"
                  aria-invalid={fieldErrors.library_id != null}
                >
                  <SelectValue placeholder="Select library">
                    {(value: string | null) =>
                      optionsUnavailable
                        ? "Unavailable"
                        : value
                          ? (libraries?.find((lib) => lib.id === value)?.name ??
                            value)
                          : "Select library"
                    }
                  </SelectValue>
                </SelectTrigger>
                <SelectContent alignItemWithTrigger={false}>
                  {(libraries ?? []).map((lib) => (
                    <SelectItem key={lib.id} value={lib.id}>
                      {lib.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>
            <FormField
              id="patron-category"
              label="Category"
              required={isCreate}
              error={fieldErrors.category_id}
            >
              <Select
                value={fields.category_id}
                disabled={submitting || optionsPending || optionsUnavailable}
                onValueChange={(value) => {
                  if (value != null) {
                    setField("category_id", value);
                  }
                }}
              >
                <SelectTrigger
                  id="patron-category"
                  className="w-full"
                  aria-invalid={fieldErrors.category_id != null}
                >
                  <SelectValue placeholder="Select category">
                    {(value: string | null) =>
                      optionsUnavailable
                        ? "Unavailable"
                        : value
                          ? (categories?.find(
                              (cat) => cat.patron_category_id === value,
                            )?.name ?? value)
                          : "Select category"
                    }
                  </SelectValue>
                </SelectTrigger>
                <SelectContent alignItemWithTrigger={false}>
                  {(categories ?? []).map((cat) => (
                    <SelectItem
                      key={cat.patron_category_id}
                      value={cat.patron_category_id}
                    >
                      {cat.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>
            <FormField
              id="patron-expiry"
              label="Expiry date"
              error={fieldErrors.expiry_date}
            >
              <Input
                id="patron-expiry"
                type="date"
                value={fields.expiry_date}
                onChange={(e) => setField("expiry_date", e.target.value)}
                aria-invalid={fieldErrors.expiry_date != null}
                disabled={submitting}
              />
            </FormField>

            {canUpdate ? (
              <>
                <div className="sm:col-span-2">
                  <p className="text-sm font-medium text-foreground">
                    Academic information
                  </p>
                </div>
                <FormField
                  id="patron-educational-level"
                  label="Educational level"
                  error={fieldErrors.educational_level}
                >
                  <Select
                    value={academic.educational_level}
                    disabled={submitting || academicOptionsUnavailable}
                    onValueChange={(value) => {
                      if (value == null) {
                        return;
                      }
                      if (value === "") {
                        setAcademic({ ...EMPTY_ACADEMIC });
                        return;
                      }
                      const cleared = clearDependentAcademicFilters(
                        academicFilterSlice(academic),
                        "academicLevel",
                      );
                      setAcademic({
                        ...mergeAcademicClears(academic, cleared),
                        educational_level: value,
                      });
                    }}
                  >
                    <SelectTrigger
                      id="patron-educational-level"
                      className="w-full"
                      aria-invalid={fieldErrors.educational_level != null}
                    >
                      <SelectValue placeholder="Select level">
                        {(value: string | null) =>
                          academicOptionsUnavailable
                            ? "Unavailable"
                            : value
                              ? (academicLevels.find(
                                  (level) => level.code === value,
                                )?.name ?? value)
                              : "Select level"
                        }
                      </SelectValue>
                    </SelectTrigger>
                    <SelectContent alignItemWithTrigger={false}>
                      <SelectItem value="">None</SelectItem>
                      {academicLevels.map((level) => (
                        <SelectItem key={level.code} value={level.code}>
                          {level.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </FormField>
                {showFormDepartment ? (
                  <FormField
                    id="patron-academic-department"
                    label="Department"
                    error={fieldErrors.department}
                  >
                    <Select
                      value={academic.department}
                      disabled={submitting || academicOptionsUnavailable}
                      onValueChange={(value) => {
                        if (value == null) {
                          return;
                        }
                        if (value === "") {
                          const cleared = clearDependentAcademicFilters(
                            academicFilterSlice(academic),
                            "academicDepartment",
                          );
                          setAcademic({
                            ...mergeAcademicClears(academic, cleared),
                            department: "",
                          });
                          return;
                        }
                        const cleared = clearDependentAcademicFilters(
                          academicFilterSlice(academic),
                          "academicDepartment",
                        );
                        setAcademic({
                          ...mergeAcademicClears(academic, cleared),
                          department: value,
                        });
                      }}
                    >
                      <SelectTrigger
                        id="patron-academic-department"
                        className="w-full"
                        aria-invalid={fieldErrors.department != null}
                      >
                        <SelectValue placeholder="Select department">
                          {(value: string | null) =>
                            value
                              ? (academicDepartments.find(
                                  (dept) => dept.code === value,
                                )?.name ?? value)
                              : "Select department"
                          }
                        </SelectValue>
                      </SelectTrigger>
                      <SelectContent alignItemWithTrigger={false}>
                        <SelectItem value="">None</SelectItem>
                        {academicDepartments.map((dept) => (
                          <SelectItem key={dept.code} value={dept.code}>
                            {dept.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </FormField>
                ) : null}
                {showFormProgram ? (
                  <FormField
                    id="patron-course"
                    label="Program"
                    error={fieldErrors.course_code}
                  >
                    <Select
                      value={academic.course_code}
                      disabled={submitting || academicOptionsUnavailable}
                      onValueChange={(value) => {
                        if (value == null) {
                          return;
                        }
                        if (value === "") {
                          const cleared = clearDependentAcademicFilters(
                            academicFilterSlice(academic),
                            "programCode",
                          );
                          setAcademic({
                            ...mergeAcademicClears(academic, cleared),
                            course_code: "",
                          });
                          return;
                        }
                        const cleared = clearDependentAcademicFilters(
                          academicFilterSlice(academic),
                          "programCode",
                        );
                        setAcademic({
                          ...mergeAcademicClears(academic, cleared),
                          course_code: value,
                        });
                      }}
                    >
                      <SelectTrigger
                        id="patron-course"
                        className="w-full"
                        aria-invalid={fieldErrors.course_code != null}
                      >
                        <SelectValue placeholder="Select program">
                          {(value: string | null) =>
                            value
                              ? (academicPrograms.find(
                                  (program) => program.code === value,
                                )?.name ?? value)
                              : "Select program"
                          }
                        </SelectValue>
                      </SelectTrigger>
                      <SelectContent alignItemWithTrigger={false}>
                        <SelectItem value="">None</SelectItem>
                        {academicPrograms.map((program) => (
                          <SelectItem key={program.code} value={program.code}>
                            {program.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </FormField>
                ) : null}
                {showFormYear ? (
                  <FormField
                    id="patron-year-level"
                    label="Year level"
                    error={fieldErrors.year_level}
                  >
                    <Select
                      value={academic.year_level}
                      disabled={submitting || academicOptionsUnavailable}
                      onValueChange={(value) => {
                        if (value == null) {
                          return;
                        }
                        setAcademic((prev) => ({
                          ...prev,
                          year_level: value === "" ? "" : value,
                        }));
                      }}
                    >
                      <SelectTrigger
                        id="patron-year-level"
                        className="w-full"
                        aria-invalid={fieldErrors.year_level != null}
                      >
                        <SelectValue placeholder="Select year">
                          {(value: string | null) =>
                            value ? `Year ${value}` : "Select year"
                          }
                        </SelectValue>
                      </SelectTrigger>
                      <SelectContent alignItemWithTrigger={false}>
                        <SelectItem value="">None</SelectItem>
                        {academicYears.map((year) => (
                          <SelectItem key={year} value={String(year)}>
                            Year {year}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </FormField>
                ) : null}
                {showFormGrade ? (
                  <FormField
                    id="patron-grade-level"
                    label="Grade level"
                    error={fieldErrors.grade_level}
                  >
                    <Select
                      value={academic.grade_level}
                      disabled={submitting || academicOptionsUnavailable}
                      onValueChange={(value) => {
                        if (value == null) {
                          return;
                        }
                        setAcademic((prev) => ({
                          ...prev,
                          grade_level: value === "" ? "" : value,
                        }));
                      }}
                    >
                      <SelectTrigger
                        id="patron-grade-level"
                        className="w-full"
                        aria-invalid={fieldErrors.grade_level != null}
                      >
                        <SelectValue placeholder="Select grade">
                          {(value: string | null) =>
                            value
                              ? (academicGrades.find(
                                  (grade) => grade.code === value,
                                )?.name ?? value)
                              : "Select grade"
                          }
                        </SelectValue>
                      </SelectTrigger>
                      <SelectContent alignItemWithTrigger={false}>
                        <SelectItem value="">None</SelectItem>
                        {academicGrades.map((grade) => (
                          <SelectItem key={grade.code} value={grade.code}>
                            {grade.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </FormField>
                ) : null}
                {showFormStrand ? (
                  <FormField
                    id="patron-strand"
                    label="Strand"
                    error={fieldErrors.strand}
                  >
                    <Select
                      value={academic.strand}
                      disabled={submitting || academicOptionsUnavailable}
                      onValueChange={(value) => {
                        if (value == null) {
                          return;
                        }
                        setAcademic((prev) => ({
                          ...prev,
                          strand: value === "" ? "" : value,
                        }));
                      }}
                    >
                      <SelectTrigger
                        id="patron-strand"
                        className="w-full"
                        aria-invalid={fieldErrors.strand != null}
                      >
                        <SelectValue placeholder="Select strand">
                          {(value: string | null) =>
                            value
                              ? (academicStrands.find((s) => s.code === value)
                                  ?.name ?? value)
                              : "Select strand"
                          }
                        </SelectValue>
                      </SelectTrigger>
                      <SelectContent alignItemWithTrigger={false}>
                        <SelectItem value="">None</SelectItem>
                        {academicStrands.map((strand) => (
                          <SelectItem key={strand.code} value={strand.code}>
                            {strand.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </FormField>
                ) : null}
                {!usesProgramYears && !showFormGrade ? (
                  <div className="sm:col-span-2" />
                ) : null}
                <FormField
                  id="patron-academic-year"
                  label="Academic year"
                  error={fieldErrors.academic_year}
                >
                  <Input
                    id="patron-academic-year"
                    value={academic.academic_year}
                    onChange={(e) =>
                      setAcademic((prev) => ({
                        ...prev,
                        academic_year: e.target.value,
                      }))
                    }
                    aria-invalid={fieldErrors.academic_year != null}
                    disabled={submitting}
                    placeholder="Optional"
                  />
                </FormField>
              </>
            ) : null}

            {canSensitive ? (
              <>
                <FormField
                  id="patron-dob"
                  label="Date of birth"
                  error={fieldErrors.date_of_birth}
                >
                  <Input
                    id="patron-dob"
                    type="date"
                    value={fields.date_of_birth}
                    onChange={(e) =>
                      setField("date_of_birth", e.target.value)
                    }
                    aria-invalid={fieldErrors.date_of_birth != null}
                    disabled={submitting}
                  />
                </FormField>
                <div className="sm:col-span-2" />
                <FormField
                  id="patron-address"
                  label="Address"
                  error={fieldErrors.address}
                >
                  <Input
                    id="patron-address"
                    value={fields.address}
                    onChange={(e) => setField("address", e.target.value)}
                    aria-invalid={fieldErrors.address != null}
                    disabled={submitting}
                  />
                </FormField>
                <FormField
                  id="patron-address2"
                  label="Address 2"
                  error={fieldErrors.address2}
                >
                  <Input
                    id="patron-address2"
                    value={fields.address2}
                    onChange={(e) => setField("address2", e.target.value)}
                    aria-invalid={fieldErrors.address2 != null}
                    disabled={submitting}
                  />
                </FormField>
                <FormField
                  id="patron-city"
                  label="City"
                  error={fieldErrors.city}
                >
                  <Input
                    id="patron-city"
                    value={fields.city}
                    onChange={(e) => setField("city", e.target.value)}
                    aria-invalid={fieldErrors.city != null}
                    disabled={submitting}
                  />
                </FormField>
                <FormField
                  id="patron-state"
                  label="State"
                  error={fieldErrors.state}
                >
                  <Input
                    id="patron-state"
                    value={fields.state}
                    onChange={(e) => setField("state", e.target.value)}
                    aria-invalid={fieldErrors.state != null}
                    disabled={submitting}
                  />
                </FormField>
                <FormField
                  id="patron-postal"
                  label="Postal code"
                  error={fieldErrors.postal_code}
                >
                  <Input
                    id="patron-postal"
                    value={fields.postal_code}
                    onChange={(e) => setField("postal_code", e.target.value)}
                    aria-invalid={fieldErrors.postal_code != null}
                    disabled={submitting}
                  />
                </FormField>
                <FormField
                  id="patron-country"
                  label="Country"
                  error={fieldErrors.country}
                >
                  <Input
                    id="patron-country"
                    value={fields.country}
                    onChange={(e) => setField("country", e.target.value)}
                    aria-invalid={fieldErrors.country != null}
                    disabled={submitting}
                  />
                </FormField>
                <FormField
                  id="patron-staff-notes"
                  label="Staff notes"
                  error={fieldErrors.staff_notes}
                >
                  <Textarea
                    id="patron-staff-notes"
                    value={fields.staff_notes}
                    onChange={(e) => setField("staff_notes", e.target.value)}
                    aria-invalid={fieldErrors.staff_notes != null}
                    disabled={submitting}
                    className="min-h-20"
                  />
                </FormField>
              </>
            ) : null}
          </div>
        </div>

        <DialogFooter className="border-t border-border px-4 py-3">
          {confirming ? (
            <p className="mb-2 w-full text-sm text-foreground sm:mb-0 sm:mr-auto">
              Save this patron to Koha?
            </p>
          ) : null}
          {duplicateConflict && mode === "create" ? (
            <Button
              type="button"
              variant="secondary"
              disabled={submitting}
              onClick={handleConfirmDuplicate}
            >
              Confirm duplicate
            </Button>
          ) : null}
          {confirming ? (
            <Button
              type="button"
              variant="outline"
              disabled={submitting}
              onClick={() => setConfirming(false)}
            >
              Back
            </Button>
          ) : (
            <Button
              type="button"
              variant="outline"
              disabled={submitting}
              onClick={() => onOpenChange(false)}
            >
              Cancel
            </Button>
          )}
          <Button
            type="button"
            disabled={submitting}
            onClick={handleSaveClick}
          >
            Save
          </Button>
        </DialogFooter>
      </DialogContent>
  );
}