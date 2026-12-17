"""Multi-dataset generalisation pipeline: adapters, feature parity, leakage, metrics, artifact safety.

Adapter tests build tiny synthetic files in a temp dir, so they need no raw data. Parity and
protocol tests use the committed feature tables in outputs/generalization/features/.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import scipy.io as sio

from ml.generalization import protocol
from ml.generalization.adapters import cwru, femto, ims
from ml.generalization.metrics import classification_metrics, first_persistent_alarm
from ml.generalization.records import FEATURES, feature_row
from services.ingest_service import compute_features

ROOT = Path(__file__).resolve().parents[1]
FEAT = ROOT / "outputs" / "generalization" / "features"
needs_features = pytest.mark.skipif(not (FEAT / "ims_test2.csv.gz").exists(), reason="feature tables not built")


# ----------------------------------------------------------------------------------- adapters
def test_ims_adapter_reads_channels_and_metadata(tmp_path):
    d = tmp_path / "1st_test"
    d.mkdir()
    rng = np.random.default_rng(0)
    for name in ("2003.10.22.12.06.24", "2003.10.22.12.16.24"):
        np.savetxt(d / name, rng.normal(size=(64, 8)), delimiter="\t", fmt="%.4f")
    recs = list(ims.iter_records(tmp_path, "ims_test1"))
    assert len(recs) == 2 * 8                       # 2 snapshots x 4 bearings x (x, y)
    r = [x for x in recs if x.bearing_id == "B3" and x.channel == "ch5_x"][1]
    assert r.fs_hz == 20_000.0 and r.rpm == 2000.0 and r.seq_index == 1 and r.elapsed_s == 600.0
    assert r.unit is None                           # the readme does not state the unit
    assert r.ground_truth == {"failed_at_end": True, "failure_mode": "inner race defect"}
    raw = np.loadtxt(d / "2003.10.22.12.16.24")
    assert np.allclose(r.signal, raw[:, 4])


def test_ims_rejects_malformed_file(tmp_path):
    d = tmp_path / "2nd_test"
    d.mkdir()
    np.savetxt(d / "2004.02.12.10.32.39", np.zeros((8, 3)))
    with pytest.raises(ValueError):
        list(ims.iter_records(tmp_path, "ims_test2"))


def test_cwru_adapter_windows_and_file_id_selection(tmp_path):
    n = int(2048 * 2.5)
    rng = np.random.default_rng(1)
    # 99.mat ships the X098 variables too: the adapter must pick X099 by file id.
    sio.savemat(tmp_path / "99.mat", {"X098_DE_time": np.ones((n, 1)), "X099_DE_time": rng.normal(size=(n, 1))})
    sio.savemat(tmp_path / "105.mat", {"X105_DE_time": rng.normal(size=(n, 1)), "X105RPM": np.array([[1797]])})
    (tmp_path / "manifest.csv").write_text(
        "file_id,condition,fault_diameter_in,load_hp,approx_rpm,url\n"
        "99,normal,,2,1750,x\n105,IR,0.007,0,1797,x\n")
    recs = list(cwru.iter_records(tmp_path))
    normal = [r for r in recs if r.run_id == "99"]
    fault = [r for r in recs if r.run_id == "105"]
    assert len(normal) == 2 and len(fault) == 2     # non-overlapping 2048-sample windows, remainder dropped
    assert not np.allclose(normal[0].signal, 1.0)   # not the X098 decoy
    assert normal[0].rpm is None and fault[0].rpm == 1797.0   # missing RPM stays None
    assert fault[0].ground_truth["fault"] and fault[0].ground_truth["fault_diameter_in"] == 0.007
    # 48 kHz assumption: the normal recording is decimated by 4 before windowing
    assert len([r for r in cwru.iter_records(tmp_path, normal_fs_hz=48_000.0) if r.run_id == "99"]) == 0


def test_femto_adapter_uses_horizontal_channel(tmp_path):
    b = tmp_path / "Learning_set" / "Bearing2_1"
    b.mkdir(parents=True)
    rows = "\n".join(f"9,39,39,{i},{i * 0.1:.3f},{-i:.3f}" for i in range(10))
    (b / "acc_00001.csv").write_text(rows)
    (b / "acc_00002.csv").write_text(rows)
    recs = list(femto.iter_records(tmp_path, "Bearing2_1"))
    assert [r.seq_index for r in recs] == [0, 1] and recs[1].elapsed_s == 10.0
    assert recs[0].rpm == 1650.0 and recs[0].load == 4200.0 and recs[0].condition == "condition2"
    assert np.allclose(recs[0].signal, np.arange(10) * 0.1)


def test_feature_row_uses_production_formulas():
    x = np.random.default_rng(2).normal(size=4096)
    from ml.generalization.records import SignalRecord
    row = feature_row(SignalRecord("d", "e", "b", "r", 0, "c", 1.0, x))
    ref = compute_features(x)
    assert all(row[f] == ref[f] for f in FEATURES)
    assert row["fs_hz"] == 1.0 and row["rpm"] is None


# ----------------------------------------------------------------------------------- parity
@needs_features
def test_ims_test2_features_match_production_pipeline():
    g = pd.read_csv(FEAT / "ims_test2.csv.gz")
    p = pd.concat([pd.read_csv(ROOT / f"data/processed/{s}_features.csv") for s in ("train", "val", "test")])
    p["bearing_id"] = p["bearing_id"].str.replace("BRG-0", "B")
    g["ts"], p["ts"] = pd.to_datetime(g["timestamp"]), pd.to_datetime(p["timestamp"])
    m = g.merge(p, on=["bearing_id", "ts"], suffixes=("", "_p"))
    assert len(m) == len(g) == len(p) == 3936
    for f in FEATURES:
        assert np.abs(m[f] - m[f + "_p"]).max() < 1e-9


# ----------------------------------------------------------------------------------- leakage
@needs_features
def test_units_have_no_leakage_and_expected_splits():
    units = {u.name: u for u in protocol.build_units(FEAT)}   # build_units asserts no leakage
    ims2 = units["ims_test2"].df
    assert (ims2.groupby("bearing_id")["split"].apply(lambda s: (s == "train").sum()) == 295).all()
    assert set(ims2.loc[ims2["label"] == 1, "bearing_id"]) == {"B1"}
    for L in range(4):
        d = units[f"cwru_normal12k_test_load{L}"].df
        fit_loads = set(d.loc[d["split"].isin(["train", "val"]), "load"].astype(int))
        assert L not in fit_loads and not d.loc[d["split"] != "test", "gt_fault"].astype(bool).any()
    f = units["femto_c1_ref1_test2"].df
    assert set(f.loc[f["split"].isin(["train", "val"]), "bearing_id"]) == {"Bearing1_1"}
    assert set(f.loc[f["split"] == "test", "bearing_id"]) == {"Bearing1_2"}


def test_leakage_check_catches_shared_recording():
    df = pd.DataFrame({"split": ["train", "val", "test"], "label": [-1, -1, 1], "run_id": ["a", "b", "a"],
                       "bearing_id": "x", "seq_index": [0, 1, 2]})
    with pytest.raises(AssertionError):
        protocol.assert_no_leakage(protocol.Unit("u", "cwru_normal12k", df, "real", ""))


# ----------------------------------------------------------------------------------- metrics
def test_classification_metrics_hand_example():
    y = np.array([1, 1, 1, 0, 0, 0, 0, 0])
    flag = np.array([1, 1, 0, 1, 0, 0, 0, 0])
    score = np.array([.9, .8, .3, .7, .2, .1, .1, .1])
    m = classification_metrics(y, flag, score)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (2, 1, 1, 4)
    assert m["precision"] == pytest.approx(2 / 3) and m["recall"] == pytest.approx(2 / 3)
    assert m["f1"] == pytest.approx(2 / 3) and m["fpr"] == pytest.approx(0.2)
    assert m["roc_auc"] == pytest.approx(14 / 15)  # 14 of 15 positive-negative pairs ranked correctly
    one_class = classification_metrics(np.ones(3), np.ones(3), np.ones(3))
    assert np.isnan(one_class["roc_auc"]) and np.isnan(one_class["fpr"])


def test_first_persistent_alarm():
    assert first_persistent_alarm(np.array([1, 0, 1, 1, 0, 1, 1, 1, 1]), 3) == 5
    assert first_persistent_alarm(np.array([1, 1, 0]), 3) is None


# ----------------------------------------------------------------------------------- artifacts
def test_production_checkpoint_and_scalers_unchanged():
    ver = json.loads((ROOT / "outputs/models/checkpoint_verification.json").read_text())
    for rel, digest in ver["sha256"].items():
        p = ROOT / rel
        if not p.exists():
            pytest.skip(f"{rel} not present locally")
        assert hashlib.sha256(p.read_bytes()).hexdigest() == digest, rel


def test_completed_runs_left_protected_artifacts_unchanged():
    runs = sorted((ROOT / "outputs/generalization/runs").glob("*/manifest.json"))
    if not runs:
        pytest.skip("no generalisation run recorded")
    for m in runs:
        man = json.loads(m.read_text())
        assert man["protected_artifacts_unchanged"] is True and man["status"] == "completed"
        assert {u["family"] for u in man["units"]} >= {"ims_test1", "ims_test2", "ims_test3", "femto"}
