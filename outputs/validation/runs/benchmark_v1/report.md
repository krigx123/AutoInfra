# AutoInfra model validation and benchmark report — run `benchmark_v1`

Generated from `outputs/validation/runs/benchmark_v1/` (git commit `dcdbd2a79a`, created 2026-12-17T10:59:38+00:00, finished 2026-12-17T11:05:34+00:00). Every number below is read from that run's `aggregate.json` / `fold_metrics.csv`; per-sample records are in `predictions/<dataset>.csv.gz`. Methodology: [README.md](README.md). API: [API_CONTRACT.md](API_CONTRACT.md).

## Set-up

* Kind: **benchmark**; datasets: IMS Test 1, IMS Test 2, IMS Test 3, IMS Test 3 (README period), CWRU 12 kHz, CWRU 48 kHz, FEMTO / PRONOSTIA.
* Models: AutoInfra Autoencoder (production architecture), Isolation Forest, One-Class SVM, Local Outlier Factor (novelty), Deep SVDD (one-class), LSTM Autoencoder, USAD.
* Seeds (stochastic models): [42, 43, 44]; deterministic models (One-Class SVM, LOF) run once.
* Threshold: threshold = q-th percentile of validation (normal) scores; default q = 99, as in production — selected on the validation partition only.
* Inputs: rms, kurtosis, peak_to_peak (fixed; no feature selection); RobustScaler per scaler group, fitted on training rows only.
* Production artefacts unchanged during the run: **True**; saved generalisation runs unchanged: **True**.
* Environment: Python 3.13.18, torch 2.15.0+cu132, scikit-learn 1.10.0.

Aggregation: metrics are averaged over seeds inside each fold, then mean ± sample standard deviation over folds. `[k/n folds]` means the metric was undefined on n−k folds (e.g. no predicted positives → precision undefined); undefined values are excluded, never replaced by 0. IMS folds are forward-chaining origins whose test periods overlap, so their spread is not that of independent samples. Labels are real for CWRU and proxy (end-of-life windows) for IMS and FEMTO.

## Results per dataset

### IMS Test 1 — 3 folds, proxy labels

| Model | Precision | Recall | F1 | FPR | ROC-AUC | PR-AUC | Train s | Inference ms/sample |
|---|---|---|---|---|---|---|---|---|
| AutoInfra Autoencoder (production architecture) **(AutoInfra)** | 0.813 ± 0.046 | 0.729 ± 0.166 | 0.761 ± 0.112 | 0.015 ± 0.001 | 0.943 ± 0.075 | 0.828 ± 0.139 | 8.26 | 0.0001 |
| Isolation Forest | 0.977 ± 0.041 | 0.519 ± 0.049 | 0.674 ± 0.030 | 0.001 ± 0.002 | 0.996 ± 0.002 | 0.956 ± 0.024 | 0.14 | 0.0070 |
| One-Class SVM | 0.846 ± 0.014 | 0.995 ± 0.005 | 0.914 ± 0.007 | 0.018 ± 0.005 | 0.995 ± 0.002 | 0.937 ± 0.013 | 0.01 | 0.0027 |
| Local Outlier Factor (novelty) | 0.691 ± 0.151 | 0.985 ± 0.015 | 0.805 ± 0.107 | 0.052 ± 0.049 | 0.993 ± 0.001 | 0.921 ± 0.012 | 0.01 | 0.0035 |
| Deep SVDD (one-class) | 0.828 ± 0.087 | 0.919 ± 0.118 | 0.861 ± 0.056 | 0.019 ± 0.009 | 0.995 ± 0.001 | 0.948 ± 0.017 | 0.50 | 0.0001 |
| LSTM Autoencoder | 0.904 ± 0.068 | 0.854 ± 0.253 | 0.857 ± 0.123 | 0.011 ± 0.009 | 0.994 ± 0.001 | 0.940 ± 0.002 | 8.70 | 0.0035 |
| USAD | 1.000 ± 0.000 | 0.481 ± 0.040 | 0.648 ± 0.037 | 0.000 ± 0.000 | 0.603 ± 0.134 | 0.565 ± 0.084 | 4.61 | 0.0005 |

Pooled confusion matrix over folds (first seed): AutoInfra Autoencoder (production architecture): TP 421, FP 104, FN 179, TN 6366; Isolation Forest: TP 310, FP 7, FN 290, TN 6463; One-Class SVM: TP 597, FP 109, FN 3, TN 6361; Local Outlier Factor (novelty): TP 591, FP 299, FN 9, TN 6171; Deep SVDD (one-class): TP 598, FP 119, FN 2, TN 6351; LSTM Autoencoder: TP 522, FP 64, FN 78, TN 6406; USAD: TP 291, FP 0, FN 309, TN 6470.

* highest mean ROC-AUC: Isolation Forest (0.996); AutoInfra 0.943, rank 6 of 7
* highest mean PR-AUC: Isolation Forest (0.956); AutoInfra 0.828, rank 6 of 7
* highest mean F1: One-Class SVM (0.914); AutoInfra 0.761, rank 5 of 7
* AutoInfra vs each baseline, folds won / tied (±0.005) / lost: Isolation Forest ROC-AUC 0/1/2, F1 2/0/1; One-Class SVM ROC-AUC 0/0/3, F1 0/0/3; Local Outlier Factor (novelty) ROC-AUC 0/1/2, F1 1/0/2; Deep SVDD (one-class) ROC-AUC 0/1/2, F1 0/0/3; LSTM Autoencoder ROC-AUC 0/1/2, F1 1/0/2; USAD ROC-AUC 3/0/0, F1 2/0/1.

### IMS Test 2 — 3 folds, proxy labels

| Model | Precision | Recall | F1 | FPR | ROC-AUC | PR-AUC | Train s | Inference ms/sample |
|---|---|---|---|---|---|---|---|---|
| AutoInfra Autoencoder (production architecture) **(AutoInfra)** | 0.175 ± 0.042 | 0.991 ± 0.008 | 0.296 ± 0.059 | 0.330 ± 0.035 | 0.969 ± 0.008 | 0.693 ± 0.019 | 5.39 | 0.0001 |
| Isolation Forest | 0.230 ± 0.024 | 1.000 ± 0.000 | 0.374 ± 0.031 | 0.232 ± 0.020 | 0.986 ± 0.005 | 0.804 ± 0.016 | 0.13 | 0.0085 |
| One-Class SVM | 0.164 ± 0.048 | 1.000 ± 0.000 | 0.281 ± 0.069 | 0.362 ± 0.052 | 0.907 ± 0.024 | 0.274 ± 0.010 | 0.00 | 0.0014 |
| Local Outlier Factor (novelty) | 0.161 ± 0.042 | 1.000 ± 0.000 | 0.276 ± 0.061 | 0.369 ± 0.047 | 0.977 ± 0.001 | 0.711 ± 0.046 | 0.00 | 0.0033 |
| Deep SVDD (one-class) | 0.163 ± 0.048 | 1.000 ± 0.000 | 0.278 ± 0.070 | 0.367 ± 0.056 | 0.982 ± 0.001 | 0.748 ± 0.043 | 0.14 | 0.0001 |
| LSTM Autoencoder | 0.167 ± 0.041 | 1.000 ± 0.000 | 0.285 ± 0.059 | 0.351 ± 0.039 | 0.988 ± 0.001 | 0.810 ± 0.038 | 4.28 | 0.0036 |
| USAD | 0.142 ± 0.065 | 1.000 ± 0.000 | 0.245 ± 0.097 | 0.458 ± 0.142 | 0.987 ± 0.001 | 0.803 ± 0.038 | 2.18 | 0.0006 |

Pooled confusion matrix over folds (first seed): AutoInfra Autoencoder (production architecture): TP 292, FP 1366, FN 8, TN 3047; Isolation Forest: TP 300, FP 1010, FN 0, TN 3403; One-Class SVM: TP 300, FP 1617, FN 0, TN 2796; Local Outlier Factor (novelty): TP 300, FP 1643, FN 0, TN 2770; Deep SVDD (one-class): TP 300, FP 1665, FN 0, TN 2748; LSTM Autoencoder: TP 300, FP 1554, FN 0, TN 2859; USAD: TP 300, FP 2077, FN 0, TN 2336.

* highest mean ROC-AUC: LSTM Autoencoder (0.988); AutoInfra 0.969, rank 6 of 7
* highest mean PR-AUC: LSTM Autoencoder (0.810); AutoInfra 0.693, rank 6 of 7
* highest mean F1: Isolation Forest (0.374); AutoInfra 0.296, rank 2 of 7
* AutoInfra vs each baseline, folds won / tied (±0.005) / lost: Isolation Forest ROC-AUC 0/0/3, F1 0/0/3; One-Class SVM ROC-AUC 3/0/0, F1 2/1/0; Local Outlier Factor (novelty) ROC-AUC 0/1/2, F1 3/0/0; Deep SVDD (one-class) ROC-AUC 0/1/2, F1 3/0/0; LSTM Autoencoder ROC-AUC 0/0/3, F1 3/0/0; USAD ROC-AUC 0/0/3, F1 3/0/0.

### IMS Test 3 — 3 folds, proxy labels

| Model | Precision | Recall | F1 | FPR | ROC-AUC | PR-AUC | Train s | Inference ms/sample |
|---|---|---|---|---|---|---|---|---|
| AutoInfra Autoencoder (production architecture) **(AutoInfra)** | 0.190 ± 0.083 | 0.933 ± 0.115 | 0.306 ± 0.101 | 0.048 ± 0.019 | 0.988 ± 0.016 | 0.677 ± 0.104 | 13.66 | 0.0001 |
| Isolation Forest | 0.131 ± 0.020 | 1.000 ± 0.000 | 0.231 ± 0.031 | 0.072 ± 0.008 | 0.992 ± 0.001 | 0.602 ± 0.050 | 0.16 | 0.0071 |
| One-Class SVM | 0.155 ± 0.013 | 1.000 ± 0.000 | 0.269 ± 0.019 | 0.060 ± 0.018 | 0.989 ± 0.002 | 0.332 ± 0.084 | 0.10 | 0.0074 |
| Local Outlier Factor (novelty) | 0.163 ± 0.009 | 1.000 ± 0.000 | 0.280 ± 0.014 | 0.055 ± 0.008 | 0.997 ± 0.001 | 0.696 ± 0.159 | 0.03 | 0.0036 |
| Deep SVDD (one-class) | 0.156 ± 0.004 | 1.000 ± 0.000 | 0.270 ± 0.005 | 0.059 ± 0.013 | 0.997 ± 0.001 | 0.713 ± 0.140 | 0.74 | 0.0001 |
| LSTM Autoencoder | 0.181 ± 0.015 | 1.000 ± 0.000 | 0.306 ± 0.021 | 0.049 ± 0.005 | 0.998 ± 0.001 | 0.773 ± 0.121 | 24.47 | 0.0031 |
| USAD | 0.204 ± 0.124 | 1.000 ± 0.000 | 0.327 ± 0.178 | 0.062 ± 0.050 | 0.998 ± 0.001 | 0.768 ± 0.123 | 14.51 | 0.0005 |

Pooled confusion matrix over folds (first seed): AutoInfra Autoencoder (production architecture): TP 291, FP 1398, FN 9, TN 27054; Isolation Forest: TP 300, FP 2067, FN 0, TN 26385; One-Class SVM: TP 300, FP 1640, FN 0, TN 26812; Local Outlier Factor (novelty): TP 300, FP 1544, FN 0, TN 26908; Deep SVDD (one-class): TP 300, FP 1660, FN 0, TN 26792; LSTM Autoencoder: TP 300, FP 1334, FN 0, TN 27118; USAD: TP 300, FP 2002, FN 0, TN 26450.

* highest mean ROC-AUC: LSTM Autoencoder (0.998); AutoInfra 0.988, rank 7 of 7
* highest mean PR-AUC: LSTM Autoencoder (0.773); AutoInfra 0.677, rank 5 of 7
* highest mean F1: USAD (0.327); AutoInfra 0.306, rank 3 of 7
* AutoInfra vs each baseline, folds won / tied (±0.005) / lost: Isolation Forest ROC-AUC 1/1/1, F1 3/0/0; One-Class SVM ROC-AUC 2/0/1, F1 1/1/1; Local Outlier Factor (novelty) ROC-AUC 0/2/1, F1 1/0/2; Deep SVDD (one-class) ROC-AUC 0/2/1, F1 2/0/1; LSTM Autoencoder ROC-AUC 0/2/1, F1 1/0/2; USAD ROC-AUC 0/2/1, F1 2/0/1.

### IMS Test 3 (README period) — 3 folds, proxy labels

| Model | Precision | Recall | F1 | FPR | ROC-AUC | PR-AUC | Train s | Inference ms/sample |
|---|---|---|---|---|---|---|---|---|
| AutoInfra Autoencoder (production architecture) **(AutoInfra)** | 0.021 ± 0.018 | 0.057 ± 0.015 | 0.025 ± 0.016 | 0.102 ± 0.092 | 0.473 ± 0.056 | 0.017 ± 0.007 | 13.96 | 0.0001 |
| Isolation Forest | 0.004 ± 0.006 | 0.011 ± 0.002 | 0.004 ± 0.005 | 0.158 ± 0.123 | 0.384 ± 0.045 | 0.020 ± 0.001 | 0.14 | 0.0072 |
| One-Class SVM | 0.000 ± 0.000 | 0.010 ± 0.010 | 0.001 ± 0.001 | 0.181 ± 0.160 | 0.408 ± 0.062 | 0.014 ± 0.006 | 0.06 | 0.0070 |
| Local Outlier Factor (novelty) | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.105 ± 0.096 | 0.355 ± 0.056 | 0.011 ± 0.003 | 0.03 | 0.0040 |
| Deep SVDD (one-class) | 0.038 ± 0.064 | 0.013 ± 0.007 | 0.005 ± 0.006 | 0.167 ± 0.150 | 0.275 ± 0.028 | 0.010 ± 0.003 | 0.58 | 0.0001 |
| LSTM Autoencoder | 0.007 ± 0.012 | 0.013 ± 0.023 | 0.009 ± 0.016 | 0.013 ± 0.012 | 0.692 ± 0.019 | 0.024 ± 0.007 | 18.00 | 0.0028 |
| USAD | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.113 ± 0.097 | 0.174 ± 0.068 | 0.009 ± 0.003 | 10.07 | 0.0005 |

Pooled confusion matrix over folds (first seed): AutoInfra Autoencoder (production architecture): TP 17, FP 1980, FN 283, TN 18039; Isolation Forest: TP 3, FP 3548, FN 297, TN 16471; One-Class SVM: TP 3, FP 4031, FN 297, TN 15988; Local Outlier Factor (novelty): TP 0, FP 2358, FN 300, TN 17661; Deep SVDD (one-class): TP 3, FP 3776, FN 297, TN 16243; LSTM Autoencoder: TP 4, FP 237, FN 296, TN 19782; USAD: TP 0, FP 2576, FN 300, TN 17443.

* highest mean ROC-AUC: LSTM Autoencoder (0.692); AutoInfra 0.473, rank 2 of 7
* highest mean PR-AUC: LSTM Autoencoder (0.024); AutoInfra 0.017, rank 3 of 7
* highest mean F1: AutoInfra Autoencoder (production architecture) (0.025); AutoInfra 0.025, rank 1 of 7
* **No model separates the classes well here** (best mean ROC-AUC 0.692 < 0.75); the rankings above carry no practical meaning for this dataset.
* AutoInfra vs each baseline, folds won / tied (±0.005) / lost: Isolation Forest ROC-AUC 3/0/0, F1 3/0/0; One-Class SVM ROC-AUC 3/0/0, F1 3/0/0; Local Outlier Factor (novelty) ROC-AUC 3/0/0, F1 3/0/0; Deep SVDD (one-class) ROC-AUC 3/0/0, F1 3/0/0; LSTM Autoencoder ROC-AUC 0/0/3, F1 2/0/1; USAD ROC-AUC 3/0/0, F1 3/0/0.

### CWRU 12 kHz — 4 folds, real labels

| Model | Precision | Recall | F1 | FPR | ROC-AUC | PR-AUC | Train s | Inference ms/sample |
|---|---|---|---|---|---|---|---|---|
| AutoInfra Autoencoder (production architecture) **(AutoInfra)** | 0.975 ± 0.035 | 0.968 ± 0.028 | 0.970 ± 0.015 | 0.110 ± 0.185 | 0.996 ± 0.003 | 0.999 ± 0.001 | 2.17 | 0.0003 |
| Isolation Forest | 0.977 ± 0.039 | 1.000 ± 0.001 | 0.988 ± 0.020 | 0.106 ± 0.194 | 1.000 ± 0.001 | 1.000 ± 0.000 | 0.14 | 0.0131 |
| One-Class SVM | 0.961 ± 0.072 | 1.000 ± 0.000 | 0.979 ± 0.039 | 0.196 ± 0.379 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.00 | 0.0008 |
| Local Outlier Factor (novelty) | 0.959 ± 0.077 | 1.000 ± 0.001 | 0.978 ± 0.042 | 0.212 ± 0.413 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.00 | 0.0028 |
| Deep SVDD (one-class) | 0.959 ± 0.068 | 1.000 ± 0.000 | 0.978 ± 0.037 | 0.197 ± 0.365 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.16 | 0.0002 |
| LSTM Autoencoder | 0.956 ± 0.082 | 1.000 ± 0.000 | 0.976 ± 0.045 | 0.228 ± 0.444 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.40 | 0.0033 |
| USAD | 0.902 ± 0.114 | 1.000 ± 0.000 | 0.946 ± 0.063 | 0.397 ± 0.485 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.83 | 0.0008 |

Pooled confusion matrix over folds (first seed): AutoInfra Autoencoder (production architecture): TP 2069, FP 16, FN 56, TN 812; Isolation Forest: TP 2124, FP 54, FN 1, TN 774; One-Class SVM: TP 2125, FP 96, FN 0, TN 732; Local Outlier Factor (novelty): TP 2124, FP 103, FN 1, TN 725; Deep SVDD (one-class): TP 2125, FP 103, FN 0, TN 725; LSTM Autoencoder: TP 2125, FP 108, FN 0, TN 720; USAD: TP 2125, FP 263, FN 0, TN 565.

* highest mean ROC-AUC: USAD (1.000); AutoInfra 0.996, rank 7 of 7
* highest mean PR-AUC: USAD (1.000); AutoInfra 0.999, rank 7 of 7
* highest mean F1: Isolation Forest (0.988); AutoInfra 0.970, rank 6 of 7
* AutoInfra vs each baseline, folds won / tied (±0.005) / lost: Isolation Forest ROC-AUC 0/2/2, F1 0/1/3; One-Class SVM ROC-AUC 0/2/2, F1 1/0/3; Local Outlier Factor (novelty) ROC-AUC 0/3/1, F1 1/0/3; Deep SVDD (one-class) ROC-AUC 0/2/2, F1 1/1/2; LSTM Autoencoder ROC-AUC 0/2/2, F1 1/0/3; USAD ROC-AUC 0/2/2, F1 2/0/2.

### CWRU 48 kHz — 4 folds, real labels

| Model | Precision | Recall | F1 | FPR | ROC-AUC | PR-AUC | Train s | Inference ms/sample |
|---|---|---|---|---|---|---|---|---|
| AutoInfra Autoencoder (production architecture) **(AutoInfra)** | 0.984 ± 0.024 | 0.991 ± 0.012 | 0.987 ± 0.011 | 0.282 ± 0.482 | 0.998 ± 0.002 | 1.000 ± 0.000 | 0.59 | 0.0004 |
| Isolation Forest | 0.999 ± 0.002 | 0.949 ± 0.099 | 0.971 ± 0.055 | 0.010 ± 0.016 | 0.995 ± 0.006 | 0.999 ± 0.001 | 0.12 | 0.0158 |
| One-Class SVM | 0.986 ± 0.025 | 1.000 ± 0.000 | 0.993 ± 0.013 | 0.258 ± 0.495 | 0.884 ± 0.233 | 0.988 ± 0.024 | 0.00 | 0.0006 |
| Local Outlier Factor (novelty) | 0.986 ± 0.025 | 1.000 ± 0.000 | 0.993 ± 0.013 | 0.263 ± 0.492 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.00 | 0.0020 |
| Deep SVDD (one-class) | 0.987 ± 0.025 | 1.000 ± 0.000 | 0.993 ± 0.013 | 0.251 ± 0.491 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.03 | 0.0002 |
| LSTM Autoencoder | 0.982 ± 0.024 | 1.000 ± 0.000 | 0.991 ± 0.013 | 0.297 ± 0.477 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.13 | 0.0038 |
| USAD | 0.987 ± 0.026 | 1.000 ± 0.000 | 0.993 ± 0.013 | 0.250 ± 0.500 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.26 | 0.0010 |

Pooled confusion matrix over folds (first seed): AutoInfra Autoencoder (production architecture): TP 2092, FP 32, FN 33, TN 174; Isolation Forest: TP 2017, FP 3, FN 108, TN 203; One-Class SVM: TP 2125, FP 31, FN 0, TN 175; Local Outlier Factor (novelty): TP 2125, FP 32, FN 0, TN 174; Deep SVDD (one-class): TP 2125, FP 29, FN 0, TN 177; LSTM Autoencoder: TP 2125, FP 40, FN 0, TN 166; USAD: TP 2125, FP 29, FN 0, TN 177.

* highest mean ROC-AUC: USAD (1.000); AutoInfra 0.998, rank 5 of 7
* highest mean PR-AUC: USAD (1.000); AutoInfra 1.000, rank 5 of 7
* highest mean F1: USAD (0.993); AutoInfra 0.987, rank 6 of 7
* AutoInfra vs each baseline, folds won / tied (±0.005) / lost: Isolation Forest ROC-AUC 1/3/0, F1 1/1/2; One-Class SVM ROC-AUC 1/3/0, F1 0/2/2; Local Outlier Factor (novelty) ROC-AUC 0/4/0, F1 0/2/2; Deep SVDD (one-class) ROC-AUC 0/4/0, F1 0/2/2; LSTM Autoencoder ROC-AUC 0/4/0, F1 0/3/1; USAD ROC-AUC 0/4/0, F1 0/2/2.
* Caveats: small training partition (118 rows) for a neural model, expect high variance; small training partition (88 rows) for a neural model, expect high variance.

### FEMTO / PRONOSTIA — 6 folds, proxy labels

| Model | Precision | Recall | F1 | FPR | ROC-AUC | PR-AUC | Train s | Inference ms/sample |
|---|---|---|---|---|---|---|---|---|
| AutoInfra Autoencoder (production architecture) **(AutoInfra)** | 0.638 ± 0.297 | 0.593 ± 0.309 | 0.538 ± 0.234 | 0.141 ± 0.187 | 0.782 ± 0.123 | 0.583 ± 0.244 | 1.68 | 0.0002 |
| Isolation Forest | 0.780 ± 0.229 [5/6 folds] | 0.502 ± 0.314 | 0.627 ± 0.086 [5/6 folds] | 0.060 ± 0.117 | 0.875 ± 0.069 | 0.695 ± 0.221 | 0.14 | 0.0118 |
| One-Class SVM | 0.728 ± 0.314 | 0.671 ± 0.270 | 0.629 ± 0.213 | 0.114 ± 0.166 | 0.841 ± 0.103 | 0.617 ± 0.281 | 0.00 | 0.0007 |
| Local Outlier Factor (novelty) | 0.707 ± 0.327 | 0.716 ± 0.223 | 0.654 ± 0.212 | 0.130 ± 0.181 | 0.872 ± 0.087 | 0.711 ± 0.238 | 0.00 | 0.0022 |
| Deep SVDD (one-class) | 0.692 ± 0.274 | 0.564 ± 0.291 | 0.543 ± 0.239 | 0.104 ± 0.129 | 0.803 ± 0.102 | 0.627 ± 0.209 | 0.13 | 0.0002 |
| LSTM Autoencoder | 0.678 ± 0.347 | 0.805 ± 0.236 | 0.643 ± 0.239 | 0.230 ± 0.339 | 0.805 ± 0.304 | 0.728 ± 0.336 | 1.06 | 0.0038 |
| USAD | 0.611 ± 0.418 | 0.697 ± 0.340 | 0.615 ± 0.359 | 0.197 ± 0.248 | 0.736 ± 0.352 | 0.740 ± 0.309 | 0.91 | 0.0007 |

Pooled confusion matrix over folds (first seed): AutoInfra Autoencoder (production architecture): TP 513, FP 441, FN 244, TN 3323; Isolation Forest: TP 275, FP 157, FN 482, TN 3607; One-Class SVM: TP 555, FP 305, FN 202, TN 3459; Local Outlier Factor (novelty): TP 594, FP 363, FN 163, TN 3401; Deep SVDD (one-class): TP 462, FP 280, FN 295, TN 3484; LSTM Autoencoder: TP 618, FP 592, FN 139, TN 3172; USAD: TP 583, FP 524, FN 174, TN 3240.

* highest mean ROC-AUC: Isolation Forest (0.875); AutoInfra 0.782, rank 6 of 7
* highest mean PR-AUC: USAD (0.740); AutoInfra 0.583, rank 7 of 7
* highest mean F1: Local Outlier Factor (novelty) (0.654); AutoInfra 0.538, rank 7 of 7
* AutoInfra vs each baseline, folds won / tied (±0.005) / lost: Isolation Forest ROC-AUC 0/2/4, F1 0/0/5; One-Class SVM ROC-AUC 1/1/4, F1 0/1/5; Local Outlier Factor (novelty) ROC-AUC 0/2/4, F1 0/1/5; Deep SVDD (one-class) ROC-AUC 2/2/2, F1 3/0/3; LSTM Autoencoder ROC-AUC 2/1/3, F1 1/0/5; USAD ROC-AUC 2/1/3, F1 2/0/4.
* Caveats: small training partition (154 rows) for a neural model, expect high variance.

## Overall reading

* ROC-AUC: AutoInfra's rank among 7 models per dataset = [6, 6, 7, 2, 7, 5, 6] (1 = best mean; datasets in the order ['ims_test1', 'ims_test2', 'ims_test3', 'ims_test3_readme', 'cwru_normal12k', 'cwru_normal48k', 'femto']); best on 0 of 7 datasets.
* PR-AUC: AutoInfra's rank among 7 models per dataset = [6, 6, 5, 3, 7, 5, 7] (1 = best mean; datasets in the order ['ims_test1', 'ims_test2', 'ims_test3', 'ims_test3_readme', 'cwru_normal12k', 'cwru_normal48k', 'femto']); best on 0 of 7 datasets.
* F1: AutoInfra's rank among 7 models per dataset = [5, 2, 3, 1, 6, 6, 7] (1 = best mean; datasets in the order ['ims_test1', 'ims_test2', 'ims_test3', 'ims_test3_readme', 'cwru_normal12k', 'cwru_normal48k', 'femto']); best on 1 of 7 datasets.
* These ranks compare means only. Where fold standard deviations overlap, or the number of folds is small (IMS: 3 overlapping origins), the ranking is not a statistically supported superiority claim, and this report makes none.

## Generalisation scenarios S1–S4 (saved run `v1`)

Read-only from `outputs/generalization/runs/v1/metrics_per_unit.csv`; the production model was trained on IMS Test 2.

* **S1_zero_shot — Zero-shot transfer.** Does the production model work on a new machine with NO target data? IMS Test 2 scaler, model and threshold are applied unchanged.
* **S2_target_scaling — Target scaling.** Is a recalibration of the input scale enough? RobustScalers are refitted on the target's training (normal) rows; model and threshold stay those of IMS Test 2.
* **S3_target_threshold — Target scaling + target threshold.** S2 plus a threshold re-selected as the 99th percentile of the production model's errors on the target's validation (normal) rows. The model weights are still those of IMS Test 2.
* **S4_retrained — Retrained on the target (within-dataset).** Upper reference: a new autoencoder with the production architecture is trained on the target's training rows (early-stopped and thresholded on its validation rows). This is NOT zero-shot transfer and not transfer at all - it measures what the architecture achieves with target data.

| Dataset | Scenario | Units | F1 | FPR | ROC-AUC | PR-AUC |
|---|---|---|---|---|---|---|
| IMS Test 1 | S1_zero_shot | 1 | 0.333 (1 fold) | 0.000 (1 fold) | 0.785 (1 fold) | 0.563 (1 fold) |
| IMS Test 1 | S2_target_scaling | 1 | 0.849 (1 fold) | 0.017 (1 fold) | 0.989 (1 fold) | 0.925 (1 fold) |
| IMS Test 1 | S3_target_threshold | 1 | 0.649 (1 fold) | 0.001 (1 fold) | 0.989 (1 fold) | 0.925 (1 fold) |
| IMS Test 1 | S4_retrained | 1 | 0.693 (1 fold) | 0.017 (1 fold) | 0.905 (1 fold) | 0.753 (1 fold) |
| IMS Test 2 | S1_zero_shot | 1 | 0.307 (1 fold) | 0.018 (1 fold) | 0.709 (1 fold) | 0.327 (1 fold) |
| IMS Test 2 | S2_target_scaling | 1 | 0.556 (1 fold) | 0.109 (1 fold) | 0.987 (1 fold) | 0.809 (1 fold) |
| IMS Test 2 | S3_target_threshold | 1 | 0.556 (1 fold) | 0.109 (1 fold) | 0.987 (1 fold) | 0.809 (1 fold) |
| IMS Test 2 | S4_retrained | 1 | 0.268 (1 fold) | 0.370 (1 fold) | 0.968 (1 fold) | 0.689 (1 fold) |
| IMS Test 3 | S1_zero_shot | 1 | 0.596 (1 fold) | 0.003 (1 fold) | 0.991 (1 fold) | 0.692 (1 fold) |
| IMS Test 3 | S2_target_scaling | 1 | 0.229 (1 fold) | 0.071 (1 fold) | 0.997 (1 fold) | 0.689 (1 fold) |
| IMS Test 3 | S3_target_threshold | 1 | 0.281 (1 fold) | 0.054 (1 fold) | 0.997 (1 fold) | 0.689 (1 fold) |
| IMS Test 3 | S4_retrained | 1 | 0.272 (1 fold) | 0.057 (1 fold) | 0.998 (1 fold) | 0.814 (1 fold) |
| IMS Test 3 (README period) | S1_zero_shot | 1 | 0.000 (1 fold) | 0.000 (1 fold) | 0.365 (1 fold) | 0.011 (1 fold) |
| IMS Test 3 (README period) | S2_target_scaling | 1 | 0.014 (1 fold) | 0.027 (1 fold) | 0.517 (1 fold) | 0.015 (1 fold) |
| IMS Test 3 (README period) | S3_target_threshold | 1 | 0.022 (1 fold) | 0.052 (1 fold) | 0.517 (1 fold) | 0.015 (1 fold) |
| IMS Test 3 (README period) | S4_retrained | 1 | 0.029 (1 fold) | 0.069 (1 fold) | 0.506 (1 fold) | 0.018 (1 fold) |
| CWRU 12 kHz | S1_zero_shot | 4 | 0.662 ± 0.036 | 0.000 ± 0.000 | 0.832 ± 0.057 | 0.944 ± 0.026 |
| CWRU 12 kHz | S2_target_scaling | 4 | 0.973 ± 0.019 | 0.095 ± 0.172 | 0.988 ± 0.012 | 0.997 ± 0.002 |
| CWRU 12 kHz | S3_target_threshold | 4 | 0.967 ± 0.018 | 0.047 ± 0.081 | 0.988 ± 0.012 | 0.997 ± 0.002 |
| CWRU 12 kHz | S4_retrained | 4 | 0.968 ± 0.011 | 0.082 ± 0.122 | 0.994 ± 0.002 | 0.998 ± 0.001 |
| CWRU 48 kHz | S1_zero_shot | 4 | 0.662 ± 0.036 | 0.000 ± 0.000 | 0.810 ± 0.067 | 0.980 ± 0.010 |
| CWRU 48 kHz | S2_target_scaling | 4 | 0.983 ± 0.008 | 0.108 ± 0.204 | 0.992 ± 0.006 | 0.999 ± 0.001 |
| CWRU 48 kHz | S3_target_threshold | 4 | 0.975 ± 0.025 | 0.060 ± 0.121 | 0.992 ± 0.006 | 0.999 ± 0.001 |
| CWRU 48 kHz | S4_retrained | 4 | 0.989 ± 0.009 | 0.235 ± 0.406 | 0.998 ± 0.002 | 1.000 ± 0.000 |
| FEMTO / PRONOSTIA | S1_zero_shot | 6 | 0.308 ± 0.085 | 0.755 ± 0.325 | 0.760 ± 0.179 | 0.587 ± 0.248 |
| FEMTO / PRONOSTIA | S2_target_scaling | 6 | 0.540 ± 0.243 | 0.216 ± 0.281 | 0.786 ± 0.127 | 0.590 ± 0.258 |
| FEMTO / PRONOSTIA | S3_target_threshold | 6 | 0.383 ± 0.225 | 0.101 ± 0.130 | 0.786 ± 0.127 | 0.590 ± 0.258 |
| FEMTO / PRONOSTIA | S4_retrained | 6 | 0.548 ± 0.217 | 0.126 ± 0.157 | 0.801 ± 0.115 | 0.611 ± 0.227 |

* IMS Test 2 is the SOURCE dataset of the production model: S1-S3 here are in-domain evaluations on its held-out test period, not transfer.
* S4 is within-dataset retraining (five seeds, averaged per unit); it must not be presented as zero-shot transfer. The benchmark's AutoInfra rows on the 30 % IMS origin and on the CWRU / FEMTO folds use the same protocol as S4.

