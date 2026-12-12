"""Cached fleet-level status used by the overview and risk pages."""

from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd
import streamlit as st


@st.cache_data(ttl=300, show_spinner=False)
def bearing_status(bearing_id: str) -> Dict[str, Any]:
    """Latest risk on the last window with a valid signal + signal-loss note for the run's tail."""
    from risk.risk_engine import assess_bearing_risk
    from services.history_service import derive_fault_episodes, load_series
    from services.iso_estimator import SIGNAL_LOSS_RMS_G, estimate_for_snapshot

    series, source = load_series(bearing_id)
    series = series.sort_values("timestamp").reset_index(drop=True)
    valid = series[series["rms"] >= SIGNAL_LOSS_RMS_G] if "rms" in series.columns else series
    last_valid = valid.iloc[-1] if not valid.empty else series.iloc[-1]
    ts = pd.Timestamp(last_valid["timestamp"]).isoformat()
    risk = assess_bearing_risk(bearing_id, ts)
    iso = estimate_for_snapshot(bearing_id, ts)
    episodes, _ = derive_fault_episodes(series, bearing_id)
    tail_loss = int((series["rms"] < SIGNAL_LOSS_RMS_G).tail(6).sum()) if "rms" in series.columns else 0
    return {
        "bearing_id": bearing_id,
        "source": source,
        "assessed_at": ts,
        "risk_score": risk.score,
        "risk_level": risk.level,
        "iso_zone": iso.zone,
        "velocity_mms": iso.velocity_rms_mms,
        "anomalies": int((series["anomaly_status"] == "POTENTIAL_ANOMALY").sum()),
        "windows": int(len(series)),
        "episodes": len(episodes),
        "episode_start": episodes[-1].start if episodes else None,
        "clipping_events": int(series["clipping_flag"].astype(bool).sum()) if "clipping_flag" in series.columns else 0,
        "signal_loss_tail": tail_loss,
        "last_timestamp": pd.Timestamp(series["timestamp"].iloc[-1]).isoformat(),
    }


def fleet_status(bearing_ids: List[str]) -> List[Dict[str, Any]]:
    return [bearing_status(b) for b in bearing_ids]


@st.cache_data(ttl=300, show_spinner=False)
def cached_risk_trend(bearing_id: str, step: int = 1) -> pd.DataFrame:
    from risk.risk_engine import risk_trend

    return risk_trend(bearing_id, step=step)
