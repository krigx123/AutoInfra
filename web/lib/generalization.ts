/** Types of the multi-dataset generalisation study as served by /datasets and /datasets/results. */
export type GenMetrics = {
  tp: number; fp: number; fn: number; tn: number; n_pos: number; n_neg: number;
  precision: number; recall: number; f1: number; fpr: number | null; roc_auc: number | null; pr_auc: number | null;
};
export type GenLead = {
  unit: string; scenario: string; seed: string | number; bearing_id: string; role: "failed" | "control";
  first_persistent_alarm_h: number | null; end_of_run_h: number | null; lead_time_h: number | null; false_persistent_alarm: boolean;
};
export type GenScenario = {
  metrics: GenMetrics;
  histogram: { val: number[]; test_normal: number[]; test_anomalous: number[] };
  thresholds?: number[];
  lead_times: GenLead[];
  seed_mean?: Record<string, number | null>;
  seed_std?: Record<string, number | null>;
};
export type GenFamily = {
  label: string;
  label_kind: "proxy" | "real";
  units: { name: string; protocol: string; n_rows: number; splits: Record<string, number>; scored_pos: number; scored_neg: number }[];
  scenarios: Record<string, GenScenario>;
  recall_by_fault?: Record<string, { fault_type: string; fault_diameter_in: number; recall: number; n: number }[]>;
};
export type GenResults = {
  run: {
    version: string; generated_utc: string; git_commit: string; seeds: number[]; threshold_quantile: number;
    source_model: { checkpoint: string; scaler: string; threshold: number };
    model_config: Record<string, string | number>; persistence_windows: number; protected_artifacts_unchanged: boolean;
  };
  runs: { version: string; generated_utc: string; has_summary: boolean }[];
  summary: { version: string; seeds: number[]; histogram_log10_bins: number[]; reproduction_max_abs_error_deviation_seed42: number; families: Record<string, GenFamily> };
  source_files: string[];
};
export type GenDatasets = {
  datasets: { family: string; rows: number; signal_loss_rows: number; malformed_files_skipped: number; metadata: Record<string, unknown> }[];
  runs: { version: string }[];
};

export const SCENARIOS: [string, string, string][] = [
  ["S1_zero_shot", "Zero-shot", "IMS Test 2 scaler, model and threshold; no target data used"],
  ["S2_target_scaling", "Target scaling", "Scaler fitted on target training data; IMS Test 2 model and threshold"],
  ["S3_target_threshold", "Target threshold", "Target scaling plus threshold = Q99 of target validation errors"],
  ["S4_retrained", "Retrained", "New autoencoder trained on the target dataset (within-dataset, not transfer)"],
];
