
import uuid
from pathlib import Path

import pandas as pd
from sqlalchemy.dialects.postgresql import insert

from database.connection import SessionLocal
from database.models.models import (
    Factory,
    Machine,
    Component,
    Sensor,
    SensorMapping,
    AnomalyEvent,
)

BASE_DIR = Path(__file__).resolve().parent.parent
CSV_PATH = BASE_DIR / "outputs" / "predictions" / "anomaly_predictions_shared.csv"

# Stable IDs make repeated executions safe.
FACTORY_ID = uuid.uuid5(uuid.NAMESPACE_DNS, "autoinfra.ims.dataset.facility")
MACHINE_ID = "IMS-RIG-01"
MODEL_VERSION = "ae_shared_v1.0"


def ingest_data():
    print("Loading prediction dataset...")

    df = pd.read_csv(CSV_PATH)

    required_columns = [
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

    missing = set(required_columns) - set(df.columns)
    if missing:
        raise ValueError(f"Missing CSV columns: {sorted(missing)}")

    if df[required_columns].isnull().any().any():
        raise ValueError("Required CSV fields contain missing values.")

    if set(df["anomaly_status"].unique()) - {
        "NORMAL",
        "POTENTIAL_ANOMALY",
    }:
        raise ValueError("Unexpected anomaly status found.")

    if set(df["machine_id"].unique()) != {MACHINE_ID}:
        raise ValueError("Unexpected machine ID found.")

    expected_mapping = {
        "S-001": "BRG-01",
        "S-002": "BRG-02",
        "S-003": "BRG-03",
        "S-004": "BRG-04",
    }

    actual_mapping = (
        df[["sensor_id", "bearing_id"]]
        .drop_duplicates()
        .set_index("sensor_id")["bearing_id"]
        .to_dict()
    )

    if actual_mapping != expected_mapping:
        raise ValueError(f"Unexpected sensor mapping: {actual_mapping}")

    if df.duplicated(
        ["machine_id", "bearing_id", "timestamp"]
    ).any():
        raise ValueError("Duplicate prediction records found.")

    # Explicit assumption: source timestamps represent UTC.
    df["timestamp"] = pd.to_datetime(
        df["timestamp"], utc=True, errors="raise"
    )

    with SessionLocal() as session:
        try:
            # 1. Factory
            session.execute(
                insert(Factory)
                .values(
                    factory_id=FACTORY_ID,
                    factory_name="IMS Dataset Facility (Placeholder)",
                    location="Dataset metadata placeholder",
                )
                .on_conflict_do_nothing(
                    index_elements=["factory_id"]
                )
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
                .on_conflict_do_nothing(
                    index_elements=["machine_id"]
                )
            )

            # 3. Components and sensors
            for sensor_id, bearing_id in expected_mapping.items():
                session.execute(
                    insert(Component)
                    .values(
                        component_id=bearing_id,
                        machine_id=MACHINE_ID,
                        component_name=f"Bearing {bearing_id}",
                        component_type="Bearing",
                    )
                    .on_conflict_do_nothing(
                        index_elements=["component_id"]
                    )
                )

                session.execute(
                    insert(Sensor)
                    .values(
                        sensor_id=sensor_id,
                        sensor_name=f"Sensor {sensor_id}",
                        sensor_type="Vibration",
                        unit="Dataset-defined",
                    )
                    .on_conflict_do_nothing(
                        index_elements=["sensor_id"]
                    )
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
                    .on_conflict_do_nothing(
                        index_elements=["sensor_id", "component_id"]
                    )
                )

            # 4. Prediction events
            records = []

            for row in df.to_dict(orient="records"):
                event_time = row["timestamp"].to_pydatetime()

                records.append({
                    "event_id": uuid.uuid5(
                        uuid.NAMESPACE_URL,
                        (
                            f"autoinfra:{row['machine_id']}:"
                            f"{row['bearing_id']}:{event_time.isoformat()}:"
                            f"{MODEL_VERSION}"
                        ),
                    ),
                    "machine_id": row["machine_id"],
                    "component_id": row["bearing_id"],
                    "sensor_id": row["sensor_id"],
                    "event_timestamp": event_time,
                    "reconstruction_error": float(
                        row["reconstruction_error"]
                    ),
                    "anomaly_threshold": float(
                        row["selected_threshold"]
                    ),
                    "anomaly_status": row["anomaly_status"],
                    "clipping_flag": False,
                    "model_version": MODEL_VERSION,
                    "feature_errors": {
                        "rms": float(row["error_rms"]),
                        "kurtosis": float(row["error_kurtosis"]),
                        "peak_to_peak": float(
                            row["error_peak_to_peak"]
                        ),
                    },
                })

            result = session.execute(
                insert(AnomalyEvent)
                .values(records)
                .on_conflict_do_nothing(
                    constraint="unique_anomaly_event"
                )
            )

            inserted = result.rowcount
            session.commit()

            print("\nData ingestion completed!")
            print(f"CSV records: {len(df)}")
            print(f"New anomaly records inserted: {inserted}")
            print(f"Existing records skipped: {len(df) - inserted}")

        except Exception:
            session.rollback()
            raise

    print("\nVerifying database...")

    with SessionLocal() as session:
        print("Factories:", session.query(Factory).count())
        print("Machines:", session.query(Machine).count())
        print("Components:", session.query(Component).count())
        print("Sensors:", session.query(Sensor).count())
        print("Sensor mappings:", session.query(SensorMapping).count())
        print("Anomaly events:", session.query(AnomalyEvent).count())


if __name__ == "__main__":
    ingest_data()
