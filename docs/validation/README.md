# Model validation, cross-validation and benchmarking

**Question this answers:** *How do we know that the model's readings, anomaly scores and predictions are correct?*

Short answer: every reading the model sees is computed with the production feature formulas (verified to 1e-9
against the production pipeline in `tests/test_generalization.py`); every score is evaluated on data the model
and its threshold never saw, under dataset-specific splits that make leakage structurally impossible; every
prediction is stored per sample with its label, score, threshold and outcome, so any true or false alarm can be
inspected; and the AutoInfra autoencoder is compared, on identical partitions, with six established detectors.
Results are reported as they came out — including where AutoInfra is not the best model.

Code: `ml/validation/`. Results: `outputs/validation/runs/<run_id>/`. Report of the committed run:
[BENCHMARK_REPORT.md](BENCHMARK_REPORT.md). API: [API_CONTRACT.md](API_CONTRACT.md).

## 1. Reproduce

```bash
# full benchmark: 7 datasets x 26 folds x 7 models, seeds 42-44 (about 20 min on 4 CPU cores)
python -m ml.validation.engine --kind benchmark --run-id benchmark_v1 --seeds 42 43 44 --workers 4
python -m ml.validation.report --run-id benchmark_v1 --out docs/validation/BENCHMARK_REPORT.md

# cross-validation of the AutoInfra autoencoder only, on chosen datasets
python -m ml.validation.engine --kind cross_validation --datasets ims_test2 cwru_normal12k --seeds 42

pytest tests/test_validation.py      # 33 tests (synthetic data + committed run checks), ~25 s
```

Inputs are the committed feature tables `outputs/generalization/features/*.csv.gz` (built by
`python -m ml.generalization.extract`; see `docs/datasets/README.md`). A run directory is never overwritten:
choose a new `--run-id`.

## 2. Dataset-specific validation

| Family | Folds | Scheme | Labels |
|---|---|---|---|
| IMS Test 1, Test 2, Test 3, Test 3 (README period) | 3 each | Forward-chaining chronological per bearing: train = first 20 / 30 / 40 % of each bearing's snapshots, val = next 20 %, test = the rest. The 30 % origin is the production protocol (`evaluation/eval_ml.py`) and is identical to `ml/generalization/protocol.py` (tested). | Proxy: last 100 test snapshots of each failed bearing = anomalous; all test snapshots of non-failed bearings = normal; other snapshots of failed bearings are not scored. |
| CWRU 12 kHz, 48 kHz | 4 each | Leave-one-load-out: test = all recordings at load L (normal + faults); val = the normal recording of load (L+1) mod 4; train = the other normal recordings. | Real (seeded faults). |
| FEMTO / PRONOSTIA | 6 | Bearing-level holdout inside each operating condition: one bearing trains (first 30 %) and validates (next 20 %), the other bearing of the same condition is tested over its whole life; both orderings of the three conditions. | Proxy: first 50 % of the test bearing's life = normal, last 10 % = anomalous, rest not scored. |

Overlapping windows of one recording are never split randomly. IMS test periods of different origins overlap
(as in any forward-chaining scheme), so the fold spread on IMS is a sensitivity to the split origin, not a
variance of independent samples.

## 3. Leakage-prevention rules (enforced, and tested)

1. Partitions are fixed per fold before any model sees data; every model of a run uses the same `Fold`
   objects. Each result row carries the fold's `split_sha256` (hash of every sample id with its partition and
   label) and the manifest stores it per fold, so identical splits across models and runs can be verified.
2. **IMS:** per bearing, every training and validation snapshot precedes every test snapshot (no future data
   in fitting). **CWRU:** whole recordings per partition; the test load is never used for fitting; train and
   val use different recordings. **FEMTO:** the test bearing is never used for fitting.
3. Training and validation partitions contain normal data only and carry no labels; only test rows are labelled.
4. **Scalers** (RobustScaler, per bearing for IMS, per fold otherwise) are fitted on training rows only and
   applied unchanged to validation and test (`preprocess.scale_fold`; the engine asserts the fitted row set).
5. **Feature selection:** none — the three production features (RMS, excess kurtosis, peak-to-peak) are fixed
   in advance. Any future selection must go through `preprocess.select_features`, which receives training rows only.
6. **Sequence windows** (LSTM-AE, USAD) are built inside one sequence of one partition; a window never holds a
   future row or a row of another partition.
7. **Thresholds** are chosen from validation scores only (`thresholds.select_threshold` receives nothing else).
   Default: 99th percentile of validation scores — the production rule.
8. **Test labels** are used once, after thresholding, to compute metrics and per-sample records. Nothing is tuned
   on test data. Hyper-parameters are fixed a priori (Section 5), not searched.

`splits.assert_fold_is_leakage_free` checks rules 2-3 structurally for every fold at build time and raises
`LeakageError`; `tests/test_validation.py` injects each kind of violation and checks it is caught, checks that
changing validation/test features leaves the scalers unchanged, and that flipping test labels and changing test
features leaves the threshold unchanged.

## 4. Metrics

Per fold, model and seed: TP, TN, FP, FN, accuracy, precision, recall, F1, false-positive rate, ROC-AUC and
PR-AUC (average precision) of the raw score, number of scored samples and class counts, training time, and
inference time (total and per sample). Rules:

* A metric with a zero denominator (e.g. precision with no predicted positives) or a threshold-free metric on a
  one-class test set is **undefined**: stored as `null`/NaN with the reason in `undefined_metrics`, never as 0.
* Aggregates: average over seeds inside a fold, then mean, sample standard deviation (ddof = 1), min and max over
  folds, with `n_defined` (folds where the metric exists). `seed_std_mean` reports the seed-to-seed spread.
  Pooled confusion matrices sum the folds for the first seed.
* Detection lead time stays in the generalisation study (`ml/generalization/run.py`); it is not recomputed here.

## 5. Models and hyper-parameters

All detectors are fitted on training rows only, score with **higher = more anomalous**, and share the threshold rule.

| Model | Configuration (fixed a priori) | Notes |
|---|---|---|
| AutoInfra Autoencoder | Production architecture 3-6-2-6-3, LeakyReLU 0.1, Adam lr 1e-3, batch 16, ≤150 epochs, early stopping 15 on validation loss, weight decay 1e-5 (`ml/model_config.py`) | Production training loop, retrained per fold (= scenario S4). Production checkpoint never loaded or written. |
| Isolation Forest | 200 trees, max_samples auto | score = −score_samples |
| One-Class SVM | RBF, gamma = scale, nu = 0.05 | deterministic → one run per fold |
| Local Outlier Factor | novelty = True, k = 20 | deterministic → one run per fold |
| Deep SVDD | one-class, bias-free MLP 3-32-16-8, LeakyReLU, Adam 1e-3, batch 64, ≤100 epochs, early stopping 10 | no AE pre-training (simplification of Ruff et al. 2018) |
| LSTM Autoencoder | 1-layer LSTM encoder/decoder, hidden 16, window 10, same optimiser settings | score = window reconstruction MSE |
| USAD | flattened window 10×3, latent 5, 50 epochs, Adam 1e-3, batch 64, alpha = beta = 0.5 | as in the paper: min-max scaling to [0, 1] fitted on training windows, sigmoid decoder outputs |

Input equivalence: every model sees the same three scaled features of the same rows; the sequence models also
see the previous nine snapshots of the same sequence in the same partition. Seeds: 42, 43, 44 for stochastic
models. `GET /validation/models` returns the exact configuration; each run manifest stores the values used.

**Suitability.** A model is skipped on a fold, with the reason stored, when the training partition has fewer
than 20 rows or the validation partition fewer than 2 (none of the real folds). Neural models on partitions under
200 training rows (CWRU 48 kHz: 88-118 rows) run but carry a caveat: expect high variance. Sequence models on
CWRU see ordered windows of one steady-state recording, which carry no degradation trend; their results there
measure separability of the windows, not temporal modelling.

## 6. Generalisation scenarios (S1-S4)

Compared read-only from the saved generalisation run (`outputs/generalization/runs/v1/`, never rewritten) by
`ml/validation/scenarios.py` (`GET /validation/scenarios`):

* **S1 zero-shot** — production IMS Test 2 scaler, model and threshold, no target data at all.
* **S2 target scaling** — scalers refitted on the target's normal training rows; model and threshold unchanged.
* **S3 target threshold** — S2 plus a threshold re-selected on the target's validation rows.
* **S4 retrained** — a new model of the production architecture trained on the target. Within-dataset, **not**
  zero-shot and not transfer; it is the reference for what the architecture achieves with target data.

On IMS Test 2 (the source dataset) S1-S3 are in-domain evaluations, flagged as such in the output.

## 7. Prediction-level verification

Each scored test sample of each model and seed is stored in `predictions/<dataset>.csv.gz` with `sample_id`
(`<family>|<run>|<bearing>|<channel>|<seq_index>`), `dataset`, `fold_id`, `model`, `seed`, `label`,
`predicted`, `score`, `threshold`, `correct` and `outcome` (TP/FP/TN/FN), plus bearing, source run, sequence
index and CWRU fault type. `GET /validation/runs/{id}/predictions?outcome=FP` lists the false alarms; tests check
that the stored outcomes add up to each fold's confusion matrix.

## 8. What the committed benchmark shows (`benchmark_v1`)

Numbers from [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md) (mean over folds; seeds 42-44):

* **AutoInfra's autoencoder is not the best detector on any of the seven datasets by mean ROC-AUC or PR-AUC.**
  Its ROC-AUC rank among the seven models is 6, 6, 7, 2, 7, 5, 6 (IMS 1, 2, 3, 3-README, CWRU 12k, 48k, FEMTO).
  Simple baselines (Isolation Forest, LOF, One-Class SVM) match or beat it at a fraction of the training time.
* Where the task is easy (CWRU, real labels) every model reaches mean ROC-AUC ≥ 0.995 except One-Class SVM on 48 kHz
  (0.884 ± 0.233); the other differences there are at most 0.005 and not meaningful.
* On IMS Test 1-3 all models separate the end-of-life proxy windows well (ROC-AUC 0.91-1.00 apart from USAD on
  Test 1, 0.603), but with the validation-99th-percentile threshold every model also flags 23-46 % of the non-failed
  bearings' test snapshots on IMS Test 2, so precision against the proxy labels is low for all of them.
* On the IMS Test 3 README period no model works (best mean ROC-AUC 0.692); this matches generalisation run v1.
* What this validates about AutoInfra: its scores are computed and thresholded without leakage, they are
  reproducible (rerunning gives identical results; the production-origin fold reproduces generalisation run v1 S4
  exactly), and every alarm can be traced to a sample. It does not show that the autoencoder outperforms
  established detectors — it does not.

## 9. Limitations

* IMS and FEMTO labels are proxies (end-of-life windows), not inspected fault onsets: an alarm on a non-failed
  bearing late in a run is counted as a false positive although it may reflect a real change of the rig. CWRU
  labels are real but the faults are seeded and the recordings short.
* Few folds per family (3-6); IMS folds overlap. No significance tests are claimed; the report gives means, spreads
  and fold-wise win/tie/loss counts only.
* Hyper-parameters are literature-typical defaults, fixed before the run and not tuned per dataset (tuning would need
  a nested validation scheme that the small partitions cannot support). Tuned baselines - or a tuned autoencoder -
  could do better.
* USAD is unstable on some folds (e.g. mean ROC-AUC 0.174 on IMS Test 3 README, ±0.352 across FEMTO folds); its
  adversarial score can invert. It is reported as measured, not re-tuned on test results.
* Lead time (hours of warning before the end of a run) is evaluated in the generalisation study, not here.
