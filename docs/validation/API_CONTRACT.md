# Validation & benchmarking API contract (v1)

Owner: Member 2 (model validation and benchmarking). Consumers: Member 3 (Validation Centre frontend),
Member 1 (seven-dataset execution). Router: `api/validation_router.py`, mounted in `api/main.py` under
`/validation`. Service layer (usable without HTTP): `ml/validation/store.py`, `ml/validation/scenarios.py`.
This router is independent of Fleet Overview: it imports no fleet, telemetry or database code and uses no
PostgreSQL tables (results are files under `outputs/validation/runs/`).

## Conventions

* **Auth:** every endpoint needs a signed-in user with `evaluation:read` (admins, engineers). The two `POST`
  endpoints also need `model:score` (they train and score models). Technicians get `403`. Same bearer-token /
  cookie + `X-Requested-With: autoinfra` rules as the rest of the API. No new permission was added.
* **Errors:** FastAPI's standard body `{"detail": "<human-readable message>"}`; request-validation errors use
  FastAPI's `{"detail": [{"loc": [...], "msg": "...", "type": "..."}]}`.

  | Status | When |
  |---|---|
  | 401 | not signed in / invalid token |
  | 403 | role lacks `evaluation:read` (or `model:score` for POST) |
  | 404 | unknown run, dataset, model or fold in this run; unknown scenario version; feature tables missing |
  | 409 | results requested for a run that is not `completed`; a run is already executing; `run_id` already exists |
  | 422 | invalid request (unknown model / dataset, bad seeds, quantile outside [50, 100), bad `outcome`, `limit` outside 1–5000) |

* **Metric format:** floats in [0, 1] (`accuracy`, `precision`, `recall`, `f1`, `fpr`, `roc_auc`, `pr_auc`);
  counts are integers (`tp`, `tn`, `fp`, `fn`, `n`, `n_pos`, `n_neg`). An **undefined metric is `null`**, and
  the fold row's `undefined_metrics` object gives the reason per metric, e.g.
  `{"precision": "no sample was predicted anomalous (TP + FP = 0)", "f1": "precision or recall undefined"}`.
  Never display `null` as 0.
* **Aggregate format** (per metric): `{"mean": float|null, "std": float|null, "min": float|null,
  "max": float|null, "n_defined": int}` — `std` is the sample std (ddof = 1) over folds and is `null` with one
  defined fold. Seeds are averaged inside a fold first.
* **Score orientation:** for every model, a higher `score` is more anomalous; `predicted = score > threshold`.
* **Times:** ISO 8601 UTC strings. **Durations:** seconds (`train_time_s`, `inference_time_s`) and milliseconds
  per sample (`inference_ms_per_sample`).
* **Status values:** `queued` → `running` → `completed` | `failed`.
* **Identifiers:** `run_id` matches `^[A-Za-z0-9._-]{1,64}$`. Datasets: `ims_test1`, `ims_test2`, `ims_test3`,
  `ims_test3_readme`, `cwru_normal12k`, `cwru_normal48k`, `femto`. Models: `autoinfra_autoencoder`,
  `isolation_forest`, `one_class_svm`, `lof`, `deep_svdd`, `lstm_autoencoder`, `usad`. Fold ids:
  IMS `origin20`, `origin30_production`, `origin40`; CWRU `holdout_load0`…`holdout_load3`; FEMTO
  `c{1,2,3}_ref{1,2}_test{2,1}`.
* Numbers in the JSON examples below are illustrative placeholders, not results; results are in
  [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md) and the run files.
* `sample_id` = `<dataset>|<source run>|<bearing>|<channel>|<seq_index>`, stable across runs and models.

## Endpoints

### `GET /validation/models`
Response: `{"models": [Model], "score_orientation": str, "threshold_methods": {name: description}}`

`Model` = `{"name", "display_name", "reference", "role": "autoinfra"|"baseline", "input", "input_kind":
"point"|"window", "stochastic": bool, "runs_per_fold", "hyperparameters": {...}, "score_orientation", "notes"}`

### `GET /validation/benchmark/models`
Response: `{"models": [Model], "baselines": [name × 6], "autoinfra": "autoinfra_autoencoder"}`

### `GET /validation/datasets`
Response: `{"datasets": [Dataset], "leakage_rules": [str]}`

`Dataset` = `{"dataset", "scheme", "available": bool, "reason"?: str, "label_kind": "real"|"proxy",
"folds": [{"dataset", "fold_id", "scheme", "label_kind", "description", "group_col", "meta",
"scored": {"n", "n_pos", "n_neg", "sample_ids_sha256"}, "signal_loss_test_rows_excluded", "split_sha256",
"n_train", "n_val", "n_test"}]}`

### `POST /validation/runs` (cross-validation) and `POST /validation/benchmark/runs` (benchmark) → `202`
Request (all fields optional):
```json
{"datasets": ["ims_test2", "cwru_normal12k"],
 "models": ["autoinfra_autoencoder"],
 "seeds": [42],
 "threshold": {"method": "val_quantile", "quantile": 99.0},
 "hyperparameters": {"deep_svdd": {"max_epochs": 50}},
 "run_id": "cv_demo_1",
 "workers": 1}
```
Defaults: all seven datasets; models = `["autoinfra_autoencoder"]` for cross-validation, all seven for a benchmark;
seeds `[42]`; threshold = validation 99th percentile; workers 1 (max 8). `threshold.method` may also be
`val_robust_z` with `k`. Response: the queued status object (below). The run executes in the background; poll
`/status`. One run executes at a time per API process (else `409`). A full benchmark takes ~20 min on 4 cores;
for interactive use start small (one dataset, one seed).

### `GET /validation/runs?kind=&status=`
Response: `{"runs": [{"run_id", "kind", "status", "created_utc", "finished_utc", "datasets", "models", "seeds",
"threshold_method", "progress", "git_commit"}]}` — newest first.

### `GET /validation/runs/{run_id}/status`
```json
{"run_id": "benchmark_v1", "kind": "benchmark", "status": "running",
 "started_utc": "2026-12-17T10:49:32+00:00", "updated_utc": "...", "finished_utc": null,
 "progress": {"done": 170, "total": 442, "unit": "fold x model x seed"},
 "current": "ims_test3/origin40", "last_completed": "ims_test3/origin30_production",
 "error": null, "note": "(only when no process of this API is executing it)"}
```
On failure `status = "failed"` and `error` holds the message.

### `GET /validation/runs/{run_id}`
Response: `{"run_id", "status": Status, "manifest": Manifest|null, "files": [path]}`. `Manifest` holds everything
needed to reproduce the run: `config` (datasets, models, seeds, threshold method and params, hyper-parameter
overrides), `models` (full hyper-parameters used), `threshold`, `features`, `feature_selection`, `scaling`,
`leakage_rules`, `feature_tables_sha256`, `fold_split_sha256` (per `dataset/fold_id`), `git_commit`,
`environment` (python, numpy, pandas, sklearn, torch), `protected_artifacts_unchanged`,
`generalization_runs_unchanged`, `created_utc`, `finished_utc`, `error`.

### `GET /validation/runs/{run_id}/folds?dataset=&model=&fold_id=`
Response: `{"run_id", "folds": [FoldResult]}`.

`FoldResult` = `{"run_id", "dataset", "fold_id", "model", "seed", "label_kind", "status": "completed"|"skipped",
"skip_reason", "caveats": [str], "split_sha256", "n_train", "n_val", "n_test", "n_scored", "n", "n_pos", "n_neg",
"tp", "tn", "fp", "fn", "accuracy", "precision", "recall", "f1", "fpr", "roc_auc", "pr_auc", "undefined_metrics": {},
"threshold", "threshold_method", "threshold_params": {}, "val_alarm_rate", "train_time_s", "inference_time_s",
"inference_ms_per_sample", "fit_info": {}}`. A `skipped` row has no metrics and explains why in `skip_reason`.

### `GET /validation/runs/{run_id}/aggregate?dataset=&model=`
Response: `{"run_id", "aggregation": str, "results": [{"dataset", "model", "label_kind", "n_folds", "seeds",
"metrics": {metric: Aggregate}, "train_time_s": Aggregate, "inference_ms_per_sample": Aggregate,
"pooled_confusion": {"tp", "fp", "fn", "tn", "seed"}, "seed_std_mean": {metric: float|null},
"skipped_folds": [fold_id], "caveats": [str]}]}`

### `GET /validation/runs/{run_id}/confusion?dataset=&model=&fold_id=&seed=` (`dataset`, `model` required)
```json
{"run_id": "...", "dataset": "cwru_normal12k", "model": "lof",
 "rows": "actual (0 normal, 1 anomalous)", "columns": "predicted (0 normal, 1 anomalous)",
 "per_fold": [{"fold_id": "holdout_load0", "seed": 42, "threshold": 1.73,
               "matrix": {"tp": 531, "fp": 0, "fn": 0, "tn": 119}, "layout": [["tn", "fp"], ["fn", "tp"]],
               "n_pos": 531, "n_neg": 119}],
 "pooled_over_folds_by_seed": {"42": {"tp": 2124, "fp": 103, "fn": 1, "tn": 725}}}
```

### `GET /validation/runs/{run_id}/predictions?dataset=&fold_id=&model=&seed=&outcome=&correct=&limit=&offset=`
`dataset` required; `outcome` ∈ `TP|FP|TN|FN`; `correct` boolean; `limit` 1–5000 (default 100).
Response: `{"run_id", "dataset", "total", "offset", "limit", "outcome_counts": {"TP", "FP", "TN", "FN"},
"items": [PredictionRecord]}` (`outcome_counts` and `total` are over the filtered set, before paging).

`PredictionRecord`:
```json
{"run_id": "benchmark_v1", "dataset": "ims_test2", "fold_id": "origin30_production",
 "model": "autoinfra_autoencoder", "seed": 42,
 "sample_id": "ims_test2|ims_test2|B1|ch1|900", "bearing_id": "B1", "source_run": "ims_test2", "seq_index": 900,
 "label": 1, "predicted": 1, "score": 3.12, "threshold": 0.514, "correct": true, "outcome": "TP",
 "fault_type": null}
```
Only scored test samples are stored (training/validation rows, unscored transition snapshots and signal-loss
snapshots are not). `fault_type` is set for CWRU (`normal`, `IR`, `B`, `OR@6`).

### `GET /validation/runs/{run_id}/splits?dataset=`
Response: `{"run_id", "splits": [SplitManifest]}` with per partition `{"n", "sample_ids_sha256", "runs",
"seq_index_range"}` (IMS: per bearing), plus `scored`, `meta`, `description`, `split_sha256`.

### `GET /validation/benchmark/results?run_id=&dataset=`
Default run: the newest `completed` benchmark. Response: `{"run": {run_id, kind, status, created_utc,
finished_utc, git_commit, config, threshold, models, environment, protected_artifacts_unchanged,
generalization_runs_unchanged}, "aggregate": <aggregate response>, "folds": [FoldResult], "source_files": [path]}`.
Display rule for the frontend: show `source_files` / `run_id` next to any headline number.

### `GET /validation/scenarios?version=`
S1–S4 comparison from a saved generalisation run (default: newest). Response: `{"version", "source",
"source_family": "ims_test2", "aggregation", "scenario_definitions": {S: {"title", "tests",
"uses_target_train", "uses_target_val", "trains_new_model", "is_transfer"}}, "families": [{"family",
"label_kind", "note": str|null, "scenarios": {S: {"n_units", "seeds", "metrics": {metric: Aggregate},
"seed_std_mean", "per_unit": [...]}}}]}`. `S4_retrained.is_transfer` is `false`: never label S4 as transfer.

## Stability

Fields may be added; existing fields keep their names and meaning within v1. A breaking change will be agreed
with Members 1 and 3 first and announced in this file.
