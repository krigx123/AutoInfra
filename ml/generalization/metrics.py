"""Evaluation metrics for unsupervised anomaly detection (threshold-based and threshold-free)."""
from __future__ import annotations

from typing import Dict, Optional

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score


def confusion(y: np.ndarray, flag: np.ndarray) -> Dict[str, int]:
    y, flag = np.asarray(y, bool), np.asarray(flag, bool)
    return {"tp": int((y & flag).sum()), "fp": int((~y & flag).sum()),
            "fn": int((y & ~flag).sum()), "tn": int((~y & ~flag).sum())}


def classification_metrics(y: np.ndarray, flag: np.ndarray, score: Optional[np.ndarray] = None) -> Dict[str, float]:
    """Precision, recall, F1, false-positive rate; ROC-AUC and PR-AUC (average precision) of the raw
    score when both classes are present (NaN otherwise). Divisions by zero give 0.0 (or NaN for AUCs)."""
    c = confusion(y, flag)
    tp, fp, fn, tn = c["tp"], c["fp"], c["fn"], c["tn"]
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    out = {**c, "n_pos": tp + fn, "n_neg": fp + tn, "precision": prec, "recall": rec, "f1": f1,
           "fpr": fp / (fp + tn) if fp + tn else float("nan"),
           "roc_auc": float("nan"), "pr_auc": float("nan")}
    yb = np.asarray(y, bool)
    if score is not None and 0 < yb.sum() < len(yb):
        s = np.asarray(score, float)
        out["roc_auc"] = float(roc_auc_score(yb, s))
        out["pr_auc"] = float(average_precision_score(yb, s))
    return out


def first_persistent_alarm(flags: np.ndarray, p: int) -> Optional[int]:
    """Index of the first snapshot of the first run of >= p consecutive alarms, or None."""
    run = 0
    for i, f in enumerate(np.asarray(flags, bool)):
        run = run + 1 if f else 0
        if run >= p:
            return i - p + 1
    return None
