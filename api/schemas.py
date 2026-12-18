"""
Pydantic models mirroring the dataclass contracts in integration/contracts/interfaces.py.
Responses are built with `Model.model_validate(to_jsonable(dataclass_instance))`.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class _Base(BaseModel):
    model_config = ConfigDict(extra="ignore")


class AnomalyEventIn(_Base):
    """Mirror of AnomalyEventPayload (request body for POST /diagnose)."""
    machine_id: str = "IMS-RIG-01"
    component_id: str = Field(..., examples=["BRG-01"])
    sensor_id: str = Field("S-001", examples=["S-001"])
    timestamp: str = Field(..., examples=["2004-02-19T04:12:39+00:00"])
    reconstruction_error: float
    anomaly_threshold: float
    anomaly_status: str = "POTENTIAL_ANOMALY"
    clipping_flag: bool = False
    model_version: str = "ae_shared_v1.0"
    feature_errors: Dict[str, float] = Field(default_factory=dict)
    event_id: Optional[str] = None
    telemetry: Dict[str, float] = Field(default_factory=dict)


class IsoCheckRequest(_Base):
    """A measured RMS velocity (mm/s, 10-1000 Hz) to classify against ISO 10816-3."""
    bearing_id: str = "BRG-01"
    velocity_mms: float = Field(..., gt=0, le=100)
    machine_group: int = Field(2, ge=1, le=2)


class DiagnoseRequest(_Base):
    """Either a full `event`, or `component_id` + `timestamp` of an event stored in PostgreSQL."""
    event: Optional[AnomalyEventIn] = None
    component_id: Optional[str] = None
    timestamp: Optional[str] = None
    include_markdown: bool = False
    save: bool = False  # store the report in PostgreSQL (incident_reports) and return its report_id


class FeatureRow(_Base):
    """One snapshot's features, as computed by the Spark job or services.ingest_service."""
    bearing_id: str
    timestamp: str
    rms: float
    kurtosis: float
    peak_to_peak: float
    min_value: Optional[float] = None
    max_value: Optional[float] = None


class ComplianceRequest(_Base):
    """A stored event (component_id + timestamp) or a bearing with measured features."""
    component_id: str
    timestamp: Optional[str] = None
    rms: Optional[float] = None
    kurtosis: Optional[float] = None
    peak_to_peak: Optional[float] = None
    clipping_flag: bool = False
    machine_group: int = 2


class RAGChunk(_Base):
    chunk_id: str
    document_title: str
    document_code: str
    section_title: str
    page_number: int
    similarity_score: float
    content: str
    # Source and provenance (added with the RAG knowledge-base upgrade; all optional, so older
    # clients that read only the fields above are unaffected).
    source_type: Optional[str] = None             # manufacturer_documentation | standards_reference | engineering_reference | nasa_research | autoinfra_illustrative
    source_name: Optional[str] = None
    document_url: Optional[str] = None
    publication_date: Optional[str] = None
    authority_rank: Optional[int] = None          # 1 = most authoritative
    verification_status: Optional[str] = None     # of this passage: Published / Unverified / Illustrative ...
    document_verification_status: Optional[str] = None
    value_status_labels: Optional[List[str]] = None
    section_path: Optional[str] = None
    page_end: Optional[int] = None
    technical_topic: Optional[str] = None
    fault_category: Optional[List[str]] = None
    equipment_type: Optional[str] = None
    bearing_type: Optional[str] = None


class EvidenceResponse(_Base):
    query: str
    top_k: int
    embedding_engine: Optional[str]
    latency_ms: float
    results: List[RAGChunk]


class EvidenceCitation(_Base):
    source_type: str
    reference: str
    claim: str
    document_code: Optional[str] = None
    page_number: Optional[int] = None
    section_title: Optional[str] = None
    excerpt: Optional[str] = None
    similarity_score: Optional[float] = None


class Diagnosis(_Base):
    fault_hypothesis: str
    fault_code: str
    confidence: float
    confidence_breakdown: Dict[str, float]
    evidence: List[EvidenceCitation]
    rationale: str
    alternative_hypotheses: List[str] = []
    data_quality: str = "OK"


class RiskFactor(_Base):
    name: str
    raw_value: Any
    normalized: float
    weight: float
    contribution: float
    explanation: str


class RiskAssessment(_Base):
    machine_id: str
    component_id: str
    timestamp: str
    score: float
    level: str
    factors: List[RiskFactor]
    weights: Dict[str, float]
    config_version: str
    summary: str
    data_quality: str = "OK"


class IncidentReport(_Base):
    """Mirror of AgentReportPayload (+ Phase 4-6 extensions)."""
    incident_summary: str
    telemetry_evidence: Dict[str, Any]
    diagnostic_hypotheses: List[str]
    maintenance_directives: List[Dict[str, Any]]
    compliance_checklist: List[Dict[str, Any]]
    missing_evidence: List[str]
    human_signoff_required: bool = True
    diagnosis: Optional[Diagnosis] = None
    risk_assessment: Optional[RiskAssessment] = None
    root_cause_analysis: Dict[str, Any] = {}
    citations: List[EvidenceCitation] = []
    asset_history: Dict[str, Any] = {}
    workflow_trace: List[Dict[str, Any]] = []
    markdown: Optional[str] = None
    report_id: Optional[str] = None


class FaultEpisode(_Base):
    episode_id: str
    component_id: str
    start: str
    end: str
    anomalous_windows: int
    span_windows: int
    duration_hours: float
    peak_reconstruction_error: float
    peak_timestamp: str
    mean_error_ratio: float
    clipping_windows: int


class AssetHistory(_Base):
    asset_id: str
    source: str
    total_windows: int
    anomalous_windows: int
    episodes: List[FaultEpisode]
    isolated_alerts: int
    maintenance_records: List[Dict[str, Any]] = []
    episode_rule: Dict[str, int] = {}
    first_timestamp: Optional[str] = None
    last_timestamp: Optional[str] = None


class Asset(_Base):
    component_id: str
    name: str
    type: str
    machine_id: str
    sensor_id: str
    total_windows: int
    anomalies_flagged: int
    latest_timestamp: Optional[str] = None


class AnomalyRecord(_Base):
    event_id: str
    timestamp: str
    machine_id: str
    bearing_id: str
    sensor_id: str
    reconstruction_error: float
    selected_threshold: float
    anomaly_status: str
    clipping_flag: bool
    model_version: str
    rms: Optional[float] = None
    kurtosis: Optional[float] = None
    peak_to_peak: Optional[float] = None


class SignoffRequest(_Base):
    machine_id: str = "IMS-RIG-01"
    component_id: str = Field(..., examples=["BRG-01"])
    technician_id: Optional[str] = Field(None, max_length=60, description="Optional badge number; the signer is the signed-in user.")
    action_taken: str = Field(..., min_length=3)
    confirmed_fault: bool = False
    event_timestamp: Optional[str] = None
    notes: Optional[str] = None
    maintenance_type: str = "TECHNICIAN_SIGNOFF"


class SignoffResponse(_Base):
    maintenance_id: str
    status: str = "recorded"


class Health(_Base):
    status: str
    database: Dict[str, Any]
    rag: Dict[str, Any]
    workflow_engine: str
    agent_provider: str
