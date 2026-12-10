"""
Dashboard Page 1: System Overview
Executive fleet KPIs, health status table, and recent anomaly alert feed.
"""

import sys
from pathlib import Path

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st
from dashboard.utils.data_provider import (
    load_fleet_summary,
    load_recent_alerts,
    require_backend,
)

st.title("🏭 System Overview & Fleet Health")
st.markdown("Real-time condition monitoring overview for industrial rotary machinery.")

backend, _ = require_backend()
summary = load_fleet_summary(backend)
if summary is None:
    st.stop()

if summary["total_telemetry_points"] == 0:
    st.info("Database is connected but contains no anomaly telemetry records yet. Run `python -m services.db_ingest` to load predictions.")
    st.stop()

# KPI Metric Cards
c1, c2, c3, c4 = st.columns(4)
with c1:
    st.metric(label="Active Machine Rigs", value=summary["active_rigs"], delta="Nominal")
with c2:
    st.metric(label="Monitored Bearings", value=summary["monitored_bearings"], delta="4 Channels")
with c3:
    st.metric(
        label="Flagged Anomalies",
        value=summary["flagged_anomalies"],
        delta=f"{summary['clipping_events']} DAQ Clipped",
        delta_color="inverse",
    )
with c4:
    st.metric(label="Pending Sign-Offs", value=summary["pending_reviews"], delta="Action Required", delta_color="inverse")

st.divider()

# Fleet Bearing Status Table
st.subheader("Component Health Status")
bearing_df = summary["bearing_summary"]

def highlight_status(val):
    if "CRITICAL" in str(val):
        return "background-color: rgba(255, 23, 68, 0.25); color: #FF5252; font-weight: bold;"
    elif "WARNING" in str(val):
        return "background-color: rgba(255, 145, 0, 0.25); color: #FFB300; font-weight: bold;"
    return "background-color: rgba(0, 230, 118, 0.15); color: #00E676;"

styler = bearing_df.style
if hasattr(styler, "map"):
    styled_table = styler.map(highlight_status, subset=["status"])
else:
    styled_table = styler.applymap(highlight_status, subset=["status"])
st.dataframe(styled_table, use_container_width=True)

st.divider()

# Recent Anomaly Alert Feed
st.subheader("Recent Anomaly Alerts (Autoencoder MSE > Q99 Cutoff)")
recent_alerts = load_recent_alerts(backend, limit=10)

if not recent_alerts.empty:
    st.dataframe(
        recent_alerts.style.format({
            "reconstruction_error": "{:.4f}",
            "selected_threshold": "{:.4f}",
            "rms": "{:.4f}",
            "kurtosis": "{:.3f}",
            "peak_to_peak": "{:.3f}",
        }),
        use_container_width=True,
    )
else:
    st.success("No anomalies detected across fleet.")
