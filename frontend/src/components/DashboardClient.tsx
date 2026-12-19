"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Compass,
  ExternalLink,
  Loader2,
  MessageSquare,
  RefreshCw,
  Share2,
  Shield,
  UploadCloud,
  X,
} from "lucide-react";
import { API_BASE, formatMonthShort, getEvidence, getInsights, getMetrics, getStatus } from "@/lib/api";
import type { AppStatus, EvidenceItem, InsightItem, MetricsResponse } from "@/lib/types";
import { AskPanel } from "./AskPanel";
import ChallengeDialog from "./ChallengeDialog";
import { CoverageMeter } from "./CoverageMeter";
import { EvidenceDrawer } from "./EvidenceDrawer";
import { GapBanner } from "./GapBanner";
import { InsightCard } from "./InsightCard";
import InsightDiff from "./InsightDiff";
import { MonthStrip } from "./MonthStrip";
import { TierToggle } from "./TierToggle";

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

interface PrivacySourceRow {
  source_file: string;
  source_type: string;
  count: number;
  privacy_tier: string;
  tiers_breakdown: Record<string, number>;
  months: string[];
}

export function DashboardClient() {
  const [status, setStatus] = useState<AppStatus | null>(null);
  const [metricsData, setMetricsData] = useState<MetricsResponse | null>(null);
  const [insights, setInsights] = useState<InsightItem[]>([]);
  const [sources, setSources] = useState<PrivacySourceRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedMonth, setSelectedMonth] = useState<string | null>(null);
  const [typeFilter, setTypeFilter] = useState<string>("all");
  const [strengthFilter, setStrengthFilter] = useState<string>("all");
  const [drawerInsightId, setDrawerInsightId] = useState<string | null>(null);
  const [evidencePreview, setEvidencePreview] = useState<EvidenceItem | null>(null);
  const [evidencePreviewError, setEvidencePreviewError] = useState<string | null>(null);
  const [askOpen, setAskOpen] = useState(true);
  const [privacyOpen, setPrivacyOpen] = useState(false);

  // Override challenge + diff modal state
  const [challengeInsight, setChallengeInsight] = useState<InsightItem | null>(null);
  const [challengeDefaultText, setChallengeDefaultText] = useState<string | undefined>(undefined);
  const [diffChanges, setDiffChanges] = useState<Array<{ insight_id: string; version?: number; before: Record<string, unknown>; after: Record<string, unknown> }>>([]);
  const [diffOverrideId, setDiffOverrideId] = useState<string | null>(null);
  const [diffOverrideText, setDiffOverrideText] = useState<string | undefined>(undefined);
  const [diffOpen, setDiffOpen] = useState(false);

  // Story publishing quick actions
  const [storyBusy, setStoryBusy] = useState<"public" | "team" | null>(null);
  const [storyResult, setStoryResult] = useState<{ share_id: string; url: string; audience: string; excluded_count: number; check_passed: boolean } | null>(null);
  const [storyError, setStoryError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 3500);
  };

  const loadSources = async () => {
    try {
      const res = await fetch(`${API_BASE}/api/privacy/sources?dataset_id=default`, { cache: "no-store" });
      if (res.ok) {
        const rows = (await res.json()) as PrivacySourceRow[];
        setSources(rows);
      }
    } catch {
      // non-fatal
    }
  };

  const loadAll = async () => {
    setLoading(true);
    setError(null);
    try {
      const [st, m, ins] = await Promise.all([getStatus(), getMetrics(), getInsights()]);
      setStatus(st);
      setMetricsData(m);
      setInsights(ins);
      await loadSources();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard data.");
    } finally {
      setLoading(false);
    }
  };

  const refreshInsights = async () => {
    try {
      const ins = await getInsights();
      setInsights(ins);
      await loadSources();
    } catch {
      // ignore transient error
    }
  };

  useEffect(() => {
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      const m = params.get("month");
      if (m) setSelectedMonth(m);
    }
    loadAll();
  }, []);

  const handleOpenEvidenceId = async (evidenceId: string) => {
    setEvidencePreviewError(null);
    try {
      const ev = await getEvidence(evidenceId);
      setEvidencePreview(ev);
    } catch (err) {
      setEvidencePreviewError(err instanceof Error ? err.message : "Could not load evidence item.");
    }
  };

  const handleChangeInsightTier = async (insightId: string, tier: "private" | "team" | "public") => {
    const res = await fetch(`${API_BASE}/api/privacy/insight/${encodeURIComponent(insightId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ privacy_tier: tier, dataset_id: "default" }),
    });
    if (!res.ok) {
      throw new Error(`Failed to update insight tier (${res.status})`);
    }
    const data = await res.json();
    showToast(`Insight effective tier is now ${data.effective_tier}${data.stale_stories_marked ? " (stories marked stale)" : ""}.`);
    await refreshInsights();
  };

  const handleChangeSourceTier = async (sourceFile: string, tier: "private" | "team" | "public") => {
    const res = await fetch(`${API_BASE}/api/privacy/source`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source_file: sourceFile, privacy_tier: tier, dataset_id: "default" }),
    });
    if (!res.ok) {
      throw new Error(`Failed to update source tier (${res.status})`);
    }
    const data = await res.json();
    showToast(`Marked ${data.updated_count} record(s) from ${sourceFile} as ${tier}.`);
    await refreshInsights();
  };

  const handleUndoOverride = async (overrideId: string) => {
    const res = await fetch(`${API_BASE}/api/overrides/${encodeURIComponent(overrideId)}`, {
      method: "DELETE",
    });
    if (!res.ok) {
      throw new Error(`Failed to undo override (${res.status})`);
    }
    setDiffOpen(false);
    showToast("Override undone and previous insight snapshot restored.");
    await refreshInsights();
  };

  const handlePublishStory = async (audience: "public" | "team") => {
    setStoryBusy(audience);
    setStoryError(null);
    setStoryResult(null);
    try {
      const res = await fetch(`${API_BASE}/api/story`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ audience, dataset_id: "default" }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg =
          typeof body?.detail === "string"
            ? body.detail
            : body?.detail?.message || `Story publish failed (${res.status})`;
        throw new Error(msg);
      }
      setStoryResult({
        share_id: body.share_id,
        url: body.url || `/story/${body.share_id}`,
        audience: body.audience,
        excluded_count: body.excluded_count ?? 0,
        check_passed: Boolean(body.check_passed),
      });
      showToast(`Published ${audience} story (${body.excluded_count ?? 0} excluded, leakage check passed).`);
    } catch (err) {
      setStoryError(err instanceof Error ? err.message : "Could not generate story.");
    } finally {
      setStoryBusy(null);
    }
  };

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
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          <Link
            href="/"
            className="inline-flex items-center gap-2 rounded-lg bg-ink px-5 py-2.5 text-sm font-semibold text-white hover:bg-stone-800"
          >
            <UploadCloud className="h-4 w-4" />
            Go to upload page
          </Link>
          <Link
            href="/demo"
            className="inline-flex items-center gap-2 rounded-lg border border-rule bg-white px-5 py-2.5 text-sm font-semibold text-ink hover:bg-stone-100"
          >
            Guided Demo
          </Link>
        </div>
      </main>
    );
  }

  const s = metricsData.summary;

  return (
    <main className="mx-auto max-w-7xl px-5 py-8 sm:px-8">
      {/* Toast notice */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-2.5 text-xs font-semibold text-emerald-900 shadow-lg">
          <CheckCircle2 className="h-4 w-4 text-emerald-700" />
          {toast}
        </div>
      )}

      {/* Top header */}
      <header className="mb-6 flex flex-col gap-4 border-b border-rule pb-5 lg:flex-row lg:items-end lg:justify-between">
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

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setPrivacyOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-white px-3 py-2 text-xs font-semibold text-ink transition hover:bg-stone-100"
          >
            <Shield className="h-3.5 w-3.5" />
            Privacy &amp; Share
          </button>
          <button
            type="button"
            onClick={() => setAskOpen((v) => !v)}
            className={[
              "inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition",
              askOpen
                ? "border-ink bg-ink text-paper"
                : "border-rule bg-white text-ink hover:bg-stone-100",
            ].join(" ")}
          >
            <MessageSquare className="h-3.5 w-3.5" />
            Ask your year
          </button>
          <Link
            href="/plan"
            className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-white px-3 py-2 text-xs font-semibold text-ink transition hover:bg-stone-100"
          >
            <Compass className="h-3.5 w-3.5" />
            Next-Year Plan
          </Link>
          <button
            type="button"
            onClick={loadAll}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-white px-3 py-2 text-xs font-semibold text-ink transition hover:bg-stone-100"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </header>

      {/* Collapsible Privacy Controls + Publish Story bar */}
      {privacyOpen && (
        <section className="mb-6 rounded-xl border border-rule bg-white p-5 shadow-sm">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-serif text-lg font-semibold text-ink">
                Privacy Controls &amp; Shareable Stories
              </h2>
              <p className="text-xs text-muted">
                Mark sensitive sources Private before sharing. Stories exclude restricted items prior to generation and run a 3-part leakage check.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={storyBusy !== null}
                onClick={() => handlePublishStory("team")}
                className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-50"
              >
                {storyBusy === "team" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Share2 className="h-3.5 w-3.5" />}
                Publish Team Story
              </button>
              <button
                type="button"
                disabled={storyBusy !== null}
                onClick={() => handlePublishStory("public")}
                className="inline-flex items-center gap-1.5 rounded-lg bg-teal-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-900 disabled:opacity-50"
              >
                {storyBusy === "public" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Share2 className="h-3.5 w-3.5" />}
                Publish Public Story
              </button>
            </div>
          </div>

          {storyError && (
            <div className="mb-3 rounded-lg border border-red-300 bg-red-50 px-3.5 py-2.5 text-xs text-red-900">
              {storyError}
            </div>
          )}

          {storyResult && (
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-emerald-300 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-950">
              <span>
                <strong>{storyResult.audience.toUpperCase()} story published:</strong> {storyResult.excluded_count} excluded · leakage check{" "}
                {storyResult.check_passed ? "passed" : "failed"}.
              </span>
              <Link
                href={storyResult.url}
                className="inline-flex items-center gap-1 font-semibold underline"
              >
                Open story &amp; privacy report
                <ExternalLink className="h-3 w-3" />
              </Link>
            </div>
          )}

          {sources.length > 0 && (
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {sources.map((src) => (
                <div
                  key={src.source_file}
                  className="flex items-center justify-between gap-2 rounded-lg border border-rule bg-paper/70 px-3 py-2"
                >
                  <div className="min-w-0">
                    <div className="truncate font-mono text-xs font-semibold text-ink">{src.source_file}</div>
                    <div className="text-[10px] text-muted">
                      {src.source_type} · {src.count} items
                    </div>
                  </div>
                  <TierToggle
                    compact
                    value={src.privacy_tier}
                    onChange={(tier) => handleChangeSourceTier(src.source_file, tier)}
                  />
                </div>
              ))}
            </div>
          )}
        </section>
      )}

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

      {/* Coverage Meter */}
      <div className="mb-6">
        <CoverageMeter compact onSelectMonth={(m) => setSelectedMonth(m)} />
      </div>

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

      {/* Main layout: MonthStrip + Insights + Optional Ask side panel */}
      <div className={`grid grid-cols-1 gap-6 ${askOpen ? "xl:grid-cols-12" : ""}`}>
        <div className={askOpen ? "xl:col-span-8" : ""}>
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
                    <button
                      type="button"
                      onClick={() => setSelectedMonth(null)}
                      className="ml-2 underline hover:text-ink"
                    >
                      Clear
                    </button>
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
                    onChallenge={(target) => {
                      setChallengeDefaultText(undefined);
                      setChallengeInsight(target);
                    }}
                    onChangeTier={handleChangeInsightTier}
                  />
                ))}
              </div>
            )}
          </section>
        </div>

        {/* Ask-your-year side panel */}
        {askOpen && (
          <aside className="xl:col-span-4">
            <div className="sticky top-16">
              <AskPanel
                onOpenEvidenceId={handleOpenEvidenceId}
                onOpenInsight={(id) => setDrawerInsightId(id)}
                onChallengeInsight={(id, suggested) => {
                  const found = insights.find((i) => i.id === id) || insights[0] || null;
                  if (found) {
                    setChallengeDefaultText(suggested);
                    setChallengeInsight(found);
                  }
                }}
                onOverrideCreated={() => {
                  void refreshInsights();
                }}
              />
            </div>
          </aside>
        )}
      </div>

      {/* Evidence slide-over drawer */}
      <EvidenceDrawer
        insightId={drawerInsightId}
        onClose={() => setDrawerInsightId(null)}
        onTierChanged={() => {
          void refreshInsights();
        }}
      />

      {/* Quick single-evidence preview modal (for AskPanel citation chips) */}
      {(evidencePreview || evidencePreviewError) && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div
            className="fixed inset-0 bg-ink/35 backdrop-blur-[1px]"
            onClick={() => {
              setEvidencePreview(null);
              setEvidencePreviewError(null);
            }}
          />
          <div className="relative z-10 w-full max-w-lg rounded-xl border border-rule bg-paper p-5 shadow-2xl">
            <div className="flex items-start justify-between gap-2 border-b border-rule pb-3">
              <div>
                <div className="font-mono text-[10px] uppercase tracking-wider text-muted">
                  Cited Evidence Record
                </div>
                {evidencePreview && (
                  <div className="mt-0.5 font-mono text-xs text-ink">
                    {evidencePreview.source_type.toUpperCase()} · {evidencePreview.source_file} ({evidencePreview.locator})
                  </div>
                )}
              </div>
              <button
                type="button"
                onClick={() => {
                  setEvidencePreview(null);
                  setEvidencePreviewError(null);
                }}
                className="rounded-lg p-1 text-muted hover:bg-stone-200 hover:text-ink"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {evidencePreviewError ? (
              <p className="mt-3 text-sm text-red-800">{evidencePreviewError}</p>
            ) : evidencePreview ? (
              <div className="mt-3 space-y-2">
                <div className="font-mono text-[11px] text-muted">
                  {evidencePreview.timestamp.slice(0, 16).replace("T", " ")} · tier: {evidencePreview.privacy_tier}
                </div>
                <p className="whitespace-pre-wrap rounded-lg border border-rule bg-white p-3 text-sm leading-relaxed text-ink">
                  {evidencePreview.text}
                </p>
              </div>
            ) : null}
          </div>
        </div>
      )}

      {/* Challenge modal */}
      <ChallengeDialog
        insight={challengeInsight}
        defaultText={challengeDefaultText}
        open={challengeInsight !== null}
        onClose={() => setChallengeInsight(null)}
        onApplied={(result) => {
          setChallengeInsight(null);
          setDiffChanges(result.changed ?? []);
          setDiffOverrideId(result.override?.id ?? null);
          setDiffOverrideText(result.override?.user_text);
          setDiffOpen(true);
          void refreshInsights();
        }}
      />

      {/* Before / After diff modal */}
      <InsightDiff
        changes={diffChanges}
        overrideId={diffOverrideId}
        overrideText={diffOverrideText}
        open={diffOpen}
        onClose={() => setDiffOpen(false)}
        onUndo={handleUndoOverride}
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
