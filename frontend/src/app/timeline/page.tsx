"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  CalendarRange,
  Compass,
  EyeOff,
  Loader2,
  Scale,
  TrendingUp,
  UploadCloud,
} from "lucide-react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceArea,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { CoverageMeter } from "@/components/CoverageMeter";
import {
  formatMonthLong,
  formatMonthShort,
  getInsights,
  getMetrics,
} from "@/lib/api";
import type { GapItem, InsightItem, MetricsResponse } from "@/lib/types";

interface ChartPoint {
  month: string;
  label: string;
  meeting_hours: number;
  journal_avg_energy: number | null;
  journal_entry_count: number;
  spend_total: number;
  project_finishes: number;
  hasGap: boolean;
  gapNote: string | null;
  turningPointCount: number;
  turningPointTitle: string | null;
}

const INSIGHT_TYPE_STYLE = {
  conflict: {
    label: "Conflict",
    icon: Scale,
    badge: "bg-rose-100 text-rose-800 border-rose-300",
  },
  blind_spot: {
    label: "Blind spot",
    icon: EyeOff,
    badge: "bg-amber-100 text-amber-900 border-amber-300",
  },
  turning_point: {
    label: "Turning point",
    icon: Compass,
    badge: "bg-indigo-50 text-indigo-800 border-indigo-200",
  },
  pattern: {
    label: "Pattern",
    icon: TrendingUp,
    badge: "bg-teal-50 text-teal-800 border-teal-200",
  },
} as const;

const STRENGTH_STYLE = {
  Strong: "bg-emerald-50 text-emerald-800 border-emerald-200",
  Mixed: "bg-amber-50 text-amber-800 border-amber-200",
  Thin: "bg-stone-100 text-stone-700 border-stone-300",
} as const;

interface CustomTooltipProps {
  active?: boolean;
  payload?: Array<{ payload?: ChartPoint }>;
}

function TimelineTooltip({ active, payload }: CustomTooltipProps) {
  if (!active || !payload || payload.length === 0) return null;
  const point = payload[0]?.payload;
  if (!point) return null;

  return (
    <div className="max-w-xs rounded-xl border border-rule bg-paper/95 p-3 shadow-lg backdrop-blur-sm">
      <div className="flex items-center justify-between gap-3 border-b border-rule pb-1.5">
        <span className="font-serif text-sm font-semibold text-ink">
          {formatMonthLong(point.month)}
        </span>
        {point.hasGap && (
          <span className="rounded-full border border-rose-300 bg-rose-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-rose-800">
            Gap
          </span>
        )}
      </div>
      <div className="mt-2 space-y-1 text-xs">
        <div className="flex items-center justify-between gap-4">
          <span className="text-rose-700">Avg energy</span>
          <span className="font-mono font-semibold text-ink">
            {point.journal_avg_energy !== null
              ? point.journal_avg_energy.toFixed(2)
              : "Unrecorded"}
          </span>
        </div>
        <div className="flex items-center justify-between gap-4">
          <span className="text-teal-700">Meeting hours</span>
          <span className="font-mono font-semibold text-ink">
            {point.meeting_hours.toFixed(1)} hrs
          </span>
        </div>
        <div className="flex items-center justify-between gap-4">
          <span className="text-muted">Journal entries</span>
          <span className="font-mono text-ink">{point.journal_entry_count}</span>
        </div>
        <div className="flex items-center justify-between gap-4">
          <span className="text-muted">Spend</span>
          <span className="font-mono text-ink">${point.spend_total.toFixed(0)}</span>
        </div>
      </div>
      {point.turningPointTitle && (
        <div className="mt-2 rounded-lg border border-indigo-200 bg-indigo-50/80 px-2.5 py-1.5 text-[11px] text-indigo-900">
          <span className="font-semibold">Turning point:</span> {point.turningPointTitle}
        </div>
      )}
      {point.hasGap && point.gapNote && (
        <p className="mt-2 text-[11px] text-rose-800">{point.gapNote}</p>
      )}
      <p className="mt-2 font-mono text-[10px] text-muted">Click to filter insights</p>
    </div>
  );
}

export default function TimelinePage() {
  const [metricsData, setMetricsData] = useState<MetricsResponse | null>(null);
  const [insights, setInsights] = useState<InsightItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedMonth, setSelectedMonth] = useState<string | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const m = params.get("month");
    if (m) setSelectedMonth(m);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        const [m, ins] = await Promise.all([getMetrics(), getInsights()]);
        if (!cancelled) {
          setMetricsData(m);
          setInsights(ins);
        }
      } catch (err: unknown) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load timeline data.");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  const gapByMonth = useMemo(() => {
    const map = new Map<string, GapItem>();
    for (const g of metricsData?.gaps ?? []) {
      for (const m of g.months) {
        map.set(m, g);
      }
    }
    return map;
  }, [metricsData]);

  const turningPointByMonth = useMemo(() => {
    const map = new Map<string, InsightItem[]>();
    for (const ins of insights) {
      if (ins.type !== "turning_point") continue;
      for (const m of ins.months) {
        const existing = map.get(m) ?? [];
        existing.push(ins);
        map.set(m, existing);
      }
    }
    return map;
  }, [insights]);

  const chartData = useMemo<ChartPoint[]>(() => {
    const months = metricsData?.months ?? [];
    return months.map((m) => {
      const gap = gapByMonth.get(m.month);
      const tps = turningPointByMonth.get(m.month) ?? [];
      return {
        month: m.month,
        label: formatMonthShort(m.month),
        meeting_hours: m.meeting_hours,
        journal_avg_energy: m.journal_avg_energy,
        journal_entry_count: m.journal_entry_count,
        spend_total: m.spend_total,
        project_finishes: m.project_finishes,
        hasGap: Boolean(gap),
        gapNote: gap ? `${gap.days}-day ${gap.source_type} gap (${gap.start} to ${gap.end})` : null,
        turningPointCount: tps.length,
        turningPointTitle: tps[0]?.title ?? null,
      };
    });
  }, [metricsData, gapByMonth, turningPointByMonth]);

  const gapLabels = useMemo(
    () => chartData.filter((p) => p.hasGap).map((p) => ({ label: p.label, month: p.month })),
    [chartData]
  );

  const turningPointDots = useMemo(
    () =>
      chartData
        .filter((p) => p.turningPointCount > 0)
        .map((p) => ({
          month: p.month,
          label: p.label,
          y: p.journal_avg_energy !== null ? p.journal_avg_energy : 0,
          title: p.turningPointTitle,
        })),
    [chartData]
  );

  const insightCountByMonth = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const ins of insights) {
      for (const m of ins.months) {
        counts[m] = (counts[m] ?? 0) + 1;
      }
    }
    return counts;
  }, [insights]);

  const filteredInsights = useMemo(() => {
    if (!selectedMonth) return insights;
    return insights.filter((ins) => ins.months.includes(selectedMonth));
  }, [insights, selectedMonth]);

  const activeGap = selectedMonth ? gapByMonth.get(selectedMonth) ?? null : null;

  const toggleMonth = (month: string) => {
    setSelectedMonth((prev) => (prev === month ? null : month));
  };

  if (loading) {
    return (
      <main className="mx-auto flex min-h-[70vh] max-w-6xl items-center justify-center px-5">
        <div className="flex items-center gap-2 text-sm text-muted">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading year timeline...
        </div>
      </main>
    );
  }

  if (error) {
    return (
      <main className="mx-auto max-w-4xl px-5 py-16">
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-6">
          <div className="flex items-center gap-2 text-sm font-semibold text-rose-900">
            <AlertTriangle className="h-4 w-4" />
            Unable to load timeline
          </div>
          <p className="mt-2 text-sm text-rose-800">{error}</p>
          <div className="mt-4 flex gap-3">
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="rounded-lg bg-ink px-4 py-2 text-xs font-medium text-paper hover:bg-stone-800"
            >
              Retry
            </button>
            <Link
              href="/dashboard"
              className="rounded-lg border border-rule bg-white px-4 py-2 text-xs font-medium text-ink hover:bg-stone-50"
            >
              Back to Dashboard
            </Link>
          </div>
        </div>
      </main>
    );
  }

  if (!metricsData || metricsData.months.length === 0) {
    return (
      <main className="mx-auto max-w-3xl px-5 py-20 text-center">
        <div className="mx-auto inline-flex h-12 w-12 items-center justify-center rounded-2xl border border-rule bg-white text-muted">
          <CalendarRange className="h-5 w-5" />
        </div>
        <h1 className="mt-5 font-serif text-3xl font-semibold tracking-tight text-ink">
          No timeline data yet
        </h1>
        <p className="mx-auto mt-2 max-w-md text-sm text-muted">
          Load the demo dataset or upload your own records to inspect monthly energy, meeting load,
          unrecorded gaps, and turning points across the year.
        </p>
        <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
          <Link
            href="/demo"
            className="inline-flex items-center gap-2 rounded-lg bg-ink px-4 py-2.5 text-sm font-medium text-paper transition hover:bg-stone-800"
          >
            Open Guided Demo
            <ArrowRight className="h-4 w-4" />
          </Link>
          <Link
            href="/"
            className="inline-flex items-center gap-2 rounded-lg border border-rule bg-white px-4 py-2.5 text-sm font-medium text-ink transition hover:bg-stone-50"
          >
            <UploadCloud className="h-4 w-4" />
            Upload Records
          </Link>
        </div>
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-7xl px-5 py-8 sm:px-8">
      {/* Header */}
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-6">
        <div>
          <p className="font-mono text-[11px] font-semibold uppercase tracking-[0.18em] text-muted">
            Jan–Dec Arc
          </p>
          <h1 className="mt-1 font-serif text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
            Year Timeline
          </h1>
          <p className="mt-1.5 max-w-2xl text-sm text-muted">
            Monthly journal energy overlaid against meeting load, shaded unrecorded gaps, and
            verified turning-point markers. Click any month to inspect its findings.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            href={selectedMonth ? `/dashboard?month=${selectedMonth}` : "/dashboard"}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-white px-3.5 py-2 text-xs font-medium text-ink shadow-sm transition hover:bg-stone-50"
          >
            Inspect evidence in Dashboard
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </header>

      {/* Coverage meter */}
      <div className="mt-6">
        <CoverageMeter onSelectMonth={toggleMonth} compact />
      </div>

      {/* Main Recharts ComposedChart */}
      <section className="mt-6 rounded-2xl border border-rule bg-white p-5 shadow-sm sm:p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-serif text-lg font-semibold text-ink">
              Energy vs. Meeting Load
            </h2>
            <p className="text-xs text-muted">
              Left axis: journal avg energy (−2 to +2). Right axis: meeting hours.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-[11px] text-muted">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-rose-700" />
              Energy
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-teal-500/40 ring-1 ring-teal-700" />
              Meeting hrs
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-indigo-600" />
              Turning point
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-3 rounded-sm border border-rose-300 bg-rose-500/15" />
              Gap
            </span>
          </div>
        </div>

        <div className="h-[360px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart
              data={chartData}
              margin={{ top: 18, right: 20, bottom: 8, left: 0 }}
              onClick={(state) => {
                const label = state?.activeLabel;
                if (!label) return;
                const match = chartData.find((p) => p.label === String(label));
                if (match) toggleMonth(match.month);
              }}
            >
              <CartesianGrid strokeDasharray="3 3" stroke="#e5e0d6" vertical={false} />

              <XAxis
                dataKey="label"
                tick={{ fill: "#6b665c", fontSize: 11, fontFamily: "var(--font-jetbrains)" }}
                axisLine={{ stroke: "#e5e0d6" }}
                tickLine={false}
              />

              <YAxis
                yAxisId="energy"
                domain={[-2, 2]}
                ticks={[-2, -1, 0, 1, 2]}
                tick={{ fill: "#be123c", fontSize: 11, fontFamily: "var(--font-jetbrains)" }}
                axisLine={false}
                tickLine={false}
                width={38}
                label={{
                  value: "Energy",
                  angle: -90,
                  position: "insideLeft",
                  style: { fill: "#9f1239", fontSize: 11 },
                }}
              />

              <YAxis
                yAxisId="meetings"
                orientation="right"
                tick={{ fill: "#0f766e", fontSize: 11, fontFamily: "var(--font-jetbrains)" }}
                axisLine={false}
                tickLine={false}
                width={44}
                label={{
                  value: "Hrs",
                  angle: 90,
                  position: "insideRight",
                  style: { fill: "#0f766e", fontSize: 11 },
                }}
              />

              <Tooltip content={<TimelineTooltip />} />
              <Legend
                wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }}
              />

              {/* Shaded Gap regions */}
              {gapLabels.map((g) => (
                <ReferenceArea
                  key={g.month}
                  yAxisId="energy"
                  x1={g.label}
                  x2={g.label}
                  y1={-2}
                  y2={2}
                  fill="#dc2626"
                  fillOpacity={0.12}
                  stroke="#dc2626"
                  strokeOpacity={0.35}
                  strokeDasharray="4 4"
                  ifOverflow="extendDomain"
                  label={{
                    value: "Gap",
                    position: "insideTop",
                    fill: "#991b1b",
                    fontSize: 11,
                    fontWeight: 600,
                  }}
                />
              ))}

              {/* Meeting hours translucent band */}
              <Area
                yAxisId="meetings"
                type="monotone"
                dataKey="meeting_hours"
                name="Meeting hours"
                stroke="#0f766e"
                strokeWidth={1.75}
                fill="#14b8a6"
                fillOpacity={0.18}
              />

              {/* Energy line */}
              <Line
                yAxisId="energy"
                type="monotone"
                dataKey="journal_avg_energy"
                name="Avg energy"
                stroke="#be123c"
                strokeWidth={2.5}
                connectNulls={false}
                dot={{ r: 3.5, fill: "#be123c", stroke: "#faf9f5", strokeWidth: 1.5 }}
                activeDot={{ r: 6, fill: "#be123c", stroke: "#faf9f5", strokeWidth: 2 }}
              />

              {/* Turning-point insight markers */}
              {turningPointDots.map((dot) => (
                <ReferenceDot
                  key={dot.month}
                  yAxisId="energy"
                  x={dot.label}
                  y={dot.y}
                  r={7}
                  fill="#4f46e5"
                  stroke="#ffffff"
                  strokeWidth={2}
                  style={{ cursor: "pointer" }}
                  onClick={() => toggleMonth(dot.month)}
                />
              ))}
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </section>

      {/* Interactive month selector strip */}
      <section className="mt-6">
        <div className="mb-2 flex items-center justify-between">
          <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.16em] text-muted">
            Select month
          </span>
          {selectedMonth && (
            <button
              type="button"
              onClick={() => setSelectedMonth(null)}
              className="text-xs font-medium text-ink underline decoration-rule underline-offset-2 hover:text-muted"
            >
              Show all months
            </button>
          )}
        </div>
        <div className="grid grid-cols-4 gap-2 sm:grid-cols-6 lg:grid-cols-12">
          {chartData.map((p) => {
            const isSelected = selectedMonth === p.month;
            const count = insightCountByMonth[p.month] ?? 0;
            return (
              <button
                key={p.month}
                type="button"
                onClick={() => toggleMonth(p.month)}
                className={[
                  "flex flex-col items-start rounded-xl border px-3 py-2 text-left transition",
                  isSelected
                    ? "border-ink bg-ink text-paper shadow-sm"
                    : p.hasGap
                      ? "gap-hatch border-rose-300 bg-rose-50/70 text-ink hover:border-rose-500"
                      : "border-rule bg-white text-ink hover:border-ink/40",
                ].join(" ")}
              >
                <div className="flex w-full items-center justify-between gap-1">
                  <span className="font-mono text-xs font-semibold">{p.label}</span>
                  {p.turningPointCount > 0 && (
                    <span
                      title="Turning point insight"
                      className={`h-2 w-2 rounded-full ${
                        isSelected ? "bg-indigo-300" : "bg-indigo-600"
                      }`}
                    />
                  )}
                </div>
                <span
                  className={`mt-1 text-[10px] ${
                    isSelected
                      ? "text-stone-300"
                      : p.hasGap
                        ? "font-semibold text-rose-800"
                        : "text-muted"
                  }`}
                >
                  {p.hasGap ? "Gap" : `${count} ${count === 1 ? "note" : "notes"}`}
                </span>
              </button>
            );
          })}
        </div>
      </section>

      {/* Active gap callout if a gap month is selected */}
      {activeGap && (
        <div className="mt-5 rounded-xl border border-rose-300 bg-rose-50 px-5 py-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2 text-sm font-semibold text-rose-900">
                <AlertTriangle className="h-4 w-4" />
                Unrecorded {activeGap.source_type} period ({activeGap.days} days)
              </div>
              <p className="mt-1 text-xs text-rose-800">
                {activeGap.start} to {activeGap.end}. {activeGap.note}
              </p>
            </div>
            <Link
              href={`/dashboard?month=${selectedMonth}`}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3 py-1.5 text-xs font-medium text-rose-900 hover:bg-rose-100/60"
            >
              View thin evidence in Dashboard
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      )}

      {/* Filtered insights list */}
      <section className="mt-7">
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-serif text-xl font-semibold text-ink">
            {selectedMonth
              ? `Findings for ${formatMonthLong(selectedMonth)}`
              : "All Year Findings"}
          </h2>
          <span className="font-mono text-xs text-muted">
            {filteredInsights.length} {filteredInsights.length === 1 ? "insight" : "insights"}
          </span>
        </div>

        {filteredInsights.length === 0 ? (
          <div className="rounded-xl border border-dashed border-rule bg-white p-8 text-center text-sm text-muted">
            No synthesized insights overlap {selectedMonth ? formatMonthLong(selectedMonth) : "this range"}.
            {selectedMonth && (
              <div className="mt-3">
                <button
                  type="button"
                  onClick={() => setSelectedMonth(null)}
                  className="text-xs font-medium text-ink underline underline-offset-2"
                >
                  Show all months
                </button>
              </div>
            )}
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {filteredInsights.map((ins) => {
              const tStyle = INSIGHT_TYPE_STYLE[ins.type] ?? INSIGHT_TYPE_STYLE.pattern;
              const Icon = tStyle.icon;
              const sStyle = STRENGTH_STYLE[ins.evidence_strength] ?? STRENGTH_STYLE.Thin;
              const targetMonth = selectedMonth ?? ins.months[0];
              return (
                <article
                  key={ins.id}
                  className={`flex flex-col justify-between rounded-xl border bg-white p-5 shadow-sm transition hover:shadow-md ${
                    ins.evidence_strength === "Thin" ? "border-dashed border-stone-300" : "border-rule"
                  }`}
                >
                  <div>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${tStyle.badge}`}
                      >
                        <Icon className="h-3 w-3" />
                        {tStyle.label}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${sStyle}`}
                      >
                        {ins.evidence_strength === "Thin" ? "Thin evidence" : ins.evidence_strength}
                      </span>
                    </div>
                    <h3 className="mt-3 font-serif text-base font-semibold text-ink">
                      {ins.title}
                    </h3>
                    <p className="mt-1.5 text-sm leading-relaxed text-stone-700">
                      {ins.claim}
                    </p>
                  </div>

                  <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-rule/80 pt-3">
                    <div className="flex flex-wrap gap-1.5">
                      {ins.months.map((m) => (
                        <button
                          key={m}
                          type="button"
                          onClick={() => setSelectedMonth(m)}
                          className="rounded border border-rule bg-paper px-1.5 py-0.5 font-mono text-[10px] text-muted hover:border-ink/40 hover:text-ink"
                        >
                          {formatMonthShort(m)}
                        </button>
                      ))}
                    </div>
                    <Link
                      href={targetMonth ? `/dashboard?month=${targetMonth}` : "/dashboard"}
                      className="inline-flex items-center gap-1 text-xs font-medium text-ink hover:underline"
                    >
                      Open evidence
                      <ArrowRight className="h-3 w-3" />
                    </Link>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </main>
  );
}
