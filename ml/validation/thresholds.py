"""
Validation-only decision thresholds.

A threshold function receives the anomaly scores of the VALIDATION partition and nothing else:
no labels, no test scores. Validation rows are normal operating data (healthy IMS snapshots before
the test period, normal CWRU recordings of another load, early life of the FEMTO reference bearing),
so the threshold is the score level that normal data rarely exceeds - the production rule
(threshold = 99th percentile of normal reconstruction errors, outputs/predictions/threshold_definitions.json).
"""
from __future__ import annotations

from typing import Dict

import numpy as np

METHODS = {
    "val_quantile": "threshold = q-th percentile of validation (normal) scores; default q = 99, as in production",
    "val_robust_z": "threshold = median + k * 1.4826 * MAD of validation scores; default k = 3",
}


def select_threshold(val_scores: np.ndarray, method: str = "val_quantile", **params) -> Dict[str, object]:
    s = np.asarray(val_scores, float)
    s = s[np.isfinite(s)]
    if not len(s):
        raise ValueError("no finite validation scores to set a threshold")
    if method == "val_quantile":
        q = float(params.get("quantile", 99.0))
        thr = float(np.percentile(s, q))
        p = {"quantile": q}
    elif method == "val_robust_z":
        k = float(params.get("k", 3.0))
        med = float(np.median(s))
        thr = med + k * 1.4826 * float(np.median(np.abs(s - med)))
        p = {"k": k}
    else:
        raise ValueError(f"unknown threshold method {method!r}; known: {sorted(METHODS)}")
    return {"method": method, "params": p, "threshold": thr, "n_val": int(len(s)),
            "val_alarm_rate": float((s > thr).mean())}
