"""
AutoInfra Agent 3: Compliance Documentation Agent
Evaluates operational vibration telemetry against ISO 10816-3 mechanical standards,
classifies machine severity zones (Zone A/B/C/D), and generates safety audit checklists.
"""

from typing import Dict, Any, List
from agents.base_agent import BaseAgent
from services.iso_estimator import ISO_BOUNDARIES_MMS, classify_velocity, estimate_for_snapshot
from services.rag_service import get_rag_engine


def limits_found_in_source(chunks, machine_group: int) -> bool:
    """True when every zone boundary used for the classification is written in a retrieved
    passage of the indexed standard, so the limits are evidence-backed rather than only in code."""
    text = " ".join(c.content for c in chunks if c is not None)
    return bool(text) and all(f"{v} mm/s" in text or f"{v} -" in text or f"> {v}" in text or f"< {v}" in text
                              for v in ISO_BOUNDARIES_MMS[machine_group])


def asset_sensor_types(component_id: str):
    """Sensor types installed on this asset, from the asset register; None if unavailable."""
    try:
        from sqlalchemy import select
        from database.connection import get_session
        from database.models.models import Sensor, SensorMapping

        with get_session() as s:
            rows = s.execute(select(Sensor.sensor_type).join(SensorMapping, SensorMapping.sensor_id == Sensor.sensor_id)
                             .where(SensorMapping.component_id == component_id)).scalars().all()
            return [r or "" for r in rows]
    except Exception:
        return None


def missing_evidence_for(sensor_types, maintenance_records) -> list:
    """What a certified assessment would need that this asset does not provide.
    Computed from the installed sensor types and the maintenance history, not a fixed list."""
    types = " ".join(sensor_types or []).lower()
    notes = " ".join(str(r) for r in (maintenance_records or [])).lower()
    out = []
    if "velocity" not in types:
        out.append("Housing-mounted broadband RMS velocity (10-1000 Hz) for a certified ISO 10816-3 assessment "
                   "(the zone above is estimated from acceleration).")
    if not any(k in types for k in ("tacho", "keyphasor", "speed")):
        out.append("Tachometer / phase reference (1x and 2x running speed not verified; shaft speed taken from the rig specification).")
    if not any(k in types for k in ("temp", "thermo", "rtd")):
        out.append("Bearing housing temperature reading.")
    if not any(k in notes for k in ("ferrograph", "oil analysis", "lubricant analysis", "wear metal")):
        out.append("Lubricant analysis (ferrography / wear-metal count): no record in the maintenance history.")
    if sensor_types is None:
        out.append("Asset register unavailable: installed sensors could not be checked.")
    return out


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
        Classifies an RMS *velocity* (mm/s) into ISO 10816-3 zones (rigid support):
        Group 2 (15-300 kW): A < 1.4 | B 1.4-2.8 | C 2.8-4.5 | D > 4.5 mm/s
        Group 1 (> 300 kW):  A < 2.3 | B 2.3-4.5 | C 4.5-7.1 | D > 7.1 mm/s
        Velocity must come from services.iso_estimator (never from reconstruction error).
        """
        info = dict(classify_velocity(rms_velocity_mms, machine_group=machine_group))
        if info.get("remedy_days") is None:
            info.pop("remedy_days", None)
        return info

    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Context inputs:
        - component_id, timestamp, clipping_flag, telemetry (optional physical features)
        Real RMS acceleration is taken from the event telemetry or looked up in the
        feature store; it is converted to an indicative velocity (see services.iso_estimator).
        """
        clipping_flag = bool(context.get("clipping_flag", False))
        component_id = context.get("component_id", "BRG-01")
        timestamp = context.get("timestamp", "")
        machine_group = int(context.get("machine_group", 2))

        estimate = estimate_for_snapshot(
            component_id,
            timestamp,
            telemetry=context.get("telemetry") or {},
            clipping_flag=clipping_flag,
            machine_group=machine_group,
            basis=context.get("iso_reference_basis", "bpfo"),
        )
        zone_info = {
            "zone": estimate.zone,
            "rating": estimate.rating,
            "color": estimate.color,
            "allow_operation": estimate.allow_operation,
        }
        estimated_velocity = estimate.velocity_rms_mms

        # Query RAG for ISO 10816-3 chunks
        rag_engine = get_rag_engine()
        retrieved = rag_engine.query_knowledge_base(
            "ISO 10816-3 vibration severity zones velocity thresholds mandatory safety actions",
            top_k=4, min_similarity=0.2,
        )
        # Only ISO-standard chunks may back an ISO compliance claim.
        iso_chunks = [c for c in retrieved if "ISO" in c.document_code.upper()][:2]

        checklist: List[Dict[str, str]] = []
        missing_evidence: List[str] = []

        def _pick(query: str, keywords: List[str]):
            """Best ISO chunk for a specific claim: must be an ISO document AND contain a keyword."""
            pool = list(iso_chunks) + [
                c for c in rag_engine.query_knowledge_base(query, top_k=4, min_similarity=0.15)
                if "ISO" in c.document_code.upper()
            ]
            for c in pool:
                if any(k.lower() in c.content.lower() for k in keywords):
                    return c
            return None

        def _cite(chunk) -> Dict[str, str]:
            if chunk is None:
                return {"citation": "EVIDENCE_UNAVAILABLE", "chunk_id": ""}
            return {
                "citation": f"{chunk.document_title} (Doc: {chunk.document_code}, Page {chunk.page_number})",
                "chunk_id": chunk.chunk_id,
            }

        zone_cite = _cite(_pick("ISO 10816-3 severity zone RMS velocity mm/s thresholds Group 2", ["mm/s"]))
        safety_cite = _cite(_pick("ISO 10816-3 Zone D mandatory safety lockout Zone C notification 14 days",
                                  ["LOTO", "LOCKOUT", "14 days"]))
        daq_cite = _cite(_pick("sensor saturation DAQ integrity clause voltage clipping", ["DAQ", "saturation"]))
        iso_citation = zone_cite["citation"]

        # Mandatory compliance checklist
        if estimate.data_quality in ("SIGNAL_LOSS", "NO_TELEMETRY"):
            checklist.append({
                "item": "Indicative ISO 10816-3 Zone (estimated from acceleration)",
                "status": f"INDETERMINATE - {estimate.rating}",
                "directive": "Severity cannot be assessed from this snapshot; verify rig state and sensor wiring, "
                             "then assess the last snapshot with valid signal.",
                **zone_cite,
            })
        else:
            checklist.append({
                "item": "Indicative ISO 10816-3 Zone (estimated from acceleration)",
                "status": (
                    f"{zone_info['zone']} ({zone_info['rating']}) - est. {estimated_velocity:.2f} mm/s RMS from "
                    f"{estimate.accel_rms_g:.3f} g RMS at {estimate.reference_frequency_hz:.1f} Hz "
                    f"(conservative 1x bound {estimate.velocity_upper_bound_mms:.1f} mm/s)"
                ),
                "directive": {
                    "Zone A": "Permissible for long-term run",
                    "Zone B": "Permissible for long-term run",
                    "Zone C": "Continuous operation not recommended; limited-duration operation until corrective maintenance",
                    "Zone D": "Immediate shutdown and physical inspection required",
                }.get(zone_info["zone"], "Severity cannot be bounded from this signal; physical inspection required"),
                **zone_cite,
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
                **safety_cite,
            })

        if clipping_flag:
            checklist.append({
                "item": "DAQ Integrity Clause (ISO 10816-3 Sec 3.2)",
                "status": "NON-COMPLIANT / CORRUPTED TELEMETRY",
                "directive": "Sensor clipping detected (+-5.0 V). Telemetry data validity suspended. Manual inspection enforced.",
                **daq_cite,
            })

        # Missing evidence: computed from the sensors installed on this asset and its maintenance history.
        limit_chunks = [c for c in rag_engine.query_knowledge_base(
            f"ISO 10816-3 severity zone definitions group {machine_group} RMS velocity mm/s Zone A Zone B Zone C Zone D",
            top_k=6, min_similarity=0.15) if "ISO" in c.document_code.upper()]
        limits_ok = limits_found_in_source(limit_chunks, machine_group)
        missing_evidence.extend(missing_evidence_for(asset_sensor_types(component_id), context.get("maintenance_records")))
        if not limits_ok:
            missing_evidence.append("The zone limits used were not found in the indexed ISO 10816-3 text; "
                                    "check the standard before relying on the zone.")

        return {
            "iso_zone": zone_info["zone"],
            "iso_rating": zone_info["rating"],
            "estimated_rms_velocity_mms": estimated_velocity,
            "iso_estimate": estimate,
            "iso_chunks": iso_chunks,
            "compliance_checklist": checklist,
            "missing_evidence": missing_evidence,
            "iso_limits_in_source": limits_ok,
        }
