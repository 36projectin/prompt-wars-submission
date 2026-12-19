"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowLeft, Loader2, RefreshCw, UploadCloud } from "lucide-react";
import { formatMonthShort, getInsights, getMetrics, getStatus } from "@/lib/api";
import type { AppStatus, InsightItem, MetricsResponse } from "@/lib/types";
import { EvidenceDrawer } from "./EvidenceDrawer";
import { GapBanner } from "./GapBanner";
import { InsightCard } from "./InsightCard";
import { MonthStrip } from "./MonthStrip";

const TYPE_FILTERS = [
  { key: "all", label: "All" },
  { key: "conflict", label: "Conflicts" },
  { key: "blind_spot", label: "Blind spots" },
  { key: "turning_point", label: "Turning points" },
  { key: "pattern", label: "Patterns" },
] as const;

const STRENGTH_FILTERS = [
  { key: "all", label: "Any strength" },
  { key: "Strong", label: "Strong" },
  { key: "Mixed", label: "Mixed" },
  { key: "Thin", label: "Thin evidence" },
] as const;

export function DashboardClient() {
  const [status, setStatus] = useState<AppStatus | null>(null);
  const [metricsData, setMetricsData] = useState<MetricsResponse | null>(null);
  const [insights, setInsights] = useState<InsightItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedMonth, setSelectedMonth] = useState<string | null>(null);
  const [typeFilter, setTypeFilter] = useState<string>("all");
  const [strengthFilter, setStrengthFilter] = useState<string>("all");
  const [drawerInsightId, setDrawerInsightId] = useState<string | null>(null);

  const loadAll = async () => {
    setLoading(true);
    setError(null);
    try {
      const [st, m, ins] = await Promise.all([getStatus(), getMetrics(), getInsights()]);
      setStatus(st);
      setMetricsData(m);
      setInsights(ins);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard data.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const insightCountByMonth = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const ins of insights) {
      for (const m of ins.months) {
        counts[m] = (counts[m] ?? 0) + 1;
      }
    }
    return counts;
  }, [insights]);

  const conflictMonths = useMemo(() => {
    const s = new Set<string>();
    for (const ins of insights) {
      if (ins.type === "conflict") {
        for (const m of ins.months) s.add(m);
      }
    }
    return s;
  }, [insights]);

  const filteredInsights = useMemo(() => {
    return insights.filter((ins) => {
      if (typeFilter !== "all" && ins.type !== typeFilter) return false;
      if (strengthFilter !== "all" && ins.evidence_strength !== strengthFilter) return false;
      if (selectedMonth && !ins.months.includes(selectedMonth)) return false;
      return true;
    });
  }, [insights, typeFilter, strengthFilter, selectedMonth]);

  const conflictCount = useMemo(
    () => insights.filter((i) => i.type === "conflict").length,
    [insights]
  );

  if (loading) {
    return (
      <main className="mx-auto flex min-h-[70vh] max-w-6xl items-center justify-center px-5">
        <div className="flex items-center gap-2 text-sm text-muted">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading year-in-review dossier...
        </div>
      </main>
    );
  }

  if (error) {
    return (
      <main className="mx-auto max-w-3xl px-5 py-16">
        <div className="rounded-xl border border-red-300 bg-red-50 p-6 text-red-950">
          <h1 className="font-serif text-xl font-semibold">Unable to reach API</h1>
          <p className="mt-1 text-sm">{error}</p>
          <div className="mt-4 flex gap-3">
            <button
              type="button"
              onClick={loadAll}
              className="rounded-lg bg-red-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-red-800"
            >
              Retry
            </button>
            <Link
              href="/"
              className="rounded-lg border border-red-300 bg-white px-3.5 py-2 text-xs font-semibold text-red-900"
            >
              Back to upload
            </Link>
          </div>
        </div>
      </main>
    );
  }

  if (!metricsData || metricsData.months.length === 0) {
    return (
      <main className="mx-auto max-w-xl px-5 py-20 text-center">
        <h1 className="font-serif text-3xl font-semibold text-ink">No review loaded yet</h1>
        <p className="mt-2 text-sm text-muted">
          Upload your 2026 records or load the synthetic demo year to generate deterministic metrics,
          gap detection, and verified insights.
        </p>
        <Link
          href="/"
          className="mt-6 inline-flex items-center gap-2 rounded-lg bg-ink px-5 py-2.5 text-sm font-semibold text-white hover:bg-stone-800"
        >
          <UploadCloud className="h-4 w-4" />
          Go to upload page
        </Link>
      </main>
    );
  }

  const s = metricsData.summary;

  return (
    <main className="mx-auto max-w-7xl px-5 py-8 sm:px-8">
      {/* Top header */}
      <header className="mb-6 flex flex-col gap-4 border-b border-rule pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <Link
            href="/"
            className="inline-flex items-center gap-1 text-xs font-medium text-muted transition hover:text-ink"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Upload / reload data
          </Link>
          <h1 className="mt-1 font-serif text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
            Year-in-Review Dossier
          </h1>
          <p className="mt-1 text-sm text-muted">
            {status?.evidence_count ?? 0} immutable evidence records across {s.months_covered} months.
            Every displayed number traces directly to the deterministic metrics table.
          </p>
        </div>

        <button
          type="button"
          onClick={loadAll}
          className="inline-flex items-center gap-1.5 self-start rounded-lg border border-rule bg-white px-3 py-2 text-xs font-semibold text-ink transition hover:bg-stone-100 sm:self-auto"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      </header>

      {/* Top KPI summary row */}
      <section className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <KpiCard label="Meetings" value={String(s.total_meetings)} sub={`${s.total_meeting_hours}h total`} />
        <KpiCard label="After 8pm" value={`${s.total_late_evening_hours}h`} sub="late evening" />
        <KpiCard label="Weekend work" value={`${s.total_weekend_work_hours}h`} sub="Sat & Sun" />
        <KpiCard label="Total spend" value={`$${s.total_spend.toLocaleString()}`} sub={`mean $${s.yearly_mean_spend.toFixed(0)}/mo`} />
        <KpiCard
          label="Conflicts"
          value={String(conflictCount)}
          sub="sources disagree"
          accent={conflictCount > 0 ? "rose" : undefined}
        />
        <KpiCard
          label="Unrecorded gaps"
          value={String(metricsData.gaps.length)}
          sub="21+ day spans"
          accent={metricsData.gaps.length > 0 ? "red" : undefined}
        />
      </section>

      {/* Unrecorded period banners */}
      {metricsData.gaps.length > 0 && (
        <div className="mb-6">
          <GapBanner
            gaps={metricsData.gaps}
            onSelectMonth={(m) => setSelectedMonth(m)}
          />
        </div>
      )}

      {/* Unconfigured Gemini notice */}
      {status && !status.gemini_configured && insights.length === 0 && (
        <div className="mb-6 flex items-start gap-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
          <div>
            <strong>Deterministic metrics &amp; gaps are ready</strong> — but{" "}
            <span className="font-mono text-xs">GEMINI_API_KEY</span> is not configured, so journal
            labeling, insight synthesis, and Stage 2 verification did not run. Add your key to{" "}
            <span className="font-mono text-xs">.env</span>, restart the backend, and click{" "}
            <Link href="/" className="font-semibold underline">
              Load demo year
            </Link>
            .
          </div>
        </div>
      )}

      {/* Month-by-month strip + sparklines */}
      <div className="mb-8">
        <MonthStrip
          months={metricsData.months}
          gaps={metricsData.gaps}
          yearlyMeanSpend={s.yearly_mean_spend}
          selectedMonth={selectedMonth}
          onSelectMonth={setSelectedMonth}
          insightCountByMonth={insightCountByMonth}
          conflictMonths={conflictMonths}
        />
      </div>

      {/* Insights section */}
      <section>
        <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="font-serif text-2xl font-semibold tracking-tight text-ink">
              Verified insights
              <span className="ml-2 font-mono text-sm font-normal text-muted">
                ({filteredInsights.length}
                {filteredInsights.length !== insights.length ? ` of ${insights.length}` : ""})
              </span>
            </h2>
            {selectedMonth && (
              <p className="text-xs text-muted">
                Showing insights touching{" "}
                <span className="font-mono font-semibold text-ink">
                  {formatMonthShort(selectedMonth)} ({selectedMonth})
                </span>
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex flex-wrap gap-1 rounded-lg border border-rule bg-white p-1">
              {TYPE_FILTERS.map((tf) => (
                <button
                  key={tf.key}
                  type="button"
                  onClick={() => setTypeFilter(tf.key)}
                  className={[
                    "rounded-md px-2.5 py-1 text-xs font-medium transition",
                    typeFilter === tf.key
                      ? "bg-ink text-white"
                      : "text-muted hover:bg-stone-100 hover:text-ink",
                  ].join(" ")}
                >
                  {tf.label}
                </button>
              ))}
            </div>

            <select
              value={strengthFilter}
              onChange={(e) => setStrengthFilter(e.target.value)}
              aria-label="Filter by evidence strength"
              className="rounded-lg border border-rule bg-white px-2.5 py-1.5 text-xs font-medium text-ink"
            >
              {STRENGTH_FILTERS.map((sf) => (
                <option key={sf.key} value={sf.key}>
                  {sf.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {filteredInsights.length === 0 ? (
          <div className="rounded-xl border border-dashed border-stone-300 bg-white p-10 text-center text-sm text-muted">
            {insights.length === 0
              ? "No synthesized insights yet."
              : "No insights match the selected filters."}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {filteredInsights.map((ins) => (
              <InsightCard
                key={ins.id}
                insight={ins}
                onShowEvidence={(id) => setDrawerInsightId(id)}
              />
            ))}
          </div>
        )}
      </section>

      {/* Evidence slide-over drawer */}
      <EvidenceDrawer
        insightId={drawerInsightId}
        onClose={() => setDrawerInsightId(null)}
      />
    </main>
  );
}

function KpiCard({
  label,
  value,
  sub,
  accent,
}: {
  label: string;
  value: string;
  sub: string;
  accent?: "red" | "rose";
}) {
  const borderClass =
    accent === "red"
      ? "border-red-300 bg-red-50/70"
      : accent === "rose"
      ? "border-rose-300 bg-rose-50/70"
      : "border-rule bg-white";
  return (
    <div className={`rounded-xl border px-3.5 py-3 shadow-sm ${borderClass}`}>
      <div className="text-[11px] font-medium uppercase tracking-wide text-muted">{label}</div>
      <div className="mt-1 font-mono text-xl font-semibold text-ink">{value}</div>
      <div className="text-[11px] text-muted">{sub}</div>
    </div>
  );
}
