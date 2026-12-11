"""
Dashboard Page 4: Anomaly inspector
One snapshot at a time: which features the model failed to reconstruct, the physical readings,
and whether the acquisition was valid (clipping / signal loss).
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st

from dashboard.utils.charts import create_feature_error_bar
from dashboard.utils.data_provider import load_anomaly_events, load_bearing_ids, require_backend
from dashboard.utils.ui import badge, callout, facts_panel, kpi_strip, page_header, section

backend, _ = require_backend()
page_header("Anomaly inspector", "Open a single snapshot to see what drove the alarm and whether the reading can be trusted.")
bearing_ids = load_bearing_ids(backend)
if not bearing_ids:
    callout("No components found. Run <code>python -m services.db_ingest</code> to load predictions.")
    st.stop()

c1, c2, c3 = st.columns([1, 1, 2])
with c1:
    selected = st.selectbox("Bearing", bearing_ids, index=0)
with c2:
    status_filter = st.selectbox("Show", ["Above threshold", "Normal", "All"], index=0)
status_arg = {"Above threshold": "POTENTIAL_ANOMALY", "Normal": "NORMAL"}.get(status_filter)
events = load_anomaly_events(backend, bearing_id=selected, status=status_arg)
if events.empty:
    callout("No snapshots match this selection.")
    st.stop()
labels = [f"{t:%Y-%m-%d %H:%M}" + ("  (signal lost)" if r < 0.01 else "") for t, r in zip(events["timestamp"], events["rms"])]
default_idx = next((i for i, r in enumerate(events["rms"]) if r >= 0.01), 0)
with c3:
    chosen = st.selectbox("Snapshot (UTC, newest first)", labels, index=default_idx)
row = events.iloc[labels.index(chosen)]

ratio = row["reconstruction_error"] / max(row["selected_threshold"], 1e-6)
if bool(row.get("clipping_flag", False)):
    callout("<b>DAQ clipping on this snapshot.</b> The accelerometer hit the ±5 V limit, so peak and kurtosis values are "
            "truncated; the real vibration was larger than recorded.", "critical")
if float(row.get("rms", 0.0)) < 0.01:
    callout("<b>Signal loss.</b> RMS is below 0.01 g (rig stopped or sensor dropout). The model error reflects a dead "
            "signal, not bearing vibration.", "indeterminate")

kpi_strip([
    {"label": "Reconstruction error", "value": f"{row['reconstruction_error']:.4g}",
     "state": "critical" if ratio > 1 else ""},
    {"label": "Threshold (validation Q99)", "value": f"{row['selected_threshold']:.4f}"},
    {"label": "Error ÷ threshold", "value": f"{ratio:.1f}×", "state": "critical" if ratio > 1 else ""},
    {"label": "Model verdict", "value": "Alarm" if row["anomaly_status"] == "POTENTIAL_ANOMALY" else "Normal",
     "state": "critical" if row["anomaly_status"] == "POTENTIAL_ANOMALY" else ""},
])

left, right = st.columns(2, gap="large")
with left:
    section("What the model missed", "Squared reconstruction error per scaled input feature.")
    st.plotly_chart(create_feature_error_bar({
        "Kurtosis (impacts)": float(row.get("error_kurtosis", 0.0)),
        "RMS (energy)": float(row.get("error_rms", 0.0)),
        "Peak-to-peak (excursion)": float(row.get("error_peak_to_peak", 0.0)),
    }), width="stretch")
with right:
    section("Physical reading")
    facts_panel([
        ("RMS acceleration", f"{row.get('rms', 0.0):.4f} g"),
        ("Excess kurtosis", f"{row.get('kurtosis', 0.0):.3f} (Pearson {row.get('kurtosis', 0.0) + 3:.3f})"),
        ("Peak-to-peak", f"{row.get('peak_to_peak', 0.0):.3f} g"),
        ("Voltage range", f"{row.get('min_value', 0.0):.3f} V to {row.get('max_value', 0.0):.3f} V"),
        ("Data split", str(row.get("split", "n/a")).title()),
        ("Status", badge(str(row["anomaly_status"]))),
    ])
