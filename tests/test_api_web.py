"""
TestClient tests for the read-model routes used by the web frontend (api/main.py, services/fleet_service.py).
Requires PostgreSQL like tests/test_api.py; the DB-down path is tested by patching the health check.
"""

import pytest
from fastapi.testclient import TestClient

from api.main import app
from services import fleet_service

client = TestClient(app)
BEARINGS = ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]


def test_fleet_overview_shape_and_known_values():
    r = client.get("/fleet")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "postgresql"
    assert [b["bearing_id"] for b in body["bearings"]] == BEARINGS
    k = body["kpis"]
    assert k["snapshots"] == 3936
    assert k["above_threshold"] == sum(b["above_threshold"] for b in body["bearings"])
    assert k["clipping_events"] == 2
    brg1 = body["bearings"][0]
    assert brg1["risk_level"] in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
    assert 0 <= brg1["risk_score"] <= 100
    assert brg1["iso_zone"].startswith("Zone ")
    # the final snapshots of the run are signal loss; status is assessed on the last valid one
    assert brg1["signal_lost_tail"] >= 1
    assert brg1["assessed_at"] < brg1["last_timestamp"]
    assert body["latest_alarms"] and {"timestamp", "bearing_id", "ratio"} <= set(body["latest_alarms"][0])


def test_machine():
    r = client.get("/machine")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "postgresql"
    assert len(body["components"]) == 4
    assert body["sensor_spec"]["samples_per_snapshot"] == 20480


def test_series_flags_and_threshold():
    r = client.get("/bearings/BRG-01/series")
    assert r.status_code == 200
    body = r.json()
    pts = body["points"]
    assert len(pts) == 984
    assert body["threshold"] == pytest.approx(0.58966, abs=1e-4)
    assert sum(p["anomaly"] for p in pts) == 356
    assert sum(p["clipping"] for p in pts) == 2
    assert pts[-1]["signal_lost"] is True
    assert body["test_split_start"] is not None
    assert pts == sorted(pts, key=lambda p: p["timestamp"])


def test_series_step_keeps_every_alarm():
    full = client.get("/bearings/BRG-01/series").json()["points"]
    thin = client.get("/bearings/BRG-01/series?step=6").json()["points"]
    assert len(thin) < len(full)
    assert sum(p["anomaly"] for p in thin) == sum(p["anomaly"] for p in full)
    assert thin[-1]["timestamp"] == full[-1]["timestamp"]


def test_series_unknown_bearing_404():
    assert client.get("/bearings/BRG-99/series").status_code == 404


def test_snapshot_detail():
    pts = client.get("/bearings/BRG-01/series").json()["points"]
    last_valid = [p for p in pts if not p["signal_lost"]][-1]
    r = client.get(f"/bearings/BRG-01/snapshots/{last_valid['timestamp']}")
    assert r.status_code == 200
    s = r.json()
    assert s["ratio"] == pytest.approx(s["reconstruction_error"] / s["threshold"])
    assert set(s["feature_errors"]) == {"kurtosis", "rms", "peak_to_peak"}
    assert s["reading"]["kurtosis_pearson"] == pytest.approx(s["reading"]["kurtosis_excess"] + 3)
    assert client.get("/bearings/BRG-01/snapshots/1999-01-01T00:00:00").status_code == 404


def test_risk_trend():
    r = client.get("/risk/BRG-01/trend?step=24")
    assert r.status_code == 200
    body = r.json()
    assert body["points"] and all(0 <= p["score"] <= 100 for p in body["points"])
    assert sum(body["level_counts"].values()) == len(body["points"])
    assert body["points"][0]["factors"]


def test_iso_estimate_is_labelled_as_estimate():
    r = client.get("/iso/estimate?bearing_id=BRG-01")
    assert r.status_code == 200
    body = r.json()
    assert "estimated from acceleration" in body["label"]
    est = body["estimate"]
    assert est["velocity_rms_mms"] > 0 and est["accel_rms_g"] > 0
    assert body["zone"].startswith("Zone ")
    assert body["running"]


def test_iso_check_measured_velocity():
    r = client.post("/iso/check", json={"bearing_id": "BRG-01", "velocity_mms": 5.0, "machine_group": 2})
    assert r.status_code == 200
    assert r.json()["zone"] == "Zone D"
    assert client.post("/iso/check", json={"velocity_mms": -1}).status_code == 422


def test_iso_timeline_marks_signal_loss_as_missing():
    r = client.get("/iso/BRG-01/timeline")
    assert r.status_code == 200
    body = r.json()
    assert body["boundaries_mms"] == [1.4, 2.8, 4.5]
    lost = [p for p in body["points"] if p["signal_lost"]]
    assert lost and all(p["velocity_mms"] is None for p in lost)


def test_evaluation_lead_time_matches_eval_output():
    r = client.get("/evaluation/lead-time")
    assert r.status_code == 200
    body = r.json()
    assert body["bearing_id"] == "BRG-01"
    assert body["lead_time_to_end_h"] == pytest.approx(56.67)
    assert body["threshold"] == pytest.approx(0.58966, abs=1e-4)
    assert body["source_file"].endswith("ml_summary.json")


def test_reports_render_roundtrip():
    rep = client.post("/diagnose", json={"event": {
        "machine_id": "IMS-RIG-01", "component_id": "BRG-01", "sensor_id": "S-001",
        "timestamp": "2004-02-19T05:52:39+00:00", "reconstruction_error": 9.5, "anomaly_threshold": 0.5897,
        "telemetry": {"rms": 0.35, "kurtosis": 3.2}}}).json()
    r = client.post("/reports/render", json=rep)
    assert r.status_code == 200
    assert "BRG-01" in r.json()["markdown"]


def test_db_down_returns_503_unless_demo(monkeypatch):
    monkeypatch.setattr(fleet_service, "db_ok", lambda: False)
    fleet_service._bearing_status_cached.cache_clear()
    r = client.get("/fleet")
    assert r.status_code == 503
    assert r.json()["code"] == "db_unavailable"
    r = client.get("/bearings/BRG-01/series?demo=1&step=10")
    assert r.status_code == 200
    assert r.json()["source"] == "demo_csv"
    for path in ("/risk/BRG-01", "/iso/estimate?bearing_id=BRG-01", "/iso/BRG-01/timeline"):
        assert client.get(path).status_code == 503, path
    r = client.get("/fleet?demo=1")
    assert r.status_code == 200
    assert r.json()["source"] == "demo_csv" and len(r.json()["bearings"]) == 4
    fleet_service._bearing_status_cached.cache_clear()
