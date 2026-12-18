// Server-side client for the FastAPI service. Browser code goes through the /api rewrite instead.
import { cookies } from "next/headers";

export const API_BASE = process.env.AUTOINFRA_API_URL ?? "http://127.0.0.1:8000";
export const DEMO_COOKIE = "autoinfra_demo";
/** httpOnly session cookie set by FastAPI's /auth/login (through the /api rewrite). */
export const SESSION_COOKIE = "autoinfra_session";


export type Source = "postgresql" | "demo_csv";

export type BearingStatus = {
  bearing_id: string;
  assessed_at: string;
  risk_score: number;
  risk_level: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  iso_zone: string;
  velocity_mms: number | null;
  reconstruction_error: number;
  threshold: number;
  above_threshold: number;
  windows: number;
  episodes: number;
  episode_start: string | null;
  clipping_events: number;
  signal_lost_tail: number;
  last_timestamp: string;
};

export type Fleet = {
  source: Source;
  bearings: BearingStatus[];
  kpis: { bearings: number; high_or_critical: number; snapshots: number; above_threshold: number; clipping_events: number; fault_episodes: number };
  latest_alarms: { timestamp: string; bearing_id: string; reconstruction_error: number; threshold: number; ratio: number | null; rms: number | null; clipping: boolean; signal_lost: boolean }[];
};

export type SeriesPoint = {
  timestamp: string; error: number; anomaly: boolean; clipping: boolean; signal_lost: boolean;
  split: string | null; rms: number | null; peak_to_peak: number | null; kurtosis: number | null;
};
export type Series = { source: Source; bearing_id: string; threshold: number; test_split_start: string | null; points: SeriesPoint[] };

export type LeadTime = {
  bearing_id: string; approach: string; first_persistent_alarm: string; end_of_run: string; first_clipping: string;
  lead_time_to_end_h: number; lead_time_to_first_clipping_h: number; persistence_windows: number;
  threshold: number; threshold_rule: string; persistent_alarm_rule: string; source_file: string; method_doc: string;
};

export type Snapshot = {
  source: Source; bearing_id: string; timestamp: string; reconstruction_error: number; threshold: number; ratio: number;
  anomaly: boolean; clipping: boolean; signal_lost: boolean;
  feature_errors: { kurtosis: number; rms: number; peak_to_peak: number };
  reading: { rms_g: number; kurtosis_excess: number; kurtosis_pearson: number; peak_to_peak_g: number; min_v: number; max_v: number; split: string };
};

export type RiskFactor = { name: string; raw_value: unknown; normalized: number; weight: number; contribution: number; explanation: string };
export type Risk = { component_id: string; timestamp: string; score: number; level: string; factors: RiskFactor[] };

export type Evidence = { query: string; embedding_engine?: string; latency_ms?: number; results: { document_title: string; document_code: string; section_title: string; page_number: number; similarity_score: number; content: string }[] };

export type Machine = {
  source: Source;
  factory: { name: string; location: string };
  machine: { id: string; name: string; speed_rpm: number; radial_load_lbs: number; status: string; commission_date: string };
  components: { id: string; name: string; type: string; sensor_id: string; channel: number; status: string }[];
  sensor_spec: { type: string; sampling_rate_hz: number; samples_per_snapshot: number; voltage_range: string; sensitivity_mv_per_g: number };
};

export type Report = {
  incident_summary: string;
  diagnosis: { fault_hypothesis: string; confidence: number };
  maintenance_directives: { action: string; instruction: string; citation: string }[];
  root_cause_analysis: {
    timeline: { timestamp: string; event: string; reference: string }[];
    probable_root_cause: { statement: string; citation: string }[];
  };
};

export type ApiError = { kind: "api_down" | "db_down" | "schema_old" | "not_found" | "unauthorized" | "forbidden" | "error"; message: string };
export type Result<T> = { ok: true; data: T } | { ok: false; error: ApiError };

export type QAAnswer = {
  question: string;
  answer: string;
  mode: "llm" | "extractive" | "insufficient";
  citations: { document_code: string; page_number: number; section_title: string; chunk_id: string; similarity_score: number }[];
  model: string | null;
  rejected_reason: string | null;
  retrieval_ms: number;
  generation_ms: number;
};

export async function demoRequested(): Promise<boolean> {
  return (await cookies()).get(DEMO_COOKIE)?.value === "1";
}

/** GET or POST the API. Never throws: the caller renders the error state it gets back. */
export async function api<T>(path: string, init?: { method?: "GET" | "POST"; body?: unknown; revalidate?: number; demo?: boolean }): Promise<Result<T>> {
  const url = new URL(path, API_BASE);
  if (init?.demo) url.searchParams.set("demo", "1");
  // Server components call FastAPI directly, so the browser's session cookie is passed on as a bearer token.
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  const headers: Record<string, string> = {};
  if (init?.body) headers["content-type"] = "application/json";
  if (token) headers.authorization = `Bearer ${token}`;
  try {
    const res = await fetch(url, {
      method: init?.method ?? "GET",
      headers,
      body: init?.body ? JSON.stringify(init.body) : undefined,
      // Live data is never cached, so a database outage shows at once; slow, static results opt in to revalidate.
      ...(init?.revalidate ? { next: { revalidate: init.revalidate } } : { cache: "no-store" as const }),
    });
    if (res.ok) return { ok: true, data: (await res.json()) as T };
    const body = await res.json().catch(() => ({}));
    if (res.status === 503 && body.code === "schema_out_of_date") return { ok: false, error: { kind: "schema_old", message: body.detail } };
    if (res.status === 503) return { ok: false, error: { kind: "db_down", message: body.detail ?? "PostgreSQL is unreachable." } };
    if (res.status === 404) return { ok: false, error: { kind: "not_found", message: body.detail ?? "Not found." } };
    if (res.status === 401) return { ok: false, error: { kind: "unauthorized", message: body.detail ?? "Sign in to see this." } };
    if (res.status === 403) return { ok: false, error: { kind: "forbidden", message: body.detail ?? "Your role does not allow this." } };
    return { ok: false, error: { kind: "error", message: body.detail ?? `API answered ${res.status}.` } };
  } catch {
    return { ok: false, error: { kind: "api_down", message: `No answer from the API at ${API_BASE}.` } };
  }
}

export type Health = {
  status: string;
  database: { ok: boolean; version: string | null; error: string | null };
  rag: { index_loaded: boolean; embedding_engine: string | null };
  workflow_engine: string;
  agent_provider: string;
};

export type RiskTrend = {
  source: Source; bearing_id: string; step: number;
  points: { timestamp: string; score: number; level: string; data_quality: string; factors: Record<string, number> }[];
  level_counts: Record<string, number>;
};

export type IsoCitation = { code: string; title: string; section: string; page: number; text: string };
export type IsoEstimate = {
  component_id: string; timestamp: string; zone: string; rating: string; running: string; remedy_window_days: number;
  label: string; boundaries_mms: [number, number, number]; defect_frequencies_hz: Record<string, number>;
  estimate: {
    accel_rms_g: number | null; accel_rms_ms2: number | null; reference_frequency_hz: number; reference_basis: string;
    velocity_rms_mms: number | null; velocity_upper_bound_mms: number | null; data_quality: string; notes: string[];
  };
  citations: IsoCitation[];
};
export type IsoCheck = { zone: string; rating: string; running: string; remedy_window_days: number; label: string; boundaries_mms: [number, number, number]; citations: IsoCitation[] };
export type IsoTimeline = {
  bearing_id: string; machine_group: number; basis: string; reference_frequency_hz: number; reference_basis: string;
  boundaries_mms: [number, number, number];
  points: { timestamp: string; rms_g: number; velocity_mms: number | null; zone: string | null; signal_lost: boolean }[];
};

export type Citation = {
  source_type: string; reference: string; claim: string; document_code: string | null; page_number: number | null;
  section_title: string | null; excerpt: string | null; similarity_score: number | null;
};
export type FullReport = {
  incident_summary: string;
  report_id?: string | null;
  telemetry_evidence: Record<string, unknown>;
  maintenance_directives: { action: string; instruction: string; citation: string; chunk_id?: string }[];
  compliance_checklist: { item: string; status: string; directive: string; citation?: string }[];
  missing_evidence: string[];
  diagnosis: { fault_hypothesis: string; fault_code: string; confidence: number; confidence_breakdown: Record<string, number>; evidence: Citation[]; rationale: string; alternative_hypotheses: string[]; data_quality: string } | null;
  risk_assessment: (Risk & { data_quality: string }) | null;
  root_cause_analysis: {
    method?: string;
    problem_statement?: { statement: string; citation: string };
    timeline?: { timestamp: string; event: string; reference: string }[];
    probable_root_cause?: { statement: string; citation: string }[];
    contributing_factors?: { factor: string; citation: string }[];
    verification_required?: string[];
  };
  citations: Citation[];
  workflow_trace: { node: string; ms: number }[];
  markdown?: string;
};

export const DEFAULT_BEARINGS = ["BRG-01", "BRG-02", "BRG-03", "BRG-04"];

/** The bearing named in the URL if it exists, else the first one. */
export function pickBearing(param: string | string[] | undefined, ids: string[] = DEFAULT_BEARINGS): string {
  const v = Array.isArray(param) ? param[0] : param;
  return v && ids.includes(v) ? v : ids[0];
}

export function one(param: string | string[] | undefined): string | undefined {
  return Array.isArray(param) ? param[0] : param;
}

export type Notification = {
  notification_id: string; component_id: string; priority: "P1" | "P2" | "P3" | "P4"; priority_label: string; kind: string;
  title: string; message: string; reasons: string[]; respond_within_hours: number | null; action: string;
  first_event_at: string; last_event_at: string; occurrences: number; risk_score: number | null; status: string;
  acknowledged_by: string | null; acknowledged_at: string | null; snoozed_until: string | null; note: string | null;
  backfilled: boolean; delivered: string[]; overdue: boolean; created_at: string | null;
};
export type NotificationList = {
  items: Notification[]; open_by_priority: Record<string, number>; total: number;
  priorities: Record<string, { label: string; respond_within_hours: number | null; action: string }>;
};
export type IngestBatch = {
  batch_id: string; source: string; filename: string | null; rows_received: number; rows_inserted: number;
  rows_skipped: number; rows_flagged: number; warnings: string[]; created_at: string | null;
};
export type ScoredSnapshot = {
  bearing_id: string; timestamp: string; reconstruction_error: number; threshold: number; ratio: number;
  anomaly_status: string; clipping_flag: boolean; telemetry: Record<string, number>; stored: boolean; note: string | null;
};
export type IngestResult = {
  batch_id: string; source: string; filename: string | null; snapshots: ScoredSnapshot[]; inserted: number;
  skipped_existing: number; flagged: number; warnings: string[]; notifications: { title: string; priority: string; change?: string }[]; dry_run: boolean;
};
export type Follows = { leader: string; leader_onset: string; own_onset: string | null; lead_hours: number; reason: string };
export type Forecast = {
  bearing_id: string; timestamp: string; target_rms_g: number; status: "forecast" | "no_forecast" | "reached";
  hours_to_zone_c: number | null; range_hours: [number | null, number | null] | null; eta: string | null; reason: string;
  window_hours: number; follows: Follows | null;
  backtest: { forecasts_made: number; issue_points: number; median_abs_error_h: number; optimistic_share: number; fast_bound_median_abs_error_h: number; fast_bound_optimistic_share: number; truth_inside_range_share: number } | null;
};
