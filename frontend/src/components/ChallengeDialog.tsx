"use client";

import React, { useEffect, useState } from "react";
import { Loader2, Lock, Shield, Users, Globe, X, AlertCircle } from "lucide-react";
import { API_BASE } from "@/lib/api";

export interface ChallengeDialogProps {
  insight: { id: string; title: string; claim: string; months?: string[] } | null;
  defaultText?: string;
  open: boolean;
  onClose: () => void;
  onApplied: (result: {
    override: { id: string; user_text: string; privacy_tier: string; target_insight_id: string };
    changed: Array<{
      insight_id: string;
      version?: number;
      before: Record<string, any>;
      after: Record<string, any>;
    }>;
    unchanged_count?: number;
  }) => void;
}

type TierOption = "private" | "team" | "public";

const QUICK_FILL_CHIPS = [
  "This was a planned release push, not burnout",
  "This spike included one-off relocation expenses, not routine spend",
  "That quiet month was intentional PTO and recovery time",
];

const TIER_OPTIONS: Array<{
  value: TierOption;
  label: string;
  desc: string;
  Icon: typeof Lock;
}> = [
  {
    value: "private",
    label: "Private",
    desc: "Only for you; hides from team/public stories",
    Icon: Lock,
  },
  {
    value: "team",
    label: "Team",
    desc: "Visible in team stories; excluded from public",
    Icon: Users,
  },
  {
    value: "public",
    label: "Public",
    desc: "Eligible for public shareable stories",
    Icon: Globe,
  },
];

export default function ChallengeDialog({
  insight,
  defaultText = "",
  open,
  onClose,
  onApplied,
}: ChallengeDialogProps) {
  const [userText, setUserText] = useState(defaultText);
  const [privacyTier, setPrivacyTier] = useState<TierOption>("private");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setUserText(defaultText);
      setPrivacyTier("private");
      setError(null);
      setSubmitting(false);
    }
  }, [open, insight?.id, defaultText]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submitting) onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, submitting, onClose]);

  if (!open || !insight) return null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!insight) return;
    const trimmed = userText.trim();
    if (!trimmed) {
      setError("Please add context explaining how this insight should be reframed.");
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/overrides`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target_insight_id: insight.id,
          user_text: trimmed,
          privacy_tier: privacyTier,
          dataset_id: "default",
        }),
      });
      if (!res.ok) {
        let detail = `Failed to apply override (${res.status})`;
        try {
          const body = await res.json();
          if (body?.detail) detail = String(body.detail);
        } catch {
          // ignore parse error
        }
        throw new Error(detail);
      }
      const data = await res.json();
      onApplied(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not apply override.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4 backdrop-blur-[1px]"
      onClick={(e) => {
        if (e.target === e.currentTarget && !submitting) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="challenge-dialog-title"
    >
      <div className="w-full max-w-xl rounded-xl border border-rule bg-paper shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-rule px-6 py-5">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-muted">
              Challenge Interpretation
            </p>
            <h2
              id="challenge-dialog-title"
              className="mt-1 font-serif text-xl font-medium leading-snug text-ink"
            >
              Add authoritative context
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="rounded-md p-1.5 text-muted transition hover:bg-rule/50 hover:text-ink disabled:opacity-40"
            aria-label="Close dialog"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-5 px-6 py-5">
          {/* Target Insight Preview */}
          <div className="rounded-lg border border-rule bg-white/70 px-4 py-3">
            <div className="flex items-center justify-between gap-2">
              <span className="font-serif text-sm font-medium text-ink">
                {insight.title}
              </span>
              {insight.months && insight.months.length > 0 && (
                <span className="shrink-0 font-mono text-[10px] uppercase tracking-wider text-muted">
                  {insight.months.join(", ")}
                </span>
              )}
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-muted">
              {insight.claim}
            </p>
          </div>

          {/* Immutability Guarantee */}
          <div className="flex items-start gap-2.5 rounded-lg border border-rule bg-[#f4f1ea] px-3.5 py-2.5 text-xs text-muted">
            <Shield className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink" />
            <p className="leading-relaxed">
              <span className="font-medium text-ink">Raw evidence is never modified.</span>{" "}
              Your note is stored as an auditable override. A snapshot is saved first, and
              only this insight plus siblings sharing its cited evidence or month are
              recomputed.
            </p>
          </div>

          {/* Context Input */}
          <div>
            <label
              htmlFor="override-user-text"
              className="block font-mono text-[11px] uppercase tracking-[0.12em] text-muted"
            >
              Your context
            </label>
            <textarea
              id="override-user-text"
              value={userText}
              onChange={(e) => setUserText(e.target.value)}
              rows={3}
              disabled={submitting}
              placeholder="Explain the intent, circumstance, or correction the analyst missed..."
              className="mt-2 w-full rounded-lg border border-rule bg-white px-3.5 py-2.5 text-sm leading-relaxed text-ink placeholder:text-muted/60 focus:border-ink focus:outline-none focus:ring-1 focus:ring-ink disabled:opacity-60"
            />
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {QUICK_FILL_CHIPS.map((chip) => (
                <button
                  key={chip}
                  type="button"
                  disabled={submitting}
                  onClick={() => setUserText(chip)}
                  className="rounded-full border border-rule bg-white/80 px-2.5 py-1 text-[11px] text-muted transition hover:border-ink/40 hover:text-ink disabled:opacity-50"
                >
                  {chip}
                </button>
              ))}
            </div>
          </div>

          {/* Privacy Tier Selector */}
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.12em] text-muted">
              Override privacy tier
            </p>
            <div className="mt-2 grid grid-cols-3 gap-2">
              {TIER_OPTIONS.map(({ value, label, desc, Icon }) => {
                const selected = privacyTier === value;
                return (
                  <button
                    key={value}
                    type="button"
                    disabled={submitting}
                    onClick={() => setPrivacyTier(value)}
                    className={`rounded-lg border px-3 py-2.5 text-left transition ${
                      selected
                        ? "border-ink bg-ink text-paper"
                        : "border-rule bg-white/70 text-ink hover:border-ink/40"
                    } disabled:opacity-50`}
                  >
                    <div className="flex items-center gap-1.5 text-xs font-medium">
                      <Icon className="h-3.5 w-3.5" />
                      <span>{label}</span>
                    </div>
                    <p
                      className={`mt-1 text-[10px] leading-snug ${
                        selected ? "text-paper/75" : "text-muted"
                      }`}
                    >
                      {desc}
                    </p>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Error Banner */}
          {error && (
            <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-800">
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* Footer Actions */}
          <div className="flex items-center justify-end gap-2.5 border-t border-rule pt-4">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="rounded-lg border border-rule bg-transparent px-4 py-2 text-xs font-medium text-muted transition hover:border-ink/40 hover:text-ink disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || !userText.trim()}
              className="inline-flex items-center gap-2 rounded-lg bg-ink px-4 py-2 text-xs font-medium text-paper transition hover:bg-ink/90 disabled:opacity-50"
            >
              {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {submitting ? "Recomputing dependent insights…" : "Apply & recompute"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
