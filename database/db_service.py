"""
AutoInfra: Authoritative PostgreSQL Database Service
Provides parameterized SQLAlchemy 2.0 queries and maintenance record persistence
for backend services and the Streamlit dashboard.
"""

from datetime import datetime, timezone
import logging
from typing import Any, Dict, List, Optional
import uuid

import pandas as pd
from sqlalchemy import desc, func, select

from database.connection import check_db_health, get_session
from database.models.models import (
    AnomalyEvent,
    Component,
    Factory,
    Machine,
    MaintenanceRecord,
    Sensor,
    SensorMapping,
)

logger = logging.getLogger("AutoInfra.DBService")

# The industrial demonstration facility (database/seed_industrial.py) lives in the same tables. The fleet
# queries below describe the monitored bearing fleet, so they leave its machines out; the facility has
# its own read models (services/industrial/service.py). Defined here to avoid importing the service.
DEMO_FACTORY_ID = uuid.uuid5(uuid.NAMESPACE_DNS, "autoinfra.industrial.demonstration.facility")


def _fleet_machine_ids():
    """Subquery: machines outside the demonstration facility."""
    return select(Machine.machine_id).where(Machine.factory_id != DEMO_FACTORY_ID)


def check_database_health() -> Dict[str, Any]:
    """Check whether PostgreSQL is reachable and returns status metadata."""
    return check_db_health()


# -------------------------
# FACTORY & ASSET QUERIES
# -------------------------

def get_all_factories():
    """Return all factories."""
    with get_session() as session:
        statement = select(Factory).order_by(Factory.factory_name)
        return session.scalars(statement).all()


def get_all_machines(factory_id=None):
    """Return all machines, optionally filtered by factory."""
    with get_session() as session:
        statement = select(Machine)
        if factory_id:
            statement = statement.where(Machine.factory_id == factory_id)
        statement = statement.order_by(Machine.machine_name)
        return session.scalars(statement).all()


def get_machine_by_id(machine_id: str):
    """Return a machine by its ID."""
    with get_session() as session:
        return session.get(Machine, machine_id)


def get_components_by_machine(machine_id: str):
    """Return all components belonging to a machine."""
    with get_session() as session:
        statement = (
            select(Component)
            .where(Component.machine_id == machine_id)
            .order_by(Component.component_id)
        )
        return session.scalars(statement).all()


def get_sensors():
    """Return all registered sensors."""
    with get_session() as session:
        return session.scalars(select(Sensor).order_by(Sensor.sensor_id)).all()


def get_bearing_ids() -> List[str]:
    """Return sorted list of component/bearing IDs stored in PostgreSQL."""
    with get_session() as session:
        rows = session.scalars(
            select(Component.component_id)
            .where(Component.machine_id.in_(_fleet_machine_ids()))
            .order_by(Component.component_id)
        ).all()
        return list(rows)


# -------------------------
# ANOMALY QUERIES
# -------------------------

def get_recent_anomalies(limit: int = 100):
    """Return the latest AnomalyEvent ORM objects."""
    with get_session() as session:
        statement = (
            select(AnomalyEvent)
            .order_by(desc(AnomalyEvent.event_timestamp))
            .limit(limit)
        )
        return session.scalars(statement).all()


def get_anomalies_by_machine(machine_id: str, limit: int = 100):
    """Return AnomalyEvent ORM objects for a particular machine."""
    with get_session() as session:
        statement = (
            select(AnomalyEvent)
            .where(AnomalyEvent.machine_id == machine_id)
            .order_by(desc(AnomalyEvent.event_timestamp))
            .limit(limit)
        )
        return session.scalars(statement).all()


def get_anomaly_counts() -> Dict[str, int]:
    """Return counts grouped by anomaly status."""
    with get_session() as session:
        statement = (
            select(AnomalyEvent.anomaly_status, func.count())
            .group_by(AnomalyEvent.anomaly_status)
        )
        return {status: int(cnt) for status, cnt in session.execute(statement).all()}


def _event_to_record(ev: AnomalyEvent) -> Dict[str, Any]:
    """Convert an AnomalyEvent ORM object into a flat dashboard-compatible dict."""
    fe = ev.feature_errors or {}
    telemetry = fe.get("telemetry", {}) if isinstance(fe, dict) else {}
    return {
        "event_id": str(ev.event_id),
        "timestamp": ev.event_timestamp,
        "machine_id": ev.machine_id,
        "bearing_id": ev.component_id,
        "sensor_id": ev.sensor_id,
        "reconstruction_error": float(ev.reconstruction_error),
        "selected_threshold": float(ev.anomaly_threshold),
        "anomaly_status": ev.anomaly_status,
        "clipping_flag": bool(ev.clipping_flag),
        "model_version": ev.model_version,
        "error_rms": float(fe.get("rms", 0.0)),
        "error_kurtosis": float(fe.get("kurtosis", 0.0)),
        "error_peak_to_peak": float(fe.get("peak_to_peak", 0.0)),
        "rms": float(telemetry.get("rms", 0.0)),
        "kurtosis": float(telemetry.get("kurtosis", 0.0)),
        "peak_to_peak": float(telemetry.get("peak_to_peak", 0.0)),
        "mean": float(telemetry.get("mean", 0.0)),
        "std_dev": float(telemetry.get("std_dev", 0.0)),
        "min_value": float(telemetry.get("min_value", 0.0)),
        "max_value": float(telemetry.get("max_value", 0.0)),
        "split": telemetry.get("split", "N/A"),
    }


def _events_to_dataframe(events: List[AnomalyEvent]) -> pd.DataFrame:
    """Convert ORM AnomalyEvent rows into a typed DataFrame."""
    if not events:
        return pd.DataFrame(
            columns=[
                "event_id", "timestamp", "machine_id", "bearing_id", "sensor_id",
                "reconstruction_error", "selected_threshold", "anomaly_status",
                "clipping_flag", "model_version", "error_rms", "error_kurtosis",
                "error_peak_to_peak", "rms", "kurtosis", "peak_to_peak",
                "mean", "std_dev", "min_value", "max_value", "split",
            ]
        )
    df = pd.DataFrame([_event_to_record(ev) for ev in events])
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df


def get_telemetry_series(bearing_id: str = "BRG-01") -> pd.DataFrame:
    """Return chronological vibration telemetry and reconstruction error series for a bearing."""
    with get_session() as session:
        events = session.scalars(
            select(AnomalyEvent)
            .where(AnomalyEvent.component_id == bearing_id)
            .order_by(AnomalyEvent.event_timestamp.asc())
        ).all()
        return _events_to_dataframe(list(events))


def get_recent_alerts(limit: int = 15) -> pd.DataFrame:
    """Return latest flagged POTENTIAL_ANOMALY events."""
    with get_session() as session:
        events = session.scalars(
            select(AnomalyEvent)
            .where(AnomalyEvent.anomaly_status == "POTENTIAL_ANOMALY")
            .order_by(desc(AnomalyEvent.event_timestamp))
            .limit(limit)
        ).all()
        df = _events_to_dataframe(list(events))
        cols = [
            "timestamp", "machine_id", "bearing_id", "sensor_id",
            "reconstruction_error", "selected_threshold", "clipping_flag",
            "rms", "kurtosis", "peak_to_peak",
        ]
        return df[cols] if not df.empty else pd.DataFrame(columns=cols)


def get_anomaly_events(
    bearing_id: Optional[str] = None,
    status: Optional[str] = None,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    limit: Optional[int] = None,
) -> pd.DataFrame:
    """Query anomaly events with optional bearing, status, and timestamp filters."""
    with get_session() as session:
        stmt = select(AnomalyEvent)
        if bearing_id:
            stmt = stmt.where(AnomalyEvent.component_id == bearing_id)
        if status:
            stmt = stmt.where(AnomalyEvent.anomaly_status == status)
        if start_time is not None:
            stmt = stmt.where(AnomalyEvent.event_timestamp >= start_time)
        if end_time is not None:
            stmt = stmt.where(AnomalyEvent.event_timestamp <= end_time)
        stmt = stmt.order_by(desc(AnomalyEvent.event_timestamp))
        if limit is not None:
            stmt = stmt.limit(limit)
        events = session.scalars(stmt).all()
        return _events_to_dataframe(list(events))


# -------------------------
# MAINTENANCE QUERIES & AUDIT WRITES
# -------------------------

def get_maintenance_history(machine_id: str, limit: int = 100):
    """Return maintenance history for a particular machine."""
    with get_session() as session:
        statement = (
            select(MaintenanceRecord)
            .where(MaintenanceRecord.machine_id == machine_id)
            .order_by(desc(MaintenanceRecord.performed_at), desc(MaintenanceRecord.created_at))
            .limit(limit)
        )
        return session.scalars(statement).all()


def get_recent_maintenance(limit: int = 100):
    """Return the latest maintenance records."""
    with get_session() as session:
        statement = (
            select(MaintenanceRecord)
            .order_by(desc(MaintenanceRecord.performed_at), desc(MaintenanceRecord.created_at))
            .limit(limit)
        )
        return session.scalars(statement).all()


def create_maintenance_record(
    machine_id: str,
    component_id: Optional[str],
    maintenance_type: str,
    description: str,
    performed_at: Optional[datetime] = None,
    performed_by: Optional[uuid.UUID] = None,
) -> uuid.UUID:
    """Persist a human-in-the-loop technician sign-off / maintenance audit record.

    performed_by is the signed-in user's id (None only for records written outside the API)."""
    record_id = uuid.uuid4()
    ts = performed_at or datetime.now(timezone.utc)
    with get_session() as session:
        rec = MaintenanceRecord(
            maintenance_id=record_id,
            machine_id=machine_id,
            component_id=component_id,
            maintenance_type=maintenance_type,
            description=description,
            performed_at=ts,
            performed_by=performed_by,
        )
        session.add(rec)
        session.commit()
    return record_id


# -------------------------
# DASHBOARD SUMMARY & HIERARCHY
# -------------------------

def get_dashboard_summary() -> Dict[str, Any]:
    """Return aggregate counts from PostgreSQL."""
    with get_session() as session:
        total_factories = session.scalar(select(func.count()).select_from(Factory)) or 0
        total_machines = session.scalar(select(func.count()).select_from(Machine)) or 0
        total_components = session.scalar(select(func.count()).select_from(Component)) or 0
        total_anomalies = session.scalar(select(func.count()).select_from(AnomalyEvent)) or 0
        potential_anomalies = (
            session.scalar(
                select(func.count())
                .select_from(AnomalyEvent)
                .where(AnomalyEvent.anomaly_status == "POTENTIAL_ANOMALY")
            )
            or 0
        )
        return {
            "total_factories": int(total_factories),
            "total_machines": int(total_machines),
            "total_components": int(total_components),
            "total_anomalies": int(total_anomalies),
            "potential_anomalies": int(potential_anomalies),
        }


def get_fleet_summary() -> Dict[str, Any]:
    """Return fleet health KPIs and per-bearing summary backed by PostgreSQL."""
    with get_session() as session:
        active_rigs = int(session.scalar(
            select(func.count()).select_from(Machine).where(Machine.factory_id != DEMO_FACTORY_ID)) or 0)
        monitored_bearings = int(session.scalar(
            select(func.count()).select_from(Component).where(Component.machine_id.in_(_fleet_machine_ids()))) or 0)
        total_samples = int(session.scalar(select(func.count()).select_from(AnomalyEvent)) or 0)
        flagged_anomalies = int(
            session.scalar(
                select(func.count())
                .select_from(AnomalyEvent)
                .where(AnomalyEvent.anomaly_status == "POTENTIAL_ANOMALY")
            )
            or 0
        )
        clipping_events = int(
            session.scalar(
                select(func.count())
                .select_from(AnomalyEvent)
                .where(AnomalyEvent.clipping_flag.is_(True))
            )
            or 0
        )

        components = session.scalars(
            select(Component)
            .where(Component.machine_id.in_(_fleet_machine_ids()))
            .order_by(Component.component_id)
        ).all()

        bearing_status = []
        for comp in components:
            brg_id = comp.component_id
            total_pts = int(
                session.scalar(
                    select(func.count())
                    .select_from(AnomalyEvent)
                    .where(AnomalyEvent.component_id == brg_id)
                )
                or 0
            )
            brg_anoms = int(
                session.scalar(
                    select(func.count())
                    .select_from(AnomalyEvent)
                    .where(
                        AnomalyEvent.component_id == brg_id,
                        AnomalyEvent.anomaly_status == "POTENTIAL_ANOMALY",
                    )
                )
                or 0
            )
            latest_ev = session.scalars(
                select(AnomalyEvent)
                .where(AnomalyEvent.component_id == brg_id)
                .order_by(desc(AnomalyEvent.event_timestamp))
                .limit(1)
            ).first()

            status = "HEALTHY"
            if brg_anoms > 50:
                status = "CRITICAL FAILURE"
            elif brg_anoms > 0:
                status = "WARNING"

            latest_rms = 0.0
            latest_kurt = 0.0
            latest_mse = 0.0
            sensor_id = "N/A"
            if latest_ev is not None:
                sensor_id = latest_ev.sensor_id
                latest_mse = round(float(latest_ev.reconstruction_error), 4)
                telemetry = (latest_ev.feature_errors or {}).get("telemetry", {})
                latest_rms = round(float(telemetry.get("rms", 0.0)), 4)
                latest_kurt = round(float(telemetry.get("kurtosis", 0.0)), 3)

            bearing_status.append({
                "bearing_id": brg_id,
                "machine_id": comp.machine_id,
                "sensor_id": sensor_id,
                "total_points": total_pts,
                "anomalies_flagged": brg_anoms,
                "latest_rms": latest_rms,
                "latest_kurtosis": latest_kurt,
                "latest_mse": latest_mse,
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
    """Return factory -> machine -> component -> sensor hierarchy from PostgreSQL."""
    with get_session() as session:
        factory = session.scalars(
            select(Factory).where(Factory.factory_id != DEMO_FACTORY_ID).order_by(Factory.created_at).limit(1)
        ).first()
        machine = session.scalars(
            select(Machine).where(Machine.factory_id != DEMO_FACTORY_ID).order_by(Machine.created_at).limit(1)
        ).first()
        components = session.scalars(
            select(Component)
            .where(Component.machine_id.in_(_fleet_machine_ids()))
            .order_by(Component.component_id)
        ).all()
        mappings = session.scalars(select(SensorMapping)).all()
        comp_to_sensor = {m.component_id: m.sensor_id for m in mappings}

        comp_list = []
        for idx, comp in enumerate(components, start=1):
            anom_count = int(
                session.scalar(
                    select(func.count())
                    .select_from(AnomalyEvent)
                    .where(
                        AnomalyEvent.component_id == comp.component_id,
                        AnomalyEvent.anomaly_status == "POTENTIAL_ANOMALY",
                    )
                )
                or 0
            )
            status_str = (
                f"ANOMALIES FLAGGED ({anom_count})" if anom_count > 50 else "NORMAL"
            )
            comp_list.append({
                "id": comp.component_id,
                "name": comp.component_name,
                "type": comp.component_type or "Bearing",
                "sensor_id": comp_to_sensor.get(comp.component_id, "N/A"),
                "channel": idx,
                "status": status_str,
            })

        return {
            "factory": {
                "id": str(factory.factory_id) if factory else "N/A",
                "name": factory.factory_name if factory else "No Facility Registered",
                "location": (factory.location or "Unknown") if factory else "N/A",
            },
            "machine": {
                "id": machine.machine_id if machine else "N/A",
                "name": machine.machine_name if machine else "No Machine Registered",
                "type": (machine.machine_type or "Rotary Rig") if machine else "N/A",
                "speed_rpm": 2000,
                "radial_load_lbs": 6000,
                "status": "OPERATIONAL" if machine else "NO DATA",
                "commission_date": "2004-02-12",
            },
            "components": comp_list,
            "sensor_spec": {
                "type": "High-Frequency PCB Piezoelectric Accelerometer",
                "sampling_rate_hz": 20000,
                "samples_per_snapshot": 20480,
                "voltage_range": "±5.0 V",
                "sensitivity_mv_per_g": 10.0,
            },
        }
