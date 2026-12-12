"""
Tests for fault-episode derivation and asset history (services/history_service.py).
"""

import pandas as pd

from services.history_service import AssetHistory, derive_fault_episodes, get_asset_history


def _series(flags):
    ts = pd.date_range("2004-02-12 10:32:39", periods=len(flags), freq="10min", tz="UTC")
    return pd.DataFrame({
        "timestamp": ts,
        "anomaly_status": ["POTENTIAL_ANOMALY" if f else "NORMAL" for f in flags],
        "reconstruction_error": [2.0 if f else 0.1 for f in flags],
        "selected_threshold": [0.5] * len(flags),
    })


def test_episodes_bridge_single_gaps_and_drop_isolated_alerts():
    flags = [0, 1, 0, 0, 1, 1, 0, 1, 1, 0, 0, 0, 1, 1, 1, 1]
    eps, isolated = derive_fault_episodes(_series(flags), "BRG-X")
    assert len(eps) == 2
    assert eps[0].anomalous_windows == 4 and eps[0].span_windows == 5  # idx 4..8, one gap bridged
    assert eps[1].anomalous_windows == 4
    assert isolated == 1  # the lone flag at idx 1
    assert eps[0].episode_id == "BRG-X-EP01"


def test_no_anomalies_no_episodes():
    eps, isolated = derive_fault_episodes(_series([0] * 20), "BRG-X")
    assert eps == [] and isolated == 0


def test_until_cutoff_limits_history():
    s = _series([1, 1, 1, 0, 0, 0, 1, 1, 1])
    eps_all, _ = derive_fault_episodes(s, "BRG-X")
    eps_cut, _ = derive_fault_episodes(s, "BRG-X", until=s["timestamp"].iloc[4])
    assert len(eps_all) == 2 and len(eps_cut) == 1


def test_get_asset_history_real_data():
    h = get_asset_history("BRG-01")
    assert isinstance(h, AssetHistory)
    assert h.total_windows == 984
    assert h.anomalous_windows == 356
    assert len(h.episodes) >= 1
    assert h.episodes[-1].end.startswith("2004-02-19")
    assert isinstance(h.maintenance_records, list)  # no fabricated records
    d = h.to_dict()
    assert d["asset_id"] == "BRG-01" and "episodes" in d
