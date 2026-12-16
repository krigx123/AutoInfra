"""
Fleet context: is this bearing the source of the fault, or is it picking up a neighbour's vibration?

The four IMS bearings share one shaft. When one bearing degrades badly, its vibration travels through the shaft
and housing, and the other accelerometers rise too. Read bearing by bearing, every sensor then looks faulty.
In the recorded run, BRG-01 went into sustained alarm on 16 Feb 22:32; BRG-04 and BRG-02 followed about
45 hours later, when BRG-01's error was already over 50 times the threshold. Only BRG-01 failed.

Rule (deterministic, causal: it only uses readings up to the time being judged):
  * A bearing is "in alarm" from the first run of ALARM_RUN flagged readings until CLEAR_RUN normal readings
    in a row. Its onset is where that run started.
  * A bearing B is a likely follower at time t if another bearing L was already in alarm at t, and L's onset
    came at least LEAD_HOURS before B's onset (or before t, when B is not yet in alarm).
  * The earliest such L is reported as the likely source.

What it changes: followers are capped at P2 in notifications (inspect this shift, not stop now) and their
diagnosis confidence is multiplied by FOLLOWER_CONFIDENCE, with the reason stated. Risk scores are not changed:
they still describe each sensor's own signal. Signal loss is never downgraded.

Limit: this was designed on the one run where we know the answer, so it can hide a genuine second fault that
starts later than the first. The cap is P2, not lower, so a follower still gets inspected within the shift.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Dict, Optional

import pandas as pd

BEARINGS = ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]
CONFIG = {
    "alarm_run": 6,              # flagged readings in a row to enter alarm (1 hour at 10-minute snapshots)
    "clear_run": 36,             # normal readings in a row to leave alarm (6 hours)
    "lead_hours": 12.0,          # the source must have been in alarm this much earlier
    "follower_cap": "P2",
    "follower_confidence": 0.6,
}


def alarm_onsets(series: pd.DataFrame) -> pd.Series:
    """Per reading, the onset time of the alarm the bearing is in (NaT when not in alarm). Causal."""
    flags = (series["anomaly_status"] == "POTENTIAL_ANOMALY").tolist()
    times = pd.to_datetime(series["timestamp"], utc=True).tolist()
    onset_at = []
    run = normal = 0
    onset: Optional[pd.Timestamp] = None
    for i, f in enumerate(flags):
        if f:
            run, normal = run + 1, 0
            if onset is None and run >= CONFIG["alarm_run"]:
                onset = times[i - run + 1]
        else:
            run, normal = 0, normal + 1
            if onset is not None and normal >= CONFIG["clear_run"]:
                onset = None
        onset_at.append(onset)
    return pd.Series(onset_at, index=pd.DatetimeIndex(times), dtype="datetime64[ns, UTC]")


@lru_cache(maxsize=1)
def _fleet_onsets() -> pd.DataFrame:
    from services.history_service import load_series

    cols = {}
    for b in BEARINGS:
        s, _ = load_series(b)
        cols[b] = alarm_onsets(s.sort_values("timestamp"))
    return pd.DataFrame(cols).sort_index()


def invalidate() -> None:
    _fleet_onsets.cache_clear()


def leader_for(bearing_id: str, timestamp, onsets: Optional[pd.DataFrame] = None) -> Optional[Dict]:
    """The likely source if `bearing_id` is following another bearing at `timestamp`, else None."""
    table = _fleet_onsets() if onsets is None else onsets
    ts = pd.Timestamp(timestamp)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    upto = table.loc[:ts]
    if upto.empty or bearing_id not in upto.columns:
        return None
    row = upto.iloc[-1]
    own = row[bearing_id]
    own_onset = own if pd.notna(own) else ts
    lead = pd.Timedelta(hours=CONFIG["lead_hours"])
    candidates = [(row[b], b) for b in table.columns if b != bearing_id and pd.notna(row[b]) and row[b] <= own_onset - lead]
    if not candidates:
        return None
    onset, leader = min(candidates)
    hours = (own_onset - onset).total_seconds() / 3600
    return {
        "leader": leader,
        "leader_onset": onset.isoformat(),
        "own_onset": own.isoformat() if pd.notna(own) else None,
        "lead_hours": round(hours, 1),
        "reason": (
            f"{leader} has been in sustained alarm since {onset:%d %b %H:%M}, {hours:.0f} h before this bearing"
            f"{' started' if pd.notna(own) else ''}. The rise here is likely vibration carried from {leader} through"
            f" the shaft: inspect {leader} first."
        ),
    }
