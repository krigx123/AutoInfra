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
from dashboard.utils.ui import badge, callout, facts_panel, page_header, section

backend, _ = require_backend()
page_header(
    "ISO 10816-3 check",
    "Indicative ISO zone, estimated from acceleration. The rig records acceleration only, so velocity is "
    "estimated as v = a / (2πf) at a stated frequency. Use it for triage, not as a certified measurement.",
)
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
    callout(f"Compliance services unavailable: {e}", "critical")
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
    "Input", ["Estimate from IMS acceleration data", "Enter a measured velocity (mm/s)"], horizontal=True
)

series = get_bearing_features(selected_brg)
if mode.startswith("Estimate"):
    if series.empty:
        callout("No feature data found for this bearing in data/processed.", "advisory")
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

from services.iso_estimator import ISO_BOUNDARIES_MMS

c_gauge, c_status = st.columns([1, 1], gap="large")
with c_gauge:
    gauge_val = velocity if velocity == velocity else 0.0  # NaN-safe
    st.plotly_chart(create_iso_zone_indicator(gauge_val, res["zone"], res["rating"], res["color"],
                                              ISO_BOUNDARIES_MMS.get(machine_group, ISO_BOUNDARIES_MMS[2])),
                    width="stretch")
with c_status:
    section("Result")
    rows = [("Zone", badge(res["zone"], f"{res['zone']}, {res['rating']}"))]
    if est is not None:
        rows += [
            ("Acceleration RMS", f"{est.accel_rms_g:.4f} g = {est.accel_rms_ms2:.3f} m/s²"),
            ("Reference frequency", f"{est.reference_frequency_hz:.1f} Hz, {est.reference_basis}"),
            ("Estimated velocity", f"{est.velocity_rms_mms:.2f} mm/s RMS"),
            ("Conservative bound", f"{est.velocity_upper_bound_mms:.2f} mm/s (all energy at shaft 1×)"),
            ("Data quality", badge(est.data_quality)),
        ]
    running = {"Zone A": "Permitted", "Zone B": "Permitted",
               "Zone C": "Limited period only; plan corrective action",
               "Zone D": "Not permitted; stop and inspect"}.get(res["zone"], "Cannot be judged from this signal")
    rows.append(("Continuous running", running))
    if res.get("remedy_window_days", 0) > 0:
        rows.append(("Corrective action", f"within {res['remedy_window_days']} days"))
    facts_panel(rows)
    if res["zone"] == "Zone D":
        callout("<b>Lock out and tag out before inspection.</b> Indicative zone D.", "critical")

if est is not None:
    with st.expander("Method and assumptions"):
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
    st.plotly_chart(create_iso_velocity_timeline(tl, selected_brg, machine_group), width="stretch")

section("Standard excerpts", "Passages retrieved from the ISO 10816-3 reference document.")
if res.get("citations"):
    for cit in res["citations"]:
        with st.expander(f"{cit['title']} [{cit['code']}] - Page {cit['page']}"):
            st.markdown(f"**Section:** {cit['section']}")
            st.markdown(cit["text"])
else:
    callout("No ISO passages were retrieved. Rebuild the index with <code>python -m rag.ingest_docs</code>.", "advisory")
