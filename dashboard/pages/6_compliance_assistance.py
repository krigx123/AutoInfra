"""
Dashboard Page 6: Compliance Assistance
ISO 10816-3 Vibration Severity Zone Evaluation and Regulatory Safety Audit.
"""

import sys
from pathlib import Path

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st
from dashboard.utils.data_provider import load_bearing_ids, require_backend
from dashboard.utils.charts import create_iso_zone_indicator

st.title("⚖️ ISO 10816-3 Compliance & Safety Audit")
st.markdown("Automated vibration severity assessment and regulatory compliance verification.")

backend, _ = require_backend()
bearing_ids = load_bearing_ids(backend)
if not bearing_ids:
    bearing_ids = ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]

agent_service = None
try:
    from services.agent_service import AgentOrchestrator
    agent_service = AgentOrchestrator()
except Exception as e:
    st.warning(f"Agent Orchestrator not loaded: {e}")

col1, col2 = st.columns(2)
with col1:
    selected_brg = st.selectbox("Select Component:", bearing_ids, index=0)
    machine_group = st.selectbox(
        "Machine Classification:",
        [2, 1],
        format_func=lambda g: f"Group {g} ({'Medium Machines 15-300 kW' if g == 2 else 'Large Machines > 300 kW'})",
    )

with col2:
    rms_velocity = st.number_input(
        "RMS Vibration Velocity (mm/s, 10-1000 Hz):",
        min_value=0.1,
        max_value=25.0,
        value=3.2,
        step=0.1,
    )

st.divider()

if agent_service:
    compliance_res = agent_service.run_compliance_check(
        component_id=selected_brg,
        rms_velocity=rms_velocity,
        machine_group=machine_group,
    )

    zone = compliance_res["zone"]
    rating = compliance_res["rating"]
    color = compliance_res["color"]

    # Top indicator gauge
    c_gauge, c_status = st.columns([1, 1])
    with c_gauge:
        fig_gauge = create_iso_zone_indicator(rms_velocity, zone, rating, color)
        st.plotly_chart(fig_gauge, use_container_width=True)

    with c_status:
        st.markdown(f"### Evaluation Result: `{zone}`")
        st.markdown(f"- **Vibration Rating:** `{rating}`")
        st.markdown(f"- **Permissible Continuous Run:** `{'YES' if compliance_res['allow_operation'] else 'NO - ACTION REQUIRED'}`")
        if compliance_res["remedy_window_days"] > 0:
            st.markdown(f"- **Corrective Action Deadline:** Within `{compliance_res['remedy_window_days']}` days")
        elif not compliance_res["allow_operation"]:
            st.error("🚨 **IMMEDIATE LOCKOUT/TAGOUT (LOTO) REQUIRED** — Vibration exceeds catastrophic risk boundary.")

    st.divider()

    # RAG Regulatory Citations
    st.subheader("ISO Regulatory Excerpts & Standards Guidance")
    citations = compliance_res.get("citations", [])
    if citations:
        for cit in citations:
            with st.expander(f"{cit['title']} [{cit['code']}] - Page {cit['page']}"):
                st.markdown(f"**Section:** {cit['section']}")
                st.markdown(cit["text"])
    else:
        st.info("No ISO manual excerpts returned for current query.")
