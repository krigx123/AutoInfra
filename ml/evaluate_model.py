"""
AutoInfra: Model Evaluation, Baseline Comparison, and Visualization Pipeline
Academic Project: AI-Driven Predictive Maintenance and Compliance Assistant

Generates:
  1. Systematic comparison against Phase 2 baselines (Robust Z-score / MAD and Isolation Forest).
  2. Late-stage clustering analysis (weak contextual ground truth).
  3. Sensor clipping / saturation impact analysis.
  4. The 7 required engineering visualizations with titles, timestamps, and annotations.
"""

import json
from pathlib import Path
from typing import Dict, List, Any

import matplotlib
matplotlib.use("Agg")  # Headless mode for WSL2
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.ensemble import IsolationForest

from ml.model_config import AutoencoderConfig, DEFAULT_CONFIG

BEARING_COLORS = {
    "BRG-01": "#d62728",  # Red (Degrading bearing)
    "BRG-02": "#1f77b4",  # Blue
    "BRG-03": "#ff7f0e",  # Orange (High transient kurtosis)
    "BRG-04": "#2ca02c",  # Green
}


def run_baselines_on_data(
    full_df: pd.DataFrame, config: AutoencoderConfig
) -> pd.DataFrame:
    """
    Reproduces Phase 2 baselines:
      1. Isolation Forest fitted on provisional healthy baseline (Train partition).
      2. Robust Z-score on RMS feature (Median and MAD from Train partition).
    """
    features = ["rms", "kurtosis"]
    baseline_records = []

    for bearing in config.bearings:
        b_df = full_df[full_df["bearing_id"] == bearing].sort_values("timestamp").reset_index(drop=True)
        train_baseline = b_df[b_df["split"] == "train"][features]

        # 1. Isolation Forest (contamination=0.03, random_state=42)
        iso = IsolationForest(contamination=0.03, random_state=config.random_seed)
        iso.fit(train_baseline)

        # Higher score = more anomalous
        iso_scores = -iso.decision_function(b_df[features])
        iso_preds = iso.predict(b_df[features])  # -1 = anomaly, 1 = normal
        b_df["iso_score"] = iso_scores
        b_df["iso_anomaly"] = iso_preds == -1

        # 2. Robust Z-Score on RMS
        train_rms = train_baseline["rms"]
        median_rms = train_rms.median()
        mad_rms = np.median(np.abs(train_rms - median_rms))
        if mad_rms > 0:
            robust_z = 0.6745 * (b_df["rms"] - median_rms) / mad_rms
        else:
            robust_z = (b_df["rms"] - median_rms) / (train_rms.std() + 1e-8)

        b_df["robust_z_rms"] = robust_z
        b_df["robust_z_anomaly"] = robust_z > config.robust_z_multiplier

        baseline_records.append(b_df)

    return pd.concat(baseline_records, ignore_index=True)


def plot_1_training_vs_validation_loss(config: AutoencoderConfig) -> Path:
    """Plot 1: Training versus validation loss curve."""
    fig, axes = plt.subplots(2, 3, figsize=(16, 9))
    axes = axes.flatten()

    models_to_plot = config.bearings + ["SHARED"]

    for i, model_name in enumerate(models_to_plot):
        ax = axes[i]
        hist_path = config.models_dir / f"training_history_{model_name}.json"
        if not hist_path.exists():
            continue

        with open(hist_path, "r", encoding="utf-8") as f:
            h_data = json.load(f)

        history = h_data["history"]
        best_epoch = h_data["best_epoch"]
        best_val = h_data["best_val_loss"]

        epochs = history["epoch"]
        train_loss = history["train_loss"]
        val_loss = history["val_loss"]

        color = BEARING_COLORS.get(model_name, "#9467bd")
        ax.plot(epochs, train_loss, label="Train Loss (MSE)", color="gray", linestyle="--", linewidth=1.3)
        ax.plot(epochs, val_loss, label="Val Loss (MSE)", color=color, linewidth=1.8)
        ax.axvline(best_epoch, color="black", linestyle=":", label=f"Best Checkpoint (Ep {best_epoch})")
        ax.scatter([best_epoch], [best_val], color="red", s=50, zorder=5)

        title_prefix = f"Bearing-Wise: {model_name}" if model_name != "SHARED" else "Shared Model (Pooled)"
        ax.set_title(f"{title_prefix}\nBest Val Loss: {best_val:.6f}", fontsize=11, fontweight="bold")
        ax.set_xlabel("Epoch", fontsize=9)
        ax.set_ylabel("Reconstruction Loss (MSE)", fontsize=9)
        ax.grid(True, linestyle="--", alpha=0.5)
        ax.legend(fontsize=8, loc="upper right")

    # Hide unused 6th subplot
    axes[5].axis("off")
    fig.suptitle(
        "AutoInfra: Autoencoder Training vs. Validation Loss Across Epochs\n"
        "(Early Stopping with Best Checkpoint Preservation)",
        fontsize=14, fontweight="bold"
    )
    plt.tight_layout()
    out_path = config.eval_dir / "plot1_training_vs_validation_loss.png"
    plt.savefig(out_path, dpi=300)
    plt.close()
    print(f"Generated Plot 1: {out_path}")
    return out_path


def plot_2_reconstruction_error_distribution(
    b_df: pd.DataFrame, config: AutoencoderConfig
) -> Path:
    """Plot 2: Reconstruction error distribution across partitions."""
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    axes = axes.flatten()

    for i, bearing in enumerate(config.bearings):
        ax = axes[i]
        sub = b_df[b_df["bearing_id"] == bearing]
        thresh = sub["selected_threshold"].iloc[0]

        for split, color in [("train", "#2ca02c"), ("val", "#1f77b4"), ("test", "#d62728")]:
            split_data = sub[sub["split"] == split]["reconstruction_error"]
            ax.hist(
                split_data, bins=35, alpha=0.45, density=True,
                label=f"{split.upper()} (N={len(split_data)})", color=color
            )
            sns.kdeplot(split_data, ax=ax, color=color, linewidth=1.5)

        ax.axvline(thresh, color="black", linestyle="--", linewidth=1.5, label=f"Threshold Q99 ({thresh:.4f})")
        ax.set_title(f"{bearing} Reconstruction Error Distribution", fontsize=11, fontweight="bold")
        ax.set_xlabel("Reconstruction MSE", fontsize=9)
        ax.set_ylabel("Empirical Density", fontsize=9)
        ax.legend(fontsize=8)
        ax.grid(True, linestyle="--", alpha=0.4)

    fig.suptitle(
        "AutoInfra: Reconstruction Error Distributions (Train vs Val vs Test)",
        fontsize=14, fontweight="bold"
    )
    plt.tight_layout()
    out_path = config.eval_dir / "plot2_reconstruction_error_distribution.png"
    plt.savefig(out_path, dpi=300)
    plt.close()
    print(f"Generated Plot 2: {out_path}")
    return out_path


def plot_3_reconstruction_error_timeline(
    b_df: pd.DataFrame, config: AutoencoderConfig
) -> Path:
    """Plot 3: Reconstruction error versus time for each bearing."""
    fig, axes = plt.subplots(4, 1, figsize=(15, 12), sharex=True)

    for i, bearing in enumerate(config.bearings):
        ax = axes[i]
        sub = b_df[b_df["bearing_id"] == bearing].sort_values("timestamp")
        color = BEARING_COLORS[bearing]

        ax.plot(sub["timestamp"], sub["reconstruction_error"], color=color, linewidth=1.2, label=f"{bearing} Recon Error")
        
        # Partition boundary lines
        val_start = sub[sub["split"] == "val"]["timestamp"].min()
        test_start = sub[sub["split"] == "test"]["timestamp"].min()

        if pd.notna(val_start):
            ax.axvline(val_start, color="gray", linestyle=":", alpha=0.8)
        if pd.notna(test_start):
            ax.axvline(test_start, color="blue", linestyle=":", alpha=0.8)

        thresh = sub["selected_threshold"].iloc[0]
        ax.axhline(thresh, color="black", linestyle="--", alpha=0.7, label=f"Threshold ({thresh:.4f})")

        ax.set_ylabel("MSE Error", fontsize=9)
        ax.set_title(f"{bearing} Reconstruction Error Over Time", fontsize=10, fontweight="bold")
        ax.grid(True, linestyle="--", alpha=0.4)
        ax.legend(loc="upper left", fontsize=8)

    axes[0].text(sub[sub["split"] == "train"]["timestamp"].median(), axes[0].get_ylim()[1]*0.85, "Train (30%)", fontsize=8, ha="center")
    axes[0].text(sub[sub["split"] == "val"]["timestamp"].median(), axes[0].get_ylim()[1]*0.85, "Val (20%)", fontsize=8, ha="center")
    axes[0].text(sub[sub["split"] == "test"]["timestamp"].median(), axes[0].get_ylim()[1]*0.85, "Test (50%)", fontsize=8, ha="center")

    axes[-1].set_xlabel("Timeline (UTC Timestamp)", fontsize=11)
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    fig.autofmt_xdate()
    fig.suptitle("AutoInfra: Reconstruction Error Timeline Across All Bearings", fontsize=14, fontweight="bold")
    plt.tight_layout()
    out_path = config.eval_dir / "plot3_reconstruction_error_timeline.png"
    plt.savefig(out_path, dpi=300)
    plt.close()
    print(f"Generated Plot 3: {out_path}")
    return out_path


def plot_4_threshold_vs_reconstruction_error(
    b_df: pd.DataFrame, config: AutoencoderConfig
) -> Path:
    """Plot 4: Anomaly threshold plotted against reconstruction error."""
    fig, axes = plt.subplots(4, 1, figsize=(15, 12), sharex=True)

    for i, bearing in enumerate(config.bearings):
        ax = axes[i]
        sub = b_df[b_df["bearing_id"] == bearing].sort_values("timestamp")
        color = BEARING_COLORS[bearing]

        ax.plot(sub["timestamp"], sub["reconstruction_error"], color=color, linewidth=1.1, label=f"{bearing} Reconstruction Error")
        
        # Highlight anomalies
        anom = sub[sub["anomaly_status"] == "POTENTIAL_ANOMALY"]
        ax.scatter(anom["timestamp"], anom["reconstruction_error"], color="black", s=22, zorder=5, label="POTENTIAL_ANOMALY")

        thresh = sub["selected_threshold"].iloc[0]
        ax.axhline(thresh, color="red", linestyle="--", linewidth=1.4, label=f"Selected Threshold (Val Q99: {thresh:.4f})")

        ax.set_ylabel("MSE Error", fontsize=9)
        ax.grid(True, linestyle="--", alpha=0.4)
        ax.legend(loc="upper left", fontsize=8)
        ax.set_title(f"{bearing}: Flagged Potential Anomalies vs. Threshold", fontsize=10, fontweight="bold")

    axes[-1].set_xlabel("Timeline (UTC Timestamp)", fontsize=11)
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    fig.autofmt_xdate()
    fig.suptitle(
        "AutoInfra: Selected Validation Threshold (Q99) vs. Reconstruction Error Over Time",
        fontsize=14, fontweight="bold"
    )
    plt.tight_layout()
    out_path = config.eval_dir / "plot4_anomaly_threshold_vs_reconstruction_error.png"
    plt.savefig(out_path, dpi=300)
    plt.close()
    print(f"Generated Plot 4: {out_path}")
    return out_path


def plot_5_bearing_anomaly_count_comparison(
    summary_df: pd.DataFrame, config: AutoencoderConfig
) -> Path:
    """Plot 5: Bearing-wise anomaly count comparison across methods."""
    fig, ax = plt.subplots(figsize=(12, 6))

    methods = ["Autoencoder (Bearing-Wise)", "Autoencoder (Shared)", "Isolation Forest", "Robust Z-Score"]
    x = np.arange(len(config.bearings))
    width = 0.2

    for i, method in enumerate(methods):
        counts = []
        for b in config.bearings:
            m_sub = summary_df[(summary_df["bearing_id"] == b) & (summary_df["method"] == method)]
            counts.append(m_sub["total_anomalies"].values[0] if len(m_sub) > 0 else 0)
        ax.bar(x + (i - 1.5) * width, counts, width, label=method, alpha=0.9)

    ax.set_title("AutoInfra: Bearing-Wise Anomaly Count Comparison Across Detection Methods", fontsize=13, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(config.bearings, fontsize=11, fontweight="bold")
    ax.set_ylabel("Total Anomaly Flags (out of 984)", fontsize=11)
    ax.grid(True, linestyle="--", alpha=0.5, axis="y")
    ax.legend(fontsize=9)

    plt.tight_layout()
    out_path = config.eval_dir / "plot5_bearing_anomaly_count_comparison.png"
    plt.savefig(out_path, dpi=300)
    plt.close()
    print(f"Generated Plot 5: {out_path}")
    return out_path


def plot_6_ae_vs_isolation_forest_comparison(
    merged_df: pd.DataFrame, config: AutoencoderConfig
) -> Path:
    """Plot 6: Autoencoder versus Isolation Forest anomaly agreement timeline."""
    fig, axes = plt.subplots(4, 1, figsize=(15, 12), sharex=True)

    for i, bearing in enumerate(config.bearings):
        ax = axes[i]
        b_df = merged_df[merged_df["bearing_id"] == bearing].sort_values("timestamp")

        ae_flags = b_df["anomaly_status"] == "POTENTIAL_ANOMALY"
        iso_flags = b_df["iso_anomaly"]

        both = ae_flags & iso_flags
        ae_only = ae_flags & (~iso_flags)
        iso_only = (~ae_flags) & iso_flags
        neither = (~ae_flags) & (~iso_flags)

        ax.scatter(b_df[both]["timestamp"], [3] * both.sum(), color="green", s=25, label="Both Flagged (Consensus)", marker="o")
        ax.scatter(b_df[ae_only]["timestamp"], [2] * ae_only.sum(), color="#d62728", s=25, label="AE Only", marker="^")
        ax.scatter(b_df[iso_only]["timestamp"], [1] * iso_only.sum(), color="#1f77b4", s=25, label="Isolation Forest Only", marker="s")

        ax.set_yticks([1, 2, 3])
        ax.set_yticklabels(["IsoForest Only", "AE Only", "Consensus"], fontsize=8)
        ax.set_ylim(0.5, 3.8)
        ax.set_title(f"{bearing} Detection Concordance Timeline", fontsize=10, fontweight="bold")
        ax.grid(True, linestyle="--", alpha=0.4)
        if i == 0:
            ax.legend(loc="upper left", fontsize=8)

    axes[-1].set_xlabel("Timeline (UTC Timestamp)", fontsize=11)
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    fig.autofmt_xdate()
    fig.suptitle(
        "AutoInfra: Anomaly Agreement & Disagreement Timeline (Autoencoder vs. Isolation Forest)",
        fontsize=14, fontweight="bold"
    )
    plt.tight_layout()
    out_path = config.eval_dir / "plot6_autoencoder_vs_isolation_forest_comparison.png"
    plt.savefig(out_path, dpi=300)
    plt.close()
    print(f"Generated Plot 6: {out_path}")
    return out_path


def plot_7_bearing1_degradation_pattern_analysis(
    b1_df: pd.DataFrame, config: AutoencoderConfig
) -> Path:
    """Plot 7: Deep-dive Bearing 1 degradation-pattern analysis with clipping annotation."""
    fig, axes = plt.subplots(4, 1, figsize=(15, 12), sharex=True)

    # 1. Physical features: RMS and Kurtosis
    ax1 = axes[0]
    ax1.plot(b1_df["timestamp"], b1_df["rms"], color="#d62728", linewidth=1.3, label="RMS (g)")
    ax1.set_ylabel("RMS (g)", color="#d62728", fontsize=9)
    ax1_twin = ax1.twinx()
    ax1_twin.plot(b1_df["timestamp"], b1_df["kurtosis"], color="#ff7f0e", linestyle="--", linewidth=1.1, label="Kurtosis")
    ax1_twin.set_ylabel("Excess Kurtosis", color="#ff7f0e", fontsize=9)
    ax1.set_title("BRG-01 Physical Vibration Dynamics (RMS and Excess Kurtosis)", fontsize=10, fontweight="bold")
    ax1.grid(True, linestyle="--", alpha=0.4)

    # 2. Overall Reconstruction Error
    ax2 = axes[1]
    ax2.plot(b1_df["timestamp"], b1_df["reconstruction_error"], color="#9467bd", linewidth=1.3, label="Autoencoder MSE")
    thresh = b1_df["selected_threshold"].iloc[0]
    ax2.axhline(thresh, color="black", linestyle="--", label=f"Threshold ({thresh:.4f})")
    ax2.set_ylabel("Recon Error (MSE)", fontsize=9)
    ax2.set_title("BRG-01 Total Reconstruction Error Progression", fontsize=10, fontweight="bold")
    ax2.grid(True, linestyle="--", alpha=0.4)
    ax2.legend(loc="upper left", fontsize=8)

    # 3. Feature-level squared errors
    ax3 = axes[2]
    ax3.plot(b1_df["timestamp"], b1_df["error_rms"], label="RMS Error Component", color="#d62728", alpha=0.8)
    ax3.plot(b1_df["timestamp"], b1_df["error_kurtosis"], label="Kurtosis Error Component", color="#ff7f0e", alpha=0.8)
    ax3.plot(b1_df["timestamp"], b1_df["error_peak_to_peak"], label="Peak-to-Peak Error Component", color="#2ca02c", alpha=0.8)
    ax3.set_ylabel("Squared Error", fontsize=9)
    ax3.set_title("BRG-01 Decomposed Feature-Level Reconstruction Errors", fontsize=10, fontweight="bold")
    ax3.grid(True, linestyle="--", alpha=0.4)
    ax3.legend(loc="upper left", fontsize=8)

    # 4. Sensor Clipping Events Investigation
    ax4 = axes[3]
    ax4.plot(b1_df["timestamp"], b1_df["max_value"], label="Max Raw Signal Voltage", color="blue", alpha=0.85)
    ax4.plot(b1_df["timestamp"], b1_df["min_value"], label="Min Raw Signal Voltage", color="purple", alpha=0.85)
    ax4.axhline(4.99, color="red", linestyle=":", label="DAQ Saturation Limit (+/- 5.0V)")
    ax4.axhline(-4.99, color="red", linestyle=":")
    
    # Annotate the two saturation events
    clip_pts = b1_df[(b1_df["max_value"] >= 4.99) | (b1_df["min_value"] <= -4.99)]
    for _, row in clip_pts.iterrows():
        t = row["timestamp"]
        v = row["max_value"]
        ax4.annotate(
            f"DAQ Saturated\n({t.strftime('%m-%d %H:%M')})",
            xy=(t, v),
            xytext=(t - pd.Timedelta(hours=14), v * 0.75),
            arrowprops=dict(facecolor="black", arrowstyle="->", lw=1.2),
            fontweight="bold", fontsize=8,
            bbox=dict(boxstyle="round,pad=0.2", fc="yellow", alpha=0.8)
        )

    ax4.set_ylabel("Raw Volts (V)", fontsize=9)
    ax4.set_xlabel("Timeline (UTC Timestamp)", fontsize=11)
    ax4.set_title("BRG-01 Sensor Clipping / DAQ Range Saturation Check", fontsize=10, fontweight="bold")
    ax4.grid(True, linestyle="--", alpha=0.4)
    ax4.legend(loc="lower left", fontsize=8)

    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    fig.autofmt_xdate()
    fig.suptitle(
        "AutoInfra: Bearing 1 Outer-Race Degradation-Pattern Deep Dive\n"
        "(Physical Dynamics, Reconstruction Breakdown, and DAQ Clipping Ceilings)",
        fontsize=14, fontweight="bold"
    )
    plt.tight_layout()
    out_path = config.eval_dir / "plot7_bearing1_degradation_pattern_analysis.png"
    plt.savefig(out_path, dpi=300)
    plt.close()
    print(f"Generated Plot 7: {out_path}")
    return out_path


def run_comprehensive_evaluation(config: AutoencoderConfig = DEFAULT_CONFIG):
    """Executes full evaluation, comparison with baselines, and generates all 7 figures."""
    print("\n" + "=" * 65)
    print("COMPREHENSIVE MODEL EVALUATION & BASELINE COMPARISON")
    print("=" * 65)

    # 1. Load predictions
    b_preds_path = config.predictions_dir / "anomaly_predictions_bearingwise.csv"
    shared_preds_path = config.predictions_dir / "anomaly_predictions_shared.csv"

    if not (b_preds_path.exists() and shared_preds_path.exists()):
        raise FileNotFoundError("Prediction files not found. Run anomaly_detector.py first.")

    b_df = pd.read_csv(b_preds_path)
    shared_df = pd.read_csv(shared_preds_path)
    b_df["timestamp"] = pd.to_datetime(b_df["timestamp"])
    shared_df["timestamp"] = pd.to_datetime(shared_df["timestamp"])

    # 2. Run and join baselines
    print("Computing Phase 2 baselines (Isolation Forest & Robust Z-score)...")
    baseline_df = run_baselines_on_data(b_df, config)

    # Merge into a single comprehensive table
    merged = b_df.copy()
    merged["iso_score"] = baseline_df["iso_score"]
    merged["iso_anomaly"] = baseline_df["iso_anomaly"]
    merged["robust_z_rms"] = baseline_df["robust_z_rms"]
    merged["robust_z_anomaly"] = baseline_df["robust_z_anomaly"]
    merged["shared_reconstruction_error"] = shared_df["reconstruction_error"]
    merged["shared_anomaly_status"] = shared_df["anomaly_status"]

    # 3. Anomaly Count and Late-Clustering Summary
    summary_rows = []
    comparison_metrics = []

    for bearing in config.bearings:
        sub = merged[merged["bearing_id"] == bearing].sort_values("timestamp").reset_index(drop=True)
        n_total = len(sub)
        n_test = len(sub[sub["split"] == "test"])
        late_sub = sub.iloc[-184:]  # Last 184 observations (Feb 18-19)

        methods_dict = {
            "Autoencoder (Bearing-Wise)": sub["anomaly_status"] == "POTENTIAL_ANOMALY",
            "Autoencoder (Shared)": sub["shared_anomaly_status"] == "POTENTIAL_ANOMALY",
            "Isolation Forest": sub["iso_anomaly"],
            "Robust Z-Score": sub["robust_z_anomaly"],
        }

        for m_name, flags in methods_dict.items():
            tot_anom = int(flags.sum())
            test_anom = int(flags[sub["split"] == "test"].sum())
            late_anom = int(flags.iloc[-184:].sum())
            late_ratio = (late_anom / tot_anom * 100.0) if tot_anom > 0 else 0.0

            summary_rows.append({
                "bearing_id": bearing,
                "method": m_name,
                "total_records": n_total,
                "test_records": n_test,
                "total_anomalies": tot_anom,
                "test_anomalies": test_anom,
                "test_anomaly_rate_pct": round(test_anom / n_test * 100.0, 2),
                "late_stage_anomalies (last 184)": late_anom,
                "late_clustering_pct": round(late_ratio, 2),
            })

        # Pairwise Jaccard Agreement between AE (Bearing-wise) and Baselines
        ae_flags = methods_dict["Autoencoder (Bearing-Wise)"]
        for other_name in ["Autoencoder (Shared)", "Isolation Forest", "Robust Z-Score"]:
            other_flags = methods_dict[other_name]
            intersection = (ae_flags & other_flags).sum()
            union = (ae_flags | other_flags).sum()
            jaccard = (intersection / union) if union > 0 else 1.0
            concordance = (ae_flags == other_flags).mean() * 100.0

            comparison_metrics.append({
                "bearing_id": bearing,
                "reference_method": "Autoencoder (Bearing-Wise)",
                "compared_method": other_name,
                "intersection_count": int(intersection),
                "union_count": int(union),
                "jaccard_similarity": round(float(jaccard), 4),
                "concordance_pct": round(float(concordance), 2),
            })

    summary_table = pd.DataFrame(summary_rows)
    metrics_table = pd.DataFrame(comparison_metrics)

    summary_csv = config.eval_dir / "anomaly_counts_and_clustering_summary.csv"
    metrics_csv = config.eval_dir / "baseline_comparison_metrics.csv"
    summary_table.to_csv(summary_csv, index=False)
    metrics_table.to_csv(metrics_csv, index=False)
    print(f"Saved: {summary_csv}")
    print(f"Saved: {metrics_csv}")

    # 4. Sensor Clipping Impact Analysis
    clipping_events = merged[(merged["max_value"] >= 4.99) | (merged["min_value"] <= -4.99)]
    clip_cols = [
        "timestamp", "bearing_id", "rms", "kurtosis", "peak_to_peak",
        "min_value", "max_value", "reconstruction_error", "selected_threshold",
        "anomaly_status", "iso_anomaly", "robust_z_anomaly"
    ]
    clipping_report = clipping_events[clip_cols]
    clip_csv = config.eval_dir / "clipping_impact_analysis.csv"
    clipping_report.to_csv(clip_csv, index=False)
    print(f"Saved: {clip_csv}")

    # 5. Generate all 7 visualizations
    print("\n--- Generating Required Visualizations ---")
    plot_1_training_vs_validation_loss(config)
    plot_2_reconstruction_error_distribution(b_df, config)
    plot_3_reconstruction_error_timeline(b_df, config)
    plot_4_threshold_vs_reconstruction_error(b_df, config)
    plot_5_bearing_anomaly_count_comparison(summary_table, config)
    plot_6_ae_vs_isolation_forest_comparison(merged, config)
    b1_df = merged[merged["bearing_id"] == "BRG-01"].sort_values("timestamp").reset_index(drop=True)
    plot_7_bearing1_degradation_pattern_analysis(b1_df, config)

    print("\nComprehensive Evaluation and Visualization Suite Completed!")
    return {
        "summary": summary_table,
        "metrics": metrics_table,
        "clipping": clipping_report,
    }


if __name__ == "__main__":
    run_comprehensive_evaluation()
