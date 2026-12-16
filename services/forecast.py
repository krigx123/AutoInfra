"""
Time-to-Zone-C forecast: how long until this bearing's vibration reaches ISO 10816-3 Zone C, if the current trend
holds?

Zone C ("unsatisfactory, plan a repair") is the action point a maintenance planner works to. Here it is the
indicative zone estimated from acceleration (services/iso_estimator.py), so the target is an RMS acceleration:
the Zone C boundary velocity converted back to g at the same reference frequency.

Method (deterministic, no training):
  * take the valid readings (RMS >= 0.01 g) from the last WINDOW_HOURS up to the forecast time;
  * fit log(RMS) against time with the Theil-Sen estimator (median of pairwise slopes), which ignores the
    single-snapshot spikes these signals have;
  * if the slope is positive, extrapolate from the window's robust level (median of log RMS at the median
    time) to the Zone C target; the 25th and 75th percentile pairwise slopes give a range.
No forecast is made when the trend is flat or falling, when there are too few readings, or when the bearing is
not in an anomaly episode: a forecast from healthy noise means nothing.

Backtested on BRG-01 in evaluation/eval_forecast.py; the result there, not this docstring, says how well it works.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

CONFIG = {
    "window_hours": 24.0,
    "min_points": 24,
    "min_flag_share": 0.5,        # share of flagged readings in the window needed before forecasting
    "max_horizon_hours": 24 * 14,
    "signal_loss_rms_g": 0.01,
}


def zone_c_rms_g() -> float:
    from services.iso_estimator import G_TO_MS2, ISO_BOUNDARIES_MMS, reference_frequency

    f, _ = reference_frequency("bpfo")
    v_bc = ISO_BOUNDARIES_MMS[2][1]  # Zone B/C boundary, mm/s
    return v_bc / 1000.0 * 2.0 * math.pi * f / G_TO_MS2


def _theil_sen(t: np.ndarray, y: np.ndarray):
    i, j = np.triu_indices(len(t), k=1)
    dt = t[j] - t[i]
    keep = dt > 0
    slopes = (y[j] - y[i])[keep] / dt[keep]
    return float(np.median(slopes)), float(np.percentile(slopes, 25)), float(np.percentile(slopes, 75))


def forecast_at(series: pd.DataFrame, timestamp, target_rms_g: Optional[float] = None) -> Dict[str, Any]:
    """Forecast from the readings up to `timestamp`. `series` needs timestamp, rms and anomaly_status."""
    target = target_rms_g or zone_c_rms_g()
    ts = pd.Timestamp(timestamp)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    times = pd.to_datetime(series["timestamp"], utc=True)
    win = series[(times > ts - pd.Timedelta(hours=CONFIG["window_hours"])) & (times <= ts)]
    win = win[win["rms"] >= CONFIG["signal_loss_rms_g"]]
    out: Dict[str, Any] = {"timestamp": ts.isoformat(), "target_rms_g": round(target, 4), "status": "no_forecast",
                           "hours_to_zone_c": None, "range_hours": None, "eta": None, "reason": ""}
    if len(win) < CONFIG["min_points"]:
        out["reason"] = f"Only {len(win)} valid readings in the last {CONFIG['window_hours']:.0f} h."
        return out
    current = float(win["rms"].iloc[-1])
    if current >= target:
        out.update(status="reached", hours_to_zone_c=0.0, reason="Already at or above the Zone C level.")
        return out
    share = float((win["anomaly_status"] == "POTENTIAL_ANOMALY").mean())
    if share < CONFIG["min_flag_share"]:
        out["reason"] = f"Not in an anomaly episode ({share:.0%} of recent readings flagged), so the trend is noise."
        return out
    t = ((pd.to_datetime(win["timestamp"], utc=True) - ts).dt.total_seconds() / 3600).to_numpy()
    y = np.log(win["rms"].to_numpy())
    slope, lo, hi = _theil_sen(t, y)
    if slope <= 0:
        out["reason"] = "The vibration level is flat or falling over the window."
        return out
    level = float(np.median(y) - slope * np.median(t))  # robust level at the forecast time
    gap = math.log(target) - level

    def hours(s: float) -> Optional[float]:
        return None if s <= 0 else gap / s

    h = hours(slope)
    if h is None or h > CONFIG["max_horizon_hours"]:
        out["reason"] = f"At this rate Zone C is more than {CONFIG['max_horizon_hours'] / 24:.0f} days away."
        return out
    h = max(h, 0.0)
    fast, slow = hours(hi), hours(lo)
    out.update(
        status="forecast",
        hours_to_zone_c=round(h, 1),
        range_hours=[round(max(fast, 0.0), 1) if fast is not None else None, round(slow, 1) if slow is not None else None],
        eta=(ts + pd.Timedelta(hours=h)).isoformat(),
        growth_per_day=round(math.exp(slope * 24) - 1, 3),
        reason=f"RMS is growing about {math.exp(slope * 24) - 1:.0%} a day over the last {CONFIG['window_hours']:.0f} h.",
    )
    return out


def forecast_for(bearing_id: str, timestamp=None) -> Dict[str, Any]:
    from services.history_service import load_series

    series, source = load_series(bearing_id)
    series = series.sort_values("timestamp")
    valid = series[series["rms"] >= CONFIG["signal_loss_rms_g"]]
    ts = timestamp or (valid["timestamp"].iloc[-1] if len(valid) else series["timestamp"].iloc[-1])
    return {"bearing_id": bearing_id, "source": source, **forecast_at(series, ts)}
