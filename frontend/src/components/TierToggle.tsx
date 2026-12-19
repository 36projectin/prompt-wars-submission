"use client";

import { Globe, Lock, Users } from "lucide-react";

export type PrivacyTier = "private" | "team" | "public";

export interface TierToggleProps {
  value: string;
  onChange: (tier: "private" | "team" | "public") => Promise<void> | void;
  disabled?: boolean;
  compact?: boolean;
  title?: string;
}

const TIERS: Array<{
  id: PrivacyTier;
  label: string;
  icon: typeof Lock;
  activeClass: string;
  inactiveClass: string;
}> = [
  {
    id: "private",
    label: "Private",
    icon: Lock,
    activeClass: "bg-rose-600 text-white shadow-sm",
    inactiveClass: "text-rose-700/80 hover:bg-rose-50 hover:text-rose-800",
  },
  {
    id: "team",
    label: "Team",
    icon: Users,
    activeClass: "bg-amber-600 text-white shadow-sm",
    inactiveClass: "text-amber-800/80 hover:bg-amber-50 hover:text-amber-900",
  },
  {
    id: "public",
    label: "Public",
    icon: Globe,
    activeClass: "bg-emerald-600 text-white shadow-sm",
    inactiveClass: "text-emerald-700/80 hover:bg-emerald-50 hover:text-emerald-800",
  },
];

export function TierToggle({
  value,
  onChange,
  disabled = false,
  compact = false,
  title,
}: TierToggleProps) {
  const normalized = (value || "team").toLowerCase();

  return (
    <div
      role="group"
      aria-label={title || "Privacy tier"}
      title={title}
      className={[
        "inline-flex items-center rounded-full border border-rule bg-stone-100/90 p-0.5",
        disabled ? "cursor-not-allowed opacity-60" : "",
      ].join(" ")}
    >
      {TIERS.map((tier) => {
        const Icon = tier.icon;
        const active = normalized === tier.id;
        return (
          <button
            key={tier.id}
            type="button"
            disabled={disabled}
            aria-pressed={active}
            onClick={() => {
              if (!disabled && normalized !== tier.id) {
                void onChange(tier.id);
              }
            }}
            className={[
              "inline-flex items-center gap-1 rounded-full font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-ink/40",
              compact ? "px-1.5 py-0.5 text-[10px]" : "px-2.5 py-1 text-xs",
              active ? tier.activeClass : tier.inactiveClass,
              disabled ? "cursor-not-allowed" : "cursor-pointer",
            ].join(" ")}
          >
            <Icon className={compact ? "h-2.5 w-2.5" : "h-3.5 w-3.5"} />
            <span>{tier.label}</span>
          </button>
        );
      })}
    </div>
  );
}
