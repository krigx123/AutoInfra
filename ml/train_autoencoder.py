"""
AutoInfra: PyTorch Autoencoder Training Pipeline
Academic Project: AI-Driven Predictive Maintenance and Compliance Assistant

Performs:
  1. Chronologically partitioned model training (Strictly no future leakage).
  2. Approach A: Bearing-wise Autoencoders (BRG-01, BRG-02, BRG-03, BRG-04).
  3. Approach B: Shared Autoencoder across all 4 bearings.
  4. Early stopping with best checkpoint persistence.
  5. Sensitivity analysis on provisional baseline period (20%, 25%, 30%, 35%).
"""

import json
import random
from pathlib import Path
from typing import Dict, List, Tuple, Any

import joblib
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, TensorDataset

from ml.autoencoder import VibrationAutoencoder
from ml.model_config import AutoencoderConfig, DEFAULT_CONFIG


def set_seed(seed: int = 42) -> None:
    """Sets deterministic random seeds for complete reproducibility."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


def load_prepared_splits(config: AutoencoderConfig) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Dict]:
    """Loads prepared chronological splits and scalers generated in Phase 2."""
    train_path = config.data_dir / "train_features.csv"
    val_path = config.data_dir / "val_features.csv"
    test_path = config.data_dir / "test_features.csv"
    scalers_path = config.data_dir / "bearing_scalers.joblib"

    if not (train_path.exists() and val_path.exists() and test_path.exists() and scalers_path.exists()):
        raise FileNotFoundError(
            f"Prepared data not found in {config.data_dir}. Ensure Phase 2 prepare_data.py has been run."
        )

    train_df = pd.read_csv(train_path)
    val_df = pd.read_csv(val_path)
    test_df = pd.read_csv(test_path)
    scalers = joblib.load(scalers_path)

    for df in [train_df, val_df, test_df]:
        df["timestamp"] = pd.to_datetime(df["timestamp"])

    return train_df, val_df, test_df, scalers


def create_dataloaders(
    train_features: np.ndarray,
    val_features: np.ndarray,
    batch_size: int = 16,
) -> Tuple[DataLoader, DataLoader]:
    """
    Creates PyTorch DataLoaders.
    Mini-batches are shuffled ONLY within the training partition.
    Validation data is kept strictly sequential.
    """
    train_tensor = torch.tensor(train_features, dtype=torch.float32)
    val_tensor = torch.tensor(val_features, dtype=torch.float32)

    train_loader = DataLoader(
        TensorDataset(train_tensor),
        batch_size=batch_size,
        shuffle=True,  # Within-partition shuffling only
        drop_last=False,
    )
    val_loader = DataLoader(
        TensorDataset(val_tensor),
        batch_size=batch_size,
        shuffle=False,
        drop_last=False,
    )
    return train_loader, val_loader


def train_single_model(
    model: VibrationAutoencoder,
    train_loader: DataLoader,
    val_loader: DataLoader,
    config: AutoencoderConfig,
    model_name: str,
    device: torch.device,
) -> Tuple[VibrationAutoencoder, Dict[str, Any]]:
    """
    Trains autoencoder using MSE loss and Adam optimizer with Early Stopping.
    Saves and reloads best model checkpoint based on validation loss.
    """
    criterion = nn.MSELoss()
    optimizer = optim.Adam(
        model.parameters(),
        lr=config.learning_rate,
        weight_decay=config.weight_decay,
    )

    best_val_loss = float("inf")
    best_epoch = -1
    patience_counter = 0
    history = {"train_loss": [], "val_loss": [], "epoch": []}
    best_checkpoint_path = config.models_dir / f"autoencoder_{model_name}.pt"

    for epoch in range(1, config.epochs + 1):
        # Training Phase
        model.train()
        train_batch_losses = []
        for (batch_x,) in train_loader:
            batch_x = batch_x.to(device)
            optimizer.zero_grad()
            reconstructed, _ = model(batch_x)
            loss = criterion(reconstructed, batch_x)
            loss.backward()
            optimizer.step()
            train_batch_losses.append(loss.item())

        epoch_train_loss = float(np.mean(train_batch_losses))

        # Validation Phase
        model.eval()
        val_batch_losses = []
        with torch.no_grad():
            for (batch_x,) in val_loader:
                batch_x = batch_x.to(device)
                reconstructed, _ = model(batch_x)
                val_loss = criterion(reconstructed, batch_x)
                val_batch_losses.append(val_loss.item())

        epoch_val_loss = float(np.mean(val_batch_losses))

        history["epoch"].append(epoch)
        history["train_loss"].append(epoch_train_loss)
        history["val_loss"].append(epoch_val_loss)

        # Early Stopping Check
        if epoch_val_loss < best_val_loss:
            best_val_loss = epoch_val_loss
            best_epoch = epoch
            patience_counter = 0
            # Save checkpoint
            torch.save({
                "epoch": epoch,
                "model_state_dict": model.state_dict(),
                "optimizer_state_dict": optimizer.state_dict(),
                "val_loss": epoch_val_loss,
                "train_loss": epoch_train_loss,
                "architecture": model.get_architecture_summary(),
                "config": {
                    "input_dim": config.input_dim,
                    "hidden_dim": config.hidden_dim,
                    "latent_dim": config.latent_dim,
                    "activation": config.activation,
                    "learning_rate": config.learning_rate,
                    "batch_size": config.batch_size,
                    "seed": config.random_seed,
                }
            }, best_checkpoint_path)
        else:
            patience_counter += 1
            if patience_counter >= config.early_stopping_patience:
                break

    # Load best weights
    best_cp = torch.load(best_checkpoint_path, map_location=device)
    model.load_state_dict(best_cp["model_state_dict"])
    model.eval()

    # Save training history JSON
    history_path = config.models_dir / f"training_history_{model_name}.json"
    with open(history_path, "w", encoding="utf-8") as f:
        json.dump({
            "model_name": model_name,
            "best_epoch": best_epoch,
            "best_val_loss": best_val_loss,
            "final_train_loss": history["train_loss"][best_epoch - 1],
            "total_epochs_trained": len(history["epoch"]),
            "history": history,
        }, f, indent=2)

    meta = {
        "model_name": model_name,
        "best_epoch": best_epoch,
        "best_val_loss": best_val_loss,
        "train_loss_at_best": history["train_loss"][best_epoch - 1],
        "checkpoint_path": str(best_checkpoint_path),
        "history_path": str(history_path),
        "param_count": model.count_parameters(),
    }
    return model, meta


def run_training_experiments(config: AutoencoderConfig = DEFAULT_CONFIG) -> Dict[str, Any]:
    """
    Executes all training workflows:
      1. Approach A: Separate autoencoders per bearing.
      2. Approach B: One shared autoencoder across all bearings.
      3. Sensitivity Analysis on baseline ratio.
    """
    set_seed(config.random_seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Executing PyTorch training on device: {device}")

    train_df, val_df, test_df, scalers = load_prepared_splits(config)
    scaled_cols = config.scaled_features

    trained_models = {}
    model_summaries = []

    print("\n" + "=" * 65)
    print("APPROACH A: Bearing-Wise Autoencoder Models")
    print("=" * 65)

    for bearing in config.bearings:
        print(f"\n--- Training Separate Model: {bearing} ---")
        b_train = train_df[train_df["bearing_id"] == bearing]
        b_val = val_df[val_df["bearing_id"] == bearing]

        train_feats = b_train[scaled_cols].values
        val_feats = b_val[scaled_cols].values

        train_loader, val_loader = create_dataloaders(train_feats, val_feats, config.batch_size)

        model = VibrationAutoencoder(
            input_dim=config.input_dim,
            hidden_dim=config.hidden_dim,
            latent_dim=config.latent_dim,
            output_dim=config.output_dim,
            activation=config.activation,
            negative_slope=config.negative_slope,
            dropout_rate=config.dropout_rate,
        ).to(device)

        trained_model, summary = train_single_model(
            model=model,
            train_loader=train_loader,
            val_loader=val_loader,
            config=config,
            model_name=bearing,
            device=device,
        )
        summary["approach"] = "Separate (Bearing-Wise)"
        summary["train_samples"] = len(b_train)
        summary["val_samples"] = len(b_val)
        trained_models[bearing] = trained_model
        model_summaries.append(summary)

        print(
            f"[{bearing}] Best Epoch: {summary['best_epoch']}, "
            f"Train Loss: {summary['train_loss_at_best']:.6f}, "
            f"Val Loss: {summary['best_val_loss']:.6f}"
        )

    print("\n" + "=" * 65)
    print("APPROACH B: Shared Autoencoder Across All Bearings")
    print("=" * 65)

    shared_train_feats = train_df[scaled_cols].values
    shared_val_feats = val_df[scaled_cols].values

    shared_train_loader, shared_val_loader = create_dataloaders(
        shared_train_feats, shared_val_feats, config.batch_size
    )

    shared_model = VibrationAutoencoder(
        input_dim=config.input_dim,
        hidden_dim=config.hidden_dim,
        latent_dim=config.latent_dim,
        output_dim=config.output_dim,
        activation=config.activation,
        negative_slope=config.negative_slope,
        dropout_rate=config.dropout_rate,
    ).to(device)

    trained_shared, shared_summary = train_single_model(
        model=shared_model,
        train_loader=shared_train_loader,
        val_loader=shared_val_loader,
        config=config,
        model_name="SHARED",
        device=device,
    )
    shared_summary["approach"] = "Shared (Pooled Bearings)"
    shared_summary["train_samples"] = len(train_df)
    shared_summary["val_samples"] = len(val_df)
    trained_models["SHARED"] = trained_shared
    model_summaries.append(shared_summary)

    print(
        f"[SHARED] Best Epoch: {shared_summary['best_epoch']}, "
        f"Train Loss: {shared_summary['train_loss_at_best']:.6f}, "
        f"Val Loss: {shared_summary['best_val_loss']:.6f}"
    )

    # Compile Model Comparison Table
    comparison_df = pd.DataFrame(model_summaries)
    comparison_csv = config.models_dir / "model_comparison_summary.csv"
    comparison_json = config.models_dir / "model_comparison_summary.json"
    comparison_df.to_csv(comparison_csv, index=False)
    with open(comparison_json, "w", encoding="utf-8") as f:
        json.dump(model_summaries, f, indent=2)
    print(f"\nSaved model comparison summary: {comparison_csv}")

    # Baseline Sensitivity Analysis
    print("\n" + "=" * 65)
    print("SENSITIVITY ANALYSIS: Provisional Healthy Baseline Window")
    print("=" * 65)
    sensitivity_results = run_baseline_sensitivity_analysis(config, device)

    return {
        "models": trained_models,
        "summaries": model_summaries,
        "sensitivity": sensitivity_results,
    }


def run_baseline_sensitivity_analysis(
    config: AutoencoderConfig, device: torch.device
) -> List[Dict[str, Any]]:
    """
    Varies provisional training baseline ratio across 20%, 25%, 30%, 35%
    to evaluate stability of learned representations on BRG-01 and SHARED models.
    """
    from sklearn.preprocessing import RobustScaler

    # Re-read raw prepared dataset to re-split dynamically for sensitivity check
    full_df = pd.concat([
        pd.read_csv(config.data_dir / "train_features.csv"),
        pd.read_csv(config.data_dir / "val_features.csv"),
        pd.read_csv(config.data_dir / "test_features.csv"),
    ], ignore_index=True)
    full_df["timestamp"] = pd.to_datetime(full_df["timestamp"])
    full_df = full_df.sort_values(by=["bearing_id", "timestamp"]).reset_index(drop=True)

    ratios = [0.20, 0.25, 0.30, 0.35]
    results = []

    for ratio in ratios:
        # Evaluate on BRG-01 (critical bearing)
        b1_df = full_df[full_df["bearing_id"] == "BRG-01"].sort_values("timestamp").reset_index(drop=True)
        n = len(b1_df)
        train_n = int(n * ratio)
        val_n = int(n * 0.20)  # Fixed 20% validation window following train

        train_part = b1_df.iloc[:train_n].copy()
        val_part = b1_df.iloc[train_n:train_n + val_n].copy()

        scaler = RobustScaler()
        train_scaled = scaler.fit_transform(train_part[config.features])
        val_scaled = scaler.transform(val_part[config.features])

        train_loader, val_loader = create_dataloaders(train_scaled, val_scaled, config.batch_size)

        model = VibrationAutoencoder(
            input_dim=config.input_dim,
            hidden_dim=config.hidden_dim,
            latent_dim=config.latent_dim,
            output_dim=config.output_dim,
            activation=config.activation,
            negative_slope=config.negative_slope,
        ).to(device)

        _, meta = train_single_model(
            model=model,
            train_loader=train_loader,
            val_loader=val_loader,
            config=config,
            model_name=f"sensitivity_BRG01_ratio_{int(ratio*100)}",
            device=device,
        )

        results.append({
            "target": "BRG-01",
            "train_ratio": ratio,
            "train_obs": train_n,
            "val_obs": val_n,
            "best_epoch": meta["best_epoch"],
            "train_loss": meta["train_loss_at_best"],
            "val_loss": meta["best_val_loss"],
        })
        print(
            f"Sensitivity [BRG-01 Ratio {ratio*100:.0f}%]: "
            f"Train Obs={train_n}, Train Loss={meta['train_loss_at_best']:.6f}, Val Loss={meta['best_val_loss']:.6f}"
        )

    sens_csv = config.eval_dir / "baseline_sensitivity_analysis.csv"
    sens_json = config.eval_dir / "baseline_sensitivity_analysis.json"
    pd.DataFrame(results).to_csv(sens_csv, index=False)
    with open(sens_json, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Saved baseline sensitivity analysis: {sens_csv}")
    return results


if __name__ == "__main__":
    run_training_experiments()

