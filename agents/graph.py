"""
AutoInfra: LangGraph Multi-Agent Incident Workflow
==================================================

    START -> diagnostic -> history -> maintenance -> compliance -> risk -> report -> END

| Node        | Logic reused / added                                   | Output state key |
|-------------|--------------------------------------------------------|------------------|
| diagnostic  | AnomalyInterpretationAgent + DiagnosticAgent           | diagnosis        |
| history     | services.history_service.get_asset_history (tool)      | history          |
| maintenance | MaintenanceKnowledgeAgent (RAG over OEM manuals)       | maintenance      |
| compliance  | ComplianceDocumentationAgent (RAG + indicative ISO)    | compliance       |
| risk        | risk.risk_engine.compute_risk (deterministic score)    | risk             |
| report      | ReportGenerationAgent + RCA + citations + provider     | report           |

All reasoning is deterministic. The optional LLM provider (AUTOINFRA_AGENT_PROVIDER=openai|gemini)
may only rewrite the narrative summary; its text is rejected if it introduces numbers that are not
present in the grounded report. If `langgraph` is not installed, the same node functions run
sequentially (identical results).
"""

from __future__ import annotations

import logging
import operator
import time
from typing import Any, Callable, Dict, List, Optional, TypedDict

import pandas as pd

from typing_extensions import Annotated

from agents.compliance_agent import ComplianceDocumentationAgent
from agents.diagnostic_agent import DiagnosticAgent
from agents.interpretation_agent import AnomalyInterpretationAgent
from agents.maintenance_agent import MaintenanceKnowledgeAgent
from agents.provider import AgentProvider, resolve_agent_provider
from agents.rca import build_rca
from agents.report_agent import ReportGenerationAgent
from integration.contracts.interfaces import (
    AgentReportPayload,
    AnomalyEventPayload,
    EvidenceCitation,
    RiskAssessmentPayload,
)

logger = logging.getLogger("AutoInfra.Graph")

NODE_ORDER = ["diagnostic", "history", "maintenance", "compliance", "risk", "report"]


class IncidentState(TypedDict, total=False):
    event: AnomalyEventPayload
    context: Dict[str, Any]
    series: Any                       # chronological pandas DataFrame for the bearing
    series_source: str
    diagnosis: Any
    history: Dict[str, Any]
    maintenance: Dict[str, Any]
    compliance: Dict[str, Any]
    risk: Optional[RiskAssessmentPayload]
    report: AgentReportPayload
    trace: Annotated[List[Dict[str, Any]], operator.add]


def _ts(value: str) -> pd.Timestamp:
    t = pd.Timestamp(value)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def _timed(name: str, fn: Callable[[IncidentState], Dict[str, Any]]) -> Callable[[IncidentState], Dict[str, Any]]:
    def wrapper(state: IncidentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        out = fn(state)
        out["trace"] = [{"node": name, "ms": round((time.perf_counter() - t0) * 1000, 1)}]
        return out
    wrapper.__name__ = f"node_{name}"
    return wrapper


class IncidentWorkflow:
    """Builds and runs the incident StateGraph."""

    def __init__(self, provider: Optional[AgentProvider] = None, provider_name: Optional[str] = None,
                 series_loader: Optional[Callable[[str], tuple]] = None):
        self.interpretation = AnomalyInterpretationAgent()
        self.diagnostic = DiagnosticAgent()
        self.maintenance = MaintenanceKnowledgeAgent()
        self.compliance = ComplianceDocumentationAgent()
        self.reporter = ReportGenerationAgent()
        self.provider = provider or resolve_agent_provider(provider_name)
        if series_loader is None:
            from services.history_service import load_series
            series_loader = load_series
        self._load_series = series_loader
        self.engine = "langgraph"
        self._graph = self._build()

    # ------------------------------------------------------------------ nodes
    def _node_diagnostic(self, state: IncidentState) -> Dict[str, Any]:
        ev = state["event"]
        ctx: Dict[str, Any] = {
            "machine_id": ev.machine_id, "component_id": ev.component_id, "sensor_id": ev.sensor_id,
            "timestamp": ev.timestamp, "reconstruction_error": ev.reconstruction_error,
            "threshold": ev.anomaly_threshold, "clipping_flag": ev.clipping_flag,
            "feature_errors": ev.feature_errors, "telemetry": dict(ev.telemetry),
            "model_version": ev.model_version, "anomaly_status": ev.anomaly_status,
        }
        try:
            series, source = self._load_series(ev.component_id)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Series unavailable: %s", exc)
            series, source = pd.DataFrame(), "unavailable"
        if series is not None and not series.empty:
            series = series.sort_values("timestamp").reset_index(drop=True)
            upto = series[series["timestamp"] <= _ts(ev.timestamp)]
            ctx["recent_anomalous"] = list(upto["anomaly_status"].tail(12) == "POTENTIAL_ANOMALY")
        ctx.update(self.interpretation.execute(ctx))
        out = self.diagnostic.execute(ctx)
        ctx["telemetry"] = out["telemetry"]
        ctx["physical_signature"] = out["physical_signature"]
        return {"context": ctx, "diagnosis": out["diagnosis"], "series": series, "series_source": source}

    def _node_history(self, state: IncidentState) -> Dict[str, Any]:
        from services.history_service import get_asset_history

        ev = state["event"]
        try:
            hist = get_asset_history(ev.component_id, until=ev.timestamp).to_dict()
        except Exception as exc:  # pragma: no cover
            hist = {"asset_id": ev.component_id, "error": str(exc), "episodes": [], "maintenance_records": []}
        return {"history": hist}

    def _node_maintenance(self, state: IncidentState) -> Dict[str, Any]:
        ctx = dict(state["context"])
        ctx["diagnosis"] = state.get("diagnosis")  # the retrieval query is built from the hypothesis
        return {"maintenance": self.maintenance.execute(ctx)}

    def _node_compliance(self, state: IncidentState) -> Dict[str, Any]:
        ctx = dict(state["context"])
        ctx["maintenance_records"] = (state.get("history") or {}).get("maintenance_records", [])
        return {"compliance": self.compliance.execute(ctx)}

    def _node_risk(self, state: IncidentState) -> Dict[str, Any]:
        from risk.risk_engine import RiskInputs, compute_risk, inputs_from_series
        from services.history_service import FaultEpisode

        ev = state["event"]
        series = state.get("series")
        iso = state["compliance"].get("iso_estimate")
        episodes = [FaultEpisode(**e) for e in state.get("history", {}).get("episodes", [])]
        if series is not None and not series.empty:
            idx_list = series.index[series["timestamp"] <= _ts(ev.timestamp)]
            if len(idx_list):
                inputs = inputs_from_series(series, ev.component_id, int(idx_list[-1]), episodes=episodes)
                # the event itself is authoritative for error / threshold / clipping
                inputs = RiskInputs(**{**inputs.__dict__,
                                       "reconstruction_error": ev.reconstruction_error,
                                       "threshold": ev.anomaly_threshold,
                                       "clipping_flag": bool(ev.clipping_flag or inputs.clipping_flag),
                                       "timestamp": ev.timestamp,
                                       "iso_zone": iso.zone if iso else inputs.iso_zone,
                                       "data_quality": iso.data_quality if iso else inputs.data_quality})
                return {"risk": compute_risk(inputs)}
        inputs = RiskInputs(
            machine_id=ev.machine_id, component_id=ev.component_id, timestamp=ev.timestamp,
            reconstruction_error=ev.reconstruction_error, threshold=ev.anomaly_threshold,
            recent_anomalous=[ev.anomaly_status == "POTENTIAL_ANOMALY"], iso_zone=iso.zone if iso else "Indeterminate",
            clipping_flag=ev.clipping_flag, past_episodes=0, data_quality=iso.data_quality if iso else "NO_TELEMETRY",
        )
        return {"risk": compute_risk(inputs)}

    def _node_report(self, state: IncidentState) -> Dict[str, Any]:
        ev = state["event"]
        ctx = dict(state["context"])
        ctx.update(state["maintenance"])
        ctx.update(state["compliance"])
        diagnosis = state["diagnosis"]
        risk = state.get("risk")
        base: AgentReportPayload = self.reporter.execute(ctx)["incident_report_payload"]

        rca = build_rca(ev.component_id, ev.timestamp, diagnosis, risk, state.get("history", {}),
                        state.get("series"), base.maintenance_directives, base.missing_evidence)
        citations = _collect_citations(diagnosis, base, state.get("compliance", {}))

        narrative = (
            f"{base.incident_summary} Diagnosis: {diagnosis.fault_hypothesis} "
            f"(confidence {diagnosis.confidence:.2f}). "
            + (f"Deterministic risk score {risk.score:.1f}/100 ({risk.level}). " if risk else "")
            + "Human sign-off is required before any maintenance action."
        )
        evidence = dict(base.telemetry_evidence)
        evidence.update({
            "fault_code": diagnosis.fault_code,
            "diagnosis_confidence": diagnosis.confidence,
            "risk_score": risk.score if risk else None,
            "risk_level": risk.level if risk else None,
            "series_source": state.get("series_source"),
            "workflow_engine": self.engine,
        })
        draft = AgentReportPayload(
            incident_summary=narrative, telemetry_evidence=evidence,
            diagnostic_hypotheses=base.diagnostic_hypotheses, maintenance_directives=base.maintenance_directives,
            compliance_checklist=base.compliance_checklist, missing_evidence=base.missing_evidence,
            human_signoff_required=True, diagnosis=diagnosis, risk_assessment=risk, root_cause_analysis=rca,
            citations=citations, asset_history=state.get("history", {}),
        )
        res = self.provider.enhance_summary(draft)
        evidence["agent_provider"] = res.provider_used
        if res.fallback_reason:
            evidence["provider_fallback_reason"] = res.fallback_reason
            if res.rejected_text:
                evidence["rejected_llm_text"] = res.rejected_text
        report = AgentReportPayload(**{**draft.__dict__, "incident_summary": res.summary_text,
                                       "telemetry_evidence": evidence})
        return {"report": report}

    # ------------------------------------------------------------------ graph
    def _build(self):
        nodes = {
            "diagnostic": self._node_diagnostic, "history": self._node_history,
            "maintenance": self._node_maintenance, "compliance": self._node_compliance,
            "risk": self._node_risk, "report": self._node_report,
        }
        self._nodes = {k: _timed(k, v) for k, v in nodes.items()}
        try:
            from langgraph.graph import END, START, StateGraph
        except ImportError:  # pragma: no cover - exercised only without langgraph
            self.engine = "sequential-fallback"
            return None
        g = StateGraph(IncidentState)
        for name in NODE_ORDER:
            g.add_node(name, self._nodes[name])
        g.add_edge(START, NODE_ORDER[0])
        for a, b in zip(NODE_ORDER, NODE_ORDER[1:]):
            g.add_edge(a, b)
        g.add_edge(NODE_ORDER[-1], END)
        return g.compile()

    def run(self, event: AnomalyEventPayload) -> AgentReportPayload:
        state: Dict[str, Any] = {"event": event, "trace": []}
        if self._graph is not None:
            final = self._graph.invoke(state)
        else:  # pragma: no cover
            final = dict(state)
            for name in NODE_ORDER:
                upd = self._nodes[name](final)
                final["trace"] = final.get("trace", []) + upd.pop("trace", [])
                final.update(upd)
        report: AgentReportPayload = final["report"]
        # attach the real per-node timings (the report node cannot see its own duration)
        return AgentReportPayload(**{**report.__dict__, "workflow_trace": list(final.get("trace", []))})

    def mermaid(self) -> str:
        if self._graph is None:  # pragma: no cover
            return "graph TD;\n" + "\n".join(f"  {a} --> {b};" for a, b in zip(NODE_ORDER, NODE_ORDER[1:]))
        return self._graph.get_graph().draw_mermaid()


def _collect_citations(diagnosis, base: AgentReportPayload, compliance: Dict[str, Any]) -> List[EvidenceCitation]:
    """Unique list of every source the report relies on (documents first-class, with chunk ids)."""
    from services.rag_service import get_rag_engine

    out: List[EvidenceCitation] = []
    seen = set()

    def add(c: EvidenceCitation):
        key = (c.source_type, c.reference, c.claim)
        if key not in seen:
            seen.add(key)
            out.append(c)

    for e in diagnosis.evidence:
        add(e)
    meta = getattr(get_rag_engine(), "_metadata", None) or {}
    by_id = {m.get("chunk_id"): m for m in meta.values()} if isinstance(meta, dict) else {}
    for d in list(base.maintenance_directives) + list(base.compliance_checklist):
        cid = d.get("chunk_id")
        if cid:
            m = by_id.get(cid, {})
            add(EvidenceCitation(
                source_type="document", reference=cid,
                claim=d.get("action") or d.get("item") or "",
                document_code=m.get("document_code"), page_number=m.get("page_number"),
                section_title=m.get("section_title"), excerpt=(m.get("content") or "")[:300],
            ))
    iso = compliance.get("iso_estimate")
    if iso is not None:
        add(EvidenceCitation(
            source_type="computation", reference="services.iso_estimator",
            claim=(f"{iso.label}: {iso.zone} from {iso.accel_rms_g:.4f} g RMS at {iso.reference_frequency_hz:.1f} Hz "
                   f"-> {iso.velocity_rms_mms:.2f} mm/s"),
        ))
    return out


_DEFAULT_WORKFLOW: Optional[IncidentWorkflow] = None


def run_incident_workflow(event: AnomalyEventPayload, provider_name: Optional[str] = None) -> AgentReportPayload:
    """Convenience entry point (reuses one compiled graph per provider setting)."""
    global _DEFAULT_WORKFLOW
    if provider_name is not None:
        return IncidentWorkflow(provider_name=provider_name).run(event)
    if _DEFAULT_WORKFLOW is None:
        _DEFAULT_WORKFLOW = IncidentWorkflow()
    return _DEFAULT_WORKFLOW.run(event)
