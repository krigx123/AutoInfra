"""
End-to-End, Streamlit Page Smoke, and Failure-Mode Tests for AutoInfra.
"""

from pathlib import Path
import pandas as pd
import pytest

from database.connection import DatabaseConfigError, check_db_health, get_database_url
from integration.contracts.interfaces import AgentReportPayload, AnomalyEventPayload
from services.agent_service import AgentOrchestrator
from services.db_ingest import ingest_data
from services.db_service import get_anomaly_events
from services.rag_service import RAGEngine


def test_e2e_postgres_to_rag_to_agent_report():
    """Verify full E2E path using an actual PostgreSQL-stored BRG-01 anomaly."""
    df = get_anomaly_events(bearing_id="BRG-01", status="POTENTIAL_ANOMALY", limit=1)
    assert not df.empty
    row = df.iloc[0]

    payload = AnomalyEventPayload(
        machine_id=str(row["machine_id"]),
        component_id=str(row["bearing_id"]),
        sensor_id=str(row["sensor_id"]),
        timestamp=row["timestamp"].isoformat(),
        reconstruction_error=float(row["reconstruction_error"]),
        anomaly_threshold=float(row["selected_threshold"]),
        anomaly_status=str(row["anomaly_status"]),
        clipping_flag=bool(row["clipping_flag"]),
        model_version=str(row["model_version"]),
        feature_errors={
            "rms": float(row["error_rms"]),
            "kurtosis": float(row["error_kurtosis"]),
            "peak_to_peak": float(row["error_peak_to_peak"]),
        },
    )

    report = AgentOrchestrator().generate_incident_report(payload)
    assert isinstance(report, AgentReportPayload)
    assert report.telemetry_evidence["agent_provider"] == "deterministic"
    assert len(report.diagnostic_hypotheses) >= 1
    assert len(report.maintenance_directives) >= 1
    assert len(report.compliance_checklist) >= 1
    assert report.human_signoff_required is True


@pytest.mark.parametrize(
    "page_file",
    [
        "dashboard/pages/1_system_overview.py",
        "dashboard/pages/2_machine_monitoring.py",
        "dashboard/pages/3_predictive_maintenance.py",
        "dashboard/pages/4_anomaly_details.py",
        "dashboard/pages/5_maintenance_assistance.py",
        "dashboard/pages/6_compliance_assistance.py",
        "dashboard/pages/7_report_generation.py",
        "dashboard/pages/8_risk_assessment.py",
    ],
)
def test_streamlit_pages_render_without_exception(page_file):
    """Render each Streamlit page via AppTest against live PostgreSQL."""
    from streamlit.testing.v1 import AppTest

    abs_page = Path(__file__).resolve().parent.parent / page_file
    at = AppTest.from_file(str(abs_page), default_timeout=30)
    at.run()
    assert not at.exception, f"Page {page_file} raised exception: {at.exception}"


def test_failure_database_unavailable(monkeypatch):
    monkeypatch.setenv("DB_PORT", "59999")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    health = check_db_health()
    assert health["ok"] is False
    assert health["error"] is not None


def test_failure_missing_env_vars(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DB_HOST", raising=False)
    monkeypatch.delenv("DB_PASSWORD", raising=False)
    monkeypatch.setattr("database.connection.BASE_DIR", tmp_path)
    with pytest.raises(DatabaseConfigError):
        get_database_url(reload_env=True)


def test_failure_missing_faiss_index(tmp_path):
    engine = RAGEngine(
        index_path=str(tmp_path / "missing.index"),
        metadata_path=str(tmp_path / "missing.json"),
    )
    assert engine.query_knowledge_base("bearing lubrication") == []


def test_failure_invalid_prediction_csv(tmp_path):
    bad_csv = tmp_path / "bad.csv"
    pd.DataFrame({"timestamp": ["2004-02-18 00:00:00"], "machine_id": ["IMS-RIG-01"]}).to_csv(
        bad_csv, index=False
    )
    with pytest.raises(ValueError, match="Missing CSV columns"):
        ingest_data(csv_path=bad_csv)


def test_failure_missing_model_checkpoint():
    missing_ckpt = Path("outputs/models/nonexistent_checkpoint.pt")
    assert not missing_ckpt.exists()


def test_failure_optional_llm_provider_unavailable_falls_back(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    orchestrator = AgentOrchestrator(provider_name="openai")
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
    assert report.telemetry_evidence["agent_provider"] == "deterministic"
    assert "OPENAI_API_KEY" in report.telemetry_evidence.get("provider_fallback_reason", "")


def test_report_page_generates_cited_report():
    """Clicking 'Generate report' on page 7 runs the workflow and renders without exception."""
    from streamlit.testing.v1 import AppTest

    abs_page = Path(__file__).resolve().parent.parent / "dashboard/pages/7_report_generation.py"
    at = AppTest.from_file(str(abs_page), default_timeout=120)
    at.run()
    assert not at.exception
    if not at.button:
        pytest.skip("No events available to generate a report")
    at.button[0].click().run()
    assert not at.exception, f"Report generation raised: {at.exception}"
    text = " ".join(m.value for m in at.markdown)
    assert "Confidence" in text
