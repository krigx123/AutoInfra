/**
 * Validation Centre: frontend service layer over Member 2's cross-validation and benchmarking API.
 *
 * The page types below were written against the proposed contract (docs/VALIDATION_API_CONTRACT.md). The
 * backend that shipped follows docs/validation/API_CONTRACT.md instead: a run covers several datasets and
 * models, fold ids are strings and every fold runs once per seed. The adapter at the end of this file maps
 * that API onto the page types without computing any metric itself: one "evaluation" is one (run, dataset,
 * model) of a completed run, addressed by evalKey(); its figures are the backend's own aggregate and fold rows.
 *
 * Every call goes to the real API first. Mock data is used only when the server is started with
 * AUTOINFRA_VALIDATION_MOCK=1 AND the endpoint is missing (404) or unreachable; every mock payload carries
 * source: "mock" and the page shows a banner. Without the flag, a missing endpoint is shown as
 * "not connected", never as results.
 *
 * Generalization scenarios (S1-S4) are NOT part of this contract: they come from the existing, real
 * /datasets/results endpoint (lib/generalization.ts).
 */
import { api, type ApiError, type Result } from "@/lib/api";
import {
  DATASETS, MODELS, SPLIT_TEXT, kindOf,
  type AggRow, type Aggregate as ApiAggregate, type FoldRow, type Predictions as ApiPredictions, type RunRow, type RunStatusBody,
} from "@/lib/benchmark";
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
  n_folds: number | null;       // null: set per dataset (a run over several datasets)
  split_signature: string;      // hash of the fold assignment; equal signatures = identical splits
};

export type ValidationRun = {
  run_id: string; status: RunStatus; dataset: string; dataset_label?: string; model: string; protocol: Protocol;
  created_utc: string; finished_utc: string | null; n_samples: number | null; results_available: boolean;
  label_kind?: "real" | "proxy"; error?: string | null;
  key?: string;                 // what ?run= carries: evalKey() for the real API, the run id for mock data
  seeds?: number[];             // real API: every fold is run once per seed
  preferred?: boolean;          // the production evaluation (AutoInfra Autoencoder on IMS Test 2), shown first
};

export type Aggregate = Record<MetricKey, { mean: number | null; std: number | null }>;
export type Fold = {
  fold: number | string; seed?: number; skip_reason?: string | null; n_samples: number; n_pos: number; n_neg: number; threshold: number | null;
  metrics: Metrics; confusion: Confusion;
};

export type RunDetail = {
  source?: ValSource;
  run: ValidationRun;
  aggregate: Aggregate;
  folds: Fold[];
  confusion: Confusion;            // pooled over folds
  confusion_note?: string;         // e.g. which seed the pooled matrix is for
  class_distribution: { positive: number; negative: number };
  source_files?: string[];
};

export type Outcome = "TP" | "TN" | "FP" | "FN";
export type Prediction = {
  row_id?: string;                 // unique row (a sample recurs across folds and seeds); defaults to sample_id
  sample_id: string; fold: number | string; ground_truth: 0 | 1; prediction: 0 | 1; score: number; threshold: number;
  outcome: Outcome; correct: boolean; details?: Record<string, unknown> | null;
};
export type PredictionPage = { source?: ValSource; total: number; offset: number; limit: number; counts: Record<Outcome, number>; items: Prediction[] };

export type BenchmarkResult = {
  model: string; status: "available" | "not_run" | "failed"; metrics: Metrics | null; n_folds: number | null; note?: string | null;
};
export type BenchmarkGroup = { dataset: string; protocol: Protocol; results: BenchmarkResult[] };
export type Benchmarks = { source?: ValSource; groups: BenchmarkGroup[]; run_id?: string; source_files?: string[] };
/** runs: one row per run (history); evaluations: what the run selector offers (default: runs with results). */
export type RunList = { source?: ValSource; runs: ValidationRun[]; evaluations?: ValidationRun[] };

/** The seven models the benchmark compares, in display order. */
export const BENCHMARK_MODELS = [
  "AutoInfra Autoencoder", "Isolation Forest", "One-Class SVM", "Local Outlier Factor", "Deep SVDD", "LSTM Autoencoder", "USAD",
];

export const VALIDATION_ENDPOINTS = {
  runs: "/validation/runs",
  run: (id: string) => `/validation/runs/${encodeURIComponent(id)}`,
  predictions: (id: string) => `/validation/runs/${encodeURIComponent(id)}/predictions`,
  benchmarks: "/validation/benchmark/results",
} as const;

export function mockEnabled(): boolean {
  return process.env.AUTOINFRA_VALIDATION_MOCK === "1";
}

/** Real API first; mock only with the flag and only when the endpoint does not exist or cannot be reached. */
async function withFallback<T extends { source?: ValSource }>(real: () => Promise<Result<T>>, fallback: () => T | null): Promise<Result<T>> {
  const res = await real();
  if (res.ok) return { ok: true, data: { ...res.data, source: "api" } };
  if (mockEnabled() && (res.error.kind === "not_found" || res.error.kind === "api_down")) {
    const m = fallback();
    if (m) return { ok: true, data: { ...m, source: "mock" } };
  }
  return res;
}

export const validationApi = {
  listRuns: () => withFallback<RunList>(() => real.listRuns(), () => mock.runs()),
  getRun: (key: string) => withFallback<RunDetail>(() => real.getRun(key), () => mock.run(key)),
  listPredictions: (key: string, q: { outcome?: Outcome; fold?: string; seed?: number; offset?: number; limit?: number }) =>
    withFallback<PredictionPage>(() => real.listPredictions(key, q),
      () => mock.predictions(key, { ...q, fold: q.fold === undefined ? undefined : Number(q.fold) })),
  /** Only mock data has a per-sample endpoint; real rows already carry every field (see the page). */
  getPrediction: (key: string, sample: string) =>
    withFallback<Prediction & { source?: ValSource }>(async () => ({ ok: false, error: { kind: "not_found", message: "no per-sample endpoint" } as ApiError }),
      () => mock.prediction(key, sample)),
  getBenchmarks: () => withFallback<Benchmarks>(() => real.getBenchmarks(), () => mock.benchmarks()),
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

/* ---------------------------------------------------------------------------------------------------------
 * Adapter: docs/validation/API_CONTRACT.md -> the page types above. Only renames and selects; the one
 * arithmetic is summing the backend's own pooled confusion counts into sample totals.
 * ------------------------------------------------------------------------------------------------------- */

const enc = encodeURIComponent;
const SEP = "|";
const PAGE_METRICS = METRICS.map((m) => m[0]);
const DATASET_ORDER = Object.keys(DATASETS);
const MODEL_ORDER = Object.keys(MODELS);
const PRODUCTION = { dataset: "ims_test2", model: "autoinfra_autoencoder" };

/** One evaluation of a real run: a dataset and a model. Mock ids contain no separator. */
export function evalKey(run: string, dataset: string, model: string): string {
  return [run, dataset, model].join(SEP);
}
function parseKey(key: string): { run: string; dataset: string; model: string } | null {
  const [run, dataset, model] = key.split(SEP);
  return run && dataset && model ? { run, dataset, model } : null;
}
const orderOf = (list: string[], v: string) => (list.includes(v) ? list.indexOf(v) : list.length);
const short = (sha: string | null | undefined) => (sha ? sha.slice(0, 12) : "unknown");

/** Protocol name and description: the same wording as the Model benchmark page (lib/benchmark.ts). */
function protocolFor(dataset: string, n_folds: number | null, split_signature: string): Protocol {
  const text = SPLIT_TEXT[kindOf(dataset)] ?? "";
  const i = text.indexOf(":");
  const rest = i > 0 ? text.slice(i + 1).trim() : text;
  return { name: i > 0 ? text.slice(0, i) : dataset, description: rest.charAt(0).toUpperCase() + rest.slice(1), n_folds, split_signature };
}

/** Equal signatures = identical splits: the folds' own split hashes, in fold order. */
function splitSignature(folds: { fold_id: string; split_sha256?: string | null }[]): string {
  const seen = new Map<string, string>();
  for (const f of folds) if (!seen.has(f.fold_id)) seen.set(f.fold_id, short(f.split_sha256));
  return [...seen.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([id, h]) => `${id}:${h}`).join(" ");
}

type ApiFold = FoldRow & { n?: number; split_sha256?: string | null };

function evaluationOf(r: RunRow, a: AggRow): ValidationRun {
  const c = a.pooled_confusion;
  return {
    key: evalKey(r.run_id, a.dataset, a.model), run_id: r.run_id, status: r.status,
    dataset: a.dataset, dataset_label: DATASETS[a.dataset] ?? a.dataset, model: MODELS[a.model] ?? a.model,
    protocol: protocolFor(a.dataset, a.n_folds, ""), created_utc: r.created_utc ?? "", finished_utc: r.finished_utc,
    n_samples: c ? c.tp + c.fp + c.fn + c.tn : null, results_available: true, label_kind: a.label_kind, seeds: a.seeds,
    preferred: a.dataset === PRODUCTION.dataset && a.model === PRODUCTION.model,
  };
}

const real = {
  async listRuns(): Promise<Result<RunList>> {
    const res = await api<{ runs: RunRow[] }>(VALIDATION_ENDPOINTS.runs);
    if (!res.ok) return res;
    const evaluations: ValidationRun[] = [];
    const runs: ValidationRun[] = [];
    for (const r of res.data.runs) {
      let mine: ValidationRun[] = [];
      let error: string | null = null;
      if (r.status === "completed") {
        // a completed run's results never change, so they may be cached briefly
        const agg = await api<ApiAggregate>(`${VALIDATION_ENDPOINTS.run(r.run_id)}/aggregate`, { revalidate: 60 });
        if (!agg.ok) return agg;
        mine = agg.data.results.map((a) => evaluationOf(r, a)).sort((x, y) =>
          orderOf(DATASET_ORDER, x.dataset) - orderOf(DATASET_ORDER, y.dataset) ||
          orderOf(MODEL_ORDER, parseKey(x.key!)!.model) - orderOf(MODEL_ORDER, parseKey(y.key!)!.model));
        evaluations.push(...mine);
      } else if (r.status === "failed") {
        const st = await api<RunStatusBody>(`${VALIDATION_ENDPOINTS.run(r.run_id)}/status`);
        error = st.ok ? st.data.error ?? null : null;
      }
      const datasets = r.datasets ?? [], models = r.models ?? [];
      runs.push({
        key: (mine.find((e) => e.preferred) ?? mine[0])?.key, run_id: r.run_id, status: r.status,
        dataset: datasets.length === 1 ? datasets[0] : `${datasets.length} datasets`,
        dataset_label: datasets.map((d) => DATASETS[d] ?? d).join(", ") || "not recorded",
        model: models.map((m) => MODELS[m] ?? m).join(", ") || "not recorded",
        protocol: datasets.length === 1 ? protocolFor(datasets[0], null, "") : { name: "Set per dataset", description: "", n_folds: null, split_signature: "" },
        created_utc: r.created_utc ?? "", finished_utc: r.finished_utc, n_samples: null,
        results_available: mine.length > 0, error, seeds: r.seeds ?? undefined,
      });
    }
    return { ok: true, data: { runs, evaluations } };
  },

  async getRun(key: string): Promise<Result<RunDetail>> {
    const k = parseKey(key);
    // a mock id is not an evaluation of the real API: 404, so the mock fallback (if enabled) answers
    if (!k) return { ok: false, error: { kind: "not_found", message: `No evaluation ${key}.` } };
    const q = `dataset=${enc(k.dataset)}&model=${enc(k.model)}`;
    const base = VALIDATION_ENDPOINTS.run(k.run);
    const [detail, agg, folds] = await Promise.all([
      api<{ run_id: string; status: RunStatusBody; manifest: { created_utc: string; finished_utc: string | null } | null; files: string[] }>(base, { revalidate: 60 }),
      api<ApiAggregate>(`${base}/aggregate?${q}`, { revalidate: 60 }),
      api<{ folds: ApiFold[] }>(`${base}/folds?${q}`, { revalidate: 60 }),
    ]);
    if (!detail.ok) return detail;
    if (!agg.ok) return agg;
    if (!folds.ok) return folds;
    const a = agg.data.results[0];
    if (!a) return { ok: false, error: { kind: "not_found", message: `No results for ${k.model} on ${k.dataset} in ${k.run}.` } };
    const created = detail.data.manifest?.created_utc ?? "";
    const runRow = { run_id: k.run, status: detail.data.status.status, created_utc: created, finished_utc: detail.data.manifest?.finished_utc ?? null } as RunRow;
    const run = { ...evaluationOf(runRow, a), protocol: protocolFor(a.dataset, a.n_folds, splitSignature(folds.data.folds)) };
    const rows = [...folds.data.folds].sort((x, y) => x.fold_id.localeCompare(y.fold_id) || x.seed - y.seed);
    const c = a.pooled_confusion;
    const files = detail.data.files.filter((f) => /aggregate\.json$|fold_metrics\.csv$/.test(f) || f.endsWith(`predictions/${k.dataset}.csv.gz`));
    return {
      ok: true,
      data: {
        run,
        aggregate: Object.fromEntries(PAGE_METRICS.map((m) => [m, { mean: a.metrics[m]?.mean ?? null, std: a.metrics[m]?.std ?? null }])) as Aggregate,
        folds: rows.map((f) => ({
          fold: f.fold_id, seed: f.seed, skip_reason: f.status === "skipped" ? f.skip_reason : null,
          n_samples: f.n ?? f.n_scored, n_pos: f.n_pos, n_neg: f.n_neg, threshold: f.threshold,
          metrics: Object.fromEntries(PAGE_METRICS.map((m) => [m, f[m] ?? null])) as Metrics,
          confusion: { tp: f.tp, fp: f.fp, fn: f.fn, tn: f.tn },
        })),
        confusion: { tp: c.tp, fp: c.fp, fn: c.fn, tn: c.tn },
        confusion_note: `Pooled over all folds, seed ${c.seed}`,
        class_distribution: { positive: c.tp + c.fn, negative: c.fp + c.tn },
        source_files: files,
      },
    };
  },

  async listPredictions(key: string, q: { outcome?: Outcome; fold?: string; seed?: number; offset?: number; limit?: number }): Promise<Result<PredictionPage>> {
    const k = parseKey(key);
    if (!k) return { ok: false, error: { kind: "not_found", message: `No evaluation ${key}.` } };
    const p = new URLSearchParams({ dataset: k.dataset, model: k.model });
    if (q.seed !== undefined) p.set("seed", String(q.seed));
    if (q.fold) p.set("fold_id", q.fold);
    if (q.outcome) p.set("outcome", q.outcome);
    p.set("offset", String(q.offset ?? 0));
    p.set("limit", String(q.limit ?? 50));
    const res = await api<ApiPredictions & { dataset: string }>(`${VALIDATION_ENDPOINTS.predictions(k.run)}?${p}`, { revalidate: 60 });
    if (!res.ok) return res;
    const d = res.data;
    // the API counts outcomes after its outcome filter; the filter bar needs the counts of every outcome
    let counts = d.outcome_counts;
    if (q.outcome) {
      const all = new URLSearchParams(p);
      all.delete("outcome"); all.set("offset", "0"); all.set("limit", "1");
      const c = await api<ApiPredictions>(`${VALIDATION_ENDPOINTS.predictions(k.run)}?${all}`, { revalidate: 60 });
      if (!c.ok) return c;
      counts = c.data.outcome_counts;
    }
    return {
      ok: true,
      data: {
        total: d.total, offset: d.offset, limit: d.limit, counts,
        items: d.items.map((x) => ({
          row_id: [x.sample_id, x.fold_id, x.seed].join(SEP), sample_id: x.sample_id, fold: x.fold_id,
          ground_truth: x.label, prediction: x.predicted, score: x.score, threshold: x.threshold, outcome: x.outcome, correct: x.correct,
          details: { bearing: x.bearing_id, "snapshot index": x.seq_index, seed: x.seed, ...(x.fault_type ? { "fault type": x.fault_type } : {}) },
        })),
      },
    };
  },

  async getBenchmarks(): Promise<Result<Benchmarks>> {
    const res = await api<{ run: { run_id: string; config?: { models?: string[] } }; aggregate: ApiAggregate; folds: ApiFold[]; source_files: string[] }>(VALIDATION_ENDPOINTS.benchmarks, { revalidate: 60 });
    if (!res.ok) return res;
    const { run, aggregate, folds, source_files } = res.data;
    const models = run.config?.models ?? MODEL_ORDER;
    const datasets = [...new Set(aggregate.results.map((a) => a.dataset))].sort((x, y) => orderOf(DATASET_ORDER, x) - orderOf(DATASET_ORDER, y));
    const groups: BenchmarkGroup[] = [];
    for (const ds of datasets) {
      // models are ranked together only when their folds have identical split hashes
      const bySig = new Map<string, AggRow[]>();
      for (const a of aggregate.results.filter((r) => r.dataset === ds)) {
        const sig = splitSignature(folds.filter((f) => f.dataset === ds && f.model === a.model));
        bySig.set(sig, [...(bySig.get(sig) ?? []), a]);
      }
      for (const [sig, rows] of bySig) {
        const results: BenchmarkResult[] = rows.map((a) => {
          const metrics = Object.fromEntries(PAGE_METRICS.map((m) => [m, a.metrics[m]?.mean ?? null])) as Metrics;
          const none = PAGE_METRICS.every((m) => metrics[m] === null);
          const notes = [...(a.skipped_folds.length ? [`skipped folds: ${a.skipped_folds.join(", ")}`] : []), ...a.caveats];
          return { model: MODELS[a.model] ?? a.model, status: none ? "not_run" : "available", metrics: none ? null : metrics, n_folds: a.n_folds, note: notes.join("; ") || null };
        });
        if (bySig.size === 1) {
          for (const m of models) if (!rows.some((a) => a.model === m)) results.push({ model: MODELS[m] ?? m, status: "not_run", metrics: null, n_folds: null, note: "no result in this run" });
        }
        groups.push({ dataset: DATASETS[ds] ?? ds, protocol: protocolFor(ds, rows[0]?.n_folds ?? null, sig), results });
      }
    }
    return { ok: true, data: { groups, run_id: run.run_id, source_files } };
  },
};
