"""
Dashboard Page 8: Risk assessment
Deterministic 0-100 risk score for a bearing at a chosen snapshot: gauge, points by factor,
and the score over the whole run.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from html import escape

import pandas as pd
import streamlit as st

from dashboard.utils.api_client import mode_label, risk_assessment
from dashboard.utils.charts import create_risk_factor_bar, create_risk_gauge, create_risk_trend
from dashboard.utils.data_provider import load_bearing_ids, require_backend
from dashboard.utils.fleet import cached_risk_trend
from dashboard.utils.ui import badge, callout, page_header, section

backend, _ = require_backend()
page_header(
    "Risk assessment",
    "A rule-based 0–100 score built from six documented factors. Every point is traceable; no language model sets it.",
    {"Engine": "risk-v1.0", "Source": mode_label()},
)

bearing_ids = load_bearing_ids(backend) or ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]
selected = st.segmented_control("Bearing", bearing_ids, default=bearing_ids[0], key="risk_bearing") or bearing_ids[0]

trend = cached_risk_trend(selected, step=1)
if trend.empty:
    callout("No telemetry for this bearing.", "advisory")
    st.stop()
valid = trend[trend["data_quality"] != "SIGNAL_LOSS"]
default_ts = (valid if not valid.empty else trend)["timestamp"].iloc[-1]
ts = st.select_slider("Snapshot (UTC)", options=list(trend["timestamp"]), value=default_ts,
                      format_func=lambda t: pd.Timestamp(t).strftime("%d %b %H:%M"))
risk = risk_assessment(selected, pd.Timestamp(ts).isoformat())

if risk.data_quality == "SIGNAL_LOSS":
    callout("<b>Signal loss on this snapshot.</b> The score is driven by a dead signal, not vibration. "
            "Check the sensor and rig state before acting on it.", "indeterminate")

g, f = st.columns([2, 3], gap="large")
with g:
    st.plotly_chart(create_risk_gauge(risk.score, risk.level), width="stretch")
    top = sorted(risk.factors, key=lambda x: x.contribution, reverse=True)
    drivers = [x for x in top if x.contribution > 0][:2]
    st.markdown(
        f"{badge(risk.level, risk.level.title() + ' risk')} &nbsp; "
        + (("Driven mostly by " + " and ".join(escape(d.name.replace('_', ' ')) for d in drivers) + ".") if drivers
           else "No factor is contributing."),
        unsafe_allow_html=True,
    )
    if "floor" in risk.summary:
        st.caption("A level floor applied: DAQ clipping or indicative zone D always rates at least high.")
with f:
    st.plotly_chart(create_risk_factor_bar(risk.factors), width="stretch")

section("How each factor was scored")
st.dataframe(
    pd.DataFrame([{"Factor": x.name.replace("_", " ").capitalize(), "Observed": str(x.raw_value),
                   "Sub-score": x.normalized, "Weight": x.weight, "Points": x.contribution, "Why": x.explanation}
                  for x in risk.factors]),
    hide_index=True, width="stretch",
    column_config={"Sub-score": st.column_config.ProgressColumn(format="%.2f", min_value=0, max_value=1),
                   "Weight": st.column_config.NumberColumn(format="%.2f"),
                   "Points": st.column_config.NumberColumn(format="%.1f"),
                   "Why": st.column_config.TextColumn(width="large")},
)

section("Score over the run", "The dotted line marks the selected snapshot. Crosses are signal-loss snapshots.")
st.plotly_chart(create_risk_trend(trend, selected, pd.Timestamp(ts)), width="stretch")
counts = trend["level"].value_counts()
st.caption("Snapshots per level: " + ", ".join(f"{lvl.title()} {int(counts.get(lvl, 0))}" for lvl in ["LOW", "MEDIUM", "HIGH", "CRITICAL"]))
