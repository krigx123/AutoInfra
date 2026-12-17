"""
Fold metrics with explicit handling of undefined values, and mean +/- std aggregation.

A metric whose denominator is zero, or a threshold-free metric (ROC-AUC, PR-AUC) on a test set with
one class only, is reported as None (NaN in CSV) together with the reason in `undefined`. It is never
silently replaced by 0 or 1. Aggregates are computed over the folds where the metric is defined and
report how many that is.
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

METRICS = ["accuracy", "precision", "recall", "f1", "fpr", "roc_auc", "pr_auc"]
COUNTS = ["tp", "tn", "fp", "fn"]


def _div(num: float, den: float, name: str, why: str, undefined: Dict[str, str]) -> Optional[float]:
    if den == 0:
        undefined[name] = why
        return None
    return float(num / den)


def fold_metrics(y_true: Iterable, y_pred: Iterable, score: Optional[Iterable] = None) -> Dict[str, object]:
    """y_true / y_pred: 1 = anomalous. score: higher = more anomalous (threshold-free metrics)."""
    y = np.asarray(list(y_true) if not isinstance(y_true, np.ndarray) else y_true).astype(bool)
    p = np.asarray(list(y_pred) if not isinstance(y_pred, np.ndarray) else y_pred).astype(bool)
    if y.shape != p.shape:
        raise ValueError("y_true and y_pred differ in length")
    tp, tn = int((y & p).sum()), int((~y & ~p).sum())
    fp, fn = int((~y & p).sum()), int((y & ~p).sum())
    und: Dict[str, str] = {}
    n = len(y)
    out: Dict[str, object] = {"tp": tp, "tn": tn, "fp": fp, "fn": fn, "n": n, "n_pos": tp + fn, "n_neg": tn + fp}
    out["accuracy"] = _div(tp + tn, n, "accuracy", "no scored samples", und)
    out["precision"] = _div(tp, tp + fp, "precision", "no sample was predicted anomalous (TP + FP = 0)", und)
    out["recall"] = _div(tp, tp + fn, "recall", "no anomalous sample in the test set (TP + FN = 0)", und)
    if out["precision"] is None or out["recall"] is None:
        und["f1"] = "precision or recall undefined"
        out["f1"] = None
    else:
        pr, rc = out["precision"], out["recall"]
        out["f1"] = float(2 * pr * rc / (pr + rc)) if pr + rc else 0.0
    out["fpr"] = _div(fp, fp + tn, "fpr", "no normal sample in the test set (FP + TN = 0)", und)
    out["roc_auc"] = out["pr_auc"] = None
    if score is None:
        und["roc_auc"] = und["pr_auc"] = "no scores given"
    else:
        s = np.asarray(list(score) if not isinstance(score, np.ndarray) else score, float)
        if not np.isfinite(s).all():
            und["roc_auc"] = und["pr_auc"] = "non-finite anomaly scores"
        elif 0 < y.sum() < n:
            out["roc_auc"] = float(roc_auc_score(y, s))
            out["pr_auc"] = float(average_precision_score(y, s))
        else:
            why = "test set has one class only (" + ("all anomalous" if n and y.all() else "no anomalous samples") + ")"
            und["roc_auc"] = und["pr_auc"] = why
    out["undefined"] = und
    return out


def _clean(v) -> Optional[float]:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def aggregate(rows: List[Dict[str, object]], metrics: Iterable[str] = METRICS) -> Dict[str, object]:
    """Mean, sample standard deviation (ddof = 1; None for one fold), min, max and number of folds
    where the metric is defined. Counts are summed into a pooled confusion matrix."""
    out: Dict[str, object] = {"n_folds": len(rows)}
    for m in metrics:
        vals = [v for v in (_clean(r.get(m)) for r in rows) if v is not None]
        out[m] = {"mean": float(np.mean(vals)) if vals else None,
                  "std": float(np.std(vals, ddof=1)) if len(vals) > 1 else None,
                  "min": float(np.min(vals)) if vals else None, "max": float(np.max(vals)) if vals else None,
                  "n_defined": len(vals)}
    out["pooled_confusion"] = {k: int(sum(int(r.get(k, 0) or 0) for r in rows)) for k in COUNTS}
    return out


def fmt_mean_std(agg: Dict[str, object], m: str, digits: int = 3) -> str:
    a = agg.get(m) or {}
    if a.get("mean") is None:
        return "undefined"
    s = f"{a['mean']:.{digits}f}"
    s += f" ± {a['std']:.{digits}f}" if a.get("std") is not None else " (1 fold)"
    if a["n_defined"] < agg["n_folds"]:
        s += f" [{a['n_defined']}/{agg['n_folds']} folds]"
    return s
