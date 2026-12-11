"""
AutoInfra: Asset History Service
================================

Historical knowledge for a bearing, built ONLY from recorded data:

* **Fault episodes** are derived from the model's own POTENTIAL_ANOMALY events — no
  maintenance history is fabricated. An episode is a maximal run of anomalous windows
  (10-minute snapshots) in chronological order where short NORMAL gaps of at most
  `max_gap_windows` are bridged, and which contains at least `min_windows` anomalous
  windows. Shorter runs are reported as `isolated_alerts`.
* **Maintenance records** are whatever technicians have signed off in PostgreSQL
  (`maintenance_records`); the table starts empty for the IMS dataset.

`get_asset_history(asset_id)` reads PostgreSQL; if it is unreachable it falls back to the
shared predictions CSV and says so in `source`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

logger = logging.getLogger("AutoInfra.HistoryService")

BASE_DIR = Path(__file__).resolve().parent.parent
PREDICTIONS_CSV = BASE_DIR / "outputs" / "predictions" / "anomaly_predictions_shared.csv"

EPISODE_DEFAULTS = {"min_windows": 3, "max_gap_windows": 1}


@dataclass(frozen=True)
class FaultEpisode:
    episode_id: str
    component_id: str
    start: str
    end: str
    anomalous_windows: int
    span_windows: int
    duration_hours: float
    peak_reconstruction_error: float
    peak_timestamp: str
    mean_error_ratio: float
    clipping_windows: int


@dataclass(frozen=True)
class AssetHistory:
    asset_id: str
    source: str                                  # "postgresql" | "csv_fallback"
    total_windows: int
    anomalous_windows: int
    episodes: List[FaultEpisode]
    isolated_alerts: int
    maintenance_records: List[Dict[str, Any]] = field(default_factory=list)
    episode_rule: Dict[str, int] = field(default_factory=lambda: dict(EPISODE_DEFAULTS))
    first_timestamp: Optional[str] = None
    last_timestamp: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def derive_fault_episodes(
    series: pd.DataFrame,
    component_id: str,
    min_windows: int = EPISODE_DEFAULTS["min_windows"],
    max_gap_windows: int = EPISODE_DEFAULTS["max_gap_windows"],
    until: Optional[pd.Timestamp] = None,
) -> tuple[List[FaultEpisode], int]:
    """
    Derive fault episodes from a chronological series with columns
    timestamp, anomaly_status, reconstruction_error, selected_threshold[, clipping_flag].
    Returns (episodes, isolated_alert_count).
    """
    if series is None or series.empty:
        return [], 0
    df = series.sort_values("timestamp").reset_index(drop=True)
    if until is not None:
        df = df[df["timestamp"] <= until].reset_index(drop=True)
    flags = (df["anomaly_status"] == "POTENTIAL_ANOMALY").to_numpy()
    if "clipping_flag" in df.columns:
        clip = df["clipping_flag"].fillna(False).astype(bool).to_numpy()
    else:
        clip = [False] * len(df)

    runs: List[tuple[int, int, int]] = []  # (start_idx, end_idx, anomalous_count)
    start = end = None
    count = gap = 0
    for i, f in enumerate(flags):
        if f:
            if start is None:
                start, count = i, 0
            end, gap = i, 0
            count += 1
        elif start is not None:
            gap += 1
            if gap > max_gap_windows:
                runs.append((start, end, count))
                start, count, gap = None, 0, 0
    if start is not None:
        runs.append((start, end, count))

    episodes: List[FaultEpisode] = []
    isolated = 0
    for s, e, n in runs:
        if n < min_windows:
            isolated += n
            continue
        seg = df.iloc[s : e + 1]
        anom = seg[seg["anomaly_status"] == "POTENTIAL_ANOMALY"]
        peak_idx = anom["reconstruction_error"].idxmax()
        ratio = anom["reconstruction_error"] / anom["selected_threshold"].clip(lower=1e-9)
        t0, t1 = pd.Timestamp(seg["timestamp"].iloc[0]), pd.Timestamp(seg["timestamp"].iloc[-1])
        episodes.append(
            FaultEpisode(
                episode_id=f"{component_id}-EP{len(episodes) + 1:02d}",
                component_id=component_id,
                start=t0.isoformat(),
                end=t1.isoformat(),
                anomalous_windows=int(n),
                span_windows=int(e - s + 1),
                duration_hours=round((t1 - t0).total_seconds() / 3600.0 + 10 / 60.0, 3),
                peak_reconstruction_error=float(df.loc[peak_idx, "reconstruction_error"]),
                peak_timestamp=pd.Timestamp(df.loc[peak_idx, "timestamp"]).isoformat(),
                mean_error_ratio=round(float(ratio.mean()), 3),
                clipping_windows=int(sum(clip[s : e + 1])),
            )
        )
    return episodes, isolated


def load_series(asset_id: str) -> tuple[pd.DataFrame, str]:
    """Chronological prediction series for a bearing from PostgreSQL, else the CSV (labelled)."""
    try:
        from services.db_service import check_database_health, get_telemetry_series

        if check_database_health()["ok"]:
            return get_telemetry_series(asset_id), "postgresql"
    except Exception as exc:  # pragma: no cover - depends on environment
        logger.warning("PostgreSQL unavailable for history (%s); using CSV fallback", exc)
    df = pd.read_csv(PREDICTIONS_CSV)
    df = df[df["bearing_id"] == asset_id].copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df["clipping_flag"] = (df["max_value"] >= 4.99) | (df["min_value"] <= -4.99)
    return df.sort_values("timestamp").reset_index(drop=True), "csv_fallback"


def _maintenance_records(asset_id: str, source: str) -> List[Dict[str, Any]]:
    if source != "postgresql":
        return []
    try:
        from sqlalchemy import desc, select

        from database.connection import get_session
        from database.models.models import MaintenanceRecord

        with get_session() as session:
            rows = session.scalars(
                select(MaintenanceRecord)
                .where(MaintenanceRecord.component_id == asset_id)
                .order_by(desc(MaintenanceRecord.performed_at))
            ).all()
            return [
                {
                    "maintenance_id": str(r.maintenance_id),
                    "machine_id": r.machine_id,
                    "component_id": r.component_id,
                    "maintenance_type": r.maintenance_type,
                    "description": r.description,
                    "performed_at": r.performed_at.isoformat() if r.performed_at else None,
                }
                for r in rows
            ]
    except Exception as exc:  # pragma: no cover
        logger.warning("Could not read maintenance_records: %s", exc)
        return []


def get_asset_history(asset_id: str, until: Optional[str] = None, **episode_kwargs) -> AssetHistory:
    """Anomaly episodes + maintenance records for a bearing (component) id."""
    series, source = load_series(asset_id)
    cutoff = pd.Timestamp(until) if until else None
    if cutoff is not None and cutoff.tzinfo is None:
        cutoff = cutoff.tz_localize("UTC")
    episodes, isolated = derive_fault_episodes(series, asset_id, until=cutoff, **episode_kwargs)
    view = series if cutoff is None else series[series["timestamp"] <= cutoff]
    rule = dict(EPISODE_DEFAULTS)
    rule.update({k: v for k, v in episode_kwargs.items() if k in rule})
    return AssetHistory(
        asset_id=asset_id,
        source=source,
        total_windows=int(len(view)),
        anomalous_windows=int((view["anomaly_status"] == "POTENTIAL_ANOMALY").sum()) if len(view) else 0,
        episodes=episodes,
        isolated_alerts=isolated,
        maintenance_records=_maintenance_records(asset_id, source),
        episode_rule=rule,
        first_timestamp=pd.Timestamp(view["timestamp"].iloc[0]).isoformat() if len(view) else None,
        last_timestamp=pd.Timestamp(view["timestamp"].iloc[-1]).isoformat() if len(view) else None,
    )
