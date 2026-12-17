"""
Scientific validation and benchmarking of the AutoInfra anomaly detector.

Answers "how do we know the model's readings, anomaly scores and predictions are correct?" with
leakage-safe, dataset-specific cross-validation, prediction-level records and a fair benchmark
against six established detectors. Everything here only *reads* the production model, the
feature tables and the saved generalisation runs; results go to outputs/validation/runs/<run_id>/.

  splits.py     dataset-specific folds (IMS forward-chaining, CWRU leave-one-load-out, FEMTO
                bearing holdout) + split manifests + structural leakage checks
  preprocess.py train-only scaling and sequence windows (no cross-partition context)
  thresholds.py validation-only threshold selection
  metrics.py    fold metrics with explicit handling of undefined values, mean +/- std aggregation
  models.py     AutoInfra autoencoder (retrained per fold) + Isolation Forest, One-Class SVM, LOF
                (novelty), Deep SVDD, LSTM autoencoder, USAD; one score orientation (higher = more
                anomalous)
  engine.py     runs folds x models x seeds, writes fold metrics, aggregates and per-sample records
  store.py      read access to stored runs (used by the API)
  scenarios.py  S1-S4 generalisation scenario comparison from the saved generalisation runs
  report.py     Markdown report of a run

Methodology: docs/validation/README.md. API contract: docs/validation/API_CONTRACT.md.
"""
