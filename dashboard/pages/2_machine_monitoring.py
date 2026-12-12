"""
Dashboard Page 2: Asset register
Factory -> rig -> bearing -> accelerometer hierarchy and acquisition specification.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pandas as pd
import streamlit as st

from dashboard.utils.data_provider import load_machine_hierarchy, require_backend
from dashboard.utils.ui import callout, facts_panel, page_header, section

backend, _ = require_backend()
hierarchy = load_machine_hierarchy(backend)
if hierarchy is None or not hierarchy.get("components"):
    page_header("Asset register", "Where each sensor sits on the rig.")
    callout("No machine or component records found. Run <code>python -m services.db_ingest</code> to register assets.")
    st.stop()

factory, machine = hierarchy["factory"], hierarchy["machine"]
components, spec = hierarchy["components"], hierarchy["sensor_spec"]

page_header(
    "Asset register",
    "Where each accelerometer sits on the rig and how its signal is acquired.",
    {"Facility": factory["name"].split(" (")[0], "Status": machine["status"].title()},
)

left, right = st.columns([3, 2], gap="large")
with left:
    section(f"{machine['id']}, {machine['name']}")
    facts_panel([
        ("Location", factory["location"]),
        ("Duty", f"{machine['speed_rpm']} RPM continuous, {machine['radial_load_lbs']:,} lbf radial load"),
        ("Bearings", f"{len(components)} × Rexnord ZA-2115 double-row spherical roller"),
        ("Commissioned", machine["commission_date"]),
    ])
with right:
    section("Acquisition")
    facts_panel([
        ("Transducer", spec["type"]),
        ("Sampling", f"{spec['sampling_rate_hz']:,} Hz, {spec['samples_per_snapshot']:,} samples per snapshot"),
        ("Snapshot interval", "10 minutes"),
        ("Range", f"{spec['voltage_range']} (clips at ±4.998 V)"),
    ])

section("Channel map", "One accelerometer per bearing housing.")
df = pd.DataFrame(components)[["id", "name", "type", "sensor_id", "channel", "status"]]
st.dataframe(
    df, hide_index=True, width="stretch",
    column_config={"id": "Bearing", "name": "Name", "type": "Model", "sensor_id": "Sensor",
                   "channel": st.column_config.NumberColumn("DAQ channel", format="%d"), "status": "Alarm summary"},
)
