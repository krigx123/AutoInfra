"""
Dashboard Page 7: Incident Report Generation & Technician Sign-Off
Interactive multi-agent synthesis, OEM evidence grounding, and human-in-the-loop audit sign-off.
"""

import sys
from pathlib import Path

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import json
import streamlit as st
from integration.contracts.interfaces import AnomalyEventPayload
from dashboard.utils.data_provider import (
    load_anomaly_events,
    load_bearing_ids,
    require_backend,
)

st.title("📋 Incident Report Generation & Sign-Off")
st.markdown("Synthesize multi-agent diagnostic findings into a standardized incident report with technician sign-off.")

backend, is_demo = require_backend()

orchestrator = None
try:
    from services.agent_service import AgentOrchestrator
    orchestrator = AgentOrchestrator()
except Exception as e:
    st.warning(f"Agent Orchestrator not loaded: {e}")

# Anomaly Selector
col_s1, col_s2 = st.columns(2)
with col_s1:
    bearing_ids = load_bearing_ids(backend)
    if not bearing_ids:
        st.info("No components found in PostgreSQL. Run `python -m services.db_ingest` first.")
        st.stop()
    selected_brg = st.selectbox("Select Component:", bearing_ids, index=0)
with col_s2:
    events_df = load_anomaly_events(backend, bearing_id=selected_brg, status="POTENTIAL_ANOMALY")
    if events_df.empty:
        events_df = load_anomaly_events(backend, bearing_id=selected_brg)

if events_df.empty:
    st.warning("No events available for this component.")
else:
    ts_list = events_df["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S").tolist()
    selected_ts = st.selectbox("Select Flagged Anomaly Event:", ts_list, index=0)
    event_row = events_df[events_df["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S") == selected_ts].iloc[0]

    if st.button("🤖 Run Multi-Agent Diagnostic Pipeline", type="primary"):
        if orchestrator is None:
            st.error("Agent Orchestrator unavailable.")
        else:
            with st.spinner("Executing 4-Agent Pipeline (Interpretation ➔ Maintenance ➔ Compliance ➔ Report)..."):
                # Construct AnomalyEventPayload
                payload = AnomalyEventPayload(
                    machine_id=str(event_row["machine_id"]),
                    component_id=str(event_row["bearing_id"]),
                    sensor_id=str(event_row["sensor_id"]),
                    timestamp=str(event_row["timestamp"]),
                    reconstruction_error=float(event_row["reconstruction_error"]),
                    anomaly_threshold=float(event_row["selected_threshold"]),
                    anomaly_status=str(event_row["anomaly_status"]),
                    clipping_flag=bool(event_row.get("clipping_flag", False)),
                    model_version="ae_shared_v1.0",
                    feature_errors={
                        "rms": float(event_row.get("error_rms", 0.0)),
                        "kurtosis": float(event_row.get("error_kurtosis", 0.0)),
                        "peak_to_peak": float(event_row.get("error_peak_to_peak", 0.0)),
                    },
                )
                report = orchestrator.generate_incident_report(payload)
                st.session_state["current_report"] = report

    # Display Generated Report if available
    if "current_report" in st.session_state:
        rep = st.session_state["current_report"]
        st.divider()

        st.subheader("📄 Synthesized Industrial Incident Report")

        # Section 1: Executive Summary
        st.info(rep.incident_summary)

        # Section 2: Telemetry Evidence
        st.markdown("### 1. Telemetry Evidence Decomposition")
        col_t1, col_t2 = st.columns(2)
        with col_t1:
            st.markdown(f"- **Machine:** `{rep.telemetry_evidence['machine_id']}`")
            st.markdown(f"- **Component:** `{rep.telemetry_evidence['component_id']}`")
            st.markdown(f"- **Timestamp:** `{rep.telemetry_evidence['timestamp']}`")
            st.markdown(f"- **Reconstruction MSE:** `{rep.telemetry_evidence['reconstruction_error']}`")
        with col_t2:
            st.markdown(f"- **Q99 Threshold:** `{rep.telemetry_evidence['validation_threshold_q99']}`")
            st.markdown(f"- **Error Ratio:** `{rep.telemetry_evidence['error_ratio']}x`")
            st.markdown(f"- **Dominant Feature:** `{rep.telemetry_evidence['dominant_driver']}`")
            st.markdown(f"- **DAQ Voltage Clipping:** `{rep.telemetry_evidence['clipping_flag']}`")

        # Section 3: Diagnostic Hypotheses
        st.markdown("### 2. Diagnostic Hypotheses (Empirically Bounded)")
        for hyp in rep.diagnostic_hypotheses:
            st.markdown(f"- {hyp}")

        # Section 4: OEM Maintenance Directives
        st.markdown("### 3. OEM Maintenance Directives with Technical Citations")
        for directive in rep.maintenance_directives:
            st.markdown(f"**Action:** `{directive['action']}`")
            st.markdown(f"> {directive['instruction']}")
            st.caption(f"Citation: {directive['citation']}")

        # Section 5: Compliance Checklist
        st.markdown("### 4. Regulatory & Safety Compliance Checklist (ISO 10816-3)")
        for c in rep.compliance_checklist:
            st.markdown(f"- **{c['item']}:** `{c['status']}` — *{c['directive']}*")

        # Section 6: Missing Evidence
        st.markdown("### 5. Missing Evidence & Inspection Gaps")
        for m in rep.missing_evidence:
            st.warning(f"⚠️ {m}")

        st.divider()

        # Human-in-the-Loop Sign-off Form
        st.subheader("✍️ Human Technician Review & Sign-Off")
        with st.form("technician_signoff_form"):
            tech_id = st.text_input("Technician Employee ID:", value="TECH-7429")
            tech_name = st.text_input("Technician Full Name:", value="J. Miller (Reliability Specialist)")
            action_taken = st.text_area(
                "Maintenance Action Performed / Recommendation:",
                value="Physically inspected bearing pillow block. Verified early outer race micro-spalling. Added 45g NLGI 2 lithium-complex grease. Scheduled replacement within 48h.",
            )
            confirmed_fault = st.checkbox("Confirmed Mechanical Fault upon Physical Inspection", value=True)
            submitted = st.form_submit_button("✅ Sign Off & Commit to Maintenance Audit Trail")

            if submitted:
                outcome = "CONFIRMED_FAULT" if confirmed_fault else "FALSE_POSITIVE_CLEARED"
                if not is_demo and hasattr(backend, "create_maintenance_record"):
                    try:
                        rec_id = backend.create_maintenance_record(
                            machine_id=str(event_row["machine_id"]),
                            component_id=selected_brg,
                            maintenance_type=outcome,
                            description=f"[{tech_id} - {tech_name}] {action_taken}",
                        )
                        st.success(
                            f"Maintenance Record `{rec_id}` committed to PostgreSQL! Signed off by {tech_name} ({tech_id})."
                        )
                    except Exception as exc:
                        st.error(f"Failed to persist maintenance record to PostgreSQL: {exc}")
                else:
                    st.info(
                        f"DEMO MODE: Sign-off recorded in session only by {tech_name} ({tech_id}) "
                        f"as {outcome}."
                    )

        # Download Report
        report_markdown = f"""# AutoInfra Industrial Incident Report
{rep.incident_summary}

## Telemetry Evidence
{json.dumps(rep.telemetry_evidence, indent=2)}

## Diagnostic Hypotheses
""" + "\n".join([f"- {h}" for h in rep.diagnostic_hypotheses]) + f"""

## OEM Maintenance Directives
""" + "\n".join([f"- {d['action']}: {d['instruction']} ({d['citation']})" for d in rep.maintenance_directives]) + f"""

## Compliance Checklist
""" + "\n".join([f"- {c['item']}: {c['status']} ({c['directive']})" for c in rep.compliance_checklist])

        st.download_button(
            label="📥 Download Full Incident Report (Markdown)",
            data=report_markdown,
            file_name=f"AutoInfra_Report_{selected_brg}_{selected_ts.replace(':', '-')}.md",
            mime="text/markdown",
        )
