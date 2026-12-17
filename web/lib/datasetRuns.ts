/** Types of the Fleet Overview "Dataset evaluation" mode (api/datasets_router.py, docs/api/dataset_evaluation.md). */
import type { GenFamily, GenMetrics } from "./generalization";

export type ScenarioInfo = { id: string; label: string; kind: "transfer" | "within-dataset"; uses_target_data: boolean; description: string };

export type JobDatasetStatus = "queued" | "running" | "completed" | "failed" | "cancelled" | "interrupted";
export type JobStatus = "queued" | "running" | "completed" | "partial" | "failed" | "cancelled" | "interrupted";

export type JobDataset = {
  family: string; version: string; status: JobDatasetStatus; phase: "run" | "summarize" | null;
  units_total: number; units_done: number; progress: number;
  started_utc: string | null; finished_utc: string | null; returncode: number | null; error: string | null;
  commands: string[][]; log: string; run_folder: string;
};

export type Job = {
  job_id: string; kind: "single" | "multiple" | "all"; families: string[]; seeds: number[]; scenarios: string[];
  requested_by: string; created_utc: string; started_utc: string | null; finished_utc: string | null;
  status: JobStatus; git_commit: string; python: string; note: string;
  datasets: JobDataset[]; counts: Record<JobDatasetStatus, number>; progress: number;
};

export type FamilyEntry = {
  family: string; label: string; description: string; data_type: string;
  label_kind: "proxy" | "real"; label_note: string; lead_time_applicable: boolean; evaluation_units: number;
  source: string | null; sampling_hz: number | null; sampling_note: string | null; normal_sampling_assumed_hz: number | null;
  feature_rows: number | null; feature_table: string;
  evaluation: null | { version: string; generated_utc: string; seeds: number[]; units: number; rows: number; test_rows: number; scored_positives: number; scored_negatives: number };
  scenarios_available: string[];
  status: {
    state: "evaluated" | "not_evaluated" | "queued" | "running";
    job: null | { job_id: string; phase: string | null; units_done: number; units_total: number; progress: number };
    last_attempt: null | { job_id: string; status: JobDatasetStatus; version: string; finished_utc: string | null; error: string | null };
  };
  blocked_reasons: string[];
};

export type Families = {
  families: FamilyEntry[]; scenarios: ScenarioInfo[]; default_seeds: number[];
  blocked_reasons: string[]; active_job: Job | null; notice: string;
};

export type FamilyResults = {
  family: FamilyEntry;
  run: { version: string; generated_utc: string; git_commit: string; seeds: number[]; threshold_quantile: number;
    source_model: { checkpoint: string; scaler: string; threshold: number }; persistence_windows: number; protected_artifacts_unchanged: boolean; status: string };
  histogram_log10_bins: number[];
  result: GenFamily;
  versions: string[];
  source_files: string[];
};

export type Aggregate = {
  rows: { family: string; label: string; label_kind: "proxy" | "real"; version: string | null; generated_utc: string | null;
    scenarios: Record<string, { metrics: GenMetrics; seed_mean?: Record<string, number | null>; seed_std?: Record<string, number | null> }> }[];
  scenarios: string[]; selection: { version: string | null; job_id: string | null }; note: string;
};

export type Jobs = { jobs: Job[]; active_job: Job | null };
