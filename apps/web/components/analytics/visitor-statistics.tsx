"use client";

import { type ReactNode, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, XAxis, YAxis } from "recharts";

import { apiErrorMessage } from "@/components/circulation/api-error";
import { ModuleFrame } from "@/components/layout/module-frame";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  fetchAnalyticsCharts,
  fetchAnalyticsSummary,
  type AnalyticsCharts,
} from "@/lib/attendance/analytics-api";
import {
  ANALYTICS_PRESET_OPTIONS,
  analyticsQuery,
  type AnalyticsPreset,
} from "@/lib/attendance/analytics-range";
import { formatAttendanceTimestamp } from "@/lib/attendance/format";

type VisitorStatisticsProps = {
  permissions: string[];
};

const HOUR_CHART_CONFIG = {
  check_ins: { label: "Check-ins", color: "var(--chart-1)" },
} satisfies ChartConfig;

const VISITS_CHART_CONFIG = {
  visits: { label: "Visits", color: "var(--chart-1)" },
} satisfies ChartConfig;

const SUMMARY_CARDS = [
  {
    key: "active_students" as const,
    title: "Active students",
    hint: "Visits open now",
    format: (value: number) => value.toLocaleString(),
  },
  {
    key: "total_visits" as const,
    title: "Total visits",
    hint: undefined,
    format: (value: number) => value.toLocaleString(),
  },
  {
    key: "unique_visitors" as const,
    title: "Unique visitors",
    hint: undefined,
    format: (value: number) => value.toLocaleString(),
  },
  {
    key: "completed_hours" as const,
    title: "Completed hours",
    hint: undefined,
    format: (value: number) =>
      value.toLocaleString(undefined, { maximumFractionDigits: 2 }),
  },
];

function breakdownChartTitle(grouping: AnalyticsCharts["breakdown_grouping"]): string {
  return grouping === "department"
    ? "Visits by department"
    : "Visits by location";
}

function breakdownAxisLabel(
  grouping: AnalyticsCharts["breakdown_grouping"],
): string {
  return grouping === "department" ? "Department" : "Location";
}

function LoadingText() {
  return <p className="text-sm text-muted-foreground">Loading</p>;
}

function EmptyText() {
  return (
    <p className="text-sm text-muted-foreground">No visits in this range.</p>
  );
}

function ErrorRetry({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry: () => void;
}) {
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-destructive" role="alert">
        {apiErrorMessage(error)}
      </p>
      <Button type="button" variant="outline" size="sm" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

type ChartSectionProps = {
  title: string;
  rangeLabel: string | undefined;
  loading: boolean;
  error: unknown;
  empty: boolean;
  hasData: boolean;
  onRetry: () => void;
  chart: ReactNode;
  table: ReactNode;
};

function ChartSection({
  title,
  rangeLabel,
  loading,
  error,
  empty,
  hasData,
  onRetry,
  chart,
  table,
}: ChartSectionProps) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {rangeLabel ? <CardDescription>{rangeLabel}</CardDescription> : null}
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {loading && !hasData ? (
          <LoadingText />
        ) : error && !hasData ? (
          <ErrorRetry error={error} onRetry={onRetry} />
        ) : empty ? (
          <EmptyText />
        ) : (
          <>
            {chart}
            {table}
          </>
        )}
        {error && hasData ? (
          <ErrorRetry error={error} onRetry={onRetry} />
        ) : null}
      </CardContent>
    </Card>
  );
}

export function VisitorStatistics({ permissions: _permissions }: VisitorStatisticsProps) {
  void _permissions;

  const [preset, setPreset] = useState<AnalyticsPreset>("today");
  const [customStart, setCustomStart] = useState("");
  const [customEnd, setCustomEnd] = useState("");
  const [location, setLocation] = useState("all");

  const queryString = useMemo(
    () =>
      analyticsQuery({
        preset,
        start: customStart || undefined,
        end: customEnd || undefined,
        location,
      }),
    [preset, customStart, customEnd, location],
  );

  const summaryQuery = useQuery({
    queryKey: ["attendance", "analytics", "summary", queryString],
    queryFn: () => fetchAnalyticsSummary(queryString),
    placeholderData: (previous) => previous,
    retry: false,
  });

  const chartsQuery = useQuery({
    queryKey: ["attendance", "analytics", "charts", queryString],
    queryFn: () => fetchAnalyticsCharts(queryString),
    placeholderData: (previous) => previous,
    retry: false,
  });

  const summary = summaryQuery.isPlaceholderData
    ? undefined
    : summaryQuery.data;
  const charts = chartsQuery.isPlaceholderData ? undefined : chartsQuery.data;
  const locations = summary?.locations ?? [];
  const rangeSummaryEmpty =
    summary !== undefined && summary.total_visits === 0;

  const summaryLoading =
    summaryQuery.isPending || summaryQuery.isPlaceholderData;
  const summaryError = summaryQuery.isError ? summaryQuery.error : null;
  const chartsLoading =
    chartsQuery.isPending || chartsQuery.isPlaceholderData;
  const chartsError = chartsQuery.isError ? chartsQuery.error : null;
  const chartsEmpty = charts?.empty ?? false;

  return (
    <>
      <ModuleFrame
        eyebrow="Insights"
        title="Visitor statistics"
        description="Visit counts, open visits, and completed hours from attendance records."
        hideModuleSentence
      />
      <div className="flex w-full min-w-0 flex-col gap-6 px-4 pb-8 sm:px-6 lg:px-8">
        <div className="flex min-w-0 flex-col gap-3">
          <div className="flex min-w-0 flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end">
            <div className="flex min-w-0 flex-col gap-1">
              <label
                htmlFor="analytics-date-preset"
                className="text-xs font-medium text-muted-foreground"
              >
                Date range
              </label>
              <Select
                value={preset}
                onValueChange={(value) => {
                  if (value == null) {
                    return;
                  }
                  setPreset(value as AnalyticsPreset);
                }}
              >
                <SelectTrigger
                  id="analytics-date-preset"
                  className="h-9 w-full min-w-0 text-sm sm:w-44"
                >
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {ANALYTICS_PRESET_OPTIONS.map((option) => (
                    <SelectItem key={option.value} value={option.value}>
                      {option.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            {preset === "custom" ? (
              <>
                <div className="flex min-w-0 flex-col gap-1">
                  <label
                    htmlFor="analytics-start"
                    className="text-xs font-medium text-muted-foreground"
                  >
                    Start
                  </label>
                  <Input
                    id="analytics-start"
                    type="date"
                    className="h-9 w-full sm:w-40"
                    value={customStart}
                    onChange={(event) => setCustomStart(event.target.value)}
                  />
                </div>
                <div className="flex min-w-0 flex-col gap-1">
                  <label
                    htmlFor="analytics-end"
                    className="text-xs font-medium text-muted-foreground"
                  >
                    End
                  </label>
                  <Input
                    id="analytics-end"
                    type="date"
                    className="h-9 w-full sm:w-40"
                    value={customEnd}
                    onChange={(event) => setCustomEnd(event.target.value)}
                  />
                </div>
              </>
            ) : null}
            <div className="flex min-w-0 flex-col gap-1">
              <label
                htmlFor="analytics-location"
                className="text-xs font-medium text-muted-foreground"
              >
                Location
              </label>
              <Select
                value={location}
                onValueChange={(value) => {
                  if (value == null) {
                    return;
                  }
                  setLocation(value);
                }}
              >
                <SelectTrigger
                  id="analytics-location"
                  className="h-9 w-full min-w-0 text-sm sm:w-48"
                >
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All locations</SelectItem>
                  {locations.map((item) => (
                    <SelectItem key={item} value={item}>
                      {item}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          {summary?.as_of ? (
            <p className="text-xs text-muted-foreground">
              As of {formatAttendanceTimestamp(summary.as_of)}
            </p>
          ) : null}
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {SUMMARY_CARDS.map((card) => {
            const value = summary?.[card.key];
            const showValue = value !== undefined && !summaryLoading;
            const showEmptyText =
              card.key !== "active_students" && showValue && rangeSummaryEmpty;
            return (
              <Card key={card.key} className="p-4">
                <p className="text-sm font-medium text-foreground">{card.title}</p>
                {card.hint ? (
                  <p className="mt-0.5 text-xs text-muted-foreground">{card.hint}</p>
                ) : null}
                <div className="mt-3">
                  {summaryLoading ? (
                    <LoadingText />
                  ) : summaryError && value === undefined ? (
                    <ErrorRetry
                      error={summaryError}
                      onRetry={() => void summaryQuery.refetch()}
                    />
                  ) : showValue ? (
                    <div className="flex flex-col gap-2">
                      <p className="font-display text-3xl font-semibold tabular-nums tracking-tight text-foreground">
                        {card.format(value)}
                      </p>
                      {showEmptyText ? <EmptyText /> : null}
                    </div>
                  ) : (
                    <LoadingText />
                  )}
                </div>
                {summaryError && value !== undefined ? (
                  <div className="mt-3">
                    <ErrorRetry
                      error={summaryError}
                      onRetry={() => void summaryQuery.refetch()}
                    />
                  </div>
                ) : null}
              </Card>
            );
          })}
        </div>

        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <ChartSection
            title="Check-ins by hour"
            rangeLabel={charts?.range_label}
            loading={chartsLoading}
            error={chartsError}
            empty={chartsEmpty}
            hasData={Boolean(charts && !charts.empty && charts.hours.length > 0)}
            onRetry={() => void chartsQuery.refetch()}
            chart={
              <ChartContainer
                config={HOUR_CHART_CONFIG}
                className="aspect-[5/2] max-h-64 w-full"
              >
                <BarChart data={charts?.hours ?? []} accessibilityLayer>
                  <XAxis dataKey="hour" label={{ value: "Hour", position: "insideBottom", offset: -4 }} />
                  <YAxis allowDecimals={false} width={32} label={{ value: "Check-ins", angle: -90, position: "insideLeft" }} />
                  <ChartTooltip content={<ChartTooltipContent />} />
                  <Bar
                    dataKey="check_ins"
                    fill="var(--color-check_ins)"
                    isAnimationActive={false}
                  />
                </BarChart>
              </ChartContainer>
            }
            table={
              <BucketTable
                columns={[
                  { header: "Hour", cell: (row) => String((row as { hour: number }).hour) },
                  { header: "Check-ins", cell: (row) => String((row as { check_ins: number }).check_ins) },
                ]}
                rows={charts?.hours ?? []}
              />
            }
          />

          <ChartSection
            title="Visits by weekday"
            rangeLabel={charts?.range_label}
            loading={chartsLoading}
            error={chartsError}
            empty={chartsEmpty}
            hasData={Boolean(charts && !charts.empty && charts.weekdays.length > 0)}
            onRetry={() => void chartsQuery.refetch()}
            chart={
              <ChartContainer
                config={VISITS_CHART_CONFIG}
                className="aspect-[5/2] max-h-64 w-full"
              >
                <BarChart data={charts?.weekdays ?? []} accessibilityLayer>
                  <XAxis dataKey="weekday" label={{ value: "Weekday", position: "insideBottom", offset: -4 }} />
                  <YAxis allowDecimals={false} width={32} label={{ value: "Visits", angle: -90, position: "insideLeft" }} />
                  <ChartTooltip content={<ChartTooltipContent />} />
                  <Bar
                    dataKey="visits"
                    fill="var(--color-visits)"
                    isAnimationActive={false}
                  />
                </BarChart>
              </ChartContainer>
            }
            table={
              <BucketTable
                columns={[
                  { header: "Weekday", cell: (row) => (row as { weekday: string }).weekday },
                  { header: "Visits", cell: (row) => String((row as { visits: number }).visits) },
                ]}
                rows={charts?.weekdays ?? []}
              />
            }
          />

          <ChartSection
            title="Visit duration"
            rangeLabel={charts?.range_label}
            loading={chartsLoading}
            error={chartsError}
            empty={chartsEmpty}
            hasData={Boolean(
              charts && !charts.empty && charts.duration_bands.length > 0,
            )}
            onRetry={() => void chartsQuery.refetch()}
            chart={
              <ChartContainer
                config={VISITS_CHART_CONFIG}
                className="aspect-[5/2] max-h-64 w-full"
              >
                <BarChart data={charts?.duration_bands ?? []} accessibilityLayer>
                  <XAxis dataKey="label" interval={0} angle={-25} textAnchor="end" height={56} label={{ value: "Duration", position: "insideBottom", offset: -4 }} />
                  <YAxis allowDecimals={false} width={32} label={{ value: "Visits", angle: -90, position: "insideLeft" }} />
                  <ChartTooltip content={<ChartTooltipContent />} />
                  <Bar
                    dataKey="visits"
                    fill="var(--color-visits)"
                    isAnimationActive={false}
                  />
                </BarChart>
              </ChartContainer>
            }
            table={
              <BucketTable
                columns={[
                  { header: "Duration", cell: (row) => (row as { label: string }).label },
                  { header: "Visits", cell: (row) => String((row as { visits: number }).visits) },
                ]}
                rows={charts?.duration_bands ?? []}
              />
            }
          />

          <ChartSection
            title={
              charts
                ? breakdownChartTitle(charts.breakdown_grouping)
                : "Visits by location"
            }
            rangeLabel={charts?.range_label}
            loading={chartsLoading}
            error={chartsError}
            empty={chartsEmpty}
            hasData={Boolean(charts && !charts.empty && charts.breakdown.length > 0)}
            onRetry={() => void chartsQuery.refetch()}
            chart={
              <ChartContainer
                config={VISITS_CHART_CONFIG}
                className="aspect-[5/2] max-h-64 w-full"
              >
                <BarChart data={charts?.breakdown ?? []} accessibilityLayer>
                  <XAxis dataKey="label" interval={0} angle={-25} textAnchor="end" height={56} label={{
                    value: charts ? breakdownAxisLabel(charts.breakdown_grouping) : "Location",
                    position: "insideBottom",
                    offset: -4,
                  }} />
                  <YAxis allowDecimals={false} width={32} label={{ value: "Visits", angle: -90, position: "insideLeft" }} />
                  <ChartTooltip content={<ChartTooltipContent />} />
                  <Bar
                    dataKey="visits"
                    fill="var(--color-visits)"
                    isAnimationActive={false}
                  />
                </BarChart>
              </ChartContainer>
            }
            table={
              <BucketTable
                columns={[
                  {
                    header: charts
                      ? breakdownAxisLabel(charts.breakdown_grouping)
                      : "Location",
                    cell: (row) => (row as { label: string }).label,
                  },
                  { header: "Visits", cell: (row) => String((row as { visits: number }).visits) },
                ]}
                rows={charts?.breakdown ?? []}
              />
            }
          />
        </div>
      </div>
    </>
  );
}

function BucketTable({
  columns,
  rows,
}: {
  columns: { header: string; cell: (row: unknown) => string }[];
  rows: unknown[];
}) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          {columns.map((column) => (
            <TableHead key={column.header}>{column.header}</TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row, index) => (
          <TableRow key={index}>
            {columns.map((column) => (
              <TableCell key={column.header}>{column.cell(row)}</TableCell>
            ))}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}