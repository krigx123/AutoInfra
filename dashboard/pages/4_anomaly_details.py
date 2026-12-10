"""
Dashboard Page 4: Anomaly Details & Diagnostics
Deep-dive inspection into specific flagged events, error attribution decomposition, and DAQ clipping verification.
"""

import sys
from pathlib import Path

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st
from dashboard.utils.data_provider import (
    load_anomaly_events,
    load_bearing_ids,
    require_backend,
)
from dashboard.utils.charts import create_feature_error_bar

st.title("🔍 Anomaly Diagnostics & Error Attribution")
st.markdown("Deconstruct anomalous events into feature contributions and inspect acquisition integrity.")

backend, _ = require_backend()
bearing_ids = load_bearing_ids(backend)
if not bearing_ids:
    st.info("No components found in PostgreSQL. Run `python -m services.db_ingest` to ingest predictions.")
    st.stop()
col_s1, col_s2 = st.columns(2)
with col_s1:
    selected_brg = st.selectbox("Filter Bearing:", bearing_ids, index=0)
with col_s2:
    status_filter = st.selectbox("Status Filter:", ["POTENTIAL_ANOMALY", "NORMAL", "ALL"], index=0)

status_arg = None if status_filter == "ALL" else status_filter
events_df = load_anomaly_events(backend, bearing_id=selected_brg, status=status_arg)

if events_df.empty:
    st.info("No matching events found for current selection.")
else:
    timestamps = events_df["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S").tolist()
    selected_ts_str = st.selectbox("Select Anomaly Timestamp to Inspect:", timestamps, index=0)

    # Get row
    selected_row = events_df[events_df["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S") == selected_ts_str].iloc[0]

    # DAQ Saturation / Clipping Warning Badge
    if bool(selected_row.get("clipping_flag", False)):
        st.error(
            "⚠️ **CRITICAL DAQ VOLTAGE SATURATION ALERT**: Accelerometer voltage clipped at ±5.0 V limit! "
            "Telemetry values reflect hardware sensor saturation on this timestamp. True kurtosis and peak vibrations are truncated.",
            icon="🚨",
        )

    # Top metrics
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("Reconstruction MSE", f"{selected_row['reconstruction_error']:.6f}")
    with c2:
        st.metric("Calibrated Threshold τ", f"{selected_row['selected_threshold']:.6f}")
    with c3:
        err_ratio = selected_row["reconstruction_error"] / max(selected_row["selected_threshold"], 1e-6)
        st.metric("Error / Threshold Ratio", f"{err_ratio:.2f}x")
    with c4:
        st.metric("Anomaly Classification", str(selected_row["anomaly_status"]))

    st.divider()

    # Feature Error Decomposition
    col_l, col_r = st.columns([1, 1])

    with col_l:
        st.subheader("Feature Error Attribution")
        feature_errors = {
            "Kurtosis (Shock Impulses)": float(selected_row.get("error_kurtosis", 0.0)),
            "RMS (Energy/Unbalance)": float(selected_row.get("error_rms", 0.0)),
            "Peak-to-Peak (Excursion)": float(selected_row.get("error_peak_to_peak", 0.0)),
        }
        fig_bar = create_feature_error_bar(feature_errors)
        st.plotly_chart(fig_bar, use_container_width=True)

    with col_r:
        st.subheader("Physical Measurement Snapshot")
        st.markdown(f"- **Mean Signal Level:** `{selected_row.get('mean', 0.0):.6f} V`")
        st.markdown(f"- **Standard Deviation:** `{selected_row.get('std_dev', 0.0):.6f}`")
        st.markdown(f"- **RMS Vibration:** `{selected_row.get('rms', 0.0):.4f} g`")
        st.markdown(f"- **Kurtosis:** `{selected_row.get('kurtosis', 0.0):.3f}` (Gaussian nominal = 3.0)")
        st.markdown(f"- **Peak-to-Peak:** `{selected_row.get('peak_to_peak', 0.0):.3f} g`")
        st.markdown(f"- **Raw Voltage Range:** `[{selected_row.get('min_value', 0.0):.3f} V, {selected_row.get('max_value', 0.0):.3f} V]`")
        st.markdown(f"- **Dataset Chronological Split:** `{str(selected_row.get('split', 'N/A')).upper()}`")
