"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Loader2 } from "lucide-react";
import { API_BASE, formatMonthShort } from "@/lib/api";

export interface CoverageMeterProps {
  onSelectMonth?: (month: string) => void;
  compact?: boolean;
}

interface CoverageMonth {
  month: string;
  sources_present: string[];
  missing_sources: string[];
  source_count: number;
  coverage_pct: number;
  has_gap: boolean;
  record_count: number;
}

interface CoverageResponse {
  dataset_id: string;
  visible_year_pct: number;
  all_source_types: string[];
  expected_monthly_types: string[];
  months: CoverageMonth[];
  summary: {
    total_months: number;
    gap_months: number;
    full_coverage_months: number;
    coverage_basis?: string;
  };
}

const SOURCE_STYLE: Record<string, { label: string; dot: string; text: string }> = {
  calendar: { label: "Calendar", dot: "bg-teal-600", text: "text-teal-800" },
  expense: { label: "Expenses", dot: "bg-amber-500", text: "text-amber-800" },
  journal: { label: "Journal", dot: "bg-rose-600", text: "text-rose-800" },
  project: { label: "Projects", dot: "bg-indigo-600", text: "text-indigo-800" },
  retro: { label: "Retro", dot: "bg-stone-500", text: "text-stone-700" },
  note: { label: "Notes", dot: "bg-sky-600", text: "text-sky-800" },
};

function getSourceMeta(sourceType: string) {
  return (
    SOURCE_STYLE[sourceType] ?? {
      label: sourceType.charAt(0).toUpperCase() + sourceType.slice(1),
      dot: "bg-stone-600",
      text: "text-stone-700",
    }
  );
}

export function CoverageMeter({ onSelectMonth, compact = false }: CoverageMeterProps) {
  const [data, setData] = useState<CoverageResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetch(`${API_BASE}/api/coverage`, { cache: "no-store" });
        if (!res.ok) {
          throw new Error(`Coverage request failed (${res.status})`);
        }
        const json = (await res.json()) as CoverageResponse;
        if (!cancelled) setData(json);
      } catch (err: unknown) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load coverage.");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) {
    return (
      <div
        className={`flex items-center gap-2 rounded-xl border border-rule bg-white text-xs text-muted ${
          compact ? "px-4 py-3" : "px-5 py-4"
        }`}
      >
        <Loader2 className="h-3.5 w-3.5 animate-spin" />
        Computing visible-year coverage...
      </div>
    );
  }

  if (error || !data) {
    return (
      <div
        className={`rounded-xl border border-rule bg-white text-xs text-muted ${
          compact ? "px-4 py-3" : "px-5 py-4"
        }`}
      >
        {error ?? "Coverage unavailable."}
      </div>
    );
  }

  if (data.months.length === 0) {
    return (
      <div
        className={`rounded-xl border border-dashed border-rule bg-white/80 text-xs text-muted ${
          compact ? "px-4 py-3" : "px-5 py-4"
        }`}
      >
        <span className="font-medium text-ink">Visible year: 0.0%</span> — load demo data or upload
        records to measure monthly source coverage.
      </div>
    );
  }

  const pct = Math.max(0, Math.min(100, data.visible_year_pct));
  const rowSources =
    data.expected_monthly_types.length > 0
      ? data.expected_monthly_types
      : data.all_source_types;
  const hasRetro = data.all_source_types.includes("retro");
  const legendSources = hasRetro && !rowSources.includes("retro")
    ? [...rowSources, "retro"]
    : rowSources;

  return (
    <section
      aria-label="Visible year coverage meter"
      className={`rounded-xl border border-rule bg-white shadow-sm ${
        compact ? "p-3.5 sm:p-4" : "p-5"
      }`}
    >
      {/* Header row */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.16em] text-muted">
              Visible year
            </span>
            {data.summary.gap_months > 0 ? (
              <span className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 text-[10px] font-semibold text-rose-800">
                <AlertTriangle className="h-2.5 w-2.5" />
                {data.summary.gap_months} gap {data.summary.gap_months === 1 ? "month" : "months"}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-800">
                <CheckCircle2 className="h-2.5 w-2.5" />
                No gaps
              </span>
            )}
          </div>
          <div className="mt-1 flex items-baseline gap-2.5">
            <span
              className={`font-serif font-semibold tracking-tight text-ink ${
                compact ? "text-xl" : "text-2xl"
              }`}
            >
              {pct.toFixed(1)}%
            </span>
            <span className="text-xs text-muted">
              {data.summary.full_coverage_months}/{data.summary.total_months} months have all{" "}
              {rowSources.length} regular sources
            </span>
          </div>
        </div>

        {/* Progress bar */}
        <div className={`w-full sm:w-48 ${compact ? "max-w-[200px]" : "max-w-[240px]"}`}>
          <div className="h-2 w-full overflow-hidden rounded-full bg-stone-200/80">
            <div
              className={`h-full rounded-full transition-all duration-500 ${
                pct >= 95 ? "bg-emerald-600" : pct >= 75 ? "bg-teal-600" : "bg-amber-600"
              }`}
              style={{ width: `${pct}%` }}
            />
          </div>
          <div className="mt-1 flex justify-between font-mono text-[10px] text-muted">
            <span>0%</span>
            <span>{data.visible_year_pct.toFixed(1)}% covered</span>
            <span>100%</span>
          </div>
        </div>
      </div>

      {/* Mini Jan-Dec stacked source dot grid */}
      <div className={`${compact ? "mt-3" : "mt-4"} overflow-x-auto`}>
        <div
          className="grid min-w-[460px] gap-1.5"
          style={{
            gridTemplateColumns: `repeat(${data.months.length}, minmax(0, 1fr))`,
          }}
        >
          {data.months.map((m) => {
            const presentSet = new Set(m.sources_present);
            const hasMissing = m.missing_sources.length > 0;
            const clickable = typeof onSelectMonth === "function";
            const tooltip = [
              `${formatMonthShort(m.month)} (${m.month}): ${m.coverage_pct.toFixed(0)}%`,
              `Present: ${m.sources_present.join(", ") || "none"}`,
              m.missing_sources.length > 0 ? `Missing: ${m.missing_sources.join(", ")}` : "",
              m.has_gap ? "Flagged unrecorded gap" : "",
              `${m.record_count} records`,
            ]
              .filter(Boolean)
              .join(" · ");

            return (
              <button
                key={m.month}
                type="button"
                title={tooltip}
                disabled={!clickable}
                onClick={() => onSelectMonth?.(m.month)}
                className={[
                  "flex flex-col items-center rounded-lg border px-1 transition",
                  compact ? "py-1.5" : "py-2",
                  m.has_gap
                    ? "gap-hatch border-rose-400 bg-rose-50/70"
                    : hasMissing
                      ? "border-amber-300 border-dashed bg-amber-50/50"
                      : "border-rule bg-paper/70",
                  clickable ? "cursor-pointer hover:border-ink/50 hover:shadow-sm" : "cursor-default",
                ].join(" ")}
              >
                <span
                  className={`font-mono text-[10px] font-medium ${
                    m.has_gap ? "font-semibold text-rose-800" : "text-muted"
                  }`}
                >
                  {formatMonthShort(m.month)}
                </span>

                <div className="mt-1.5 flex flex-col gap-1">
                  {rowSources.map((src) => {
                    const isPresent = presentSet.has(src);
                    const meta = getSourceMeta(src);
                    return (
                      <span
                        key={src}
                        className={[
                          "block rounded-full transition",
                          compact ? "h-2 w-2" : "h-2.5 w-2.5",
                          isPresent
                            ? meta.dot
                            : "border border-dashed border-rose-400 bg-white/80",
                        ].join(" ")}
                      />
                    );
                  })}
                  {hasRetro && !rowSources.includes("retro") && (
                    <span
                      className={[
                        "mt-0.5 block rounded-sm",
                        compact ? "h-1 w-2" : "h-1.5 w-2.5",
                        presentSet.has("retro") ? "bg-stone-500" : "bg-transparent",
                      ].join(" ")}
                    />
                  )}
                </div>

                <span
                  className={`mt-1.5 font-mono text-[9px] ${
                    m.has_gap ? "font-semibold text-rose-700" : "text-muted"
                  }`}
                >
                  {m.coverage_pct.toFixed(0)}%
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Source legend */}
      <div
        className={`flex flex-wrap items-center justify-between gap-2 border-t border-rule/80 ${
          compact ? "mt-2.5 pt-2" : "mt-3.5 pt-3"
        }`}
      >
        <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1">
          {legendSources.map((src) => {
            const meta = getSourceMeta(src);
            const isQuarterly = src === "retro";
            return (
              <span
                key={src}
                className="inline-flex items-center gap-1.5 text-[11px] text-muted"
              >
                <span
                  className={`inline-block ${
                    isQuarterly ? "h-1.5 w-2.5 rounded-sm" : "h-2 w-2 rounded-full"
                  } ${meta.dot}`}
                />
                <span>
                  {meta.label}
                  {isQuarterly ? " (qtr)" : ""}
                </span>
              </span>
            );
          })}
          <span className="inline-flex items-center gap-1.5 text-[11px] text-rose-700">
            <span className="inline-block h-2 w-2 rounded-full border border-dashed border-rose-400 bg-white" />
            Missing
          </span>
        </div>
        {!compact && data.summary.coverage_basis && (
          <p className="text-[11px] text-muted">{data.summary.coverage_basis}</p>
        )}
      </div>
    </section>
  );
}
