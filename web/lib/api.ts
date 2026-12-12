// Server-side client for the FastAPI service. Browser code goes through the /api rewrite instead.
import { cookies } from "next/headers";

export const API_BASE = process.env.AUTOINFRA_API_URL ?? "http://127.0.0.1:8000";
export const DEMO_COOKIE = "autoinfra_demo";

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

export type Evidence = { query: string; results: { document_title: string; document_code: string; section_title: string; page_number: number; similarity_score: number; content: string }[] };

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

export type ApiError = { kind: "api_down" | "db_down" | "not_found" | "error"; message: string };
export type Result<T> = { ok: true; data: T } | { ok: false; error: ApiError };

export async function demoRequested(): Promise<boolean> {
  return (await cookies()).get(DEMO_COOKIE)?.value === "1";
}

/** GET or POST the API. Never throws: the caller renders the error state it gets back. */
export async function api<T>(path: string, init?: { method?: "GET" | "POST"; body?: unknown; revalidate?: number; demo?: boolean }): Promise<Result<T>> {
  const url = new URL(path, API_BASE);
  if (init?.demo) url.searchParams.set("demo", "1");
  try {
    const res = await fetch(url, {
      method: init?.method ?? "GET",
      headers: init?.body ? { "content-type": "application/json" } : undefined,
      body: init?.body ? JSON.stringify(init.body) : undefined,
      // Live data is never cached, so a database outage shows at once; slow, static results opt in to revalidate.
      ...(init?.revalidate ? { next: { revalidate: init.revalidate } } : { cache: "no-store" as const }),
    });
    if (res.ok) return { ok: true, data: (await res.json()) as T };
    const body = await res.json().catch(() => ({}));
    if (res.status === 503) return { ok: false, error: { kind: "db_down", message: body.detail ?? "PostgreSQL is unreachable." } };
    if (res.status === 404) return { ok: false, error: { kind: "not_found", message: body.detail ?? "Not found." } };
    return { ok: false, error: { kind: "error", message: body.detail ?? `API answered ${res.status}.` } };
  } catch {
    return { ok: false, error: { kind: "api_down", message: `No answer from the API at ${API_BASE}.` } };
  }
}
