"""
AutoInfra: Incident report serialisation (Markdown + JSON-safe dict).
Used by the FastAPI service (POST /diagnose, /reports/render), the web app and scripts/run_demo.py.
"""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
import math
from typing import Any, Dict

from integration.contracts.interfaces import AgentReportPayload


def to_jsonable(obj: Any) -> Any:
    """Recursively convert dataclasses / numpy / pandas values into JSON-safe Python types."""
    if is_dataclass(obj):
        return to_jsonable(asdict(obj))
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [to_jsonable(v) for v in obj]
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    if hasattr(obj, "item") and not isinstance(obj, (str, bytes)):
        try:
            obj = obj.item()
        except Exception:
            pass
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    return obj


def report_to_dict(report: AgentReportPayload) -> Dict[str, Any]:
    return to_jsonable(report)


def _cite(c) -> str:
    if c.source_type == "document":
        return f"[{c.document_code} p.{c.page_number} · chunk `{c.reference[:8]}`]"
    return f"[{c.source_type}: `{c.reference}`]"


def render_report_markdown(report: AgentReportPayload) -> str:
    ev = report.telemetry_evidence
    L = []
    L.append(f"# Incident Report — {ev.get('component_id')} @ {ev.get('timestamp')}")
    L.append("")
    L.append(f"**Machine:** {ev.get('machine_id')} · **Provider:** {ev.get('agent_provider', 'deterministic')} · "
             f"**Workflow:** {ev.get('workflow_engine', 'legacy')} · **Human sign-off required:** "
             f"{'YES' if report.human_signoff_required else 'NO'}")
    L.append("")
    L.append("## 1. Executive summary")
    L.append(report.incident_summary)
    L.append("")

    d = report.diagnosis
    if d is not None:
        L.append("## 2. Diagnosis")
        L.append(f"- **Fault hypothesis:** {d.fault_hypothesis} (`{d.fault_code}`)")
        L.append(f"- **Confidence:** {d.confidence:.2f} — breakdown: " +
                 ", ".join(f"{k} {v:.2f}" for k, v in d.confidence_breakdown.items()))
        L.append(f"- **Data quality:** {d.data_quality}")
        L.append(f"- **Rationale:** {d.rationale}")
        L.append("- **Evidence:**")
        for e in d.evidence:
            L.append(f"  - {e.claim} {_cite(e)}")
        if d.alternative_hypotheses:
            L.append("- **Alternatives considered:** " + "; ".join(d.alternative_hypotheses))
        L.append("")

    r = report.risk_assessment
    if r is not None:
        L.append("## 3. Risk assessment (deterministic)")
        L.append(f"**Score {r.score:.1f}/100 — {r.level}** (`{r.config_version}`, data quality {r.data_quality})")
        L.append("")
        L.append("| Factor | Raw value | Sub-score | Weight | Points | Explanation |")
        L.append("|---|---|---|---|---|---|")
        for f in r.factors:
            L.append(f"| {f.name} | {f.raw_value} | {f.normalized:.2f} | {f.weight:.2f} | {f.contribution:.1f} | {f.explanation} |")
        L.append("")
        L.append(r.summary)
        L.append("")

    rca = report.root_cause_analysis or {}
    if rca:
        L.append("## 4. Root cause analysis")
        ps = rca.get("problem_statement", {})
        L.append(f"**Problem statement:** {ps.get('statement', '')} [`{ps.get('citation', '')}`]")
        L.append("")
        if rca.get("timeline"):
            L.append("**Timeline**")
            L.append("")
            L.append("| UTC | Event | Source |")
            L.append("|---|---|---|")
            for t in rca["timeline"]:
                L.append(f"| {t['timestamp']} | {t['event']} | `{t['reference']}` |")
            L.append("")
        L.append("**Probable root cause**")
        for s in rca.get("probable_root_cause", []):
            L.append(f"- {s['statement']} [`{s['citation']}`]")
        if rca.get("contributing_factors"):
            L.append("")
            L.append("**Contributing factors**")
            for s in rca["contributing_factors"]:
                L.append(f"- {s['factor']} [`{s['citation']}`]")
        if rca.get("verification_required"):
            L.append("")
            L.append("**Verification required before confirming the root cause**")
            for s in rca["verification_required"]:
                L.append(f"- {s}")
        L.append("")
        L.append(f"_{rca.get('method', '')}_")
        L.append("")

    L.append("## 5. Diagnostic hypotheses (feature attribution)")
    for h in report.diagnostic_hypotheses:
        L.append(f"- {h}")
    L.append("")
    L.append("## 6. Maintenance directives")
    for m in report.maintenance_directives:
        L.append(f"- **{m.get('action', '')}** — {m.get('instruction', '')}  ")
        L.append(f"  _Source: {m.get('citation', 'EVIDENCE_UNAVAILABLE')}_" + (f" · chunk `{m['chunk_id'][:8]}`" if m.get("chunk_id") else ""))
    L.append("")
    L.append("## 7. Compliance checklist")
    for c in report.compliance_checklist:
        L.append(f"- **{c.get('item', '')}:** {c.get('status', '')} → {c.get('directive', '')}  ")
        L.append(f"  _Source: {c.get('citation', 'EVIDENCE_UNAVAILABLE')}_" + (f" · chunk `{c['chunk_id'][:8]}`" if c.get("chunk_id") else ""))
    L.append("")
    L.append("## 8. Missing evidence")
    for m in report.missing_evidence:
        L.append(f"- {m}")
    L.append("")

    hist = report.asset_history or {}
    if hist:
        L.append("## 9. Asset history")
        L.append(f"Source: {hist.get('source')} · windows {hist.get('total_windows')} · anomalous {hist.get('anomalous_windows')} · "
                 f"isolated alerts {hist.get('isolated_alerts')} · maintenance records {len(hist.get('maintenance_records', []))}")
        for e in hist.get("episodes", []):
            L.append(f"- `{e['episode_id']}` {e['start']} → {e['end']}: {e['anomalous_windows']} anomalous windows, "
                     f"peak error {e['peak_reconstruction_error']:.4g}")
        L.append("")

    if report.citations:
        L.append("## 10. Sources")
        L.append("")
        L.append("| # | Type | Reference | Document / page | Supports |")
        L.append("|---|---|---|---|---|")
        for i, c in enumerate(report.citations, 1):
            doc = f"{c.document_code} p.{c.page_number}" if c.document_code else "—"
            claim = c.claim.replace("|", "/")
            L.append(f"| {i} | {c.source_type} | `{c.reference}` | {doc} | {claim} |")
        L.append("")

    L.append("## 11. Technician sign-off")
    L.append("- [ ] Physical inspection performed  - [ ] Root cause confirmed  - [ ] Action taken recorded in `maintenance_records`")
    L.append("")
    L.append("_Generated by AutoInfra. Diagnosis and risk are deterministic; any LLM text only rephrases the summary "
             "and is rejected if it introduces ungrounded numbers. Manuals in data/manuals are project-generated reference PDFs._")
    return "\n".join(L)


def report_from_dict(d: Dict[str, Any]) -> AgentReportPayload:
    """Rebuild an AgentReportPayload (with nested contracts) from its JSON form (e.g. API response)."""
    from integration.contracts.interfaces import (
        DiagnosisPayload,
        EvidenceCitation,
        RiskAssessmentPayload,
        RiskFactorContribution,
    )

    d = dict(d)
    d.pop("markdown", None)
    d.pop("report_id", None)  # storage id, not part of the payload contract
    if d.get("diagnosis"):
        dg = dict(d["diagnosis"])
        dg["evidence"] = [EvidenceCitation(**e) for e in dg.get("evidence", [])]
        d["diagnosis"] = DiagnosisPayload(**dg)
    if d.get("risk_assessment"):
        r = dict(d["risk_assessment"])
        r["factors"] = [RiskFactorContribution(**f) for f in r.get("factors", [])]
        d["risk_assessment"] = RiskAssessmentPayload(**r)
    d["citations"] = [EvidenceCitation(**c) for c in d.get("citations", [])]
    return AgentReportPayload(**d)
