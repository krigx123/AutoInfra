"""
Dashboard Page 3: Predictive Maintenance
Chronological vibration telemetry timelines and deep autoencoder reconstruction error trajectories.
"""

import sys
from pathlib import Path

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st
from dashboard.utils.data_provider import (
    load_bearing_ids,
    load_telemetry_series,
    require_backend,
)
from dashboard.utils.charts import (
    create_vibration_timeline_chart,
    create_reconstruction_error_chart,
)

st.title("📈 Predictive Maintenance & Telemetry Trends")
st.markdown("Chronological vibration trends and unsupervised autoencoder anomaly boundaries.")

backend, _ = require_backend()
bearing_ids = load_bearing_ids(backend)
if not bearing_ids:
    st.info("No components found in PostgreSQL. Run `python -m services.db_ingest` to ingest asset telemetry.")
    st.stop()
selected_brg = st.selectbox("Select Bearing Channel:", bearing_ids, index=0)

# Load series data
df = load_telemetry_series(backend, selected_brg)

if df.empty:
    st.warning(f"No telemetry data available for {selected_brg}.")
else:
    # Top stats
    last_row = df.iloc[-1]
    threshold = float(last_row["selected_threshold"])
    curr_mse = float(last_row["reconstruction_error"])
    curr_kurt = float(last_row["kurtosis"])
    curr_rms = float(last_row["rms"])

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("Latest Reconstruction MSE", f"{curr_mse:.4f}", delta=f"Q99: {threshold:.4f}", delta_color="inverse")
    with c2:
        st.metric("Current Kurtosis", f"{curr_kurt:.3f}", delta="Baseline: ~3.0", delta_color="inverse")
    with c3:
        st.metric("Current RMS (g)", f"{curr_rms:.4f}")
    with c4:
        status_label = str(last_row["anomaly_status"])
        st.metric("Current Health Status", status_label)

    st.divider()

    # Plot 1: Reconstruction Error Timeline
    st.subheader("Autoencoder Reconstruction Error vs. Validation Q99 Cutoff")
    fig_mse = create_reconstruction_error_chart(df, bearing_id=selected_brg, threshold=threshold)
    st.plotly_chart(fig_mse, use_container_width=True)

    # Plot 2: Physical Vibration Features Timeline
    st.subheader("Physical Vibration Metrics (RMS, Kurtosis, Peak-to-Peak)")
    fig_vib = create_vibration_timeline_chart(df, bearing_id=selected_brg)
    st.plotly_chart(fig_vib, use_container_width=True)
