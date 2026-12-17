"""
Industrial demonstration facility: hierarchy definition, telemetry labelling and provenance, status rules,
idempotent seeding and the /industrial API. Database tests are skipped when PostgreSQL is unreachable.
"""
from __future__ import annotations

import gzip
import io
import uuid

import numpy as np
import pandas as pd
import pytest

from api.main import app  # imported up front so conftest signs the API tests in as an administrator
from services.industrial import facility as F
from services.industrial import service as S
from services.industrial import telemetry as T


def _db() -> bool:
    try:
        from services.db_service import check_database_health

        return bool(check_database_health()["ok"])
    except Exception:
        return False


needs_db = pytest.mark.skipif(not _db(), reason="PostgreSQL unreachable")


# ------------------------------------------------------------------------------------------- hierarchy
def test_definition_is_consistent():
    F.validate()


def test_three_machines_with_several_components_and_sensors():
    assert [m.machine_id for m in F.MACHINES] == ["PMP-101", "MTR-201", "CMP-301"]
    for m in F.MACHINES:
        comps = F.components_of(m.machine_id)
        assert len(comps) >= 4, m.machine_id
        for c in comps:
            assert len(F.sensors_of(c.component_id)) >= 2, c.component_id
    names = {c.name for c in F.components_of("PMP-101")}
    assert {"Drive-end bearing", "Non-drive-end bearing", "Shaft", "Impeller", "Motor coupling"} <= names
    assert {"Rotor", "Stator"} <= {c.name for c in F.components_of("MTR-201")}
    assert {"Compressor stage", "Coupling", "Drive motor"} <= {c.name for c in F.components_of("CMP-301")}


def test_ids_are_unique_and_do_not_clash_with_the_ims_rig():
    ims = {"IMS-RIG-01", "BRG-01", "BRG-02", "BRG-03", "BRG-04", "S-001", "S-002", "S-003", "S-004"}
    ids = [m.machine_id for m in F.MACHINES] + [c.component_id for c in F.COMPONENTS] + [s.sensor_id for s in F.SENSORS]
    assert len(ids) == len(set(ids))
    assert not ims & set(ids)


def test_validate_rejects_a_sensor_on_an_unknown_component(monkeypatch):
    bad = F.SensorDef("X-1", "NOPE", "x", "x", "x", "x", F.ORIGIN_SYNTHETIC, limits=F.Limits(1, 2, "high", "x"))
    monkeypatch.setattr(F, "SENSORS", F.SENSORS + [bad])
    with pytest.raises(ValueError, match="unknown component"):
        F.validate()


def test_validate_rejects_unlabelled_maintenance(monkeypatch):
    bad = F.MaintenanceDef("k", "PMP-101", "PMP-101-IMP", "INSPECTION", "looks real", "2026-01-01T00:00:00+00:00")
    monkeypatch.setattr(F, "MAINTENANCE", F.MAINTENANCE + [bad])
    with pytest.raises(ValueError, match="labelled synthetic"):
        F.validate()


def test_stored_sensor_type_names_the_origin():
    for s in F.SENSORS:
        assert s.db_sensor_type.startswith("SYNTHETIC: " if s.origin == F.ORIGIN_SYNTHETIC else "REPLAYED PUBLIC DATASET: ")
        assert len(s.db_sensor_type) <= 100


# ------------------------------------------------------------------------------------------- telemetry
def test_built_file_is_reproducible():
    df = T.build_frame()
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(df.to_csv(index=False, float_format="%.10g", lineterminator="\n").encode())
    import hashlib
    import json

    manifest = json.loads(T.MANIFEST_PATH.read_text(encoding="utf-8"))
    assert hashlib.sha256(buf.getvalue()).hexdigest() == manifest["telemetry_sha256"]
    assert T.TELEMETRY_PATH.read_bytes() == buf.getvalue()


def test_every_sensor_has_rows_of_its_own_origin_only():
    df = T.load()
    for s in F.SENSORS:
        rows = df[df["sensor_id"] == s.sensor_id]
        assert len(rows) > 0, s.sensor_id
        assert set(rows["origin"]) == {s.origin}, s.sensor_id
    assert set(df["origin"]) == {F.ORIGIN_REAL, F.ORIGIN_SYNTHETIC}
    assert not (df["origin"] == F.ORIGIN_LIVE).any()


def test_synthetic_rows_carry_no_model_score_or_label():
    df = T.load()
    syn = df[df["origin"] == F.ORIGIN_SYNTHETIC]
    assert syn["score"].isna().all() and syn["threshold"].isna().all() and syn["label"].isna().all()
    assert syn["source_ref"].str.startswith("generator ").all()


def test_real_ims_rows_are_the_production_predictions_unaltered():
    src = pd.read_csv(T.ROOT / "outputs" / "predictions" / "anomaly_predictions_shared.csv")
    src = src[src["bearing_id"] == "BRG-01"].sort_values("timestamp").reset_index(drop=True)
    got = T.sensor_frame("PMP-101-VA-DE")
    assert len(got) == len(src) == 984
    np.testing.assert_allclose(got["value"], src["rms"], rtol=1e-9)
    np.testing.assert_allclose(got["score"], src["reconstruction_error"], rtol=1e-9)
    np.testing.assert_allclose(got["threshold"], src["selected_threshold"], rtol=1e-9)
    assert (got["model_flag"].to_numpy() == src["anomaly_status"].eq("POTENTIAL_ANOMALY").to_numpy()).all()
    assert got["timestamp"].iloc[0] == "2004-02-12T10:32:39+00:00"


def test_real_cwru_rows_keep_their_seeded_fault_labels():
    got = T.sensor_frame("MTR-201-VA-DE")
    assert list(dict.fromkeys(got["segment"])) == ["cwru/99.mat", "cwru/107.mat", "cwru/120.mat", "cwru/132.mat"]
    normal = got[got["segment"] == "cwru/99.mat"]
    assert (normal["label"] == 0).all() and (normal["label_detail"] == "normal").all()
    faults = got[got["segment"] != "cwru/99.mat"]
    assert (faults["label"] == 1).all()
    assert set(faults["label_detail"]) == {"IR seeded fault, 0.007 in", "B seeded fault, 0.007 in", "OR6 seeded fault, 0.007 in"}
    assert got["timestamp"].eq("").all(), "CWRU windows have no wall-clock time and must not be given one"


def test_real_femto_rows_match_the_generalization_predictions():
    p = T._gen_predictions()
    src = p[(p["unit"] == T.FEMTO_UNIT) & (p["scenario"] == "S4_retrained") & (p["split"] == "test")].sort_values("seq_index")
    got = T.sensor_frame("CMP-301-VA-BRG")
    assert len(got) == len(src) == 2803
    np.testing.assert_allclose(got["score"], src["error"], rtol=1e-9)
    assert (got["label"].to_numpy() == src["label"].to_numpy()).all()


@pytest.mark.parametrize("sid,lo,hi", [
    ("PMP-101-PT-DIS", 3.0, 4.6), ("PMP-101-FT-DIS", 90, 130), ("PMP-101-ST-SH", 1450, 1510),
    ("MTR-201-TT-WDG", 85, 135), ("MTR-201-IT-PH", 55, 80), ("CMP-301-VV-AX", 0.5, 4.0),
    ("CMP-301-TT-DIS", 160, 200), ("PMP-101-TT-DE", 45, 75),
])
def test_synthetic_values_stay_in_physical_ranges(sid, lo, hi):
    v = T.sensor_frame(sid)["value"]
    assert v.between(lo, hi).all(), (sid, v.min(), v.max())


def test_synthetic_couplings_hold():
    p = T.sensor_frame("PMP-101-PT-DIS")["value"].to_numpy()
    q = T.sensor_frame("PMP-101-FT-DIS")["value"].to_numpy()
    assert np.corrcoef(p, q)[0, 1] > 0.8, "flow must follow discharge pressure along the pump curve"
    cp = T.sensor_frame("CMP-301-PT-DIS")["value"].to_numpy()
    ct = T.sensor_frame("CMP-301-TT-DIS")["value"].to_numpy()
    assert np.corrcoef(cp, ct)[0, 1] > 0.3


def test_synthetic_clock_is_hourly_and_fixed():
    df = T.sensor_frame("PMP-101-TT-DE")
    assert len(df) == F.SYNTHETIC_HOURS
    ts = pd.to_datetime(df["timestamp"])
    assert ts.iloc[0] == pd.Timestamp(F.SYNTHETIC_START)
    assert (ts.diff().dropna() == pd.Timedelta(hours=1)).all()


# ------------------------------------------------------------------------------------------- status rules
def _frame(values, flags=None, segs=None):
    n = len(values)
    return pd.DataFrame({"seq": range(n), "segment": segs or ["s"] * n, "timestamp": [""] * n, "elapsed_h": [np.nan] * n,
                         "value": values, "score": values, "threshold": [1.0] * n,
                         "model_flag": flags if flags is not None else [False] * n, "signal_loss": [False] * n,
                         "label_detail": [""] * n})


def test_synthetic_limits_high_and_low():
    hi = F.SENSOR_BY_ID["CMP-301-VV-AX"]  # advisory 2.8, alarm 4.5
    out = S.evaluate(hi, _frame([1.0, 2.8, 4.5, 3.0]))
    assert list(out["status"]) == ["NORMAL", "ADVISORY", "ALARM", "ADVISORY"]
    lo = F.SENSOR_BY_ID["PMP-101-PT-DIS"]  # advisory 3.8, alarm 3.5 (low)
    out = S.evaluate(lo, _frame([4.2, 3.8, 3.4]))
    assert list(out["status"]) == ["NORMAL", "ADVISORY", "ALARM"]


def test_model_flags_become_alarm_only_when_persistent_within_a_recording():
    real = F.SENSOR_BY_ID["MTR-201-VA-DE"]
    flags = [True, False, True, True, True, False, True, True]
    segs = ["a"] * 6 + ["b"] * 2
    out = S.evaluate(real, _frame([1.0] * 8, flags, segs))
    assert list(out["status"]) == ["ADVISORY", "NORMAL", "ALARM", "ALARM", "ALARM", "NORMAL", "ADVISORY", "ADVISORY"]
    ev = S.events(real, out)
    assert len(ev) == 1 and ev[0]["samples"] == 3 and ev[0]["severity"] == "ALARM" and not ev[0]["simulated"]


def test_signal_loss_is_not_normal_and_does_not_close_an_event():
    real = F.SENSOR_BY_ID["PMP-101-VA-DE"]
    df = _frame([1.0] * 5, [True, True, True, False, False])
    df.loc[3:, "signal_loss"] = True
    out = S.evaluate(real, df)
    assert list(out["status"][3:]) == ["NO_SIGNAL", "NO_SIGNAL"]
    assert S.events(real, out)[0]["ongoing"] is True


def test_facility_rollup_uses_worst_status():
    f = S.facility(demo=True) if not _db() else S.facility()
    assert f["kpis"]["machines"] == 3 and f["kpis"]["components"] == 14 and f["kpis"]["sensors"] == len(F.SENSORS)
    order = S.SEVERITY
    for m in f["machines"]:
        assert order[m["status"]] == max(order[c["status"]] for c in m["components"])
    assert f["origins"]["live"]["sensors"] == 0
    assert all(a["simulated"] == (a["origin"] == F.ORIGIN_SYNTHETIC) for a in f["active_alerts"])
    assert "not connected to physical equipment" in f["disclaimer"]


def test_demo_definition_is_served_when_the_database_is_down(monkeypatch):
    monkeypatch.setattr(S, "db_ok", lambda: False)
    assert S.facility(demo=True)["source"] == S.SOURCE_DEMO
    from services.fleet_service import BackendUnavailable

    with pytest.raises(BackendUnavailable):
        S.facility(demo=False)


def test_technician_scope_hides_unassigned_components(monkeypatch):
    monkeypatch.setattr(S, "db_ok", lambda: False)
    f = S.facility(demo=True, can_see=lambda cid: cid == "PMP-101-IMP")
    assert [m["machine_id"] for m in f["machines"]] == ["PMP-101"]
    assert [c["component_id"] for c in f["machines"][0]["components"]] == ["PMP-101-IMP"]
    assert S.sensor_series("MTR-201-TT-WDG", demo=True, can_see=lambda cid: cid == "PMP-101-IMP") is None


# ------------------------------------------------------------------------------------------- database
@needs_db
def test_seeding_is_idempotent_and_complete():
    from database.seed_industrial import seed

    seed()
    again = seed()
    assert sum(again["inserted"].values()) == 0
    assert again["already_present"] == again["expected"]
    assert again["drift"] == []


@needs_db
def test_seeded_rows_have_valid_foreign_keys_and_mappings():
    from sqlalchemy import func, select

    from database.connection import get_session
    from database.models.models import Component, Machine, MaintenanceRecord, Sensor, SensorMapping
    from database.seed_industrial import seed

    seed()
    with get_session() as s:
        machines = s.scalars(select(Machine).where(Machine.factory_id == F.FACTORY_ID)).all()
        assert sorted(m.machine_id for m in machines) == sorted(F.machine_ids())
        comps = s.scalars(select(Component).where(Component.machine_id.in_(F.machine_ids()))).all()
        assert {c.component_id: c.machine_id for c in comps} == {c.component_id: c.machine_id for c in F.COMPONENTS}
        maps = s.scalars(select(SensorMapping).where(SensorMapping.sensor_id.in_([x.sensor_id for x in F.SENSORS]))).all()
        assert {(m.sensor_id, m.component_id) for m in maps} == {(x.sensor_id, x.component_id) for x in F.SENSORS}
        assert s.scalar(select(func.count()).select_from(Sensor).where(Sensor.sensor_id.in_([x.sensor_id for x in F.SENSORS]))) == len(F.SENSORS)
        recs = s.scalars(select(MaintenanceRecord).where(MaintenanceRecord.machine_id.in_(F.machine_ids()))).all()
        assert len(recs) >= len(F.MAINTENANCE)
        seeded = [r for r in recs if r.maintenance_id in {m.maintenance_id for m in F.MAINTENANCE}]
        assert all(r.maintenance_type.startswith("SIMULATED_") for r in seeded)


@needs_db
def test_ims_fleet_queries_exclude_the_demonstration_facility():
    from database import db_service
    from database.seed_industrial import seed

    seed()
    assert db_service.get_bearing_ids() == ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]
    h = db_service.get_machine_hierarchy()
    assert h["machine"]["id"] == "IMS-RIG-01" and [c["id"] for c in h["components"]] == ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]
    assert db_service.get_fleet_summary()["monitored_bearings"] == 4


@needs_db
def test_seed_refuses_a_sensor_id_mapped_elsewhere():
    from sqlalchemy import delete

    from database.connection import get_session
    from database.models.models import SensorMapping
    from database.seed_industrial import seed

    seed()
    mid = uuid.uuid4()
    with get_session() as s:
        s.add(SensorMapping(mapping_id=mid, sensor_id="PMP-101-TT-DE", component_id="BRG-01"))
        s.commit()
    try:
        with pytest.raises(ValueError, match="already mapped"):
            seed()
    finally:
        with get_session() as s:
            s.execute(delete(SensorMapping).where(SensorMapping.mapping_id == mid))
            s.commit()


# ------------------------------------------------------------------------------------------- API
@needs_db
def test_api_facility_machine_and_series():
    from fastapi.testclient import TestClient

    from database.seed_industrial import seed

    seed()
    c = TestClient(app)
    r = c.get("/industrial/facility")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "postgresql" and len(body["machines"]) == 3
    m = c.get("/industrial/machines/MTR-201").json()
    assert {x["component_id"] for x in m["components"]} == {"MTR-201-BRG-DE", "MTR-201-BRG-NDE", "MTR-201-ROTOR", "MTR-201-STATOR"}
    sensors = [s for comp in m["components"] for s in comp["sensors"]]
    assert {s["origin"] for s in sensors} == {F.ORIGIN_REAL, F.ORIGIN_SYNTHETIC}
    real = next(s for s in sensors if s["sensor_id"] == "MTR-201-VA-DE")
    assert real["real_source"]["dataset_family"] == "cwru_normal12k" and real["limits"] is None
    assert all(s["maintenance_type"].startswith("SIMULATED_") for s in m["maintenance"])
    s = c.get("/industrial/sensors/PMP-101-PT-DIS/series?step=4").json()
    assert s["origin"] == F.ORIGIN_SYNTHETIC and s["points"] and s["points"][-1]["seq"] == F.SYNTHETIC_HOURS - 1
    assert c.get("/industrial/machines/IMS-RIG-01").status_code == 404
    assert c.get("/industrial/machines/bad;id").status_code == 404
    assert c.get("/industrial/sensors/S-001/series").status_code == 404
