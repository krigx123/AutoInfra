"""
Dashboard Page 1: Fleet overview
Annunciator panel of bearing states (deterministic risk on the last valid snapshot), fleet figures
and the latest alarms.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pandas as pd
import streamlit as st

from dashboard.utils.data_provider import load_bearing_ids, load_fleet_summary, load_recent_alerts, require_backend
from dashboard.utils.fleet import fleet_status
from dashboard.utils.ui import annunciator, callout, kpi_strip, page_header, section, state_for

backend, _ = require_backend()
summary = load_fleet_summary(backend)
if summary is None:
    st.stop()
if summary["total_telemetry_points"] == 0:
    page_header("Fleet overview", "Bearing health across the test rig.")
    callout("The database is connected but holds no telemetry yet. Run <code>python -m services.db_ingest</code> to load predictions.")
    st.stop()

bearing_ids = load_bearing_ids(backend) or ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]
status = fleet_status(bearing_ids)
last_ts = max(s["last_timestamp"] for s in status)

page_header(
    "Fleet overview",
    "Bearing health on test rig IMS-RIG-01. Each bearing is shown as it was on its last snapshot with a usable signal.",
    {"Rig": "IMS-RIG-01", "Last snapshot (UTC)": pd.Timestamp(last_ts).strftime("%d %b %Y %H:%M")},
)

tiles = []
for s in status:
    lvl = s["risk_level"]
    state = state_for(lvl)
    facts = [
        f"Risk {s['risk_score']:.0f}/100, ISO {s['iso_zone'].replace('Zone ', 'zone ')} ({s['velocity_mms']:.2f} mm/s est.)",
        f"{s['anomalies']} of {s['windows']} snapshots above threshold",
    ]
    if s["episode_start"]:
        facts.append(f"Fault episode since {pd.Timestamp(s['episode_start']).strftime('%d %b %H:%M')}")
    if s["signal_loss_tail"]:
        facts.append(f"Signal lost on the last {s['signal_loss_tail']} snapshots")
    tiles.append({"id": s["bearing_id"], "name": f"Channel {s['bearing_id'][-1]}, Rexnord ZA-2115",
                  "state": state, "state_text": f"{lvl.title()} risk", "facts": facts})

section("Bearing annunciator", "Lit tiles need attention. Amber is advisory, red is high or critical risk.")
annunciator(tiles)

section("Fleet figures")
crit = sum(1 for s in status if s["risk_level"] in ("HIGH", "CRITICAL"))
kpi_strip([
    {"label": "Bearings at high or critical risk", "value": f"{crit} of {len(status)}", "state": "critical" if crit else ""},
    {"label": "Snapshots above threshold", "value": f"{summary['flagged_anomalies']:,}",
     "note": f"of {summary['total_telemetry_points']:,} recorded"},
    {"label": "DAQ clipping events", "value": summary["clipping_events"], "note": "±5 V saturation, readings truncated",
     "state": "advisory" if summary["clipping_events"] else ""},
    {"label": "Fault episodes", "value": sum(s["episodes"] for s in status), "note": "runs of ≥3 flagged snapshots"},
])

if any(s["signal_loss_tail"] for s in status):
    callout("The final snapshots of the run read near zero on every channel (rig stopped or sensors dropped out). "
            "Their very large reconstruction errors are not vibration and are marked as signal loss elsewhere.", "indeterminate")

section("Latest alarms", "Most recent snapshots where reconstruction error exceeded the Q99 threshold.")
alerts = load_recent_alerts(backend, limit=12)
if alerts.empty:
    callout("No snapshots above threshold.")
else:
    view = alerts.assign(
        ratio=alerts["reconstruction_error"] / alerts["selected_threshold"],
        signal=["Lost" if r < 0.01 else "OK" for r in alerts["rms"]],
    )[["timestamp", "bearing_id", "reconstruction_error", "ratio", "rms", "kurtosis", "clipping_flag", "signal"]]
    st.dataframe(
        view, hide_index=True, width="stretch",
        column_config={
            "timestamp": st.column_config.DatetimeColumn("Snapshot (UTC)", format="DD MMM YYYY HH:mm"),
            "bearing_id": "Bearing",
            "reconstruction_error": st.column_config.NumberColumn("Error", format="%.3f"),
            "ratio": st.column_config.ProgressColumn("× threshold", format="%.0f×", min_value=0, max_value=float(view["ratio"].max())),
            "rms": st.column_config.NumberColumn("RMS (g)", format="%.4f"),
            "kurtosis": st.column_config.NumberColumn("Excess kurtosis", format="%.2f"),
            "clipping_flag": st.column_config.CheckboxColumn("Clipped"),
            "signal": "Signal",
        },
    )
