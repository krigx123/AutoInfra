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

Read models for the web frontend (add ?demo=1 to serve the predictions CSV when PostgreSQL is down;
every payload carries `source` so demo data is always labelled):
  GET  /fleet                      per-bearing status, KPIs, latest alarms
  GET  /machine                    facility, rig, bearings, acquisition spec
  GET  /bearings/{id}/series       error, threshold, anomaly/clipping/signal-lost flags, RMS, p2p, kurtosis
  GET  /bearings/{id}/snapshots/{ts}  per-feature error and physical reading for one snapshot
  GET  /risk/{id}/trend            risk score per snapshot (every `step`-th) with factor points
  GET  /iso/estimate               indicative ISO zone estimated from acceleration for one snapshot
  POST /iso/check                  ISO zone for a measured velocity
  GET  /iso/{id}/timeline          estimated velocity per snapshot
  POST /reports/render             Markdown for an incident report JSON
  GET  /evaluation/lead-time       detection lead time from the Phase 6 evaluation output
  GET  /datasets, /datasets/results  multi-dataset generalisation study (api/datasets_router.py)
  GET  /industrial/...             industrial demonstration facility (api/industrial_router.py)
  /validation/...                  cross-validation, prediction verification, benchmarking
                                   (api/validation_router.py, docs/validation/API_CONTRACT.md)
"""

from __future__ import annotations

import json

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

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from agents.report_render import render_report_markdown, to_jsonable
from api import schemas
from auth.deps import Principal, ensure_asset, require
from auth.permissions import P
from auth.router import router as auth_router
from integration.contracts.interfaces import AnomalyEventPayload

app = FastAPI(
    title="AutoInfra API",
    version="1.0.0",
    description="Predictive maintenance & compliance assistant for the NASA IMS bearing rig. "
                "Diagnosis and risk are deterministic; every report claim is cited.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["GET", "POST", "PATCH", "PUT"],
    allow_headers=["*"],
)
# Authentication: every route below except /health and /evaluation/lead-time needs a signed-in user
# with the permission named in its Depends(require(...)) (matrix: auth/permissions.py).
app.include_router(auth_router)

from api.datasets_router import router as datasets_router  # noqa: E402

app.include_router(datasets_router)

from api.industrial_router import router as industrial_router  # noqa: E402

app.include_router(industrial_router)

from api.validation_router import router as validation_router  # noqa: E402

app.include_router(validation_router)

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
    """Cheap by design: every web page calls it, so it never loads the embedding model or the agents."""
    from services.db_service import check_database_health
    from services.rag_service import get_rag_engine

    db = check_database_health()
    rag = get_rag_engine().index_status()
    import importlib.util

    if _orchestrator is not None:
        wf_engine = _orchestrator.workflow.engine
    else:  # what the workflow will use, without building it
        wf_engine = "langgraph" if importlib.util.find_spec("langgraph") else "sequential-fallback"
    provider = getattr(_orchestrator.provider, "name", "deterministic") if _orchestrator is not None else "not loaded yet"
    return schemas.Health(
        status="ok" if db["ok"] and rag["index_present"] else "degraded",
        database={"ok": db["ok"], "version": (db["version"] or "").split(",")[0] or None, "error": db["error"]},
        rag={"index_loaded": rag["index_present"], "model_loaded": rag["model_loaded"],
             "embedding_engine": rag["embedding_engine"] or rag["index_embedding_engine"],
             "index_embedding_engine": rag["index_embedding_engine"]},
        workflow_engine=wf_engine,
        agent_provider=provider,
    )


@app.on_event("startup")
def _warm_up() -> None:
    """Load the embedding model and FAISS index once, in the background, so the first search is fast."""
    import threading

    def run():
        try:
            from services.rag_service import get_rag_engine

            get_rag_engine()._ensure_initialized()
        except Exception as exc:  # warm-up is best effort
            print(f"[api] RAG warm-up skipped: {exc}")

    threading.Thread(target=run, name="rag-warmup", daemon=True).start()


@app.get("/assets", response_model=List[schemas.Asset])
def assets(user: Principal = Depends(require(P.FLEET_READ))):
    _require_db()
    from services.db_service import get_fleet_summary, get_machine_hierarchy

    hier = get_machine_hierarchy()
    fleet = get_fleet_summary()["bearing_summary"]
    by_id = {r["bearing_id"]: r for r in fleet.to_dict(orient="records")} if not fleet.empty else {}
    from services.history_service import load_series

    out = []
    for comp in hier["components"]:
        if not user.can_see(comp["id"]):
            continue
        series, _ = load_series(comp["id"])
        out.append(schemas.Asset(
            component_id=comp["id"], name=comp["name"], type=comp["type"], machine_id=hier["machine"]["id"],
            sensor_id=comp["sensor_id"], total_windows=int(by_id.get(comp["id"], {}).get("total_points", len(series))),
            anomalies_flagged=int(by_id.get(comp["id"], {}).get("anomalies_flagged", 0)),
            latest_timestamp=series["timestamp"].iloc[-1].isoformat() if len(series) else None,
        ))
    return out


@app.get("/assets/{asset_id}/history", response_model=schemas.AssetHistory)
def asset_history(asset_id: str, until: Optional[str] = None, user: Principal = Depends(require(P.ANOMALIES_READ))):
    ensure_asset(user, asset_id)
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
    user: Principal = Depends(require(P.ANOMALIES_READ)),
):
    _require_db()
    from services.db_service import get_anomaly_events

    if bearing_id is not None or not user.scoped:
        ensure_asset(user, bearing_id) if bearing_id is not None else None
        df = get_anomaly_events(bearing_id=bearing_id, status=status, start_time=start, end_time=end, limit=limit)
    else:  # a technician without a bearing filter: only their assigned bearings
        import pandas as pd

        parts = [get_anomaly_events(bearing_id=b, status=status, start_time=start, end_time=end, limit=limit)
                 for b in user.assigned_assets]
        parts = [p for p in parts if not p.empty]
        df = (pd.concat(parts).sort_values("timestamp", ascending=False).head(limit) if parts else pd.DataFrame())
    return [schemas.AnomalyRecord.model_validate(to_jsonable(r)) for r in df.to_dict(orient="records")]


@app.get("/evidence", response_model=schemas.EvidenceResponse)
def evidence(q: str = Query(..., min_length=2), top_k: int = Query(4, ge=1, le=20), min_similarity: Optional[float] = None,
             include_research: bool = True, _: Principal = Depends(require(P.RAG_SEARCH))):
    """Cited passages. Each result keeps the original fields and adds its source type, verification
    status and provenance. NASA research papers are ranked after manufacturer, standards and
    engineering references; include_research=false leaves them out."""
    from services.rag_service import get_rag_engine, retrieve_evidence

    engine = get_rag_engine()
    t0 = time.perf_counter()
    res = retrieve_evidence(q, top_k=top_k, min_similarity=min_similarity, include_research=include_research)
    ms = (time.perf_counter() - t0) * 1000
    return schemas.EvidenceResponse(
        query=q, top_k=top_k, embedding_engine=engine.embedding_engine, latency_ms=round(ms, 2),
        results=[schemas.RAGChunk.model_validate({**to_jsonable(c), **engine.chunk_metadata(c.chunk_id)}) for c in res],
    )


@app.get("/ask")
def ask(q: str = Query(..., min_length=2), top_k: int = Query(4, ge=1, le=10), min_similarity: Optional[float] = None,
        include_research: bool = True, _: Principal = Depends(require(P.RAG_SEARCH))):
    """Grounded answer from the manuals: LLM if configured (checked against the passages), otherwise
    the best-matching sentences; "Insufficient evidence" when the manuals do not cover the question."""
    from services.qa_service import answer_question

    return answer_question(q, top_k=top_k, min_similarity=min_similarity, include_research=include_research).to_dict()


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
def diagnose(req: schemas.DiagnoseRequest, user: Principal = Depends(require(P.RECOMMENDATIONS_READ))):
    if req.save and not user.can(P.REPORTS_GENERATE):
        raise HTTPException(status_code=403, detail=f"Your role ({user.role.lower()}) cannot store reports: needs {P.REPORTS_GENERATE.value}.")
    ensure_asset(user, req.event.component_id if req.event is not None else req.component_id)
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
    if req.save:
        _require_db()
        from services.report_store import save_report

        payload["report_id"] = save_report(report, event.timestamp, event.machine_id, event.component_id)
    return schemas.IncidentReport.model_validate(payload)


@app.post("/generate-report", response_model=schemas.IncidentReport)
def generate_report(req: schemas.DiagnoseRequest, user: Principal = Depends(require(P.REPORTS_GENERATE))):
    """Implementation-plan name for POST /diagnose with save=true: generate and store the report."""
    return diagnose(req.model_copy(update={"save": True}), user)


@app.get("/reports")
def reports(component_id: Optional[str] = None, limit: int = Query(50, ge=1, le=500),
            user: Principal = Depends(require(P.REPORTS_READ))):
    _require_db()
    from services.report_store import list_reports

    if component_id is not None:
        ensure_asset(user, component_id)
    return list_reports(component_id, limit, component_ids=user.assigned_assets if user.scoped else None)


@app.get("/reports/{report_id}")
def report_by_id(report_id: str, user: Principal = Depends(require(P.REPORTS_READ))):
    _require_db()
    from services.report_store import get_report

    out = get_report(report_id)
    if out is None or not user.can_see(out.get("component_id")):  # 404, not 403: do not confirm it exists
        raise HTTPException(status_code=404, detail=f"No stored report {report_id}")
    return out


@app.post("/detect-anomaly")
def detect_anomaly(rows: List[schemas.FeatureRow], _: Principal = Depends(require(P.MODEL_SCORE))):
    """Score feature rows with the frozen model and scaler; nothing is stored (use /ingest/* to store)."""
    from services.ingest_service import IngestError, score_rows

    if not rows:
        raise HTTPException(status_code=422, detail="Send at least one feature row.")
    try:
        scored = score_rows([r.model_dump() for r in rows])
    except KeyError as exc:
        raise HTTPException(status_code=422, detail=f"No scaler for bearing {exc}; the model knows only its trained bearings.")
    except IngestError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return [to_jsonable(s) for s in scored]


@app.post("/compliance-check")
def compliance_check(req: schemas.ComplianceRequest, _: Principal = Depends(require(P.COMPLIANCE_RUN))):
    """Compliance agent on its own: indicative ISO zone, cited checklist, missing evidence."""
    from agents.compliance_agent import ComplianceDocumentationAgent

    telemetry = {k: v for k, v in (("rms", req.rms), ("kurtosis", req.kurtosis), ("peak_to_peak", req.peak_to_peak)) if v is not None}
    if not telemetry and not req.timestamp:
        raise HTTPException(status_code=422, detail="Provide timestamp (stored event) or rms.")
    out = ComplianceDocumentationAgent().execute({
        "component_id": req.component_id, "timestamp": req.timestamp or "", "telemetry": telemetry,
        "clipping_flag": req.clipping_flag, "machine_group": req.machine_group,
    })
    out.pop("iso_chunks", None)
    return to_jsonable(out)


@app.get("/risk/{bearing_id}", response_model=schemas.RiskAssessment)
def risk(bearing_id: str, timestamp: Optional[str] = None, demo: bool = False,
         user: Principal = Depends(require(P.RISK_READ))):
    ensure_asset(user, bearing_id)
    from risk.risk_engine import assess_bearing_risk
    from services.fleet_service import get_backend

    get_backend(demo)  # 503 when PostgreSQL is down, unless demo data was asked for

    try:
        r = assess_bearing_risk(bearing_id, timestamp)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return schemas.RiskAssessment.model_validate(to_jsonable(r))


@app.get("/forecast/{bearing_id}")
def forecast_route(bearing_id: str, timestamp: Optional[str] = None, demo: bool = False,
                   user: Principal = Depends(require(P.RISK_READ))):
    """Time until the indicative ISO Zone C level if the recent trend holds, plus fleet context (is this bearing
    following an earlier fault elsewhere?). Backtest: outputs/evaluation_phase6/forecast/."""
    from services import fleet_context, forecast
    from services.fleet_service import get_backend

    ensure_asset(user, bearing_id)
    get_backend(demo)
    if bearing_id not in fleet_context.BEARINGS:
        raise HTTPException(status_code=404, detail=f"Unknown bearing {bearing_id}.")
    f = forecast.forecast_for(bearing_id, timestamp)
    lead = fleet_context.leader_for(bearing_id, f["timestamp"])
    backtest = None
    summary = REPO_ROOT / "outputs" / "evaluation_phase6" / "forecast" / "forecast_summary.json"
    if summary.exists():
        res = json.loads(summary.read_text(encoding="utf-8"))["result"]
        backtest = next((w for w in res["by_window"] if w["window_h"] == forecast.CONFIG["window_hours"]), None)
    return {**f, "follows": lead, "backtest": backtest, "window_hours": forecast.CONFIG["window_hours"]}


@app.post("/signoff", response_model=schemas.SignoffResponse, status_code=201)
def signoff(req: schemas.SignoffRequest, user: Principal = Depends(require(P.MAINTENANCE_WRITE))):
    """The record names the signed-in user (from the session, not the request body); technician_id
    is kept only as an optional badge number the user may add."""
    ensure_asset(user, req.component_id)
    _require_db()
    from services.db_service import create_maintenance_record

    badge = f" (ID {req.technician_id.strip()})" if req.technician_id and req.technician_id.strip() else ""
    desc = (
        f"Signed off by {user.full_name} <{user.email}>, {user.role.lower()}{badge}: {req.action_taken}. "
        f"Confirmed fault: {'TRUE' if req.confirmed_fault else 'FALSE'}."
        + (f" Event: {req.component_id}@{req.event_timestamp}." if req.event_timestamp else "")
        + (f" Notes: {req.notes}" if req.notes else "")
    )
    try:
        rec_id = create_maintenance_record(req.machine_id, req.component_id, req.maintenance_type, desc,
                                           performed_by=user.user_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Sign-off rejected: {exc}")
    return schemas.SignoffResponse(maintenance_id=str(rec_id))


# --------------------------------------------------------------------------- web read models
from services import fleet_service  # noqa: E402
from services.fleet_service import BackendUnavailable  # noqa: E402

EVAL_ML_SUMMARY = REPO_ROOT / "outputs" / "evaluation_phase6" / "ml" / "ml_summary.json"
PREDICTIONS_SHARED_CSV = REPO_ROOT / "outputs" / "predictions" / "anomaly_predictions_shared.csv"


@app.exception_handler(BackendUnavailable)
def _backend_unavailable(_: Request, exc: BackendUnavailable):
    return JSONResponse(status_code=503, content={"detail": str(exc), "code": "db_unavailable"})


from sqlalchemy.exc import ProgrammingError  # noqa: E402


@app.exception_handler(ProgrammingError)
def _schema_out_of_date(_: Request, exc: ProgrammingError):
    """A table the code expects is missing: the database is behind the code's migrations."""
    if "UndefinedTable" in type(getattr(exc, "orig", None)).__name__ or "does not exist" in str(exc.orig):
        return JSONResponse(status_code=503, content={
            "code": "schema_out_of_date",
            "detail": "The database is missing tables added in a newer version. Run: alembic upgrade head, "
                      "then python -m services.notification_service (or re-run the setup script with -SkipPip).",
        })
    raise exc


@app.get("/fleet")
def fleet(demo: bool = False, alerts: int = Query(15, ge=0, le=200), user: Principal = Depends(require(P.FLEET_READ))):
    out = fleet_service.fleet_overview(demo=demo, alerts=alerts if not user.scoped else 200)
    if user.scoped:  # a technician sees only assigned bearings; figures are recomputed from those alone
        bs = [b for b in out["bearings"] if user.can_see(b["bearing_id"])]
        out["bearings"] = bs
        out["latest_alarms"] = [a for a in out["latest_alarms"] if user.can_see(a["bearing_id"])][:alerts]
        out["kpis"] = {
            "bearings": len(bs),
            "high_or_critical": sum(1 for b in bs if b.get("risk_level") in ("HIGH", "CRITICAL")),
            "snapshots": sum(b.get("windows", 0) for b in bs),
            "above_threshold": sum(b.get("above_threshold", 0) for b in bs),
            "clipping_events": sum(b.get("clipping_events", 0) for b in bs),
            "fault_episodes": sum(b.get("episodes", 0) for b in bs),
        }
        out["scope"] = {"assigned_assets": user.assigned_assets}
    return out


@app.get("/machine")
def machine_info(demo: bool = False, user: Principal = Depends(require(P.FLEET_READ))):
    out = fleet_service.machine(demo=demo)
    if user.scoped:
        out["components"] = [c for c in out.get("components", []) if user.can_see(c.get("id"))]
    return out


@app.get("/bearings/{bearing_id}/series")
def bearing_series(bearing_id: str, demo: bool = False, start: Optional[str] = None, end: Optional[str] = None,
                   step: int = Query(1, ge=1, le=100), user: Principal = Depends(require(P.TELEMETRY_READ))):
    ensure_asset(user, bearing_id)
    out = fleet_service.telemetry_series(bearing_id, demo=demo, start=start, end=end, step=step)
    if not out["points"] and not (start or end):
        raise HTTPException(status_code=404, detail=f"No telemetry for '{bearing_id}'")
    return out


@app.get("/bearings/{bearing_id}/snapshots/{timestamp}")
def bearing_snapshot(bearing_id: str, timestamp: str, demo: bool = False, user: Principal = Depends(require(P.TELEMETRY_READ))):
    ensure_asset(user, bearing_id)
    out = fleet_service.snapshot(bearing_id, timestamp, demo=demo)
    if out is None:
        raise HTTPException(status_code=404, detail=f"No snapshot for {bearing_id} at {timestamp}")
    return out


@app.get("/risk/{bearing_id}/trend")
def risk_trend_route(bearing_id: str, demo: bool = False, step: int = Query(6, ge=1, le=100),
                     user: Principal = Depends(require(P.RISK_READ))):
    ensure_asset(user, bearing_id)
    out = fleet_service.risk_trend_points(bearing_id, demo=demo, step=step)
    if not out["points"]:
        raise HTTPException(status_code=404, detail=f"No telemetry for '{bearing_id}'")
    return out


@app.get("/iso/estimate")
def iso_estimate(bearing_id: str = "BRG-01", timestamp: Optional[str] = None,
                 machine_group: int = Query(2, ge=1, le=2), basis: str = Query("bpfo", pattern="^(bpfo|shaft)$"),
                 demo: bool = False, user: Principal = Depends(require(P.ISO_USE))):
    ensure_asset(user, bearing_id)
    fleet_service.get_backend(demo)
    res = orchestrator().run_iso_assessment(component_id=bearing_id, timestamp=timestamp,
                                            machine_group=machine_group, basis=basis)
    out = to_jsonable(res)
    from services.iso_estimator import ISO_BOUNDARIES_MMS, bearing_defect_frequencies

    out["label"] = "Indicative ISO zone, estimated from acceleration, not measured velocity"
    out["running"] = _running_verdict(res["zone"])
    out["defect_frequencies_hz"] = bearing_defect_frequencies()
    out["boundaries_mms"] = list(ISO_BOUNDARIES_MMS.get(machine_group, ISO_BOUNDARIES_MMS[2]))
    return out


@app.post("/iso/check")
def iso_check(req: schemas.IsoCheckRequest, _: Principal = Depends(require(P.ISO_USE))):
    res = orchestrator().run_compliance_check(req.bearing_id, rms_velocity=req.velocity_mms,
                                              machine_group=req.machine_group)
    out = to_jsonable(res)
    from services.iso_estimator import ISO_BOUNDARIES_MMS

    out["label"] = "ISO zone for the velocity you entered"
    out["running"] = _running_verdict(res["zone"])
    out["boundaries_mms"] = list(ISO_BOUNDARIES_MMS.get(req.machine_group, ISO_BOUNDARIES_MMS[2]))
    return out


def _running_verdict(zone: str) -> str:
    return {"Zone A": "Permitted", "Zone B": "Permitted",
            "Zone C": "Limited period only; plan corrective action",
            "Zone D": "Not permitted; stop and inspect"}.get(zone, "Cannot be judged from this signal")


@app.get("/iso/{bearing_id}/timeline")
def iso_timeline(bearing_id: str, machine_group: int = Query(2, ge=1, le=2),
                 basis: str = Query("bpfo", pattern="^(bpfo|shaft)$"), demo: bool = False,
                 user: Principal = Depends(require(P.ISO_USE))):
    ensure_asset(user, bearing_id)
    fleet_service.get_backend(demo)
    out = fleet_service.iso_timeline(bearing_id, machine_group=machine_group, basis=basis)
    if not out["points"]:
        raise HTTPException(status_code=404, detail=f"No feature data for '{bearing_id}'")
    return out


@app.post("/reports/render")
def reports_render(report: schemas.IncidentReport, _: Principal = Depends(require(P.REPORTS_READ))):
    from agents.report_render import report_from_dict

    return {"markdown": render_report_markdown(report_from_dict(report.model_dump(exclude={"markdown"})))}


@app.get("/evaluation/lead-time")
def evaluation_lead_time(bearing_id: str = "BRG-01", approach: str = "shared", persistence: int = 3):
    """The detection lead time exactly as the Phase 6 evaluation wrote it (no recomputation here).
    Public on purpose: it is a published evaluation result (cited on the landing page), not plant data."""
    import json

    import pandas as pd

    if not EVAL_ML_SUMMARY.exists():
        raise HTTPException(status_code=404, detail="Run `python -m evaluation.eval_ml` to produce the lead-time result.")
    data = json.loads(EVAL_ML_SUMMARY.read_text(encoding="utf-8").replace("NaN", "null"))
    row = next((r for r in data.get("lead_time", []) if r["bearing_id"] == bearing_id
                and r["approach"] == approach and r["persistence_windows"] == persistence), None)
    if row is None:
        raise HTTPException(status_code=404, detail="No lead-time row for that bearing, approach and persistence.")
    threshold = None
    if PREDICTIONS_SHARED_CSV.exists() and approach == "shared":
        df = pd.read_csv(PREDICTIONS_SHARED_CSV, usecols=["bearing_id", "selected_threshold"])
        threshold = float(df.loc[df["bearing_id"] == bearing_id, "selected_threshold"].iloc[0])
    return {
        **row,
        "threshold": threshold,
        "threshold_rule": "99th percentile of reconstruction error on the validation split (shared model)",
        "persistent_alarm_rule": f"{persistence} consecutive test-split snapshots above the threshold",
        "source_file": "outputs/evaluation_phase6/ml/ml_summary.json",
        "method_doc": "docs/EVALUATION.md#1-anomaly-detection-ml",
    }


# --------------------------------------------------------------------------- live data and notifications

MAX_UPLOAD_BYTES = 8 * 1024 * 1024


async def _read_upload(file: UploadFile) -> bytes:
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="The file is over 8 MB. Upload one snapshot (about 1 MB) or a smaller CSV at a time.")
    if not content:
        raise HTTPException(status_code=400, detail="The file is empty.")
    return content


def _ingest_call(fn, *args, dry_run: bool):
    from services.ingest_service import IngestError

    if not dry_run:
        _require_db()
    try:
        return fn(*args, dry_run=dry_run).to_dict()
    except IngestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/ingest/raw")
async def ingest_raw(file: UploadFile = File(...), timestamp: Optional[str] = Form(None), dry_run: bool = Form(False),
                     _: Principal = Depends(require(P.INGEST_WRITE))):
    """Upload one raw IMS snapshot file (4 or 8 columns of samples). Scored, stored, notified."""
    from services.ingest_service import ingest_raw as run

    content = await _read_upload(file)
    return _ingest_call(run, content, file.filename or "", timestamp, dry_run=dry_run)


@app.post("/ingest/features")
async def ingest_features(file: UploadFile = File(...), dry_run: bool = Form(False),
                          _: Principal = Depends(require(P.INGEST_WRITE))):
    """Upload a CSV of features: timestamp, bearing_id, rms, kurtosis, peak_to_peak (+ min/max)."""
    from services.ingest_service import ingest_feature_csv as run

    content = await _read_upload(file)
    return _ingest_call(run, content, file.filename or "", dry_run=dry_run)


@app.get("/ingest/batches")
def ingest_batches(limit: int = Query(20, ge=1, le=200), _: Principal = Depends(require(P.INGEST_WRITE))):
    _require_db()
    from services.ingest_service import list_batches

    return {"items": list_batches(limit)}


@app.get("/notifications")
def notifications(status: str = Query("active"), priority: Optional[str] = None, bearing_id: Optional[str] = None, limit: int = Query(100, ge=1, le=500),
                  user: Principal = Depends(require(P.NOTIFICATIONS_READ))):
    """Prioritised notifications. status: active (default), all, OPEN, ACKNOWLEDGED, SNOOZED, RESOLVED, SUPERSEDED.
    Technicians see only the alerts of their assigned bearings (items and counts)."""
    _require_db()
    from services.notification_service import list_notifications

    if bearing_id is not None:
        ensure_asset(user, bearing_id)
    return list_notifications(status=status, priority=priority, bearing_id=bearing_id, limit=limit,
                              bearing_ids=user.assigned_assets if user.scoped else None)


class NotificationAction(schemas._Base):
    action: str
    user: Optional[str] = None
    snooze_hours: Optional[float] = None
    note: Optional[str] = None


@app.post("/notifications/{notification_id}/action")
def notification_action(notification_id: str, body: NotificationAction, user: Principal = Depends(require(P.NOTIFICATIONS_READ))):
    """acknowledge needs notifications:acknowledge (technicians: their assigned bearings only);
    snooze, resolve and reopen need notifications:manage. The acting user is taken from the session."""
    _require_db()
    from services.notification_service import act, notification_component

    needed = P.NOTIFICATIONS_ACK if body.action == "acknowledge" else P.NOTIFICATIONS_MANAGE
    if not user.can(needed):
        raise HTTPException(status_code=403, detail=f"Your role ({user.role.lower()}) cannot {body.action} alerts: needs {needed.value}.")
    comp = notification_component(notification_id)
    if comp is None or not user.can_see(comp):
        raise HTTPException(status_code=404, detail="No such notification")
    try:
        return act(notification_id, body.action, user.full_name, body.snooze_hours, body.note)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such notification")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/notifications/rebuild")
def notifications_rebuild(_: Principal = Depends(require(P.NOTIFICATIONS_MANAGE))):
    """Run every stored reading through the notification rules (idempotent, never delivers)."""
    _require_db()
    from services.notification_service import backfill

    return {"notifications_by_bearing": backfill()}
