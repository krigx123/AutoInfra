"""
Integration and unit tests for PostgreSQL schema, ingestion, and db_service queries.
"""

from datetime import datetime, timezone
import pandas as pd
from sqlalchemy import delete

from database.connection import get_session
from database.models.models import MaintenanceRecord
from services.db_ingest import ingest_data
from services.db_service import (
    check_database_health,
    create_maintenance_record,
    get_all_factories,
    get_all_machines,
    get_anomaly_counts,
    get_anomaly_events,
    get_bearing_ids,
    get_components_by_machine,
    get_dashboard_summary,
    get_fleet_summary,
    get_machine_by_id,
    get_machine_hierarchy,
    get_maintenance_history,
    get_recent_alerts,
    get_sensors,
    get_telemetry_series,
)


def test_postgres_health_and_assets():
    health = check_database_health()
    assert health["ok"] is True
    assert "PostgreSQL" in (health["version"] or "")

    factories = get_all_factories()
    machines = get_all_machines()
    assert len(factories) >= 1
    assert len(machines) >= 1
    assert get_machine_by_id("IMS-RIG-01") is not None

    components = get_components_by_machine("IMS-RIG-01")
    sensors = get_sensors()
    assert len(components) == 4
    assert len(sensors) == 4
    assert get_bearing_ids() == ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]


def test_idempotent_csv_ingestion():
    summary = ingest_data()
    assert summary["csv_records"] == 3936
    assert summary["inserted"] == 0
    assert summary["skipped_existing"] == 3936


def test_dashboard_queries_and_filters():
    dash_summary = get_dashboard_summary()
    assert dash_summary["total_anomalies"] == 3936
    assert dash_summary["potential_anomalies"] > 0

    counts = get_anomaly_counts()
    assert counts.get("NORMAL", 0) + counts.get("POTENTIAL_ANOMALY", 0) == 3936

    fleet = get_fleet_summary()
    assert fleet["active_rigs"] == 1
    assert fleet["monitored_bearings"] == 4
    assert fleet["total_telemetry_points"] == 3936
    assert fleet["clipping_events"] > 0
    assert not fleet["bearing_summary"].empty

    hierarchy = get_machine_hierarchy()
    assert hierarchy["machine"]["id"] == "IMS-RIG-01"
    assert len(hierarchy["components"]) == 4

    series = get_telemetry_series("BRG-01")
    assert len(series) == 984
    assert series["timestamp"].is_monotonic_increasing

    alerts = get_recent_alerts(limit=10)
    assert len(alerts) == 10
    assert (alerts["reconstruction_error"] > 0).all()

    start = datetime(2004, 2, 18, 0, 0, tzinfo=timezone.utc)
    end = datetime(2004, 2, 19, 23, 59, tzinfo=timezone.utc)
    filtered = get_anomaly_events(
        bearing_id="BRG-01",
        status="POTENTIAL_ANOMALY",
        start_time=start,
        end_time=end,
    )
    assert not filtered.empty
    assert (filtered["bearing_id"] == "BRG-01").all()
    assert (filtered["anomaly_status"] == "POTENTIAL_ANOMALY").all()


def test_maintenance_record_roundtrip_and_cleanup():
    rec_id = create_maintenance_record(
        machine_id="IMS-RIG-01",
        component_id="BRG-01",
        maintenance_type="INTEGRATION_TEST",
        description="Automated test verification record",
    )
    try:
        history = get_maintenance_history("IMS-RIG-01", limit=20)
        assert any(r.maintenance_id == rec_id for r in history)
    finally:
        with get_session() as session:
            session.execute(delete(MaintenanceRecord).where(MaintenanceRecord.maintenance_id == rec_id))
            session.commit()
