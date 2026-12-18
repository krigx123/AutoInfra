"""
Read models for the industrial demonstration facility (API: api/industrial_router.py).

Hierarchy (factory -> machines -> components -> sensors, sensor mappings, maintenance records) is read
from PostgreSQL, where database/seed_industrial.py puts it. With the database down, `demo=True` serves
the same hierarchy from services/industrial/facility.py and labels it "demo_definition"; without
`demo`, BackendUnavailable is raised (the API answers 503), as for the rest of the app.

Readings come from outputs/industrial/telemetry.csv.gz (services/industrial/telemetry.py).

Status rules (no invented health score):
  * Synthetic sensor: a reading beyond its advisory limit is ADVISORY, beyond its alarm limit ALARM.
    The limits and their basis are part of the sensor definition. Alerts are simulated demonstrations.
  * Real (replayed) sensor: the saved AutoInfra model flag. A flagged snapshot is ADVISORY; a flagged
    snapshot inside a run of >= PERSISTENCE consecutive flags is ALARM (the persistent-alarm rule of the
    evaluation, outputs/generalization/runs/v1/manifest.json: persistence_windows). Signal loss is NO_SIGNAL.
  * An event is a run of >= PERSISTENCE consecutive non-normal samples within one recording; its severity
    is the worst sample. An active alert is an event still open at the sensor's last valid sample.
  * Component status = worst latest status of its sensors; machine status = worst component status.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from services.fleet_service import BackendUnavailable, db_ok
from services.industrial import facility as F
from services.industrial import telemetry as T

SOURCE_DB = "postgresql"
SOURCE_DEMO = "demo_definition"
PERSISTENCE = 3
SEVERITY = {"NO_SIGNAL": 0, "NORMAL": 1, "ADVISORY": 2, "ALARM": 3}

DISCLAIMER = (
    "Demonstration facility. It is not connected to physical equipment. Sensors marked synthetic carry "
    "generated telemetry and their alerts are simulated. Sensors marked real replay recorded observations "
    "from public bearing datasets: they are measurements of those test rigs, not of these machines. "
    "No sensor carries live telemetry."
)

ORIGIN_TEXT = {
    F.ORIGIN_REAL: "Real recorded observations from a public bearing dataset, replayed on this slot; scored by an AutoInfra model.",
    F.ORIGIN_SYNTHETIC: "Synthetic demonstration telemetry generated from documented assumptions; alerts are simulated.",
    F.ORIGIN_LIVE: "Live telemetry from connected equipment.",
}


class NotSeeded(LookupError):
    """PostgreSQL is up but the demonstration facility has not been seeded."""


def _f(x: Any) -> Optional[float]:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


# --------------------------------------------------------------------------------------------------
# Hierarchy
# --------------------------------------------------------------------------------------------------
def _hierarchy_from_definition() -> Dict[str, Any]:
    return {
        "factory": {"id": str(F.FACTORY_ID), "name": F.FACTORY_NAME, "location": F.FACTORY_LOCATION},
        "machines": [{"id": m.machine_id, "name": m.name, "type": m.machine_type} for m in F.MACHINES],
        "components": [{"id": c.component_id, "machine_id": c.machine_id, "name": c.name, "type": c.component_type}
                       for c in F.COMPONENTS],
        "sensors": [{"id": s.sensor_id, "component_id": s.component_id, "name": s.name, "type": s.db_sensor_type,
                     "unit": s.unit} for s in F.SENSORS],
        "maintenance": [{"maintenance_id": str(r.maintenance_id), "machine_id": r.machine_id,
                         "component_id": r.component_id, "maintenance_type": r.maintenance_type,
                         "description": r.description, "performed_at": r.performed_at} for r in F.MAINTENANCE],
    }


def _hierarchy_from_db() -> Dict[str, Any]:
    from sqlalchemy import desc, select

    from database.connection import get_session
    from database.models.models import Component, Factory, Machine, MaintenanceRecord, Sensor, SensorMapping

    with get_session() as s:
        fac = s.get(Factory, F.FACTORY_ID)
        if fac is None:
            raise NotSeeded("The demonstration facility is not in the database yet: run `python -m database.seed_industrial`.")
        machines = s.scalars(select(Machine).where(Machine.factory_id == F.FACTORY_ID).order_by(Machine.machine_id)).all()
        mids = [m.machine_id for m in machines]
        comps = s.scalars(select(Component).where(Component.machine_id.in_(mids)).order_by(Component.component_id)).all() if mids else []
        cids = [c.component_id for c in comps]
        maps = s.scalars(select(SensorMapping).where(SensorMapping.component_id.in_(cids))).all() if cids else []
        sensors = {x.sensor_id: x for x in s.scalars(select(Sensor).where(Sensor.sensor_id.in_([m.sensor_id for m in maps])))} if maps else {}
        maint = s.scalars(select(MaintenanceRecord).where(MaintenanceRecord.machine_id.in_(mids))
                          .order_by(desc(MaintenanceRecord.performed_at))).all() if mids else []
        return {
            "factory": {"id": str(fac.factory_id), "name": fac.factory_name, "location": fac.location},
            "machines": [{"id": m.machine_id, "name": m.machine_name, "type": m.machine_type} for m in machines],
            "components": [{"id": c.component_id, "machine_id": c.machine_id, "name": c.component_name,
                            "type": c.component_type} for c in comps],
            "sensors": [{"id": m.sensor_id, "component_id": m.component_id, "name": sensors[m.sensor_id].sensor_name,
                         "type": sensors[m.sensor_id].sensor_type, "unit": sensors[m.sensor_id].unit}
                        for m in sorted(maps, key=lambda m: m.sensor_id) if m.sensor_id in sensors],
            "maintenance": [{"maintenance_id": str(r.maintenance_id), "machine_id": r.machine_id,
                             "component_id": r.component_id, "maintenance_type": r.maintenance_type,
                             "description": r.description,
                             "performed_at": r.performed_at.isoformat() if r.performed_at else None} for r in maint],
        }


def hierarchy(demo: bool = False) -> tuple[Dict[str, Any], str]:
    if db_ok():
        return _hierarchy_from_db(), SOURCE_DB
    if demo:
        return _hierarchy_from_definition(), SOURCE_DEMO
    raise BackendUnavailable("PostgreSQL is unreachable. Start it, or request demo data with ?demo=1.")


# --------------------------------------------------------------------------------------------------
# Status
# --------------------------------------------------------------------------------------------------
def _runs(mask: np.ndarray, segments: np.ndarray) -> np.ndarray:
    """Length of the run of True values (within one segment) that each position belongs to; 0 where False."""
    n = len(mask)
    out = np.zeros(n, dtype=int)
    i = 0
    while i < n:
        if not mask[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and mask[j + 1] and segments[j + 1] == segments[i]:
            j += 1
        out[i:j + 1] = j - i + 1
        i = j + 1
    return out


def evaluate(sensor: F.SensorDef, df: pd.DataFrame) -> pd.DataFrame:
    """Add a per-sample `status` column (see the module docstring)."""
    df = df.copy()
    seg = df["segment"].to_numpy()
    if sensor.origin == F.ORIGIN_SYNTHETIC:
        lim = sensor.limits
        v = df["value"].to_numpy(dtype=float)
        if lim.direction == "high":
            alarm, adv = v >= lim.alarm, v >= lim.advisory
        else:
            alarm, adv = v <= lim.alarm, v <= lim.advisory
        status = np.where(alarm, "ALARM", np.where(adv, "ADVISORY", "NORMAL"))
    else:
        flag = df["model_flag"].fillna(False).to_numpy(dtype=bool) & ~df["signal_loss"].to_numpy(dtype=bool)
        run = _runs(flag, seg)
        status = np.where(run >= PERSISTENCE, "ALARM", np.where(flag, "ADVISORY", "NORMAL"))
        status = np.where(df["signal_loss"].to_numpy(dtype=bool), "NO_SIGNAL", status)
    df["status"] = status
    return df


def _when(row: pd.Series) -> Dict[str, Any]:
    return {"seq": int(row["seq"]), "timestamp": row["timestamp"] or None, "elapsed_h": _f(row["elapsed_h"]),
            "segment": row["segment"]}


def events(sensor: F.SensorDef, df: pd.DataFrame) -> List[Dict[str, Any]]:
    """Persistent non-normal episodes, oldest first."""
    abnormal = df["status"].isin(["ADVISORY", "ALARM"]).to_numpy()
    run = _runs(abnormal, df["segment"].to_numpy())
    valid = df.index[df["status"] != "NO_SIGNAL"]
    last_valid = int(valid[-1]) if len(valid) else -1
    out: List[Dict[str, Any]] = []
    i, n = 0, len(df)
    comp = F.COMPONENT_BY_ID[sensor.component_id]
    while i < n:
        if run[i] < PERSISTENCE:
            i += max(1, run[i])
            continue
        j = i + run[i] - 1
        part = df.iloc[i:j + 1]
        worst = "ALARM" if (part["status"] == "ALARM").any() else "ADVISORY"
        key = "score" if sensor.origin == F.ORIGIN_REAL else "value"
        if sensor.origin == F.ORIGIN_SYNTHETIC and sensor.limits.direction == "low":
            peak = part.loc[part[key].idxmin()]
        else:
            peak = part.loc[part[key].idxmax()]
        # still open if it reaches the last valid sample (signal-loss samples after it do not close it)
        ongoing = j >= last_valid and (j == n - 1 or (df["status"].iloc[j + 1:] == "NO_SIGNAL").all())
        out.append({
            "event_id": f"{sensor.sensor_id}:{int(part['seq'].iloc[0])}",
            "machine_id": comp.machine_id, "component_id": comp.component_id, "sensor_id": sensor.sensor_id,
            "sensor_name": sensor.name, "origin": sensor.origin, "simulated": sensor.origin == F.ORIGIN_SYNTHETIC,
            "severity": worst, "samples": int(len(part)), "start": _when(part.iloc[0]), "end": _when(part.iloc[-1]),
            "ongoing": bool(ongoing), "peak_value": _f(peak["value"]), "unit": sensor.unit,
            "peak_score": _f(peak["score"]), "threshold": _f(peak["threshold"]),
            "label_detail": peak["label_detail"] or None,
            "rule": (f"model flag on >= {PERSISTENCE} consecutive snapshots" if sensor.origin == F.ORIGIN_REAL
                     else f"reading beyond the {('upper' if sensor.limits.direction == 'high' else 'lower')} limit on >= {PERSISTENCE} consecutive samples"),
        })
        i = j + 1
    return out


def _limits(sensor: F.SensorDef) -> Optional[Dict[str, Any]]:
    if not sensor.limits:
        return None
    lim = sensor.limits
    return {"advisory": lim.advisory, "alarm": lim.alarm, "direction": lim.direction, "basis": lim.basis}


def _real(sensor: F.SensorDef) -> Optional[Dict[str, Any]]:
    if not sensor.real:
        return None
    r = sensor.real
    return {"dataset": r.dataset, "dataset_family": r.dataset_family, "recording": r.recording, "label_kind": r.label_kind,
            "labels": r.labels, "rig": r.rig, "model": r.model, "threshold_rule": r.threshold_rule,
            "source_files": list(r.source_files), "time_axis": r.time_axis, "note": r.licence_note or None}


def _downsample(values: np.ndarray, n: int = 60) -> List[Optional[float]]:
    if len(values) <= n:
        return [_f(v) for v in values]
    idx = np.linspace(0, len(values) - 1, n).round().astype(int)
    return [_f(values[i]) for i in idx]


def sensor_summary(sensor: F.SensorDef, db_row: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    df = evaluate(sensor, T.sensor_frame(sensor.sensor_id))
    base = {
        "sensor_id": sensor.sensor_id, "component_id": sensor.component_id,
        "name": (db_row or {}).get("name") or sensor.name, "stored_type": (db_row or {}).get("type") or sensor.db_sensor_type,
        "instrument": sensor.sensor_type, "measurement": sensor.measurement, "unit": sensor.unit,
        "origin": sensor.origin, "origin_text": ORIGIN_TEXT[sensor.origin], "simulated_alerts": sensor.origin == F.ORIGIN_SYNTHETIC,
        "limits": _limits(sensor), "real_source": _real(sensor), "samples": int(len(df)),
        "score_kind": "reconstruction error (AutoInfra autoencoder)" if sensor.origin == F.ORIGIN_REAL else None,
    }
    if df.empty:
        return {**base, "status": "NO_SIGNAL", "latest": None, "signal_lost_tail": 0, "events": [], "sparkline": []}
    valid = df[df["status"] != "NO_SIGNAL"]
    tail = int(len(df) - (valid.index[-1] + 1)) if len(valid) else int(len(df))
    last = valid.iloc[-1] if len(valid) else df.iloc[-1]
    ev = events(sensor, df)
    return {
        **base,
        "status": str(last["status"]) if len(valid) else "NO_SIGNAL",
        "latest": {**_when(last), "value": _f(last["value"]), "score": _f(last["score"]), "threshold": _f(last["threshold"]),
                   "ratio": _f(last["score"] / last["threshold"]) if _f(last["score"]) is not None and _f(last["threshold"]) else None,
                   "label_detail": last["label_detail"] or None},
        "first": _when(df.iloc[0]), "last": _when(df.iloc[-1]),
        "signal_lost_tail": tail,
        "counts": {k: int((df["status"] == k).sum()) for k in SEVERITY},
        "events": ev,
        "sparkline": _downsample(df["value"].to_numpy(dtype=float)),
    }


def _worst(statuses: List[str]) -> str:
    live = [s for s in statuses if s != "NO_SIGNAL"]
    return max(live, key=SEVERITY.get) if live else "NO_SIGNAL"


def _machine_block(m: Dict[str, Any], h: Dict[str, Any], detail: bool) -> Dict[str, Any]:
    mdef = F.MACHINE_BY_ID.get(m["id"])
    comps = [c for c in h["components"] if c["machine_id"] == m["id"]]
    comp_ids = {c["id"] for c in comps}
    sensors_by_comp: Dict[str, List[Dict[str, Any]]] = {}
    unknown: List[str] = []
    for srow in (x for x in h["sensors"] if x["component_id"] in comp_ids):
        sdef = F.SENSOR_BY_ID.get(srow["id"])
        if sdef is None or sdef.component_id != srow["component_id"]:
            unknown.append(srow["id"])
            continue
        sensors_by_comp.setdefault(srow["component_id"], []).append(sensor_summary(sdef, srow))
    comp_out = []
    for c in comps:
        cdef = F.COMPONENT_BY_ID.get(c["id"])
        sens = sensors_by_comp.get(c["id"], [])
        block = {"component_id": c["id"], "name": c["name"], "type": c["type"], "role": cdef.role if cdef else None,
                 "status": _worst([s["status"] for s in sens]) if sens else "NO_SIGNAL",
                 "origins": sorted({s["origin"] for s in sens}), "sensor_count": len(sens),
                 "active_alerts": sum(1 for s in sens for e in s["events"] if e["ongoing"])}
        if detail:
            block["sensors"] = sens
        comp_out.append(block)
    speed = next((s for ss in sensors_by_comp.values() for s in ss if mdef and s["sensor_id"] == mdef.speed_sensor), None)
    speed_v = speed["latest"]["value"] if speed and speed["latest"] else None
    all_sens = [s for ss in sensors_by_comp.values() for s in ss]
    alerts = [e for s in all_sens for e in s["events"] if e["ongoing"]]
    return {
        "machine_id": m["id"], "name": m["name"], "type": m["type"],
        "duty": mdef.duty if mdef else None, "rated": mdef.rated if mdef else {},
        "status": _worst([c["status"] for c in comp_out]),
        "operating_state": {"running": bool(speed_v and speed_v > 0), "speed_rpm": speed_v,
                            "sensor_id": mdef.speed_sensor if mdef else None,
                            "simulated": bool(speed and speed["origin"] == F.ORIGIN_SYNTHETIC)},
        "component_status": {k: sum(1 for c in comp_out if c["status"] == k) for k in SEVERITY},
        "sensor_origins": {o: sum(1 for s in all_sens if s["origin"] == o) for o in F.ORIGINS},
        "active_alerts": len(alerts),
        "active_alerts_simulated": sum(1 for a in alerts if a["simulated"]),
        "components": comp_out,
        "unmapped_sensors": unknown,
        "_alerts": alerts,
        "_events": [e for s in all_sens for e in s["events"]],
    }


def _sort_alerts(alerts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(alerts, key=lambda a: (-SEVERITY[a["severity"]], a["machine_id"], a["sensor_id"]))


def facility(demo: bool = False, can_see=None) -> Dict[str, Any]:
    h, source = hierarchy(demo)
    if can_see is not None:
        h = _scope(h, can_see)
    machines = [_machine_block(m, h, detail=False) for m in h["machines"]]
    alerts = _sort_alerts([a for m in machines for a in m.pop("_alerts")])
    for m in machines:
        m.pop("_events")
    n_sensors = sum(sum(m["sensor_origins"].values()) for m in machines)
    return {
        "source": source, "disclaimer": DISCLAIMER, "factory": h["factory"],
        "origins": {o: {"sensors": sum(m["sensor_origins"][o] for m in machines), "description": ORIGIN_TEXT[o]} for o in F.ORIGINS},
        "kpis": {"machines": len(machines), "components": sum(len(m["components"]) for m in machines), "sensors": n_sensors,
                 "active_alerts": len(alerts), "active_alerts_simulated": sum(1 for a in alerts if a["simulated"]),
                 "active_alerts_real_replay": sum(1 for a in alerts if not a["simulated"])},
        "machines": machines,
        "active_alerts": alerts,
        "maintenance": h["maintenance"][:10],
        "telemetry": _manifest_summary(),
        "rules": _rules(),
    }


def machine_detail(machine_id: str, demo: bool = False, can_see=None) -> Optional[Dict[str, Any]]:
    h, source = hierarchy(demo)
    if can_see is not None:
        h = _scope(h, can_see)
    m = next((x for x in h["machines"] if x["id"] == machine_id), None)
    if m is None:
        return None
    block = _machine_block(m, h, detail=True)
    alerts = _sort_alerts(block.pop("_alerts"))
    history = sorted(block.pop("_events"), key=lambda e: (e["sensor_id"], e["start"]["seq"]))
    return {"source": source, "disclaimer": DISCLAIMER, "factory": h["factory"], **block,
            "active_alerts": alerts, "events": history,
            "maintenance": [r for r in h["maintenance"] if r["machine_id"] == machine_id],
            "telemetry": _manifest_summary(), "rules": _rules()}


def sensor_series(sensor_id: str, demo: bool = False, step: int = 1, can_see=None) -> Optional[Dict[str, Any]]:
    h, source = hierarchy(demo)
    if can_see is not None:
        h = _scope(h, can_see)
    row = next((s for s in h["sensors"] if s["id"] == sensor_id), None)
    sdef = F.SENSOR_BY_ID.get(sensor_id)
    if row is None or sdef is None:
        return None
    df = evaluate(sdef, T.sensor_frame(sensor_id))
    if step > 1 and len(df):
        keep = (df.index % step == 0) | (df["status"] != "NORMAL")
        keep.iloc[-1] = True
        df = df[keep]
    pts = [{"seq": int(r["seq"]), "timestamp": r["timestamp"] or None, "elapsed_h": _f(r["elapsed_h"]),
            "segment": r["segment"], "value": _f(r["value"]), "score": _f(r["score"]), "threshold": _f(r["threshold"]),
            "status": r["status"], "label": None if pd.isna(r["label"]) else int(r["label"]),
            "label_detail": r["label_detail"] or None}
           for r in df.to_dict(orient="records")]
    summ = sensor_summary(sdef, row)
    summ.pop("sparkline", None)
    return {"source": source, "disclaimer": DISCLAIMER, "machine_id": F.COMPONENT_BY_ID[sdef.component_id].machine_id,
            **summ, "step": step, "points": pts}


def _scope(h: Dict[str, Any], can_see) -> Dict[str, Any]:
    """Technicians see only the components assigned to them (auth/deps.py AssetScope)."""
    comps = [c for c in h["components"] if can_see(c["id"])]
    cids = {c["id"] for c in comps}
    mids = {c["machine_id"] for c in comps}
    return {**h, "machines": [m for m in h["machines"] if m["id"] in mids], "components": comps,
            "sensors": [s for s in h["sensors"] if s["component_id"] in cids],
            "maintenance": [r for r in h["maintenance"] if r["component_id"] in cids]}


def _manifest_summary() -> Dict[str, Any]:
    import json

    try:
        m = json.loads(T.MANIFEST_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"available": False}
    return {"available": True, "generator_version": m["generator_version"], "telemetry_sha256": m["telemetry_sha256"],
            "synthetic_start_utc": m["synthetic"]["start_utc"], "synthetic_hours": m["synthetic"]["hours"],
            "file": "outputs/industrial/telemetry.csv.gz", "manifest": "outputs/industrial/manifest.json",
            "documentation": "docs/INDUSTRIAL_DEMO.md"}


def _rules() -> Dict[str, str]:
    return {
        "synthetic": "ADVISORY beyond the advisory limit, ALARM beyond the alarm limit; limits and basis per sensor.",
        "real": f"ADVISORY = snapshot flagged by the AutoInfra model; ALARM = flagged on >= {PERSISTENCE} consecutive snapshots.",
        "event": f">= {PERSISTENCE} consecutive non-normal samples within one recording; active while open at the last valid sample.",
        "component": "Worst latest status of its sensors.",
        "machine": "Worst component status.",
        "not_claimed": "No remaining useful life or failure time is estimated: there is no ground truth for it here.",
    }
