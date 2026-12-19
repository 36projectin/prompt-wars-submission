"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Database,
  FileText,
  Loader2,
  Sparkles,
  UploadCloud,
  X,
} from "lucide-react";
import { API_BASE, getRun, getStatus, loadDemo, uploadFiles } from "@/lib/api";
import type { AppStatus, PipelineRun } from "@/lib/types";

const ALLOWED_EXTS = [".ics", ".csv", ".md", ".txt"];

const STAGES = [
  { key: "ingest", label: "Ingest", desc: "Parse files & expand recurring calendar events into atomic Evidence." },
  { key: "metrics", label: "Metrics & gaps", desc: "Pure-Python monthly metrics + 21-day gap detection." },
  { key: "journal_signal", label: "Journal signal", desc: "Batched Gemini energy (−2..+2) & theme labels per month." },
  { key: "synthesis", label: "Synthesis", desc: "Draft grounded insights & cross-source conflicts." },
  { key: "verification", label: "Verification", desc: "Drop invalid IDs, check each claim–citation pair & score strength." },
] as const;

function stageOrder(stage: string): number {
  if (stage === "done") return STAGES.length;
  const idx = STAGES.findIndex((s) => s.key === stage);
  return idx >= 0 ? idx : 0;
}

export function UploadClient() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const sseRef = useRef<EventSource | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const [appStatus, setAppStatus] = useState<AppStatus | null>(null);
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const [run, setRun] = useState<PipelineRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const cleanupStreams = useCallback(() => {
    if (sseRef.current) {
      sseRef.current.close();
      sseRef.current = null;
    }
    if (pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  useEffect(() => {
    getStatus()
      .then(setAppStatus)
      .catch(() => {
        // backend may still be starting
      });
    return cleanupStreams;
  }, [cleanupStreams]);

  const watchRun = useCallback(
    (runId: string) => {
      cleanupStreams();

      const handleUpdate = (data: PipelineRun) => {
        setRun(data);
        if (data.status === "completed") {
          cleanupStreams();
          setBusy(false);
          getStatus().then(setAppStatus).catch(() => {});
          // Navigate shortly so user sees completion state
          setTimeout(() => {
            router.push("/dashboard");
          }, 900);
        } else if (data.status === "failed") {
          cleanupStreams();
          setBusy(false);
          setError(data.error || data.message || "Pipeline failed.");
        }
      };

      // Try SSE first for live progress
      try {
        const es = new EventSource(`${API_BASE}/api/runs/${encodeURIComponent(runId)}/stream`);
        sseRef.current = es;
        es.onmessage = (evt) => {
          try {
            handleUpdate(JSON.parse(evt.data) as PipelineRun);
          } catch {
            // ignore parse hiccup
          }
        };
        es.onerror = () => {
          es.close();
          sseRef.current = null;
          // Graceful polling fallback
          if (!pollRef.current) {
            pollRef.current = setInterval(async () => {
              try {
                const updated = await getRun(runId);
                handleUpdate(updated);
              } catch {
                // ignore transient network error
              }
            }, 900);
          }
        };
      } catch {
        pollRef.current = setInterval(async () => {
          try {
            const updated = await getRun(runId);
            handleUpdate(updated);
          } catch {
            // ignore transient network error
          }
        }, 900);
      }
    },
    [cleanupStreams, router]
  );

  const addFiles = (incoming: FileList | File[]) => {
    const valid: File[] = [];
    const rejected: string[] = [];
    Array.from(incoming).forEach((f) => {
      const lower = f.name.toLowerCase();
      if (ALLOWED_EXTS.some((ext) => lower.endsWith(ext))) {
        valid.push(f);
      } else {
        rejected.push(f.name);
      }
    });
    if (rejected.length > 0) {
      setError(`Skipped unsupported file(s): ${rejected.join(", ")}. Allowed: .ics, .csv, .md, .txt`);
    } else {
      setError(null);
    }
    setSelectedFiles((prev) => {
      const map = new Map(prev.map((f) => [f.name, f]));
      valid.forEach((f) => map.set(f.name, f));
      return Array.from(map.values());
    });
  };

  const handleLoadDemo = async () => {
    setError(null);
    setBusy(true);
    setRun(null);
    try {
      const res = await loadDemo();
      watchRun(res.run_id);
    } catch (err: unknown) {
      setBusy(false);
      setError(err instanceof Error ? err.message : "Failed to start demo year.");
    }
  };

  const handleUpload = async () => {
    if (selectedFiles.length === 0) return;
    setError(null);
    setBusy(true);
    setRun(null);
    try {
      const res = await uploadFiles(selectedFiles);
      watchRun(res.run_id);
    } catch (err: unknown) {
      setBusy(false);
      setError(err instanceof Error ? err.message : "Failed to upload files.");
    }
  };

  const currentIdx = run ? stageOrder(run.stage) : -1;

  return (
    <main className="mx-auto max-w-4xl px-5 py-12 sm:py-16">
      {/* Masthead */}
      <header className="mb-10 border-b border-rule pb-8">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <span className="font-mono text-[11px] font-semibold uppercase tracking-[0.18em] text-muted">
            Phase 1 · Evidence-Backed Reflection
          </span>
          {appStatus && (
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px] ${
                appStatus.gemini_configured
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : "border-amber-200 bg-amber-50 text-amber-900"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  appStatus.gemini_configured ? "bg-emerald-600" : "bg-amber-500"
                }`}
              />
              {appStatus.gemini_configured
                ? `Gemini ready (${appStatus.gemini_model})`
                : "GEMINI_API_KEY not set (metrics & gaps only)"}
            </span>
          )}
        </div>
        <h1 className="font-serif text-4xl font-semibold tracking-tight text-ink sm:text-5xl">
          Year-in-Review Analyst
        </h1>
        <p className="mt-3 max-w-2xl text-base leading-relaxed text-stone-600">
          Turn a year of calendars, journals, expenses, projects, and retros into an honest reflection.
          Every number is computed deterministically in Python, every gap is flagged as unrecorded,
          and every claim is checked against cited evidence.
        </p>

        {appStatus?.has_data && !busy && (
          <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rule bg-white px-4 py-3 text-sm">
            <div className="flex items-center gap-2 text-stone-700">
              <Database className="h-4 w-4 text-teal-700" />
              <span>
                Existing review loaded:{" "}
                <strong className="font-mono">{appStatus.evidence_count}</strong> evidence items,{" "}
                <strong className="font-mono">{appStatus.gap_count}</strong> gap(s),{" "}
                <strong className="font-mono">{appStatus.insight_count}</strong> insight(s).
              </span>
            </div>
            <Link
              href="/dashboard"
              className="inline-flex items-center gap-1 font-semibold text-ink underline-offset-4 hover:underline"
            >
              Open dashboard
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        )}
      </header>

      {/* Main launcher grid */}
      <div className="grid grid-cols-1 gap-6 md:grid-cols-5">
        {/* Upload dropzone */}
        <section className="md:col-span-3">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              if (e.dataTransfer.files) addFiles(e.dataTransfer.files);
            }}
            onClick={() => inputRef.current?.click()}
            className={[
              "cursor-pointer rounded-xl border-2 border-dashed p-8 text-center transition",
              dragging
                ? "border-ink bg-stone-100"
                : "border-stone-300 bg-white hover:border-stone-500",
            ].join(" ")}
          >
            <input
              ref={inputRef}
              type="file"
              multiple
              accept=".ics,.csv,.md,.txt"
              className="hidden"
              onChange={(e) => {
                if (e.target.files) addFiles(e.target.files);
                e.target.value = "";
              }}
            />
            <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-paper text-ink">
              <UploadCloud className="h-6 w-6" />
            </div>
            <h2 className="font-serif text-lg font-semibold text-ink">
              Upload your year records
            </h2>
            <p className="mt-1 text-sm text-muted">
              Drop multiple <span className="font-mono">.ics</span>,{" "}
              <span className="font-mono">.csv</span>,{" "}
              <span className="font-mono">.md</span>, or{" "}
              <span className="font-mono">.txt</span> files here, or click to browse.
            </p>
          </div>

          {selectedFiles.length > 0 && (
            <div className="mt-4 rounded-xl border border-rule bg-white p-4">
              <div className="mb-2 flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-muted">
                  Queued files ({selectedFiles.length})
                </span>
                <button
                  type="button"
                  onClick={() => setSelectedFiles([])}
                  className="text-xs text-muted hover:text-ink"
                >
                  Clear
                </button>
              </div>
              <ul className="space-y-1.5">
                {selectedFiles.map((f) => (
                  <li
                    key={f.name}
                    className="flex items-center justify-between rounded border border-rule bg-paper/60 px-3 py-1.5 text-xs"
                  >
                    <span className="flex items-center gap-2 truncate font-mono text-ink">
                      <FileText className="h-3.5 w-3.5 shrink-0 text-muted" />
                      {f.name}
                    </span>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setSelectedFiles((prev) => prev.filter((x) => x.name !== f.name));
                      }}
                      className="text-muted hover:text-red-700"
                      aria-label={`Remove ${f.name}`}
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
              <button
                type="button"
                disabled={busy}
                onClick={handleUpload}
                className="mt-4 flex w-full items-center justify-center gap-2 rounded-lg bg-ink px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-stone-800 disabled:opacity-50"
              >
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <UploadCloud className="h-4 w-4" />}
                Analyze uploaded files
              </button>
            </div>
          )}
        </section>

        {/* Demo year card */}
        <section className="flex flex-col justify-between rounded-xl border border-rule bg-white p-6 shadow-sm md:col-span-2">
          <div>
            <div className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-teal-200 bg-teal-50 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-teal-800">
              <Sparkles className="h-3 w-3" />
              Synthetic 2026 Dataset
            </div>
            <h2 className="font-serif text-xl font-semibold text-ink">
              Try the demo year
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-stone-600">
              Loads Maya Chen&apos;s fictional 2026 records from <span className="font-mono text-xs">/demo_data</span>:
            </p>
            <ul className="mt-3 space-y-1.5 text-xs text-stone-700">
              <li>• ~1,500 expanded calendar events (Mar &amp; Aug peaks)</li>
              <li>• Dated journal entries with a <strong>blank June</strong></li>
              <li>• Planted Mar &ldquo;calm month&rdquo; vs. packed calendar conflict</li>
              <li>• Oct spending spike, 19 project events &amp; 4 retros</li>
            </ul>
          </div>

          <button
            type="button"
            disabled={busy}
            onClick={handleLoadDemo}
            className="mt-6 flex w-full items-center justify-center gap-2 rounded-lg bg-teal-800 px-4 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-teal-900 disabled:opacity-50"
          >
            {busy ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Sparkles className="h-4 w-4" />
            )}
            Load demo year
          </button>
        </section>
      </div>

      {/* Error alert */}
      {error && (
        <div
          className="mt-6 flex items-start gap-3 rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900"
          role="alert"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
          <div>
            <p className="font-semibold">Pipeline interrupted</p>
            <p className="mt-0.5 text-xs">{error}</p>
          </div>
        </div>
      )}

      {/* Live progress tracker */}
      {run && (
        <section className="mt-8 rounded-xl border border-rule bg-white p-6 shadow-sm">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-serif text-lg font-semibold text-ink">
                Live analysis progress
              </h2>
              <p className="text-xs text-muted">{run.message}</p>
            </div>
            <span className="font-mono text-sm font-semibold text-ink">
              {run.progress}%
            </span>
          </div>

          <div className="mb-5 h-2 w-full overflow-hidden rounded-full bg-stone-200">
            <div
              className={`h-full rounded-full transition-all duration-300 ${
                run.status === "failed"
                  ? "bg-red-600"
                  : run.status === "completed"
                  ? "bg-emerald-700"
                  : "bg-ink"
              }`}
              style={{ width: `${Math.max(4, run.progress)}%` }}
            />
          </div>

          <ol className="space-y-2.5">
            {STAGES.map((st, idx) => {
              const skippedByNoKey =
                run.llm_mode === "unconfigured" &&
                (st.key === "journal_signal" || st.key === "synthesis" || st.key === "verification");
              const isDone = !skippedByNoKey && (idx < currentIdx || run.status === "completed");
              const isActive = !skippedByNoKey && idx === currentIdx && run.status === "running";
              return (
                <li
                  key={st.key}
                  className={[
                    "flex items-start gap-3 rounded-lg border px-3.5 py-2.5 transition",
                    isActive
                      ? "border-ink bg-paper"
                      : isDone
                      ? "border-emerald-200 bg-emerald-50/40"
                      : "border-rule bg-white opacity-65",
                  ].join(" ")}
                >
                  <div className="mt-0.5 shrink-0">
                    {isDone ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-700" />
                    ) : isActive ? (
                      <Loader2 className="h-4 w-4 animate-spin text-ink" />
                    ) : (
                      <span className="flex h-4 w-4 items-center justify-center rounded-full border border-stone-300 font-mono text-[10px] text-muted">
                        {idx + 1}
                      </span>
                    )}
                  </div>
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-ink">
                      {st.label}
                      {skippedByNoKey && (
                        <span className="ml-2 font-mono text-[10px] font-normal text-amber-800">
                          (skipped — GEMINI_API_KEY not set)
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-muted">{st.desc}</div>
                  </div>
                </li>
              );
            })}
          </ol>

          {run.status === "completed" && (
            <div className="mt-5 flex justify-end">
              <Link
                href="/dashboard"
                className="inline-flex items-center gap-1.5 rounded-lg bg-ink px-4 py-2 text-sm font-semibold text-white transition hover:bg-stone-800"
              >
                Go to dashboard
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          )}
        </section>
      )}
    </main>
  );
}
