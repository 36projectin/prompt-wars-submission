import type {
  AppStatus,
  EvidenceItem,
  InsightDetail,
  InsightItem,
  MetricsResponse,
  PipelineRun,
} from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") || "http://localhost:8000";

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export function getStatus(): Promise<AppStatus> {
  return fetchJson<AppStatus>("/api/status");
}

export function loadDemo(): Promise<{ run_id: string; dataset_id: string; llm_mode: string }> {
  return fetchJson("/api/load-demo", { method: "POST" });
}

export function uploadFiles(files: File[]): Promise<{ run_id: string; dataset_id: string; llm_mode: string }> {
  const form = new FormData();
  for (const file of files) {
    form.append("files", file);
  }
  return fetchJson("/api/upload", {
    method: "POST",
    body: form,
  });
}

export function getRun(runId: string): Promise<PipelineRun> {
  return fetchJson<PipelineRun>(`/api/runs/${encodeURIComponent(runId)}`);
}

export function getMetrics(): Promise<MetricsResponse> {
  return fetchJson<MetricsResponse>("/api/metrics");
}

export function getInsights(filters?: {
  type?: string;
  strength?: string;
  month?: string;
}): Promise<InsightItem[]> {
  const params = new URLSearchParams();
  if (filters?.type && filters.type !== "all") params.set("type", filters.type);
  if (filters?.strength && filters.strength !== "all") params.set("strength", filters.strength);
  if (filters?.month) params.set("month", filters.month);
  const qs = params.toString();
  return fetchJson<InsightItem[]>(`/api/insights${qs ? `?${qs}` : ""}`);
}

export function getInsightDetail(insightId: string): Promise<InsightDetail> {
  return fetchJson<InsightDetail>(`/api/insights/${encodeURIComponent(insightId)}`);
}

export function getEvidence(evidenceId: string): Promise<EvidenceItem> {
  return fetchJson<EvidenceItem>(`/api/evidence/${encodeURIComponent(evidenceId)}`);
}

export function formatMonthShort(monthKey: string): string {
  const parts = monthKey.split("-");
  if (parts.length !== 2) return monthKey;
  const idx = Number(parts[1]) - 1;
  const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return names[idx] ?? monthKey;
}

export function formatMonthLong(monthKey: string): string {
  const parts = monthKey.split("-");
  if (parts.length !== 2) return monthKey;
  const idx = Number(parts[1]) - 1;
  const names = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
  ];
  return `${names[idx] ?? monthKey} ${parts[0]}`;
}
