"""
Read-only API over the industrial demonstration facility (services/industrial/).

  GET /industrial/facility                    factory, three machines with status, active alerts, maintenance
  GET /industrial/machines/{machine_id}       components, sensors (latest reading, limits, provenance), alerts,
                                              historical events and maintenance records of one machine
  GET /industrial/sensors/{sensor_id}/series  every reading of one sensor with its status (`step` thins NORMAL rows)

Every payload carries `source` ("postgresql", or "demo_definition" with ?demo=1 while the database is
down) and `disclaimer`; every sensor carries `origin` ("real_public_dataset" or "synthetic"). The facility
is a demonstration and is not connected to equipment. Technicians see only their assigned components.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query

from auth.deps import Principal, require
from auth.permissions import P
from services.industrial import service

router = APIRouter(prefix="/industrial", tags=["industrial"])
ID_RE = re.compile(r"^[A-Z0-9-]{1,100}$")


def _scope(user: Principal):
    return user.can_see if user.scoped else None


def _not_seeded(exc: service.NotSeeded):
    return HTTPException(status_code=404, detail=str(exc))


@router.get("/facility")
def facility(demo: bool = False, user: Principal = Depends(require(P.FLEET_READ))):
    try:
        return service.facility(demo=demo, can_see=_scope(user))
    except service.NotSeeded as exc:
        raise _not_seeded(exc)


@router.get("/machines/{machine_id}")
def machine(machine_id: str, demo: bool = False, user: Principal = Depends(require(P.FLEET_READ))):
    if not ID_RE.match(machine_id):
        raise HTTPException(status_code=404, detail="Unknown machine.")
    try:
        out = service.machine_detail(machine_id, demo=demo, can_see=_scope(user))
    except service.NotSeeded as exc:
        raise _not_seeded(exc)
    if out is None:
        raise HTTPException(status_code=404, detail=f"No machine '{machine_id}' in the demonstration facility.")
    return out


@router.get("/sensors/{sensor_id}/series")
def sensor_series(sensor_id: str, demo: bool = False, step: int = Query(1, ge=1, le=100),
                  user: Principal = Depends(require(P.TELEMETRY_READ))):
    if not ID_RE.match(sensor_id):
        raise HTTPException(status_code=404, detail="Unknown sensor.")
    try:
        out = service.sensor_series(sensor_id, demo=demo, step=step, can_see=_scope(user))
    except service.NotSeeded as exc:
        raise _not_seeded(exc)
    if out is None:
        raise HTTPException(status_code=404, detail=f"No sensor '{sensor_id}' in the demonstration facility.")
    return out
