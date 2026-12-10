"""
Dashboard Page 2: Machine Monitoring
Interactive industrial asset tree hierarchy and telemetry acquisition specs.
"""

import sys
from pathlib import Path

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st
import pandas as pd
from dashboard.utils.data_provider import load_machine_hierarchy, require_backend

st.title("⚙️ Machine Architecture & Sensor Hierarchy")
st.markdown("Asset decomposition: Factory ➔ Machine ➔ Component Bearing ➔ High-Frequency Accelerometer.")

backend, _ = require_backend()
hierarchy = load_machine_hierarchy(backend)
if hierarchy is None or not hierarchy.get("components"):
    st.info("No machine or component records found in PostgreSQL. Run `python -m services.db_ingest` to initialize assets.")
    st.stop()
factory = hierarchy["factory"]
machine = hierarchy["machine"]
components = hierarchy["components"]
sensor_spec = hierarchy["sensor_spec"]

# Machine Header
col1, col2 = st.columns([2, 1])
with col1:
    st.subheader(f"Rig: {machine['id']} — {machine['name']}")
    st.markdown(f"**Facility:** {factory['name']} ({factory['location']})")
    st.markdown(f"**Operating Duty:** {machine['speed_rpm']} RPM continuous under {machine['radial_load_lbs']} lbf radial load.")
with col2:
    st.info(f"**Commission Date:** {machine['commission_date']}\n\n**Operational Status:** {machine['status']}")

st.divider()

# Interactive Asset Selector
st.subheader("Component & Channel Mapping")
comp_names = [f"{c['id']} — {c['name']}" for c in components]
selected_comp_name = st.selectbox("Select Component to Inspect:", comp_names)

selected_idx = comp_names.index(selected_comp_name)
selected_comp = components[selected_idx]

# Display component details
col_c1, col_c2 = st.columns(2)
with col_c1:
    st.markdown(f"### Component: `{selected_comp['id']}`")
    st.markdown(f"- **Description:** {selected_comp['name']}")
    st.markdown(f"- **Bearing Model:** `{selected_comp['type']}`")
    st.markdown(f"- **DAQ Channel:** Channel {selected_comp['channel']}")
    st.markdown(f"- **Physical Status:** `{selected_comp['status']}`")

with col_c2:
    st.markdown(f"### Sensor Assignment: `{selected_comp['sensor_id']}`")
    st.markdown(f"- **Transducer Type:** {sensor_spec['type']}")
    st.markdown(f"- **Sampling Frequency:** `{sensor_spec['sampling_rate_hz']} Hz` (20 kHz continuous)")
    st.markdown(f"- **Snapshot Buffer Size:** `{sensor_spec['samples_per_snapshot']}` samples per 10-min interval")
    st.markdown(f"- **Voltage Range:** `{sensor_spec['voltage_range']}` (Clipping bound at ±4.998 V)")
    st.markdown(f"- **Sensitivity:** `{sensor_spec['sensitivity_mv_per_g']} mV/g`")

st.divider()

# Full Channel Mapping Table
st.subheader("Asset Mapping Summary Table")
comp_df = pd.DataFrame(components)
st.dataframe(comp_df, use_container_width=True)
