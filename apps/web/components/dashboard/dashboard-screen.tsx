"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { HugeiconsIcon } from "@hugeicons/react";
import {
  Alert02Icon,
  ArrowReloadHorizontalIcon,
  BookOpen01Icon,
  Bookmark01Icon,
  IdentityCardIcon,
} from "@hugeicons/core-free-icons";
import { Bar, BarChart, XAxis, YAxis } from "recharts";

import { ModuleFrame } from "@/components/layout/module-frame";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchApi } from "@/lib/api";
import {
  dashboardBlocks,
  showQuickActions,
  snapshotCards,
  type SnapshotKey,
} from "@/lib/dashboard/blocks";
import {
  RANGE_OPTIONS,
  type ComparisonRow,
  type DashboardPayload,
  type RangeKey,
} from "@/lib/dashboard/types";

const SNAPSHOT_GRID = {
  1: "grid grid-cols-1 gap-4",
  2: "grid grid-cols-2 gap-4",
  3: "grid grid-cols-2 gap-4 lg:grid-cols-3",
  4: "grid grid-cols-2 gap-4 lg:grid-cols-4",
  5: "grid grid-cols-2 gap-4 lg:grid-cols-5",
} as const;

const SNAPSHOT_ICONS: Record<
  SnapshotKey,
  typeof BookOpen01Icon
> = {
  items: BookOpen01Icon,
  active_loans: ArrowReloadHorizontalIcon,
  overdue_loans: Alert02Icon,
  open_holds: Bookmark01Icon,
  patrons: IdentityCardIcon,
};

const CIRCULATION_CHART_CONFIG = {
  checkouts: { label: "Checkouts", color: "var(--chart-1)" },
} satisfies ChartConfig;

const COMPARISON_CHART_CONFIG = {
  active_loans: { label: "Active loans", color: "var(--chart-1)" },
  overdue_loans: { label: "Overdue loans", color: "var(--chart-2)" },
} satisfies ChartConfig;

const QUICK_ACTIONS = [
  {
    href: "/circulation",
    label: "Checkout / check-in",
    permission: "circulation.view",
  },
  { href: "/patrons", label: "Patron lookup", permission: "patrons.view" },
  { href: "/inventory", label: "Inventory", permission: "inventory.view" },
  { href: "/reports", label: "Reports", permission: "reports.view" },
] as const;

const ACTION_LABELS: Record<string, string> = {
  checkout: "Checkout",
  checkin: "Check-in",
  renew: "Renew",
};

const KOHA_STATUS_LABELS: Record<string, string> = {
  connected: "Connected",
  degraded: "Partial",
  unavailable: "Unavailable",
  not_checked: "Not checked",
};

type DashboardScreenProps = {
  title: string;
  description: string;
  permissions: string[];
  departmentId: string | null;
};

function formatManilaDate(isoDate: string): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Manila",
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(new Date(`${isoDate}T00:00:00+08:00`));
}

function formatManilaDateTime(iso: string): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Manila",
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(iso));
}

function payloadMatchesScope(
  payload: DashboardPayload | undefined,
  departmentId: string | null,
  range: RangeKey,
): boolean {
  if (!payload) {
    return false;
  }
  if (payload.range !== range) {
    return false;
  }
  return (payload.department.id ?? null) === departmentId;
}

function comparisonChartRows(rows: ComparisonRow[]) {
  const mapped = rows.filter((row) => row.branch_mapped);
  const showOverdue = mapped.some((row) => row.overdue_loans !== null);
  const unmapped = rows.filter((row) => !row.branch_mapped);
  return { mapped, showOverdue, unmapped };
}

function KohaAlert() {
  return (
    <Alert variant="destructive">
      <AlertDescription>
        Koha is not responding. Library Hub activity is still shown. Koha
        metrics are hidden until the next successful check.
      </AlertDescription>
    </Alert>
  );
}

function UnmappedNotice() {
  return (
    <p className="text-sm text-muted-foreground">
      This department has no Koha branch mapping. Koha metrics stay hidden until
      a branch code is set.
    </p>
  );
}

function SnapshotGrid({ payload }: { payload: DashboardPayload }) {
  const cards = snapshotCards(payload);
  const count = Math.min(Math.max(cards.length, 1), 5) as keyof typeof SNAPSHOT_GRID;

  return (
    <div className={SNAPSHOT_GRID[count]}>
      {cards.map((card) => {
        const icon = SNAPSHOT_ICONS[card.key];
        return (
          <Card key={card.key} className="p-4">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-muted">
              <HugeiconsIcon
                icon={icon}
                strokeWidth={2}
                className="size-4 text-primary"
              />
            </span>
            <p className="font-display mt-3 text-3xl font-semibold tracking-tight text-foreground">
              {card.value.toLocaleString()}
            </p>
            <p className="mt-0.5 text-xs text-muted-foreground">{card.label}</p>
          </Card>
        );
      })}
    </div>
  );
}

function SourceLine({ generatedAt }: { generatedAt: string }) {
  return (
    <p className="text-xs text-muted-foreground">
      Source: Koha · checked {formatManilaDateTime(generatedAt)}
    </p>
  );
}

function CirculationCard({
  payload,
  empty,
}: {
  payload: DashboardPayload;
  empty: boolean;
}) {
  const circulation = payload.circulation;
  if (!circulation) {
    return null;
  }

  const description = `${payload.department.name} · ${formatManilaDate(payload.range_start)} – ${formatManilaDate(payload.range_end)}`;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Circulation</CardTitle>
        <CardDescription>{description}</CardDescription>
        <CardAction className="font-display text-2xl font-semibold tabular-nums text-foreground">
          {circulation.total.toLocaleString()}
        </CardAction>
      </CardHeader>
      <CardContent>
        {empty ? (
          <p className="text-sm text-muted-foreground">
            No checkouts in this range.
          </p>
        ) : (
          <ChartContainer
            config={CIRCULATION_CHART_CONFIG}
            className="aspect-[5/2] max-h-64 w-full"
          >
            <BarChart data={circulation.days} accessibilityLayer>
              <XAxis
                dataKey="date"
                interval={payload.range === "30d" ? 4 : 0}
                tickFormatter={(value) =>
                  new Intl.DateTimeFormat("en-US", {
                    timeZone: "Asia/Manila",
                    month: "short",
                    day: "numeric",
                  }).format(new Date(`${value}T00:00:00+08:00`))
                }
              />
              <YAxis allowDecimals={false} width={32} />
              <ChartTooltip
                content={
                  <ChartTooltipContent
                    labelFormatter={(value) => String(value)}
                  />
                }
              />
              <Bar
                dataKey="checkouts"
                fill="var(--color-checkouts)"
                isAnimationActive={false}
              />
            </BarChart>
          </ChartContainer>
        )}
      </CardContent>
    </Card>
  );
}

function ComparisonSection({ rows }: { rows: ComparisonRow[] }) {
  const { mapped, showOverdue, unmapped } = comparisonChartRows(rows);
  const chartConfig: ChartConfig = showOverdue
    ? COMPARISON_CHART_CONFIG
    : { active_loans: COMPARISON_CHART_CONFIG.active_loans };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Department comparison</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {mapped.length > 0 ? (
          <ChartContainer
            config={chartConfig}
            className="aspect-auto min-h-[12rem] w-full"
            style={{ height: Math.max(120, mapped.length * 40) }}
          >
            <BarChart
              accessibilityLayer
              layout="vertical"
              data={mapped}
              margin={{ left: 0, right: 8 }}
            >
              <XAxis type="number" allowDecimals={false} hide />
              <YAxis
                type="category"
                dataKey="code"
                width={72}
                tickLine={false}
                axisLine={false}
                tick={{ fontSize: 12 }}
              />
              <ChartTooltip
                content={
                  <ChartTooltipContent
                    labelFormatter={(_value, payload) => {
                      const row = payload?.[0]?.payload as
                        | ComparisonRow
                        | undefined;
                      return row?.name ?? String(_value);
                    }}
                  />
                }
              />
              <ChartLegend content={<ChartLegendContent />} />
              <Bar
                dataKey="active_loans"
                stackId="loans"
                fill="var(--color-active_loans)"
                isAnimationActive={false}
              />
              {showOverdue ? (
                <Bar
                  dataKey="overdue_loans"
                  stackId="loans"
                  fill="var(--color-overdue_loans)"
                  isAnimationActive={false}
                />
              ) : null}
            </BarChart>
          </ChartContainer>
        ) : null}
        {unmapped.length > 0 ? (
          <ul className="space-y-1 text-sm text-muted-foreground">
            {unmapped.map((row) => (
              <li key={row.department_id}>{row.code}</li>
            ))}
          </ul>
        ) : null}
      </CardContent>
    </Card>
  );
}

function QuickActionsPanel({ permissions }: { permissions: string[] }) {
  const actions = QUICK_ACTIONS.filter((item) =>
    permissions.includes(item.permission),
  );
  if (actions.length === 0) {
    return null;
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Quick actions</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="grid gap-3 sm:grid-cols-2">
          {actions.map((action) => (
            <Button
              key={action.href}
              variant="outline"
              className="h-auto justify-start px-3 py-3"
              nativeButton={false}
              render={<Link href={action.href} />}
            >
              {action.label}
            </Button>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

function ActivitySection({ payload }: { payload: DashboardPayload }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Recent activity</CardTitle>
      </CardHeader>
      <CardContent>
        {payload.activity.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No circulation activity for this scope.
          </p>
        ) : (
          <ul className="space-y-3">
            {payload.activity.map((row) => (
              <li
                key={row.id}
                className="flex flex-col gap-0.5 border-b border-border/60 pb-3 last:border-0 last:pb-0"
              >
                <span className="text-sm font-medium text-foreground">
                  {ACTION_LABELS[row.action] ?? row.action} · {row.actor_name}
                </span>
                <span className="text-xs text-muted-foreground">
                  {formatManilaDateTime(row.occurred_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function KohaStatusValue({ status }: { status: string }) {
  const label = KOHA_STATUS_LABELS[status] ?? status;
  if (status === "degraded") {
    return <Badge variant="secondary">{label}</Badge>;
  }
  return <span className="text-sm font-medium text-foreground">{label}</span>;
}

function StatusSection({
  payload,
  permissions,
}: {
  payload: DashboardPayload;
  permissions: string[];
}) {
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between">
        <CardTitle>Integration status</CardTitle>
        {permissions.includes("integrations.view") ? (
          <Button
            variant="link"
            size="sm"
            className="h-auto px-0"
            nativeButton={false}
            render={<Link href="/integrations">Details</Link>}
          />
        ) : null}
      </CardHeader>
      <CardContent className="grid gap-4 sm:grid-cols-2">
        <div>
          <p className="text-xs text-muted-foreground">Koha</p>
          <div className="mt-1">
            <KohaStatusValue status={payload.koha.status} />
          </div>
        </div>
        <div>
          <p className="text-xs text-muted-foreground">PostgreSQL</p>
          <p className="mt-1 text-sm font-medium text-foreground">Healthy</p>
        </div>
      </CardContent>
    </Card>
  );
}

function DashboardSkeleton() {
  return (
    <div className="flex flex-col gap-5">
      <Skeleton className="h-24 w-full" />
      <Skeleton className="h-48 w-full" />
      <Skeleton className="h-40 w-full" />
    </div>
  );
}

function DashboardBody({
  payload,
  permissions,
}: {
  payload: DashboardPayload;
  permissions: string[];
}) {
  const blocks = dashboardBlocks(payload);
  const quickActionsEnabled = showQuickActions(payload, permissions);
  const permittedQuickActions = QUICK_ACTIONS.filter((item) =>
    permissions.includes(item.permission),
  );
  const showComparisonCard =
    blocks.includes("comparison") && payload.comparison !== null;
  const showQuickActionsCard =
    quickActionsEnabled && permittedQuickActions.length > 0;
  const showLowerWide = showComparisonCard || showQuickActionsCard;
  const upperBlocks = blocks.filter(
    (block) =>
      block !== "comparison" && block !== "activity" && block !== "status",
  );

  return (
    <div className="flex flex-col gap-5">
      {upperBlocks.map((block) => {
        switch (block) {
          case "koha-alert":
            return <KohaAlert key={block} />;
          case "unmapped":
            return <UnmappedNotice key={block} />;
          case "snapshots":
            return <SnapshotGrid key={block} payload={payload} />;
          case "source":
            return (
              <SourceLine key={block} generatedAt={payload.generated_at} />
            );
          case "circulation":
            return (
              <CirculationCard key={block} payload={payload} empty={false} />
            );
          case "circulation-empty":
            return (
              <CirculationCard key={block} payload={payload} empty={true} />
            );
          default:
            return null;
        }
      })}

      {showLowerWide || blocks.includes("activity") ? (
        <div
          className={
            showLowerWide ? "grid gap-5 lg:grid-cols-3" : "grid gap-5"
          }
        >
          {showComparisonCard && payload.comparison ? (
            <div className="lg:col-span-2">
              <ComparisonSection rows={payload.comparison} />
            </div>
          ) : showQuickActionsCard ? (
            <div className="lg:col-span-2">
              <QuickActionsPanel permissions={permissions} />
            </div>
          ) : null}
          {blocks.includes("activity") ? (
            <ActivitySection payload={payload} />
          ) : null}
        </div>
      ) : null}

      {blocks.includes("status") ? (
        <StatusSection payload={payload} permissions={permissions} />
      ) : null}
    </div>
  );
}

export function DashboardScreen({
  title,
  description,
  permissions,
  departmentId,
}: DashboardScreenProps) {
  const [range, setRange] = useState<RangeKey>("14d");
  const [scopeStamp, setScopeStamp] = useState(0);
  const [resolvedStamp, setResolvedStamp] = useState(-1);
  const [trackedDepartmentId, setTrackedDepartmentId] =
    useState(departmentId);
  const refreshOnNextFetchRef = useRef(false);
  const lastFetchedScopeRef = useRef<{
    departmentId: string | null;
    range: RangeKey;
  } | null>(null);
  const liveScopeRef = useRef({
    departmentId,
    range,
    scopeStamp,
  });
  // Kept in sync each render so in-flight responses compare against the screen scope.
  // eslint-disable-next-line react-hooks/refs -- intentional live scope for async queryFn
  liveScopeRef.current = { departmentId, range, scopeStamp };

  if (trackedDepartmentId !== departmentId) {
    setTrackedDepartmentId(departmentId);
    setScopeStamp((stamp) => stamp + 1);
    // eslint-disable-next-line react-hooks/refs -- clear refresh intent on department change
    refreshOnNextFetchRef.current = false;
  }

  const query = useQuery({
    queryKey: ["dashboard", departmentId, range],
    retry: false,
    queryFn: async () => {
      const scopeAtStart = { departmentId, range };
      const stampAtStart = scopeStamp;
      const refresh = refreshOnNextFetchRef.current;
      const data = await fetchApi<DashboardPayload>(
        `/dashboard?range=${range}${refresh ? "&refresh=true" : ""}`,
      );
      refreshOnNextFetchRef.current = false;
      const live = liveScopeRef.current;
      if (
        scopeAtStart.departmentId === live.departmentId &&
        scopeAtStart.range === live.range &&
        stampAtStart === live.scopeStamp
      ) {
        lastFetchedScopeRef.current = scopeAtStart;
        setResolvedStamp(stampAtStart);
      }
      return data;
    },
    placeholderData: (previousData) => {
      const last = lastFetchedScopeRef.current;
      if (
        last &&
        last.departmentId === departmentId &&
        last.range === range &&
        previousData !== undefined &&
        payloadMatchesScope(previousData, departmentId, range)
      ) {
        return previousData;
      }
      return undefined;
    },
  });

  const dataMatchesScope = payloadMatchesScope(
    query.data,
    departmentId,
    range,
  );

  if (!query.isFetching && dataMatchesScope && resolvedStamp !== scopeStamp) {
    setResolvedStamp(scopeStamp);
  }

  const scopeFetchPending =
    query.isFetching && resolvedStamp !== scopeStamp;

  const showSkeleton =
    !query.isError &&
    (query.isPending || !dataMatchesScope || scopeFetchPending);

  const headerActions = (
    <>
      <Select
        value={range}
        onValueChange={(value) => {
          if (value != null) {
            refreshOnNextFetchRef.current = false;
            setRange(value as RangeKey);
            setScopeStamp((stamp) => stamp + 1);
          }
        }}
      >
        <SelectTrigger size="sm" className="min-w-32">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {RANGE_OPTIONS.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Button
        type="button"
        disabled={query.isFetching}
        onClick={() => {
          refreshOnNextFetchRef.current = true;
          void query.refetch();
        }}
      >
        Refresh
      </Button>
      {permissions.includes("catalog.view") ? (
        <Button
          variant="outline"
          nativeButton={false}
          render={<Link href="/catalog" />}
        >
          Search catalog
        </Button>
      ) : null}
      {permissions.includes("circulation.view") ? (
        <Button
          variant="outline"
          nativeButton={false}
          render={<Link href="/circulation" />}
        >
          Circulation desk
        </Button>
      ) : null}
    </>
  );

  return (
    <ModuleFrame
      eyebrow="Overview"
      title={title}
      description={description}
      actions={headerActions}
      hideModuleSentence
    >
      <div className="flex flex-col gap-5">
        {query.isError ? (
          <Alert variant="destructive">
            <AlertDescription className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <span>{query.error.message}</span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void query.refetch()}
              >
                Retry
              </Button>
            </AlertDescription>
          </Alert>
        ) : null}
        {showSkeleton ? (
          <DashboardSkeleton />
        ) : !query.isError && query.data ? (
          <DashboardBody payload={query.data} permissions={permissions} />
        ) : null}
      </div>
    </ModuleFrame>
  );
}