"""
AutoInfra: AI Agent Orchestration Service
Coordinates the deterministic 4-agent state machine DAG without stochastic drift or hallucinations:
Agent 1 (Interpretation) -> Agent 2 (Maintenance/RAG) -> Agent 3 (Compliance) -> Agent 4 (Report)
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

    def generate_incident_report(self, event: AnomalyEventPayload) -> AgentReportPayload:
        """
        Executes the sequential 4-agent DAG for a given AnomalyEventPayload.
        Returns a verified AgentReportPayload contract.
        """
        # Initialize context state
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

        # Step 1: Anomaly Interpretation
        logger.info(f"Executing Agent 1: Interpretation for {event.component_id}")
        state1 = self.agent1.execute(context)
        context.update(state1)

        # Step 2: Maintenance Knowledge Retrieval
        logger.info(f"Executing Agent 2: Maintenance Knowledge for {event.component_id}")
        state2 = self.agent2.execute(context)
        context.update(state2)

        # Step 3: Compliance & ISO 10816-3 Severity
        logger.info(f"Executing Agent 3: Compliance Documentation for {event.component_id}")
        state3 = self.agent3.execute(context)
        context.update(state3)

        # Step 4: Report Synthesis
        logger.info("Executing Agent 4: Final Report Generation")
        state4 = self.agent4.execute(context)

        base_payload: AgentReportPayload = state4["incident_report_payload"]
        provider_res = self.provider.enhance_summary(base_payload)

        evidence = dict(base_payload.telemetry_evidence)
        evidence["agent_provider"] = provider_res.provider_used
        if provider_res.fallback_reason:
            evidence["provider_fallback_reason"] = provider_res.fallback_reason

        return AgentReportPayload(
            incident_summary=provider_res.summary_text,
            telemetry_evidence=evidence,
            diagnostic_hypotheses=base_payload.diagnostic_hypotheses,
            maintenance_directives=base_payload.maintenance_directives,
            compliance_checklist=base_payload.compliance_checklist,
            missing_evidence=base_payload.missing_evidence,
            human_signoff_required=base_payload.human_signoff_required,
        )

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
