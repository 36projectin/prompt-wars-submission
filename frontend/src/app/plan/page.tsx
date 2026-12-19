"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  ChevronDown,
  ChevronUp,
  Compass,
  Download,
  FileText,
  Loader2,
  Lock,
  ShieldCheck,
  Sparkles,
  Target,
  Repeat,
  ShieldAlert,
  X,
  Globe,
  Users,
} from "lucide-react";
import { TierToggle, type PrivacyTier } from "@/components/TierToggle";
import { API_BASE, formatMonthShort, getInsightDetail } from "@/lib/api";
import type { InsightDetail } from "@/lib/types";

interface PrivacySourceRow {
  source_file: string;
  source_type: string;
  count: number;
  privacy_tier: PrivacyTier;
  tiers_breakdown: {
    private: number;
    team: number;
    public: number;
  };
  months: string[];
}

interface PlanItem {
  quarter: "Q1" | "Q2" | "Q3" | "Q4";
  kind: "goal" | "habit" | "guardrail";
  text: string;
  justification_insight_ids: string[];
  risk_flag: string | null;
  estimated_meeting_hours_per_week: number | null;
  estimated_projects: number | null;
}

interface QuarterLoad {
  planned_projects: number;
  planned_meeting_hours_per_week: number;
  max_sustainable_projects: number;
  max_sustainable_meeting_hours_per_week: number;
  overloaded: boolean;
  reasons: string[];
}

interface PlanCapacity {
  months_count: number;
  quarters_covered: number;
  total_projects_finished: number;
  avg_projects_finished_per_quarter: number;
  mean_monthly_meeting_hours: number;
  avg_meeting_hours_per_week: number;
  max_sustainable_meeting_hours_per_week: number;
  max_sustainable_projects_per_quarter: number;
  overload_months: string[];
  yearly_mean_spend: number;
  total_spend: number;
  monthly_meeting_hours_per_week: Record<string, number>;
}

interface PlanResponse {
  dataset_id: string;
  generated_at: string;
  goals: string | null;
  summary: string;
  llm_mode: "gemini" | "fallback";
  used_private_insights: boolean;
  capacity: PlanCapacity;
  items: PlanItem[];
  overcommit_quarters: string[];
  quarter_loads: Record<string, QuarterLoad>;
  insight_titles: Record<string, string>;
  markdown: string;
}

const QUARTERS: Array<"Q1" | "Q2" | "Q3" | "Q4"> = ["Q1", "Q2", "Q3", "Q4"];
const QUARTER_SUBTITLES: Record<"Q1" | "Q2" | "Q3" | "Q4", string> = {
  Q1: "Jan – Mar · Reset & Baseline",
  Q2: "Apr – Jun · Core Execution",
  Q3: "Jul – Sep · Pace & Recovery",
  Q4: "Oct – Dec · Closeout & Audit",
};

const KIND_META: Record<
  PlanItem["kind"],
  { label: string; icon: typeof Target; badgeClass: string }
> = {
  goal: {
    label: "Goal",
    icon: Target,
    badgeClass: "border-ink/20 bg-ink/5 text-ink",
  },
  habit: {
    label: "Habit",
    icon: Repeat,
    badgeClass: "border-emerald-200 bg-emerald-50 text-emerald-800",
  },
  guardrail: {
    label: "Guardrail",
    icon: ShieldAlert,
    badgeClass: "border-amber-200 bg-amber-50 text-amber-900",
  },
};

function TierPill({ tier }: { tier?: string | null }) {
  const t = (tier || "team").toLowerCase();
  if (t === "private") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-800">
        <Lock className="h-3 w-3" /> Private
      </span>
    );
  }
  if (t === "public") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-800">
        <Globe className="h-3 w-3" /> Public
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-900">
      <Users className="h-3 w-3" /> Team
    </span>
  );
}

export default function PlanPage() {
  const [goals, setGoals] = useState("");
  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [generating, setGenerating] = useState(false);
  const [initialLoading, setInitialLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Source Privacy Controls state
  const [privacyOpen, setPrivacyOpen] = useState(true);
  const [sources, setSources] = useState<PrivacySourceRow[]>([]);
  const [sourcesLoading, setSourcesLoading] = useState(false);
  const [updatingSource, setUpdatingSource] = useState<string | null>(null);
  const [privacyNotice, setPrivacyNotice] = useState<string | null>(null);

  // Insight justification popover state
  const [activeInsightId, setActiveInsightId] = useState<string | null>(null);
  const [insightDetail, setInsightDetail] = useState<InsightDetail | null>(null);
  const [insightLoading, setInsightLoading] = useState(false);
  const [insightError, setInsightError] = useState<string | null>(null);

  const fetchSources = useCallback(async () => {
    setSourcesLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/privacy/sources`, { cache: "no-store" });
      if (!res.ok) throw new Error(`Failed to load sources (${res.status})`);
      const data = (await res.json()) as PrivacySourceRow[];
      setSources(data);
    } catch (err) {
      setPrivacyNotice(err instanceof Error ? err.message : "Could not load privacy sources.");
    } finally {
      setSourcesLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      try {
        const [planRes] = await Promise.all([
          fetch(`${API_BASE}/api/plan/latest`, { cache: "no-store" }),
          fetchSources(),
        ]);
        if (!cancelled && planRes.ok) {
          const data = (await planRes.json()) as PlanResponse;
          setPlan(data);
          if (data.goals) setGoals(data.goals);
        }
      } catch {
        // Ignore missing latest plan on first visit
      } finally {
        if (!cancelled) setInitialLoading(false);
      }
    }
    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, [fetchSources]);

  const handleGeneratePlan = async () => {
    setGenerating(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/plan`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          goals: goals.trim() || null,
          dataset_id: "default",
        }),
      });
      if (!res.ok) {
        let msg = `Plan generation failed (${res.status})`;
        try {
          const body = await res.json();
          if (body?.detail) msg = String(body.detail);
        } catch {
          // ignore
        }
        throw new Error(msg);
      }
      const data = (await res.json()) as PlanResponse;
      setPlan(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate plan.");
    } finally {
      setGenerating(false);
    }
  };

  const handleSourceTierChange = async (sourceFile: string, nextTier: PrivacyTier) => {
    setUpdatingSource(sourceFile);
    setPrivacyNotice(null);
    try {
      const res = await fetch(`${API_BASE}/api/privacy/source`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          source_file: sourceFile,
          privacy_tier: nextTier,
          dataset_id: "default",
        }),
      });
      if (!res.ok) {
        throw new Error(`Failed to update privacy tier (${res.status})`);
      }
      const data = (await res.json()) as {
        updated_count: number;
        stale_stories_marked: number;
        privacy_tier: string;
      };
      const staleMsg =
        data.stale_stories_marked > 0
          ? ` · ${data.stale_stories_marked} existing ${data.stale_stories_marked === 1 ? "story" : "stories"} marked stale`
          : "";
      setPrivacyNotice(
        `Updated ${sourceFile} (${data.updated_count} records) to ${data.privacy_tier}${staleMsg}.`
      );
      await fetchSources();
    } catch (err) {
      setPrivacyNotice(err instanceof Error ? err.message : "Update failed.");
    } finally {
      setUpdatingSource(null);
    }
  };

  const handleDownloadMarkdown = () => {
    if (!plan?.markdown) return;
    const blob = new Blob([plan.markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "next-year-plan.md";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const openInsightPopover = async (insightId: string) => {
    setActiveInsightId(insightId);
    setInsightDetail(null);
    setInsightError(null);
    setInsightLoading(true);
    try {
      const detail = await getInsightDetail(insightId);
      setInsightDetail(detail);
    } catch (err) {
      setInsightError(err instanceof Error ? err.message : "Could not load insight details.");
    } finally {
      setInsightLoading(false);
    }
  };

  const closeInsightPopover = () => {
    setActiveInsightId(null);
    setInsightDetail(null);
    setInsightError(null);
  };

  const capacity = plan?.capacity;

  return (
    <main className="mx-auto max-w-7xl px-5 py-8 sm:px-8">
      {/* Header */}
      <header className="flex flex-col gap-4 border-b border-rule pb-6 md:flex-row md:items-end md:justify-between">
        <div className="max-w-2xl">
          <div className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-[11px] font-medium text-rose-800">
            <Lock className="h-3 w-3" />
            <span>Strictly Private Workspace</span>
          </div>
          <h1 className="font-serif text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
            Next-Year Plan
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            A calm, capacity-grounded roadmap shaped by your real year—including private
            reflections and spending records that stay strictly off public or team stories.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {plan?.markdown && (
            <button
              type="button"
              onClick={handleDownloadMarkdown}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-white px-3.5 py-2 text-xs font-medium text-ink shadow-sm transition hover:bg-stone-50"
            >
              <Download className="h-3.5 w-3.5" />
              <span>Download plan (.md)</span>
            </button>
          )}
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-1 rounded-lg border border-rule bg-white px-3 py-2 text-xs font-medium text-muted transition hover:text-ink"
          >
            <span>Back to Dashboard</span>
            <ArrowUpRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </header>

      {/* Collapsible Source Privacy Controls */}
      <section className="mt-6 rounded-2xl border border-rule bg-white shadow-sm">
        <button
          type="button"
          onClick={() => setPrivacyOpen((prev) => !prev)}
          className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left transition hover:bg-stone-50/70"
        >
          <div className="flex items-center gap-3">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-stone-100 text-ink">
              <ShieldCheck className="h-4 w-4" />
            </span>
            <div>
              <h2 className="font-serif text-base font-semibold text-ink">
                Source Privacy Controls
              </h2>
              <p className="text-xs text-muted">
                Set file-level defaults (Private / Team / Public). Changing any tier marks existing Stories stale so nothing leaks.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 text-xs text-muted">
            <span className="hidden font-mono sm:inline">{sources.length} sources</span>
            {privacyOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </div>
        </button>

        {privacyOpen && (
          <div className="border-t border-rule px-5 py-4">
            {privacyNotice && (
              <div className="mb-3 rounded-lg border border-amber-200 bg-amber-50/80 px-3 py-2 text-xs text-amber-950">
                {privacyNotice}
              </div>
            )}

            {sourcesLoading && sources.length === 0 ? (
              <div className="flex items-center gap-2 py-4 text-xs text-muted">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>Loading source files…</span>
              </div>
            ) : sources.length === 0 ? (
              <p className="py-3 text-xs text-muted">
                No ingested source files found yet. Load the demo dataset or upload files on the home page.
              </p>
            ) : (
              <div className="divide-y divide-rule/70">
                {sources.map((src) => {
                  const firstMonth = src.months[0];
                  const lastMonth = src.months[src.months.length - 1];
                  const rangeLabel =
                    firstMonth && lastMonth
                      ? firstMonth === lastMonth
                        ? formatMonthShort(firstMonth)
                        : `${formatMonthShort(firstMonth)} – ${formatMonthShort(lastMonth)}`
                      : "—";
                  const isBusy = updatingSource === src.source_file;
                  return (
                    <div
                      key={src.source_file}
                      className="flex flex-col gap-3 py-3 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <FileText className="h-3.5 w-3.5 shrink-0 text-muted" />
                          <span className="truncate font-mono text-xs font-medium text-ink">
                            {src.source_file}
                          </span>
                          <span className="rounded bg-stone-100 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-muted">
                            {src.source_type}
                          </span>
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
                          <span>{src.count} records</span>
                          <span>{rangeLabel}</span>
                          <span className="font-mono text-[10px]">
                            <span className="text-rose-700">{src.tiers_breakdown.private} priv</span>
                            {" · "}
                            <span className="text-amber-800">{src.tiers_breakdown.team} team</span>
                            {" · "}
                            <span className="text-emerald-700">{src.tiers_breakdown.public} pub</span>
                          </span>
                        </div>
                      </div>

                      <div className="flex shrink-0 items-center gap-2">
                        {isBusy && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted" />}
                        <TierToggle
                          value={src.privacy_tier}
                          disabled={isBusy}
                          compact
                          title={`Set privacy tier for ${src.source_file}`}
                          onChange={(tier) => handleSourceTierChange(src.source_file, tier)}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </section>

      {/* Goals input & Generate CTA */}
      <section className="mt-6 rounded-2xl border border-rule bg-white p-5 shadow-sm">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end">
          <div className="flex-1">
            <label htmlFor="plan-goals" className="block font-serif text-base font-semibold text-ink">
              Your goals / focus for next year <span className="font-sans text-xs font-normal text-muted">(optional)</span>
            </label>
            <p className="mt-0.5 text-xs text-muted">
              Tell the planner what matters most—or leave blank to derive a sustainable baseline directly from your year.
            </p>
            <textarea
              id="plan-goals"
              rows={3}
              value={goals}
              onChange={(e) => setGoals(e.target.value)}
              placeholder="e.g., Ship two major platform launches without after-8pm war rooms, protect morning deep-work blocks, and smooth out discretionary spending peaks…"
              className="mt-2.5 w-full rounded-xl border border-rule bg-paper px-3.5 py-2.5 text-sm text-ink placeholder:text-muted/70 focus:border-ink/40 focus:outline-none focus:ring-2 focus:ring-ink/10"
            />
          </div>

          <button
            type="button"
            disabled={generating}
            onClick={handleGeneratePlan}
            className="inline-flex h-11 shrink-0 items-center justify-center gap-2 rounded-xl bg-ink px-5 text-sm font-medium text-paper shadow-sm transition hover:bg-stone-800 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {generating ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>Generating Plan…</span>
              </>
            ) : (
              <>
                <Sparkles className="h-4 w-4" />
                <span>Generate Next-Year Plan</span>
              </>
            )}
          </button>
        </div>

        {error && (
          <div className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
            {error}
          </div>
        )}
      </section>

      {/* Initial loading / Empty state */}
      {initialLoading ? (
        <div className="mt-10 flex items-center justify-center gap-2 text-sm text-muted">
          <Loader2 className="h-4 w-4 animate-spin" />
          <span>Checking for saved plan…</span>
        </div>
      ) : !plan ? (
        <section className="mt-8 rounded-2xl border border-dashed border-rule bg-white/60 px-6 py-12 text-center">
          <Compass className="mx-auto h-8 w-8 text-muted" />
          <h2 className="mt-3 font-serif text-xl font-semibold text-ink">
            No plan drafted yet
          </h2>
          <p className="mx-auto mt-1.5 max-w-md text-sm text-muted">
            Click <strong className="font-medium text-ink">Generate Next-Year Plan</strong> above to compute your
            historical capacity baseline, flag over-commitment risks, and draft four grounded quarters.
          </p>
        </section>
      ) : (
        <>
          {/* Privacy incorporation badge + Summary */}
          <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-wrap items-center gap-2">
              {plan.used_private_insights ? (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-3 py-1 text-xs font-medium text-rose-800">
                  <Lock className="h-3.5 w-3.5" />
                  Includes private insights — kept off public stories
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-rule bg-white px-3 py-1 text-xs font-medium text-muted">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  No private insights present in dataset
                </span>
              )}
              <span className="rounded-full border border-rule bg-white px-2.5 py-1 font-mono text-[11px] text-muted">
                {plan.llm_mode === "gemini" ? "Gemini synthesis" : "Capacity baseline draft"}
              </span>
            </div>

            <span className="font-mono text-[11px] text-muted">
              Generated {new Date(plan.generated_at).toLocaleString()}
            </span>
          </div>

          {plan.summary && (
            <p className="mt-3 max-w-3xl font-serif text-lg leading-relaxed text-ink/90">
              {plan.summary}
            </p>
          )}

          {/* Capacity summary bar */}
          {capacity && (
            <section className="mt-6 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-2xl border border-rule bg-white p-4 shadow-sm">
                <p className="text-[11px] font-medium uppercase tracking-wider text-muted">
                  Projects finished / qtr
                </p>
                <div className="mt-1.5 flex items-baseline gap-2">
                  <span className="font-mono text-2xl font-semibold text-ink">
                    {capacity.avg_projects_finished_per_quarter}
                  </span>
                  <span className="text-xs text-muted">
                    max {capacity.max_sustainable_projects_per_quarter} (+25%)
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-muted">
                  {capacity.total_projects_finished} total across {capacity.months_count} mo
                </p>
              </div>

              <div className="rounded-2xl border border-rule bg-white p-4 shadow-sm">
                <p className="text-[11px] font-medium uppercase tracking-wider text-muted">
                  Avg meeting hrs / wk
                </p>
                <div className="mt-1.5 flex items-baseline gap-2">
                  <span className="font-mono text-2xl font-semibold text-ink">
                    {capacity.avg_meeting_hours_per_week}h
                  </span>
                  <span className="text-xs text-muted">
                    max {capacity.max_sustainable_meeting_hours_per_week}h (+25%)
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-muted">
                  {capacity.mean_monthly_meeting_hours}h / month historical mean
                </p>
              </div>

              <div className="rounded-2xl border border-rule bg-white p-4 shadow-sm">
                <p className="text-[11px] font-medium uppercase tracking-wider text-muted">
                  Overload months
                </p>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {capacity.overload_months.length > 0 ? (
                    capacity.overload_months.map((m) => (
                      <span
                        key={m}
                        className="rounded-md border border-amber-200 bg-amber-50 px-2 py-0.5 font-mono text-xs font-medium text-amber-900"
                      >
                        {formatMonthShort(m)}
                      </span>
                    ))
                  ) : (
                    <span className="text-sm font-medium text-emerald-700">None detected</span>
                  )}
                </div>
                <p className="mt-1.5 text-[11px] text-muted">
                  Peak meetings, late nights, weekends, or low energy
                </p>
              </div>

              <div className="rounded-2xl border border-rule bg-white p-4 shadow-sm">
                <p className="text-[11px] font-medium uppercase tracking-wider text-muted">
                  +25% Capacity Guardrail
                </p>
                <div className="mt-1.5 flex items-baseline gap-2">
                  {plan.overcommit_quarters.length > 0 ? (
                    <span className="inline-flex items-center gap-1.5 font-mono text-lg font-semibold text-rose-700">
                      <AlertTriangle className="h-4 w-4" />
                      {plan.overcommit_quarters.join(", ")} flagged
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 text-lg font-semibold text-emerald-700">
                      <ShieldCheck className="h-4 w-4" />
                      All quarters balanced
                    </span>
                  )}
                </div>
                <p className="mt-1 text-[11px] text-muted">
                  Mean spend: ${capacity.yearly_mean_spend.toLocaleString()}/mo
                </p>
              </div>
            </section>
          )}

          {/* Over-commitment alert banner */}
          {plan.overcommit_quarters.length > 0 && (
            <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-950">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
              <div>
                <span className="font-semibold">Over-commitment risk detected</span> in{" "}
                <span className="font-mono font-semibold">{plan.overcommit_quarters.join(", ")}</span>.
                Planned load exceeds your historical capacity baseline by more than 25%. Consider cutting
                scope or shifting meetings async before locking the quarter.
              </div>
            </div>
          )}

          {/* 2x2 Quarterly Grid */}
          <section className="mt-6 grid grid-cols-1 gap-5 lg:grid-cols-2">
            {QUARTERS.map((q) => {
              const qItems = plan.items.filter((it) => it.quarter === q);
              const qLoad = plan.quarter_loads?.[q];
              const isOverloaded = plan.overcommit_quarters.includes(q) || qLoad?.overloaded;
              return (
                <article
                  key={q}
                  className={[
                    "flex flex-col rounded-2xl border bg-white p-5 shadow-sm",
                    isOverloaded ? "border-amber-300 ring-1 ring-amber-200/70" : "border-rule",
                  ].join(" ")}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2 border-b border-rule/80 pb-3.5">
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="font-serif text-2xl font-semibold text-ink">{q}</h3>
                        {isOverloaded && (
                          <span className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-[11px] font-semibold text-rose-800">
                            <AlertTriangle className="h-3 w-3" />
                            Over-commitment risk
                          </span>
                        )}
                      </div>
                      <p className="mt-0.5 text-xs text-muted">{QUARTER_SUBTITLES[q]}</p>
                    </div>

                    {qLoad && (
                      <div className="text-right font-mono text-[11px] text-muted">
                        <div>
                          <span className={isOverloaded ? "font-semibold text-rose-700" : "text-ink"}>
                            {qLoad.planned_projects}
                          </span>{" "}
                          / {qLoad.max_sustainable_projects} proj
                        </div>
                        <div>
                          <span className={isOverloaded ? "font-semibold text-rose-700" : "text-ink"}>
                            {qLoad.planned_meeting_hours_per_week}h
                          </span>{" "}
                          / {qLoad.max_sustainable_meeting_hours_per_week}h wk
                        </div>
                      </div>
                    )}
                  </div>

                  {qLoad?.reasons && qLoad.reasons.length > 0 && (
                    <div className="mt-3 rounded-lg border border-amber-200/80 bg-amber-50/70 px-3 py-2 text-[11px] leading-relaxed text-amber-950">
                      {qLoad.reasons.map((r, idx) => (
                        <div key={idx}>{r}</div>
                      ))}
                    </div>
                  )}

                  <div className="mt-4 flex flex-1 flex-col gap-3">
                    {qItems.length === 0 ? (
                      <p className="text-xs italic text-muted">No items assigned to {q}.</p>
                    ) : (
                      qItems.map((item, idx) => {
                        const meta = KIND_META[item.kind] || KIND_META.goal;
                        const KindIcon = meta.icon;
                        return (
                          <div
                            key={`${q}-${item.kind}-${idx}`}
                            className={[
                              "rounded-xl border p-3.5 transition",
                              item.risk_flag
                                ? "border-rose-200/90 bg-rose-50/30"
                                : "border-rule/80 bg-paper/70",
                            ].join(" ")}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span
                                className={[
                                  "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium",
                                  meta.badgeClass,
                                ].join(" ")}
                              >
                                <KindIcon className="h-3 w-3" />
                                {meta.label}
                              </span>

                              <div className="flex flex-wrap items-center gap-1.5">
                                {item.risk_flag && (
                                  <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-semibold text-rose-800">
                                    <AlertTriangle className="h-2.5 w-2.5" />
                                    {item.risk_flag}
                                  </span>
                                )}
                                {item.estimated_projects !== null && item.estimated_projects > 0 && (
                                  <span className="font-mono text-[10px] text-muted">
                                    {item.estimated_projects} proj
                                  </span>
                                )}
                                {item.estimated_meeting_hours_per_week !== null && (
                                  <span className="font-mono text-[10px] text-muted">
                                    {item.estimated_meeting_hours_per_week}h/wk
                                  </span>
                                )}
                              </div>
                            </div>

                            <p className="mt-2 text-sm leading-relaxed text-ink">{item.text}</p>

                            {item.justification_insight_ids.length > 0 && (
                              <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                                <span className="text-[10px] font-medium uppercase tracking-wider text-muted">
                                  Grounded in:
                                </span>
                                {item.justification_insight_ids.map((iid) => {
                                  const label = plan.insight_titles?.[iid] || iid;
                                  return (
                                    <button
                                      key={iid}
                                      type="button"
                                      onClick={() => void openInsightPopover(iid)}
                                      className="inline-flex max-w-[260px] items-center gap-1 truncate rounded-md border border-rule bg-white px-2 py-0.5 text-[11px] text-ink/85 transition hover:border-ink/40 hover:text-ink"
                                      title={`Inspect insight ${iid}`}
                                    >
                                      <span className="truncate">{label}</span>
                                      <ArrowUpRight className="h-3 w-3 shrink-0 text-muted" />
                                    </button>
                                  );
                                })}
                              </div>
                            )}
                          </div>
                        );
                      })
                    )}
                  </div>
                </article>
              );
            })}
          </section>
        </>
      )}

      {/* Inline Insight Detail Popover Modal */}
      {activeInsightId && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-ink/35 p-4 backdrop-blur-[1px]"
          onClick={closeInsightPopover}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Justification insight details"
            className="max-h-[85vh] w-full max-w-xl overflow-y-auto rounded-2xl border border-rule bg-paper p-6 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 border-b border-rule pb-3">
              <div>
                <p className="font-mono text-[11px] text-muted">{activeInsightId}</p>
                <h3 className="mt-0.5 font-serif text-xl font-semibold text-ink">
                  {insightDetail?.title || plan?.insight_titles?.[activeInsightId] || "Insight Details"}
                </h3>
              </div>
              <button
                type="button"
                onClick={closeInsightPopover}
                aria-label="Close insight detail"
                className="rounded-lg p-1.5 text-muted transition hover:bg-stone-200/70 hover:text-ink"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {insightLoading ? (
              <div className="flex items-center gap-2 py-8 text-sm text-muted">
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>Loading verified insight…</span>
              </div>
            ) : insightError ? (
              <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                {insightError}
              </div>
            ) : insightDetail ? (
              <div className="mt-4 space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-full border border-rule bg-white px-2.5 py-0.5 text-[11px] font-medium capitalize text-ink">
                    {insightDetail.type.replace("_", " ")}
                  </span>
                  <span className="rounded-full border border-rule bg-white px-2.5 py-0.5 text-[11px] font-medium text-ink">
                    Strength: {insightDetail.evidence_strength}
                  </span>
                  <TierPill tier={(insightDetail as { effective_tier?: string }).effective_tier} />
                </div>

                <p className="text-sm leading-relaxed text-ink">{insightDetail.claim}</p>

                {insightDetail.resolved_metrics && insightDetail.resolved_metrics.length > 0 && (
                  <div>
                    <p className="text-[11px] font-medium uppercase tracking-wider text-muted">
                      Cited metrics
                    </p>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {insightDetail.resolved_metrics.map((m) => (
                        <span
                          key={m.key}
                          className="rounded-md border border-rule bg-white px-2 py-1 font-mono text-[11px] text-ink"
                        >
                          {formatMonthShort(m.month)} {m.label}:{" "}
                          <strong className="font-semibold">{m.value ?? "—"}</strong>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                <div className="flex items-center justify-between border-t border-rule pt-3 text-xs text-muted">
                  <span>
                    {insightDetail.supporting_count} supporting record(s) across{" "}
                    {insightDetail.distinct_source_types.join(", ") || "records"}
                  </span>
                  <Link
                    href="/dashboard"
                    className="inline-flex items-center gap-1 font-medium text-ink hover:underline"
                  >
                    Open in Dashboard
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      )}
    </main>
  );
}
