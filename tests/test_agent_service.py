"""
Tests for AI Agent Orchestration and ISO 10816-3 Compliance.
"""

from integration.contracts.interfaces import AnomalyEventPayload, AgentReportPayload
from services.agent_service import AgentOrchestrator
from agents.compliance_agent import ComplianceDocumentationAgent


def test_iso_severity_zone_classification():
    # Group 2 Rigid Support
    zone_a = ComplianceDocumentationAgent.classify_iso_zone(1.0, machine_group=2)
    assert zone_a["zone"] == "Zone A"
    assert zone_a["allow_operation"] is True

    zone_b = ComplianceDocumentationAgent.classify_iso_zone(2.0, machine_group=2)
    assert zone_b["zone"] == "Zone B"

    zone_c = ComplianceDocumentationAgent.classify_iso_zone(3.5, machine_group=2)
    assert zone_c["zone"] == "Zone C"
    assert zone_c["allow_operation"] is False

    zone_d = ComplianceDocumentationAgent.classify_iso_zone(6.0, machine_group=2)
    assert zone_d["zone"] == "Zone D"
    assert zone_d["allow_operation"] is False


def test_agent_orchestrator_generate_report():
    orchestrator = AgentOrchestrator()
    event = AnomalyEventPayload(
        machine_id="IMS-RIG-01",
        component_id="BRG-01",
        sensor_id="S-001",
        timestamp="2004-02-18T15:32:39Z",
        reconstruction_error=1.842105,
        anomaly_threshold=0.589656,
        anomaly_status="POTENTIAL_ANOMALY",
        clipping_flag=False,
        model_version="ae_shared_v1.0",
        feature_errors={"rms": 0.82, "kurtosis": 0.74, "peak_to_peak": 0.28},
    )

    report = orchestrator.generate_incident_report(event)
    assert isinstance(report, AgentReportPayload)
    assert "IMS-RIG-01" in report.incident_summary
    assert "BRG-01" in report.incident_summary
    assert len(report.diagnostic_hypotheses) >= 1
    assert len(report.maintenance_directives) >= 1
    assert len(report.compliance_checklist) >= 1
    assert report.human_signoff_required is True


def test_agent_clipping_alert():
    orchestrator = AgentOrchestrator()
    clipped_event = AnomalyEventPayload(
        machine_id="IMS-RIG-01",
        component_id="BRG-01",
        sensor_id="S-001",
        timestamp="2004-02-19T05:02:39Z",
        reconstruction_error=18204.0,
        anomaly_threshold=0.589656,
        anomaly_status="POTENTIAL_ANOMALY",
        clipping_flag=True,
        model_version="ae_shared_v1.0",
        feature_errors={"rms": 120.0, "kurtosis": 85.0, "peak_to_peak": 210.0},
    )

    report = orchestrator.generate_incident_report(clipped_event)
    assert any("CLIPPING" in h or "saturation" in h.lower() for h in report.diagnostic_hypotheses)
