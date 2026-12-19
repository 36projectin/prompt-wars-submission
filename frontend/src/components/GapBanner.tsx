"use client";

import { AlertTriangle } from "lucide-react";
import type { GapItem } from "@/lib/types";

interface GapBannerProps {
  gaps: GapItem[];
  onSelectMonth?: (month: string) => void;
}

export function GapBanner({ gaps, onSelectMonth }: GapBannerProps) {
  if (gaps.length === 0) return null;

  return (
    <section className="space-y-3" aria-label="Unrecorded periods">
      {gaps.map((gap) => (
        <div
          key={gap.id}
          className="gap-hatch rounded-lg border border-red-300 bg-red-50/95 px-4 py-3.5 text-red-950 shadow-sm"
          role="alert"
        >
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-red-600 text-white">
                <AlertTriangle className="h-4 w-4" />
              </div>
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center rounded bg-red-700 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-white">
                    Unrecorded period
                  </span>
                  <span className="font-mono text-xs font-semibold text-red-900">
                    {gap.start} → {gap.end}
                  </span>
                  <span className="font-mono text-xs text-red-800">
                    ({gap.days} days · {gap.source_type})
                  </span>
                </div>
                <p className="mt-1 text-sm text-red-900">
                  {gap.note} No activity, mood, or events are invented inside this span. Any insight touching{" "}
                  <span className="font-mono font-medium">{gap.months.join(", ")}</span> is automatically labeled{" "}
                  <span className="font-semibold">Thin evidence</span>.
                </p>
              </div>
            </div>
            {gap.months.length > 0 && onSelectMonth && (
              <div className="flex shrink-0 flex-wrap gap-1.5 pl-10 sm:pl-0">
                {gap.months.map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => onSelectMonth(m)}
                    className="rounded border border-red-300 bg-white px-2.5 py-1 font-mono text-xs font-medium text-red-800 transition hover:bg-red-100"
                  >
                    Inspect {m}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      ))}
    </section>
  );
}
