"use client";

import {
  AlertOctagon,
  Compass,
  EyeOff,
  FileSearch,
  Globe,
  Lock,
  MessageSquareWarning,
  Scale,
  TrendingUp,
  Users,
} from "lucide-react";
import { formatMonthShort } from "@/lib/api";
import type { InsightItem } from "@/lib/types";
import { TierToggle } from "./TierToggle";

interface InsightCardProps {
  insight: InsightItem;
  onShowEvidence: (insightId: string) => void;
  onChallenge?: (insight: InsightItem) => void;
  onChangeTier?: (insightId: string, tier: "private" | "team" | "public") => Promise<void> | void;
}

const TYPE_META = {
  conflict: {
    label: "Conflict · Sources disagree",
    icon: Scale,
    badgeClass: "bg-rose-100 text-rose-800 border-rose-300",
    cardClass: "border-l-4 border-l-rose-600 border-rose-200 bg-[#fff8f8]",
  },
  blind_spot: {
    label: "Blind spot",
    icon: EyeOff,
    badgeClass: "bg-amber-100 text-amber-900 border-amber-300",
    cardClass: "border-rule bg-white",
  },
  turning_point: {
    label: "Turning point",
    icon: Compass,
    badgeClass: "bg-indigo-50 text-indigo-800 border-indigo-200",
    cardClass: "border-rule bg-white",
  },
  pattern: {
    label: "Pattern",
    icon: TrendingUp,
    badgeClass: "bg-teal-50 text-teal-800 border-teal-200",
    cardClass: "border-rule bg-white",
  },
} as const;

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

const TIER_BADGE_META = {
  private: { label: "Private", icon: Lock, className: "bg-rose-50 text-rose-800 border-rose-200" },
  team: { label: "Team", icon: Users, className: "bg-amber-50 text-amber-800 border-amber-200" },
  public: { label: "Public", icon: Globe, className: "bg-emerald-50 text-emerald-800 border-emerald-200" },
} as const;

export function InsightCard({ insight, onShowEvidence, onChallenge, onChangeTier }: InsightCardProps) {
  const tMeta = TYPE_META[insight.type] ?? TYPE_META.pattern;
  const sMeta = STRENGTH_META[insight.evidence_strength] ?? STRENGTH_META.Thin;
  const effTier = (insight.effective_tier || "team").toLowerCase() as keyof typeof TIER_BADGE_META;
  const tierMeta = TIER_BADGE_META[effTier] ?? TIER_BADGE_META.team;
  const TierIcon = tierMeta.icon;
  const TypeIcon = tMeta.icon;
  const isThin = insight.evidence_strength === "Thin";

  return (
    <article
      className={[
        "flex flex-col justify-between rounded-xl border p-5 shadow-sm transition hover:shadow-md",
        tMeta.cardClass,
        isThin ? "border-dashed" : "",
      ].join(" ")}
    >
      <div>
        {/* Top badges row */}
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${tMeta.badgeClass}`}
            >
              <TypeIcon className="h-3 w-3" />
              {tMeta.label}
            </span>
            {insight.months.map((m) => (
              <span
                key={m}
                className="rounded border border-rule bg-paper px-1.5 py-0.5 font-mono text-[10px] font-medium text-muted"
              >
                {formatMonthShort(m)}
              </span>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <span
              title={(insight.effective_tier_reasons ?? []).join(" · ") || `Effective tier: ${tierMeta.label}`}
              className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${tierMeta.className}`}
            >
              <TierIcon className="h-2.5 w-2.5" />
              {tierMeta.label}
            </span>
            <span
              title={insight.strength_reason}
              className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${sMeta.className}`}
            >
              {sMeta.label}
            </span>
          </div>
        </div>

        {/* Title & claim */}
        <h3 className="font-serif text-lg font-semibold leading-snug text-ink">
          {insight.title}
        </h3>
        <p className={`mt-2 text-sm leading-relaxed ${isThin ? "text-stone-600" : "text-stone-800"}`}>
          {insight.claim}
        </p>

        {/* Thin disclaimer */}
        {isThin && (
          <div className="mt-3 flex items-start gap-2 rounded-md border border-stone-300 bg-stone-100/90 px-3 py-2 text-xs text-stone-700">
            <AlertOctagon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-stone-600" />
            <span>
              <strong>Thin evidence — not established fact.</strong> {insight.strength_reason}
            </span>
          </div>
        )}

        {/* Traceable metric chips from DB metrics table */}
        {insight.resolved_metrics.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {insight.resolved_metrics.map((rm) => (
              <span
                key={rm.key}
                title={`Metrics table key: ${rm.key}`}
                className="inline-flex items-center gap-1 rounded border border-rule bg-paper px-2 py-0.5 font-mono text-[11px] text-ink"
              >
                <span className="text-muted">{formatMonthShort(rm.month)} {rm.label}:</span>
                <span className="font-semibold">
                  {rm.value !== null && rm.value !== undefined ? String(rm.value) : "—"}
                </span>
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Footer */}
      <div className="mt-4 flex flex-col gap-2.5 border-t border-rule/80 pt-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
            <span className="font-mono font-medium text-ink">
              {insight.supporting_count}
            </span>
            <span>supporting</span>
            {insight.distinct_source_types.length > 0 && (
              <span className="font-mono text-[11px]">
                ({insight.distinct_source_types.join(", ")})
              </span>
            )}
            {insight.dropped_evidence_ids.length > 0 && (
              <span className="rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[10px] text-stone-600">
                {insight.dropped_evidence_ids.length} dropped
              </span>
            )}
          </div>

          {onChangeTier && (
            <TierToggle
              compact
              value={effTier}
              title="Set this insight's own privacy tier (effective tier stays most restrictive)"
              onChange={(tier) => onChangeTier(insight.id, tier)}
            />
          )}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2">
          {onChallenge && (
            <button
              type="button"
              onClick={() => onChallenge(insight)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-paper px-3 py-1.5 text-xs font-semibold text-stone-700 transition hover:border-amber-400 hover:bg-amber-50 hover:text-amber-900"
            >
              <MessageSquareWarning className="h-3.5 w-3.5" />
              Challenge
            </button>
          )}
          <button
            type="button"
            onClick={() => onShowEvidence(insight.id)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-semibold text-ink transition hover:border-ink hover:bg-ink hover:text-white"
          >
            <FileSearch className="h-3.5 w-3.5" />
            Show evidence
          </button>
        </div>
      </div>
    </article>
  );
}
