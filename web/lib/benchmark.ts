// Types and labels for the model validation & benchmarking API (/validation/..., docs/validation/API_CONTRACT.md).

export type MetricKey = "accuracy" | "precision" | "recall" | "f1" | "fpr" | "roc_auc" | "pr_auc";
export type Agg = { mean: number | null; std: number | null; min: number | null; max: number | null; n_defined: number };
export type RunStatus = "queued" | "running" | "completed" | "failed";

export type RunRow = {
  run_id: string; kind: "cross_validation" | "benchmark"; status: RunStatus; created_utc: string | null;
  finished_utc: string | null; datasets: string[] | null; models: string[] | null; seeds: number[] | null;
  threshold_method: string | null; progress: { done: number; total: number | null } | null; git_commit: string | null;
};
export type RunStatusBody = {
  run_id: string; status: RunStatus; progress?: { done: number; total: number | null; unit: string };
  current?: string | null; last_completed?: string; error?: string | null; note?: string;
};
export type RunDetail = {
  run_id: string; status: RunStatusBody;
  manifest: null | {
    kind: string; git_commit: string; created_utc: string; finished_utc: string | null;
    config: { datasets: string[]; models: string[]; seeds: number[]; threshold_method: string; threshold_params: Record<string, number> };
    threshold: { description: string }; protected_artifacts_unchanged?: boolean; generalization_runs_unchanged?: boolean;
    environment: Record<string, string>;
  };
};
export type AggRow = {
  dataset: string; model: string; label_kind: "real" | "proxy"; n_folds: number; seeds: number[];
  metrics: Record<MetricKey, Agg>; train_time_s: Agg; inference_ms_per_sample: Agg;
  pooled_confusion: { tp: number; fp: number; fn: number; tn: number; seed: number };
  skipped_folds: string[]; caveats: string[];
};
export type Aggregate = { run_id: string; aggregation: string; results: AggRow[] };
export type FoldRow = {
  dataset: string; fold_id: string; model: string; seed: number; status: "completed" | "skipped"; skip_reason: string;
  n_train: number; n_val: number; n_scored: number; n_pos: number; n_neg: number; threshold: number | null;
  tp: number; fp: number; fn: number; tn: number; undefined_metrics: Record<string, string>;
  train_time_s: number | null; caveats: string[];
} & Record<MetricKey, number | null>;
export type Outcome = "TP" | "FP" | "FN" | "TN";
export type Prediction = {
  sample_id: string; fold_id: string; seed: number; bearing_id: string; seq_index: number; label: 0 | 1; predicted: 0 | 1;
  score: number; threshold: number; correct: boolean; outcome: Outcome; fault_type: string | null;
};
export type Predictions = { total: number; offset: number; limit: number; outcome_counts: Record<Outcome, number>; items: Prediction[] };
export type ScenarioAgg = { n_units: number; metrics: Record<string, Agg> };
export type Scenarios = {
  version: string; source: string;
  scenario_definitions: Record<string, { title: string; tests: string; is_transfer: boolean }>;
  families: { family: string; label_kind: string; note: string | null; scenarios: Record<string, ScenarioAgg> }[];
};
export type ModelInfo = { name: string; display_name: string; reference: string; notes: string; hyperparameters: Record<string, unknown>; stochastic: boolean };

export const DATASETS: Record<string, string> = {
  ims_test1: "IMS Test 1", ims_test2: "IMS Test 2", ims_test3: "IMS Test 3", ims_test3_readme: "IMS Test 3 (README period)",
  cwru_normal12k: "CWRU 12 kHz", cwru_normal48k: "CWRU 48 kHz", femto: "FEMTO",
};
export const MODELS: Record<string, string> = {
  autoinfra_autoencoder: "AutoInfra Autoencoder", isolation_forest: "Isolation Forest", one_class_svm: "One-Class SVM",
  lof: "Local Outlier Factor", deep_svdd: "Deep SVDD", lstm_autoencoder: "LSTM Autoencoder", usad: "USAD",
};
export const AE = "autoinfra_autoencoder";
/** key, label, higher is better */
export const TABLE_METRICS: [MetricKey, string, boolean][] = [
  ["precision", "Precision", true], ["recall", "Recall", true], ["f1", "F1", true],
  ["fpr", "False-positive rate", false], ["roc_auc", "ROC-AUC", true], ["pr_auc", "PR-AUC", true],
];
export const SPLIT_TEXT: Record<string, string> = {
  ims: "Chronological per bearing: training and validation snapshots always precede the test snapshots. Three origins (20, 30 and 40 % training); 30 % is the production protocol.",
  cwru: "Leave one load out: every recording at the test load is held out; the normal recording of the next load validates; recordings never cross partitions.",
  femto: "Bearing holdout: one bearing of an operating condition trains and validates, the other bearing of that condition is tested and never seen in training.",
};
export const kindOf = (ds: string) => (ds.startsWith("ims") ? "ims" : ds.startsWith("cwru") ? "cwru" : "femto");
