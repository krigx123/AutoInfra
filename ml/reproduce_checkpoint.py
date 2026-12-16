"""
Rebuild the frozen autoencoder checkpoints (outputs/models/*.pt, git-ignored) and prove they match.

Training is seeded, so a re-run reproduces the original weights to within float noise. This script
trains in a temporary folder (so the committed training histories are not overwritten), copies only
the .pt files into outputs/models/, then re-scores every stored prediction with the shared model and
writes outputs/models/checkpoint_verification.json. It refuses to install a checkpoint whose
anomaly flags disagree with outputs/predictions/anomaly_predictions_shared.csv.

    python -m ml.reproduce_checkpoint            # only if autoencoder_SHARED.pt is missing
    python -m ml.reproduce_checkpoint --force    # retrain anyway
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from ml.anomaly_detector import compute_reconstruction_errors
from ml.autoencoder import VibrationAutoencoder
from ml.model_config import DEFAULT_CONFIG, AutoencoderConfig

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "outputs" / "models"
PREDICTIONS = ROOT / "outputs" / "predictions" / "anomaly_predictions_shared.csv"
SHARED = MODELS / "autoencoder_SHARED.pt"


def load_shared(path: Path = SHARED) -> VibrationAutoencoder:
    cfg = DEFAULT_CONFIG
    model = VibrationAutoencoder(
        input_dim=cfg.input_dim, hidden_dim=cfg.hidden_dim, latent_dim=cfg.latent_dim,
        output_dim=cfg.output_dim, activation=cfg.activation, negative_slope=cfg.negative_slope,
    )
    cp = torch.load(path, map_location="cpu")
    model.load_state_dict(cp["model_state_dict"])
    model.eval()
    return model


def verify(path: Path) -> dict:
    """Re-score the stored predictions with the checkpoint at `path` and compare."""
    pred = pd.read_csv(PREDICTIONS)
    model = load_shared(path)
    err, _, _ = compute_reconstruction_errors(model, pred, DEFAULT_CONFIG.scaled_features, torch.device("cpu"))
    stored = pred["reconstruction_error"].to_numpy()
    q99 = float(np.percentile(err[pred["split"].to_numpy() == "val"], 99.0))
    new_flags = err > q99
    old_flags = pred["anomaly_status"].to_numpy() == "POTENTIAL_ANOMALY"
    rel = np.abs(err - stored) / np.maximum(stored, 1e-12)
    return {
        "checkpoint": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
        "rows_compared": int(len(pred)),
        "threshold_q99_rescored": q99,
        "threshold_q99_stored": float(pred["selected_threshold"].iloc[0]),
        "flag_agreement": float((new_flags == old_flags).mean()),
        "flags_rescored": int(new_flags.sum()),
        "flags_stored": int(old_flags.sum()),
        "max_relative_error_difference": float(rel.max()),
        "median_relative_error_difference": float(np.median(rel)),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="retrain even if the checkpoint exists")
    args = ap.parse_args(argv)
    if SHARED.exists() and not args.force:
        print(f"[checkpoint] {SHARED.relative_to(ROOT)} exists; verifying")
        report = verify(SHARED)
    else:
        from ml import train_autoencoder as T

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            cfg = AutoencoderConfig(models_dir=out, predictions_dir=out, eval_dir=out)
            print("[checkpoint] retraining (seeded) in a temporary folder")
            T.run_training_experiments(cfg)
            report = verify(out / "autoencoder_SHARED.pt")
            if report["flag_agreement"] < 1.0:
                print(json.dumps(report, indent=2))
                print("[checkpoint] retrained model disagrees with stored predictions; not installed", file=sys.stderr)
                return 1
            MODELS.mkdir(parents=True, exist_ok=True)
            for pt in out.glob("autoencoder_*.pt"):
                shutil.copy2(pt, MODELS / pt.name)
        report["checkpoint"] = str(SHARED.relative_to(ROOT))
    # Freeze record (master plan milestone 1): SHA-256 of the files the scores depend on. The .pt hash can
    # differ across platforms after a retrain; the flag agreement above is what proves equivalence.
    import hashlib

    frozen = [SHARED, ROOT / "data" / "processed" / "bearing_scalers.joblib", PREDICTIONS,
              ROOT / "outputs" / "predictions" / "threshold_definitions.json"]
    report["sha256"] = {str(f.relative_to(ROOT)): hashlib.sha256(f.read_bytes()).hexdigest() for f in frozen if f.exists()}
    (MODELS / "checkpoint_verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["flag_agreement"] == 1.0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
