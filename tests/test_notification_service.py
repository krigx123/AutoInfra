"""
Priority notifications (services/notification_service.py, /notifications routes).
The state machine is tested on hand-made triggers; the rules and storage on the recorded run (needs PostgreSQL).
"""

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from services import notification_service as ns
from services.notification_service import Note, Trigger, step

T0 = pd.Timestamp("2004-02-18T00:00:00Z")


def trig(minutes, priority="", kind="", reason="r", normal=False):
    return Trigger(T0 + pd.Timedelta(minutes=minutes), priority, kind, [reason] if priority else [], 50.0, normal)


# --------------------------------------------------------------------------- state machine

def test_first_trigger_opens_a_note():
    note, touched = step(None, trig(0, "P3", "ANOMALY_EPISODE", "3 in a row"), "BRG-01", 0)
    assert note.priority == "P3" and note.status == "OPEN" and touched == [note]
    assert note.dedupe_key == f"BRG-01:P3:{T0.isoformat()}"


def test_same_or_lower_priority_updates_instead_of_duplicating():
    note, _ = step(None, trig(0, "P2", "RISK_HIGH", "high"), "BRG-01", 0)
    note2, touched = step(note, trig(10, "P3", "ANOMALY_EPISODE", "run"), "BRG-01", 0)
    assert note2 is note and note.priority == "P2" and note.occurrences == 2
    assert note.last == T0 + pd.Timedelta(minutes=10)
    assert note.reasons == ["high", "Latest reading: run"]
    note3, _ = step(note, trig(20, "P2", "RISK_HIGH", "Still high"), "BRG-01", 0)
    assert note3.reasons == ["high", "Latest reading: still high"]  # one latest line, never a growing list


def test_higher_priority_escalates_and_supersedes():
    note, _ = step(None, trig(0, "P3", "ANOMALY_EPISODE"), "BRG-01", 0)
    new, touched = step(note, trig(10, "P1", "RISK_CRITICAL"), "BRG-01", 0)
    assert new is not note and new.priority == "P1"
    assert note.status == "SUPERSEDED" and "Escalated to P1" in note.note
    assert touched == [note, new]


def test_resolves_only_after_enough_normal_readings():
    note, _ = step(None, trig(0, "P3", "ANOMALY_EPISODE"), "BRG-01", 0)
    need = ns.CONFIG["clear_after"]
    kept, touched = step(note, trig(10, normal=True), "BRG-01", need - 1)
    assert kept is note and note.status == "OPEN" and touched == []
    gone, touched = step(note, trig(20, normal=True), "BRG-01", need)
    assert gone is None and note.status == "RESOLVED" and touched == [note]


def test_signal_loss_does_not_count_as_normal():
    note, _ = step(None, trig(0, "P2", "SENSOR_FAULT"), "BRG-03", 0)
    kept, _ = step(note, trig(10, normal=False), "BRG-03", 99)
    assert kept is note and note.status == "OPEN"


# --------------------------------------------------------------------------- rules on the recorded run

@pytest.fixture(scope="module")
def brg01():
    from services.history_service import derive_fault_episodes, load_series

    series, _ = load_series("BRG-01")
    return series.reset_index(drop=True), derive_fault_episodes(series, "BRG-01")[0]


def test_rules_on_recorded_run(brg01):
    series, episodes = brg01
    first = ns.evaluate_index(series, "BRG-01", 10, episodes)
    assert first.priority in ("", "P4")  # start of the run: nothing or a single crossing
    lost = ns.evaluate_index(series, "BRG-01", len(series) - 1, episodes)
    assert (lost.priority, lost.kind) == ("P2", "SENSOR_FAULT") and lost.normal is False
    valid = series[series.rms >= ns.CONFIG["signal_loss_rms_g"]]
    late = [ns.evaluate_index(series, "BRG-01", int(i), episodes).priority for i in valid.index[-6:]]
    assert "P1" in late and set(late) <= {"P1", "P2"}  # risk hovers around the 75 critical line at the end


def test_backfill_is_idempotent():
    from sqlalchemy import func, select

    from database.connection import get_session
    from database.models.models import Notification

    first = ns.backfill(["BRG-01"])
    with get_session() as s:
        n1 = s.scalar(select(func.count()).select_from(Notification).where(Notification.component_id == "BRG-01"))
    second = ns.backfill(["BRG-01"])
    with get_session() as s:
        n2 = s.scalar(select(func.count()).select_from(Notification).where(Notification.component_id == "BRG-01"))
    assert first == second and n1 == n2 == first["BRG-01"]


def test_brg01_escalates_p3_p2_p1_in_order():
    ns.backfill(["BRG-01"])
    items = ns.list_notifications(status="all", bearing_id="BRG-01", limit=500)["items"]
    firsts = {}
    for n in items:
        firsts.setdefault(n["priority"], n["first_event_at"])
        firsts[n["priority"]] = min(firsts[n["priority"]], n["first_event_at"])
    assert firsts["P3"] < firsts["P2"] < firsts["P1"]
    assert all(n["backfilled"] and n["delivered"] == [] for n in items)  # history is never re-sent


# --------------------------------------------------------------------------- API

def test_notification_routes_and_actions():
    from api.main import app

    c = TestClient(app)
    ns.backfill(["BRG-01"])
    r = c.get("/notifications", params={"bearing_id": "BRG-01"})
    assert r.status_code == 200
    body = r.json()
    assert set(body["open_by_priority"]) == {"P1", "P2", "P3", "P4"}
    active = [n for n in body["items"] if n["status"] == "OPEN"]
    assert active, body
    nid = active[0]["notification_id"]
    try:
        # Since authentication, the acknowledger is the signed-in user; a name sent in the body is ignored.
        ack = c.post(f"/notifications/{nid}/action", json={"action": "acknowledge", "user": "someone-else"})
        assert ack.status_code == 200 and ack.json()["status"] == "ACKNOWLEDGED"
        assert ack.json()["acknowledged_by"].startswith("Pytest Admin")
        snooze = c.post(f"/notifications/{nid}/action", json={"action": "snooze", "snooze_hours": 2})
        assert snooze.json()["status"] == "SNOOZED" and snooze.json()["snoozed_until"]
        assert c.post(f"/notifications/{nid}/action", json={"action": "resolve"}).json()["status"] == "RESOLVED"
        assert c.post(f"/notifications/{nid}/action", json={"action": "explode"}).status_code == 422
        assert c.post("/notifications/00000000-0000-0000-0000-000000000000/action", json={"action": "resolve"}).status_code == 404
    finally:
        c.post(f"/notifications/{nid}/action", json={"action": "reopen"})
        ns.backfill(["BRG-01"])
