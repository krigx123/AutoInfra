"""
AutoInfra Agent 4: Report Generation Agent
Synthesizes the outputs of Anomaly Interpretation, Maintenance Knowledge,
and Compliance Documentation agents into a unified, audit-compliant AgentReportPayload.
"""

from typing import Dict, Any, List
from agents.base_agent import BaseAgent
from integration.contracts.interfaces import AgentReportPayload


class ReportGenerationAgent(BaseAgent):
    """Synthesizes structured multi-agent outputs into an executive incident report."""

    def __init__(self):
        super().__init__(
            name="Report Generation Agent",
            role="Industrial Incident Report Synthesizer",
        )

    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Integrates all prior agent state into AgentReportPayload.
        """
        machine_id = context.get("machine_id", "IMS-RIG-01")
        component_id = context.get("component_id", "BRG-01")
        timestamp = context.get("timestamp", "UNKNOWN_TIMESTAMP")
        severity = context.get("severity_classification", "POTENTIAL ANOMALY")
        rec_error = context.get("reconstruction_error", 0.0)
        threshold = context.get("threshold", 0.5)
        iso_zone = context.get("iso_zone", "Zone C")
        iso_rating = context.get("iso_rating", "Unsatisfactory")

        # 1. Incident Summary
        incident_summary = (
            f"Automated incident alert for Machine '{machine_id}', Component '{component_id}' at {timestamp}. "
            f"PyTorch Autoencoder detected statistical reconstruction anomaly (MSE: {rec_error:.4f} vs. Q99 Cutoff: {threshold:.4f}). "
            f"Classified as {severity}. Indicative ISO 10816-3 zone (estimated from acceleration): {iso_zone} ({iso_rating})."
        )

        # 2. Telemetry Evidence
        telemetry_evidence = {
            "machine_id": machine_id,
            "component_id": component_id,
            "timestamp": timestamp,
            "reconstruction_error": round(rec_error, 6),
            "validation_threshold_q99": round(threshold, 6),
            "error_ratio": context.get("error_ratio", 1.0),
            "dominant_driver": context.get("dominant_feature", "Kurtosis"),
            "feature_attribution_pct": context.get("feature_attribution_pct", {}),
            "clipping_flag": context.get("clipping_flag", False),
            "estimated_velocity_mms": context.get("estimated_rms_velocity_mms", 0.0),
        }
        iso_est = context.get("iso_estimate")
        if iso_est is not None:
            telemetry_evidence.update({
                "iso_label": iso_est.label,
                "iso_zone": iso_est.zone,
                "accel_rms_g": round(iso_est.accel_rms_g, 6),
                "iso_reference_frequency_hz": round(iso_est.reference_frequency_hz, 2),
                "iso_reference_basis": iso_est.reference_basis,
                "estimated_velocity_upper_bound_mms": round(iso_est.velocity_upper_bound_mms, 3),
                "iso_data_quality": iso_est.data_quality,
            })

        # 3. Diagnostic Hypotheses
        hypotheses = context.get("diagnostic_hypotheses", [
            f"Vibration anomaly detected on {component_id} exceeding baseline threshold."
        ])

        # 4. Maintenance Directives
        directives = context.get("maintenance_directives", [])

        # 5. Compliance Checklist
        compliance = context.get("compliance_checklist", [])

        # 6. Missing Evidence
        missing = context.get("missing_evidence", [])

        # Synthesize typed payload
        payload = AgentReportPayload(
            incident_summary=incident_summary,
            telemetry_evidence=telemetry_evidence,
            diagnostic_hypotheses=hypotheses,
            maintenance_directives=directives,
            compliance_checklist=compliance,
            missing_evidence=missing,
            human_signoff_required=True,
        )

        return {"incident_report_payload": payload}
