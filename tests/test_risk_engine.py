"""
Tests for the deterministic risk engine (risk/risk_engine.py).
"""

import copy
import dataclasses

import pytest

from integration.contracts.interfaces import RiskAssessmentPayload
from risk.risk_engine import DEFAULT_RISK_CONFIG, RiskInputs, assess_bearing_risk, compute_risk, risk_level, risk_trend

THR = 0.589656


def _base(**kw):
    d = dict(
        machine_id="IMS-RIG-01", component_id="BRG-01", timestamp="2004-02-18T12:00:00+00:00",
        reconstruction_error=0.3, threshold=THR, recent_errors=[0.3] * 12,
        recent_anomalous=[False] * 12, recent_hours=[-(11 - i) / 6 for i in range(12)],
        iso_zone="Zone A", clipping_flag=False, past_episodes=0,
    )
    d.update(kw)
    return RiskInputs(**d)


def _factor(payload, name):
    return next(f for f in payload.factors if f.name == name)


def test_weights_sum_to_one_and_payload_typed():
    assert sum(DEFAULT_RISK_CONFIG["weights"].values()) == pytest.approx(1.0)
    r = compute_risk(_base())
    assert isinstance(r, RiskAssessmentPayload)
    assert {f.name for f in r.factors} == set(DEFAULT_RISK_CONFIG["weights"])
    assert r.score == pytest.approx(sum(f.contribution for f in r.factors), abs=0.05)
    assert 0 <= r.score <= 100


def test_healthy_inputs_score_zero_low():
    r = compute_risk(_base())
    assert r.score == 0.0 and r.level == "LOW"


def test_invalid_weights_rejected():
    cfg = copy.deepcopy(DEFAULT_RISK_CONFIG)
    cfg["weights"]["error_ratio"] = 0.9
    with pytest.raises(ValueError):
        compute_risk(_base(), cfg)


def test_error_ratio_factor():
    assert _factor(compute_risk(_base(reconstruction_error=THR)), "error_ratio").normalized == 0.0
    mid = _factor(compute_risk(_base(reconstruction_error=THR * 10)), "error_ratio")
    assert mid.normalized == pytest.approx(0.5, abs=1e-3)
    assert _factor(compute_risk(_base(reconstruction_error=THR * 1000)), "error_ratio").normalized == 1.0


def test_persistence_factor():
    r = compute_risk(_base(recent_anomalous=[False] * 6 + [True] * 6))
    assert _factor(r, "persistence").normalized == pytest.approx(0.5)
    assert _factor(compute_risk(_base(recent_anomalous=[True] * 12)), "persistence").normalized == 1.0


def test_trend_factor_rising_vs_flat_vs_subthreshold():
    hours = [-(11 - i) / 6 for i in range(12)]
    rising = [THR * 10 ** (0.25 * (h + 11 / 6)) for h in hours]  # +0.25 decades/hour
    assert _factor(compute_risk(_base(recent_errors=rising, recent_hours=hours)), "trend").normalized == pytest.approx(1.0, abs=1e-3)
    flat = [THR * 5] * 12
    assert _factor(compute_risk(_base(recent_errors=flat, recent_hours=hours)), "trend").normalized == 0.0
    # noisy errors entirely below the threshold create no trend
    noise = [0.001, 0.2, 0.004, 0.3, 0.01, 0.5, 0.02, 0.4, 0.05, 0.55, 0.3, 0.58]
    assert _factor(compute_risk(_base(recent_errors=noise, recent_hours=hours)), "trend").normalized == 0.0
    falling = list(reversed(rising))
    assert _factor(compute_risk(_base(recent_errors=falling, recent_hours=hours)), "trend").normalized == 0.0


def test_iso_clipping_history_factors():
    assert _factor(compute_risk(_base(iso_zone="Zone C")), "iso_zone").normalized == pytest.approx(2 / 3, abs=1e-3)
    assert _factor(compute_risk(_base(iso_zone="Indeterminate")), "iso_zone").normalized == 0.5
    assert _factor(compute_risk(_base(clipping_flag=True)), "clipping").contribution == pytest.approx(5.0)
    assert _factor(compute_risk(_base(past_episodes=1)), "history").normalized == pytest.approx(1 / 3, abs=1e-3)
    assert _factor(compute_risk(_base(past_episodes=10)), "history").normalized == 1.0


@pytest.mark.parametrize(
    "field,values",
    [
        ("reconstruction_error", [0.1, THR, 1.0, 5.0, 50.0, 500.0]),
        ("past_episodes", [0, 1, 2, 3, 5]),
        ("iso_zone", ["Zone A", "Zone B", "Zone C", "Zone D"]),
        ("clipping_flag", [False, True]),
    ],
)
def test_score_is_monotonic_in_each_input(field, values):
    scores = [compute_risk(_base(**{field: v})).score for v in values]
    assert scores == sorted(scores), f"{field}: {scores}"


def test_persistence_monotonic():
    scores = [compute_risk(_base(recent_anomalous=[False] * (12 - k) + [True] * k)).score for k in range(13)]
    assert scores == sorted(scores)


def test_levels_and_escalation_floors():
    assert risk_level(10) == "LOW" and risk_level(30) == "MEDIUM" and risk_level(60) == "HIGH" and risk_level(80) == "CRITICAL"
    r = compute_risk(_base(clipping_flag=True))
    assert r.score < 50 and r.level == "HIGH"
    assert "floor" in r.summary
    assert compute_risk(_base(iso_zone="Zone D")).level == "HIGH"


def test_payload_is_immutable_so_llm_cannot_set_score():
    r = compute_risk(_base(reconstruction_error=50.0))
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.score = 1.0  # type: ignore[misc]


def test_real_data_late_brg01_is_high_and_early_is_low():
    late = assess_bearing_risk("BRG-01", "2004-02-19T06:02:39+00:00")
    early = assess_bearing_risk("BRG-01", "2004-02-14T06:02:39+00:00")
    assert late.level in ("HIGH", "CRITICAL")
    assert early.level == "LOW"
    assert late.score > early.score


def test_signal_loss_window_flagged_in_payload():
    last = assess_bearing_risk("BRG-01")  # final window of the run: near-zero signal
    assert last.data_quality == "SIGNAL_LOSS"
    assert "DATA QUALITY" in last.summary


def test_risk_trend_shape():
    tr = risk_trend("BRG-03", step=50)
    assert {"timestamp", "score", "level"}.issubset(tr.columns)
    assert tr["timestamp"].is_monotonic_increasing
    assert tr["score"].between(0, 100).all()
