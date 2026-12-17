"""
Within-dataset and cross-dataset experiments.

    python -m ml.generalization.run [--version v1] [--seeds 42 43 44 45 46]

Source model = the production IMS Test 2 SHARED autoencoder, read-only:
  outputs/models/autoencoder_SHARED.pt, data/processed/bearing_scalers.joblib (GLOBAL scaler),
  threshold = quantile_99.0 of outputs/predictions/threshold_definitions.json["shared_pooled"].
Scenarios per evaluation unit:
  S1_zero_shot        IMS2 GLOBAL scaler + IMS2 model + IMS2 threshold (no target data at all)
  S2_target_scaling   RobustScaler(s) fitted on the target's train rows + IMS2 model + IMS2 threshold
  S3_target_threshold S2 + threshold = Q99 of the IMS2 model's errors on the target's val rows
  S4_retrained        new autoencoder (production architecture and hyper-parameters) trained on the
                      target's train rows, early-stopped on its val rows, threshold = Q99 of val
                      errors; one model per seed. This is the within-dataset result, not transfer.
Every output goes to outputs/generalization/runs/<version>/; production artifacts are only read
and their SHA-256 is checked before and after the run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

import joblib
import numpy as np
import pandas as pd
import sklearn
import torch
from sklearn.preprocessing import RobustScaler

from ml.autoencoder import VibrationAutoencoder
from ml.generalization import protocol
from ml.generalization.extract import FEATURE_DIR, ROOT
from ml.generalization.metrics import classification_metrics, first_persistent_alarm
from ml.generalization.records import FEATURES
from ml.model_config import AutoencoderConfig
from ml.train_autoencoder import create_dataloaders, set_seed, train_single_model

SOURCE_MODEL = ROOT / "outputs" / "models" / "autoencoder_SHARED.pt"
SOURCE_SCALERS = ROOT / "data" / "processed" / "bearing_scalers.joblib"
SOURCE_THRESHOLDS = ROOT / "outputs" / "predictions" / "threshold_definitions.json"
RUNS = ROOT / "outputs" / "generalization" / "runs"
SCENARIOS = ["S1_zero_shot", "S2_target_scaling", "S3_target_threshold", "S4_retrained"]
Q = 99.0
DEVICE = torch.device("cpu")


def sha256(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def build_model(cfg: AutoencoderConfig) -> VibrationAutoencoder:
    return VibrationAutoencoder(input_dim=cfg.input_dim, hidden_dim=cfg.hidden_dim, latent_dim=cfg.latent_dim,
                                output_dim=cfg.output_dim, activation=cfg.activation,
                                negative_slope=cfg.negative_slope, dropout_rate=cfg.dropout_rate).to(DEVICE)


def load_source() -> Tuple[VibrationAutoencoder, RobustScaler, float]:
    cfg = AutoencoderConfig()
    m = build_model(cfg)
    ck = torch.load(SOURCE_MODEL, map_location=DEVICE, weights_only=False)
    m.load_state_dict(ck["model_state_dict"])
    m.eval()
    scaler = joblib.load(SOURCE_SCALERS)["GLOBAL"]
    thr = json.loads(SOURCE_THRESHOLDS.read_text())["shared_pooled"]["quantile_99.0"]
    return m, scaler, float(thr)


def errors(model: VibrationAutoencoder, x: np.ndarray) -> np.ndarray:
    """Production definition (ml/anomaly_detector.py): mean squared error over the 3 scaled features."""
    with torch.no_grad():
        r, _ = model(torch.tensor(x, dtype=torch.float32, device=DEVICE))
    return np.mean((x - r.cpu().numpy()) ** 2, axis=1)


def target_scaled(df: pd.DataFrame) -> np.ndarray:
    """Scale each scaler_group with a RobustScaler fitted on that group's train rows only."""
    out = np.zeros((len(df), len(FEATURES)))
    for _, idx in df.groupby("scaler_group").groups.items():
        g = df.loc[idx]
        sc = RobustScaler().fit(g.loc[g["split"] == "train", FEATURES].to_numpy())
        out[df.index.get_indexer(idx)] = sc.transform(g[FEATURES].to_numpy())
    return out


def score_unit(u: protocol.Unit, scenario: str, err: np.ndarray, thr: float, seed) -> Tuple[Dict, pd.DataFrame, List[Dict]]:
    d = u.df.reset_index(drop=True)
    flag = err > thr
    pred = pd.DataFrame({
        "unit": u.name, "family": u.family, "scenario": scenario, "seed": seed, "split": d["split"],
        "bearing_id": d["bearing_id"], "run_id": d["run_id"], "seq_index": d["seq_index"],
        "time_h": d["time_h"], "label": d["label"], "signal_loss": d["signal_loss"],
        "error": err, "threshold": thr, "flag": flag,
        "fault_type": d.get("gt_fault_type"), "fault_diameter_in": d.get("gt_fault_diameter_in"),
    })
    s = pred[(pred["label"] >= 0) & ~pred["signal_loss"]]
    m = classification_metrics(s["label"].to_numpy() == 1, s["flag"].to_numpy(), s["error"].to_numpy())
    val = pred[pred["split"] == "val"]
    m["val_alarm_rate"] = float(val["flag"].mean()) if len(val) else float("nan")
    lead = []
    for run, g in pred[(d["lead_run"] != "") | (d["control_run"] != "")].groupby("bearing_id"):
        is_failed = bool((d.loc[g.index, "lead_run"] != "").any())
        g = g[(g["split"] == "test") & ~g["signal_loss"]].sort_values("seq_index")
        i = first_persistent_alarm(g["flag"].to_numpy(), protocol.PERSISTENCE)
        t = None if i is None else float(g["time_h"].iloc[i])
        end = float(d.loc[g.index, "end_h"].max()) if len(g) else float("nan")
        lead.append({"unit": u.name, "scenario": scenario, "seed": seed, "bearing_id": run,
                     "role": "failed" if is_failed else "control", "first_persistent_alarm_h": t,
                     "end_of_run_h": end, "lead_time_h": (end - t) if (is_failed and t is not None) else None,
                     "false_persistent_alarm": (not is_failed) and t is not None})
    failed = [r for r in lead if r["role"] == "failed"]
    m["lead_time_h_mean"] = (float(np.mean([r["lead_time_h"] for r in failed if r["lead_time_h"] is not None]))
                             if any(r["lead_time_h"] is not None for r in failed) else None)
    m["detected_failed_runs"] = sum(r["lead_time_h"] is not None for r in failed)
    m["failed_runs"] = len(failed)
    m["controls_with_false_persistent_alarm"] = sum(r["false_persistent_alarm"] for r in lead if r["role"] == "control")
    row = {"unit": u.name, "family": u.family, "label_kind": u.label_kind, "scenario": scenario, "seed": seed,
           "threshold": thr, **m}
    return row, pred, lead


def retrain(u: protocol.Unit, x: np.ndarray, seed: int, out: Path) -> Tuple[VibrationAutoencoder, Dict]:
    d = u.df.reset_index(drop=True)
    cfg = AutoencoderConfig(random_seed=seed, models_dir=out, predictions_dir=out, eval_dir=out)
    set_seed(seed)
    tr, va = x[(d["split"] == "train").to_numpy()], x[(d["split"] == "val").to_numpy()]
    tl, vl = create_dataloaders(tr, va, cfg.batch_size)
    model, meta = train_single_model(build_model(cfg), tl, vl, cfg, f"{u.name}_seed{seed}", DEVICE)
    return model, meta


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v1")
    ap.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44, 45, 46])
    ap.add_argument("--families", nargs="*", default=None)
    a = ap.parse_args()
    out = RUNS / a.version
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} exists; choose a new --version (runs are never overwritten)")
    (out / "models").mkdir(parents=True, exist_ok=True)
    protected = {str(p.relative_to(ROOT)): sha256(p) for p in (SOURCE_MODEL, SOURCE_SCALERS, SOURCE_THRESHOLDS)}

    src_model, src_scaler, src_thr = load_source()
    units = protocol.build_units(FEATURE_DIR, a.families)
    rows, preds, leads, train_meta, compat = [], [], [], [], []
    for u in units:
        d = u.df.reset_index(drop=True)
        u.df = d
        val_mask = (d["split"] == "val").to_numpy()
        x_raw = d[FEATURES].to_numpy()
        x_zero = src_scaler.transform(pd.DataFrame(x_raw, columns=FEATURES))
        x_tgt = target_scaled(d)
        # distribution compatibility of the target's train rows with the IMS2 training range
        tr = (d["split"] == "train").to_numpy()
        compat.append({"unit": u.name, **{f"median_raw_{f}": float(np.median(x_raw[tr, i])) for i, f in enumerate(FEATURES)},
                       **{f"median_zero_shot_scaled_{f}": float(np.median(x_zero[tr, i])) for i, f in enumerate(FEATURES)}})
        e1 = errors(src_model, x_zero)
        e2 = errors(src_model, x_tgt)
        thr3 = float(np.percentile(e2[val_mask], Q))
        for sc, e, t in (("S1_zero_shot", e1, src_thr), ("S2_target_scaling", e2, src_thr),
                         ("S3_target_threshold", e2, thr3)):
            r, p, l = score_unit(u, sc, e, t, "source")
            rows.append(r); preds.append(p); leads.extend(l)
        for seed in a.seeds:
            model, meta = retrain(u, x_tgt, seed, out / "models")
            e4 = errors(model, x_tgt)
            thr4 = float(np.percentile(e4[val_mask], Q))
            r, p, l = score_unit(u, "S4_retrained", e4, thr4, seed)
            r.update({"best_epoch": meta["best_epoch"], "best_val_loss": meta["best_val_loss"]})
            rows.append(r); leads.extend(l)
            if seed == a.seeds[0]:
                preds.append(p)
            train_meta.append({"unit": u.name, "seed": seed, **{k: v for k, v in meta.items() if k != "checkpoint_path"
                                                               and k != "history_path"},
                               "n_train": int((d["split"] == "train").sum()), "n_val": int(val_mask.sum())})
        print(f"{u.name}: done ({len(d)} rows)")

    metrics = pd.DataFrame(rows)
    metrics.to_csv(out / "metrics_per_unit.csv", index=False)
    pd.concat(preds, ignore_index=True).to_csv(out / "predictions.csv.gz", index=False,
                                               compression={"method": "gzip", "mtime": 0})
    pd.DataFrame(leads).to_csv(out / "lead_times.csv", index=False)
    pd.DataFrame(train_meta).to_csv(out / "training_runs.csv", index=False)
    pd.DataFrame(compat).to_csv(out / "distribution_compatibility.csv", index=False)
    after = {k: sha256(ROOT / k) for k in protected}
    cfg = AutoencoderConfig()
    manifest = {
        "version": a.version, "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": git_commit(), "python": platform.python_version(), "torch": torch.__version__,
        "sklearn": sklearn.__version__, "seeds": a.seeds, "scenarios": SCENARIOS, "threshold_quantile": Q,
        "source_model": {"checkpoint": str(SOURCE_MODEL.relative_to(ROOT)), "scaler": "GLOBAL",
                         "threshold": src_thr},
        "model_config": {k: getattr(cfg, k) for k in ("input_dim", "hidden_dim", "latent_dim", "output_dim",
                                                     "activation", "negative_slope", "dropout_rate", "learning_rate",
                                                     "batch_size", "epochs", "early_stopping_patience", "weight_decay")},
        "features": FEATURES, "persistence_windows": protocol.PERSISTENCE,
        "units": [{"name": u.name, "family": u.family, "label_kind": u.label_kind, "protocol": u.description,
                   "n_rows": len(u.df), "splits": u.df["split"].value_counts().to_dict(),
                   "scored_pos": int(((u.df["label"] == 1) & ~u.df["signal_loss"]).sum()),
                   "scored_neg": int(((u.df["label"] == 0) & ~u.df["signal_loss"]).sum())} for u in units],
        "feature_tables": {p.name: sha256(p) for p in sorted(FEATURE_DIR.glob("*.csv.gz"))},
        "protected_artifacts_sha256_before": protected, "protected_artifacts_unchanged": after == protected,
        "status": "completed",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str))
    print(f"wrote {out}; protected artifacts unchanged: {after == protected}")


if __name__ == "__main__":
    main()
