"""
AutoInfra Diagnostic Agent (LangGraph "Interpretation/Diagnostic" node logic)
============================================================================

Turns telemetry + model output into ONE primary fault hypothesis with a deterministic
confidence in [0, 1], the evidence that supports it (every item cited) and a rationale.

Physical signature (vs. the bearing's own healthy TRAIN-split baseline):
  rms_ratio = rms / baseline_rms_mean
  kurt_z    = (kurtosis - baseline_kurtosis_mean) / baseline_kurtosis_std     (excess kurtosis)
  kurtosis_elevated <=> kurt_z >= 3 AND Pearson kurtosis (= excess + 3) > 4.0
      (4.0 is the NSK guide's "high kurtosis" level, which is stated in Pearson units)

Rules (first match wins), mirroring the NSK troubleshooting matrix (OEM-NSK-GUIDE-REV4 p.3):
  SIGNAL_LOSS               rms < 0.01 g (rig stopped / sensor dropout)
  ADVANCED_SPALLING         kurtosis elevated AND rms_ratio >= 2.0
  INCIPIENT_RACEWAY_DEFECT  kurtosis elevated AND rms_ratio <  2.0
  DISTRIBUTED_DEGRADATION   rms_ratio >= 1.3 AND kurtosis not elevated
  STATISTICAL_DRIFT         model flags the window but no physical signature
  NOMINAL                   not flagged and no physical signature

Confidence = 0.30*model_evidence + 0.30*physical_signature + 0.20*persistence + 0.20*literature_support
  model_evidence      = 0 if ratio<=1 else min(1, log10(ratio)/2)          (100x threshold -> 1)
  physical_signature  = hypothesis-specific strength in [0,1] (see _signature_strength)
  persistence         = fraction of the last 12 windows flagged anomalous
  literature_support  = 1 if a retrieved chunk contains the hypothesis' key terms, 0.5 if only
                        unrelated chunks were retrieved, 0 if nothing was retrieved
  For NOMINAL, model_evidence = 1 - min(1, ratio) and persistence = 1 - fraction (absence of alarms
  supports "no fault"). DAQ clipping multiplies confidence by 0.9 (amplitudes truncated). All
  telemetry-only hypotheses are capped at 0.90 (no inspection performed). SIGNAL_LOSS is a
  measurement fact (rms below floor) and gets a fixed 0.95.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from agents.base_agent import BaseAgent
from integration.contracts.interfaces import DiagnosisPayload, EvidenceCitation

SIGNAL_LOSS_RMS_G = 0.01
NSK_HIGH_KURTOSIS_PEARSON = 4.0

HYPOTHESES = {
    "SIGNAL_LOSS": {
        "text": "Data-acquisition signal loss (rig stopped or accelerometer dropout) - not a measured bearing condition",
        "query": "sensor saturation DAQ integrity clause accelerometer signal validity",
        "keywords": ["daq", "sensor"],
    },
    "ADVANCED_SPALLING": {
        "text": "Advanced rolling-contact fatigue spalling of the bearing raceway (outer race most likely)",
        "query": "high kurtosis elevated RMS advanced spalling plan replacement outer ring fatigue flaking",
        "keywords": ["spall"],
        "root_cause_terms": ["spalling", "flaking"],
    },
    "INCIPIENT_RACEWAY_DEFECT": {
        "text": "Incipient localized raceway defect (early micro-spalling)",
        "query": "high kurtosis normal RMS early micro-spalling raceway lubricate monitor",
        "keywords": ["micro-spalling", "spall"],
        "root_cause_terms": ["spalling", "flaking"],
    },
    "DISTRIBUTED_DEGRADATION": {
        "text": "Distributed degradation: unbalance, misalignment, looseness or lubrication breakdown",
        "query": "high RMS normal kurtosis unbalance misalignment shaft looseness lubrication",
        "keywords": ["unbalance", "misalignment"],
        "root_cause_terms": ["unbalance", "misalignment", "lubrication"],
    },
    "STATISTICAL_DRIFT": {
        "text": "Statistical drift flagged by the autoencoder without a clear physical fault signature",
        "query": "vibration monitoring signal interpretation RMS kurtosis baseline",
        "keywords": ["rms", "kurtosis"],
    },
    "NOMINAL": {
        "text": "No fault indicated (window within the healthy operating envelope)",
        "query": "vibration monitoring baseline routine logging",
        "keywords": ["routine", "baseline"],
    },
}

# No telemetry-only diagnosis is certain: fault confirmation requires physical inspection.
CONFIDENCE_CEILING = 0.90

WEIGHTS = {"model_evidence": 0.30, "physical_signature": 0.30, "persistence": 0.20, "literature_support": 0.20}


def _clip01(x: float) -> float:
    return float(max(0.0, min(1.0, x)))


def classify_signature(telemetry: Dict[str, float], baseline: Dict[str, Dict[str, float]], flagged: bool) -> Dict[str, Any]:
    rms = telemetry.get("rms")
    kurt = telemetry.get("kurtosis")
    if rms is None or not baseline:
        return {"code": "STATISTICAL_DRIFT" if flagged else "NOMINAL", "rms_ratio": None, "kurt_z": None, "kurt_elevated": False}
    if rms < SIGNAL_LOSS_RMS_G:
        return {"code": "SIGNAL_LOSS", "rms_ratio": rms / baseline["rms"]["mean"], "kurt_z": None, "kurt_elevated": False}
    rms_ratio = rms / baseline["rms"]["mean"]
    kurt_z = (kurt - baseline["kurtosis"]["mean"]) / max(baseline["kurtosis"]["std"], 1e-9) if kurt is not None else 0.0
    kurt_elev = bool(kurt is not None and kurt_z >= 3.0 and (kurt + 3.0) > NSK_HIGH_KURTOSIS_PEARSON)
    if kurt_elev and rms_ratio >= 2.0:
        code = "ADVANCED_SPALLING"
    elif kurt_elev:
        code = "INCIPIENT_RACEWAY_DEFECT"
    elif rms_ratio >= 1.3:
        code = "DISTRIBUTED_DEGRADATION"
    else:
        code = "STATISTICAL_DRIFT" if flagged else "NOMINAL"
    return {"code": code, "rms_ratio": rms_ratio, "kurt_z": kurt_z, "kurt_elevated": kurt_elev}


def _signature_strength(sig: Dict[str, Any]) -> float:
    code, r, z = sig["code"], sig.get("rms_ratio") or 1.0, sig.get("kurt_z") or 0.0
    if code == "ADVANCED_SPALLING":
        return _clip01(0.5 * _clip01((r - 1.0) / 3.0) + 0.5 * _clip01(z / 10.0))
    if code == "INCIPIENT_RACEWAY_DEFECT":
        return _clip01(z / 10.0)
    if code == "DISTRIBUTED_DEGRADATION":
        return _clip01((r - 1.0) / 2.0)
    if code == "NOMINAL":
        return 1.0 - _clip01(max(r - 1.0, 0.0) / 0.3)
    return 0.0


class DiagnosticAgent(BaseAgent):
    """Produces a DiagnosisPayload (hypothesis, confidence, cited evidence, rationale)."""

    def __init__(self, retriever=None):
        super().__init__(name="Diagnostic Agent", role="Fault Hypothesis & Evidence Synthesis")
        self._retriever = retriever

    def _retrieve(self, query: str, top_k: int = 3):
        if self._retriever is not None:
            return self._retriever(query, top_k)
        from services.rag_service import retrieve_evidence

        return retrieve_evidence(query, top_k=top_k)

    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        from services.feature_store import get_feature_row, get_healthy_baseline

        comp = context.get("component_id", "BRG-01")
        ts = context.get("timestamp", "")
        err = float(context.get("reconstruction_error", 0.0))
        thr = float(context.get("threshold", 0.5))
        flagged = context.get("anomaly_status", "POTENTIAL_ANOMALY") == "POTENTIAL_ANOMALY"
        clipping = bool(context.get("clipping_flag", False))
        recent = list(context.get("recent_anomalous") or [])[-12:]

        telemetry = dict(context.get("telemetry") or {})
        if "rms" not in telemetry:
            telemetry.update({k: v for k, v in (get_feature_row(comp, ts) or {}).items() if k not in telemetry})
        baseline = get_healthy_baseline(comp)
        sig = classify_signature(telemetry, baseline, flagged)
        code = sig["code"]
        hyp = HYPOTHESES[code]

        ratio = err / max(thr, 1e-9)
        model_ev = 0.0 if ratio <= 1 else _clip01(math.log10(ratio) / 2.0)
        persistence = (sum(bool(x) for x in recent) / len(recent)) if recent else float(flagged)
        if code == "NOMINAL":
            # for the "no fault" hypothesis, *absence* of alarms is the supporting evidence
            model_ev = 1.0 - _clip01(ratio)
            persistence = 1.0 - persistence
        chunks = self._retrieve(hyp["query"], 3)
        matching = [c for c in chunks if any(k in c.content.lower() for k in hyp["keywords"])]
        literature = 1.0 if matching else (0.5 if chunks else 0.0)
        physical = _signature_strength(sig)

        breakdown = {
            "model_evidence": round(model_ev, 4),
            "physical_signature": round(physical, 4),
            "persistence": round(persistence, 4),
            "literature_support": literature,
        }
        if code == "SIGNAL_LOSS":
            confidence = 0.95
        else:
            confidence = sum(WEIGHTS[k] * breakdown[k] for k in WEIGHTS)
            if clipping:
                confidence *= 0.9
            confidence = min(confidence, CONFIDENCE_CEILING)
        follower = None
        if code not in ("SIGNAL_LOSS", "NOMINAL") and ts:
            try:
                from services.fleet_context import CONFIG as FLEET, leader_for

                follower = leader_for(comp, ts)
            except Exception:  # fleet context is advisory; never block a diagnosis
                follower = None
            if follower:
                confidence *= FLEET["follower_confidence"]
        confidence = round(_clip01(confidence), 3)

        ref = f"anomaly_events:{comp}@{ts}"
        evidence: List[EvidenceCitation] = [
            EvidenceCitation(
                source_type="telemetry", reference=ref,
                claim=f"Reconstruction error {err:.4g} vs Q99 threshold {thr:.4g} (ratio {ratio:.2f}x); status "
                      f"{'POTENTIAL_ANOMALY' if flagged else 'NORMAL'}.",
            ),
        ]
        if telemetry.get("rms") is not None and baseline:
            evidence.append(EvidenceCitation(
                source_type="telemetry", reference=ref,
                claim=(f"RMS acceleration {telemetry['rms']:.4f} g = {sig['rms_ratio']:.2f}x the healthy baseline "
                       f"{baseline['rms']['mean']:.4f} g (train split)."),
            ))
            if telemetry.get("kurtosis") is not None and sig.get("kurt_z") is not None:
                evidence.append(EvidenceCitation(
                    source_type="telemetry", reference=ref,
                    claim=(f"Excess kurtosis {telemetry['kurtosis']:.3f} (Pearson {telemetry['kurtosis'] + 3:.3f}) vs baseline "
                           f"{baseline['kurtosis']['mean']:.3f} excess: z = {sig['kurt_z']:.1f}."),
                ))
        if recent:
            evidence.append(EvidenceCitation(
                source_type="telemetry", reference=f"anomaly_events:{comp}:last_{len(recent)}_windows",
                claim=f"{sum(bool(x) for x in recent)} of the last {len(recent)} windows were flagged anomalous.",
            ))
        if clipping:
            evidence.append(EvidenceCitation(
                source_type="telemetry", reference=ref,
                claim="DAQ clipping at +-5 V: peak amplitude and kurtosis are truncated (lower bounds).",
            ))
        if follower:
            evidence.append(EvidenceCitation(
                source_type="telemetry", reference=f"anomaly_events:{follower['leader']}@{follower['leader_onset']}",
                claim=follower["reason"],
            ))
        for c in (matching or chunks)[:2]:
            evidence.append(EvidenceCitation(
                source_type="document", reference=c.chunk_id, claim=f"Reference guidance relevant to {code}.",
                document_code=c.document_code, page_number=c.page_number, section_title=c.section_title,
                excerpt=c.content, similarity_score=c.similarity_score,
            ))

        parts = [f"Primary hypothesis {code}: {hyp['text']}."]
        if sig.get("rms_ratio") is not None and code != "SIGNAL_LOSS":
            parts.append(
                f"RMS is {sig['rms_ratio']:.2f}x baseline and excess kurtosis z = {sig['kurt_z']:.1f} "
                f"({'elevated' if sig['kurt_elevated'] else 'not elevated'} under the NSK >4.0 Pearson rule combined with z >= 3)."
            )
        if code == "SIGNAL_LOSS":
            parts.append(f"RMS {telemetry.get('rms', float('nan')):.4f} g is below the {SIGNAL_LOSS_RMS_G} g floor; the large "
                         "reconstruction error reflects a dead signal, so no bearing-condition claim is made.")
        parts.append(
            f"Confidence {confidence:.2f} = 0.30*model {model_ev:.2f} + 0.30*physical {physical:.2f} + "
            f"0.20*persistence {persistence:.2f} + 0.20*literature {literature:.1f}"
            + (" x 0.9 (clipping)" if clipping and code != "SIGNAL_LOSS" else "")
            + (f", capped at {CONFIDENCE_CEILING:.2f} pending physical inspection" if code != "SIGNAL_LOSS" else "")
            + (" (fixed for signal loss)" if code == "SIGNAL_LOSS" else "") + "."
        )
        if follower:
            parts.append(f"Confidence then x {FLEET['follower_confidence']:.1f}: {follower['reason']}")
        if not matching:
            parts.append("No retrieved manual chunk explicitly describes this signature; literature support is partial.")

        alternatives = [HYPOTHESES[c]["text"] for c in ("ADVANCED_SPALLING", "INCIPIENT_RACEWAY_DEFECT", "DISTRIBUTED_DEGRADATION")
                        if c != code][:2]
        if follower:
            alternatives = [f"No fault on this bearing: vibration transmitted from {follower['leader']}"] + alternatives[:1]
        quality = "SIGNAL_LOSS" if code == "SIGNAL_LOSS" else ("DAQ_CLIPPED" if clipping else "OK")

        diagnosis = DiagnosisPayload(
            fault_hypothesis=hyp["text"], fault_code=code, confidence=confidence,
            confidence_breakdown=breakdown, evidence=evidence, rationale=" ".join(parts),
            alternative_hypotheses=alternatives, data_quality=quality,
        )
        return {"diagnosis": diagnosis, "physical_signature": sig, "telemetry": telemetry}
