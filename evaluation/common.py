"""Shared helpers for the Phase 6 evaluation scripts."""

from __future__ import annotations

import json
import os
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

OUT_DIR = REPO_ROOT / "outputs" / "evaluation_phase6"
PREDICTIONS = {
    "shared": REPO_ROOT / "outputs" / "predictions" / "anomaly_predictions_shared.csv",
    "bearingwise": REPO_ROOT / "outputs" / "predictions" / "anomaly_predictions_bearingwise.csv",
}
SIGNAL_LOSS_RMS_G = 0.01  # same cut-off as services/iso_estimator.SIGNAL_LOSS_RMS_G


def out_dir(sub: str = "") -> Path:
    p = OUT_DIR / sub if sub else OUT_DIR
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_predictions(approach: str = "shared") -> pd.DataFrame:
    df = pd.read_csv(PREDICTIONS[approach], parse_dates=["timestamp"])
    df["is_anomaly"] = df["anomaly_status"].eq("POTENTIAL_ANOMALY")
    df["signal_loss"] = df["rms"] < SIGNAL_LOSS_RMS_G
    df["clipping_flag"] = (df["min_value"] <= -4.99) | (df["max_value"] >= 4.99)
    return df.sort_values(["bearing_id", "timestamp"]).reset_index(drop=True)


def run_metadata() -> Dict[str, Any]:
    """Environment facts recorded next to every result file."""
    meta: Dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
    }
    manifest = REPO_ROOT / "outputs" / "faiss_index" / "index_manifest.json"
    if manifest.exists():
        meta["embedding_engine"] = json.loads(manifest.read_text(encoding="utf-8")).get("embedding_engine")
    meta["llm_keys_present"] = {k: bool(os.getenv(k)) for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY")}
    return meta


def write_json(path: Path, obj: Any) -> None:
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8")


def event_from_row(row: pd.Series):
    """Build an AnomalyEventPayload from a predictions/anomaly_events row."""
    from integration.contracts.interfaces import AnomalyEventPayload

    return AnomalyEventPayload(
        machine_id=str(row.get("machine_id", "IMS-RIG-01")),
        component_id=str(row["bearing_id"]),
        sensor_id=str(row.get("sensor_id", "S-001")),
        timestamp=pd.Timestamp(row["timestamp"]).tz_localize("UTC").isoformat()
        if pd.Timestamp(row["timestamp"]).tzinfo is None else pd.Timestamp(row["timestamp"]).isoformat(),
        reconstruction_error=float(row["reconstruction_error"]),
        anomaly_threshold=float(row["selected_threshold"]),
        anomaly_status=str(row["anomaly_status"]),
        clipping_flag=bool(row.get("clipping_flag", False)),
        model_version="ae_shared_v1.0",
        feature_errors={"rms": float(row.get("error_rms", 0.0)), "kurtosis": float(row.get("error_kurtosis", 0.0)),
                        "peak_to_peak": float(row.get("error_peak_to_peak", 0.0))},
        telemetry={k: float(row[k]) for k in ("rms", "kurtosis", "peak_to_peak", "min_value", "max_value") if k in row},
    )
