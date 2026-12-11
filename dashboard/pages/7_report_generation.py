"""
Dashboard Page 7: Incident report and technician sign-off
Runs the LangGraph workflow (diagnosis -> history -> manuals -> ISO -> risk -> report) for a stored
event and shows the diagnosis with its confidence, the root cause analysis, every source, and the
sign-off form that writes to maintenance_records.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import json
from html import escape

import pandas as pd
import streamlit as st

from agents.report_render import render_report_markdown, report_to_dict
from dashboard.utils.api_client import api_url, generate_report, mode_label
from dashboard.utils.data_provider import load_anomaly_events, load_bearing_ids, require_backend
from dashboard.utils.ui import badge, callout, facts_panel, html, meter, page_header, section
from integration.contracts.interfaces import AnomalyEventPayload

backend, is_demo = require_backend()
page_header(
    "Incident report",
    "Generate a cited incident report for a flagged snapshot, review it, and sign it off.",
    {"Workflow": "LangGraph, 6 steps", "Source": mode_label()},
)

bearing_ids = load_bearing_ids(backend)
if not bearing_ids:
    callout("No components found. Run <code>python -m services.db_ingest</code> first.")
    st.stop()

c1, c2 = st.columns([1, 2])
with c1:
    selected = st.selectbox("Bearing", bearing_ids, index=0)
events = load_anomaly_events(backend, bearing_id=selected, status="POTENTIAL_ANOMALY")
if events.empty:
    events = load_anomaly_events(backend, bearing_id=selected)
if events.empty:
    callout("No events stored for this bearing.", "advisory")
    st.stop()
labels = [f"{t:%Y-%m-%d %H:%M}" + ("  (signal lost)" if r < 0.01 else "") for t, r in zip(events["timestamp"], events["rms"])]
default_idx = next((i for i, r in enumerate(events["rms"]) if r >= 0.01), 0)
with c2:
    chosen = st.selectbox("Flagged snapshot (UTC, newest first)", labels, index=default_idx)
row = events.iloc[labels.index(chosen)]

if st.button("Generate report", type="primary"):
    event = AnomalyEventPayload(
        machine_id=str(row["machine_id"]), component_id=str(row["bearing_id"]), sensor_id=str(row["sensor_id"]),
        timestamp=pd.Timestamp(row["timestamp"]).isoformat(), reconstruction_error=float(row["reconstruction_error"]),
        anomaly_threshold=float(row["selected_threshold"]), anomaly_status=str(row["anomaly_status"]),
        clipping_flag=bool(row.get("clipping_flag", False)), model_version=str(row.get("model_version", "ae_shared_v1.0")),
        feature_errors={"rms": float(row.get("error_rms", 0.0)), "kurtosis": float(row.get("error_kurtosis", 0.0)),
                        "peak_to_peak": float(row.get("error_peak_to_peak", 0.0))},
        telemetry={k: float(row[k]) for k in ("rms", "kurtosis", "peak_to_peak", "min_value", "max_value") if k in row},
    )
    with st.spinner("Diagnosing, reading history and manuals, checking ISO, scoring risk"):
        try:
            st.session_state["current_report"] = generate_report(event)
            st.session_state["current_report_key"] = (selected, chosen)
        except Exception as exc:
            callout(f"Report generation failed: {escape(str(exc))}", "critical")

rep = st.session_state.get("current_report")
if rep is None or st.session_state.get("current_report_key") != (selected, chosen):
    callout("Choose a snapshot and select <b>Generate report</b>. Diagnosis and risk are computed by rules; "
            "every statement in the report links to a measurement, a fault episode, or a manual passage.")
    st.stop()

ev = rep.telemetry_evidence
d, r = rep.diagnosis, rep.risk_assessment

section("Summary")
callout(escape(rep.incident_summary))

left, right = st.columns([3, 2], gap="large")
with left:
    section("Diagnosis")
    if d is not None:
        html(f"<h3 style='margin:0 0 0.3rem'>{escape(d.fault_hypothesis)}</h3>")
        html(f"<div style='color:#8995A1'>Confidence {d.confidence:.2f} (rule-based, capped at 0.90 until inspected)</div>"
             + meter(d.confidence))
        st.caption(", ".join(f"{k.replace('_', ' ')} {v:.2f}" for k, v in d.confidence_breakdown.items()))
        st.markdown(d.rationale.replace('*', '\\*'))
        items = "".join(
            f"<li>{escape(e.claim)}<div class='src'>"
            + (f"{escape(e.document_code or '')}, page {e.page_number}" if e.source_type == "document" else escape(e.reference))
            + "</div></li>" for e in d.evidence)
        html(f"<ul class='ai-evidence'>{items}</ul>")
with right:
    section("Risk")
    if r is not None:
        facts_panel([
            ("Score", f"{r.score:.1f} / 100"),
            ("Level", badge(r.level, r.level.title())),
            ("Top factor", max(r.factors, key=lambda x: x.contribution).name.replace("_", " ")),
            ("Data quality", badge(r.data_quality)),
            ("ISO zone (est.)", f"{ev.get('iso_zone', 'n/a')}, {ev.get('estimated_velocity_mms', 0):.2f} mm/s"),
            ("DAQ clipping", "Yes" if ev.get("clipping_flag") else "No"),
        ])
        st.caption("Full factor breakdown on the Risk assessment page.")

rca = rep.root_cause_analysis or {}
if rca:
    section("Root cause analysis", rca.get("method"))
    ps = rca.get("problem_statement", {})
    st.markdown(f"**Problem.** {ps.get('statement', '')}  \n<small style='color:#8995A1'>{escape(ps.get('citation', ''))}</small>",
                unsafe_allow_html=True)
    if rca.get("timeline"):
        st.dataframe(pd.DataFrame(rca["timeline"]).rename(columns={"timestamp": "UTC", "event": "What happened", "reference": "Source"}),
                     hide_index=True, width="stretch")
    st.markdown("**Probable root cause**")
    for s in rca.get("probable_root_cause", []):
        st.markdown(f"- {s['statement']}  \n  <small style='color:#8995A1'>{escape(s['citation'])}</small>", unsafe_allow_html=True)
    if rca.get("contributing_factors"):
        st.markdown("**Contributing factors**")
        for s in rca["contributing_factors"]:
            st.markdown(f"- {s['factor']}  \n  <small style='color:#8995A1'>{escape(s['citation'])}</small>", unsafe_allow_html=True)
    if rca.get("verification_required"):
        st.markdown("**Verify before confirming**")
        for s in rca["verification_required"]:
            st.markdown(f"- {s}")

a, b = st.columns(2, gap="large")
with a:
    section("Maintenance actions")
    for m in rep.maintenance_directives:
        with st.container(border=True):
            st.markdown(f"**{m['action']}**")
            st.markdown(m["instruction"])
            st.caption(f"Source: {m['citation']}")
with b:
    section("Compliance checklist")
    for c in rep.compliance_checklist:
        with st.container(border=True):
            st.markdown(f"**{c['item']}**  \n{c['status']}")
            st.markdown(c["directive"])
            st.caption(f"Source: {c.get('citation', 'not available')}")

if rep.citations:
    section("Sources", "Every measurement, fault episode and manual passage the report relies on.")
    st.dataframe(pd.DataFrame([{
        "Type": c.source_type, "Document": f"{c.document_code} p.{c.page_number}" if c.document_code else "",
        "Reference": c.reference, "Supports": c.claim} for c in rep.citations]),
        hide_index=True, width="stretch", column_config={"Supports": st.column_config.TextColumn(width="large")})

md = render_report_markdown(rep)
fname = f"AutoInfra_{ev.get('component_id')}_{str(ev.get('timestamp'))[:16].replace(':', '-')}"
d1, d2, _ = st.columns([1, 1, 3])
with d1:
    st.download_button("Download Markdown", md, file_name=f"{fname}.md", mime="text/markdown")
with d2:
    st.download_button("Download JSON", json.dumps(report_to_dict(rep), indent=2), file_name=f"{fname}.json",
                       mime="application/json")

section("Technician sign-off", "Recorded in maintenance_records. Nothing is written until you sign.")
with st.form("technician_signoff_form"):
    f1, f2 = st.columns(2)
    with f1:
        tech_id = st.text_input("Technician ID", placeholder="e.g. TECH-0042")
    with f2:
        outcome = st.radio("Inspection outcome", ["Fault confirmed", "No fault found", "Not yet inspected"], horizontal=True)
    action_taken = st.text_area("Action taken or planned", placeholder="What you inspected and what you did")
    submitted = st.form_submit_button("Sign off report")
    if submitted:
        if not tech_id.strip() or len(action_taken.strip()) < 3:
            callout("Enter your technician ID and the action taken before signing off.", "advisory")
        elif is_demo or not hasattr(backend, "create_maintenance_record"):
            callout(f"Demo data mode: sign-off by {escape(tech_id)} kept in this session only.", "indeterminate")
        else:
            mtype = {"Fault confirmed": "CONFIRMED_FAULT", "No fault found": "FALSE_POSITIVE_CLEARED"}.get(outcome, "PENDING_INSPECTION")
            desc = (f"[{tech_id}] {action_taken} | Report: {ev.get('component_id')}@{ev.get('timestamp')} | "
                    f"Diagnosis {d.fault_code if d else 'n/a'} ({d.confidence:.2f}) | Risk {r.score if r else 'n/a'}")
            try:
                if api_url():
                    import requests

                    resp = requests.post(f"{api_url()}/signoff", json={
                        "machine_id": ev.get("machine_id"), "component_id": ev.get("component_id"), "technician_id": tech_id,
                        "action_taken": action_taken, "confirmed_fault": outcome == "Fault confirmed",
                        "event_timestamp": ev.get("timestamp"), "maintenance_type": mtype}, timeout=30)
                    resp.raise_for_status()
                    rec_id = resp.json()["maintenance_id"]
                else:
                    rec_id = backend.create_maintenance_record(
                        machine_id=str(ev.get("machine_id")), component_id=str(ev.get("component_id")),
                        maintenance_type=mtype, description=desc)
                callout(f"Signed off. Maintenance record <code>{rec_id}</code> saved.", "info")
            except Exception as exc:
                callout(f"Sign-off was not saved: {escape(str(exc))}", "critical")
