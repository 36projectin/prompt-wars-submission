export interface PipelineRun {
  id: string;
  dataset_id: string;
  status: "running" | "completed" | "failed";
  stage: "ingest" | "metrics" | "journal_signal" | "synthesis" | "verification" | "done";
  progress: number;
  message: string;
  error: string | null;
  llm_mode: "gemini" | "unconfigured";
  summary: {
    evidence_count?: number;
    counts_by_type?: Record<string, number>;
    months_covered?: number;
    gap_count?: number;
    insight_count?: number;
  };
  updated_at: string;
}

export interface AppStatus {
  dataset_id: string;
  has_data: boolean;
  evidence_count: number;
  gap_count: number;
  insight_count: number;
  gemini_configured: boolean;
  gemini_model: string;
  latest_run: PipelineRun | null;
}

export interface EvidenceItem {
  id: string;
  source_file: string;
  source_type: "calendar" | "journal" | "expense" | "project" | "retro" | "note" | string;
  timestamp: string;
  locator: string;
  text: string;
  structured: Record<string, unknown>;
  privacy_tier: string;
  energy: number | null;
  themes: string[] | null;
}

export interface MonthlyMetric {
  month: string;
  meeting_count: number;
  meeting_hours: number;
  late_evening_hours: number;
  weekend_work_hours: number;
  longest_focus_block_hours: number;
  spend_total: number;
  spend_variance_vs_mean: number;
  spend_pct_vs_mean: number;
  journal_entry_count: number;
  journal_avg_energy: number | null;
  project_starts: number;
  project_finishes: number;
  metrics: Record<string, number | null>;
}

export interface GapItem {
  id: string;
  start: string;
  end: string;
  days: number;
  source_type: string;
  months: string[];
  touched_months: string[];
  note: string;
}

export interface MetricsResponse {
  dataset_id: string;
  months: MonthlyMetric[];
  summary: {
    total_meetings: number;
    total_meeting_hours: number;
    total_late_evening_hours: number;
    total_weekend_work_hours: number;
    total_spend: number;
    yearly_mean_spend: number;
    total_journal_entries: number;
    avg_monthly_energy: number | null;
    total_project_starts: number;
    total_project_finishes: number;
    months_covered: number;
  };
  metric_lookup: Record<string, number | null>;
  gaps: GapItem[];
}

export interface ResolvedMetric {
  key: string;
  label: string;
  value: number | string | null;
  month: string;
}

export interface VerificationCheck {
  evidence_id: string;
  verdict: "supports" | "partial" | "no" | "missing" | string;
  reason: string;
  kept: boolean;
}

export interface InsightItem {
  id: string;
  type: "pattern" | "turning_point" | "blind_spot" | "conflict";
  title: string;
  claim: string;
  months: string[];
  cited_evidence_ids: string[];
  dropped_evidence_ids: string[];
  cited_metric_keys: string[];
  resolved_metrics: ResolvedMetric[];
  verification_checks: VerificationCheck[];
  evidence_strength: "Strong" | "Mixed" | "Thin";
  strength_reason: string;
  overlaps_gap: boolean;
  overlapping_gap_ids: string[];
  distinct_source_types: string[];
  supporting_count: number;
  privacy_tier?: string | null;
  effective_tier?: "private" | "team" | "public" | string;
  effective_tier_reasons?: string[];
}

export interface InsightDetail extends InsightItem {
  cited_evidence: EvidenceItem[];
  dropped_evidence: EvidenceItem[];
}
