"""
Tests for the demo data service (CSV fallback used when PostgreSQL is down).
"""

from services.demo_data_service import (
    get_fleet_summary,
    get_machine_hierarchy,
    get_bearing_ids,
    get_telemetry_series,
    get_recent_alerts,
)


def test_get_fleet_summary():
    summary = get_fleet_summary()
    assert summary["active_rigs"] == 1
    assert summary["monitored_bearings"] == 4
    assert summary["total_telemetry_points"] == 3936
    assert summary["flagged_anomalies"] > 0
    assert not summary["bearing_summary"].empty


def test_get_machine_hierarchy():
    hier = get_machine_hierarchy()
    assert hier["machine"]["id"] == "IMS-RIG-01"
    assert len(hier["components"]) == 4
    assert hier["sensor_spec"]["sampling_rate_hz"] == 20000


def test_get_telemetry_series():
    series = get_telemetry_series("BRG-01")
    assert not series.empty
    assert "rms" in series.columns
    assert "kurtosis" in series.columns
    assert "reconstruction_error" in series.columns


def test_get_recent_alerts():
    alerts = get_recent_alerts(limit=5)
    assert len(alerts) <= 5
    assert not alerts.empty
