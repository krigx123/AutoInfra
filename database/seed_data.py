"""
AutoInfra: Prediction CSV to PostgreSQL Ingestion Pipeline
Idempotently ingests shared autoencoder anomaly predictions into PostgreSQL.
"""

import logging
from pathlib import Path
from typing import Dict, Any, Optional
import uuid

import pandas as pd
from sqlalchemy.dialects.postgresql import insert

from database.connection import get_session
from database.models.models import (
    AnomalyEvent,
    Component,
    Factory,
    Machine,
    Sensor,
    SensorMapping,
)

logger = logging.getLogger("AutoInfra.DBIngest")

BASE_DIR = Path(__file__).resolve().parent.parent
CSV_PATH = BASE_DIR / "outputs" / "predictions" / "anomaly_predictions_shared.csv"

# Stable deterministic UUIDs make repeated executions safe and idempotent.
FACTORY_ID = uuid.uuid5(uuid.NAMESPACE_DNS, "autoinfra.ims.dataset.facility")
MACHINE_ID = "IMS-RIG-01"
MODEL_VERSION = "ae_shared_v1.0"

EXPECTED_MAPPING = {
    "S-001": "BRG-01",
    "S-002": "BRG-02",
    "S-003": "BRG-03",
    "S-004": "BRG-04",
}

REQUIRED_COLUMNS = [
    "timestamp",
    "machine_id",
    "sensor_id",
    "bearing_id",
    "reconstruction_error",
    "selected_threshold",
    "anomaly_status",
    "error_rms",
    "error_kurtosis",
    "error_peak_to_peak",
]


def _compute_clipping_flag(row: Dict[str, Any]) -> bool:
    """Compute DAQ +/-5.0V saturation flag if min/max voltage columns are available."""
    if "clipping_flag" in row and pd.notna(row["clipping_flag"]):
        return bool(row["clipping_flag"])
    max_val = row.get("max_value")
    min_val = row.get("min_value")
    has_max = max_val is not None and pd.notna(max_val) and float(max_val) >= 4.99
    has_min = min_val is not None and pd.notna(min_val) and float(min_val) <= -4.99
    return bool(has_max or has_min)


def ingest_data(csv_path: Optional[Path] = None, skip_invalid_rows: bool = False) -> Dict[str, Any]:
    """
    Validate and idempotently ingest autoencoder anomaly predictions into PostgreSQL.
    Returns summary statistics of inserted vs. skipped records.
    """
    target_csv = Path(csv_path) if csv_path else CSV_PATH
    if not target_csv.exists():
        raise FileNotFoundError(f"Prediction CSV not found at {target_csv}")

    logger.info("Loading prediction dataset from %s", target_csv)
    df = pd.read_csv(target_csv)

    missing = set(REQUIRED_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"Missing CSV columns: {sorted(missing)}")

    invalid_rows = 0
    if df[REQUIRED_COLUMNS].isnull().any().any():
        if not skip_invalid_rows:
            raise ValueError("Required CSV fields contain missing values.")
        before = len(df)
        df = df.dropna(subset=REQUIRED_COLUMNS).copy()
        invalid_rows += before - len(df)

    valid_statuses = {"NORMAL", "POTENTIAL_ANOMALY"}
    bad_status_mask = ~df["anomaly_status"].isin(valid_statuses)
    if bad_status_mask.any():
        if not skip_invalid_rows:
            raise ValueError("Unexpected anomaly status found.")
        invalid_rows += int(bad_status_mask.sum())
        df = df[~bad_status_mask].copy()

    if not df.empty and set(df["machine_id"].unique()) != {MACHINE_ID}:
        raise ValueError("Unexpected machine ID found.")

    if not df.empty:
        actual_mapping = (
            df[["sensor_id", "bearing_id"]]
            .drop_duplicates()
            .set_index("sensor_id")["bearing_id"]
            .to_dict()
        )
        if not set(actual_mapping.items()).issubset(set(EXPECTED_MAPPING.items())):
            raise ValueError(f"Unexpected sensor mapping: {actual_mapping}")

    if df.duplicated(["machine_id", "bearing_id", "timestamp"]).any():
        if not skip_invalid_rows:
            raise ValueError("Duplicate prediction records found.")
        before = len(df)
        df = df.drop_duplicates(["machine_id", "bearing_id", "timestamp"]).copy()
        invalid_rows += before - len(df)

    # Source IMS timestamps represent UTC
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="raise")

    with get_session() as session:
        # 1. Factory
        session.execute(
            insert(Factory)
            .values(
                factory_id=FACTORY_ID,
                factory_name="NASA Ames Prognostics Center (IMS)",
                location="Moffett Field, CA (IMS Dataset 2)",
            )
            .on_conflict_do_nothing(index_elements=["factory_id"])
        )

        # 2. Machine
        session.execute(
            insert(Machine)
            .values(
                machine_id=MACHINE_ID,
                factory_id=FACTORY_ID,
                machine_name="IMS Test Rig 01",
                machine_type="Bearing Test Rig",
            )
            .on_conflict_do_nothing(index_elements=["machine_id"])
        )

        # 3. Components, Sensors, and Mappings
        for sensor_id, bearing_id in EXPECTED_MAPPING.items():
            session.execute(
                insert(Component)
                .values(
                    component_id=bearing_id,
                    machine_id=MACHINE_ID,
                    component_name=f"Bearing {bearing_id}",
                    component_type="Rexnord ZA-2115 Double Row Spherical Roller Bearing",
                )
                .on_conflict_do_nothing(index_elements=["component_id"])
            )

            session.execute(
                insert(Sensor)
                .values(
                    sensor_id=sensor_id,
                    sensor_name=f"Accelerometer {sensor_id}",
                    sensor_type="Vibration (PCB Piezoelectric)",
                    unit="g",
                )
                .on_conflict_do_nothing(index_elements=["sensor_id"])
            )

            mapping_id = uuid.uuid5(
                uuid.NAMESPACE_DNS,
                f"autoinfra.mapping.{sensor_id}.{bearing_id}",
            )
            session.execute(
                insert(SensorMapping)
                .values(
                    mapping_id=mapping_id,
                    sensor_id=sensor_id,
                    component_id=bearing_id,
                )
                .on_conflict_do_nothing(index_elements=["sensor_id", "component_id"])
            )

        # 4. Prediction Anomaly Events
        records = []
        for row in df.to_dict(orient="records"):
            event_time = row["timestamp"].to_pydatetime()
            telemetry_meta: Dict[str, Any] = {}
            for col in ("rms", "kurtosis", "peak_to_peak", "mean", "std_dev", "min_value", "max_value"):
                if col in row and pd.notna(row[col]):
                    telemetry_meta[col] = float(row[col])
            if "split" in row and pd.notna(row["split"]):
                telemetry_meta["split"] = str(row["split"])

            records.append({
                "event_id": uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"autoinfra:{row['machine_id']}:{row['bearing_id']}:{event_time.isoformat()}:{MODEL_VERSION}",
                ),
                "machine_id": row["machine_id"],
                "component_id": row["bearing_id"],
                "sensor_id": row["sensor_id"],
                "event_timestamp": event_time,
                "reconstruction_error": float(row["reconstruction_error"]),
                "anomaly_threshold": float(row["selected_threshold"]),
                "anomaly_status": row["anomaly_status"],
                "clipping_flag": _compute_clipping_flag(row),
                "model_version": MODEL_VERSION,
                "feature_errors": {
                    "rms": float(row["error_rms"]),
                    "kurtosis": float(row["error_kurtosis"]),
                    "peak_to_peak": float(row["error_peak_to_peak"]),
                    "telemetry": telemetry_meta,
                },
            })

        inserted = 0
        if records:
            result = session.execute(
                insert(AnomalyEvent)
                .values(records)
                .on_conflict_do_nothing(constraint="unique_anomaly_event")
            )
            inserted = int(result.rowcount or 0)
        session.commit()

    summary = {
        "csv_records": len(df),
        "inserted": inserted,
        "skipped_existing": len(df) - inserted,
        "invalid_rows_skipped": invalid_rows,
    }
    logger.info("Data ingestion completed: %s", summary)
    print(f"Ingestion complete: {summary}")
    return summary


if __name__ == "__main__":
    ingest_data()
