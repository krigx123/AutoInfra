"""
Dataset-specific, leakage-safe cross-validation folds.

A Fold is one train / validation / test partition of one dataset family. Its DataFrame carries the
three production features plus

  sample_id     stable identifier "<family>|<run_id>|<bearing_id>|<channel>|<seq_index>"
  split         train | val | test | unused
  scaler_group  rows sharing a value share one scaler, fitted on that group's train rows only
  seq_group     rows of one physical sequence inside one split (sequence models build windows
                inside it, so a window never mixes partitions)
  label         1 anomalous, 0 normal, -1 not scored (only test rows are ever scored)

Fold schemes (the label definitions are those of ml/generalization/protocol.py):

IMS tests 1, 2, 3 and 3 (README period) - forward-chaining (rolling-origin) chronological folds per
  bearing. For origin r the first r of each bearing's snapshots train, the next 20 % validate and the
  rest are tested, so no future snapshot of a bearing is ever used for fitting. r = 30 % is the
  production protocol (evaluation/eval_ml.py, ml/generalization/protocol.py); r = 20 % and 40 %
  are the extra origins. Positives are the last K = 100 test snapshots of each failed bearing,
  negatives every test snapshot of the bearings that did not fail. Test sets of different origins
  overlap (as in any forward-chaining scheme), so fold metrics are not independent samples.
CWRU 12 kHz / 48 kHz - leave-one-load-out: test = every recording at load L (normal + faults),
  validation = the normal recording at load (L+1) mod 4, training = the other normal recordings.
  Whole recordings stay in one partition.
FEMTO - bearing-level holdout inside each operating condition: one bearing trains (first 30 %) and
  validates (next 20 %), the other bearing of the same condition is the test bearing and is never
  seen during fitting; both orderings of the three conditions give six folds.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from ml.generalization import protocol
from ml.generalization.adapters import ims as ims_adapter
from ml.generalization.records import FEATURES

FAMILIES = list(protocol.FAMILIES)
IMS_ORIGINS: Tuple[Tuple[str, float, float], ...] = (
    ("origin20", 0.20, 0.20),
    ("origin30_production", protocol.TRAIN_RATIO, protocol.VAL_RATIO),
    ("origin40", 0.40, 0.20),
)
SPLIT_SCHEME = {
    "ims": "forward-chaining chronological per bearing (origins 20/30/40 % train, 20 % val, rest test)",
    "cwru": "leave-one-load-out by recording (val = normal recording of load (L+1) mod 4)",
    "femto": "bearing-level holdout within each operating condition (both orderings)",
}


@dataclass
class Fold:
    dataset: str
    fold_id: str
    df: pd.DataFrame
    label_kind: str
    description: str
    group_col: str            # column that defines a source run for leakage checks
    meta: Dict[str, object] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.dataset}/{self.fold_id}"


def family_kind(family: str) -> str:
    return "ims" if family.startswith("ims") else "cwru" if family.startswith("cwru") else "femto"


# ------------------------------------------------------------------------------------- builders
def _chrono(n: int, tr_ratio: float, va_ratio: float) -> np.ndarray:
    tr, va = int(n * tr_ratio), int(n * (tr_ratio + va_ratio))
    s = np.array(["test"] * n, dtype=object)
    s[:tr], s[tr:va] = "train", "val"
    return s


def ims_fold(test: str, features: pd.DataFrame, fold_id: str, tr_ratio: float, va_ratio: float,
             name: Optional[str] = None) -> Fold:
    """protocol.ims_unit with a configurable origin (identical to it for 30 / 20 %)."""
    failed = set(ims_adapter.TESTS[test]["failures"])
    chans = protocol.IMS_CHANNEL.get(test)
    parts = []
    for b, g in features.groupby("bearing_id"):
        if chans:
            g = g[g["channel"] == chans[b]]
        g = g.sort_values("seq_index").copy()
        g["split"] = _chrono(len(g), tr_ratio, va_ratio)
        g["scaler_group"] = b
        g["label"] = -1
        ok = (g["split"] == "test") & ~g["signal_loss"].astype(bool)
        if b in failed:
            g.loc[g[ok].index[-protocol.IMS_K:], "label"] = 1
        else:
            g.loc[ok, "label"] = 0
        parts.append(g)
    df = pd.concat(parts, ignore_index=True)
    ds = name or test
    return Fold(ds, fold_id, df, "proxy",
                f"{ds}: per-bearing chronological split, train {tr_ratio:.0%} / val {va_ratio:.0%} / test rest; "
                f"positives = last {protocol.IMS_K} test snapshots of {sorted(failed)}, negatives = test "
                f"snapshots of the other bearings", "bearing_id",
                {"train_ratio": tr_ratio, "val_ratio": va_ratio, "failed_bearings": sorted(failed)})


def _from_unit(u: protocol.Unit, fold_id: str, group_col: str) -> Fold:
    return Fold(u.family, fold_id, u.df.copy(), u.label_kind, u.description, group_col)


def build_family_folds(feature_dir: Path, family: str) -> List[Fold]:
    if family == "ims_test3_readme":
        f = protocol.load_features(feature_dir, "ims_test3")
        f = f[pd.to_datetime(f["timestamp"]) <= pd.Timestamp(protocol.IMS3_README_END)]
        folds = [ims_fold("ims_test3", f, fid, tr, va, name=family) for fid, tr, va in IMS_ORIGINS]
    elif family.startswith("ims"):
        f = protocol.load_features(feature_dir, family)
        folds = [ims_fold(family, f, fid, tr, va) for fid, tr, va in IMS_ORIGINS]
    elif family.startswith("cwru"):
        f = protocol.load_features(feature_dir, family)
        folds = [_from_unit(u, f"holdout_load{i}", "run_id") for i, u in enumerate(protocol.cwru_units(f, family))]
        for i, fo in enumerate(folds):
            fo.meta = {"test_load": i, "val_load": (i + 1) % 4}
    elif family == "femto":
        f = protocol.load_features(feature_dir, family)
        folds = []
        for u in protocol.femto_units(f):
            fo = _from_unit(u, u.name.replace("femto_", ""), "bearing_id")
            fo.meta = {"condition": int(u.name.split("_c")[1][0]),
                       "train_bearing": sorted(set(u.df.loc[u.df["split"] == "train", "bearing_id"]))[0],
                       "test_bearing": sorted(set(u.df.loc[u.df["split"] == "test", "bearing_id"]))[0]}
            folds.append(fo)
    else:
        raise ValueError(f"unknown dataset family {family!r}; known: {FAMILIES}")
    for fo in folds:
        _finalise(fo)
        assert_fold_is_leakage_free(fo)
    return folds


def build_folds(feature_dir: Path, families: Optional[Sequence[str]] = None) -> List[Fold]:
    out: List[Fold] = []
    for fam in families or FAMILIES:
        out.extend(build_family_folds(Path(feature_dir), fam))
    return out


def _finalise(fo: Fold) -> None:
    d = fo.df[fo.df["split"] != "unused"].copy()
    d["signal_loss"] = d["signal_loss"].astype(bool)
    d["sample_id"] = (fo.dataset + "|" + d["run_id"].astype(str) + "|" + d["bearing_id"].astype(str) + "|"
                      + d["channel"].astype(str) + "|" + d["seq_index"].astype(int).astype(str))
    d["seq_group"] = d["run_id"].astype(str) + "|" + d["bearing_id"].astype(str) + "|" + d["channel"].astype(str) \
        + "|" + d["split"]
    d = d.sort_values(["seq_group", "seq_index"]).reset_index(drop=True)
    fo.df = d


# ------------------------------------------------------------------------------------- leakage
class LeakageError(AssertionError):
    pass


def assert_fold_is_leakage_free(fo: Fold) -> None:
    """Structural guarantees of a fold (raises LeakageError):
    * sample ids are unique and no sample is in two partitions;
    * only test rows carry a label (validation and training are label-free normal data);
    * no fitting row is a fault recording (CWRU) - training and validation hold normal data only;
    * IMS: every fitting snapshot of a bearing precedes every test snapshot of that bearing;
      CWRU / FEMTO: no source run (recording / bearing) is in both a fitting and the test partition.
    """
    d = fo.df
    if d["sample_id"].duplicated().any():
        raise LeakageError(f"{fo.key}: duplicated sample ids")
    if not set(d.loc[d["label"] >= 0, "split"]) <= {"test"}:
        raise LeakageError(f"{fo.key}: labelled rows outside the test partition")
    fit, test = d[d["split"].isin(["train", "val"])], d[d["split"] == "test"]
    if not len(fit) or not len(test) or not (d["split"] == "train").any() or not (d["split"] == "val").any():
        raise LeakageError(f"{fo.key}: empty partition")
    if "gt_fault" in d and fit["gt_fault"].astype(bool).any():
        raise LeakageError(f"{fo.key}: fault recording used for fitting")
    if family_kind(fo.dataset) == "ims":
        for b, g in d.groupby("bearing_id"):
            tr_max = g.loc[g["split"] == "train", "seq_index"].max()
            va = g.loc[g["split"] == "val", "seq_index"]
            if not (tr_max < va.min() and va.max() < g.loc[g["split"] == "test", "seq_index"].min()):
                raise LeakageError(f"{fo.key}: bearing {b} uses future snapshots for fitting")
    else:
        if set(fit[fo.group_col].astype(str)) & set(test[fo.group_col].astype(str)):
            raise LeakageError(f"{fo.key}: a {fo.group_col} is in both fitting and test partitions")
        if family_kind(fo.dataset) == "cwru" and set(d.loc[d["split"] == "train", "run_id"].astype(str)) & \
                set(d.loc[d["split"] == "val", "run_id"].astype(str)):
            raise LeakageError(f"{fo.key}: a recording is in both train and val")


# ------------------------------------------------------------------------------------- manifest
def _hash_ids(ids: Sequence[str]) -> str:
    return hashlib.sha256("\n".join(sorted(map(str, ids))).encode()).hexdigest()


def split_manifest(fo: Fold) -> Dict[str, object]:
    """What a fold is, precisely enough to verify that two runs (or two models) used the same split."""
    d = fo.df
    parts = {}
    for s in ("train", "val", "test"):
        p = d[d["split"] == s]
        parts[s] = {"n": int(len(p)), "sample_ids_sha256": _hash_ids(p["sample_id"]),
                    "runs": sorted(set(p[fo.group_col].astype(str))),
                    "seq_index_range": {g: [int(x.min()), int(x.max())] for g, x in p.groupby(fo.group_col)["seq_index"]}
                    if family_kind(fo.dataset) == "ims" else None}
    scored = d[(d["label"] >= 0) & ~d["signal_loss"]]
    return {"dataset": fo.dataset, "fold_id": fo.fold_id, "scheme": SPLIT_SCHEME[family_kind(fo.dataset)],
            "label_kind": fo.label_kind, "description": fo.description, "group_col": fo.group_col,
            "meta": fo.meta, "partitions": parts,
            "scored": {"n": int(len(scored)), "n_pos": int((scored["label"] == 1).sum()),
                       "n_neg": int((scored["label"] == 0).sum()),
                       "sample_ids_sha256": _hash_ids(scored["sample_id"])},
            "signal_loss_test_rows_excluded": int(((d["split"] == "test") & d["signal_loss"]).sum()),
            "split_sha256": _hash_ids([f"{s}:{i}" for s, i in zip(d["split"], d["sample_id"])]
                                      + [f"label:{i}:{l}" for i, l in zip(d["sample_id"], d["label"])])}


def manifests_json(folds: Sequence[Fold]) -> str:
    return json.dumps([split_manifest(f) for f in folds], indent=2, default=str)


def describe_families(feature_dir: Path, families: Optional[Sequence[str]] = None) -> List[Dict[str, object]]:
    out = []
    for fam in families or FAMILIES:
        table = "ims_test3" if fam == "ims_test3_readme" else fam
        if not (Path(feature_dir) / f"{table}.csv.gz").exists():
            out.append({"dataset": fam, "scheme": SPLIT_SCHEME[family_kind(fam)], "available": False,
                        "reason": f"feature table {table}.csv.gz not built (python -m ml.generalization.extract)",
                        "folds": []})
            continue
        folds = build_family_folds(Path(feature_dir), fam)
        out.append({"dataset": fam, "scheme": SPLIT_SCHEME[family_kind(fam)], "available": True,
                    "label_kind": folds[0].label_kind,
                    "folds": [{k: v for k, v in split_manifest(f).items() if k != "partitions"} |
                              {"n_train": int((f.df["split"] == "train").sum()),
                               "n_val": int((f.df["split"] == "val").sum()),
                               "n_test": int((f.df["split"] == "test").sum())} for f in folds]})
    return out


__all__ = ["Fold", "FAMILIES", "FEATURES", "IMS_ORIGINS", "build_folds", "build_family_folds", "split_manifest",
           "assert_fold_is_leakage_free", "LeakageError", "describe_families", "family_kind"]
