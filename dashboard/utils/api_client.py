"""
Dashboard access to diagnosis / risk / evidence.
If AUTOINFRA_API_URL is set (e.g. http://localhost:8000) the dashboard calls the FastAPI service;
otherwise it calls the Python services in-process. Both paths return the same contract objects.
"""

from __future__ import annotations

import os
from dataclasses import asdict
from typing import List, Optional

from integration.contracts.interfaces import AgentReportPayload, AnomalyEventPayload, RAGChunkPayload, RiskAssessmentPayload


def api_url() -> Optional[str]:
    url = os.getenv("AUTOINFRA_API_URL", "").strip()
    return url.rstrip("/") or None


def mode_label() -> str:
    return f"API ({api_url()})" if api_url() else "In-process services"


def generate_report(event: AnomalyEventPayload) -> AgentReportPayload:
    if api_url():
        import requests

        from agents.report_render import report_from_dict

        resp = requests.post(f"{api_url()}/diagnose", json={"event": asdict(event)}, timeout=120)
        resp.raise_for_status()
        return report_from_dict(resp.json())
    from services.agent_service import AgentOrchestrator

    return AgentOrchestrator().generate_incident_report(event)


def risk_assessment(bearing_id: str, timestamp: Optional[str] = None) -> RiskAssessmentPayload:
    if api_url():
        import requests

        from integration.contracts.interfaces import RiskFactorContribution

        resp = requests.get(f"{api_url()}/risk/{bearing_id}", params={"timestamp": timestamp} if timestamp else None, timeout=60)
        resp.raise_for_status()
        d = resp.json()
        d["factors"] = [RiskFactorContribution(**f) for f in d["factors"]]
        return RiskAssessmentPayload(**d)
    from risk.risk_engine import assess_bearing_risk

    return assess_bearing_risk(bearing_id, timestamp)


def search_evidence(query: str, top_k: int = 4, min_similarity: Optional[float] = None) -> List[RAGChunkPayload]:
    if api_url():
        import requests

        params = {"q": query, "top_k": top_k}
        if min_similarity is not None:
            params["min_similarity"] = min_similarity
        resp = requests.get(f"{api_url()}/evidence", params=params, timeout=60)
        resp.raise_for_status()
        return [RAGChunkPayload(**c) for c in resp.json()["results"]]
    from services.rag_service import retrieve_evidence

    return retrieve_evidence(query, top_k=top_k, min_similarity=min_similarity)
