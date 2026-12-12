"""
Dashboard Page 3: Telemetry trends
Reconstruction error against the Q99 threshold, plus the physical vibration features.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st

from dashboard.utils.charts import create_reconstruction_error_chart, create_vibration_timeline_chart
from dashboard.utils.data_provider import load_bearing_ids, load_telemetry_series, require_backend
from dashboard.utils.ui import callout, kpi_strip, page_header, section

backend, _ = require_backend()
bearing_ids = load_bearing_ids(backend)
page_header("Telemetry trends", "How each bearing's signal and model error evolved over the 7-day run.")
if not bearing_ids:
    callout("No components found. Run <code>python -m services.db_ingest</code> to load telemetry.")
    st.stop()

selected = st.segmented_control("Bearing", bearing_ids, default=bearing_ids[0], key="trend_bearing") or bearing_ids[0]
df = load_telemetry_series(backend, selected)
if df.empty:
    callout(f"No telemetry stored for {selected}.", "advisory")
    st.stop()

threshold = float(df["selected_threshold"].iloc[-1])
valid = df[df["rms"] >= 0.01]
last = (valid if not valid.empty else df).iloc[-1]
flagged = int((df["anomaly_status"] == "POTENTIAL_ANOMALY").sum())
base = df[df["split"] == "train"]["rms"].mean() if (df["split"] == "train").any() else df["rms"].iloc[:50].mean()

kpi_strip([
    {"label": "Error on last valid snapshot", "value": f"{last['reconstruction_error']:.3g}",
     "note": f"{last['reconstruction_error'] / threshold:.0f}× the threshold {threshold:.3f}",
     "state": "critical" if last["reconstruction_error"] > threshold else ""},
    {"label": "RMS acceleration", "value": f"{last['rms']:.3f} g", "note": f"{last['rms'] / base:.1f}× its healthy baseline"},
    {"label": "Excess kurtosis", "value": f"{last['kurtosis']:.2f}", "note": "0 for a Gaussian signal"},
    {"label": "Snapshots above threshold", "value": f"{flagged}", "note": f"of {len(df)}"},
])
if len(valid) < len(df):
    callout(f"The last {len(df) - len(valid)} snapshot(s) have near-zero signal and are excluded from the figures above.", "indeterminate")

section("Model error", "Log scale. Red points exceed the threshold calibrated on the validation split.")
st.plotly_chart(create_reconstruction_error_chart(df, selected, threshold), width="stretch")
section("Vibration features")
st.plotly_chart(create_vibration_timeline_chart(df, selected), width="stretch")
