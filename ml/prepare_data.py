#!/usr/bin/env python3
"""
AutoInfra: Data Preparation and Preprocessing for PyTorch Anomaly Detection
Academic Project: AI-Driven Predictive Maintenance and Compliance Assistant
for Industrial Infrastructure.

Dataset: IMS Bearing Dataset 2 (2nd_test)
HDFS Path: hdfs://localhost:9000/autoinfra/processed/features/ims_dataset2
Output Path: data/processed/
"""

import json
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.preprocessing import RobustScaler, StandardScaler
from pyspark.sql import SparkSession

# Paths
import os

# Output of spark/feature_engineering.py (its features/ sub-folder; older runs wrote the folder itself)
HDFS_PATH = os.getenv("AUTOINFRA_FEATURES_PATH", "hdfs://localhost:9000/autoinfra/processed/features/ims_dataset2")
PROCESSED_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

# Selected features based on Advanced EDA (eliminating multicollinearity)
# 'std_dev' has r = 0.9999 with 'rms' and is dropped.
# 'rms', 'kurtosis', and 'peak_to_peak' provide complementary physical dimensions.
SELECTED_FEATURES = ["rms", "kurtosis", "peak_to_peak"]
METADATA_COLS = ["timestamp", "machine_id", "sensor_id", "bearing_id", "channel"]
BEARINGS = ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]

# Chronological split proportions (per bearing: 984 total observations)
# Train: 30% (first ~295 obs, Feb 12 10:32 to Feb 14 11:32) - Provisional healthy baseline
# Val:   20% (next ~197 obs, Feb 14 11:42 to Feb 16 00:22) - Validation & threshold tuning
# Test:  50% (final ~492 obs, Feb 16 00:32 to Feb 19 06:22) - Degradation & fault evaluation
TRAIN_RATIO = 0.30
VAL_RATIO = 0.20


def load_features_from_hdfs() -> pd.DataFrame:
    """Reads the Parquet features from HDFS using PySpark."""
    print("Reading features from HDFS via PySpark...")
    spark = (
        SparkSession.builder
        .appName("AutoInfra-DataPreparation")
        .master(os.getenv("SPARK_MASTER", "local[*]"))
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")

    try:
        try:
            spark_df = spark.read.parquet(HDFS_PATH.rstrip("/") + "/features")
        except Exception:  # layout written before the job split features/aggregates/quality
            spark_df = spark.read.parquet(HDFS_PATH)
        df = spark_df.toPandas()
    finally:
        spark.stop()

    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values(by=["bearing_id", "timestamp"]).reset_index(drop=True)
    return df


def prepare_and_split_data(df: pd.DataFrame):
    """
    Performs chronological splitting per bearing, fits scaler strictly on training data,
    and produces leakage-free train, validation, and test datasets.
    """
    print("\n--- Chronological Splitting & Scaler Fitting ---")
    train_dfs = []
    val_dfs = []
    test_dfs = []
    
    # Store fitted scalers per bearing (to accommodate individual sensor baselines)
    bearing_scalers = {}
    
    # Also fit a pooled baseline scaler for shared autoencoder experiments
    pooled_train_features = []

    split_metadata = {
        "generation_time": datetime.now().isoformat(),
        "selected_features": SELECTED_FEATURES,
        "metadata_columns": METADATA_COLS,
        "split_ratios": {"train": TRAIN_RATIO, "val": VAL_RATIO, "test": 1.0 - TRAIN_RATIO - VAL_RATIO},
        "bearings": {},
        "provisional_baseline_caveat": (
            "The initial 30% window (timestamps 1-295) is treated as a PROVISIONAL healthy baseline. "
            "Because physical test-rig data may contain early infant mortality or initial bedding-in "
            "transients, sensitivity analyses varying baseline size (20% to 35%) are recommended."
        )
    }

    for bearing in sorted(df["bearing_id"].unique()):  # every bearing present in the data
        b_df = df[df["bearing_id"] == bearing].sort_values("timestamp").reset_index(drop=True)
        n = len(b_df)
        train_idx = int(n * TRAIN_RATIO)
        val_idx = int(n * (TRAIN_RATIO + VAL_RATIO))

        b_train = b_df.iloc[:train_idx].copy()
        b_val = b_df.iloc[train_idx:val_idx].copy()
        b_test = b_df.iloc[val_idx:].copy()

        # Fit RobustScaler STRICTLY on b_train
        scaler = RobustScaler()
        scaler.fit(b_train[SELECTED_FEATURES])
        bearing_scalers[bearing] = scaler

        # Transform each split
        for col in SELECTED_FEATURES:
            scaled_col = f"{col}_scaled"
            train_scaled = scaler.transform(b_train[SELECTED_FEATURES])
            val_scaled = scaler.transform(b_val[SELECTED_FEATURES])
            test_scaled = scaler.transform(b_test[SELECTED_FEATURES])

            for i, feat in enumerate(SELECTED_FEATURES):
                b_train[f"{feat}_scaled"] = train_scaled[:, i]
                b_val[f"{feat}_scaled"] = val_scaled[:, i]
                b_test[f"{feat}_scaled"] = test_scaled[:, i]

        train_dfs.append(b_train)
        val_dfs.append(b_val)
        test_dfs.append(b_test)
        pooled_train_features.append(b_train[SELECTED_FEATURES])

        split_metadata["bearings"][bearing] = {
            "total_records": n,
            "train_records": len(b_train),
            "train_time_range": [b_train["timestamp"].min().isoformat(), b_train["timestamp"].max().isoformat()],
            "val_records": len(b_val),
            "val_time_range": [b_val["timestamp"].min().isoformat(), b_val["timestamp"].max().isoformat()],
            "test_records": len(b_test),
            "test_time_range": [b_test["timestamp"].min().isoformat(), b_test["timestamp"].max().isoformat()],
            "scaler_center": scaler.center_.tolist(),
            "scaler_scale": scaler.scale_.tolist(),
        }

        print(f"{bearing} split: Train={len(b_train)}, Val={len(b_val)}, Test={len(b_test)}")

    # Combine into unified split tables
    train_final = pd.concat(train_dfs, ignore_index=True)
    val_final = pd.concat(val_dfs, ignore_index=True)
    test_final = pd.concat(test_dfs, ignore_index=True)

    # Fit a pooled global scaler as well
    global_scaler = RobustScaler()
    all_train_feats = pd.concat(pooled_train_features, ignore_index=True)
    global_scaler.fit(all_train_feats)
    bearing_scalers["GLOBAL"] = global_scaler

    # Save artifacts
    print("\nSaving prepared datasets and scalers to data/processed/...")
    
    # Save scalers
    scaler_path = PROCESSED_DIR / "bearing_scalers.joblib"
    joblib.dump(bearing_scalers, scaler_path)
    print(f"Saved scalers: {scaler_path}")

    # Save split Parquet files
    train_parquet = PROCESSED_DIR / "train_features.parquet"
    val_parquet = PROCESSED_DIR / "val_features.parquet"
    test_parquet = PROCESSED_DIR / "test_features.parquet"

    train_final.to_parquet(train_parquet, index=False)
    val_final.to_parquet(val_parquet, index=False)
    test_final.to_parquet(test_parquet, index=False)
    print(f"Saved: {train_parquet} ({len(train_final)} rows)")
    print(f"Saved: {val_parquet} ({len(val_final)} rows)")
    print(f"Saved: {test_parquet} ({len(test_final)} rows)")

    # Save CSVs for quick inspection
    train_final.to_csv(PROCESSED_DIR / "train_features.csv", index=False)
    val_final.to_csv(PROCESSED_DIR / "val_features.csv", index=False)
    test_final.to_csv(PROCESSED_DIR / "test_features.csv", index=False)

    # Save metadata JSON
    meta_path = PROCESSED_DIR / "dataset_split_metadata.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(split_metadata, f, indent=2)
    print(f"Saved metadata: {meta_path}")

    print("\nData preparation completed successfully without data leakage!")


def main():
    print("=" * 70)
    print("AutoInfra: Data Preparation Pipeline for PyTorch Anomaly Detection")
    print("=" * 70)
    df = load_features_from_hdfs()
    prepare_and_split_data(df)


if __name__ == "__main__":
    main()

