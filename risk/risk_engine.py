"""
AutoInfra: Deterministic, Explainable Risk Engine
==================================================

Produces a 0-100 risk score and a level (LOW / MEDIUM / HIGH / CRITICAL) for a bearing at
a point in time. Every point of the score is attributable to one of six factors.
**The score is computed here only.** LLM providers may *explain* a RiskAssessmentPayload but
never set or modify it.

Score = 100 * sum_i( weight_i * subscore_i ),  subscore_i in [0, 1],  sum(weights) = 1

| Factor        | Raw input                                       | Sub-score (0..1)                                     |
|---------------|-------------------------------------------------|------------------------------------------------------|
| error_ratio   | reconstruction_error / Q99 threshold (r)        | 0 if r <= 1; log10(r) / log10(ratio_cap), clipped    |
| persistence   | fraction of last N windows flagged anomalous    | the fraction itself                                  |
| trend         | OLS slope of log10(max(error, threshold)) over  | slope / slope_cap, clipped to [0, 1]                 |
|               | last N windows, in decades per hour             | (falling, flat or sub-threshold error -> 0)          |
| iso_zone      | indicative ISO 10816-3 zone (estimated)         | A 0, B 1/3, C 2/3, D 1, Indeterminate 0.5            |
| clipping      | DAQ +-5 V saturation flag of the snapshot       | 1 if clipped else 0                                  |
| history       | number of past fault episodes for the bearing   | min(1, episodes / episode_cap)                       |

Level bands: [0,25) LOW, [25,50) MEDIUM, [50,75) HIGH, [75,100] CRITICAL.
Escalation floors (documented, monotone): DAQ clipping or indicative Zone D -> at least HIGH.

All parameters live in DEFAULT_RISK_CONFIG; pass a modified copy to experiment.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
import math
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from integration.contracts.interfaces import RiskAssessmentPayload, RiskFactorContribution

DEFAULT_RISK_CONFIG: Dict[str, Any] = {
    "version": "risk-v1.0",
    "weights": {
        "error_ratio": 0.30,   # how far the current window is beyond the calibrated Q99 cutoff
        "persistence": 0.25,   # sustained vs. one-off alarms
        "trend": 0.15,         # is the error accelerating?
        "iso_zone": 0.15,      # physical severity (indicative, from acceleration)
        "clipping": 0.05,      # sensor integrity: real severity is higher than recorded
        "history": 0.10,       # repeated episodes on this bearing
    },
    "window_n": 12,            # last N 10-minute windows (= 2 hours) for persistence and trend
    "ratio_cap": 100.0,        # error 100x the threshold saturates the ratio factor
    "slope_cap": 0.25,         # +0.25 decades of error per hour saturates the trend factor
    "episode_cap": 3,          # 3+ prior episodes saturates the history factor
    "iso_scores": {"Zone A": 0.0, "Zone B": 1 / 3, "Zone C": 2 / 3, "Zone D": 1.0, "Indeterminate": 0.5},
    "levels": [(75.0, "CRITICAL"), (50.0, "HIGH"), (25.0, "MEDIUM"), (0.0, "LOW")],
    "escalation_floor": {"clipping": "HIGH", "Zone D": "HIGH"},
}

_LEVEL_ORDER = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]


@dataclass(frozen=True)
class RiskInputs:
    machine_id: str
    component_id: str
    timestamp: str
    reconstruction_error: float
    threshold: float
    recent_errors: Sequence[float] = field(default_factory=list)      # chronological, includes current
    recent_anomalous: Sequence[bool] = field(default_factory=list)    # chronological, includes current
    recent_hours: Sequence[float] = field(default_factory=list)       # elapsed hours of each recent window
    iso_zone: str = "Indeterminate"
    clipping_flag: bool = False
    past_episodes: int = 0
    data_quality: str = "OK"          # from the ISO estimate: OK | DAQ_CLIPPED | SIGNAL_LOSS | NO_TELEMETRY


def _clip01(x: float) -> float:
    if x != x:  # NaN
        return 0.0
    return float(min(1.0, max(0.0, x)))


def risk_level(score: float, config: Optional[Dict[str, Any]] = None) -> str:
    cfg = config or DEFAULT_RISK_CONFIG
    for lower, name in cfg["levels"]:
        if score >= lower:
            return name
    return "LOW"


def _log_slope_per_hour(errors: Sequence[float], hours: Sequence[float], floor: float = 1e-6) -> float:
    """OLS slope of log10(max(error, floor)) vs. hours. Flooring at the threshold means
    fluctuations *below* the alarm threshold produce no trend."""
    if len(errors) < 3:
        return 0.0
    y = np.log10(np.clip(np.asarray(errors, dtype=float), max(floor, 1e-12), None))
    x = np.asarray(hours, dtype=float) if len(hours) == len(errors) else np.arange(len(errors)) / 6.0
    if np.ptp(x) == 0:
        return 0.0
    slope, _ = np.polyfit(x, y, 1)
    return float(slope)


def compute_risk(inputs: RiskInputs, config: Optional[Dict[str, Any]] = None) -> RiskAssessmentPayload:
    """Pure function: RiskInputs -> RiskAssessmentPayload (deterministic)."""
    cfg = config or DEFAULT_RISK_CONFIG
    w = cfg["weights"]
    if not math.isclose(sum(w.values()), 1.0, abs_tol=1e-6):
        raise ValueError(f"Risk weights must sum to 1.0 (got {sum(w.values()):.4f})")

    ratio = inputs.reconstruction_error / max(inputs.threshold, 1e-9)
    s_ratio = 0.0 if ratio <= 1.0 else _clip01(math.log10(ratio) / math.log10(cfg["ratio_cap"]))

    recent = list(inputs.recent_anomalous)[-cfg["window_n"]:]
    persistence = (sum(bool(x) for x in recent) / len(recent)) if recent else float(ratio > 1.0)
    s_persist = _clip01(persistence)

    errs = list(inputs.recent_errors)[-cfg["window_n"]:]
    hrs = list(inputs.recent_hours)[-cfg["window_n"]:]
    slope = _log_slope_per_hour(errs, hrs, floor=inputs.threshold)
    s_trend = _clip01(slope / cfg["slope_cap"])

    s_iso = _clip01(cfg["iso_scores"].get(inputs.iso_zone, cfg["iso_scores"]["Indeterminate"]))
    s_clip = 1.0 if inputs.clipping_flag else 0.0
    s_hist = _clip01(inputs.past_episodes / cfg["episode_cap"])

    spec = [
        ("error_ratio", round(ratio, 4), s_ratio,
         f"Reconstruction error is {ratio:.2f}x the Q99 threshold ({inputs.reconstruction_error:.4g} vs {inputs.threshold:.4g})."),
        ("persistence", round(persistence, 4), s_persist,
         f"{sum(bool(x) for x in recent)}/{len(recent) or 1} of the last {cfg['window_n']} windows were flagged anomalous."),
        ("trend", round(slope, 4), s_trend,
         f"Error trend {slope:+.3f} decades/hour over the last {len(errs)} windows (saturates at +{cfg['slope_cap']})."),
        ("iso_zone", inputs.iso_zone, s_iso,
         f"Indicative ISO 10816-3 zone (estimated from acceleration): {inputs.iso_zone}."),
        ("clipping", bool(inputs.clipping_flag), s_clip,
         "DAQ +-5 V clipping: recorded amplitudes are truncated." if inputs.clipping_flag else "No DAQ clipping in this snapshot."),
        ("history", int(inputs.past_episodes), s_hist,
         f"{inputs.past_episodes} prior fault episode(s) on {inputs.component_id} (cap {cfg['episode_cap']})."),
    ]
    factors = [
        RiskFactorContribution(name=n, raw_value=raw, normalized=round(s, 4), weight=w[n],
                               contribution=round(100.0 * w[n] * s, 2), explanation=expl)
        for n, raw, s, expl in spec
    ]
    score = round(sum(f.contribution for f in factors), 2)
    level = risk_level(score, cfg)

    escalations: List[str] = []
    floors = cfg.get("escalation_floor", {})
    if inputs.clipping_flag and "clipping" in floors and _LEVEL_ORDER.index(level) < _LEVEL_ORDER.index(floors["clipping"]):
        level = floors["clipping"]
        escalations.append("DAQ clipping")
    if inputs.iso_zone == "Zone D" and "Zone D" in floors and _LEVEL_ORDER.index(level) < _LEVEL_ORDER.index(floors["Zone D"]):
        level = floors["Zone D"]
        escalations.append("indicative ISO Zone D")

    top = sorted(factors, key=lambda f: f.contribution, reverse=True)[:2]
    summary = (
        f"Risk {score:.1f}/100 ({level}) for {inputs.component_id} at {inputs.timestamp}. "
        f"Largest contributors: {top[0].name} ({top[0].contribution:.1f} pts), {top[1].name} ({top[1].contribution:.1f} pts)."
    )
    if escalations:
        summary += f" Level floor applied: {', '.join(escalations)} -> at least {level}."
    if inputs.data_quality == "SIGNAL_LOSS":
        summary += (" DATA QUALITY: near-zero signal (rig stopped or sensor dropout) - the error spike reflects "
                    "loss of signal, not measured vibration; verify the sensor/rig before acting on this score.")

    return RiskAssessmentPayload(
        machine_id=inputs.machine_id,
        component_id=inputs.component_id,
        timestamp=inputs.timestamp,
        score=score,
        level=level,
        factors=factors,
        weights=dict(w),
        config_version=cfg["version"],
        summary=summary,
        data_quality=inputs.data_quality,
    )


# ---------------------------------------------------------------------------
# Data-backed helpers
# ---------------------------------------------------------------------------

def _clip_series(df: pd.DataFrame) -> pd.Series:
    if "clipping_flag" in df.columns:
        return df["clipping_flag"].fillna(False).astype(bool)
    if {"max_value", "min_value"}.issubset(df.columns):
        return (df["max_value"] >= 4.99) | (df["min_value"] <= -4.99)
    return pd.Series(False, index=df.index)


def inputs_from_series(
    series: pd.DataFrame,
    component_id: str,
    idx: int,
    config: Optional[Dict[str, Any]] = None,
    episodes: Optional[list] = None,
) -> RiskInputs:
    """Build RiskInputs for row `idx` of a chronological prediction series."""
    from services.iso_estimator import estimate_for_snapshot

    cfg = config or DEFAULT_RISK_CONFIG
    n = cfg["window_n"]
    row = series.iloc[idx]
    win = series.iloc[max(0, idx - n + 1) : idx + 1]
    t_now = pd.Timestamp(row["timestamp"])
    hours = [(pd.Timestamp(t) - t_now).total_seconds() / 3600.0 for t in win["timestamp"]]
    clip = bool(_clip_series(series).iloc[idx])
    telemetry = {k: float(row[k]) for k in ("rms", "min_value", "max_value") if k in row.index and pd.notna(row[k]) and float(row[k]) != 0.0}
    iso = estimate_for_snapshot(component_id, t_now.isoformat(), telemetry=telemetry or None, clipping_flag=clip)
    past = 0
    if episodes is not None:
        # an episode counts as "past" once it has ended before the window under assessment begins
        win_start = pd.Timestamp(win["timestamp"].iloc[0])
        past = sum(1 for e in episodes if pd.Timestamp(e.end) < win_start)
    return RiskInputs(
        machine_id=str(row.get("machine_id", "IMS-RIG-01")),
        component_id=component_id,
        timestamp=t_now.isoformat(),
        reconstruction_error=float(row["reconstruction_error"]),
        threshold=float(row["selected_threshold"]),
        recent_errors=[float(x) for x in win["reconstruction_error"]],
        recent_anomalous=[s == "POTENTIAL_ANOMALY" for s in win["anomaly_status"]],
        recent_hours=hours,
        iso_zone=iso.zone,
        clipping_flag=clip,
        past_episodes=past,
        data_quality=iso.data_quality,
    )


def assess_bearing_risk(
    bearing_id: str,
    timestamp: Optional[str] = None,
    config: Optional[Dict[str, Any]] = None,
) -> RiskAssessmentPayload:
    """Risk for a bearing at `timestamp` (default: latest window). Data from PostgreSQL, else CSV."""
    from services.history_service import derive_fault_episodes, load_series

    series, _source = load_series(bearing_id)
    if series.empty:
        raise ValueError(f"No telemetry series for {bearing_id}")
    series = series.sort_values("timestamp").reset_index(drop=True)
    if timestamp is None:
        idx = len(series) - 1
    else:
        ts = pd.Timestamp(timestamp)
        ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
        matches = series.index[series["timestamp"] <= ts]
        if len(matches) == 0:
            raise ValueError(f"No window at or before {timestamp} for {bearing_id}")
        idx = int(matches[-1])
    episodes, _ = derive_fault_episodes(series, bearing_id)
    return compute_risk(inputs_from_series(series, bearing_id, idx, config, episodes), config)


def risk_trend(
    bearing_id: str,
    step: int = 1,
    config: Optional[Dict[str, Any]] = None,
    series: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    """Risk score for every `step`-th window of a bearing: columns timestamp, score, level, + factor points."""
    from services.history_service import derive_fault_episodes, load_series

    if series is None:
        series, _ = load_series(bearing_id)
    series = series.sort_values("timestamp").reset_index(drop=True)
    episodes, _ = derive_fault_episodes(series, bearing_id)
    rows = []
    for i in range(0, len(series), max(1, step)):
        r = compute_risk(inputs_from_series(series, bearing_id, i, config, episodes), config)
        rec = {"timestamp": pd.Timestamp(r.timestamp), "score": r.score, "level": r.level, "data_quality": r.data_quality}
        rec.update({f.name: f.contribution for f in r.factors})
        rows.append(rec)
    if (len(series) - 1) % max(1, step) != 0:
        r = compute_risk(inputs_from_series(series, bearing_id, len(series) - 1, config, episodes), config)
        rec = {"timestamp": pd.Timestamp(r.timestamp), "score": r.score, "level": r.level, "data_quality": r.data_quality}
        rec.update({f.name: f.contribution for f in r.factors})
        rows.append(rec)
    return pd.DataFrame(rows)
