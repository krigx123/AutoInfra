"""
AutoInfra: Anomaly Scoring and Threshold Selection Pipeline
Academic Project: AI-Driven Predictive Maintenance and Compliance Assistant

Calculates:
  1. Observation-level and feature-wise reconstruction errors (MSE).
  2. Validation-calibrated anomaly thresholds (Quantile, Robust MAD, IQR, 3-Sigma).
  3. Sensitivity analysis of anomaly counts across alternative thresholds.
  4. Full prediction tables with status (NORMAL vs POTENTIAL_ANOMALY).
"""

import json
from pathlib import Path
from typing import Dict, List, Tuple, Any

import numpy as np
import pandas as pd
import torch

from ml.autoencoder import VibrationAutoencoder
from ml.model_config import AutoencoderConfig, DEFAULT_CONFIG


def compute_reconstruction_errors(
    model: VibrationAutoencoder,
    df: pd.DataFrame,
    scaled_feature_cols: List[str],
    device: torch.device,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Computes per-sample MSE reconstruction error and feature-level squared errors.
    Returns:
      overall_mse: (N,) array of mean squared errors across features.
      feature_sq_errors: (N, D) array of squared errors per feature.
      reconstructed_values: (N, D) array of reconstructed feature values.
    """
    model.eval()
    x_np = df[scaled_feature_cols].values
    x_tensor = torch.tensor(x_np, dtype=torch.float32).to(device)

    with torch.no_grad():
        reconstructed, _ = model(x_tensor)
        reconstructed_np = reconstructed.cpu().numpy()

    diff = x_np - reconstructed_np
    feature_sq_errors = diff ** 2
    overall_mse = np.mean(feature_sq_errors, axis=1)

    return overall_mse, feature_sq_errors, reconstructed_np


def calculate_threshold_candidates(val_errors: np.ndarray) -> Dict[str, float]:
    """
    Calculates multiple threshold candidates strictly from validation errors:
      1. Quantile-based: 95th, 97.5th, 99.0th, 99.5th percentiles.
      2. Robust MAD: Median + 3 * MAD (Median Absolute Deviation).
      3. Tukey IQR: Q3 + 1.5 * IQR.
      4. Standard Gaussian: Mean + 3 * Std.
    """
    q50, q75, q95, q975, q99, q995 = np.percentile(val_errors, [50, 75, 95, 97.5, 99.0, 99.5])
    iqr = q75 - np.percentile(val_errors, 25)
    iqr_thresh = q75 + 1.5 * iqr

    mad = np.median(np.abs(val_errors - q50))
    # Consistency constant 1.4826 makes MAD an unbiased estimator for normal std
    robust_mad_thresh = q50 + 3.0 * (1.4826 * mad) if mad > 0 else q99

    mean_err = np.mean(val_errors)
    std_err = np.std(val_errors)
    three_sigma_thresh = mean_err + 3.0 * std_err

    return {
        "val_median": float(q50),
        "val_mean": float(mean_err),
        "val_std": float(std_err),
        "val_mad": float(mad),
        "quantile_95.0": float(q95),
        "quantile_97.5": float(q975),
        "quantile_99.0": float(q99),  # Primary Recommended Threshold
        "quantile_99.5": float(q995),
        "robust_mad_3x": float(robust_mad_thresh),
        "iqr_1.5x": float(iqr_thresh),
        "three_sigma": float(three_sigma_thresh),
    }


def perform_threshold_sensitivity_analysis(
    bearing_id: str,
    approach_name: str,
    test_df: pd.DataFrame,
    thresholds: Dict[str, float],
) -> List[Dict[str, Any]]:
    """
    Analyzes how potential anomaly counts vary across different threshold candidates.
    Distinguishes total test anomalies from late-stage anomalies (last 184 observations).
    """
    results = []
    errors = test_df["reconstruction_error"].values
    n_total = len(errors)
    late_idx = max(0, n_total - 184)  # Final ~184 observations (Feb 18-19 degradation)

    for name, thresh in thresholds.items():
        if name.startswith("val_"):
            continue  # Skip descriptive statistics
        flags = errors > thresh
        total_anom = int(flags.sum())
        late_anom = int(flags[late_idx:].sum())
        late_pct = (late_anom / total_anom * 100.0) if total_anom > 0 else 0.0

        results.append({
            "approach": approach_name,
            "bearing_id": bearing_id,
            "threshold_strategy": name,
            "threshold_value": thresh,
            "total_test_records": n_total,
            "potential_anomalies": total_anom,
            "anomaly_rate_pct": round(total_anom / n_total * 100.0, 2),
            "late_stage_anomalies (last 184)": late_anom,
            "late_stage_clustering_pct": round(late_pct, 2),
        })
    return results


def run_anomaly_scoring_and_thresholding(
    config: AutoencoderConfig = DEFAULT_CONFIG
) -> Dict[str, Any]:
    """
    Executes scoring and threshold calibration across all bearings and both model approaches.
    Saves comprehensive predictions, threshold definitions, and sensitivity tables.
    """
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print("\n" + "=" * 65)
    print("ANOMALY SCORING & THRESHOLD CALIBRATION PIPELINE")
    print("=" * 65)

    # 1. Load prepared datasets
    train_df = pd.read_csv(config.data_dir / "train_features.csv")
    val_df = pd.read_csv(config.data_dir / "val_features.csv")
    test_df = pd.read_csv(config.data_dir / "test_features.csv")

    train_df["split"] = "train"
    val_df["split"] = "val"
    test_df["split"] = "test"

    full_df = pd.concat([train_df, val_df, test_df], ignore_index=True)
    full_df["timestamp"] = pd.to_datetime(full_df["timestamp"])
    full_df = full_df.sort_values(by=["bearing_id", "timestamp"]).reset_index(drop=True)

    scaled_cols = config.scaled_features
    threshold_catalog = {}
    sensitivity_records = []

    # -------------------------------------------------------------
    # A. Approach A: Bearing-Wise Models
    # -------------------------------------------------------------
    bearing_prediction_dfs = []
    print("\n--- Evaluating Approach A (Bearing-Wise Models) ---")

    for bearing in config.bearings:
        cp_path = config.models_dir / f"autoencoder_{bearing}.pt"
        if not cp_path.exists():
            raise FileNotFoundError(f"Model checkpoint not found: {cp_path}")

        # Instantiate and load model
        model = VibrationAutoencoder(
            input_dim=config.input_dim,
            hidden_dim=config.hidden_dim,
            latent_dim=config.latent_dim,
            output_dim=config.output_dim,
            activation=config.activation,
            negative_slope=config.negative_slope,
        ).to(device)

        cp = torch.load(cp_path, map_location=device)
        model.load_state_dict(cp["model_state_dict"])
        model.eval()

        b_full = full_df[full_df["bearing_id"] == bearing].copy()
        b_val = b_full[b_full["split"] == "val"]

        # Compute validation errors to calibrate threshold
        val_errors, _, _ = compute_reconstruction_errors(model, b_val, scaled_cols, device)
        candidates = calculate_threshold_candidates(val_errors)
        threshold_catalog[f"bearingwise_{bearing}"] = candidates

        # Selected Primary Threshold: 99.0th percentile of validation errors
        # Justification: Bounds 99% of normal provisional validation variation
        # without imposing Gaussian normality on skewed reconstruction error distributions.
        selected_thresh = candidates["quantile_99.0"]

        # Score full sequence
        all_errors, sq_errs, recon_vals = compute_reconstruction_errors(model, b_full, scaled_cols, device)
        b_full["reconstruction_error"] = all_errors
        b_full["selected_threshold"] = selected_thresh
        b_full["anomaly_status"] = np.where(
            all_errors > selected_thresh, "POTENTIAL_ANOMALY", "NORMAL"
        )
        b_full["approach"] = "Bearing-Wise"

        # Feature-level reconstruction errors
        b_full["error_rms"] = sq_errs[:, 0]
        b_full["error_kurtosis"] = sq_errs[:, 1]
        b_full["error_peak_to_peak"] = sq_errs[:, 2]

        b_test = b_full[b_full["split"] == "test"]
        sens = perform_threshold_sensitivity_analysis(
            bearing, "Bearing-Wise", b_test, candidates
        )
        sensitivity_records.extend(sens)

        bearing_prediction_dfs.append(b_full)
        total_flags = (b_full["anomaly_status"] == "POTENTIAL_ANOMALY").sum()
        test_flags = (b_test["anomaly_status"] == "POTENTIAL_ANOMALY").sum()
        print(
            f"[{bearing} (Separate)] Val Threshold (Q99) = {selected_thresh:.6f} | "
            f"Anomalies: Total = {total_flags}/984, Test Split = {test_flags}/492"
        )

    all_bearingwise_preds = pd.concat(bearing_prediction_dfs, ignore_index=True)
    b_pred_path = config.predictions_dir / "anomaly_predictions_bearingwise.csv"
    all_bearingwise_preds.to_csv(b_pred_path, index=False)
    print(f"Saved: {b_pred_path}")

    # -------------------------------------------------------------
    # B. Approach B: Shared Model Across All Bearings
    # -------------------------------------------------------------
    print("\n--- Evaluating Approach B (Shared Model) ---")
    shared_cp_path = config.models_dir / "autoencoder_SHARED.pt"
    if not shared_cp_path.exists():
        raise FileNotFoundError(f"Shared model checkpoint not found: {shared_cp_path}")

    shared_model = VibrationAutoencoder(
        input_dim=config.input_dim,
        hidden_dim=config.hidden_dim,
        latent_dim=config.latent_dim,
        output_dim=config.output_dim,
        activation=config.activation,
        negative_slope=config.negative_slope,
    ).to(device)

    shared_cp = torch.load(shared_cp_path, map_location=device)
    shared_model.load_state_dict(shared_cp["model_state_dict"])
    shared_model.eval()

    shared_val = full_df[full_df["split"] == "val"]
    shared_val_errors, _, _ = compute_reconstruction_errors(
        shared_model, shared_val, scaled_cols, device
    )
    shared_candidates = calculate_threshold_candidates(shared_val_errors)
    threshold_catalog["shared_pooled"] = shared_candidates
    shared_selected_thresh = shared_candidates["quantile_99.0"]

    shared_all_errors, shared_sq_errs, _ = compute_reconstruction_errors(
        shared_model, full_df, scaled_cols, device
    )

    shared_full = full_df.copy()
    shared_full["reconstruction_error"] = shared_all_errors
    shared_full["selected_threshold"] = shared_selected_thresh
    shared_full["anomaly_status"] = np.where(
        shared_all_errors > shared_selected_thresh, "POTENTIAL_ANOMALY", "NORMAL"
    )
    shared_full["approach"] = "Shared"
    shared_full["error_rms"] = shared_sq_errs[:, 0]
    shared_full["error_kurtosis"] = shared_sq_errs[:, 1]
    shared_full["error_peak_to_peak"] = shared_sq_errs[:, 2]

    # Shared sensitivity per bearing
    for bearing in config.bearings:
        b_test = shared_full[(shared_full["bearing_id"] == bearing) & (shared_full["split"] == "test")]
        sens = perform_threshold_sensitivity_analysis(
            bearing, "Shared", b_test, shared_candidates
        )
        sensitivity_records.extend(sens)
        total_flags = (shared_full[shared_full["bearing_id"] == bearing]["anomaly_status"] == "POTENTIAL_ANOMALY").sum()
        test_flags = (b_test["anomaly_status"] == "POTENTIAL_ANOMALY").sum()
        print(
            f"[{bearing} (Shared)] Val Threshold (Q99) = {shared_selected_thresh:.6f} | "
            f"Anomalies: Total = {total_flags}/984, Test Split = {test_flags}/492"
        )

    shared_pred_path = config.predictions_dir / "anomaly_predictions_shared.csv"
    shared_full.to_csv(shared_pred_path, index=False)
    print(f"Saved: {shared_pred_path}")

    # Save threshold definitions JSON
    thresh_json_path = config.predictions_dir / "threshold_definitions.json"
    with open(thresh_json_path, "w", encoding="utf-8") as f:
        json.dump(threshold_catalog, f, indent=2)
    print(f"Saved: {thresh_json_path}")

    # Save sensitivity summary CSV
    sens_df = pd.DataFrame(sensitivity_records)
    sens_csv_path = config.predictions_dir / "threshold_sensitivity_summary.csv"
    sens_df.to_csv(sens_csv_path, index=False)
    print(f"Saved: {sens_csv_path}")

    return {
        "bearingwise_predictions": all_bearingwise_preds,
        "shared_predictions": shared_full,
        "thresholds": threshold_catalog,
        "sensitivity": sens_df,
    }


if __name__ == "__main__":
    run_anomaly_scoring_and_thresholding()

