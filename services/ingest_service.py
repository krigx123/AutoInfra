"""
AutoInfra: live data ingestion.

Takes new vibration data, scores it with the frozen shared autoencoder and stores it in
PostgreSQL exactly like the original pipeline, so every page, the risk engine, the reports and the
notifications see it. Two input formats:

1. A raw IMS snapshot file: whitespace-separated ASCII, one row per sample, one column per channel
   (the NASA IMS format, 20,480 rows at 20 kHz). The filename carries the timestamp
   (YYYY.MM.DD.HH.MM.SS) unless one is given. Four columns map to BRG-01..04 (2nd/3rd test);
   eight columns (1st test, x and y per bearing) use the x channel of each bearing.
2. A feature CSV: one row per bearing and snapshot with timestamp, bearing_id, rms, kurtosis
   (excess), peak_to_peak and optionally mean, std_dev, min_value, max_value.

Features are computed with the same formulas as spark/feature_engineering.py (population variance,
excess kurtosis). Each bearing is scaled with its own frozen RobustScaler and scored by the shared
model; the threshold is the stored validation Q99. Inserts are idempotent: a snapshot that is
already stored is skipped, never overwritten.
"""
from __future__ import annotations

import io
import json
import logging
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

import numpy as np
import pandas as pd

logger = logging.getLogger("AutoInfra.Ingest")

ROOT = Path(__file__).resolve().parent.parent
SCALERS = ROOT / "data" / "processed" / "bearing_scalers.joblib"
THRESHOLDS = ROOT / "outputs" / "predictions" / "threshold_definitions.json"
MODEL_VERSION = "ae_shared_v1.0"
MACHINE_ID = "IMS-RIG-01"
BEARINGS = ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]
SENSORS = {b: f"S-00{i + 1}" for i, b in enumerate(BEARINGS)}
FEATURES = ["rms", "kurtosis", "peak_to_peak"]
CLIP_V = 4.99
MAX_UPLOAD_ROWS = 200_000
TS_PATTERN = re.compile(r"(\d{4})\.(\d{2})\.(\d{2})\.(\d{2})\.(\d{2})\.(\d{2})")


class IngestError(ValueError):
    """The upload cannot be read or scored; the message says why and what to send instead."""


@dataclass
class ScoredSnapshot:
    bearing_id: str
    timestamp: str
    reconstruction_error: float
    threshold: float
    ratio: float
    anomaly_status: str
    clipping_flag: bool
    feature_errors: Dict[str, float]
    telemetry: Dict[str, float]
    stored: bool = False
    note: Optional[str] = None


@dataclass
class IngestResult:
    batch_id: str
    source: str
    filename: Optional[str]
    snapshots: List[ScoredSnapshot] = field(default_factory=list)
    inserted: int = 0
    skipped_existing: int = 0
    flagged: int = 0
    warnings: List[str] = field(default_factory=list)
    notifications: List[Dict[str, Any]] = field(default_factory=list)
    dry_run: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- features

def compute_features(signal: Sequence[float]) -> Dict[str, float]:
    """Same formulas as spark/feature_engineering.py: population variance, excess kurtosis."""
    x = np.asarray(signal, dtype=np.float64)
    if x.size == 0:
        raise IngestError("A channel has no samples.")
    mean = float(x.mean())
    variance = float(((x - mean) ** 2).mean())
    kurt = float(((x - mean) ** 4).mean() / variance**2 - 3.0) if variance > 0 else 0.0
    return {
        "mean": mean,
        "std_dev": variance**0.5,
        "rms": float(np.sqrt((x * x).mean())),
        "min_value": float(x.min()),
        "max_value": float(x.max()),
        "peak_to_peak": float(x.max() - x.min()),
        "kurtosis": kurt,
        "samples_count": int(x.size),
    }


def timestamp_from_filename(name: str) -> Optional[datetime]:
    m = TS_PATTERN.search(name or "")
    if not m:
        return None
    return datetime(*map(int, m.groups()), tzinfo=timezone.utc)


def _utc(ts: Any) -> datetime:
    t = pd.Timestamp(ts)
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    return t.to_pydatetime()


def parse_raw_snapshot(content: bytes, filename: str = "", timestamp: Optional[str] = None) -> List[Dict[str, Any]]:
    """Raw IMS file -> one feature row per bearing."""
    ts = _utc(timestamp) if timestamp else timestamp_from_filename(filename)
    if ts is None:
        raise IngestError("No timestamp: name the file like 2004.02.19.06.22.39 (the IMS format) or pass a timestamp.")
    try:
        arr = np.loadtxt(io.BytesIO(content), dtype=np.float64, ndmin=2)
    except ValueError as exc:
        raise IngestError(f"Could not read the file as numbers: {exc}") from exc
    if arr.shape[0] > MAX_UPLOAD_ROWS:
        raise IngestError(f"The file has {arr.shape[0]:,} rows; the limit is {MAX_UPLOAD_ROWS:,}.")
    if arr.shape[0] < 1024:
        raise IngestError(f"The file has only {arr.shape[0]} samples; a snapshot needs at least 1,024 (IMS files have 20,480).")
    cols = arr.shape[1]
    if cols == 4:
        channels = [0, 1, 2, 3]
    elif cols == 8:
        channels = [0, 2, 4, 6]
    else:
        raise IngestError(f"Expected 4 columns (one per bearing) or 8 (x and y per bearing); found {cols}.")
    rows = []
    for bearing, ch in zip(BEARINGS, channels):
        feats = compute_features(arr[:, ch])
        rows.append({"timestamp": ts, "bearing_id": bearing, "channel": ch + 1, **feats})
    return rows


def parse_feature_csv(content: bytes) -> List[Dict[str, Any]]:
    try:
        df = pd.read_csv(io.BytesIO(content))
    except Exception as exc:
        raise IngestError(f"Could not read the CSV: {exc}") from exc
    df.columns = [c.strip().lower() for c in df.columns]
    if "bearing_id" not in df.columns and "bearing" in df.columns:
        df = df.rename(columns={"bearing": "bearing_id"})
    missing = [c for c in ("timestamp", "bearing_id", *FEATURES) if c not in df.columns]
    if missing:
        raise IngestError(f"The CSV is missing columns: {', '.join(missing)}. Needed: timestamp, bearing_id, rms, kurtosis, peak_to_peak.")
    if len(df) > 10_000:
        raise IngestError(f"The CSV has {len(df):,} rows; the limit is 10,000 per upload.")
    rows = []
    for r in df.to_dict(orient="records"):
        b = str(r["bearing_id"]).strip().upper()
        if b not in BEARINGS:
            raise IngestError(f"Unknown bearing {r['bearing_id']!r}; use one of {', '.join(BEARINGS)}.")
        vals = {k: float(r[k]) for k in ("rms", "kurtosis", "peak_to_peak", "mean", "std_dev", "min_value", "max_value") if k in r and pd.notna(r[k])}
        if any(not np.isfinite(vals[k]) for k in FEATURES):
            raise IngestError(f"Row for {b} at {r['timestamp']} has a missing or non-numeric feature.")
        rows.append({"timestamp": _utc(r["timestamp"]), "bearing_id": b, **vals})
    return rows


# --------------------------------------------------------------------------- scoring

@lru_cache(maxsize=1)
def _model_bundle():
    import joblib
    import torch  # noqa: F401  (imported for its side effect of loading torch once)

    from ml.reproduce_checkpoint import SHARED, load_shared

    if not SHARED.exists():
        raise IngestError("The model checkpoint is missing. Run: python -m ml.reproduce_checkpoint")
    scalers = joblib.load(SCALERS)
    thr = json.loads(THRESHOLDS.read_text(encoding="utf-8"))["shared_pooled"]["quantile_99.0"]
    return load_shared(SHARED), scalers, float(thr)


def score_rows(rows: Iterable[Dict[str, Any]]) -> List[ScoredSnapshot]:
    import torch

    model, scalers, threshold = _model_bundle()
    out = []
    for r in rows:
        scaler = scalers[r["bearing_id"]]
        x = pd.DataFrame([[r[f] for f in FEATURES]], columns=FEATURES)
        xs = scaler.transform(x).astype(np.float32)
        with torch.no_grad():
            recon, _ = model(torch.from_numpy(xs))
        sq = (xs - recon.numpy()) ** 2
        err = float(sq.mean())
        mx, mn = r.get("max_value"), r.get("min_value")
        clipping = bool((mx is not None and mx >= CLIP_V) or (mn is not None and mn <= -CLIP_V))
        telemetry = {k: float(r[k]) for k in ("rms", "kurtosis", "peak_to_peak", "mean", "std_dev", "min_value", "max_value") if r.get(k) is not None}
        telemetry["split"] = "live"
        out.append(ScoredSnapshot(
            bearing_id=r["bearing_id"],
            timestamp=pd.Timestamp(r["timestamp"]).isoformat(),
            reconstruction_error=err,
            threshold=threshold,
            ratio=err / threshold,
            anomaly_status="POTENTIAL_ANOMALY" if err > threshold else "NORMAL",
            clipping_flag=clipping,
            feature_errors={f: float(sq[0, i]) for i, f in enumerate(FEATURES)},
            telemetry=telemetry,
        ))
    return out


# --------------------------------------------------------------------------- storage

def _store(snapshots: List[ScoredSnapshot], batch_id: str, source: str) -> tuple[int, int]:
    from sqlalchemy.dialects.postgresql import insert

    from database.connection import get_session
    from database.models.models import AnomalyEvent

    inserted = skipped = 0
    with get_session() as session:
        for s in snapshots:
            ts = _utc(s.timestamp)
            stmt = insert(AnomalyEvent).values(
                event_id=uuid.uuid5(uuid.NAMESPACE_URL, f"autoinfra:{MACHINE_ID}:{s.bearing_id}:{ts.isoformat()}:{MODEL_VERSION}"),
                machine_id=MACHINE_ID,
                component_id=s.bearing_id,
                sensor_id=SENSORS[s.bearing_id],
                event_timestamp=ts,
                reconstruction_error=s.reconstruction_error,
                anomaly_threshold=s.threshold,
                anomaly_status=s.anomaly_status,
                clipping_flag=s.clipping_flag,
                model_version=MODEL_VERSION,
                feature_errors={**s.feature_errors, "telemetry": s.telemetry, "ingest": {"batch_id": batch_id, "source": source}},
            ).on_conflict_do_nothing(constraint="unique_anomaly_event")
            n = int(session.execute(stmt).rowcount or 0)
            s.stored = n == 1
            if n:
                inserted += 1
            else:
                skipped += 1
                s.note = "Already stored for this bearing and time; kept the existing reading."
        session.commit()
    return inserted, skipped


def invalidate_caches() -> None:
    """Drop in-process caches so the new snapshots show up on the next request."""
    from services import fleet_service

    fleet_service._bearing_status_cached.cache_clear()
    from services import fleet_context

    fleet_context.invalidate()


def ingest(rows: List[Dict[str, Any]], source: str, filename: Optional[str] = None, dry_run: bool = False) -> IngestResult:
    """Score rows and (unless dry_run) store them, record the batch, and raise notifications."""
    if not rows:
        raise IngestError("Nothing to ingest: the upload has no rows.")
    result = IngestResult(batch_id=str(uuid.uuid4()), source=source, filename=filename, dry_run=dry_run)
    result.snapshots = score_rows(rows)
    result.flagged = sum(s.anomaly_status == "POTENTIAL_ANOMALY" for s in result.snapshots)
    lost = [s for s in result.snapshots if s.telemetry.get("rms", 1.0) < 0.01]
    if lost:
        result.warnings.append(f"{len(lost)} reading(s) have RMS under 0.01 g: the sensor may have lost signal.")
    if any(s.clipping_flag for s in result.snapshots):
        result.warnings.append("The signal hit the ±5 V limit: the true vibration is higher than recorded.")
    if dry_run:
        return result
    result.inserted, result.skipped_existing = _store(result.snapshots, result.batch_id, source)
    _record_batch(result)
    invalidate_caches()
    try:
        from services.notification_service import evaluate_new_snapshots

        result.notifications = evaluate_new_snapshots([s for s in result.snapshots if s.stored])
    except Exception as exc:  # notifications must never block ingestion
        logger.warning("Notification evaluation failed: %s", exc)
        result.warnings.append(f"Stored, but notifications could not be evaluated: {exc}")
    return result


def _record_batch(result: IngestResult) -> None:
    from database.connection import get_session
    from database.models.models import IngestBatch

    with get_session() as session:
        session.add(IngestBatch(
            batch_id=uuid.UUID(result.batch_id), source=result.source, filename=result.filename,
            rows_received=len(result.snapshots), rows_inserted=result.inserted,
            rows_skipped=result.skipped_existing, rows_flagged=result.flagged,
            warnings=result.warnings,
        ))
        session.commit()


def list_batches(limit: int = 20) -> List[Dict[str, Any]]:
    from sqlalchemy import desc, select

    from database.connection import get_session
    from database.models.models import IngestBatch

    with get_session() as session:
        rows = session.scalars(select(IngestBatch).order_by(desc(IngestBatch.created_at)).limit(limit)).all()
        return [{
            "batch_id": str(b.batch_id), "source": b.source, "filename": b.filename,
            "rows_received": b.rows_received, "rows_inserted": b.rows_inserted,
            "rows_skipped": b.rows_skipped, "rows_flagged": b.rows_flagged,
            "warnings": b.warnings or [], "created_at": b.created_at.isoformat() if b.created_at else None,
        } for b in rows]


def ingest_raw(content: bytes, filename: str, timestamp: Optional[str] = None, dry_run: bool = False) -> IngestResult:
    return ingest(parse_raw_snapshot(content, filename, timestamp), "raw_snapshot", filename, dry_run)


def ingest_feature_csv(content: bytes, filename: str = "", dry_run: bool = False) -> IngestResult:
    return ingest(parse_feature_csv(content), "feature_csv", filename, dry_run)
