"""
AutoInfra: Root Cause Analysis (RCA) section builder.
Deterministic: every statement carries a citation (telemetry ref, episode id, or chunk id).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import pandas as pd

from integration.contracts.interfaces import DiagnosisPayload, EvidenceCitation, RiskAssessmentPayload


def _first(series: pd.DataFrame, mask) -> Optional[pd.Series]:
    hit = series[mask]
    return None if hit.empty else hit.iloc[0]


def build_timeline(series: pd.DataFrame, component_id: str, until: pd.Timestamp, episode: Optional[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Key degradation milestones up to `until`, each with a telemetry reference."""
    if series is None or series.empty:
        return []
    s = series[series["timestamp"] <= until].sort_values("timestamp")
    ratio = s["reconstruction_error"] / s["selected_threshold"].clip(lower=1e-9)
    events: List[Dict[str, str]] = []

    def add(row, what):
        if row is not None:
            t = pd.Timestamp(row["timestamp"]).isoformat()
            events.append({"timestamp": t, "event": what, "reference": f"anomaly_events:{component_id}@{t}"})

    add(_first(s, s["anomaly_status"] == "POTENTIAL_ANOMALY"), "First window above the Q99 threshold")
    if episode:
        events.append({"timestamp": episode["start"], "event": f"Start of fault episode {episode['episode_id']} "
                       f"({episode['anomalous_windows']} anomalous windows so far)", "reference": f"episode:{episode['episode_id']}"})
    add(_first(s, ratio >= 10), "Reconstruction error first exceeds 10x threshold")
    add(_first(s, ratio >= 100), "Reconstruction error first exceeds 100x threshold")
    if {"max_value", "min_value"}.issubset(s.columns):
        add(_first(s, (s["max_value"] >= 4.99) | (s["min_value"] <= -4.99)), "First DAQ clipping (+-5 V saturation)")
    elif "clipping_flag" in s.columns:
        add(_first(s, s["clipping_flag"].astype(bool)), "First DAQ clipping (+-5 V saturation)")
    events.sort(key=lambda e: e["timestamp"])
    return events


def build_rca(
    component_id: str,
    timestamp: str,
    diagnosis: DiagnosisPayload,
    risk: Optional[RiskAssessmentPayload],
    history: Dict[str, Any],
    series: Optional[pd.DataFrame],
    maintenance_directives: List[Dict[str, str]],
    missing_evidence: List[str],
) -> Dict[str, Any]:
    ts = pd.Timestamp(timestamp)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
    episodes = history.get("episodes", []) if history else []
    current_ep = next((e for e in episodes if pd.Timestamp(e["start"]) <= ts <= pd.Timestamp(e["end"])), None)
    if current_ep is None and episodes:
        current_ep = episodes[-1] if pd.Timestamp(episodes[-1]["start"]) <= ts else None

    doc_evidence: List[EvidenceCitation] = [e for e in diagnosis.evidence if e.source_type == "document"]
    root_cause_statements: List[Dict[str, str]] = [{
        "statement": f"Most probable cause: {diagnosis.fault_hypothesis} (confidence {diagnosis.confidence:.2f}, rule-based).",
        "citation": f"anomaly_events:{component_id}@{ts.isoformat()}",
    }]
    from agents.diagnostic_agent import HYPOTHESES
    from services.rag_service import retrieve_evidence

    terms = HYPOTHESES.get(diagnosis.fault_code, {}).get("root_cause_terms", [])
    if terms:
        # Look for an OEM failure-mode subsection that names this fault AND states a root cause.
        pool = [(e.document_code, e.page_number, e.reference, e.excerpt or "") for e in doc_evidence]
        pool += [(c.document_code, c.page_number, c.chunk_id, c.content)
                 for c in retrieve_evidence(f"{' '.join(terms)} root cause corrective action", top_k=4)]
        seen = set()
        for code, page, ref, text in pool:
            for seg in re.split(r"(?m)(?=^\d\.\d\s)", text):
                if "Root Cause:" not in seg or not any(t in seg.lower() for t in terms):
                    continue
                rc = seg.split("Root Cause:", 1)[1].split("Corrective Action:", 1)[0].strip()
                if rc and rc not in seen:
                    seen.add(rc)
                    root_cause_statements.append({
                        "statement": f"OEM-documented root causes for this failure mode: {rc}",
                        "citation": f"{code} p.{page} [chunk {ref}]",
                    })

    contributing: List[Dict[str, str]] = []
    if diagnosis.data_quality == "DAQ_CLIPPED":
        contributing.append({"factor": "Recorded amplitudes are truncated by DAQ saturation; true severity is higher.",
                             "citation": f"anomaly_events:{component_id}@{ts.isoformat()}"})
    if diagnosis.data_quality == "SIGNAL_LOSS":
        contributing.append({"factor": "Snapshot has near-zero signal; RCA relies on the preceding windows.",
                             "citation": f"anomaly_events:{component_id}@{ts.isoformat()}"})
    if current_ep:
        contributing.append({
            "factor": f"Sustained anomaly episode {current_ep['episode_id']} since {current_ep['start']} "
                      f"({current_ep['anomalous_windows']} anomalous windows, peak error {current_ep['peak_reconstruction_error']:.4g}).",
            "citation": f"episode:{current_ep['episode_id']}",
        })
    if risk is not None:
        top = sorted(risk.factors, key=lambda f: f.contribution, reverse=True)[:3]
        for f in top:
            if f.contribution > 0:
                contributing.append({"factor": f"Risk driver '{f.name}' ({f.contribution:.1f} pts): {f.explanation}",
                                     "citation": f"risk_engine:{risk.config_version}"})

    return {
        "problem_statement": {
            "statement": f"{component_id} flagged at {ts.isoformat()}: {diagnosis.fault_hypothesis}.",
            "citation": f"anomaly_events:{component_id}@{ts.isoformat()}",
        },
        "timeline": build_timeline(series, component_id, ts, current_ep) if series is not None else [],
        "probable_root_cause": root_cause_statements,
        "contributing_factors": contributing,
        "corrective_actions": [
            {"action": d.get("action", ""), "citation": d.get("citation", "EVIDENCE_UNAVAILABLE"), "chunk_id": d.get("chunk_id", "")}
            for d in maintenance_directives
        ],
        "verification_required": list(missing_evidence),
        "method": "Deterministic RCA: rule-based diagnosis + episode history + retrieved OEM/ISO guidance; "
                  "conclusions are hypotheses until confirmed by physical inspection (human sign-off).",
    }
