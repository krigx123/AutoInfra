"""
Tests for the LangGraph incident workflow (agents/graph.py), diagnosis, RCA, citations and the
LLM number-grounding guard. Runs with NO LLM key (deterministic provider).
"""

import json

import pytest

from agents.diagnostic_agent import DiagnosticAgent, classify_signature
from agents.graph import NODE_ORDER, IncidentWorkflow
from agents.provider import AgentProvider, ProviderResult, guard_llm_text, ungrounded_numbers
from agents.report_render import render_report_markdown, report_to_dict
from integration.contracts.interfaces import AgentReportPayload, AnomalyEventPayload, DiagnosisPayload, RiskAssessmentPayload
from rag.db_sync import chunk_exists_in_postgres
from services.agent_service import AgentOrchestrator

LATE_EVENT = AnomalyEventPayload(
    machine_id="IMS-RIG-01", component_id="BRG-01", sensor_id="S-001",
    timestamp="2004-02-19T04:12:39+00:00", reconstruction_error=126.661711,
    anomaly_threshold=0.5896557643391341, anomaly_status="POTENTIAL_ANOMALY",
    clipping_flag=False, model_version="ae_shared_v1.0",
)


@pytest.fixture(scope="module")
def late_report():
    """Late-stage BRG-01 event, deterministic provider (no LLM key needed)."""
    return IncidentWorkflow(provider_name="deterministic").run(LATE_EVENT)


def test_graph_runs_all_nodes_in_order(late_report):
    assert [t["node"] for t in late_report.workflow_trace] == NODE_ORDER
    assert late_report.telemetry_evidence["workflow_engine"] == "langgraph"
    assert late_report.telemetry_evidence["agent_provider"] == "deterministic"


def test_diagnosis_has_hypothesis_confidence_evidence_rationale(late_report):
    d = late_report.diagnosis
    assert isinstance(d, DiagnosisPayload)
    assert d.fault_code == "ADVANCED_SPALLING"
    assert 0.0 <= d.confidence <= 0.90
    assert d.rationale and "Confidence" in d.rationale
    assert any(e.source_type == "telemetry" for e in d.evidence)
    assert any(e.source_type == "document" for e in d.evidence)


def test_risk_is_attached_and_high(late_report):
    r = late_report.risk_assessment
    assert isinstance(r, RiskAssessmentPayload)
    assert r.level in ("HIGH", "CRITICAL")
    assert late_report.telemetry_evidence["risk_score"] == r.score


def test_rca_section_and_every_claim_cited(late_report):
    rca = late_report.root_cause_analysis
    for key in ("problem_statement", "timeline", "probable_root_cause", "contributing_factors", "corrective_actions"):
        assert key in rca
    assert rca["problem_statement"]["citation"].startswith("anomaly_events:")
    assert all(s["citation"] for s in rca["probable_root_cause"])
    assert all(s["citation"] for s in rca["contributing_factors"])
    assert all(t["reference"] for t in rca["timeline"])
    assert any("Root Cause" in s["statement"] or "root causes" in s["statement"] for s in rca["probable_root_cause"])
    # every directive / checklist item cites a source; document citations point at real chunks
    for item in list(late_report.maintenance_directives) + list(late_report.compliance_checklist):
        assert item.get("citation")
        if item.get("chunk_id"):
            assert chunk_exists_in_postgres(item["chunk_id"])
    for c in late_report.citations:
        if c.source_type == "document":
            assert chunk_exists_in_postgres(c.reference)


def test_report_renders_markdown_and_json(late_report):
    md = render_report_markdown(late_report)
    for heading in ("## 2. Diagnosis", "## 3. Risk assessment", "## 4. Root cause analysis", "## 10. Sources"):
        assert heading in md
    payload = report_to_dict(late_report)
    json.dumps(payload)  # JSON-serialisable
    assert payload["diagnosis"]["fault_code"] == "ADVANCED_SPALLING"


def test_orchestrator_uses_graph():
    report = AgentOrchestrator().generate_incident_report(LATE_EVENT)
    assert isinstance(report, AgentReportPayload)
    assert report.diagnosis is not None and report.risk_assessment is not None


def test_signal_loss_event_is_not_diagnosed_as_bearing_fault():
    ev = AnomalyEventPayload(
        machine_id="IMS-RIG-01", component_id="BRG-01", sensor_id="S-001",
        timestamp="2004-02-19T06:22:39+00:00", reconstruction_error=652.793052,
        anomaly_threshold=0.5896557643391341, anomaly_status="POTENTIAL_ANOMALY",
        clipping_flag=False, model_version="ae_shared_v1.0",
    )
    rep = IncidentWorkflow(provider_name="deterministic").run(ev)
    assert rep.diagnosis.fault_code == "SIGNAL_LOSS"
    assert rep.risk_assessment.data_quality == "SIGNAL_LOSS"


def test_signature_rules():
    base = {"rms": {"mean": 0.077, "std": 0.001}, "kurtosis": {"mean": 0.44, "std": 0.1}}
    assert classify_signature({"rms": 0.002, "kurtosis": 0.0}, base, True)["code"] == "SIGNAL_LOSS"
    assert classify_signature({"rms": 0.30, "kurtosis": 5.0}, base, True)["code"] == "ADVANCED_SPALLING"
    assert classify_signature({"rms": 0.09, "kurtosis": 5.0}, base, True)["code"] == "INCIPIENT_RACEWAY_DEFECT"
    assert classify_signature({"rms": 0.12, "kurtosis": 0.5}, base, True)["code"] == "DISTRIBUTED_DEGRADATION"
    assert classify_signature({"rms": 0.078, "kurtosis": 0.45}, base, True)["code"] == "STATISTICAL_DRIFT"
    assert classify_signature({"rms": 0.078, "kurtosis": 0.45}, base, False)["code"] == "NOMINAL"


def test_diagnostic_confidence_without_documents_is_lower():
    ctx = {"component_id": "BRG-01", "timestamp": "2004-02-19T04:12:39+00:00", "reconstruction_error": 126.7,
           "threshold": 0.5897, "anomaly_status": "POTENTIAL_ANOMALY", "recent_anomalous": [True] * 12}
    with_docs = DiagnosticAgent().execute(ctx)["diagnosis"]
    no_docs = DiagnosticAgent(retriever=lambda q, k: []).execute(ctx)["diagnosis"]
    assert no_docs.confidence < with_docs.confidence
    assert no_docs.confidence_breakdown["literature_support"] == 0.0


def test_number_guard_rejects_invented_values(late_report):
    assert ungrounded_numbers("Zone C at 3.19 mm/s", ["velocity 3.1943 mm/s zone C"]) == []
    assert ungrounded_numbers("limit is 7.1 mm/s", ["velocity 3.19 mm/s"]) == ["7.1"]
    ok = guard_llm_text(f"Risk is {late_report.risk_assessment.score} out of 100.", late_report, "fake:llm")
    assert ok.provider_used == "fake:llm"
    bad = guard_llm_text("ISO requires shutdown above 11.2 mm/s.", late_report, "fake:llm")
    assert bad.provider_used == "deterministic" and "ungrounded" in bad.fallback_reason


def test_llm_provider_can_only_change_summary_not_score():
    class FakeLLM(AgentProvider):
        name = "fake"

        def enhance_summary(self, report):
            return ProviderResult(provider_used="fake:llm", summary_text="LLM narrative: risk is explained.")

    rep = IncidentWorkflow(provider=FakeLLM()).run(LATE_EVENT)
    det = IncidentWorkflow(provider_name="deterministic").run(LATE_EVENT)
    assert rep.incident_summary.startswith("LLM narrative")
    assert rep.risk_assessment.score == det.risk_assessment.score
    assert rep.diagnosis.confidence == det.diagnosis.confidence
