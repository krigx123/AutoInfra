"""
Fleet context (follower detection) and the time-to-Zone-C forecast, on hand-made series and on the recorded run.
"""

import math

import numpy as np
import pandas as pd
import pytest

from services import fleet_context as fc
from services import forecast

T0 = pd.Timestamp("2004-02-12T00:00:00Z")


def _series(flags, rms=None):
    n = len(flags)
    return pd.DataFrame({
        "timestamp": [T0 + pd.Timedelta(minutes=10 * i) for i in range(n)],
        "anomaly_status": ["POTENTIAL_ANOMALY" if f else "NORMAL" for f in flags],
        "rms": rms if rms is not None else [0.08] * n,
    })


# --------------------------------------------------------------------------- alarm onsets

def test_alarm_needs_a_full_run_and_reports_where_it_started():
    run = fc.CONFIG["alarm_run"]
    s = _series([False] * 3 + [True] * (run - 1) + [False] + [True] * run)
    on = fc.alarm_onsets(s)
    assert on.iloc[: 3 + run].isna().all()  # a run one short never enters alarm
    start = 3 + run  # index of the first reading in the full run
    assert on.iloc[-1] == s.timestamp.iloc[start]
    assert on.iloc[-2] is pd.NaT or pd.isna(on.iloc[-2])  # causal: not in alarm until the run completes


def test_alarm_clears_after_enough_normal_readings():
    run, clear = fc.CONFIG["alarm_run"], fc.CONFIG["clear_run"]
    s = _series([True] * run + [False] * (clear - 1) + [False])
    on = fc.alarm_onsets(s)
    assert pd.notna(on.iloc[run + clear - 2]) and pd.isna(on.iloc[-1])


def _table(onsets_by_bearing, at):
    idx = pd.DatetimeIndex([at])
    return pd.DataFrame({b: pd.Series([v], index=idx, dtype="datetime64[ns, UTC]") for b, v in onsets_by_bearing.items()})


def test_leader_found_only_with_enough_lead():
    at = T0 + pd.Timedelta(days=6)
    early = at - pd.Timedelta(hours=40)
    table = _table({"BRG-01": early, "BRG-02": at - pd.Timedelta(hours=2), "BRG-03": pd.NaT, "BRG-04": pd.NaT}, at)
    lead = fc.leader_for("BRG-02", at, table)
    assert lead["leader"] == "BRG-01" and lead["lead_hours"] == pytest.approx(38.0)
    assert fc.leader_for("BRG-01", at, table) is None  # the source never follows itself or a later bearing
    close = _table({"BRG-01": at - pd.Timedelta(hours=5), "BRG-02": at - pd.Timedelta(hours=2), "BRG-03": pd.NaT, "BRG-04": pd.NaT}, at)
    assert fc.leader_for("BRG-02", at, close) is None  # 3 h apart is not "earlier" enough


def test_recorded_run_brg01_leads_and_controls_follow():
    fc.invalidate()
    at = "2004-02-19T03:02:39Z"
    assert fc.leader_for("BRG-01", at) is None
    for b in ("BRG-02", "BRG-04"):
        lead = fc.leader_for(b, at)
        assert lead and lead["leader"] == "BRG-01" and lead["lead_hours"] > 40
    # before BRG-01 itself went into sustained alarm nobody is a follower
    assert all(fc.leader_for(b, "2004-02-16T12:02:39Z") is None for b in fc.BEARINGS)


def test_follower_is_capped_at_p2_but_source_keeps_p1():
    from services import notification_service as ns
    from services.history_service import derive_fault_episodes, load_series

    fc.invalidate()
    onsets = fc._fleet_onsets()
    s, _ = load_series("BRG-02")
    s = s.sort_values("timestamp").reset_index(drop=True)
    eps, _ = derive_fault_episodes(s, "BRG-02")
    p1_without = [i for i in range(len(s)) if ns.evaluate_index(s, "BRG-02", i, eps).priority == "P1"]
    assert p1_without, "BRG-02 reached P1 without fleet context in the recorded run"
    capped = ns.evaluate_index(s, "BRG-02", p1_without[0], eps, onsets)
    assert capped.priority == "P2" and capped.kind == "LIKELY_TRANSMITTED" and "BRG-01" in capped.reasons[0]
    s1, _ = load_series("BRG-01")
    s1 = s1.sort_values("timestamp").reset_index(drop=True)
    e1, _ = derive_fault_episodes(s1, "BRG-01")
    late = [ns.evaluate_index(s1, "BRG-01", i, e1, onsets).priority for i in range(len(s1) - 12, len(s1) - 2)]
    assert "P1" in late


def test_follower_diagnosis_confidence_is_lowered_and_says_why():
    from agents.diagnostic_agent import DiagnosticAgent
    from services.history_service import load_series

    fc.invalidate()
    s, _ = load_series("BRG-04")
    row = s[(s.anomaly_status == "POTENTIAL_ANOMALY") & (s.rms > 0.05)].iloc[-1]
    ctx = {"component_id": "BRG-04", "timestamp": pd.Timestamp(row.timestamp).isoformat(), "reconstruction_error": row.reconstruction_error,
           "threshold": row.selected_threshold, "anomaly_status": "POTENTIAL_ANOMALY", "recent_anomalous": [True] * 12,
           "telemetry": {"rms": row["rms"], "kurtosis": row["kurtosis"], "peak_to_peak": row["peak_to_peak"]}}
    agent = DiagnosticAgent(retriever=lambda q, k: [])
    factor = fc.CONFIG["follower_confidence"]
    try:
        fc.CONFIG["follower_confidence"] = 1.0
        before = agent.execute(ctx)["diagnosis"]
    finally:
        fc.CONFIG["follower_confidence"] = factor
    after = agent.execute(ctx)["diagnosis"]
    assert after.confidence == pytest.approx(before.confidence * factor, abs=2e-3)
    assert "BRG-01" in after.rationale and after.alternative_hypotheses[0].startswith("No fault on this bearing")
    assert any("BRG-01" in e.claim for e in after.evidence)


# --------------------------------------------------------------------------- forecast

def _growing(hours=30, start=0.1, per_day=1.0, flagged=True):
    n = int(hours * 6)
    rms = [start * math.exp(math.log(1 + per_day) * (i / 6) / 24) for i in range(n)]
    return _series([flagged] * n, rms)


def test_zone_c_target_matches_iso_boundary():
    from services.iso_estimator import accel_g_to_velocity_mms, reference_frequency

    f, _ = reference_frequency("bpfo")
    assert accel_g_to_velocity_mms(forecast.zone_c_rms_g(), f) == pytest.approx(2.8, rel=1e-6)


def test_exponential_growth_is_extrapolated_exactly():
    s = _growing(per_day=1.0)  # doubles every day
    last = s.timestamp.iloc[-1]
    target = s.rms.iloc[-1] * 4  # two doublings away
    f = forecast.forecast_at(s, last, target_rms_g=target)
    assert f["status"] == "forecast"
    assert f["hours_to_zone_c"] == pytest.approx(48.0, abs=0.5)
    assert f["range_hours"][0] == pytest.approx(48.0, abs=0.5)  # noiseless: range collapses


@pytest.mark.parametrize(
    "series,why",
    [
        (_growing(per_day=-0.3), "flat or falling"),
        (_growing(flagged=False), "Not in an anomaly episode"),
        (_growing(hours=2), "Only"),
    ],
)
def test_no_forecast_when_it_would_mean_nothing(series, why):
    f = forecast.forecast_at(series, series.timestamp.iloc[-1], target_rms_g=1.0)
    assert f["status"] == "no_forecast" and why in f["reason"]


def test_reached_when_already_above_target():
    s = _growing()
    assert forecast.forecast_at(s, s.timestamp.iloc[-1], target_rms_g=0.05)["status"] == "reached"


def test_forecast_uses_only_readings_up_to_the_issue_time():
    s = _growing(hours=48)
    mid = s.timestamp.iloc[150]
    a = forecast.forecast_at(s, mid, target_rms_g=1.0)
    b = forecast.forecast_at(s.iloc[:151], mid, target_rms_g=1.0)
    assert a == b


def test_forecast_api_route():
    from fastapi.testclient import TestClient

    from api.main import app

    c = TestClient(app)
    r = c.get("/forecast/BRG-02")
    assert r.status_code == 200
    body = r.json()
    assert body["follows"]["leader"] == "BRG-01"
    assert body["status"] in {"forecast", "no_forecast", "reached"}
    assert c.get("/forecast/BRG-09").status_code == 404
