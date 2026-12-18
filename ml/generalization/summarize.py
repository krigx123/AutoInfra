"""
Aggregate a generalisation run into summary.json (read by the API and the paper scripts).

    python -m ml.generalization.summarize [--version v1]

Per dataset family and scenario the scored test rows of all its units are pooled (every test row
belongs to exactly one unit) and the metrics recomputed. Retrained (S4) models are reloaded from
the run's checkpoints, so the per-seed pooled metrics are reproduced from saved artifacts; the
seed-42 errors are checked against predictions.csv.gz. Nothing is retrained here.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from typing import Dict, List

import numpy as np
import pandas as pd
import torch

from ml.generalization import protocol
from ml.generalization.extract import FEATURE_DIR
from ml.generalization.metrics import classification_metrics
from ml.generalization.run import DEVICE, RUNS, build_model, errors, target_scaled
from ml.model_config import AutoencoderConfig

FAMILY_LABEL = {
    "ims_test1": "IMS Test 1", "ims_test2": "IMS Test 2 (baseline)", "ims_test3": "IMS Test 3 (all files)",
    "ims_test3_readme": "IMS Test 3 (readme period)", "cwru_normal12k": "CWRU (normal @ 12 kHz)",
    "cwru_normal48k": "CWRU (normal @ 48 kHz)", "femto": "FEMTO / PRONOSTIA",
}
METRICS = ["precision", "recall", "f1", "fpr", "roc_auc", "pr_auc"]


def clean(o):
    """JSON-safe copy: NaN/inf -> None, numpy scalars -> Python (the web client uses JSON.parse)."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def pooled(df: pd.DataFrame) -> Dict:
    s = df[(df["label"] >= 0) & ~df["signal_loss"]]
    return classification_metrics(s["label"].to_numpy() == 1, s["flag"].to_numpy(), s["error"].to_numpy())


def histogram(df: pd.DataFrame, bins: np.ndarray) -> Dict[str, List[int]]:
    le = np.log10(np.clip(df["error"].to_numpy(), 1e-6, None))
    out = {}
    for name, mask in (("val", df["split"] == "val"), ("test_normal", (df["label"] == 0) & ~df["signal_loss"]),
                       ("test_anomalous", (df["label"] == 1) & ~df["signal_loss"])):
        out[name] = np.histogram(le[mask.to_numpy()], bins=bins)[0].tolist()
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v1")
    a = ap.parse_args()
    run = RUNS / a.version
    man = json.loads((run / "manifest.json").read_text())
    preds = pd.read_csv(run / "predictions.csv.gz", low_memory=False)
    leads = pd.read_csv(run / "lead_times.csv")
    units = {u.name: u for u in protocol.build_units(FEATURE_DIR, sorted({u["family"] for u in man["units"]}))}

    # Reload every S4 checkpoint and rebuild its predictions (reproducibility check on seed 42).
    s4: Dict[int, List[pd.DataFrame]] = defaultdict(list)
    max_dev = 0.0
    cfg = AutoencoderConfig()
    for name, u in units.items():
        d = u.df.reset_index(drop=True)
        x = target_scaled(d)
        val = (d["split"] == "val").to_numpy()
        for seed in man["seeds"]:
            m = build_model(cfg)
            ck = torch.load(run / "models" / f"autoencoder_{name}_seed{seed}.pt", map_location=DEVICE, weights_only=False)
            m.load_state_dict(ck["model_state_dict"]); m.eval()
            e = errors(m, x)
            thr = float(np.percentile(e[val], 99.0))
            p = pd.DataFrame({"unit": name, "family": u.family, "split": d["split"], "label": d["label"],
                              "signal_loss": d["signal_loss"], "error": e, "flag": e > thr})
            s4[seed].append(p)
            if seed == man["seeds"][0]:
                saved = preds[(preds["unit"] == name) & (preds["scenario"] == "S4_retrained")]["error"].to_numpy()
                max_dev = max(max_dev, float(np.max(np.abs(saved - e))))

    families = list(dict.fromkeys(u["family"] for u in man["units"]))
    bins = np.linspace(-4, 4, 41)
    out = {"version": a.version, "generated_from": man["generated_utc"], "git_commit": man["git_commit"],
           "seeds": man["seeds"], "reproduction_max_abs_error_deviation_seed42": max_dev,
           "histogram_log10_bins": bins.tolist(), "families": {}}
    for fam in families:
        fu = [u for u in man["units"] if u["family"] == fam]
        entry = {"label": FAMILY_LABEL.get(fam, fam), "label_kind": fu[0]["label_kind"],
                 "units": [{k: u[k] for k in ("name", "protocol", "n_rows", "splits", "scored_pos", "scored_neg")} for u in fu],
                 "scenarios": {}}
        for sc in ("S1_zero_shot", "S2_target_scaling", "S3_target_threshold"):
            p = preds[(preds["family"] == fam) & (preds["scenario"] == sc)]
            lt = leads[(leads["unit"].isin([u["name"] for u in fu])) & (leads["scenario"] == sc)]
            entry["scenarios"][sc] = {"metrics": pooled(p), "histogram": histogram(p, bins),
                                      "thresholds": sorted(set(np.round(p["threshold"].unique(), 6).tolist())),
                                      "lead_times": lt.replace({np.nan: None}).to_dict(orient="records")}
        per_seed = {seed: pooled(pd.concat([x for x in s4[seed] if x["family"].iloc[0] == fam])) for seed in man["seeds"]}
        p42 = preds[(preds["family"] == fam) & (preds["scenario"] == "S4_retrained")]
        lt = leads[(leads["unit"].isin([u["name"] for u in fu])) & (leads["scenario"] == "S4_retrained")]
        entry["scenarios"]["S4_retrained"] = {
            "metrics": per_seed[man["seeds"][0]],
            "seed_mean": {k: float(np.nanmean([per_seed[s][k] for s in per_seed])) for k in METRICS},
            "seed_std": {k: float(np.nanstd([per_seed[s][k] for s in per_seed], ddof=1)) for k in METRICS},
            "histogram": histogram(p42, bins),
            "lead_times": lt[lt["seed"] == str(man["seeds"][0])].replace({np.nan: None}).to_dict(orient="records")
            if lt["seed"].dtype == object else lt[lt["seed"] == man["seeds"][0]].replace({np.nan: None}).to_dict(orient="records"),
            "lead_time_all_seeds": lt.replace({np.nan: None}).to_dict(orient="records"),
        }
        if fam.startswith("cwru"):
            bytype = {}
            for sc in ("S1_zero_shot", "S2_target_scaling", "S3_target_threshold", "S4_retrained"):
                p = preds[(preds["family"] == fam) & (preds["scenario"] == sc) & (preds["label"] == 1)]
                g = p.groupby(["fault_type", "fault_diameter_in"])["flag"].agg(["mean", "size"]).reset_index()
                bytype[sc] = [{"fault_type": r.fault_type, "fault_diameter_in": r.fault_diameter_in,
                               "recall": float(r["mean"]), "n": int(r["size"])} for _, r in g.iterrows()]
            entry["recall_by_fault"] = bytype
        out["families"][fam] = entry
    (run / "summary.json").write_text(json.dumps(clean(out), indent=2, allow_nan=False, default=str))
    print(f"wrote {run / 'summary.json'}; seed-{man['seeds'][0]} error reproduction max |dev| = {max_dev:.2e}")


if __name__ == "__main__":
    main()
