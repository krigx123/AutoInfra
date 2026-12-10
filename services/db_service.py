"""
AutoInfra: Database Service Facade
Re-exports authoritative PostgreSQL queries from database.db_service.
"""

from database.db_service import (
    check_database_health,
    create_maintenance_record,
    get_all_factories,
    get_all_machines,
    get_anomalies_by_machine,
    get_anomaly_counts,
    get_anomaly_events,
    get_bearing_ids,
    get_components_by_machine,
    get_dashboard_summary,
    get_fleet_summary,
    get_machine_by_id,
    get_machine_hierarchy,
    get_maintenance_history,
    get_recent_anomalies,
    get_recent_alerts,
    get_recent_maintenance,
    get_sensors,
    get_telemetry_series,
)

__all__ = [
    "check_database_health",
    "create_maintenance_record",
    "get_all_factories",
    "get_all_machines",
    "get_anomalies_by_machine",
    "get_anomaly_counts",
    "get_anomaly_events",
    "get_bearing_ids",
    "get_components_by_machine",
    "get_dashboard_summary",
    "get_fleet_summary",
    "get_machine_by_id",
    "get_machine_hierarchy",
    "get_maintenance_history",
    "get_recent_anomalies",
    "get_recent_alerts",
    "get_recent_maintenance",
    "get_sensors",
    "get_telemetry_series",
]
