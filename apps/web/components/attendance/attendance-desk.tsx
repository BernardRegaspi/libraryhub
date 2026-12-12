"use client";

/* eslint-disable react-hooks/set-state-in-effect -- attendance panels load data when opened or filters change */

import {
  Fragment,
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useRouter, useSearchParams } from "next/navigation";

import { apiErrorMessage } from "@/components/circulation/api-error";
import { ModuleFrame } from "@/components/layout/module-frame";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { fetchApi } from "@/lib/api";
import { exportAttendanceVisits } from "@/lib/attendance/export-visits";
import { patronFilterLabel } from "@/lib/attendance/patron-label";
import {
  fetchSessionLimits,
  saveSessionLimits,
} from "@/lib/attendance/session-limits";
import {
  formatAttendanceTimestamp,
  formatElapsed,
  visitDisplayName,
} from "@/lib/attendance/format";
import {
  attendanceTabs,
  parseAttendanceTab,
  type AttendanceTabId,
} from "@/lib/attendance/tabs";
import type {
  AttendanceActivateResponse,
  AttendanceActiveResponse,
  AttendanceCrossDepartment,
  AttendanceDevice,
  AttendanceDevicesResponse,
  AttendanceExceptionVisit,
  AttendanceExceptionsResponse,
  AttendanceVisit,
  AttendanceVisitDetailResponse,
  AttendanceVisitsPage,
  VisitHistoryFilters,
} from "@/lib/attendance/types";
import type { PatronDirectoryItem, PatronSearchResponse } from "@/lib/patrons/types";

type AttendanceDeskProps = {
  permissions: string[];
};

type CorrectionType = "flag_review" | "close" | "adjust_time";

const VISIT_STATUSES = [
  { value: "", label: "Any status" },
  { value: "active", label: "Active" },
  { value: "completed", label: "Completed" },
  { value: "needs_review", label: "Needs review" },
  { value: "corrected", label: "Corrected" },
];

function StaleBadge() {
  return (
    <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-xs font-medium text-amber-800 dark:text-amber-300">
      Stale
    </span>
  );
}

function LoadingCard({ label }: { label: string }) {
  return (
    <div className="rounded-xl border border-border bg-card p-4 text-sm text-muted-foreground">
      {label}
    </div>
  );
}

function ErrorAlert({ message }: { message: string }) {
  return (
    <p className="text-sm text-destructive" role="alert">
      {message}
    </p>
  );
}

type CorrectionDialogProps = {
  visitId: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  canCorrect: boolean;
  onCorrected: () => void;
};

function CorrectionDialog({
  visitId,
  open,
  onOpenChange,
  canCorrect,
  onCorrected,
}: CorrectionDialogProps) {
  const [loading, setLoading] = useState(false);
  const [detail, setDetail] = useState<AttendanceVisitDetailResponse | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);
  const [correctionType, setCorrectionType] =
    useState<CorrectionType>("flag_review");
  const [reason, setReason] = useState("");
  const [checkOutAt, setCheckOutAt] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open || !visitId) {
      setDetail(null);
      setError(null);
      setReason("");
      setCheckOutAt("");
      setCorrectionType("flag_review");
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    void fetchApi<AttendanceVisitDetailResponse>(`/attendance/visits/${visitId}`)
      .then((body) => {
        if (!cancelled) {
          setDetail(body);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setDetail(null);
          setError(apiErrorMessage(err));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [open, visitId]);

  const submitCorrection = async () => {
    if (!visitId || !canCorrect || submitting || reason.trim().length === 0) {
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const payload: Record<string, unknown> = {
        correction_type: correctionType,
        reason: reason.trim(),
      };
      if (correctionType === "adjust_time") {
        if (!checkOutAt) {
          setError("Check-out time is required for adjust time.");
          setSubmitting(false);
          return;
        }
        payload.check_out_at = new Date(checkOutAt).toISOString();
      }
      await fetchApi(`/attendance/visits/${visitId}/corrections`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      onCorrected();
      onOpenChange(false);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Correct visit</DialogTitle>
          <DialogDescription>
            Apply a staff correction with a required reason.
          </DialogDescription>
        </DialogHeader>
        {loading ? (
          <p className="text-sm text-muted-foreground">Loading visit…</p>
        ) : null}
        {error ? <ErrorAlert message={error} /> : null}
        {detail && !loading ? (
          <div className="space-y-4">
            <p className="text-sm text-muted-foreground">
              {visitDisplayName(
                detail.visit.patron_label,
                detail.visit.koha_patron_id,
              )}{" "}
              · Checked in {formatAttendanceTimestamp(detail.visit.check_in_at)}
            </p>
            {detail.corrections.length > 0 ? (
              <ul className="max-h-32 space-y-1 overflow-y-auto rounded-md border border-border p-2 text-xs text-muted-foreground">
                {detail.corrections.map((row) => (
                  <li key={row.id}>
                    {row.correction_type} · {formatAttendanceTimestamp(row.created_at)}
                    {row.reason ? ` · ${row.reason}` : ""}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-muted-foreground">No earlier corrections.</p>
            )}
            {canCorrect ? (
              <div className="space-y-3">
                <label className="space-y-1 text-sm">
                  <span className="text-muted-foreground">Correction type</span>
                  <Select
                    value={correctionType}
                    onValueChange={(value) => {
                      if (!value) {
                        return;
                      }
                      setCorrectionType(value as CorrectionType);
                    }}
                  >
                    <SelectTrigger className="w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="flag_review">Flag for review</SelectItem>
                      <SelectItem value="close">Close visit</SelectItem>
                      <SelectItem value="adjust_time">Adjust check-out time</SelectItem>
                    </SelectContent>
                  </Select>
                </label>
                {correctionType === "adjust_time" ? (
                  <label className="space-y-1 text-sm">
                    <span className="text-muted-foreground">Check-out time</span>
                    <Input
                      type="datetime-local"
                      value={checkOutAt}
                      onChange={(event) => setCheckOutAt(event.target.value)}
                    />
                  </label>
                ) : null}
                <label className="space-y-1 text-sm">
                  <span className="text-muted-foreground">Reason</span>
                  <Input
                    value={reason}
                    onChange={(event) => setReason(event.target.value)}
                    placeholder="Required"
                  />
                </label>
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">
                You do not have permission to correct visits.
              </p>
            )}
          </div>
        ) : null}
        {canCorrect && detail ? (
          <DialogFooter>
            <Button
              type="button"
              disabled={submitting || reason.trim().length === 0}
              onClick={() => void submitCorrection()}
            >
              Save correction
            </Button>
          </DialogFooter>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

function ActivePanel({
  canCorrect,
  onCorrect,
}: {
  canCorrect: boolean;
  onCorrect: (visitId: string) => void;
}) {
  const [items, setItems] = useState<AttendanceVisit[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const body = await fetchApi<AttendanceActiveResponse>(
        "/attendance/visits/active",
      );
      setItems(body.items);
    } catch (err) {
      setItems([]);
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);

  if (loading) {
    return <LoadingCard label="Loading active visits…" />;
  }

  return (
    <div className="space-y-4 rounded-xl border border-border bg-card p-4">
      {error ? <ErrorAlert message={error} /> : null}
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">No open visits.</p>
      ) : (
        <div className="overflow-x-auto rounded-md border border-border">
          <table className="w-full min-w-[40rem] text-left text-sm">
            <thead className="border-b border-border bg-muted/30 text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Name</th>
                <th className="px-3 py-2 font-medium">Checked in</th>
                <th className="px-3 py-2 font-medium">Device</th>
                <th className="px-3 py-2 font-medium">Location</th>
                <th className="px-3 py-2 font-medium">Elapsed</th>
                <th className="px-3 py-2 font-medium"> </th>
              </tr>
            </thead>
            <tbody>
              {items.map((row) => (
                <tr
                  key={row.id}
                  className="border-b border-border last:border-0"
                >
                  <td className="px-3 py-2 font-medium text-foreground">
                    {visitDisplayName(row.patron_label, row.koha_patron_id)}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {formatAttendanceTimestamp(row.check_in_at)}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {row.check_in_device || "—"}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {row.location}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {formatElapsed(row.check_in_at, nowMs)}
                  </td>
                  <td className="px-3 py-2">
                    <div className="flex flex-wrap items-center gap-2">
                      {row.stale ? <StaleBadge /> : null}
                      {canCorrect &&
                      (row.visit_status === "active" ||
                        row.visit_status === "needs_review") ? (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => onCorrect(row.id)}
                        >
                          Correct
                        </Button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Button type="button" variant="outline" size="sm" onClick={() => void load()}>
        Refresh
      </Button>
    </div>
  );
}

const EMPTY_FILTERS: VisitHistoryFilters = {
  status: "",
  device_id: "",
  patron_id: "",
  check_in_from: "",
  check_in_to: "",
};

function HistoryPanel({
  permissions,
  onCorrect,
  canCorrect,
}: {
  permissions: string[];
  onCorrect: (visitId: string) => void;
  canCorrect: boolean;
}) {
  const canExport = permissions.includes("attendance.records.export");
  const [filters, setFilters] = useState<VisitHistoryFilters>(EMPTY_FILTERS);
  const [devices, setDevices] = useState<AttendanceDevice[]>([]);
  const [items, setItems] = useState<AttendanceVisit[]>([]);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [patronQuery, setPatronQuery] = useState("");
  const [patronHits, setPatronHits] = useState<PatronDirectoryItem[]>([]);
  const [patronLabel, setPatronLabel] = useState<string | null>(null);
  const [searchBusy, setSearchBusy] = useState(false);

  useEffect(() => {
    if (!permissions.includes("attendance.devices.view")) {
      return;
    }
    let cancelled = false;
    void fetchApi<AttendanceDevicesResponse>("/attendance/devices")
      .then((body) => {
        if (!cancelled) {
          setDevices(body.items);
        }
      })
      .catch(() => {
        // Device filter stays empty when the list cannot load.
      });
    return () => {
      cancelled = true;
    };
  }, [permissions]);

  const loadHistory = useCallback(
    async (nextPage: number, activeFilters: VisitHistoryFilters) => {
      setLoading(true);
      setError(null);
      try {
        const params = new URLSearchParams({
          page: String(nextPage),
          per_page: "20",
        });
        if (activeFilters.status) {
          params.set("status", activeFilters.status);
        }
        if (activeFilters.device_id) {
          params.set("device_id", activeFilters.device_id);
        }
        if (activeFilters.patron_id) {
          params.set("patron_id", activeFilters.patron_id);
        }
        if (activeFilters.check_in_from) {
          params.set(
            "check_in_from",
            new Date(activeFilters.check_in_from).toISOString(),
          );
        }
        if (activeFilters.check_in_to) {
          params.set(
            "check_in_to",
            new Date(activeFilters.check_in_to).toISOString(),
          );
        }
        const response = await fetchApi<AttendanceVisitsPage>(
          `/attendance/visits?${params.toString()}`,
        );
        setItems(response.items);
        setPage(response.page);
        setHasNext(response.has_next);
      } catch (err) {
        setItems([]);
        setError(apiErrorMessage(err));
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    void loadHistory(1, filters);
  }, [filters, loadHistory]);

  const searchPatrons = async () => {
    const q = patronQuery.trim();
    if (!q) {
      return;
    }
    setSearchBusy(true);
    try {
      const response = await fetchApi<PatronSearchResponse>(
        `/patrons?${new URLSearchParams({
          q,
          page: "1",
          per_page: "10",
          sort: "relevance",
          direction: "desc",
        }).toString()}`,
      );
      setPatronHits(response.items);
    } catch (err) {
      setPatronHits([]);
      setError(apiErrorMessage(err));
    } finally {
      setSearchBusy(false);
    }
  };

  const pickPatron = (hit: PatronDirectoryItem) => {
    const id = String(hit.patron_id);
    setFilters((current) => ({ ...current, patron_id: id }));
    setPatronLabel(patronFilterLabel(hit));
    setPatronHits([]);
    setPatronQuery("");
  };

  const clearPatron = () => {
    setFilters((current) => ({ ...current, patron_id: "" }));
    setPatronLabel(null);
  };

  const runExport = async () => {
    if (!canExport || exporting) {
      return;
    }
    setExporting(true);
    setError(null);
    try {
      const blob = await exportAttendanceVisits(filters);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "attendance-visits.csv";
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-4 rounded-xl border border-border bg-card p-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <label className="space-y-1 text-sm">
          <span className="text-muted-foreground">Status</span>
          <Select
            value={filters.status || "__any"}
            onValueChange={(value) => {
              if (!value) {
                return;
              }
              setFilters((current) => ({
                ...current,
                status: value === "__any" ? "" : value,
              }));
            }}
          >
            <SelectTrigger className="w-full">
              <SelectValue placeholder="Any status" />
            </SelectTrigger>
            <SelectContent>
              {VISIT_STATUSES.map((row) => (
                <SelectItem
                  key={row.value || "__any"}
                  value={row.value || "__any"}
                >
                  {row.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </label>
        {devices.length > 0 ? (
          <label className="space-y-1 text-sm">
            <span className="text-muted-foreground">Device</span>
            <Select
              value={filters.device_id || "__any"}
              onValueChange={(value) => {
                if (!value) {
                  return;
                }
                setFilters((current) => ({
                  ...current,
                  device_id: value === "__any" ? "" : value,
                }));
              }}
            >
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Any device" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__any">Any device</SelectItem>
                {devices.map((device) => (
                  <SelectItem key={device.id} value={device.id}>
                    {device.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </label>
        ) : null}
        <label className="space-y-1 text-sm">
          <span className="text-muted-foreground">Check-in from</span>
          <Input
            type="datetime-local"
            value={filters.check_in_from}
            onChange={(event) =>
              setFilters((current) => ({
                ...current,
                check_in_from: event.target.value,
              }))
            }
          />
        </label>
        <label className="space-y-1 text-sm">
          <span className="text-muted-foreground">Check-in to</span>
          <Input
            type="datetime-local"
            value={filters.check_in_to}
            onChange={(event) =>
              setFilters((current) => ({
                ...current,
                check_in_to: event.target.value,
              }))
            }
          />
        </label>
      </div>

      <div className="space-y-2">
        <p className="text-xs font-medium text-muted-foreground">Patron filter</p>
        {patronLabel ? (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-foreground">{patronLabel}</span>
            <Button type="button" variant="ghost" size="sm" onClick={clearPatron}>
              Clear
            </Button>
          </div>
        ) : (
          <div className="flex flex-wrap gap-2">
            <Input
              value={patronQuery}
              onChange={(event) => setPatronQuery(event.target.value)}
              placeholder="Name search"
              className="max-w-md"
            />
            <Button
              type="button"
              variant="outline"
              disabled={searchBusy}
              onClick={() => void searchPatrons()}
            >
              Search
            </Button>
          </div>
        )}
        {patronHits.length > 0 ? (
          <ul className="divide-y divide-border rounded-md border border-border text-sm">
            {patronHits.map((hit) => (
              <li key={hit.patron_id}>
                <button
                  type="button"
                  className="flex w-full px-3 py-2 text-left hover:bg-muted/50"
                  onClick={() => pickPatron(hit)}
                >
                  {patronFilterLabel(hit)}
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </div>

      {error ? <ErrorAlert message={error} /> : null}
      {loading ? (
        <p className="text-sm text-muted-foreground">Loading visits…</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-muted-foreground">No visits match these filters.</p>
      ) : (
        <div className="overflow-x-auto rounded-md border border-border">
          <table className="w-full min-w-[48rem] text-left text-sm">
            <thead className="border-b border-border bg-muted/30 text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Name</th>
                <th className="px-3 py-2 font-medium">Checked in</th>
                <th className="px-3 py-2 font-medium">Checked out</th>
                <th className="px-3 py-2 font-medium">Status</th>
                <th className="px-3 py-2 font-medium">Device</th>
                <th className="px-3 py-2 font-medium"> </th>
              </tr>
            </thead>
            <tbody>
              {items.map((row) => (
                <tr
                  key={row.id}
                  className="border-b border-border last:border-0"
                >
                  <td className="px-3 py-2 font-medium text-foreground">
                    {visitDisplayName(row.patron_label, row.koha_patron_id)}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {formatAttendanceTimestamp(row.check_in_at)}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {formatAttendanceTimestamp(row.check_out_at)}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">
                    <span className="inline-flex items-center gap-2">
                      {row.visit_status}
                      {row.stale ? <StaleBadge /> : null}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {row.check_in_device || "—"}
                  </td>
                  <td className="px-3 py-2">
                    {canCorrect &&
                    (row.visit_status === "active" ||
                      row.visit_status === "needs_review") ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => onCorrect(row.id)}
                      >
                        Correct
                      </Button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {canExport ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={exporting}
            onClick={() => void runExport()}
          >
            Export CSV
          </Button>
        ) : null}
        {page > 1 || hasNext ? (
          <>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={page <= 1 || loading}
              onClick={() => void loadHistory(page - 1, filters)}
            >
              Previous
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={!hasNext || loading}
              onClick={() => void loadHistory(page + 1, filters)}
            >
              Next
            </Button>
          </>
        ) : null}
      </div>
    </div>
  );
}

function ExceptionsPanel({
  canCorrect,
  onCorrect,
}: {
  canCorrect: boolean;
  onCorrect: (visitId: string) => void;
}) {
  const [visits, setVisits] = useState<AttendanceExceptionVisit[]>([]);
  const [crossDepartment, setCrossDepartment] = useState<
    AttendanceCrossDepartment[]
  >([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const body = await fetchApi<AttendanceExceptionsResponse>(
        "/attendance/exceptions",
      );
      setVisits(body.visits);
      setCrossDepartment(body.cross_department);
    } catch (err) {
      setVisits([]);
      setCrossDepartment([]);
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return <LoadingCard label="Loading exceptions…" />;
  }

  return (
    <div className="space-y-6 rounded-xl border border-border bg-card p-4">
      {error ? <ErrorAlert message={error} /> : null}
      <section className="space-y-2">
        <h3 className="text-sm font-medium text-foreground">Stale and review visits</h3>
        {visits.length === 0 ? (
          <p className="text-sm text-muted-foreground">No exception visits.</p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-border">
            <table className="w-full min-w-[40rem] text-left text-sm">
              <thead className="border-b border-border bg-muted/30 text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">Name</th>
                  <th className="px-3 py-2 font-medium">Status</th>
                  <th className="px-3 py-2 font-medium">Checked in</th>
                  <th className="px-3 py-2 font-medium">Location</th>
                  <th className="px-3 py-2 font-medium"> </th>
                </tr>
              </thead>
              <tbody>
                {visits.map((row) => (
                  <tr
                    key={row.id}
                    className="border-b border-border last:border-0"
                  >
                    <td className="px-3 py-2 font-medium text-foreground">
                      {visitDisplayName(row.patron_label, row.koha_patron_id)}
                    </td>
                    <td className="px-3 py-2 text-muted-foreground">
                      <span className="inline-flex items-center gap-2">
                        {row.visit_status}
                        {row.stale ? <StaleBadge /> : null}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-muted-foreground">
                      {formatAttendanceTimestamp(row.check_in_at)}
                    </td>
                    <td className="px-3 py-2 text-muted-foreground">
                      {row.location}
                    </td>
                    <td className="px-3 py-2">
                      {canCorrect ? (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => onCorrect(row.id)}
                        >
                          Correct
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <section className="space-y-2">
        <h3 className="text-sm font-medium text-foreground">Cross-department refusals</h3>
        {crossDepartment.length === 0 ? (
          <p className="text-sm text-muted-foreground">No cross-department refusals.</p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-border">
            <table className="w-full min-w-[36rem] text-left text-sm">
              <thead className="border-b border-border bg-muted/30 text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">Patron</th>
                  <th className="px-3 py-2 font-medium">Recorded</th>
                  <th className="px-3 py-2 font-medium">Visit</th>
                </tr>
              </thead>
              <tbody>
                {crossDepartment.map((row) => (
                  <tr
                    key={row.id}
                    className="border-b border-border last:border-0"
                  >
                    <td className="px-3 py-2 text-muted-foreground">
                      Patron {row.koha_patron_id}
                    </td>
                    <td className="px-3 py-2 text-muted-foreground">
                      {formatAttendanceTimestamp(row.created_at)}
                    </td>
                    <td className="px-3 py-2 text-muted-foreground">{row.visit_id}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <Button type="button" variant="outline" size="sm" onClick={() => void load()}>
        Refresh
      </Button>
    </div>
  );
}

function DevicesPanel({ canManage }: { canManage: boolean }) {
  const [items, setItems] = useState<AttendanceDevice[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [deviceCode, setDeviceCode] = useState("");
  const [location, setLocation] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const body = await fetchApi<AttendanceDevicesResponse>("/attendance/devices");
      setItems(body.items);
    } catch (err) {
      setItems([]);
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const register = async () => {
    if (!canManage || submitting) {
      return;
    }
    if (!name.trim() || !deviceCode.trim() || !location.trim()) {
      setError("Name, device code, and location are required.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await fetchApi("/attendance/devices", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: name.trim(),
          device_code: deviceCode.trim(),
          location: location.trim(),
        }),
      });
      setName("");
      setDeviceCode("");
      setLocation("");
      await load();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  const revoke = async (deviceId: string) => {
    if (!canManage) {
      return;
    }
    setError(null);
    try {
      await fetchApi(`/attendance/devices/${deviceId}/revoke`, {
        method: "POST",
      });
      await load();
    } catch (err) {
      setError(apiErrorMessage(err));
    }
  };

  if (loading) {
    return <LoadingCard label="Loading devices…" />;
  }

  return (
    <div className="space-y-4 rounded-xl border border-border bg-card p-4">
      {error ? <ErrorAlert message={error} /> : null}
      {canManage ? (
        <div className="grid gap-3 sm:grid-cols-3">
          <Input
            placeholder="Station name"
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
          <Input
            placeholder="Device code"
            value={deviceCode}
            onChange={(event) => setDeviceCode(event.target.value)}
          />
          <Input
            placeholder="Location"
            value={location}
            onChange={(event) => setLocation(event.target.value)}
          />
          <Button
            type="button"
            className="sm:col-span-3 sm:max-w-xs"
            disabled={submitting}
            onClick={() => void register()}
          >
            Register device
          </Button>
        </div>
      ) : null}
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">No devices registered.</p>
      ) : (
        <div className="overflow-x-auto rounded-md border border-border">
          <table className="w-full min-w-[40rem] text-left text-sm">
            <thead className="border-b border-border bg-muted/30 text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Name</th>
                <th className="px-3 py-2 font-medium">Code</th>
                <th className="px-3 py-2 font-medium">Location</th>
                <th className="px-3 py-2 font-medium">Status</th>
                <th className="px-3 py-2 font-medium">Last seen</th>
                <th className="px-3 py-2 font-medium"> </th>
              </tr>
            </thead>
            <tbody>
              {items.map((row) => (
                <tr
                  key={row.id}
                  className="border-b border-border last:border-0"
                >
                  <td className="px-3 py-2 font-medium text-foreground">
                    {row.name}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {row.device_code}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {row.location}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">{row.status}</td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {formatAttendanceTimestamp(row.last_seen_at)}
                  </td>
                  <td className="px-3 py-2">
                    {canManage && row.status === "active" ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => void revoke(row.id)}
                      >
                        Revoke
                      </Button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

type SessionLimitSelectValue = "none" | "4" | "5";

function sessionLimitFromHours(hours: 4 | 5 | null): SessionLimitSelectValue {
  if (hours === 4 || hours === 5) {
    return String(hours) as SessionLimitSelectValue;
  }
  return "none";
}

function hoursFromSessionLimit(value: SessionLimitSelectValue): 4 | 5 | null {
  if (value === "4") {
    return 4;
  }
  if (value === "5") {
    return 5;
  }
  return null;
}

function sessionLimitLabel(value: string | null | undefined): string {
  if (value === "4") {
    return "4 hours";
  }
  if (value === "5") {
    return "5 hours";
  }
  return "No limit";
}

function SessionLimitsPanel() {
  const [studentLimit, setStudentLimit] =
    useState<SessionLimitSelectValue>("none");
  const [facultyLimit, setFacultyLimit] =
    useState<SessionLimitSelectValue>("none");
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [limitsLoaded, setLimitsLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const body = await fetchSessionLimits();
      setStudentLimit(sessionLimitFromHours(body.student_limit_hours));
      setFacultyLimit(sessionLimitFromHours(body.faculty_limit_hours));
      setUpdatedAt(body.updated_at);
      setLimitsLoaded(true);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const save = async () => {
    if (submitting || !limitsLoaded) {
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const body = await saveSessionLimits({
        student_limit_hours: hoursFromSessionLimit(studentLimit),
        faculty_limit_hours: hoursFromSessionLimit(facultyLimit),
      });
      setStudentLimit(sessionLimitFromHours(body.student_limit_hours));
      setFacultyLimit(sessionLimitFromHours(body.faculty_limit_hours));
      setUpdatedAt(body.updated_at);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return <LoadingCard label="Loading session limits…" />;
  }

  const updatedLine = updatedAt
    ? `Last updated ${formatAttendanceTimestamp(updatedAt)}`
    : "Not saved yet.";

  return (
    <div className="space-y-4 rounded-xl border border-border bg-card p-4">
      {limitsLoaded ? (
        <p className="text-sm text-muted-foreground">{updatedLine}</p>
      ) : null}
      {error ? <ErrorAlert message={error} /> : null}
      {limitsLoaded ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="space-y-1 text-sm">
              <span className="text-muted-foreground">Students</span>
              <Select
                value={studentLimit}
                onValueChange={(value) => {
                  if (value === "none" || value === "4" || value === "5") {
                    setStudentLimit(value);
                  }
                }}
              >
                <SelectTrigger className="w-full" aria-label="Students">
                  <SelectValue>
                    {(value: string | null) => sessionLimitLabel(value)}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">No limit</SelectItem>
                  <SelectItem value="4">4 hours</SelectItem>
                  <SelectItem value="5">5 hours</SelectItem>
                </SelectContent>
              </Select>
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-muted-foreground">Faculty / staff</span>
              <Select
                value={facultyLimit}
                onValueChange={(value) => {
                  if (value === "none" || value === "4" || value === "5") {
                    setFacultyLimit(value);
                  }
                }}
              >
                <SelectTrigger className="w-full" aria-label="Faculty / staff">
                  <SelectValue>
                    {(value: string | null) => sessionLimitLabel(value)}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">No limit</SelectItem>
                  <SelectItem value="4">4 hours</SelectItem>
                  <SelectItem value="5">5 hours</SelectItem>
                </SelectContent>
              </Select>
            </label>
          </div>
          <Button
            type="button"
            className="sm:max-w-xs"
            disabled={submitting}
            onClick={() => void save()}
          >
            Save
          </Button>
        </>
      ) : null}
    </div>
  );
}

function KioskPanel() {
  const router = useRouter();
  const [items, setItems] = useState<AttendanceDevice[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activating, setActivating] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const body = await fetchApi<AttendanceDevicesResponse>("/attendance/devices");
      setItems(body.items.filter((row) => row.status === "active"));
    } catch (err) {
      setItems([]);
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const activate = async (deviceId: string) => {
    setActivating(deviceId);
    setError(null);
    try {
      await fetchApi<AttendanceActivateResponse>("/attendance/kiosk/activate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ device_id: deviceId }),
      });
      router.push("/attendance/station");
    } catch (err) {
      setError(apiErrorMessage(err));
      setActivating(null);
    }
  };

  if (loading) {
    return <LoadingCard label="Loading kiosk devices…" />;
  }

  return (
    <div className="space-y-4 rounded-xl border border-border bg-card p-4">
      {error ? <ErrorAlert message={error} /> : null}
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">No active devices to activate.</p>
      ) : (
        <div className="overflow-x-auto rounded-md border border-border">
          <table className="w-full min-w-[36rem] text-left text-sm">
            <thead className="border-b border-border bg-muted/30 text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Name</th>
                <th className="px-3 py-2 font-medium">Location</th>
                <th className="px-3 py-2 font-medium">Session</th>
                <th className="px-3 py-2 font-medium"> </th>
              </tr>
            </thead>
            <tbody>
              {items.map((row) => (
                <tr
                  key={row.id}
                  className="border-b border-border last:border-0"
                >
                  <td className="px-3 py-2 font-medium text-foreground">
                    {row.name}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {row.location}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {row.has_active_session ? "Active" : "Idle"}
                  </td>
                  <td className="px-3 py-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={activating !== null}
                      onClick={() => void activate(row.id)}
                    >
                      {activating === row.id ? "Activating…" : "Activate"}
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function AttendanceDesk({ permissions }: AttendanceDeskProps) {
  const searchParams = useSearchParams();
  const router = useRouter();
  const tabs = useMemo(() => attendanceTabs(permissions), [permissions]);
  const tab = parseAttendanceTab(searchParams, permissions);
  const canCorrect = permissions.includes("attendance.records.correct");
  const [correctionVisitId, setCorrectionVisitId] = useState<string | null>(
    null,
  );
  const [correctionOpen, setCorrectionOpen] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  const setTab = useCallback(
    (next: AttendanceTabId) => {
      const params = new URLSearchParams(searchParams.toString());
      params.set("tab", next);
      router.replace(`?${params.toString()}`);
    },
    [router, searchParams],
  );

  const openCorrection = (visitId: string) => {
    setCorrectionVisitId(visitId);
    setCorrectionOpen(true);
  };

  const onCorrected = () => {
    setRefreshKey((value) => value + 1);
  };

  return (
    <>
      <ModuleFrame
        eyebrow="Library"
        title="Attendance desk"
        description="Open visits, history, exceptions, and kiosk stations for the active department."
        hideModuleSentence
      />
      <div className="space-y-4 px-4 pb-8 sm:px-6 lg:px-8">
        <nav className="flex flex-wrap gap-2" aria-label="Attendance tabs">
          {tabs.map((item) => (
            <Button
              key={item.id}
              type="button"
              variant={item.id === tab ? "default" : "outline"}
              onClick={() => setTab(item.id)}
            >
              {item.label}
            </Button>
          ))}
        </nav>
        <Fragment key={refreshKey}>
          {tab === "active" ? (
            <ActivePanel canCorrect={canCorrect} onCorrect={openCorrection} />
          ) : null}
          {tab === "history" ? (
            <HistoryPanel
              permissions={permissions}
              canCorrect={canCorrect}
              onCorrect={openCorrection}
            />
          ) : null}
          {tab === "exceptions" ? (
            <ExceptionsPanel
              canCorrect={canCorrect}
              onCorrect={openCorrection}
            />
          ) : null}
          {tab === "devices" ? (
            <DevicesPanel
              canManage={permissions.includes("attendance.devices.manage")}
            />
          ) : null}
          {tab === "kiosk" ? <KioskPanel /> : null}
          {tab === "limits" ? <SessionLimitsPanel /> : null}
        </Fragment>
      </div>
      <CorrectionDialog
        visitId={correctionVisitId}
        open={correctionOpen}
        onOpenChange={setCorrectionOpen}
        canCorrect={canCorrect}
        onCorrected={onCorrected}
      />
    </>
  );
}
