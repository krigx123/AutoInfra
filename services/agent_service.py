"""
AutoInfra: AI Agent Orchestration Service
Entry point for incident analysis. `generate_incident_report` runs the LangGraph workflow in
agents/graph.py: Diagnostic -> History -> Maintenance (RAG) -> Compliance (RAG + ISO) -> Risk -> Report.
"""

import logging
from typing import Dict, Any, Optional

from integration.contracts.interfaces import AnomalyEventPayload, AgentReportPayload
from agents.interpretation_agent import AnomalyInterpretationAgent
from agents.maintenance_agent import MaintenanceKnowledgeAgent
from agents.compliance_agent import ComplianceDocumentationAgent
from agents.report_agent import ReportGenerationAgent
from agents.provider import resolve_agent_provider

logger = logging.getLogger("AutoInfra.AgentOrchestrator")


class AgentOrchestrator:
    """
    Deterministic multi-agent execution pipeline for industrial anomaly investigation.
    Supports optional env-configured LLM narrative enhancement with automatic
    deterministic fallback.
    """

    def __init__(self, provider_name: Optional[str] = None):
        self.agent1 = AnomalyInterpretationAgent()
        self.agent2 = MaintenanceKnowledgeAgent()
        self.agent3 = ComplianceDocumentationAgent()
        self.agent4 = ReportGenerationAgent()
        self.provider = resolve_agent_provider(provider_name)
        self._workflow = None

    @property
    def workflow(self):
        """Lazily compiled LangGraph workflow sharing this orchestrator's provider."""
        if self._workflow is None:
            from agents.graph import IncidentWorkflow

            self._workflow = IncidentWorkflow(provider=self.provider)
        return self._workflow

    def generate_incident_report(self, event: AnomalyEventPayload) -> AgentReportPayload:
        """
        Runs the LangGraph incident workflow (agents/graph.py):
        diagnostic -> history -> maintenance -> compliance -> risk -> report.
        Returns an AgentReportPayload that additionally carries the diagnosis (hypothesis,
        confidence, cited evidence), the deterministic risk assessment, an RCA section and the
        full citation list.
        """
        logger.info("Running incident workflow for %s @ %s", event.component_id, event.timestamp)
        return self.workflow.run(event)

    def generate_incident_report_legacy(self, event: AnomalyEventPayload) -> AgentReportPayload:
        """Original sequential 4-agent DAG (kept for comparison in the Phase 6 evaluation)."""
        context: Dict[str, Any] = {
            "machine_id": event.machine_id,
            "component_id": event.component_id,
            "sensor_id": event.sensor_id,
            "timestamp": event.timestamp,
            "reconstruction_error": event.reconstruction_error,
            "threshold": event.anomaly_threshold,
            "clipping_flag": event.clipping_flag,
            "feature_errors": event.feature_errors,
            "telemetry": dict(event.telemetry),
            "model_version": event.model_version,
            "anomaly_status": event.anomaly_status,
        }
        for agent in (self.agent1, self.agent2, self.agent3):
            context.update(agent.execute(context))
        base_payload: AgentReportPayload = self.agent4.execute(context)["incident_report_payload"]
        provider_res = self.provider.enhance_summary(base_payload)
        evidence = dict(base_payload.telemetry_evidence)
        evidence["agent_provider"] = provider_res.provider_used
        if provider_res.fallback_reason:
            evidence["provider_fallback_reason"] = provider_res.fallback_reason
        return AgentReportPayload(**{**base_payload.__dict__, "incident_summary": provider_res.summary_text,
                                     "telemetry_evidence": evidence})

    def run_iso_assessment(
        self,
        component_id: str = "BRG-01",
        timestamp: Optional[str] = None,
        machine_group: int = 2,
        basis: str = "bpfo",
        telemetry: Optional[Dict[str, float]] = None,
        clipping_flag: bool = False,
    ) -> Dict[str, Any]:
        """
        Indicative ISO 10816-3 assessment for a real snapshot: RMS acceleration (g) from the
        feature store -> velocity via v = a / (2*pi*f) -> zone. Used by Dashboard Page 6 and the API.
        When timestamp is None, the latest snapshot with a valid (non-dropout) signal is used.
        """
        from services.iso_estimator import SIGNAL_LOSS_RMS_G, estimate_for_snapshot
        from services.feature_store import get_bearing_features

        if timestamp is None and not telemetry:
            series = get_bearing_features(component_id)
            if not series.empty:
                valid = series[series["rms"] >= SIGNAL_LOSS_RMS_G]
                row = (valid if not valid.empty else series).iloc[-1]
                timestamp = row["timestamp"].isoformat()
                clipping_flag = clipping_flag or bool(row["max_value"] >= 4.99 or row["min_value"] <= -4.99)

        estimate = estimate_for_snapshot(
            component_id, timestamp or "", telemetry=telemetry, clipping_flag=clipping_flag,
            machine_group=machine_group, basis=basis,
        )

        from services.rag_service import get_rag_engine
        chunks = get_rag_engine().query_knowledge_base(
            "ISO 10816-3 vibration severity zones velocity thresholds mandatory safety actions",
            top_k=4, min_similarity=0.2,
        )
        citations = [
            {
                "code": c.document_code,
                "title": c.document_title,
                "section": c.section_title,
                "page": c.page_number,
                "text": c.content[:160] + "...",
            }
            for c in chunks if "ISO" in c.document_code.upper()
        ]
        return {
            "component_id": component_id,
            "timestamp": timestamp,
            "estimate": estimate,
            "machine_group": f"Group {machine_group}",
            "zone": estimate.zone,
            "rating": estimate.rating,
            "color": estimate.color,
            "allow_operation": estimate.allow_operation,
            "remedy_window_days": estimate.remedy_days or 0,
            "citations": citations,
        }

    def run_compliance_check(
        self,
        component_id: str = "BRG-01",
        rms_velocity: float = 2.5,
        machine_group: int = 2,
    ) -> Dict[str, Any]:
        """
        Classify an operator-supplied *measured* RMS velocity (mm/s, 10-1000 Hz).
        Use run_iso_assessment() to estimate the zone from IMS acceleration data.
        """
        zone_info = ComplianceDocumentationAgent.classify_iso_zone(rms_velocity, machine_group=machine_group)

        from services.rag_service import get_rag_engine
        rag_engine = get_rag_engine()
        chunks = rag_engine.query_knowledge_base("ISO 10816-3 severity zones safety actions", top_k=2, min_similarity=0.2)

        citations = []
        for c in chunks:
            citations.append({
                "code": c.document_code,
                "title": c.document_title,
                "section": c.section_title,
                "page": c.page_number,
                "text": c.content[:160] + "...",
            })

        return {
            "component_id": component_id,
            "rms_velocity_mms": rms_velocity,
            "machine_group": f"Group {machine_group} (Medium Machines 15-300 kW)",
            "zone": zone_info["zone"],
            "rating": zone_info["rating"],
            "color": zone_info["color"],
            "allow_operation": zone_info["allow_operation"],
            "remedy_window_days": zone_info.get("remedy_days", 0),
            "citations": citations,
        }
