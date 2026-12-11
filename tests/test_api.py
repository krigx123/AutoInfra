"""
FastAPI TestClient tests for api/main.py (requires PostgreSQL like the integration tests).
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from api.main import app
from database.connection import get_session
from database.models.models import MaintenanceRecord

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["database"]["ok"] is True
    assert body["rag"]["index_loaded"] is True
    assert body["workflow_engine"] == "langgraph"


def test_assets_and_history():
    r = client.get("/assets")
    assert r.status_code == 200
    ids = [a["component_id"] for a in r.json()]
    assert ids == ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]
    h = client.get("/assets/BRG-01/history")
    assert h.status_code == 200
    assert h.json()["anomalous_windows"] == 356
    assert len(h.json()["episodes"]) >= 1
    assert client.get("/assets/NOPE/history").status_code == 404


def test_anomalies_filters():
    r = client.get("/anomalies", params={"bearing_id": "BRG-01", "status": "POTENTIAL_ANOMALY", "limit": 5})
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 5
    assert all(x["bearing_id"] == "BRG-01" and x["anomaly_status"] == "POTENTIAL_ANOMALY" for x in rows)
    assert client.get("/anomalies", params={"status": "BOGUS"}).status_code == 422


def test_evidence():
    r = client.get("/evidence", params={"q": "outer ring spalling kurtosis", "top_k": 3})
    assert r.status_code == 200
    body = r.json()
    assert 1 <= len(body["results"]) <= 3
    assert body["results"][0]["document_code"]
    assert body["latency_ms"] >= 0


def test_diagnose_from_stored_event_and_from_payload():
    r = client.post("/diagnose", json={"component_id": "BRG-01", "timestamp": "2004-02-19T04:12:39+00:00",
                                       "include_markdown": True})
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["diagnosis"]["fault_code"] == "ADVANCED_SPALLING"
    assert 0 <= rep["diagnosis"]["confidence"] <= 1
    assert rep["risk_assessment"]["level"] in ("HIGH", "CRITICAL")
    assert "## 4. Root cause analysis" in rep["markdown"]
    assert rep["citations"]

    ev = {"component_id": "BRG-04", "timestamp": "2004-02-12T10:32:39+00:00", "reconstruction_error": 0.0048,
          "anomaly_threshold": 0.5897, "anomaly_status": "NORMAL"}
    r2 = client.post("/diagnose", json={"event": ev})
    assert r2.status_code == 200
    assert r2.json()["diagnosis"]["fault_code"] == "NOMINAL"
    assert client.post("/diagnose", json={}).status_code == 422
    assert client.post("/diagnose", json={"component_id": "BRG-01", "timestamp": "1999-01-01T00:00:00Z"}).status_code == 404


def test_risk_endpoint():
    r = client.get("/risk/BRG-01", params={"timestamp": "2004-02-19T06:02:39+00:00"})
    assert r.status_code == 200
    body = r.json()
    assert 0 <= body["score"] <= 100
    assert len(body["factors"]) == 6
    assert client.get("/risk/BRG-01", params={"timestamp": "1990-01-01"}).status_code == 404


def test_signoff_roundtrip():
    r = client.post("/signoff", json={"component_id": "BRG-01", "technician_id": "T-TEST",
                                      "action_taken": "API test sign-off", "confirmed_fault": False})
    assert r.status_code == 201, r.text
    rec_id = uuid.UUID(r.json()["maintenance_id"])
    try:
        hist = client.get("/assets/BRG-01/history").json()
        assert any(m["maintenance_id"] == str(rec_id) for m in hist["maintenance_records"])
    finally:
        with get_session() as s:
            s.execute(delete(MaintenanceRecord).where(MaintenanceRecord.maintenance_id == rec_id))
            s.commit()
    assert client.post("/signoff", json={"component_id": "BRG-01", "technician_id": "", "action_taken": "x"}).status_code == 422
