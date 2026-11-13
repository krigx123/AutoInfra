"""
AutoInfra Agent 3: Compliance Documentation Agent
Evaluates operational vibration telemetry against ISO 10816-3 mechanical standards,
classifies machine severity zones (Zone A/B/C/D), and generates safety audit checklists.
"""

from typing import Dict, Any, List
from agents.base_agent import BaseAgent
from services.rag_service import get_rag_engine


class ComplianceDocumentationAgent(BaseAgent):
    """Assesses regulatory compliance and mandatory safety directives under ISO 10816-3."""

    def __init__(self):
        super().__init__(
            name="Compliance Documentation Agent",
            role="ISO 10816-3 Vibration Severity & Safety Compliance Specialist",
        )

    @staticmethod
    def classify_iso_zone(rms_velocity_mms: float, machine_group: int = 2) -> Dict[str, Any]:
        """
        Classifies ISO 10816-3 severity zones:
        Group 2 (Medium Machines 15-300 kW, Rigid Support):
          Zone A (Good): < 1.4 mm/s
          Zone B (Acceptable): 1.4 - 2.8 mm/s
          Zone C (Unsatisfactory): 2.8 - 4.5 mm/s
          Zone D (Dangerous): > 4.5 mm/s
        """
        if machine_group == 2:
            if rms_velocity_mms < 1.4:
                return {"zone": "Zone A", "rating": "Good", "color": "green", "allow_operation": True}
            elif rms_velocity_mms <= 2.8:
                return {"zone": "Zone B", "rating": "Acceptable", "color": "blue", "allow_operation": True}
            elif rms_velocity_mms <= 4.5:
                return {"zone": "Zone C", "rating": "Unsatisfactory", "color": "orange", "allow_operation": False, "remedy_days": 14}
            else:
                return {"zone": "Zone D", "rating": "Dangerous", "color": "red", "allow_operation": False, "remedy_days": 0}
        else:
            if rms_velocity_mms < 2.3:
                return {"zone": "Zone A", "rating": "Good", "color": "green", "allow_operation": True}
            elif rms_velocity_mms <= 4.5:
                return {"zone": "Zone B", "rating": "Acceptable", "color": "blue", "allow_operation": True}
            elif rms_velocity_mms <= 7.1:
                return {"zone": "Zone C", "rating": "Unsatisfactory", "color": "orange", "allow_operation": False, "remedy_days": 14}
            else:
                return {"zone": "Zone D", "rating": "Dangerous", "color": "red", "allow_operation": False, "remedy_days": 0}

    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Context inputs:
        - reconstruction_error, threshold, clipping_flag, component_id, rms
        """
        clipping_flag = context.get("clipping_flag", False)
        rec_error = context.get("reconstruction_error", 0.0)
        threshold = context.get("threshold", 0.5)

        # Estimate RMS velocity (mm/s) from acceleration RMS or reconstruction ratio
        rms_accel = context.get("feature_errors", {}).get("rms", 0.2)
        # Empirical conversion proxy for test rig
        estimated_velocity = max(0.5, float(rms_accel * 8.5) if not clipping_flag else 6.2)

        zone_info = self.classify_iso_zone(estimated_velocity, machine_group=2)
        if clipping_flag:
            zone_info["zone"] = "Zone D"
            zone_info["rating"] = "Dangerous (DAQ Saturation Enforced)"
            zone_info["color"] = "red"
            zone_info["allow_operation"] = False

        # Query RAG for ISO 10816-3 chunks
        rag_engine = get_rag_engine()
        iso_chunks = rag_engine.query_knowledge_base("ISO 10816-3 severity zones safety actions", top_k=2, min_similarity=0.25)

        checklist: List[Dict[str, str]] = []
        missing_evidence: List[str] = []

        # Mandatory compliance checklist
        checklist.append({
            "item": "ISO 10816-3 Severity Classification",
            "status": f"{zone_info['zone']} ({zone_info['rating']}) at ~{estimated_velocity:.2f} mm/s",
            "directive": "Permissible for long-term run" if zone_info["allow_operation"] else "Immediate remedial action / inspection required",
        })

        if zone_info["zone"] in ["Zone C", "Zone D"]:
            checklist.append({
                "item": "Safety Protocol Enforcement",
                "status": "MANDATORY ACTION" if zone_info["zone"] == "Zone D" else "WARNING NOTIFICATION",
                "directive": (
                    "Execute Lockout/Tagout (LOTO) and halt motor drive prior to physical inspection."
                    if zone_info["zone"] == "Zone D" else
                    "Notify plant maintenance supervisor; schedule physical verification within 14 days."
                ),
            })

        if clipping_flag:
            checklist.append({
                "item": "DAQ Integrity Clause (ISO 10816-3 Sec 3.2)",
                "status": "NON-COMPLIANT / CORRUPTED TELEMETRY",
                "directive": "Sensor clipping detected (+-5.0 V). Telemetry data validity suspended. Manual inspection enforced.",
            })

        # Missing evidence items
        missing_evidence.append("Phase angle / tachometer pulse signal (1x/2x rotational frequency unverified).")
        missing_evidence.append("Direct temperature sensor reading on pillow block housing.")
        missing_evidence.append("Recent lubricant ferrography / wear metal particulate count.")

        return {
            "iso_zone": zone_info["zone"],
            "iso_rating": zone_info["rating"],
            "estimated_rms_velocity_mms": estimated_velocity,
            "compliance_checklist": checklist,
            "missing_evidence": missing_evidence,
        }
