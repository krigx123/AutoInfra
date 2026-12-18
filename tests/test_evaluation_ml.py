"""Proxy-label protocol of the Phase 6 ML evaluation."""

from evaluation.common import load_predictions
from evaluation.eval_ml import first_persistent_alarm, proxy_sets, scores


def test_proxy_sets_primary_protocol():
    df = load_predictions("shared")
    s = proxy_sets(df, 100, strict=False, keep_signal_loss=False)
    assert int(s.label.sum()) == 100
    assert set(s[s.label == 1].bearing_id) == {"BRG-01"}
    # primary protocol excludes the earlier BRG-01 transition windows
    assert (s.bearing_id == "BRG-01").sum() == 100
    assert not s.signal_loss.any()
    strict = proxy_sets(df, 100, strict=True, keep_signal_loss=False)
    assert len(strict) > len(s)


def test_scores_are_consistent():
    df = load_predictions("shared")
    r = scores(proxy_sets(df, 50, strict=False, keep_signal_loss=False))
    assert r["tp"] + r["fn"] == r["n_positive"] == 50
    assert r["fp"] + r["tn"] == r["n_negative"]
    assert 0.0 <= r["precision"] <= 1.0 and 0.0 <= r["fpr_controls"] <= 1.0


def test_first_persistent_alarm_needs_consecutive_windows():
    import pandas as pd

    g = pd.DataFrame({"timestamp": pd.date_range("2004-02-16", periods=6, freq="10min"),
                      "is_anomaly": [True, False, True, True, True, False]})
    assert first_persistent_alarm(g, 3) == g.timestamp[2]
    assert first_persistent_alarm(g, 4) is None


def test_roc_auc_and_fnr():
    import pandas as pd

    from evaluation.eval_ml import FAILED, scores

    s = pd.DataFrame({"bearing_id": [FAILED, FAILED, "BRG-02", "BRG-03"], "label": [1, 1, 0, 0],
                      "is_anomaly": [True, False, False, True], "reconstruction_error": [5.0, 0.9, 0.1, 1.0]})
    r = scores(s)
    assert r["fnr"] == 0.5
    assert r["roc_auc"] == 0.75  # 3 of the 4 positive/negative pairs are ranked correctly
