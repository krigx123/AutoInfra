"""
Seed the industrial demonstration facility into PostgreSQL (safe to run any number of times).

  python -m database.seed_industrial            insert what is missing, report what was there
  python -m database.seed_industrial --check    only compare the database with the definition

Uses the existing tables only (factories, machines, components, sensors, sensor_mappings,
maintenance_records); no schema change. Every key is deterministic (fixed ids, uuid5), every insert is
ON CONFLICT DO NOTHING, so a second run inserts nothing and never creates duplicates. Rows that exist
with different values are reported as drift, never overwritten. Synthetic telemetry is NOT written to
anomaly_events: that table holds outputs of the production model on real data (IMS test 2), and the
fleet overview, notifications and evaluation read it. The facility's readings are served from
outputs/industrial/telemetry.csv.gz (services/industrial/telemetry.py).

The definition (services/industrial/facility.py) labels the facility as a demonstration; sensor_type of
every sensor starts with SYNTHETIC or REPLAYED PUBLIC DATASET, and every maintenance record is typed
SIMULATED_* and described as a synthetic demonstration record.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from database.connection import get_session
from database.models.models import Component, Factory, Machine, MaintenanceRecord, Sensor, SensorMapping
from services.industrial import facility as F


def _rows() -> Dict[str, List[Dict[str, Any]]]:
    return {
        "factories": [{"factory_id": F.FACTORY_ID, "factory_name": F.FACTORY_NAME, "location": F.FACTORY_LOCATION}],
        "machines": [{"machine_id": m.machine_id, "factory_id": F.FACTORY_ID, "machine_name": m.name,
                      "machine_type": m.machine_type} for m in F.MACHINES],
        "components": [{"component_id": c.component_id, "machine_id": c.machine_id, "component_name": c.name,
                        "component_type": c.component_type} for c in F.COMPONENTS],
        "sensors": [{"sensor_id": s.sensor_id, "sensor_name": s.name, "sensor_type": s.db_sensor_type, "unit": s.unit}
                    for s in F.SENSORS],
        "sensor_mappings": [{"mapping_id": F.mapping_id(s.sensor_id, s.component_id), "sensor_id": s.sensor_id,
                             "component_id": s.component_id} for s in F.SENSORS],
        "maintenance_records": [{"maintenance_id": r.maintenance_id, "machine_id": r.machine_id,
                                 "component_id": r.component_id, "maintenance_type": r.maintenance_type,
                                 "description": r.description, "performed_at": datetime.fromisoformat(r.performed_at)}
                                for r in F.MAINTENANCE],
    }


# table -> (model, primary key column, conflict target)
TABLES = {
    "factories": (Factory, "factory_id", ["factory_id"]),
    "machines": (Machine, "machine_id", ["machine_id"]),
    "components": (Component, "component_id", ["component_id"]),
    "sensors": (Sensor, "sensor_id", ["sensor_id"]),
    "sensor_mappings": (SensorMapping, "mapping_id", ["sensor_id", "component_id"]),
    "maintenance_records": (MaintenanceRecord, "maintenance_id", ["maintenance_id"]),
}


def _drift(session, table: str, rows: List[Dict[str, Any]]) -> List[str]:
    """Keys whose stored values differ from the definition (reported, never overwritten)."""
    model, pk, _ = TABLES[table]
    keys = [r[pk] for r in rows]
    stored = {getattr(o, pk): o for o in session.scalars(select(model).where(getattr(model, pk).in_(keys)))}
    out = []
    for r in rows:
        o = stored.get(r[pk])
        if o is None:
            continue
        for k, v in r.items():
            if getattr(o, k) != v:
                out.append(f"{table}.{r[pk]}.{k}")
    return out


def seed(check_only: bool = False) -> Dict[str, Any]:
    F.validate()
    rows = _rows()
    summary: Dict[str, Any] = {"inserted": {}, "already_present": {}, "drift": []}
    with get_session() as session:
        # Sensor ids must not collide with sensors that belong to other machines (e.g. the IMS rig's S-001..S-004).
        foreign = session.execute(
            select(SensorMapping.sensor_id, SensorMapping.component_id)
            .where(SensorMapping.sensor_id.in_([s.sensor_id for s in F.SENSORS]))
        ).all()
        clash = [f"{s}->{c}" for s, c in foreign if F.SENSOR_BY_ID[s].component_id != c]
        if clash:
            raise ValueError(f"Sensor ids already mapped to other components: {clash}")
        for table, data in rows.items():
            model, pk, conflict = TABLES[table]
            summary["drift"] += _drift(session, table, data)
            if check_only:
                present = session.scalars(select(getattr(model, pk)).where(getattr(model, pk).in_([r[pk] for r in data]))).all()
                summary["already_present"][table] = len(present)
                summary["inserted"][table] = 0
                continue
            res = session.execute(insert(model).values(data).on_conflict_do_nothing(index_elements=conflict))
            n = int(res.rowcount or 0)
            summary["inserted"][table] = n
            summary["already_present"][table] = len(data) - n
        if not check_only:
            session.commit()
    summary["expected"] = {t: len(r) for t, r in rows.items()}
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="compare only, write nothing")
    args = ap.parse_args()
    print(json.dumps(seed(check_only=args.check), indent=2, default=str))


if __name__ == "__main__":
    main()
