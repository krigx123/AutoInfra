# Validation Centre: proposed API contract (frontend ↔ cross-validation backend)

Status: **proposal from the frontend (Member 3), to be agreed with Member 2 before final integration.**
The frontend service layer is `web/lib/validation.ts`; its TypeScript types are the source of this
document. Nothing on the backend is implemented by the frontend.

Conventions

* JSON, read-only `GET`s, permission `evaluation:read` (same as `/datasets`).
* Every metric may be `null` when it was not computed (one class in a fold, scores not saved, run not
  finished). The UI shows "not available"; it never substitutes 0.
* `split_signature`: a stable hash of the fold assignment (sample id → fold). Two results are comparable
  only when dataset, protocol name and split signature are all equal. The UI never ranks across groups.
* `404` = endpoint or object does not exist; the UI then says "not connected" / "not found".
* Times are ISO 8601 UTC.

## `GET /validation/runs`

```json
{ "runs": [ {
  "run_id": "cv-ims_test2-ae-2026-12-18",
  "status": "queued | running | completed | failed",
  "dataset": "ims_test2", "dataset_label": "IMS Test 2", "label_kind": "proxy | real",
  "model": "AutoInfra Autoencoder",
  "protocol": { "name": "grouped_kfold", "description": "dataset-specific text", "n_folds": 5, "split_signature": "sha256:…" },
  "created_utc": "…", "finished_utc": "… | null", "n_samples": 1000, "results_available": true, "error": null
} ] }
```

## `GET /validation/runs/{run_id}`

```json
{
  "run": { "…": "as above" },
  "aggregate": { "precision": {"mean": 0.8, "std": 0.05}, "recall": {…}, "f1": {…}, "fpr": {…}, "roc_auc": {…}, "pr_auc": {…} },
  "folds": [ { "fold": 0, "n_samples": 200, "n_pos": 40, "n_neg": 160, "threshold": 0.59,
               "metrics": { "precision": 0.8, "recall": 0.7, "f1": 0.75, "fpr": 0.03, "roc_auc": 0.9, "pr_auc": null },
               "confusion": { "tp": 28, "fp": 5, "fn": 12, "tn": 155 } } ],
  "confusion": { "tp": 140, "fp": 25, "fn": 60, "tn": 775 },
  "class_distribution": { "positive": 200, "negative": 800 },
  "source_files": ["outputs/validation/…/summary.json"]
}
```

`std` is the sample standard deviation over folds (`null` with one fold). The UI also recomputes mean ± SD
from `folds` for the table footer.

## `GET /validation/runs/{run_id}/predictions?outcome=TP|TN|FP|FN&fold=&offset=0&limit=50`

```json
{ "total": 140, "offset": 0, "limit": 50,
  "counts": { "TP": 140, "TN": 775, "FP": 25, "FN": 60 },
  "items": [ { "sample_id": "ims_test2/B1/0712", "fold": 3, "ground_truth": 1, "prediction": 1,
               "score": 1.83, "threshold": 0.59, "outcome": "TP", "correct": true, "details": null } ] }
```

`counts` are for the current `fold` filter, before the `outcome` filter (the UI shows them on the filter
buttons). `limit` ≤ 200.

## `GET /validation/runs/{run_id}/predictions/{sample_id}`

One item as above; `details` is a free object (e.g. timestamp, recording, per-feature errors). Optional:
if absent (404) the UI says the backend gives no details.

## `GET /validation/benchmarks?dataset=`

```json
{ "groups": [ {
  "dataset": "ims_test2",
  "protocol": { "name": "grouped_kfold", "description": "…", "n_folds": 5, "split_signature": "sha256:…" },
  "results": [ { "model": "Isolation Forest", "status": "available | not_run | failed",
                 "metrics": { "precision": …, "recall": …, "f1": …, "fpr": …, "roc_auc": …, "pr_auc": … } | null,
                 "n_folds": 5, "note": null } ]
} ] }
```

Model names, in display order: AutoInfra Autoencoder, Isolation Forest, One-Class SVM, Local Outlier
Factor, Deep SVDD, LSTM Autoencoder, USAD. A model missing from a group is listed as "no entry".

## Generalization scenarios

Not part of this contract: the Validation Centre reads S1_zero_shot … S4_retrained from the existing
`GET /datasets/results` (`api/datasets_router.py`).

## Mock data (development only)

`web/lib/validationMock.ts`. Used only when the web server runs with `AUTOINFRA_VALIDATION_MOCK=1` **and**
the endpoint answers 404 or the API is down. Every id starts `MOCK-`, every payload carries
`"source": "mock"`, and every screen shows "Mock development data: these are not results". Remove the
flag (default) once the backend is live.
