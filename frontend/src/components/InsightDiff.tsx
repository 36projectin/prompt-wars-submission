"use client";

import React, { useEffect, useState } from "react";
import { AlertCircle, ArrowRight, Loader2, Undo2, X } from "lucide-react";
import { API_BASE } from "@/lib/api";

export interface InsightDiffProps {
  changes: Array<{
    insight_id: string;
    version?: number;
    before: Record<string, any>;
    after: Record<string, any>;
  }>;
  overrideId?: string | null;
  overrideText?: string;
  open: boolean;
  onClose: () => void;
  onUndo?: (overrideId: string) => Promise<void> | void;
}

interface DiffFieldDef {
  key: string;
  label: string;
  multiline?: boolean;
  mono?: boolean;
}

const DIFF_FIELDS: DiffFieldDef[] = [
  { key: "title", label: "Title" },
  { key: "claim", label: "Claim", multiline: true },
  { key: "type", label: "Type", mono: true },
  { key: "evidence_strength", label: "Evidence Strength", mono: true },
  { key: "effective_tier", label: "Effective Privacy Tier", mono: true },
];

function formatValue(val: unknown): string {
  if (val === null || val === undefined || val === "") return "—";
  if (Array.isArray(val)) return val.join(", ");
  return String(val);
}

export default function InsightDiff({
  changes,
  overrideId,
  overrideText,
  open,
  onClose,
  onUndo,
}: InsightDiffProps) {
  const [undoing, setUndoing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setUndoing(false);
      setError(null);
    }
  }, [open, overrideId]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !undoing) onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, undoing, onClose]);

  if (!open) return null;

  async function handleUndo() {
    if (!overrideId) return;
    setUndoing(true);
    setError(null);
    try {
      if (onUndo) {
        await onUndo(overrideId);
      } else {
        const res = await fetch(
          `${API_BASE}/api/overrides/${encodeURIComponent(overrideId)}`,
          { method: "DELETE" }
        );
        if (!res.ok) {
          let detail = `Failed to undo override (${res.status})`;
          try {
            const body = await res.json();
            if (body?.detail) detail = String(body.detail);
          } catch {
            // ignore parse error
          }
          throw new Error(detail);
        }
        onClose();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not undo override.");
    } finally {
      setUndoing(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4 backdrop-blur-[1px]"
      onClick={(e) => {
        if (e.target === e.currentTarget && !undoing) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="insight-diff-title"
    >
      <div className="flex max-h-[88vh] w-full max-w-4xl flex-col rounded-xl border border-rule bg-paper shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-rule px-6 py-5">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-muted">
              Selective Recompute Diff
            </p>
            <h2
              id="insight-diff-title"
              className="mt-1 font-serif text-xl font-medium leading-snug text-ink"
            >
              {changes.length} dependent insight{changes.length === 1 ? "" : "s"} updated
            </h2>
            {overrideText && (
              <p className="mt-1.5 text-xs text-muted">
                Context applied:{" "}
                <span className="italic text-ink">&ldquo;{overrideText}&rdquo;</span>
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={undoing}
            className="rounded-md p-1.5 text-muted transition hover:bg-rule/50 hover:text-ink disabled:opacity-40"
            aria-label="Close diff modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Scrollable Diff Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {changes.length === 0 ? (
            <p className="py-8 text-center text-sm text-muted">
              No insight changes recorded for this override.
            </p>
          ) : (
            changes.map((change) => {
              const before = change.before || {};
              const after = change.after || {};
              const changedFields = DIFF_FIELDS.filter(
                (f) => formatValue(before[f.key]) !== formatValue(after[f.key])
              );
              return (
                <div
                  key={change.insight_id}
                  className="overflow-hidden rounded-xl border border-rule bg-white/80"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule bg-[#f4f1ea] px-4 py-2.5">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[11px] text-ink">
                        {change.insight_id}
                      </span>
                      {typeof change.version === "number" && (
                        <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-muted border border-rule">
                          prev v{change.version}
                        </span>
                      )}
                    </div>
                    <span className="font-mono text-[10px] uppercase tracking-wider text-muted">
                      {changedFields.length} field{changedFields.length === 1 ? "" : "s"} changed
                    </span>
                  </div>

                  {/* Column Labels */}
                  <div className="grid grid-cols-1 border-b border-rule/70 bg-paper/60 text-[10px] font-mono uppercase tracking-[0.12em] text-muted sm:grid-cols-2">
                    <div className="px-4 py-1.5 sm:border-r sm:border-rule/70">Before</div>
                    <div className="hidden px-4 py-1.5 sm:block">After</div>
                  </div>

                  <div className="divide-y divide-rule/60">
                    {DIFF_FIELDS.map((field) => {
                      const beforeVal = formatValue(before[field.key]);
                      const afterVal = formatValue(after[field.key]);
                      const isChanged = beforeVal !== afterVal;

                      return (
                        <div
                          key={field.key}
                          className="grid grid-cols-1 sm:grid-cols-2"
                        >
                          {/* Before Cell */}
                          <div
                            className={`px-4 py-3 sm:border-r sm:border-rule/70 ${
                              isChanged ? "bg-amber-50/60" : ""
                            }`}
                          >
                            <div className="mb-1 flex items-center justify-between gap-2">
                              <span className="font-mono text-[10px] uppercase tracking-wider text-muted">
                                {field.label}
                              </span>
                              {isChanged && (
                                <span className="rounded bg-amber-100 px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider text-amber-800">
                                  Previous
                                </span>
                              )}
                            </div>
                            <p
                              className={`text-sm leading-relaxed ${
                                field.mono ? "font-mono text-xs" : ""
                              } ${
                                isChanged
                                  ? "text-ink/75 line-through decoration-amber-700/40"
                                  : "text-ink/80"
                              }`}
                            >
                              {beforeVal}
                            </p>
                          </div>

                          {/* After Cell */}
                          <div
                            className={`border-t border-rule/40 px-4 py-3 sm:border-t-0 ${
                              isChanged ? "bg-emerald-50/60" : ""
                            }`}
                          >
                            <div className="mb-1 flex items-center justify-between gap-2">
                              <span className="inline-flex items-center gap-1 font-mono text-[10px] uppercase tracking-wider text-muted sm:hidden">
                                <ArrowRight className="h-3 w-3" />
                                {field.label} (After)
                              </span>
                              <span className="hidden font-mono text-[10px] uppercase tracking-wider text-muted sm:inline">
                                {field.label}
                              </span>
                              {isChanged && (
                                <span className="rounded bg-emerald-100 px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider text-emerald-800">
                                  Updated
                                </span>
                              )}
                            </div>
                            <p
                              className={`text-sm leading-relaxed ${
                                field.mono ? "font-mono text-xs" : ""
                              } ${isChanged ? "font-medium text-ink" : "text-ink/80"}`}
                            >
                              {afterVal}
                            </p>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rule px-6 py-4">
          <div className="min-h-[20px]">
            {error && (
              <div className="flex items-center gap-1.5 text-xs text-red-700">
                <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                <span>{error}</span>
              </div>
            )}
          </div>
          <div className="flex items-center gap-2.5">
            {overrideId && (
              <button
                type="button"
                onClick={handleUndo}
                disabled={undoing}
                className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-red-50/70 px-3.5 py-2 text-xs font-medium text-red-800 transition hover:bg-red-100 disabled:opacity-50"
              >
                {undoing ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Undo2 className="h-3.5 w-3.5" />
                )}
                Undo override
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              disabled={undoing}
              className="rounded-lg bg-ink px-4 py-2 text-xs font-medium text-paper transition hover:bg-ink/90 disabled:opacity-50"
            >
              Done
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
