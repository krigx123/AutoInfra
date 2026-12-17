"""
Generalisation scenario comparison (S1-S4) from a SAVED generalisation run.

Reads outputs/generalization/runs/<version>/metrics_per_unit.csv (written by ml/generalization/run.py)
and only reads it: nothing is recomputed or rewritten. Per dataset family and scenario it reports
mean / std over evaluation units; for S4 the five retraining seeds of a unit are averaged first, and
the across-seed spread is reported separately.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from ml.validation import metrics as M

ROOT = Path(__file__).resolve().parents[2]
VERSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
SOURCE_FAMILY = "ims_test2"   # the production model was trained on IMS Test 2

SCENARIOS = {
    "S1_zero_shot": {
        "title": "Zero-shot transfer",
        "tests": "Does the production model work on a new machine with NO target data? IMS Test 2 scaler, "
                 "model and threshold are applied unchanged.",
        "uses_target_train": False, "uses_target_val": False, "trains_new_model": False, "is_transfer": True},
    "S2_target_scaling": {
        "title": "Target scaling",
        "tests": "Is a recalibration of the input scale enough? RobustScalers are refitted on the target's "
                 "training (normal) rows; model and threshold stay those of IMS Test 2.",
        "uses_target_train": True, "uses_target_val": False, "trains_new_model": False, "is_transfer": True},
    "S3_target_threshold": {
        "title": "Target scaling + target threshold",
        "tests": "S2 plus a threshold re-selected as the 99th percentile of the production model's errors on the "
                 "target's validation (normal) rows. The model weights are still those of IMS Test 2.",
        "uses_target_train": True, "uses_target_val": True, "trains_new_model": False, "is_transfer": True},
    "S4_retrained": {
        "title": "Retrained on the target (within-dataset)",
        "tests": "Upper reference: a new autoencoder with the production architecture is trained on the target's "
                 "training rows (early-stopped and thresholded on its validation rows). This is NOT zero-shot "
                 "transfer and not transfer at all - it measures what the architecture achieves with target data.",
        "uses_target_train": True, "uses_target_val": True, "trains_new_model": True, "is_transfer": False},
}
COMPARE = ["precision", "recall", "f1", "fpr", "roc_auc", "pr_auc"]


def gen_runs_dir() -> Path:
    return Path(os.environ.get("AUTOINFRA_GENERALIZATION_RUNS", ROOT / "outputs" / "generalization" / "runs"))


def available_versions() -> List[str]:
    return sorted(p.parent.name for p in gen_runs_dir().glob("*/metrics_per_unit.csv"))


def compare(version: Optional[str] = None) -> Dict[str, object]:
    versions = available_versions()
    if not versions:
        raise FileNotFoundError("no generalisation run with metrics_per_unit.csv; run python -m ml.generalization.run")
    version = version or versions[-1]
    if not VERSION_RE.match(version) or version not in versions:
        raise FileNotFoundError(f"no generalisation run '{version}'; available: {versions}")
    src = gen_runs_dir() / version / "metrics_per_unit.csv"
    df = pd.read_csv(src)
    fams = []
    for fam, g in df.groupby("family", sort=False):
        rows = {}
        for sc in SCENARIOS:
            gs = g[g["scenario"] == sc]
            if gs.empty:
                continue
            per_unit, seed_sd = [], {m: [] for m in COMPARE}
            for unit, gu in gs.groupby("unit", sort=True):
                r = {"unit": unit}
                for m in COMPARE:
                    v = gu[m].astype(float).dropna()
                    r[m] = float(v.mean()) if len(v) else None
                    if len(v) > 1:
                        seed_sd[m].append(float(v.std(ddof=1)))
                for k in ("tp", "fp", "fn", "tn"):
                    r[k] = float(gu[k].mean())
                per_unit.append(r)
            agg = M.aggregate(per_unit, COMPARE)
            rows[sc] = {"n_units": agg["n_folds"], "seeds": sorted(set(gs["seed"].astype(str))),
                        "metrics": {m: agg[m] for m in COMPARE},
                        "seed_std_mean": {m: (float(np.mean(v)) if v else None) for m, v in seed_sd.items()},
                        "per_unit": per_unit}
        note = None
        if fam == SOURCE_FAMILY:
            note = ("IMS Test 2 is the SOURCE dataset of the production model: S1-S3 here are in-domain "
                    "evaluations on its held-out test period, not transfer.")
        fams.append({"family": fam, "label_kind": g["label_kind"].iloc[0], "note": note, "scenarios": rows})
    return {"version": version, "source": str(src.relative_to(ROOT)) if src.is_relative_to(ROOT) else str(src),
            "scenario_definitions": SCENARIOS, "source_family": SOURCE_FAMILY,
            "aggregation": "S4: seeds averaged within each unit; then mean / sample std over units of a family",
            "families": fams}


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2, default=str)[:4000])
