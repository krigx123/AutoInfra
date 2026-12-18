"""
AutoInfra: stored incident reports (implementation plan section 9, "diagnosis_reports")
======================================================================================

Every report generated through the API is saved as it was generated (full JSON plus the fields
people search by: bearing, time, fault, confidence, risk, ISO zone). A report is never regenerated
when read back, so what a technician signed off is what stays on record.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

import pandas as pd

from integration.contracts.interfaces import AgentReportPayload


def save_report(report: AgentReportPayload, event_timestamp: str, machine_id: str, component_id: str) -> str:
    from agents.report_render import to_jsonable
    from database.connection import get_session
    from database.models.models import IncidentReport

    ev = report.telemetry_evidence or {}
    iso = next((c.get("status", "").split(" (")[0] for c in report.compliance_checklist
                if str(c.get("item", "")).startswith("Indicative ISO")), None)
    ts = pd.Timestamp(event_timestamp)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
    row = IncidentReport(
        report_id=uuid.uuid4(), machine_id=machine_id, component_id=component_id,
        event_timestamp=ts.to_pydatetime(),
        fault_code=getattr(report.diagnosis, "fault_code", None),
        fault_hypothesis=getattr(report.diagnosis, "fault_hypothesis", None),
        confidence=getattr(report.diagnosis, "confidence", None),
        risk_score=getattr(report.risk_assessment, "score", None),
        risk_level=getattr(report.risk_assessment, "level", None),
        iso_zone=iso[:30] if iso else None,
        human_review_required=bool(report.human_signoff_required),
        provider=str(ev.get("agent_provider") or "deterministic")[:120],
        report=to_jsonable(report),
    )
    with get_session() as s:
        s.add(row)
        s.commit()
        return str(row.report_id)


def _summary(r) -> Dict[str, Any]:
    return {
        "report_id": str(r.report_id), "machine_id": r.machine_id, "component_id": r.component_id,
        "event_timestamp": r.event_timestamp.isoformat(), "fault_code": r.fault_code,
        "fault_hypothesis": r.fault_hypothesis, "confidence": r.confidence, "risk_score": r.risk_score,
        "risk_level": r.risk_level, "iso_zone": r.iso_zone, "human_review_required": r.human_review_required,
        "provider": r.provider, "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def get_report(report_id: str) -> Optional[Dict[str, Any]]:
    from database.connection import get_session
    from database.models.models import IncidentReport

    try:
        rid = uuid.UUID(str(report_id))
    except ValueError:
        return None
    with get_session() as s:
        r = s.get(IncidentReport, rid)
        return None if r is None else {**_summary(r), "report": r.report}


def list_reports(component_id: Optional[str] = None, limit: int = 50, component_ids: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """component_ids (optional) limits the list to those bearings: a technician's assigned assets."""
    from sqlalchemy import select

    from database.connection import get_session
    from database.models.models import IncidentReport

    q = select(IncidentReport).order_by(IncidentReport.created_at.desc()).limit(limit)
    if component_id:
        q = q.where(IncidentReport.component_id == component_id)
    if component_ids is not None:
        q = q.where(IncidentReport.component_id.in_(component_ids))
    with get_session() as s:
        return [_summary(r) for r in s.execute(q).scalars().all()]
