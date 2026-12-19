"use client";

import { useEffect, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  ExternalLink,
  FileText,
  Loader2,
  MessageSquareText,
  Send,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { API_BASE } from "@/lib/api";
import type { EvidenceItem } from "@/lib/types";

export interface AskPanelProps {
  onOpenEvidenceId?: (evidenceId: string) => void;
  onOpenInsight?: (insightId: string) => void;
  onChallengeInsight?: (insightId: string, suggestedText?: string) => void;
  onOverrideCreated?: () => void;
  defaultQuestion?: string;
}

interface VerificationCheck {
  evidence_id: string;
  verdict: string;
  reason?: string;
  kept?: boolean;
}

interface AskResponseData {
  answer: string;
  cited_evidence_ids: string[];
  cited_metric_keys: string[];
  strength: "Strong" | "Mixed" | "Thin";
  caveats: string[];
  strength_reason: string;
  verification_checks: VerificationCheck[];
  related_insight_ids: string[];
}

interface ConversationTurn {
  id: string;
  question: string;
  response: AskResponseData;
  askedAt: string;
}

const STARTER_PROMPTS = [
  "Why did March feel calm when it was so busy?",
  "What drained my energy most this year?",
  "What happened in June?",
];

const STRENGTH_META = {
  Strong: {
    label: "Strong",
    className: "bg-emerald-50 text-emerald-800 border-emerald-200",
  },
  Mixed: {
    label: "Mixed",
    className: "bg-amber-50 text-amber-800 border-amber-200",
  },
  Thin: {
    label: "Thin evidence",
    className: "bg-stone-100 text-stone-700 border-stone-300",
  },
} as const;

function shortenEvidenceId(id: string): string {
  if (id.length <= 16) return id;
  return `${id.slice(0, 8)}…${id.slice(-5)}`;
}

function sourceTagFromId(id: string): string | null {
  const low = id.toLowerCase();
  for (const tag of ["journal", "calendar", "expense", "project", "retro", "note"]) {
    if (low.includes(tag)) return tag;
  }
  return null;
}

function formatMetricChip(key: string): { month: string; metric: string } {
  const idx = key.indexOf(".");
  if (idx === -1) return { month: "", metric: key };
  return { month: key.slice(0, idx), metric: key.slice(idx + 1).replace(/_/g, " ") };
}

export function AskPanel({
  onOpenEvidenceId,
  onOpenInsight,
  onChallengeInsight,
  onOverrideCreated,
  defaultQuestion = "",
}: AskPanelProps) {
  const [question, setQuestion] = useState(defaultQuestion);
  const [turns, setTurns] = useState<ConversationTurn[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Inline evidence popover state (used when onOpenEvidenceId is not provided)
  const [popoverTurnId, setPopoverTurnId] = useState<string | null>(null);
  const [popoverEvidenceId, setPopoverEvidenceId] = useState<string | null>(null);
  const [popoverEvidence, setPopoverEvidence] = useState<EvidenceItem | null>(null);
  const [popoverLoading, setPopoverLoading] = useState(false);
  const [popoverError, setPopoverError] = useState<string | null>(null);

  // Inline challenge state (used when onChallengeInsight is not provided or no related insight)
  const [challengeTurnId, setChallengeTurnId] = useState<string | null>(null);
  const [challengeTargetId, setChallengeTargetId] = useState("");
  const [challengeText, setChallengeText] = useState("");
  const [challengeTier, setChallengeTier] = useState<"private" | "team" | "public">("private");
  const [challengeSubmitting, setChallengeSubmitting] = useState(false);
  const [challengeFeedback, setChallengeFeedback] = useState<
    Record<string, { ok: boolean; message: string }>
  >({});

  useEffect(() => {
    if (defaultQuestion) {
      setQuestion(defaultQuestion);
    }
  }, [defaultQuestion]);

  async function submitQuestion(rawQuestion: string) {
    const trimmed = rawQuestion.trim();
    if (!trimmed || loading) return;

    setLoading(true);
    setError(null);
    setQuestion(trimmed);

    try {
      const res = await fetch(`${API_BASE}/api/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: trimmed, dataset_id: "default" }),
        cache: "no-store",
      });
      if (!res.ok) {
        let detail = `Ask request failed (${res.status})`;
        try {
          const body = await res.json();
          if (body?.detail) detail = String(body.detail);
        } catch {
          // ignore parse error
        }
        throw new Error(detail);
      }
      const data = (await res.json()) as AskResponseData;
      const newTurn: ConversationTurn = {
        id: `ask-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        question: trimmed,
        response: data,
        askedAt: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
      };
      setTurns((prev) => [newTurn, ...prev]);
      setQuestion("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not get an answer. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  function handleFormSubmit(e: FormEvent) {
    e.preventDefault();
    void submitQuestion(question);
  }

  async function handleCitationClick(turnId: string, evidenceId: string) {
    if (onOpenEvidenceId) {
      onOpenEvidenceId(evidenceId);
      return;
    }

    if (popoverTurnId === turnId && popoverEvidenceId === evidenceId) {
      setPopoverTurnId(null);
      setPopoverEvidenceId(null);
      setPopoverEvidence(null);
      setPopoverError(null);
      return;
    }

    setPopoverTurnId(turnId);
    setPopoverEvidenceId(evidenceId);
    setPopoverEvidence(null);
    setPopoverError(null);
    setPopoverLoading(true);

    try {
      const res = await fetch(`${API_BASE}/api/evidence/${encodeURIComponent(evidenceId)}`, {
        cache: "no-store",
      });
      if (!res.ok) {
        throw new Error(`Evidence ${evidenceId} could not be loaded (${res.status}).`);
      }
      const item = (await res.json()) as EvidenceItem;
      setPopoverEvidence(item);
    } catch (err) {
      setPopoverError(err instanceof Error ? err.message : "Failed to load evidence preview.");
    } finally {
      setPopoverLoading(false);
    }
  }

  function handleChallengeButton(turn: ConversationTurn) {
    const primaryInsightId = turn.response.related_insight_ids[0];
    if (primaryInsightId && onChallengeInsight) {
      onChallengeInsight(
        primaryInsightId,
        `Re: "${turn.question}" — I want to add context or correct this interpretation.`
      );
      return;
    }

    if (challengeTurnId === turn.id) {
      setChallengeTurnId(null);
      return;
    }

    setChallengeTurnId(turn.id);
    setChallengeTargetId(primaryInsightId || "");
    setChallengeText("");
    setChallengeTier("private");
  }

  async function handleChallengeSubmit(turn: ConversationTurn, e: FormEvent) {
    e.preventDefault();
    const targetId = challengeTargetId.trim();
    const userText = challengeText.trim();
    if (!targetId || !userText || challengeSubmitting) return;

    setChallengeSubmitting(true);
    setChallengeFeedback((prev) => {
      const copy = { ...prev };
      delete copy[turn.id];
      return copy;
    });

    try {
      const res = await fetch(`${API_BASE}/api/overrides`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target_insight_id: targetId,
          user_text: userText,
          privacy_tier: challengeTier,
          dataset_id: "default",
        }),
        cache: "no-store",
      });
      if (!res.ok) {
        let detail = `Failed to save override (${res.status})`;
        try {
          const body = await res.json();
          if (body?.detail) detail = String(body.detail);
        } catch {
          // ignore parse error
        }
        throw new Error(detail);
      }

      setChallengeFeedback((prev) => ({
        ...prev,
        [turn.id]: {
          ok: true,
          message: `Override saved for insight "${targetId}" (${challengeTier}).`,
        },
      }));
      setChallengeTurnId(null);
      setChallengeText("");
      onOverrideCreated?.();
    } catch (err) {
      setChallengeFeedback((prev) => ({
        ...prev,
        [turn.id]: {
          ok: false,
          message: err instanceof Error ? err.message : "Could not save challenge override.",
        },
      }));
    } finally {
      setChallengeSubmitting(false);
    }
  }

  return (
    <section className="rounded-2xl border border-rule bg-paper p-5 shadow-sm sm:p-6">
      {/* Header */}
      <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted">
            <MessageSquareText className="h-3.5 w-3.5" />
            Ask your year
          </div>
          <h2 className="mt-1 font-serif text-xl font-semibold text-ink sm:text-2xl">
            Grounded Q&amp;A with citations
          </h2>
          <p className="mt-0.5 text-xs text-muted sm:text-sm">
            Answers combine stored evidence, monthly metrics, unrecorded gaps, and your active overrides.
          </p>
        </div>
      </div>

      {/* Starter prompt chips */}
      <div className="mb-3 flex flex-wrap gap-2">
        {STARTER_PROMPTS.map((prompt) => (
          <button
            key={prompt}
            type="button"
            disabled={loading}
            onClick={() => void submitQuestion(prompt)}
            className="inline-flex items-center gap-1.5 rounded-full border border-rule bg-white px-3 py-1.5 text-left text-xs font-medium text-ink transition hover:border-ink hover:bg-stone-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Sparkles className="h-3 w-3 shrink-0 text-amber-600" />
            <span>{prompt}</span>
          </button>
        ))}
      </div>

      {/* Input form */}
      <form onSubmit={handleFormSubmit} className="flex flex-col gap-2 sm:flex-row">
        <label htmlFor="ask-year-input" className="sr-only">
          Ask a question about your year
        </label>
        <input
          id="ask-year-input"
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about a month, pattern, energy drain, or blind spot…"
          disabled={loading}
          className="flex-1 rounded-xl border border-rule bg-white px-4 py-2.5 text-sm text-ink placeholder:text-muted/70 focus:border-ink focus:outline-none focus:ring-2 focus:ring-ink/10 disabled:opacity-60"
        />
        <button
          type="submit"
          disabled={loading || !question.trim()}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-ink px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-stone-800 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {loading ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Checking evidence…
            </>
          ) : (
            <>
              <Send className="h-4 w-4" />
              Ask
            </>
          )}
        </button>
      </form>

      {/* Error state */}
      {error && (
        <div
          role="alert"
          className="mt-3 flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
          <div className="flex-1">
            <p className="font-semibold">Unable to answer right now</p>
            <p className="mt-0.5">{error}</p>
          </div>
          <button
            type="button"
            onClick={() => setError(null)}
            aria-label="Dismiss error"
            className="text-rose-500 hover:text-rose-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Loading skeleton card */}
      {loading && (
        <div className="mt-4 rounded-xl border border-rule bg-white p-4">
          <div className="flex items-center gap-2 text-xs font-medium text-muted">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            Retrieving BM25 evidence chunks, verifying citations, and computing strength…
          </div>
          <div className="mt-3 space-y-2">
            <div className="h-3 w-5/6 animate-pulse rounded bg-stone-200" />
            <div className="h-3 w-3/4 animate-pulse rounded bg-stone-200" />
            <div className="h-3 w-1/2 animate-pulse rounded bg-stone-100" />
          </div>
        </div>
      )}

      {/* Answers list */}
      {turns.length > 0 && (
        <div className="mt-5 space-y-4">
          {turns.map((turn) => {
            const { response } = turn;
            const sMeta = STRENGTH_META[response.strength] ?? STRENGTH_META.Thin;
            const isThin = response.strength === "Thin";
            const feedback = challengeFeedback[turn.id];
            const droppedCount = response.verification_checks.filter((c) => !c.kept).length;

            return (
              <article
                key={turn.id}
                className={[
                  "rounded-xl border bg-white p-4 shadow-sm sm:p-5",
                  isThin ? "border-dashed border-stone-300" : "border-rule",
                ].join(" ")}
              >
                {/* Question & strength header */}
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-rule/80 pb-3">
                  <div className="min-w-0 flex-1">
                    <p className="font-serif text-base font-semibold leading-snug text-ink">
                      {turn.question}
                    </p>
                    <p className="mt-0.5 font-mono text-[10px] text-muted">{turn.askedAt}</p>
                  </div>
                  <span
                    title={response.strength_reason}
                    className={`inline-flex shrink-0 items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${sMeta.className}`}
                  >
                    {sMeta.label}
                  </span>
                </div>

                {/* Answer prose */}
                <div className="mt-3 whitespace-pre-line text-sm leading-relaxed text-stone-800">
                  {response.answer}
                </div>

                {/* Deterministic strength explanation */}
                {response.strength_reason && (
                  <p className="mt-2 font-mono text-[11px] text-muted">
                    {response.strength_reason}
                    {droppedCount > 0 ? ` · ${droppedCount} dropped` : ""}
                  </p>
                )}

                {/* Amber caveat callouts */}
                {response.caveats.length > 0 && (
                  <div className="mt-3 space-y-1.5">
                    {response.caveats.map((caveat, idx) => (
                      <div
                        key={`${turn.id}-cav-${idx}`}
                        className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs leading-relaxed text-amber-950"
                      >
                        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" />
                        <span>{caveat}</span>
                      </div>
                    ))}
                  </div>
                )}

                {/* Metric chips */}
                {response.cited_metric_keys.length > 0 && (
                  <div className="mt-3 flex flex-wrap items-center gap-1.5">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-muted">
                      Metrics
                    </span>
                    {response.cited_metric_keys.map((key) => {
                      const { month, metric } = formatMetricChip(key);
                      return (
                        <span
                          key={key}
                          title={`Metric key: ${key}`}
                          className="inline-flex items-center gap-1 rounded border border-rule bg-paper px-2 py-0.5 font-mono text-[11px] text-ink"
                        >
                          <span className="text-muted">{month}</span>
                          <span className="font-semibold">{metric}</span>
                        </span>
                      );
                    })}
                  </div>
                )}

                {/* Clickable citation chips */}
                {response.cited_evidence_ids.length > 0 && (
                  <div className="mt-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[10px] font-semibold uppercase tracking-wider text-muted">
                        Citations
                      </span>
                      {response.cited_evidence_ids.map((eid) => {
                        const tag = sourceTagFromId(eid);
                        const isActive =
                          popoverTurnId === turn.id && popoverEvidenceId === eid;
                        return (
                          <button
                            key={eid}
                            type="button"
                            onClick={() => void handleCitationClick(turn.id, eid)}
                            title={`Inspect evidence ${eid}`}
                            className={[
                              "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[11px] transition",
                              isActive
                                ? "border-ink bg-ink text-white"
                                : "border-stone-300 bg-stone-50 text-ink hover:border-ink hover:bg-white",
                            ].join(" ")}
                          >
                            <FileText className="h-3 w-3 opacity-75" />
                            {tag && <span className="font-sans text-[10px] opacity-80">{tag} ·</span>}
                            <span>{shortenEvidenceId(eid)}</span>
                          </button>
                        );
                      })}
                    </div>

                    {/* Inline evidence preview popover when no callback prop is passed */}
                    {!onOpenEvidenceId &&
                      popoverTurnId === turn.id &&
                      popoverEvidenceId && (
                        <div className="mt-2 rounded-lg border border-stone-300 bg-paper p-3 text-xs shadow-inner">
                          <div className="mb-1.5 flex items-center justify-between gap-2">
                            <span className="font-mono text-[11px] font-semibold text-ink">
                              {popoverEvidenceId}
                            </span>
                            <button
                              type="button"
                              onClick={() => {
                                setPopoverTurnId(null);
                                setPopoverEvidenceId(null);
                                setPopoverEvidence(null);
                              }}
                              aria-label="Close evidence preview"
                              className="text-muted hover:text-ink"
                            >
                              <X className="h-3.5 w-3.5" />
                            </button>
                          </div>
                          {popoverLoading && (
                            <p className="flex items-center gap-1.5 text-muted">
                              <Loader2 className="h-3 w-3 animate-spin" />
                              Loading evidence…
                            </p>
                          )}
                          {popoverError && (
                            <p className="text-rose-700">{popoverError}</p>
                          )}
                          {popoverEvidence && (
                            <div className="space-y-1">
                              <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted">
                                <span className="rounded bg-white px-1.5 py-0.5 font-semibold uppercase text-ink border border-rule">
                                  {popoverEvidence.source_type}
                                </span>
                                <span className="font-mono">
                                  {popoverEvidence.timestamp.slice(0, 10)}
                                </span>
                                <span className="truncate font-mono">
                                  {popoverEvidence.locator}
                                </span>
                                {popoverEvidence.energy !== null && (
                                  <span className="rounded border border-rule bg-white px-1.5 py-0.5 font-mono text-ink">
                                    energy {popoverEvidence.energy > 0 ? `+${popoverEvidence.energy}` : popoverEvidence.energy}
                                  </span>
                                )}
                              </div>
                              <p className="leading-relaxed text-stone-800">
                                {popoverEvidence.text}
                              </p>
                            </div>
                          )}
                        </div>
                      )}
                  </div>
                )}

                {/* Related insights & Challenge action */}
                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-rule/80 pt-3">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {response.related_insight_ids.map((iid) =>
                      onOpenInsight ? (
                        <button
                          key={iid}
                          type="button"
                          onClick={() => onOpenInsight(iid)}
                          className="inline-flex items-center gap-1 rounded border border-rule bg-paper px-2 py-0.5 font-mono text-[11px] text-ink transition hover:border-ink"
                        >
                          <ExternalLink className="h-2.5 w-2.5" />
                          {iid}
                        </button>
                      ) : (
                        <span
                          key={iid}
                          className="rounded border border-rule bg-paper px-2 py-0.5 font-mono text-[11px] text-muted"
                        >
                          {iid}
                        </span>
                      )
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={() => handleChallengeButton(turn)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-semibold text-ink transition hover:border-ink hover:bg-ink hover:text-white"
                  >
                    <ShieldAlert className="h-3.5 w-3.5" />
                    Challenge this
                  </button>
                </div>

                {/* Inline override feedback */}
                {feedback && (
                  <div
                    className={[
                      "mt-3 rounded-lg border px-3 py-2 text-xs",
                      feedback.ok
                        ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                        : "border-rose-200 bg-rose-50 text-rose-800",
                    ].join(" ")}
                  >
                    {feedback.message}
                  </div>
                )}

                {/* Inline challenge form */}
                {challengeTurnId === turn.id && (
                  <form
                    onSubmit={(e) => void handleChallengeSubmit(turn, e)}
                    className="mt-3 space-y-2.5 rounded-xl border border-rule bg-paper p-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-ink">
                        Submit correction / context override
                      </span>
                      <button
                        type="button"
                        onClick={() => setChallengeTurnId(null)}
                        aria-label="Close challenge form"
                        className="text-muted hover:text-ink"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>

                    {response.related_insight_ids.length > 1 ? (
                      <select
                        value={challengeTargetId}
                        onChange={(e) => setChallengeTargetId(e.target.value)}
                        className="w-full rounded-lg border border-rule bg-white px-2.5 py-1.5 font-mono text-xs text-ink focus:border-ink focus:outline-none"
                      >
                        {response.related_insight_ids.map((iid) => (
                          <option key={iid} value={iid}>
                            {iid}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        type="text"
                        required
                        value={challengeTargetId}
                        onChange={(e) => setChallengeTargetId(e.target.value)}
                        placeholder="Target insight ID (e.g. ins-mar-conflict)"
                        className="w-full rounded-lg border border-rule bg-white px-2.5 py-1.5 font-mono text-xs text-ink placeholder:text-muted/70 focus:border-ink focus:outline-none"
                      />
                    )}

                    <textarea
                      required
                      rows={2}
                      value={challengeText}
                      onChange={(e) => setChallengeText(e.target.value)}
                      placeholder="Explain what context is missing or why this claim is wrong…"
                      className="w-full rounded-lg border border-rule bg-white px-2.5 py-1.5 text-xs text-ink placeholder:text-muted/70 focus:border-ink focus:outline-none"
                    />

                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label className="inline-flex items-center gap-1.5 text-xs text-muted">
                        <span>Privacy:</span>
                        <select
                          value={challengeTier}
                          onChange={(e) =>
                            setChallengeTier(e.target.value as "private" | "team" | "public")
                          }
                          className="rounded border border-rule bg-white px-2 py-1 text-xs text-ink"
                        >
                          <option value="private">private</option>
                          <option value="team">team</option>
                          <option value="public">public</option>
                        </select>
                      </label>

                      <button
                        type="submit"
                        disabled={
                          challengeSubmitting || !challengeTargetId.trim() || !challengeText.trim()
                        }
                        className="inline-flex items-center gap-1.5 rounded-lg bg-ink px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-stone-800 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {challengeSubmitting && <Loader2 className="h-3 w-3 animate-spin" />}
                        Save override
                      </button>
                    </div>
                  </form>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}

export default AskPanel;
