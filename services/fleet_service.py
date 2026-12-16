"""
Fleet and telemetry read models for the web frontend and the REST API.

No UI code lives here. Every function takes a `demo` flag:
  * PostgreSQL reachable  -> real data, source "postgresql" (the flag is ignored),
  * PostgreSQL down, demo -> the predictions CSV, source "demo_csv",
  * PostgreSQL down       -> BackendUnavailable (the API turns it into a 503).
The source is returned with every payload so the UI can label demo data.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from services.iso_estimator import SIGNAL_LOSS_RMS_G

SOURCE_DB = "postgresql"
SOURCE_DEMO = "demo_csv"


class BackendUnavailable(RuntimeError):
    """PostgreSQL is down and demo data was not requested."""


def db_ok() -> bool:
    from services.db_service import check_database_health

    try:
        return bool(check_database_health()["ok"])
    except Exception:  # pragma: no cover - depends on environment
        return False


def get_backend(demo: bool = False) -> Tuple[Any, str]:
    """Return (backend module, source label)."""
    if db_ok():
        from services import db_service

        return db_service, SOURCE_DB
    if demo:
        from services import demo_data_service

        return demo_data_service, SOURCE_DEMO
    raise BackendUnavailable("PostgreSQL is unreachable. Start it, or request demo data with ?demo=1.")


def _f(x: Any) -> Optional[float]:
    """JSON-safe float (NaN and inf become None)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _iso(ts: Any) -> Optional[str]:
    if ts is None or (isinstance(ts, float) and math.isnan(ts)):
        return None
    t = pd.Timestamp(ts)
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    return t.isoformat()


def _utc(ts: Any) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def _series(bearing_id: str, demo: bool) -> Tuple[pd.DataFrame, str]:
    backend, source = get_backend(demo)
    df = backend.get_telemetry_series(bearing_id=bearing_id)
    if df is None or df.empty:
        return pd.DataFrame(), source
    df = df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    if "clipping_flag" not in df.columns:
        df["clipping_flag"] = (df["max_value"] >= 4.99) | (df["min_value"] <= -4.99)
    return df.sort_values("timestamp").reset_index(drop=True), source


def bearing_ids(demo: bool = False) -> List[str]:
    backend, _ = get_backend(demo)
    return list(backend.get_bearing_ids())


@lru_cache(maxsize=32)
def _bearing_status_cached(bearing_id: str, source: str) -> Dict[str, Any]:
    from risk.risk_engine import assess_bearing_risk
    from services.history_service import derive_fault_episodes
    from services.iso_estimator import estimate_for_snapshot

    series, _ = _series(bearing_id, demo=(source == SOURCE_DEMO))
    if series.empty:
        return {"bearing_id": bearing_id, "windows": 0}
    valid = series[series["rms"] >= SIGNAL_LOSS_RMS_G]
    last_valid = valid.iloc[-1] if not valid.empty else series.iloc[-1]
    ts = pd.Timestamp(last_valid["timestamp"]).isoformat()
    risk = assess_bearing_risk(bearing_id, ts)
    iso = estimate_for_snapshot(bearing_id, ts)
    episodes, _ = derive_fault_episodes(series, bearing_id)
    signal_lost = series["rms"] < SIGNAL_LOSS_RMS_G
    tail = 0
    for lost in reversed(signal_lost.tolist()):
        if not lost:
            break
        tail += 1
    above = series["anomaly_status"] == "POTENTIAL_ANOMALY"
    return {
        "bearing_id": bearing_id,
        "assessed_at": _iso(ts),
        "risk_score": _f(risk.score),
        "risk_level": risk.level,
        "iso_zone": iso.zone,
        "velocity_mms": _f(iso.velocity_rms_mms),
        "reconstruction_error": _f(last_valid["reconstruction_error"]),
        "threshold": _f(last_valid["selected_threshold"]),
        "above_threshold": int(above.sum()),
        "windows": int(len(series)),
        "episodes": len(episodes),
        "episode_start": _iso(episodes[-1].start) if episodes else None,
        "clipping_events": int(series["clipping_flag"].astype(bool).sum()),
        "signal_lost_tail": tail,
        "last_timestamp": _iso(series["timestamp"].iloc[-1]),
    }


def bearing_status(bearing_id: str, demo: bool = False) -> Dict[str, Any]:
    _, source = get_backend(demo)
    return dict(_bearing_status_cached(bearing_id, source))


def fleet_overview(demo: bool = False, alerts: int = 15) -> Dict[str, Any]:
    backend, source = get_backend(demo)
    ids = list(backend.get_bearing_ids())
    statuses = [bearing_status(b, demo) for b in ids]
    summary = backend.get_fleet_summary() or {}
    recent = backend.get_recent_alerts(limit=alerts)
    alert_rows = []
    if recent is not None and not recent.empty:
        for r in recent.to_dict(orient="records"):
            thr = _f(r.get("selected_threshold")) or 0.0
            err = _f(r.get("reconstruction_error")) or 0.0
            alert_rows.append({
                "timestamp": _iso(r.get("timestamp")), "bearing_id": r.get("bearing_id"),
                "reconstruction_error": err, "threshold": thr,
                "ratio": _f(err / thr) if thr else None,
                "rms": _f(r.get("rms")), "clipping": bool(r.get("clipping_flag", False)),
                "signal_lost": (_f(r.get("rms")) or 0.0) < SIGNAL_LOSS_RMS_G,
            })
    episodes = sum(s.get("episodes", 0) for s in statuses)
    return {
        "source": source,
        "bearings": statuses,
        "kpis": {
            "bearings": len(ids),
            "high_or_critical": sum(1 for s in statuses if s.get("risk_level") in ("HIGH", "CRITICAL")),
            "snapshots": int(summary.get("total_telemetry_points", sum(s.get("windows", 0) for s in statuses))),
            "above_threshold": int(summary.get("flagged_anomalies", sum(s.get("above_threshold", 0) for s in statuses))),
            "clipping_events": int(summary.get("clipping_events", sum(s.get("clipping_events", 0) for s in statuses))),
            "fault_episodes": episodes,
        },
        "latest_alarms": alert_rows,
    }


def machine(demo: bool = False) -> Dict[str, Any]:
    backend, source = get_backend(demo)
    h = backend.get_machine_hierarchy() or {}
    return {"source": source, **h}


def telemetry_series(bearing_id: str, demo: bool = False, start: Optional[str] = None,
                     end: Optional[str] = None, step: int = 1) -> Dict[str, Any]:
    df, source = _series(bearing_id, demo)
    if df.empty:
        return {"source": source, "bearing_id": bearing_id, "threshold": None, "points": []}
    if start:
        df = df[df["timestamp"] >= _utc(start)]
    if end:
        df = df[df["timestamp"] <= _utc(end)]
    df = df.reset_index(drop=True)
    if step > 1 and len(df):
        keep = (df.index % step == 0) | (df["anomaly_status"] == "POTENTIAL_ANOMALY") | df["clipping_flag"].astype(bool)
        keep.iloc[-1] = True
        df = df[keep]
    pts = [{
        "timestamp": _iso(r["timestamp"]),
        "error": _f(r["reconstruction_error"]),
        "anomaly": r["anomaly_status"] == "POTENTIAL_ANOMALY",
        "clipping": bool(r["clipping_flag"]),
        "signal_lost": (_f(r["rms"]) or 0.0) < SIGNAL_LOSS_RMS_G,
        "split": r.get("split"),
        "rms": _f(r["rms"]), "peak_to_peak": _f(r["peak_to_peak"]), "kurtosis": _f(r["kurtosis"]),
    } for r in df.to_dict(orient="records")]
    first_test = next((p["timestamp"] for p in pts if p["split"] == "test"), None)
    return {
        "source": source, "bearing_id": bearing_id,
        "threshold": _f(df["selected_threshold"].iloc[0]) if len(df) else None,
        "test_split_start": first_test,
        "points": pts,
    }


def snapshot(bearing_id: str, timestamp: str, demo: bool = False) -> Optional[Dict[str, Any]]:
    """One snapshot with per-feature reconstruction error and the physical reading."""
    df, source = _series(bearing_id, demo)
    if df.empty:
        return None
    ts = _utc(timestamp)
    hit = df[(df["timestamp"] - ts).abs() <= pd.Timedelta(seconds=60)]
    if hit.empty:
        return None
    r = hit.iloc[0]
    thr = _f(r["selected_threshold"]) or 0.0
    err = _f(r["reconstruction_error"]) or 0.0
    rms = _f(r["rms"]) or 0.0
    kurt = _f(r["kurtosis"])
    return {
        "source": source, "bearing_id": bearing_id, "timestamp": _iso(r["timestamp"]),
        "reconstruction_error": err, "threshold": thr, "ratio": _f(err / thr) if thr else None,
        "anomaly": r["anomaly_status"] == "POTENTIAL_ANOMALY",
        "clipping": bool(r["clipping_flag"]), "signal_lost": rms < SIGNAL_LOSS_RMS_G,
        "feature_errors": {
            "kurtosis": _f(r.get("error_kurtosis")), "rms": _f(r.get("error_rms")),
            "peak_to_peak": _f(r.get("error_peak_to_peak")),
        },
        "reading": {
            "rms_g": rms, "kurtosis_excess": kurt, "kurtosis_pearson": _f(kurt + 3) if kurt is not None else None,
            "peak_to_peak_g": _f(r["peak_to_peak"]), "min_v": _f(r["min_value"]), "max_v": _f(r["max_value"]),
            "split": r.get("split"),
        },
    }


def risk_trend_points(bearing_id: str, demo: bool = False, step: int = 6) -> Dict[str, Any]:
    from risk.risk_engine import risk_trend

    df, source = _series(bearing_id, demo)
    if df.empty:
        return {"source": source, "bearing_id": bearing_id, "points": [], "level_counts": {}}
    tr = risk_trend(bearing_id, step=max(1, step), series=df)
    factor_cols = [c for c in tr.columns if c not in ("timestamp", "score", "level", "data_quality")]
    pts = [{"timestamp": _iso(r["timestamp"]), "score": _f(r["score"]), "level": r["level"],
            "data_quality": r["data_quality"], "factors": {c: _f(r[c]) for c in factor_cols}}
           for r in tr.to_dict(orient="records")]
    return {"source": source, "bearing_id": bearing_id, "step": step, "points": pts,
            "level_counts": tr["level"].value_counts().to_dict()}


def iso_timeline(bearing_id: str, machine_group: int = 2, basis: str = "bpfo") -> Dict[str, Any]:
    """Estimated velocity per snapshot from the feature store (acceleration RMS)."""
    from services.feature_store import get_bearing_features
    from services.iso_estimator import ISO_BOUNDARIES_MMS, accel_g_to_velocity_mms, classify_velocity, reference_frequency

    series = get_bearing_features(bearing_id)
    f_ref, f_label = reference_frequency(basis)
    k = accel_g_to_velocity_mms(1.0, f_ref)
    pts = []
    for r in series.to_dict(orient="records"):
        rms = _f(r["rms"]) or 0.0
        lost = rms < SIGNAL_LOSS_RMS_G
        v = None if lost else _f(k * rms)
        pts.append({"timestamp": _iso(r["timestamp"]), "rms_g": rms, "velocity_mms": v,
                    "zone": None if v is None else classify_velocity(v, machine_group)["zone"],
                    "signal_lost": lost})
    bounds = ISO_BOUNDARIES_MMS.get(machine_group, ISO_BOUNDARIES_MMS[2])
    return {"bearing_id": bearing_id, "machine_group": machine_group, "basis": basis,
            "reference_frequency_hz": _f(f_ref), "reference_basis": f_label,
            "boundaries_mms": bounds, "points": pts}
