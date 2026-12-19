"use client";

import React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  EyeOff,
  Globe,
  ShieldAlert,
  ShieldCheck,
  Users,
  XCircle,
} from "lucide-react";

export interface PrivacyReportProps {
  excludedCount: number;
  checkPassed: boolean;
  checkDetails?: Record<string, any>;
  audience: string;
  stale?: boolean;
}

interface CheckRowProps {
  label: string;
  description: string;
  passed: boolean;
  violationCount: number;
}

function CheckRow({ label, description, passed, violationCount }: CheckRowProps) {
  return (
    <div className="flex items-start justify-between gap-4 py-2.5">
      <div className="flex items-start gap-2.5 min-w-0">
        {passed ? (
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" aria-hidden="true" />
        ) : (
          <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-700" aria-hidden="true" />
        )}
        <div className="min-w-0">
          <p className="text-sm font-medium text-ink">{label}</p>
          <p className="text-xs text-muted">{description}</p>
        </div>
      </div>
      <span
        className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs font-medium ${
          passed
            ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
            : "bg-red-50 text-red-800 border border-red-200"
        }`}
      >
        {passed ? "Passed" : `${violationCount} flagged`}
      </span>
    </div>
  );
}

export function PrivacyReport({
  excludedCount,
  checkPassed,
  checkDetails,
  audience,
  stale = false,
}: PrivacyReportProps) {
  const details = checkDetails ?? {};
  const tierViolations: any[] = Array.isArray(details.tier_violations) ? details.tier_violations : [];
  const ngramViolations: any[] = Array.isArray(details.ngram_violations) ? details.ngram_violations : [];
  const piiViolations: any[] = Array.isArray(details.pii_violations) ? details.pii_violations : [];
  const offendingItems: any[] = Array.isArray(details.offending_items) ? details.offending_items : [];

  const tierPassed =
    typeof details.tier_check_passed === "boolean"
      ? details.tier_check_passed
      : tierViolations.length === 0;
  const ngramPassed =
    typeof details.ngram_check_passed === "boolean"
      ? details.ngram_check_passed
      : ngramViolations.length === 0;
  const piiPassed =
    typeof details.pii_check_passed === "boolean"
      ? details.pii_check_passed
      : piiViolations.length === 0;

  const isPublic = audience.toLowerCase() === "public";
  const audienceLabel = isPublic ? "Public" : "Team";
  const excludedEvidenceCount =
    typeof details.excluded_evidence_count === "number" ? details.excluded_evidence_count : null;
  const allowedInsightCount =
    typeof details.allowed_insight_count === "number" ? details.allowed_insight_count : null;
  const allowedEvidenceCount =
    typeof details.allowed_evidence_count === "number" ? details.allowed_evidence_count : null;

  return (
    <section
      aria-label="Privacy & Leakage Report"
      className={`rounded-xl border p-5 transition-colors print:shadow-none print:bg-white ${
        checkPassed
          ? "border-emerald-200/80 bg-[#f6faf7]"
          : "border-red-200 bg-[#fdf5f5]"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-rule/80">
        <div className="flex items-start gap-3">
          <div
            className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border ${
              checkPassed
                ? "border-emerald-200 bg-emerald-100/70 text-emerald-800"
                : "border-red-200 bg-red-100/80 text-red-800"
            }`}
          >
            {checkPassed ? (
              <ShieldCheck className="h-5 w-5" aria-hidden="true" />
            ) : (
              <ShieldAlert className="h-5 w-5" aria-hidden="true" />
            )}
          </div>
          <div>
            <h2 className="font-serif text-lg font-medium leading-tight text-ink">
              {checkPassed ? "Leakage check passed" : "Blocked"}
            </h2>
            <p className="mt-0.5 text-xs text-muted">
              {checkPassed
                ? `Filtered before generation and scanned for restricted text, amounts, and citations.`
                : `Publishing was halted because restricted content or disallowed citations were detected.`}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-rule bg-white px-3 py-1 text-xs font-medium text-ink">
            {isPublic ? (
              <Globe className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
            ) : (
              <Users className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
            )}
            Audience: {audienceLabel}
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-rule bg-white px-3 py-1 text-xs font-medium text-ink">
            <EyeOff className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
            {excludedCount} excluded
          </span>
        </div>
      </div>

      <div className="divide-y divide-rule/70 pt-1">
        <CheckRow
          label="Tier lineage check"
          description={
            isPublic
              ? "Every cited source behind this story is explicitly marked Public."
              : "Every cited source behind this story is marked Team or Public (never Private)."
          }
          passed={tierPassed}
          violationCount={tierViolations.length}
        />
        <CheckRow
          label="5-gram overlap scan"
          description="Checked for any exact 5-word sequence copied from excluded records."
          passed={ngramPassed}
          violationCount={ngramViolations.length}
        />
        <CheckRow
          label="Private amount/email/phone scan"
          description="Scanned for restricted dollar amounts, email addresses, and phone numbers."
          passed={piiPassed}
          violationCount={piiViolations.length}
        />
      </div>

      {(excludedEvidenceCount !== null ||
        allowedInsightCount !== null ||
        allowedEvidenceCount !== null) && (
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-rule/70 pt-3 text-xs text-muted">
          <span>
            {excludedCount} insight{excludedCount === 1 ? "" : "s"} excluded
            {excludedEvidenceCount !== null
              ? ` · ${excludedEvidenceCount} evidence item${excludedEvidenceCount === 1 ? "" : "s"} excluded`
              : ""}
          </span>
          {allowedInsightCount !== null && (
            <span>
              {allowedInsightCount} insight{allowedInsightCount === 1 ? "" : "s"} eligible
              {allowedEvidenceCount !== null
                ? ` · ${allowedEvidenceCount} evidence item${allowedEvidenceCount === 1 ? "" : "s"} eligible`
                : ""}
            </span>
          )}
        </div>
      )}

      {!checkPassed && offendingItems.length > 0 && (
        <div className="mt-3 rounded-lg border border-red-200 bg-white/90 p-3">
          <p className="text-xs font-semibold uppercase tracking-wide text-red-800 mb-2">
            Flagged items ({offendingItems.length})
          </p>
          <ul className="space-y-1.5 text-xs text-red-950">
            {offendingItems.slice(0, 6).map((item, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <span className="mt-0.5 font-mono text-[10px] uppercase tracking-wide rounded bg-red-100 px-1.5 py-0.5 text-red-800 shrink-0">
                  {String(item.check || "flag")}
                </span>
                <span className="break-words">
                  {item.reason || "Restricted content detected."}
                  {item.ngram ? (
                    <span className="ml-1 font-mono text-[11px] text-red-700">
                      &ldquo;{item.ngram}&rdquo;
                    </span>
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
          {offendingItems.length > 6 && (
            <p className="mt-2 text-[11px] text-muted">
              +{offendingItems.length - 6} more flagged item{offendingItems.length - 6 === 1 ? "" : "s"} not shown.
            </p>
          )}
        </div>
      )}

      {stale && (
        <div className="mt-3 flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" aria-hidden="true" />
          <span>
            Privacy tiers or overrides have changed since this report ran. Regenerate this story to refresh its privacy guarantee.
          </span>
        </div>
      )}
    </section>
  );
}
