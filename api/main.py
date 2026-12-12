"""
AutoInfra REST API
==================

Run:  .venv/bin/uvicorn api.main:app --reload --port 8000     (docs at http://localhost:8000/docs)

Routes
  GET  /health                     service health (PostgreSQL, RAG index, workflow engine, provider)
  GET  /assets                     monitored bearings with anomaly counts
  GET  /assets/{id}/history        fault episodes + maintenance records
  GET  /anomalies                  filtered anomaly events (bearing_id, status, start, end, limit)
  GET  /evidence?q=...&top_k=4     cited RAG evidence (retrieve_evidence)
  POST /diagnose                   full incident report (LangGraph workflow)
  GET  /risk/{bearing_id}          deterministic risk assessment (optional ?timestamp=)
  POST /signoff                    technician sign-off -> maintenance_records
"""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
os.chdir(REPO_ROOT)  # RAG index paths are repo-relative

from fastapi import FastAPI, HTTPException, Query

from agents.report_render import render_report_markdown, to_jsonable
from api import schemas
from integration.contracts.interfaces import AnomalyEventPayload

app = FastAPI(
    title="AutoInfra API",
    version="1.0.0",
    description="Predictive maintenance & compliance assistant for the NASA IMS bearing rig. "
                "Diagnosis and risk are deterministic; every report claim is cited.",
)

_orchestrator = None


def orchestrator():
    global _orchestrator
    if _orchestrator is None:
        from services.agent_service import AgentOrchestrator

        _orchestrator = AgentOrchestrator()
    return _orchestrator


def _db_ok() -> bool:
    from services.db_service import check_database_health

    return bool(check_database_health()["ok"])


def _require_db():
    if not _db_ok():
        raise HTTPException(status_code=503, detail="PostgreSQL unavailable. Start it and run scripts/setup_local.sh.")


@app.get("/health", response_model=schemas.Health)
def health():
    from services.db_service import check_database_health
    from services.rag_service import get_rag_engine

    db = check_database_health()
    eng = get_rag_engine()
    emb = eng.embedding_engine
    wf = orchestrator().workflow
    return schemas.Health(
        status="ok" if db["ok"] and emb else "degraded",
        database={"ok": db["ok"], "version": (db["version"] or "").split(",")[0] or None, "error": db["error"]},
        rag={"index_loaded": emb is not None, "embedding_engine": emb,
             "index_embedding_engine": getattr(eng, "index_embedding_engine", None)},
        workflow_engine=wf.engine,
        agent_provider=getattr(orchestrator().provider, "name", "deterministic"),
    )


@app.get("/assets", response_model=List[schemas.Asset])
def assets():
    _require_db()
    from services.db_service import get_fleet_summary, get_machine_hierarchy

    hier = get_machine_hierarchy()
    fleet = get_fleet_summary()["bearing_summary"]
    by_id = {r["bearing_id"]: r for r in fleet.to_dict(orient="records")} if not fleet.empty else {}
    from services.history_service import load_series

    out = []
    for comp in hier["components"]:
        series, _ = load_series(comp["id"])
        out.append(schemas.Asset(
            component_id=comp["id"], name=comp["name"], type=comp["type"], machine_id=hier["machine"]["id"],
            sensor_id=comp["sensor_id"], total_windows=int(by_id.get(comp["id"], {}).get("total_points", len(series))),
            anomalies_flagged=int(by_id.get(comp["id"], {}).get("anomalies_flagged", 0)),
            latest_timestamp=series["timestamp"].iloc[-1].isoformat() if len(series) else None,
        ))
    return out


@app.get("/assets/{asset_id}/history", response_model=schemas.AssetHistory)
def asset_history(asset_id: str, until: Optional[str] = None):
    from services.history_service import get_asset_history

    hist = get_asset_history(asset_id, until=until)
    if hist.total_windows == 0:
        raise HTTPException(status_code=404, detail=f"Unknown asset '{asset_id}'")
    return schemas.AssetHistory.model_validate(to_jsonable(hist))


@app.get("/anomalies", response_model=List[schemas.AnomalyRecord])
def anomalies(
    bearing_id: Optional[str] = None,
    status: Optional[str] = Query(None, pattern="^(NORMAL|POTENTIAL_ANOMALY)$"),
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    limit: int = Query(100, ge=1, le=5000),
):
    _require_db()
    from services.db_service import get_anomaly_events

    df = get_anomaly_events(bearing_id=bearing_id, status=status, start_time=start, end_time=end, limit=limit)
    return [schemas.AnomalyRecord.model_validate(to_jsonable(r)) for r in df.to_dict(orient="records")]


@app.get("/evidence", response_model=schemas.EvidenceResponse)
def evidence(q: str = Query(..., min_length=2), top_k: int = Query(4, ge=1, le=20), min_similarity: Optional[float] = None):
    from services.rag_service import get_rag_engine, retrieve_evidence

    t0 = time.perf_counter()
    res = retrieve_evidence(q, top_k=top_k, min_similarity=min_similarity)
    ms = (time.perf_counter() - t0) * 1000
    return schemas.EvidenceResponse(
        query=q, top_k=top_k, embedding_engine=get_rag_engine().embedding_engine, latency_ms=round(ms, 2),
        results=[schemas.RAGChunk.model_validate(to_jsonable(c)) for c in res],
    )


def _event_from_db(component_id: str, timestamp: str) -> AnomalyEventPayload:
    import pandas as pd

    from services.db_service import get_anomaly_events

    ts = pd.Timestamp(timestamp)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
    df = get_anomaly_events(bearing_id=component_id, start_time=ts.to_pydatetime(), end_time=ts.to_pydatetime(), limit=1)
    if df.empty:
        raise HTTPException(status_code=404, detail=f"No stored event for {component_id} at {timestamp}")
    r = df.iloc[0]
    return AnomalyEventPayload(
        machine_id=str(r["machine_id"]), component_id=str(r["bearing_id"]), sensor_id=str(r["sensor_id"]),
        timestamp=r["timestamp"].isoformat(), reconstruction_error=float(r["reconstruction_error"]),
        anomaly_threshold=float(r["selected_threshold"]), anomaly_status=str(r["anomaly_status"]),
        clipping_flag=bool(r["clipping_flag"]), model_version=str(r["model_version"]),
        feature_errors={"rms": float(r["error_rms"]), "kurtosis": float(r["error_kurtosis"]),
                        "peak_to_peak": float(r["error_peak_to_peak"])},
        event_id=str(r["event_id"]),
        telemetry={k: float(r[k]) for k in ("rms", "kurtosis", "peak_to_peak", "min_value", "max_value") if r[k] != 0.0},
    )


@app.post("/diagnose", response_model=schemas.IncidentReport)
def diagnose(req: schemas.DiagnoseRequest):
    if req.event is not None:
        event = AnomalyEventPayload(**req.event.model_dump())
    elif req.component_id and req.timestamp:
        _require_db()
        event = _event_from_db(req.component_id, req.timestamp)
    else:
        raise HTTPException(status_code=422, detail="Provide `event` or `component_id` + `timestamp`.")
    report = orchestrator().generate_incident_report(event)
    payload = to_jsonable(report)
    if req.include_markdown:
        payload["markdown"] = render_report_markdown(report)
    return schemas.IncidentReport.model_validate(payload)


@app.get("/risk/{bearing_id}", response_model=schemas.RiskAssessment)
def risk(bearing_id: str, timestamp: Optional[str] = None):
    from risk.risk_engine import assess_bearing_risk

    try:
        r = assess_bearing_risk(bearing_id, timestamp)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return schemas.RiskAssessment.model_validate(to_jsonable(r))


@app.post("/signoff", response_model=schemas.SignoffResponse, status_code=201)
def signoff(req: schemas.SignoffRequest):
    _require_db()
    from services.db_service import create_maintenance_record

    desc = (
        f"Technician {req.technician_id}: {req.action_taken}. Confirmed fault: {'TRUE' if req.confirmed_fault else 'FALSE'}."
        + (f" Event: {req.component_id}@{req.event_timestamp}." if req.event_timestamp else "")
        + (f" Notes: {req.notes}" if req.notes else "")
    )
    try:
        rec_id = create_maintenance_record(req.machine_id, req.component_id, req.maintenance_type, desc)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Sign-off rejected: {exc}")
    return schemas.SignoffResponse(maintenance_id=str(rec_id))
