"""
Leakage-safe evaluation units of every dataset.

A unit is one self-contained experiment: a DataFrame with the three raw features and
  split         train | val | test | unused
  scaler_group  rows sharing a value share one RobustScaler, fitted on that group's train rows only
  label         1 = anomalous, 0 = normal, -1 = not scored (unlabelled transition)
  label_kind    "proxy" or "real"
  time_h        hours since the start of the run (run-to-failure data only)
  lead_run      run on which detection lead time is measured (failed bearings), else ""
  control_run   run whose persistent alarms count as false persistent alarms, else ""
Thresholds are chosen on val rows only; test labels are never used for fitting or selection.

IMS (proxy labels; same protocol as the production evaluation, evaluation/eval_ml.py):
  per bearing chronological split 30 / 20 / 50 %; one scaler per bearing (its first 30 %);
  positives = last K=100 test snapshots of each bearing that failed; negatives = test snapshots of
  the bearings that did not fail; the failed bearings' earlier test snapshots are not scored.
  Test 1 has x and y accelerometers per bearing: the x channel (ch1, ch3, ch5, ch7) is used.
CWRU (real labels): leave-one-load-out. For test load L: train = normal recordings of the two
  loads other than L and (L+1) mod 4, val = normal recording of load (L+1) mod 4, test = normal
  recording of load L plus every fault recording at load L. Recordings never cross splits.
FEMTO (proxy labels): per operating condition, bearing-level split. The reference bearing gives
  train (first 30 %) and val (next 20 %); the other bearing of that condition is tested over its
  whole run with the reference scaler and never seen in fitting. Negatives = first 50 % of the test
  bearing's life, positives = last 10 %, the rest not scored. Both orderings are run.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from ml.generalization.adapters import ims as ims_adapter
from ml.generalization.records import FEATURES

TRAIN_RATIO, VAL_RATIO = 0.30, 0.20
IMS_K = 100
IMS_CHANNEL = {"ims_test1": {"B1": "ch1_x", "B2": "ch3_x", "B3": "ch5_x", "B4": "ch7_x"}}
FEMTO_NEG_FRAC, FEMTO_POS_FRAC = 0.50, 0.90
PERSISTENCE = 3


@dataclass
class Unit:
    name: str
    family: str            # ims_test1 | ims_test2 | ims_test3 | cwru_normal12k | cwru_normal48k | femto
    df: pd.DataFrame
    label_kind: str
    description: str


def _chrono_split(n: int) -> np.ndarray:
    tr, va = int(n * TRAIN_RATIO), int(n * (TRAIN_RATIO + VAL_RATIO))
    s = np.array(["test"] * n, dtype=object)
    s[:tr], s[tr:va] = "train", "val"
    return s


# The IMS readme gives test 3 as 4,448 files ending 2004-04-04 19:01:57; the archive holds 1,876 more
# files up to 2004-04-18. "ims_test3_readme" is test 3 truncated to the documented period.
IMS3_README_END = "2004-04-04 19:01:57"


def ims_unit(test: str, features: pd.DataFrame, name: Optional[str] = None) -> Unit:
    failed = set(ims_adapter.TESTS[test]["failures"])
    chans = IMS_CHANNEL.get(test)
    parts = []
    t0 = pd.to_datetime(features["timestamp"]).min()
    end_h = (pd.to_datetime(features["timestamp"]).max() - t0).total_seconds() / 3600
    for b, g in features.groupby("bearing_id"):
        if chans:
            g = g[g["channel"] == chans[b]]
        g = g.sort_values("seq_index").copy()
        g["split"] = _chrono_split(len(g))
        g["scaler_group"] = b
        g["time_h"] = (pd.to_datetime(g["timestamp"]) - t0).dt.total_seconds() / 3600
        g["label"] = -1
        test_ok = (g["split"] == "test") & ~g["signal_loss"]
        if b in failed:
            idx = g[test_ok].index[-IMS_K:]
            g.loc[idx, "label"] = 1
        else:
            g.loc[test_ok, "label"] = 0
        g["lead_run"] = b if b in failed else ""
        g["control_run"] = "" if b in failed else b
        g["end_h"] = end_h
        parts.append(g)
    df = pd.concat(parts, ignore_index=True)
    return Unit(name or test, name or test, df, "proxy",
                f"{name or test}: chronological 30/20/50 per bearing; positives = last {IMS_K} test snapshots of "
                f"{sorted(failed)}; negatives = test snapshots of the other bearings")


def cwru_units(features: pd.DataFrame, family: str) -> List[Unit]:
    units = []
    for L in range(4):
        val_load = (L + 1) % 4
        df = features.copy()
        load = df["load"].astype(int)
        normal = ~df["gt_fault"].astype(bool)
        df["split"] = "unused"
        df.loc[normal & (load != L) & (load != val_load), "split"] = "train"
        df.loc[normal & (load == val_load), "split"] = "val"
        df.loc[load == L, "split"] = "test"
        df = df[df["split"] != "unused"].copy()
        df["scaler_group"] = "all"
        df["label"] = np.where(df["split"] == "test", df["gt_fault"].astype(bool).astype(int), -1)
        df["time_h"], df["lead_run"], df["control_run"], df["end_h"] = np.nan, "", "", np.nan
        units.append(Unit(f"{family}_test_load{L}", family, df, "real",
                          f"CWRU leave-one-load-out: train normal loads "
                          f"{sorted(set(range(4)) - {L, val_load})}, val normal load {val_load}, "
                          f"test load {L} (normal + IR/B/OR@6, 0.007-0.021 in)"))
    return units


def femto_units(features: pd.DataFrame) -> List[Unit]:
    units = []
    for cond in (1, 2, 3):
        pair = [f"Bearing{cond}_1", f"Bearing{cond}_2"]
        for ref, held in (pair, pair[::-1]):
            r = features[features["bearing_id"] == ref].sort_values("seq_index").copy()
            s = _chrono_split(len(r))
            s[s == "test"] = "unused"
            r["split"], r["label"], r["lead_run"], r["control_run"] = s, -1, "", ""
            h = features[features["bearing_id"] == held].sort_values("seq_index").copy()
            n = len(h)
            frac = np.arange(n) / max(n - 1, 1)
            h["split"] = "test"
            h["label"] = np.where(frac < FEMTO_NEG_FRAC, 0, np.where(frac >= FEMTO_POS_FRAC, 1, -1))
            h["lead_run"], h["control_run"] = held, ""
            df = pd.concat([r, h], ignore_index=True)
            df["scaler_group"] = "ref"
            df["time_h"] = df["elapsed_s"] / 3600
            df["end_h"] = np.where(df["bearing_id"] == held, h["elapsed_s"].max() / 3600, np.nan)
            units.append(Unit(f"femto_c{cond}_ref{ref[-1]}_test{held[-1]}", "femto", df, "proxy",
                              f"FEMTO condition {cond}: train/val on {ref} (30/20 %), test {held} whole run; "
                              f"negatives first {int(FEMTO_NEG_FRAC*100)} % of life, positives last "
                              f"{int(round((1-FEMTO_POS_FRAC)*100))} %"))
    return units


def load_features(feature_dir: Path, family: str) -> pd.DataFrame:
    return pd.read_csv(Path(feature_dir) / f"{family}.csv.gz", low_memory=False)


FAMILIES = ["ims_test1", "ims_test2", "ims_test3", "ims_test3_readme", "cwru_normal12k", "cwru_normal48k", "femto"]


def build_units(feature_dir: Path, families: Optional[List[str]] = None) -> List[Unit]:
    families = families or FAMILIES
    units: List[Unit] = []
    for fam in families:
        if fam == "ims_test3_readme":
            f = load_features(feature_dir, "ims_test3")
            f = f[pd.to_datetime(f["timestamp"]) <= pd.Timestamp(IMS3_README_END)]
            units.append(ims_unit("ims_test3", f, name=fam))
            continue
        f = load_features(feature_dir, fam)
        if fam.startswith("ims"):
            units.append(ims_unit(fam, f))
        elif fam.startswith("cwru"):
            units.extend(cwru_units(f, fam))
        elif fam == "femto":
            units.extend(femto_units(f))
    for u in units:
        assert_no_leakage(u)
    return units


def assert_no_leakage(u: Unit) -> None:
    """Structural checks: scored rows are test rows; no run (bearing or recording) is in both a
    fitting split and the test split, except IMS where the production protocol splits each
    bearing chronologically (fitting rows strictly precede every test row of that bearing)."""
    d = u.df
    assert set(d.loc[d["label"] >= 0, "split"]) <= {"test"}, u.name
    fit = d[d["split"].isin(["train", "val"])]
    test = d[d["split"] == "test"]
    if u.family.startswith("ims"):
        for b, g in d.groupby("bearing_id"):
            fit_max = g.loc[g["split"].isin(["train", "val"]), "seq_index"].max()
            assert fit_max < g.loc[g["split"] == "test", "seq_index"].min(), (u.name, b)
    else:
        assert not set(fit["run_id"]) & set(test["run_id"]), u.name
    assert len(fit) and len(test), u.name
