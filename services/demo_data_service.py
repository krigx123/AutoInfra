"""
AutoInfra: Mock Database Service
Mimics PostgreSQL relational database query endpoints using serialized Parquet/CSV artifacts.
Serves the predictions CSV when PostgreSQL is down and demo data is requested (?demo=1 or the web app switch).
"""

from pathlib import Path
from typing import Dict, Any, List, Optional
import pandas as pd


# Cache data paths
PREDICTIONS_CSV = Path("outputs/predictions/anomaly_predictions_shared.csv")
THRESHOLDS_JSON = Path("outputs/predictions/threshold_definitions.json")
TRAIN_CSV = Path("data/processed/train_features.csv")
VAL_CSV = Path("data/processed/val_features.csv")
TEST_CSV = Path("data/processed/test_features.csv")

_cached_df: Optional[pd.DataFrame] = None


def load_full_dataset() -> pd.DataFrame:
    """Loads prediction dataframe and standardizes datatypes."""
    global _cached_df
    if _cached_df is not None:
        return _cached_df

    if not PREDICTIONS_CSV.exists():
        raise FileNotFoundError(f"Missing predictions dataset at {PREDICTIONS_CSV}")

    df = pd.read_csv(PREDICTIONS_CSV)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    # Calculate clipping flag if max >= 4.99 or min <= -4.99
    if "clipping_flag" not in df.columns:
        df["clipping_flag"] = (df["max_value"] >= 4.99) | (df["min_value"] <= -4.99)

    _cached_df = df
    return _cached_df


def get_fleet_summary() -> Dict[str, Any]:
    """Provides high-level fleet health KPIs for Dashboard Page 1."""
    df = load_full_dataset()

    active_rigs = df["machine_id"].nunique()
    monitored_bearings = df["bearing_id"].nunique()
    total_samples = len(df)
    anomalies_df = df[df["anomaly_status"] == "POTENTIAL_ANOMALY"]
    flagged_anomalies = len(anomalies_df)
    clipping_events = int(df["clipping_flag"].sum())

    # Severity status per bearing
    bearing_status = []
    for brg in sorted(df["bearing_id"].unique()):
        brg_df = df[df["bearing_id"] == brg]
        brg_anomalies = len(brg_df[brg_df["anomaly_status"] == "POTENTIAL_ANOMALY"])
        last_row = brg_df.sort_values("timestamp").iloc[-1]

        status = "HEALTHY"
        if brg_anomalies > 50:
            status = "CRITICAL FAILURE"
        elif brg_anomalies > 0:
            status = "WARNING"

        bearing_status.append({
            "bearing_id": brg,
            "machine_id": last_row["machine_id"],
            "sensor_id": last_row["sensor_id"],
            "total_points": len(brg_df),
            "anomalies_flagged": brg_anomalies,
            "latest_rms": round(float(last_row["rms"]), 4),
            "latest_kurtosis": round(float(last_row["kurtosis"]), 3),
            "latest_mse": round(float(last_row["reconstruction_error"]), 4),
            "status": status,
        })

    return {
        "active_rigs": active_rigs,
        "monitored_bearings": monitored_bearings,
        "total_telemetry_points": total_samples,
        "flagged_anomalies": flagged_anomalies,
        "clipping_events": clipping_events,
        "pending_reviews": min(12, flagged_anomalies),
        "bearing_summary": pd.DataFrame(bearing_status),
    }


def get_machine_hierarchy() -> Dict[str, Any]:
    """Returns factory -> machine -> component -> sensor hierarchy for Dashboard Page 2."""
    return {
        "factory": {
            "id": "FAC-01",
            "name": "NASA Ames Prognostics Center",
            "location": "Moffett Field, CA",
        },
        "machine": {
            "id": "IMS-RIG-01",
            "name": "High-Speed Bearing Endurance Test Rig",
            "type": "Mechanical Test Bench (4 Bearings on Single Shaft)",
            "speed_rpm": 2000,
            "radial_load_lbs": 6000,
            "status": "OPERATIONAL",
            "commission_date": "2004-02-12",
        },
        "components": [
            {
                "id": "BRG-01",
                "name": "Bearing 1 (Shaft Position 1)",
                "type": "Rexnord ZA-2115 Double Row Spherical Roller Bearing",
                "sensor_id": "S-001",
                "channel": 1,
                "status": "FAILING (Outer Race Micro-Spalling)",
            },
            {
                "id": "BRG-02",
                "name": "Bearing 2 (Shaft Position 2)",
                "type": "Rexnord ZA-2115 Double Row Spherical Roller Bearing",
                "sensor_id": "S-002",
                "channel": 2,
                "status": "NORMAL",
            },
            {
                "id": "BRG-03",
                "name": "Bearing 3 (Shaft Position 3)",
                "type": "Rexnord ZA-2115 Double Row Spherical Roller Bearing",
                "sensor_id": "S-003",
                "channel": 3,
                "status": "NORMAL",
            },
            {
                "id": "BRG-04",
                "name": "Bearing 4 (Shaft Position 4)",
                "type": "Rexnord ZA-2115 Double Row Spherical Roller Bearing",
                "sensor_id": "S-004",
                "channel": 4,
                "status": "NORMAL",
            },
        ],
        "sensor_spec": {
            "type": "High-Frequency PCB Piezoelectric Accelerometer",
            "sampling_rate_hz": 20000,
            "samples_per_snapshot": 20480,
            "voltage_range": "±5.0 V",
            "sensitivity_mv_per_g": 10.0,
        },
    }


def get_bearing_ids() -> List[str]:
    """Returns sorted list of bearing IDs."""
    df = load_full_dataset()
    return sorted(df["bearing_id"].unique().tolist())


def get_telemetry_series(bearing_id: str = "BRG-01") -> pd.DataFrame:
    """Returns chronological vibration telemetry and reconstruction error for a bearing."""
    df = load_full_dataset()
    sub_df = df[df["bearing_id"] == bearing_id].sort_values("timestamp").copy()
    return sub_df


def get_recent_alerts(limit: int = 15) -> pd.DataFrame:
    """Returns latest flagged POTENTIAL_ANOMALY events."""
    df = load_full_dataset()
    anomalies = df[df["anomaly_status"] == "POTENTIAL_ANOMALY"].sort_values("timestamp", ascending=False)
    cols = [
        "timestamp", "machine_id", "bearing_id", "sensor_id",
        "reconstruction_error", "selected_threshold", "clipping_flag",
        "rms", "kurtosis", "peak_to_peak"
    ]
    return anomalies[cols].head(limit)


def get_anomaly_events(bearing_id: Optional[str] = None, status: Optional[str] = None) -> pd.DataFrame:
    """Queries anomaly events filtered by bearing or status."""
    df = load_full_dataset()
    if bearing_id:
        df = df[df["bearing_id"] == bearing_id]
    if status:
        df = df[df["anomaly_status"] == status]
    return df.sort_values("timestamp", ascending=False)
