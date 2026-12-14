"use client";

import { useEffect, useState } from "react";
import { HugeiconsIcon } from "@hugeicons/react";
import { BookOpen01Icon } from "@hugeicons/core-free-icons";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ApiError, fetchApi } from "@/lib/api";
import type {
  AcademicCatalogOption,
  AcademicOptionsResponse,
} from "@/lib/academic/types";

type ProgramChoice = AcademicCatalogOption & {
  level: "COLLEGE" | "GRADUATE";
  department: string;
};

function parseYears(value: string): number[] | null {
  const parts = value
    .split(",")
    .map((part) => part.trim())
    .filter((part) => part !== "");
  if (parts.length === 0) {
    return null;
  }
  const years: number[] = [];
  for (const part of parts) {
    if (!/^\d+$/.test(part)) {
      return null;
    }
    const year = Number.parseInt(part, 10);
    if (year < 1) {
      return null;
    }
    years.push(year);
  }
  return years;
}

async function loadDegreePrograms(): Promise<{
  programs: ProgramChoice[];
  collegeDepartments: AcademicCatalogOption[];
  graduateDepartments: AcademicCatalogOption[];
}> {
  const college = await fetchApi<AcademicOptionsResponse>(
    "/academic/options?level=COLLEGE",
  );
  const graduate = await fetchApi<AcademicOptionsResponse>(
    "/academic/options?level=GRADUATE",
  );
  const programs = new Map<string, ProgramChoice>();
  for (const row of college.programs ?? []) {
    programs.set(row.code, {
      ...row,
      level: "COLLEGE",
      department: "",
    });
  }
  for (const department of college.departments ?? []) {
    const options = await fetchApi<AcademicOptionsResponse>(
      `/academic/options?level=COLLEGE&department=${encodeURIComponent(department.code)}`,
    );
    for (const row of options.programs ?? []) {
      const existing = programs.get(row.code);
      programs.set(row.code, {
        ...row,
        level: "COLLEGE",
        department:
          row.code === "CAREGIVING-II"
            ? (existing?.department ?? "")
            : department.code,
      });
    }
  }
  for (const department of graduate.departments ?? []) {
    const options = await fetchApi<AcademicOptionsResponse>(
      `/academic/options?level=GRADUATE&department=${encodeURIComponent(department.code)}`,
    );
    for (const row of options.programs ?? []) {
      programs.set(row.code, {
        ...row,
        level: "GRADUATE",
        department: department.code,
      });
    }
  }
  return {
    programs: [...programs.values()].sort((left, right) =>
      left.code.localeCompare(right.code),
    ),
    collegeDepartments: college.departments ?? [],
    graduateDepartments: graduate.departments ?? [],
  };
}

export function ProgramCatalogEditor() {
  const [programs, setPrograms] = useState<ProgramChoice[]>([]);
  const [collegeDepartments, setCollegeDepartments] = useState<
    AcademicCatalogOption[]
  >([]);
  const [graduateDepartments, setGraduateDepartments] = useState<
    AcademicCatalogOption[]
  >([]);
  const [programCode, setProgramCode] = useState("");
  const [department, setDepartment] = useState("");
  const [yearsText, setYearsText] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void loadDegreePrograms()
      .then((loaded) => {
        if (cancelled) {
          return;
        }
        setPrograms(loaded.programs);
        setCollegeDepartments(loaded.collegeDepartments);
        setGraduateDepartments(loaded.graduateDepartments);
        setError(null);
      })
      .catch((caught: unknown) => {
        if (cancelled) {
          return;
        }
        setError(
          caught instanceof Error
            ? caught.message
            : "Academic catalog options are unavailable.",
        );
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const selected = programs.find((program) => program.code === programCode);
  const departments =
    selected?.level === "GRADUATE" ? graduateDepartments : collegeDepartments;

  async function handleProgramChange(code: string) {
    setProgramCode(code);
    const program = programs.find((row) => row.code === code);
    setDepartment(program?.department ?? "");
    setYearsText("");
    if (!code) {
      return;
    }
    try {
      const options = await fetchApi<AcademicOptionsResponse>(
        `/academic/options?program=${encodeURIComponent(code)}`,
      );
      setYearsText((options.years ?? []).join(", "));
    } catch (caught: unknown) {
      setError(
        caught instanceof Error
          ? caught.message
          : "Academic catalog options are unavailable.",
      );
    }
  }

  async function handleSave() {
    if (!programCode) {
      setError("Select a program.");
      return;
    }
    const years = parseYears(yearsText);
    if (years == null) {
      setError("Enter allowed years as whole numbers, separated by commas.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await fetchApi(`/academic/programs/${encodeURIComponent(programCode)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          department_code: department === "" ? null : department,
          years,
        }),
      });
      toast.success("Program saved.");
      const loaded = await loadDegreePrograms();
      setPrograms(loaded.programs);
      setCollegeDepartments(loaded.collegeDepartments);
      setGraduateDepartments(loaded.graduateDepartments);
    } catch (caught: unknown) {
      const message =
        caught instanceof ApiError
          ? (caught.detail?.message ?? caught.message)
          : caught instanceof Error
            ? caught.message
            : "That program update is not valid.";
      setError(message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="rounded-xl border border-border bg-card p-6">
      <div className="flex items-center gap-2">
        <HugeiconsIcon icon={BookOpen01Icon} className="size-5 text-primary" />
        <h2 className="font-display text-xl font-semibold">Program catalog</h2>
      </div>
      <p className="mt-2 text-sm text-muted-foreground">
        Assign a department and replace allowed years for a degree program.
        Caregiving NC II can stay unmapped until a department is chosen.
      </p>
      {error ? (
        <p className="mt-3 text-sm text-destructive" role="alert">
          {error}
        </p>
      ) : null}
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="catalog-program">Program</Label>
          <Select
            value={programCode}
            disabled={loading || saving}
            onValueChange={(value) => {
              if (value != null) {
                void handleProgramChange(value);
              }
            }}
          >
            <SelectTrigger id="catalog-program" className="w-full">
              <SelectValue placeholder="Select program">
                {(value: string | null) =>
                  value
                    ? (programs.find((program) => program.code === value)?.name ??
                      value)
                    : "Select program"
                }
              </SelectValue>
            </SelectTrigger>
            <SelectContent alignItemWithTrigger={false}>
              {programs.map((program) => (
                <SelectItem key={program.code} value={program.code}>
                  {program.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="catalog-department">Department</Label>
          <Select
            value={department}
            disabled={loading || saving || !programCode}
            onValueChange={(value) => {
              if (value != null) {
                setDepartment(value);
              }
            }}
          >
            <SelectTrigger id="catalog-department" className="w-full">
              <SelectValue placeholder="Select department">
                {(value: string | null) =>
                  value
                    ? (departments.find((row) => row.code === value)?.name ??
                      value)
                    : "Select department"
                }
              </SelectValue>
            </SelectTrigger>
            <SelectContent alignItemWithTrigger={false}>
              {selected?.code === "CAREGIVING-II" && selected.department === "" ? (
                <SelectItem value="">None</SelectItem>
              ) : null}
              {departments.map((row) => (
                <SelectItem key={row.code} value={row.code}>
                  {row.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5 sm:col-span-2">
          <Label htmlFor="catalog-years">Allowed years</Label>
          <Input
            id="catalog-years"
            value={yearsText}
            disabled={loading || saving || !programCode}
            onChange={(event) => setYearsText(event.target.value)}
            placeholder="1, 2, 3, 4"
          />
        </div>
      </div>
      <Button
        type="button"
        className="mt-4"
        disabled={loading || saving || !programCode}
        onClick={() => {
          void handleSave();
        }}
      >
        Save program
      </Button>
    </div>
  );
}
