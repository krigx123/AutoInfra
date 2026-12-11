"""
Dashboard Page 6: Compliance Assistance
Indicative ISO 10816-3 severity zone ESTIMATED from real accelerometer RMS
(v = a / 2*pi*f), plus a manual mode for operator-measured velocity.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pandas as pd
import streamlit as st

from dashboard.utils.charts import create_iso_velocity_timeline, create_iso_zone_indicator
from dashboard.utils.data_provider import load_bearing_ids, require_backend

st.title("⚖️ ISO 10816-3 Compliance & Safety Audit")
st.markdown(
    "**Indicative ISO zone (estimated from acceleration).** The IMS rig records acceleration only; "
    "velocity is estimated as `v_rms = a_rms / (2πf)` at a stated reference frequency. "
    "This supports triage — it is not a certified ISO 10816-3 measurement."
)

backend, _ = require_backend()
bearing_ids = load_bearing_ids(backend) or ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]

try:
    from services.agent_service import AgentOrchestrator
    from services.feature_store import get_bearing_features
    from services.iso_estimator import (
        SIGNAL_LOSS_RMS_G,
        accel_g_to_velocity_mms,
        bearing_defect_frequencies,
        reference_frequency,
    )
    agent_service = AgentOrchestrator()
except Exception as e:  # pragma: no cover - surfaced in UI
    st.error(f"Compliance services unavailable: {e}")
    st.stop()

col1, col2, col3 = st.columns(3)
with col1:
    selected_brg = st.selectbox("Component", bearing_ids, index=0)
with col2:
    machine_group = st.selectbox(
        "Machine classification",
        [2, 1],
        format_func=lambda g: f"Group {g} ({'15–300 kW' if g == 2 else '> 300 kW'}, rigid)",
    )
with col3:
    basis = st.selectbox(
        "Reference frequency",
        ["bpfo", "shaft"],
        format_func=lambda b: "BPFO ≈ 236.4 Hz (outer-race defect, default)" if b == "bpfo" else "Shaft 1× = 33.3 Hz (conservative bound)",
    )

mode = st.radio(
    "Input", ["Estimate from IMS acceleration data", "Manual velocity entry (measured mm/s)"], horizontal=True
)

series = get_bearing_features(selected_brg)
if mode.startswith("Estimate"):
    if series.empty:
        st.warning("No feature data found for this bearing in data/processed.")
        st.stop()
    valid = series[series["rms"] >= SIGNAL_LOSS_RMS_G]
    options = list(series["timestamp"])
    default_ts = (valid if not valid.empty else series)["timestamp"].iloc[-1]
    ts = st.select_slider(
        "Snapshot (UTC)", options=options, value=default_ts,
        format_func=lambda t: pd.Timestamp(t).strftime("%Y-%m-%d %H:%M"),
    )
    res = agent_service.run_iso_assessment(
        component_id=selected_brg, timestamp=pd.Timestamp(ts).isoformat(),
        machine_group=machine_group, basis=basis,
    )
    est = res["estimate"]
    velocity = est.velocity_rms_mms
else:
    velocity = st.number_input("Measured RMS velocity (mm/s, 10–1000 Hz)", 0.1, 25.0, 3.2, 0.1)
    res = agent_service.run_compliance_check(selected_brg, rms_velocity=velocity, machine_group=machine_group)
    est = None

st.divider()
c_gauge, c_status = st.columns([1, 1])
with c_gauge:
    gauge_val = velocity if velocity == velocity else 0.0  # NaN-safe
    st.plotly_chart(create_iso_zone_indicator(gauge_val, res["zone"], res["rating"], res["color"]), use_container_width=True)
with c_status:
    st.markdown(f"### {res['zone']} — {res['rating']}")
    if est is not None:
        st.caption(est.label)
        st.markdown(
            f"- **Acceleration RMS:** `{est.accel_rms_g:.4f} g` = `{est.accel_rms_ms2:.3f} m/s²`\n"
            f"- **Reference frequency:** `{est.reference_frequency_hz:.1f} Hz` ({est.reference_basis})\n"
            f"- **Estimated velocity RMS:** `{est.velocity_rms_mms:.2f} mm/s`\n"
            f"- **Conservative bound (shaft 1×):** `{est.velocity_upper_bound_mms:.2f} mm/s`\n"
            f"- **Data quality:** `{est.data_quality}`"
        )
    st.markdown(f"- **Permissible continuous run:** `{'YES' if res['allow_operation'] else 'NO - ACTION REQUIRED'}`")
    if res.get("remedy_window_days", 0) > 0:
        st.markdown(f"- **Corrective action deadline:** within `{res['remedy_window_days']}` days")
    elif res["zone"] == "Zone D":
        st.error("🚨 **IMMEDIATE LOCKOUT/TAGOUT (LOTO) REQUIRED** — indicative Zone D.")

if est is not None:
    with st.expander("Method & assumptions"):
        for n in est.notes:
            st.markdown(f"- {n}")
        freqs = bearing_defect_frequencies()
        st.markdown(
            "Kinematic frequencies at 2000 RPM (Rexnord ZA-2115 geometry): "
            + ", ".join(f"**{k}** {v:.1f} Hz" for k, v in freqs.items())
        )
    f_ref, _ = reference_frequency(basis)
    tl = series.assign(velocity_mms=accel_g_to_velocity_mms(1.0, f_ref) * series["rms"])
    tl.loc[tl["rms"] < SIGNAL_LOSS_RMS_G, "velocity_mms"] = float("nan")
    st.plotly_chart(create_iso_velocity_timeline(tl, selected_brg, machine_group), use_container_width=True)

st.divider()
st.subheader("ISO Regulatory Excerpts & Standards Guidance")
if res.get("citations"):
    for cit in res["citations"]:
        with st.expander(f"{cit['title']} [{cit['code']}] - Page {cit['page']}"):
            st.markdown(f"**Section:** {cit['section']}")
            st.markdown(cit["text"])
else:
    st.info("No ISO manual excerpts returned for current query.")
