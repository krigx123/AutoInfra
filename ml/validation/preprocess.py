"""
Leakage-safe preprocessing of one fold.

* Features: the three production inputs (rms, excess kurtosis, peak-to-peak), fixed in advance.
  No data-driven feature selection is performed, so no partition can influence which features are
  used. If selection is ever added it must go through `select_features`, which only sees training rows.
* Scaling: one RobustScaler per scaler_group (per bearing for IMS, per fold otherwise), fitted on
  that group's TRAIN rows only and applied unchanged to validation and test rows - the production
  scaling (ml/prepare_data.py, ml/generalization/run.py).
* Sequence windows: trailing windows of `w` consecutive snapshots built inside one seq_group (one
  physical sequence inside one partition). Early rows are left-padded with their own first row, so
  a window never contains a row of another partition and never a future row.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import numpy as np
import pandas as pd
from sklearn.preprocessing import RobustScaler

from ml.generalization.records import FEATURES


@dataclass
class ScaledFold:
    x: np.ndarray                     # scaled features, row-aligned with fold.df
    scaler_fit_rows: Dict[str, List[str]]   # scaler_group -> sample ids the scaler was fitted on
    scalers: Dict[str, RobustScaler]


def select_features(train_df: pd.DataFrame) -> List[str]:
    """Feature set of every model: fixed production inputs. Receives training rows only by contract."""
    return list(FEATURES)


def scale_fold(df: pd.DataFrame) -> ScaledFold:
    feats = select_features(df[df["split"] == "train"])
    x = np.zeros((len(df), len(feats)))
    fit_rows, scalers = {}, {}
    for grp, idx in df.groupby("scaler_group").groups.items():
        g = df.loc[idx]
        tr = g[g["split"] == "train"]
        if not len(tr):
            raise ValueError(f"scaler group {grp!r} has no training rows")
        sc = RobustScaler().fit(tr[feats].to_numpy())
        x[df.index.get_indexer(idx)] = sc.transform(g[feats].to_numpy())
        fit_rows[str(grp)], scalers[str(grp)] = tr["sample_id"].tolist(), sc
    return ScaledFold(x, fit_rows, scalers)


def windows(df: pd.DataFrame, x: np.ndarray, w: int) -> np.ndarray:
    """(n, w, d) trailing windows; row i's window ends at row i. df must be sorted by
    (seq_group, seq_index) as Fold.df is."""
    n, d = x.shape
    out = np.empty((n, w, d), dtype=np.float32)
    pos = np.arange(n)
    for _, idx in df.groupby("seq_group", sort=False).indices.items():
        idx = np.sort(idx)
        if not (np.diff(df["seq_index"].to_numpy()[idx]) > 0).all():
            raise ValueError("rows of a seq_group must be in increasing seq_index order")
        start = idx[0]
        for k in range(w):
            src = np.maximum(pos[idx] - (w - 1 - k), start)
            out[idx, k] = x[src]
    return out
