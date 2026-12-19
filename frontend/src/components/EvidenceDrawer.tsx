"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, ChevronDown, ChevronRight, Loader2, ShieldAlert, X, XCircle } from "lucide-react";
import { API_BASE, getInsightDetail } from "@/lib/api";
import type { EvidenceItem, InsightDetail } from "@/lib/types";
import { TierToggle } from "./TierToggle";

interface EvidenceDrawerProps {
  insightId: string | null;
  onClose: () => void;
  onTierChanged?: () => void;
}

const SOURCE_STYLE: Record<string, string> = {
  calendar: "bg-teal-50 text-teal-800 border-teal-200",
  journal: "bg-indigo-50 text-indigo-800 border-indigo-200",
  expense: "bg-purple-50 text-purple-800 border-purple-200",
  project: "bg-emerald-50 text-emerald-800 border-emerald-200",
  retro: "bg-amber-50 text-amber-800 border-amber-200",
  note: "bg-stone-100 text-stone-700 border-stone-300",
};

export function EvidenceDrawer({ insightId, onClose, onTierChanged }: EvidenceDrawerProps) {
  const [detail, setDetail] = useState<InsightDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showAudit, setShowAudit] = useState(false);
  const [tierBusyId, setTierBusyId] = useState<string | null>(null);

  const patchEvidenceTier = async (evidenceId: string, tier: "private" | "team" | "public") => {
    setTierBusyId(evidenceId);
    try {
      const res = await fetch(`${API_BASE}/api/privacy/evidence/${encodeURIComponent(evidenceId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ privacy_tier: tier, dataset_id: "default" }),
      });
      if (!res.ok) {
        throw new Error(`Failed to update privacy tier (${res.status})`);
      }
      if (insightId) {
        const refreshed = await getInsightDetail(insightId);
        setDetail(refreshed);
      }
      onTierChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update tier.");
    } finally {
      setTierBusyId(null);
    }
  };

  const patchInsightTier = async (tier: "private" | "team" | "public") => {
    if (!insightId) return;
    setTierBusyId(`ins:${insightId}`);
    try {
      const res = await fetch(`${API_BASE}/api/privacy/insight/${encodeURIComponent(insightId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ privacy_tier: tier, dataset_id: "default" }),
      });
      if (!res.ok) {
        throw new Error(`Failed to update insight tier (${res.status})`);
      }
      const refreshed = await getInsightDetail(insightId);
      setDetail(refreshed);
      onTierChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update insight tier.");
    } finally {
      setTierBusyId(null);
    }
  };

  useEffect(() => {
    if (!insightId) {
      setDetail(null);
      setError(null);
      setShowAudit(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    getInsightDetail(insightId)
      .then((data) => {
        if (!cancelled) setDetail(data);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load evidence.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [insightId]);

  if (!insightId) return null;

  const checkById = new Map(
    (detail?.verification_checks ?? []).map((c) => [c.evidence_id, c])
  );
  const droppedChecks = (detail?.verification_checks ?? []).filter((c) => !c.kept);
  const droppedEvById = new Map<string, EvidenceItem>(
    (detail?.dropped_evidence ?? []).map((e) => [e.id, e])
  );

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        className="fixed inset-0 bg-ink/35 backdrop-blur-[1px]"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        className="relative z-10 flex h-full w-full max-w-xl flex-col border-l border-rule bg-paper shadow-2xl"
        role="dialog"
        aria-modal="true"
        aria-label="Evidence drawer"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-rule bg-white px-5 py-4">
          <div className="min-w-0">
            <div className="font-mono text-[10px] uppercase tracking-wider text-muted">
              Verified Citations
            </div>
            <h2 className="mt-0.5 font-serif text-lg font-semibold leading-snug text-ink">
              {detail?.title ?? "Loading evidence..."}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-muted transition hover:bg-stone-100 hover:text-ink"
            aria-label="Close evidence drawer"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto px-5 py-4">
          {loading && (
            <div className="flex items-center justify-center gap-2 py-12 text-sm text-muted">
              <Loader2 className="h-4 w-4 animate-spin" />
              Loading cited evidence...
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900">
              {error}
            </div>
          )}

          {detail && (
            <div className="space-y-5">
              {/* Claim summary */}
              <div className="rounded-lg border border-rule bg-white p-3.5">
                <p className="text-sm leading-relaxed text-ink">{detail.claim}</p>
                <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full border border-rule bg-paper px-2.5 py-0.5 font-semibold text-ink">
                      {detail.evidence_strength === "Thin" ? "Thin evidence" : detail.evidence_strength}
                    </span>
                    <span className="text-muted">{detail.strength_reason}</span>
                  </div>
                  <TierToggle
                    compact
                    value={detail.effective_tier || "team"}
                    disabled={tierBusyId === `ins:${detail.id}`}
                    title="Set insight privacy tier (effective tier stays most restrictive)"
                    onChange={patchInsightTier}
                  />
                </div>
                {detail.effective_tier_reasons && detail.effective_tier_reasons.length > 0 && (
                  <p className="mt-1.5 font-mono text-[10px] text-muted">
                    Effective tier ({detail.effective_tier}): {detail.effective_tier_reasons.join(" · ")}
                  </p>
                )}
              </div>

              {/* Supporting evidence list */}
              <div>
                <h3 className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-muted">
                  Supporting items ({detail.cited_evidence.length})
                </h3>
                {detail.cited_evidence.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-stone-300 bg-stone-50 p-4 text-sm text-stone-600">
                    No verified supporting citations remained after Stage 2 checking.
                  </div>
                ) : (
                  <div className="space-y-3">
                    {detail.cited_evidence.map((ev) => {
                      const check = checkById.get(ev.id);
                      const badgeStyle =
                        SOURCE_STYLE[ev.source_type] ?? SOURCE_STYLE.note;
                      return (
                        <div
                          key={ev.id}
                          className="rounded-lg border border-rule bg-white p-3.5 shadow-sm"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span
                                className={`rounded border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${badgeStyle}`}
                              >
                                {ev.source_type}
                              </span>
                              <span className="font-mono text-xs text-ink">
                                {ev.timestamp.slice(0, 16).replace("T", " ")}
                              </span>
                              {ev.energy !== null && ev.energy !== undefined && (
                                <span className="rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-stone-700">
                                  energy {ev.energy > 0 ? `+${ev.energy}` : ev.energy}
                                </span>
                              )}
                            </div>
                            <span className="inline-flex items-center gap-1 font-mono text-[10px] font-semibold text-emerald-700">
                              <CheckCircle2 className="h-3 w-3" />
                              supports
                            </span>
                          </div>

                          <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-stone-800">
                            {ev.text}
                          </p>

                          {ev.themes && ev.themes.length > 0 && (
                            <div className="mt-2 flex flex-wrap gap-1">
                              {ev.themes.map((t) => (
                                <span
                                  key={t}
                                  className="rounded-full bg-paper px-2 py-0.5 text-[10px] text-muted"
                                >
                                  #{t}
                                </span>
                              ))}
                            </div>
                          )}

                          <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-rule/70 pt-2 font-mono text-[10px] text-muted">
                            <span>
                              {ev.source_file} · {ev.locator}
                            </span>
                            <TierToggle
                              compact
                              value={ev.privacy_tier}
                              disabled={tierBusyId === ev.id}
                              onChange={(tier) => patchEvidenceTier(ev.id, tier)}
                            />
                          </div>

                          {check?.reason && (
                            <p className="mt-1.5 text-[11px] italic text-emerald-800/90">
                              Check: {check.reason}
                            </p>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Dropped citations verification audit */}
              {droppedChecks.length > 0 && (
                <div className="rounded-lg border border-stone-300 bg-stone-50">
                  <button
                    type="button"
                    onClick={() => setShowAudit((v) => !v)}
                    className="flex w-full items-center justify-between px-3.5 py-2.5 text-left text-xs font-semibold text-stone-700"
                  >
                    <span className="inline-flex items-center gap-1.5">
                      <ShieldAlert className="h-3.5 w-3.5 text-stone-500" />
                      Verification audit — {droppedChecks.length} dropped citation
                      {droppedChecks.length === 1 ? "" : "s"}
                    </span>
                    {showAudit ? (
                      <ChevronDown className="h-4 w-4" />
                    ) : (
                      <ChevronRight className="h-4 w-4" />
                    )}
                  </button>
                  {showAudit && (
                    <div className="space-y-2 border-t border-stone-200 px-3.5 py-3">
                      {droppedChecks.map((dc) => {
                        const ev = droppedEvById.get(dc.evidence_id);
                        return (
                          <div
                            key={`${dc.evidence_id}-${dc.verdict}`}
                            className="rounded border border-stone-200 bg-white px-3 py-2 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2 font-mono text-[10px]">
                              <span className="truncate text-stone-600">{dc.evidence_id}</span>
                              <span className="inline-flex shrink-0 items-center gap-1 font-semibold text-rose-700">
                                <XCircle className="h-3 w-3" />
                                {dc.verdict}
                              </span>
                            </div>
                            {ev && (
                              <p className="mt-1 line-clamp-2 text-[11px] text-stone-600">
                                [{ev.source_type}] {ev.text}
                              </p>
                            )}
                            {dc.reason && (
                              <p className="mt-1 text-[11px] text-stone-500">{dc.reason}</p>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
