/**
 * Validation Centre: frontend service layer over Member 2's cross-validation and benchmarking API.
 *
 * The contract below is the PROPOSED one (docs/VALIDATION_API_CONTRACT.md); it must be agreed with the
 * backend before final integration. Every call goes to the real API first. Mock data is used only when the
 * server is started with AUTOINFRA_VALIDATION_MOCK=1 AND the endpoint is missing (404) or unreachable; every
 * mock payload carries source: "mock" and the page shows a banner. Without the flag, a missing endpoint is
 * shown as "not connected", never as results.
 *
 * Generalization scenarios (S1-S4) are NOT part of this contract: they come from the existing, real
 * /datasets/results endpoint (lib/generalization.ts).
 */
import { api, type ApiError, type Result } from "@/lib/api";
import * as mock from "@/lib/validationMock";

export type ValSource = "api" | "mock";
export type MetricKey = "precision" | "recall" | "f1" | "fpr" | "roc_auc" | "pr_auc";
export const METRICS: [MetricKey, string, boolean][] = [
  // key, label, higher is better
  ["precision", "Precision", true], ["recall", "Recall", true], ["f1", "F1", true],
  ["fpr", "False-positive rate", false], ["roc_auc", "ROC-AUC", true], ["pr_auc", "PR-AUC", true],
];
/** Every metric may be null: the backend did not compute it (e.g. ROC-AUC with one class). Never shown as 0. */
export type Metrics = Record<MetricKey, number | null>;
export type Confusion = { tp: number; fp: number; fn: number; tn: number };
export type RunStatus = "queued" | "running" | "completed" | "failed";

export type Protocol = {
  name: string;                 // e.g. "stratified_kfold", "leave_one_run_out", "chronological"
  description: string;          // dataset-specific, human readable
  n_folds: number;
  split_signature: string;      // hash of the fold assignment; equal signatures = identical splits
};

export type ValidationRun = {
  run_id: string; status: RunStatus; dataset: string; dataset_label?: string; model: string; protocol: Protocol;
  created_utc: string; finished_utc: string | null; n_samples: number | null; results_available: boolean;
  label_kind?: "real" | "proxy"; error?: string | null;
};

export type Aggregate = Record<MetricKey, { mean: number | null; std: number | null }>;
export type Fold = {
  fold: number; n_samples: number; n_pos: number; n_neg: number; threshold: number | null;
  metrics: Metrics; confusion: Confusion;
};

export type RunDetail = {
  source?: ValSource;
  run: ValidationRun;
  aggregate: Aggregate;
  folds: Fold[];
  confusion: Confusion;            // pooled over folds
  class_distribution: { positive: number; negative: number };
  source_files?: string[];
};

export type Outcome = "TP" | "TN" | "FP" | "FN";
export type Prediction = {
  sample_id: string; fold: number; ground_truth: 0 | 1; prediction: 0 | 1; score: number; threshold: number;
  outcome: Outcome; correct: boolean; details?: Record<string, unknown> | null;
};
export type PredictionPage = { source?: ValSource; total: number; offset: number; limit: number; counts: Record<Outcome, number>; items: Prediction[] };

export type BenchmarkResult = {
  model: string; status: "available" | "not_run" | "failed"; metrics: Metrics | null; n_folds: number | null; note?: string | null;
};
export type BenchmarkGroup = { dataset: string; protocol: Protocol; results: BenchmarkResult[] };
export type Benchmarks = { source?: ValSource; groups: BenchmarkGroup[] };
export type RunList = { source?: ValSource; runs: ValidationRun[] };

/** The seven models the benchmark compares, in display order. */
export const BENCHMARK_MODELS = [
  "AutoInfra Autoencoder", "Isolation Forest", "One-Class SVM", "Local Outlier Factor", "Deep SVDD", "LSTM Autoencoder", "USAD",
];

export const VALIDATION_ENDPOINTS = {
  runs: "/validation/runs",
  run: (id: string) => `/validation/runs/${encodeURIComponent(id)}`,
  predictions: (id: string) => `/validation/runs/${encodeURIComponent(id)}/predictions`,
  prediction: (id: string, sample: string) => `/validation/runs/${encodeURIComponent(id)}/predictions/${encodeURIComponent(sample)}`,
  benchmarks: "/validation/benchmarks",
} as const;

export function mockEnabled(): boolean {
  return process.env.AUTOINFRA_VALIDATION_MOCK === "1";
}

/** Real API first; mock only with the flag and only when the endpoint does not exist yet. */
async function withFallback<T extends { source?: ValSource }>(path: string, fallback: () => T | null): Promise<Result<T>> {
  const res = await api<T>(path);
  if (res.ok) return { ok: true, data: { ...res.data, source: "api" } };
  if (mockEnabled() && (res.error.kind === "not_found" || res.error.kind === "api_down")) {
    const m = fallback();
    if (m) return { ok: true, data: { ...m, source: "mock" } };
  }
  return res;
}

export const validationApi = {
  listRuns: () => withFallback<RunList>(VALIDATION_ENDPOINTS.runs, () => mock.runs()),
  getRun: (id: string) => withFallback<RunDetail>(VALIDATION_ENDPOINTS.run(id), () => mock.run(id)),
  listPredictions: (id: string, q: { outcome?: Outcome; fold?: number; offset?: number; limit?: number }) => {
    const p = new URLSearchParams();
    if (q.outcome) p.set("outcome", q.outcome);
    if (q.fold !== undefined) p.set("fold", String(q.fold));
    p.set("offset", String(q.offset ?? 0));
    p.set("limit", String(q.limit ?? 50));
    return withFallback<PredictionPage>(`${VALIDATION_ENDPOINTS.predictions(id)}?${p}`, () => mock.predictions(id, q));
  },
  getPrediction: (id: string, sample: string) =>
    withFallback<Prediction & { source?: ValSource }>(VALIDATION_ENDPOINTS.prediction(id, sample), () => mock.prediction(id, sample)),
  getBenchmarks: (q: { dataset?: string } = {}) =>
    withFallback<Benchmarks>(`${VALIDATION_ENDPOINTS.benchmarks}${q.dataset ? `?dataset=${encodeURIComponent(q.dataset)}` : ""}`, () => mock.benchmarks()),
};

export function isNotConnected(e: ApiError): boolean {
  return e.kind === "not_found" || e.kind === "api_down";
}

export function outcomeOf(gt: 0 | 1, pred: 0 | 1): Outcome {
  return gt === 1 ? (pred === 1 ? "TP" : "FN") : pred === 1 ? "FP" : "TN";
}

/**
 * Benchmark rows may be compared only inside one group (same dataset, same protocol, same split
 * signature). Rows with no metrics stay in the table as "not available" and are sorted last.
 */
export function sortResults(rows: BenchmarkResult[], key: MetricKey, higherBetter: boolean): BenchmarkResult[] {
  return [...rows].sort((a, b) => {
    const va = a.metrics?.[key] ?? null, vb = b.metrics?.[key] ?? null;
    if (va === null && vb === null) return BENCHMARK_MODELS.indexOf(a.model) - BENCHMARK_MODELS.indexOf(b.model);
    if (va === null) return 1;
    if (vb === null) return -1;
    return higherBetter ? vb - va : va - vb;
  });
}

/** Mean and sample standard deviation of the non-null values (null when there are none). */
export function meanStd(values: (number | null)[]): { mean: number | null; std: number | null; n: number } {
  const v = values.filter((x): x is number => x !== null && Number.isFinite(x));
  if (!v.length) return { mean: null, std: null, n: 0 };
  const mean = v.reduce((a, b) => a + b, 0) / v.length;
  const std = v.length > 1 ? Math.sqrt(v.reduce((a, b) => a + (b - mean) ** 2, 0) / (v.length - 1)) : null;
  return { mean, std, n: v.length };
}
