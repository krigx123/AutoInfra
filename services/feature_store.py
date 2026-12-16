"""
AutoInfra: Feature Store Lookup
Returns the *physical* time-domain features (RMS acceleration in g, kurtosis,
peak-to-peak, min/max voltage) for a bearing snapshot.

Lookup order (first hit wins):
  1. data/processed/{train,val,test}_features.parquet  (Phase 2 feature store)
  2. outputs/predictions/anomaly_predictions_shared.csv (same features + model output)
  3. PostgreSQL anomaly_events.feature_errors["telemetry"]
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Dict, Optional

import pandas as pd

logger = logging.getLogger("AutoInfra.FeatureStore")

BASE_DIR = Path(__file__).resolve().parent.parent
PROCESSED_DIR = BASE_DIR / "data" / "processed"
PREDICTIONS_CSV = BASE_DIR / "outputs" / "predictions" / "anomaly_predictions_shared.csv"
FEATURE_COLUMNS = ("rms", "kurtosis", "peak_to_peak", "min_value", "max_value", "mean", "std_dev")


def _normalize_ts(ts) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    if t.tzinfo is None:
        t = t.tz_localize("UTC")
    return t.tz_convert("UTC")


@lru_cache(maxsize=1)
def load_feature_table() -> pd.DataFrame:
    """Load all physical features as one DataFrame indexed by (bearing_id, timestamp UTC)."""
    frames = []
    for split in ("train", "val", "test"):
        for ext in ("parquet", "csv"):
            f = PROCESSED_DIR / f"{split}_features.{ext}"
            if f.exists():
                try:
                    df = pd.read_parquet(f) if ext == "parquet" else pd.read_csv(f)
                    df["split"] = split
                    frames.append(df)
                    break
                except Exception as exc:  # pragma: no cover - corrupt file
                    logger.warning("Could not read %s: %s", f, exc)
    if not frames and PREDICTIONS_CSV.exists():
        frames.append(pd.read_csv(PREDICTIONS_CSV))
    if not frames:
        return pd.DataFrame(columns=["bearing_id", "timestamp", *FEATURE_COLUMNS])
    df = pd.concat(frames, ignore_index=True)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df.set_index(["bearing_id", "timestamp"]).sort_index()


def _from_database(bearing_id: str, ts: pd.Timestamp) -> Optional[Dict[str, float]]:
    try:
        from sqlalchemy import select

        from database.connection import get_session
        from database.models.models import AnomalyEvent

        with get_session() as session:
            ev = session.scalars(
                select(AnomalyEvent)
                .where(AnomalyEvent.component_id == bearing_id, AnomalyEvent.event_timestamp == ts.to_pydatetime())
                .limit(1)
            ).first()
            if ev is None:
                return None
            tel = (ev.feature_errors or {}).get("telemetry", {})
            return {k: float(v) for k, v in tel.items() if k in FEATURE_COLUMNS}
    except Exception as exc:
        logger.debug("DB feature lookup unavailable: %s", exc)
        return None


def get_feature_row(bearing_id: str, timestamp) -> Optional[Dict[str, float]]:
    """Return {'rms': g, 'kurtosis': ..., 'peak_to_peak': g, 'min_value': V, 'max_value': V, ...} or None."""
    ts = _normalize_ts(timestamp)
    table = load_feature_table()
    try:
        row = table.loc[(bearing_id, ts)]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[0]
        out = {c: float(row[c]) for c in FEATURE_COLUMNS if c in row.index and pd.notna(row[c])}
        out["source"] = "feature_store"  # type: ignore[assignment]
        return out
    except KeyError:
        pass
    db_row = _from_database(bearing_id, ts)
    if db_row:
        db_row["source"] = "postgresql"  # type: ignore[assignment]
    return db_row


def live_features(bearing_id: str) -> pd.DataFrame:
    """Snapshots added after the recorded run (uploads, replay), read from PostgreSQL."""
    try:
        from sqlalchemy import select

        from database.connection import get_session
        from database.models.models import AnomalyEvent

        with get_session() as session:
            rows = session.execute(
                select(AnomalyEvent.event_timestamp, AnomalyEvent.feature_errors)
                .where(AnomalyEvent.component_id == bearing_id,
                       AnomalyEvent.feature_errors["telemetry"]["split"].astext == "live")
                .order_by(AnomalyEvent.event_timestamp)
            ).all()
    except Exception as exc:
        logger.debug("Live feature lookup unavailable: %s", exc)
        return pd.DataFrame()
    recs = []
    for ts, fe in rows:
        tel = (fe or {}).get("telemetry", {})
        recs.append({"timestamp": pd.Timestamp(ts).tz_convert("UTC"), "split": "live",
                     **{c: float(tel[c]) for c in FEATURE_COLUMNS if c in tel}})
    return pd.DataFrame(recs)


def get_bearing_features(bearing_id: str) -> pd.DataFrame:
    """Chronological physical feature series for one bearing (timestamp column, UTC), recorded plus live."""
    table = load_feature_table()
    base = table.loc[bearing_id].reset_index() if bearing_id in table.index.get_level_values(0) else pd.DataFrame()
    live = live_features(bearing_id)
    if not live.empty:
        if not base.empty:
            live = live[~live["timestamp"].isin(set(base["timestamp"]))]
        base = pd.concat([base, live], ignore_index=True) if not base.empty else live
    if base.empty:
        return base
    return base.sort_values("timestamp").reset_index(drop=True)


@lru_cache(maxsize=8)
def get_healthy_baseline(bearing_id: str) -> Dict[str, Dict[str, float]]:
    """Mean/std of physical features over the bearing's TRAIN split (first 30%, assumed healthy)."""
    table = load_feature_table()
    if bearing_id not in table.index.get_level_values(0):
        return {}
    df = table.loc[bearing_id]
    if "split" in df.columns and (df["split"] == "train").any():
        df = df[df["split"] == "train"]
    return {
        c: {"mean": float(df[c].mean()), "std": float(df[c].std(ddof=1) or 1e-9)}
        for c in ("rms", "kurtosis", "peak_to_peak")
        if c in df.columns
    }
