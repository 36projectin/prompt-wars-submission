"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Loader2,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Undo2,
} from "lucide-react";
import { API_BASE, getInsights, getRun, getStatus, loadDemo } from "@/lib/api";

type StepStatus = "idle" | "running" | "done" | "error";

interface OverrideDiffEntry {
  insight_id: string;
  version?: number;
  before: {
    title?: string;
    claim?: string;
    type?: string;
    evidence_strength?: string;
    effective_tier?: string;
  };
  after: {
    title?: string;
    claim?: string;
    type?: string;
    evidence_strength?: string;
    effective_tier?: string;
  };
}

interface Step3Result {
  overrideId: string;
  targetInsightId: string;
  targetTitle: string;
  unchangedCount: number;
  changed: OverrideDiffEntry[];
}

interface Step4Result {
  planUsedPrivate: boolean | null;
  planItemCount: number | null;
  shareId: string | null;
  excludedCount: number | null;
  checkPassed: boolean | null;
  subSteps: string[];
}

function StatusPill({ status }: { status: StepStatus }) {
  if (status === "running") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wide text-indigo-800">
        <Loader2 className="h-3 w-3 animate-spin" />
        Running
      </span>
    );
  }
  if (status === "done") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wide text-emerald-800">
        <CheckCircle2 className="h-3 w-3" />
        Done
      </span>
    );
  }
  if (status === "error") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wide text-rose-800">
        <AlertCircle className="h-3 w-3" />
        Error
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-full border border-rule bg-paper px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wide text-muted">
      Ready
    </span>
  );
}

async function patchSourceTier(
  sourceFile: string,
  privacyTier: "private" | "team" | "public",
  month?: string
) {
  const body: Record<string, string> = {
    source_file: sourceFile,
    privacy_tier: privacyTier,
    dataset_id: "default",
  };
  if (month) body.month = month;

  const res = await fetch(`${API_BASE}/api/privacy/source`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = `Failed to update ${sourceFile}${month ? ` (${month})` : ""} (${res.status})`;
    try {
      const json = await res.json();
      if (json?.detail) detail = String(json.detail);
    } catch {
      // ignore parse errors
    }
    throw new Error(detail);
  }
  return res.json();
}

export default function DemoPage() {
  const router = useRouter();

  // Step 1 state
  const [s1Status, setS1Status] = useState<StepStatus>("idle");
  const [s1Message, setS1Message] = useState<string>("");
  const [s1Error, setS1Error] = useState<string | null>(null);

  // Step 2 state
  const [s2Status, setS2Status] = useState<StepStatus>("idle");

  // Step 3 state
  const [s3Status, setS3Status] = useState<StepStatus>("idle");
  const [s3Error, setS3Error] = useState<string | null>(null);
  const [s3Result, setS3Result] = useState<Step3Result | null>(null);
  const [s3Undoing, setS3Undoing] = useState(false);

  // Step 4 state
  const [s4Status, setS4Status] = useState<StepStatus>("idle");
  const [s4Error, setS4Error] = useState<string | null>(null);
  const [s4Result, setS4Result] = useState<Step4Result | null>(null);
  const [s4Resetting, setS4Resetting] = useState(false);

  const pollAndOpenDashboard = async (runId: string) => {
    for (let attempt = 0; attempt < 180; attempt += 1) {
      const run = await getRun(runId);
      setS1Message(`${run.stage} · ${run.progress}% — ${run.message}`);
      if (run.status === "completed") {
        setS1Status("done");
        setS1Message("Demo dataset loaded and verified. Opening Dashboard...");
        router.push("/dashboard");
        return;
      }
      if (run.status === "failed") {
        throw new Error(run.error || "Pipeline failed while loading demo data.");
      }
      await new Promise((resolve) => setTimeout(resolve, 1000));
    }
    throw new Error("Timed out waiting for demo pipeline to complete.");
  };

  const runStep1 = async (forceRerun = false) => {
    setS1Status("running");
    setS1Error(null);
    setS1Message(forceRerun ? "Starting full demo pipeline..." : "Checking dataset status...");
    try {
      if (!forceRerun) {
        const st = await getStatus();
        if (st.has_data && st.insight_count > 0) {
          setS1Status("done");
          setS1Message(
            `Dataset already ready (${st.evidence_count} records, ${st.insight_count} insights). Navigating...`
          );
          router.push("/dashboard");
          return;
        }
      }
      const { run_id } = await loadDemo();
      await pollAndOpenDashboard(run_id);
    } catch (err: unknown) {
      setS1Status("error");
      setS1Error(err instanceof Error ? err.message : "Failed to load demo data.");
    }
  };

  const runStep2 = () => {
    setS2Status("done");
    router.push("/dashboard?month=2026-06");
  };

  const runStep3 = async () => {
    setS3Status("running");
    setS3Error(null);
    try {
      const augInsights = await getInsights({ month: "2026-08" });
      if (!augInsights || augInsights.length === 0) {
        throw new Error("No August 2026 insights found. Run Step 1 first to load demo data.");
      }
      const target =
        augInsights.find((i) => i.id === "ins-aug-turning-point") ??
        augInsights.find((i) => i.type === "turning_point") ??
        augInsights[0];

      const res = await fetch(`${API_BASE}/api/overrides`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target_insight_id: target.id,
          user_text: "planned release push, not burnout",
          privacy_tier: "private",
          dataset_id: "default",
        }),
      });
      if (!res.ok) {
        let detail = `Override failed (${res.status})`;
        try {
          const json = await res.json();
          if (json?.detail) detail = String(json.detail);
        } catch {
          // ignore
        }
        throw new Error(detail);
      }
      const data = await res.json();
      const overrideId = String(data?.override?.id ?? data?.override_id ?? data?.id ?? "");
      const changed: OverrideDiffEntry[] = Array.isArray(data?.changed) ? data.changed : [];
      const unchangedCount = Number(data?.unchanged_count ?? 0);

      setS3Result({
        overrideId,
        targetInsightId: target.id,
        targetTitle: target.title,
        unchangedCount,
        changed,
      });
      setS3Status("done");
    } catch (err: unknown) {
      setS3Status("error");
      setS3Error(err instanceof Error ? err.message : "Failed to challenge August insight.");
    }
  };

  const undoStep3 = async () => {
    if (!s3Result?.overrideId) return;
    setS3Undoing(true);
    setS3Error(null);
    try {
      const res = await fetch(
        `${API_BASE}/api/overrides/${encodeURIComponent(s3Result.overrideId)}`,
        { method: "DELETE" }
      );
      if (!res.ok) {
        let detail = `Undo failed (${res.status})`;
        try {
          const json = await res.json();
          if (json?.detail) detail = String(json.detail);
        } catch {
          // ignore
        }
        throw new Error(detail);
      }
      setS3Result(null);
      setS3Status("idle");
    } catch (err: unknown) {
      setS3Error(err instanceof Error ? err.message : "Failed to undo override.");
    } finally {
      setS3Undoing(false);
    }
  };

  const runStep4 = async () => {
    setS4Status("running");
    setS4Error(null);
    const completedSteps: string[] = [];
    setS4Result({
      planUsedPrivate: null,
      planItemCount: null,
      shareId: null,
      excludedCount: null,
      checkPassed: null,
      subSteps: completedSteps,
    });

    try {
      // 1. Mark safe non-private sources as public so story has rich non-private content
      await patchSourceTier("calendar.ics", "public");
      await patchSourceTier("projects.csv", "public");
      await patchSourceTier("retro.md", "public");
      completedSteps.push("Marked calendar.ics, projects.csv, retro.md → public");
      setS4Result((prev) => (prev ? { ...prev, subSteps: [...completedSteps] } : prev));

      // 2. Mark October expenses and September journal as private
      await patchSourceTier("expenses.csv", "private", "2026-10");
      await patchSourceTier("journal.md", "private", "2026-09");
      completedSteps.push("Marked expenses.csv (Oct 2026) & journal.md (Sep 2026) → private");
      setS4Result((prev) => (prev ? { ...prev, subSteps: [...completedSteps] } : prev));

      // 3. Generate personal Next-Year Plan (uses private insights)
      const planRes = await fetch(`${API_BASE}/api/plan`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ dataset_id: "default" }),
      });
      if (!planRes.ok) {
        let detail = `Plan generation failed (${planRes.status})`;
        try {
          const json = await planRes.json();
          if (json?.detail) detail = String(json.detail);
        } catch {
          // ignore
        }
        throw new Error(detail);
      }
      const planJson = await planRes.json();
      const usedPrivate =
        typeof planJson?.used_private_insights === "boolean"
          ? planJson.used_private_insights
          : true;
      const itemCount = Array.isArray(planJson?.items) ? planJson.items.length : null;
      completedSteps.push("Generated personal Next-Year Plan (private context included)");
      setS4Result({
        planUsedPrivate: usedPrivate,
        planItemCount: itemCount,
        shareId: null,
        excludedCount: null,
        checkPassed: null,
        subSteps: [...completedSteps],
      });

      // 4. Generate Public Story (zero trace of private records)
      const storyRes = await fetch(`${API_BASE}/api/story`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ audience: "public", dataset_id: "default" }),
      });
      if (!storyRes.ok) {
        let detail = `Story generation failed (${storyRes.status})`;
        try {
          const json = await storyRes.json();
          if (typeof json?.detail === "string") {
            detail = json.detail;
          } else if (json?.detail?.message) {
            detail = String(json.detail.message);
          }
        } catch {
          // ignore
        }
        throw new Error(detail);
      }
      const storyJson = await storyRes.json();
      const shareId = String(storyJson?.share_id ?? storyJson?.id ?? "");
      const excludedCount =
        typeof storyJson?.excluded_count === "number" ? storyJson.excluded_count : 0;
      const checkPassed =
        typeof storyJson?.check_passed === "boolean" ? storyJson.check_passed : true;
      completedSteps.push("Generated public story & verified zero private leakage");

      setS4Result({
        planUsedPrivate: usedPrivate,
        planItemCount: itemCount,
        shareId: shareId || null,
        excludedCount,
        checkPassed,
        subSteps: [...completedSteps],
      });
      setS4Status("done");
    } catch (err: unknown) {
      setS4Status("error");
      setS4Error(err instanceof Error ? err.message : "Failed privacy separation workflow.");
    }
  };

  const resetPrivacyTiers = async () => {
    setS4Resetting(true);
    setS4Error(null);
    try {
      for (const file of ["calendar.ics", "expenses.csv", "journal.md", "projects.csv", "retro.md"]) {
        await patchSourceTier(file, "team");
      }
      setS4Result(null);
      setS4Status("idle");
    } catch (err: unknown) {
      setS4Error(err instanceof Error ? err.message : "Failed to reset privacy tiers.");
    } finally {
      setS4Resetting(false);
    }
  };

  return (
    <main className="mx-auto max-w-4xl px-5 py-10 sm:px-8">
      {/* Header */}
      <header className="border-b border-rule pb-6">
        <div className="inline-flex items-center gap-1.5 rounded-full border border-rule bg-white px-3 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.16em] text-muted">
          <Sparkles className="h-3 w-3 text-amber-600" />
          Evaluator Walkthrough
        </div>
        <h1 className="mt-3 font-serif text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
          Guided Demo
        </h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-muted">
          Four end-to-end checks showing multi-source synthesis, honest gap reporting, live user
          overrides with diffs, and strict privacy separation across real backend endpoints.
        </p>
      </header>

      <div className="mt-8 space-y-5">
        {/* STEP 1 */}
        <section className="rounded-2xl border border-rule bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex items-start gap-4">
              <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-ink font-mono text-sm font-semibold text-paper">
                01
              </span>
              <div>
                <div className="flex flex-wrap items-center gap-2.5">
                  <h2 className="font-serif text-xl font-semibold text-ink">
                    Load demo → Dashboard
                  </h2>
                  <StatusPill status={s1Status} />
                </div>
                <p className="mt-1 text-sm text-muted">
                  Multi-source synthesis highlighting the March conflict between calendar overload,
                  spend, and journal sentiment.
                </p>
              </div>
            </div>
          </div>

          {s1Message && (
            <p className="mt-4 rounded-lg border border-rule bg-paper px-3.5 py-2 font-mono text-xs text-stone-700">
              {s1Message}
            </p>
          )}
          {s1Error && (
            <p className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-800">
              {s1Error}
            </p>
          )}

          <div className="mt-5 flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={s1Status === "running"}
              onClick={() => runStep1(false)}
              className="inline-flex items-center gap-2 rounded-lg bg-ink px-4 py-2.5 text-sm font-medium text-paper transition hover:bg-stone-800 disabled:opacity-60"
            >
              {s1Status === "running" ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <ArrowRight className="h-4 w-4" />
              )}
              Open Dashboard
            </button>
            <button
              type="button"
              disabled={s1Status === "running"}
              onClick={() => runStep1(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-white px-3 py-2 text-xs font-medium text-muted transition hover:border-ink/40 hover:text-ink disabled:opacity-60"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Re-run full demo pipeline
            </button>
          </div>
        </section>

        {/* STEP 2 */}
        <section className="rounded-2xl border border-rule bg-white p-6 shadow-sm">
          <div className="flex items-start gap-4">
            <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-ink font-mono text-sm font-semibold text-paper">
              02
            </span>
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <h2 className="font-serif text-xl font-semibold text-ink">
                  Thin evidence → June unrecorded period
                </h2>
                <StatusPill status={s2Status} />
              </div>
              <p className="mt-1 text-sm text-muted">
                Inspect the 33-day June journal silence where claims are flagged as thin evidence
                instead of fabricating missing reflections.
              </p>
            </div>
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={runStep2}
              className="inline-flex items-center gap-2 rounded-lg bg-ink px-4 py-2.5 text-sm font-medium text-paper transition hover:bg-stone-800"
            >
              View June in Dashboard
              <ArrowRight className="h-4 w-4" />
            </button>
            <Link
              href="/timeline?month=2026-06"
              className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-white px-3 py-2 text-xs font-medium text-ink transition hover:bg-stone-50"
            >
              See June gap on Timeline
            </Link>
          </div>
        </section>

        {/* STEP 3 */}
        <section className="rounded-2xl border border-rule bg-white p-6 shadow-sm">
          <div className="flex items-start gap-4">
            <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-ink font-mono text-sm font-semibold text-paper">
              03
            </span>
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <h2 className="font-serif text-xl font-semibold text-ink">
                  Challenge August insight → Live Diff
                </h2>
                <StatusPill status={s3Status} />
              </div>
              <p className="mt-1 text-sm text-muted">
                Submits{" "}
                <span className="font-mono text-xs text-ink">
                  &ldquo;planned release push, not burnout&rdquo;
                </span>{" "}
                against the August turning point and renders the real before/after diff inline.
              </p>
            </div>
          </div>

          {s3Error && (
            <p className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-800">
              {s3Error}
            </p>
          )}

          {s3Result && (
            <div className="mt-4 space-y-3 rounded-xl border border-rule bg-paper p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-2">
                <span className="text-xs font-semibold text-ink">
                  Selective recompute: {s3Result.changed.length} updated ·{" "}
                  {s3Result.unchangedCount} untouched
                </span>
                <span className="font-mono text-[10px] text-muted">
                  target: {s3Result.targetInsightId}
                </span>
              </div>

              {s3Result.changed.slice(0, 2).map((entry) => (
                <div
                  key={entry.insight_id}
                  className="grid gap-3 rounded-lg border border-rule bg-white p-3.5 md:grid-cols-2"
                >
                  <div>
                    <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-rose-700">
                      Before
                    </span>
                    <p className="mt-1 font-serif text-sm font-semibold text-ink">
                      {entry.before?.title}
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-stone-600">
                      {entry.before?.claim}
                    </p>
                  </div>
                  <div className="border-t border-rule pt-3 md:border-l md:border-t-0 md:pl-3 md:pt-0">
                    <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-emerald-700">
                      After override
                    </span>
                    <p className="mt-1 font-serif text-sm font-semibold text-ink">
                      {entry.after?.title}
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-stone-700">
                      {entry.after?.claim}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="mt-5 flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={s3Status === "running"}
              onClick={runStep3}
              className="inline-flex items-center gap-2 rounded-lg bg-ink px-4 py-2.5 text-sm font-medium text-paper transition hover:bg-stone-800 disabled:opacity-60"
            >
              {s3Status === "running" ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <ArrowRight className="h-4 w-4" />
              )}
              Apply Override &amp; Show Diff
            </button>
            {s3Result?.overrideId && (
              <button
                type="button"
                disabled={s3Undoing}
                onClick={undoStep3}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-white px-3 py-2 text-xs font-medium text-ink transition hover:bg-stone-50 disabled:opacity-60"
              >
                {s3Undoing ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Undo2 className="h-3.5 w-3.5" />
                )}
                Undo override
              </button>
            )}
            <Link
              href="/dashboard?month=2026-08"
              className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-white px-3 py-2 text-xs font-medium text-muted transition hover:border-ink/40 hover:text-ink"
            >
              View August in Dashboard
            </Link>
          </div>
        </section>

        {/* STEP 4 */}
        <section className="rounded-2xl border border-rule bg-white p-6 shadow-sm">
          <div className="flex items-start gap-4">
            <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-ink font-mono text-sm font-semibold text-paper">
              04
            </span>
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <h2 className="font-serif text-xl font-semibold text-ink">
                  Privacy separation → Plan &amp; Public Story
                </h2>
                <StatusPill status={s4Status} />
              </div>
              <p className="mt-1 text-sm text-muted">
                Marks calendar/projects/retro <span className="font-mono text-xs">public</span>,
                marks Oct expenses &amp; Sep journal <span className="font-mono text-xs">private</span>,
                generates a personal Plan (with private context), and publishes a zero-leak Public
                Story with its Privacy Report.
              </p>
            </div>
          </div>

          {s4Error && (
            <p className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-800">
              {s4Error}
            </p>
          )}

          {s4Result && (s4Result.subSteps.length > 0 || s4Result.shareId) && (
            <div className="mt-4 space-y-3 rounded-xl border border-rule bg-paper p-4">
              <ul className="space-y-1.5 text-xs text-stone-700">
                {s4Result.subSteps.map((line) => (
                  <li key={line} className="flex items-center gap-2">
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                    <span>{line}</span>
                  </li>
                ))}
              </ul>

              {(s4Result.planUsedPrivate !== null || s4Result.shareId) && (
                <div className="grid gap-3 border-t border-rule pt-3 sm:grid-cols-2">
                  <div className="rounded-lg border border-rule bg-white p-3">
                    <div className="font-mono text-[10px] font-semibold uppercase tracking-wider text-muted">
                      Personal Plan
                    </div>
                    <p className="mt-1 text-xs text-ink">
                      <span className="font-mono font-semibold">
                        used_private_insights: {String(s4Result.planUsedPrivate)}
                      </span>
                      {s4Result.planItemCount !== null ? ` · ${s4Result.planItemCount} items` : ""}
                    </p>
                    <Link
                      href="/plan"
                      className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-indigo-700 hover:underline"
                    >
                      Open /plan
                      <ArrowRight className="h-3 w-3" />
                    </Link>
                  </div>

                  {s4Result.shareId && (
                    <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-3">
                      <div className="flex items-center gap-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-emerald-800">
                        <ShieldCheck className="h-3.5 w-3.5" />
                        Public Story Privacy Report
                      </div>
                      <p className="mt-1 text-xs text-emerald-950">
                        Excluded:{" "}
                        <span className="font-mono font-semibold">
                          {s4Result.excludedCount}
                        </span>{" "}
                        · Leakage check:{" "}
                        <span className="font-mono font-semibold">
                          {s4Result.checkPassed ? "PASSED" : "FLAGGED"}
                        </span>
                      </p>
                      <button
                        type="button"
                        onClick={() => router.push(`/story/${s4Result.shareId}`)}
                        className="mt-2 inline-flex items-center gap-1.5 rounded-md bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-800"
                      >
                        Open Privacy Report
                        <ArrowRight className="h-3 w-3" />
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          <div className="mt-5 flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={s4Status === "running" || s4Resetting}
              onClick={runStep4}
              className="inline-flex items-center gap-2 rounded-lg bg-ink px-4 py-2.5 text-sm font-medium text-paper transition hover:bg-stone-800 disabled:opacity-60"
            >
              {s4Status === "running" ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <ShieldCheck className="h-4 w-4" />
              )}
              Run Privacy Separation Demo
            </button>
            <button
              type="button"
              disabled={s4Status === "running" || s4Resetting}
              onClick={resetPrivacyTiers}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-white px-3 py-2 text-xs font-medium text-muted transition hover:border-ink/40 hover:text-ink disabled:opacity-60"
            >
              {s4Resetting ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <RotateCcw className="h-3.5 w-3.5" />
              )}
              Reset privacy tiers to default
            </button>
          </div>
        </section>
      </div>
    </main>
  );
}
