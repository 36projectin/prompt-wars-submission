"use client";

import { AlertCircle, X } from "lucide-react";
import { formatMonthLong, formatMonthShort } from "@/lib/api";
import type { GapItem, MonthlyMetric } from "@/lib/types";
import { Sparkline } from "./Sparkline";

interface MonthStripProps {
  months: MonthlyMetric[];
  gaps: GapItem[];
  yearlyMeanSpend: number;
  selectedMonth: string | null;
  onSelectMonth: (month: string | null) => void;
  insightCountByMonth: Record<string, number>;
  conflictMonths: Set<string>;
}

export function MonthStrip({
  months,
  gaps,
  yearlyMeanSpend,
  selectedMonth,
  onSelectMonth,
  insightCountByMonth,
  conflictMonths,
}: MonthStripProps) {
  const gapMonths = new Set<string>();
  for (const g of gaps) {
    for (const m of g.months) gapMonths.add(m);
  }
  const gapIndices = months
    .map((m, idx) => (gapMonths.has(m.month) ? idx : -1))
    .filter((idx) => idx >= 0);

  const selectedIndex = selectedMonth
    ? months.findIndex((m) => m.month === selectedMonth)
    : null;
  const activeMetric = selectedIndex !== null && selectedIndex >= 0 ? months[selectedIndex] : null;
  const labels = months.map((m) => formatMonthShort(m.month));

  const sparkCards = [
    {
      title: "Meetings",
      subtitle: "count / month",
      color: "#1a1917",
      values: months.map((m) => m.meeting_count),
      suffix: "",
    },
    {
      title: "Meeting hours",
      subtitle: "hours / month",
      color: "#0f766e",
      values: months.map((m) => m.meeting_hours),
      suffix: "h",
    },
    {
      title: "After-8pm hours",
      subtitle: "late evening",
      color: "#b45309",
      values: months.map((m) => m.late_evening_hours),
      suffix: "h",
    },
    {
      title: "Weekend hours",
      subtitle: "Sat & Sun work",
      color: "#9a3412",
      values: months.map((m) => m.weekend_work_hours),
      suffix: "h",
    },
    {
      title: "Longest focus",
      subtitle: "uninterrupted (9–18)",
      color: "#1d4ed8",
      values: months.map((m) => m.longest_focus_block_hours),
      suffix: "h",
    },
    {
      title: "Monthly spend",
      subtitle: `mean $${yearlyMeanSpend.toFixed(0)}`,
      color: "#6d28d9",
      values: months.map((m) => m.spend_total),
      prefix: "$",
    },
    {
      title: "Journal energy",
      subtitle: "avg −2 to +2",
      color: "#be123c",
      values: months.map((m) => m.journal_avg_energy),
      zeroBaseline: true,
    },
    {
      title: "Projects finished",
      subtitle: "completed / month",
      color: "#15803d",
      values: months.map((m) => m.project_finishes),
      suffix: "",
    },
  ];

  const maxMeetings = Math.max(1, ...months.map((m) => m.meeting_count));

  return (
    <section className="rounded-xl border border-rule bg-white p-5 shadow-sm">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-serif text-xl font-semibold tracking-tight text-ink">
            Month-by-month rhythm
          </h2>
          <p className="text-xs text-muted">
            Pure Python deterministic metrics. Click any month to inspect exact values and filter insights.
          </p>
        </div>
        {selectedMonth && (
          <button
            type="button"
            onClick={() => onSelectMonth(null)}
            className="inline-flex items-center gap-1 rounded-full border border-rule bg-paper px-3 py-1 text-xs font-medium text-ink transition hover:bg-stone-200/70"
          >
            <X className="h-3.5 w-3.5" />
            Clear {formatMonthShort(selectedMonth)} filter
          </button>
        )}
      </div>

      {/* Month pill strip */}
      <div className="mb-5 grid grid-cols-3 gap-2 sm:grid-cols-6 lg:grid-cols-12">
        {months.map((m) => {
          const isSelected = selectedMonth === m.month;
          const isGap = gapMonths.has(m.month);
          const hasConflict = conflictMonths.has(m.month);
          const loadPct = Math.round((m.meeting_count / maxMeetings) * 100);
          const insCount = insightCountByMonth[m.month] ?? 0;

          return (
            <button
              key={m.month}
              type="button"
              onClick={() => onSelectMonth(isSelected ? null : m.month)}
              className={[
                "group relative flex flex-col justify-between rounded-lg border p-2.5 text-left transition",
                isGap ? "gap-hatch border-red-300" : "border-rule",
                isSelected
                  ? "border-ink bg-ink text-white shadow-sm ring-1 ring-ink"
                  : "bg-paper/60 text-ink hover:border-stone-400 hover:bg-white",
              ].join(" ")}
            >
              <div className="flex items-center justify-between gap-1">
                <span className="font-mono text-xs font-semibold">
                  {formatMonthShort(m.month)}
                </span>
                <div className="flex items-center gap-1">
                  {hasConflict && (
                    <span
                      title="Conflict insight touches this month"
                      className="h-2 w-2 rounded-full bg-rose-600"
                    />
                  )}
                  {isGap && (
                    <span title="Unrecorded period">
                      <AlertCircle
                        className={`h-3.5 w-3.5 ${isSelected ? "text-red-300" : "text-red-600"}`}
                      />
                    </span>
                  )}
                </div>
              </div>

              <div className="mt-2">
                <div className="flex items-baseline justify-between">
                  <span className={`font-mono text-xs font-medium ${isSelected ? "text-stone-100" : "text-ink"}`}>
                    {m.meeting_hours.toFixed(0)}h
                  </span>
                  <span className={`font-mono text-[10px] ${isSelected ? "text-stone-300" : "text-muted"}`}>
                    {m.journal_entry_count}j
                  </span>
                </div>
                <div className={`mt-1 h-1.5 w-full overflow-hidden rounded-full ${isSelected ? "bg-stone-700" : "bg-stone-200"}`}>
                  <div
                    className={`h-full rounded-full ${
                      isGap
                        ? "bg-red-500"
                        : loadPct >= 80
                        ? "bg-rose-600"
                        : loadPct >= 50
                        ? "bg-amber-600"
                        : isSelected
                        ? "bg-teal-300"
                        : "bg-teal-700"
                    }`}
                    style={{ width: `${Math.max(6, loadPct)}%` }}
                  />
                </div>
              </div>

              {insCount > 0 && (
                <div className={`mt-1.5 font-mono text-[10px] ${isSelected ? "text-stone-300" : "text-muted"}`}>
                  {insCount} insight{insCount === 1 ? "" : "s"}
                </div>
              )}
            </button>
          );
        })}
      </div>

      {/* Sparklines grid */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {sparkCards.map((card) => {
          const valAtSel =
            selectedIndex !== null && selectedIndex >= 0
              ? card.values[selectedIndex]
              : null;
          return (
            <div
              key={card.title}
              className="rounded-lg border border-rule bg-paper/50 px-3 py-2.5"
            >
              <div className="mb-1 flex items-baseline justify-between gap-2">
                <span className="text-xs font-semibold text-ink">{card.title}</span>
                <span className="font-mono text-[10px] text-muted">
                  {valAtSel !== null && activeMetric
                    ? `${formatMonthShort(activeMetric.month)}: ${card.prefix ?? ""}${valAtSel}${card.suffix ?? ""}`
                    : card.subtitle}
                </span>
              </div>
              <Sparkline
                values={card.values}
                labels={labels}
                color={card.color}
                highlightIndex={selectedIndex}
                gapIndices={gapIndices}
                zeroBaseline={card.zeroBaseline}
                prefix={card.prefix}
                suffix={card.suffix}
                onSelectIndex={(idx) => {
                  const target = months[idx]?.month;
                  if (!target) return;
                  onSelectMonth(selectedMonth === target ? null : target);
                }}
              />
            </div>
          );
        })}
      </div>

      {/* Exact metrics sheet for selected month */}
      {activeMetric && (
        <div className="mt-4 rounded-lg border border-stone-300 bg-paper p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-serif text-base font-semibold text-ink">
              {formatMonthLong(activeMetric.month)} — Exact Metrics Table
            </h3>
            <span className="font-mono text-[11px] text-muted">
              key prefix: {activeMetric.month}.*
            </span>
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <MetricCell label="Meetings" value={String(activeMetric.meeting_count)} />
            <MetricCell label="Meeting hrs" value={`${activeMetric.meeting_hours.toFixed(2)} h`} />
            <MetricCell label="After 8pm hrs" value={`${activeMetric.late_evening_hours.toFixed(2)} h`} />
            <MetricCell label="Weekend hrs" value={`${activeMetric.weekend_work_hours.toFixed(2)} h`} />
            <MetricCell label="Longest focus" value={`${activeMetric.longest_focus_block_hours.toFixed(2)} h`} />
            <MetricCell
              label="Spend total"
              value={`$${activeMetric.spend_total.toFixed(2)}`}
              sub={`${activeMetric.spend_pct_vs_mean >= 0 ? "+" : ""}${activeMetric.spend_pct_vs_mean.toFixed(1)}% vs mean`}
            />
            <MetricCell label="Journal entries" value={String(activeMetric.journal_entry_count)} />
            <MetricCell
              label="Avg energy"
              value={activeMetric.journal_avg_energy !== null ? activeMetric.journal_avg_energy.toFixed(2) : "—"}
            />
            <MetricCell label="Project starts" value={String(activeMetric.project_starts)} />
            <MetricCell label="Project finishes" value={String(activeMetric.project_finishes)} />
            <MetricCell
              label="Spend variance"
              value={`${activeMetric.spend_variance_vs_mean >= 0 ? "+" : "-"}$${Math.abs(activeMetric.spend_variance_vs_mean).toFixed(2)}`}
            />
          </div>
        </div>
      )}
    </section>
  );
}

function MetricCell({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded border border-rule bg-white px-2.5 py-2">
      <div className="text-[10px] font-medium uppercase tracking-wide text-muted">{label}</div>
      <div className="mt-0.5 font-mono text-sm font-semibold text-ink">{value}</div>
      {sub && <div className="font-mono text-[10px] text-muted">{sub}</div>}
    </div>
  );
}
