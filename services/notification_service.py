"""
AutoInfra: priority notifications.

Each scored snapshot is checked against fixed rules. The highest priority that fires decides the
notification; every rule that fired is kept as a reason. Rules reuse the risk engine and the ISO
estimator, so a notification never disagrees with the Risk or ISO pages.

| Priority | Respond within | Fires when (any)                                                           |
|----------|----------------|----------------------------------------------------------------------------|
| P1       | 1 hour         | risk CRITICAL; indicative ISO Zone D; DAQ clipping on a flagged reading     |
| P2       | 8 hours (shift)| risk HIGH with 3+ of the last 12 readings flagged; ISO Zone C; signal lost  |
| P3       | 72 hours       | an episode starts: 3 flagged readings in a row                              |
| P4       | no deadline    | a single reading above the threshold                                        |

Alert-fatigue controls (all deterministic):
- one open notification per bearing at a time: a repeat at the same or lower priority updates its
  count and last-seen time instead of creating a new one;
- a higher priority creates a new notification and marks the lower one SUPERSEDED (escalation);
- a notification auto-resolves after `clear_after` normal readings in a row (default 6 = 1 hour);
- snoozed notifications are not delivered again until the snooze ends; acknowledged ones are not
  re-delivered unless the priority rises.

Delivery: always in-app. If AUTOINFRA_NOTIFY_WEBHOOK is set, new live P1/P2 notifications are
POSTed there as JSON ({"text": ..., "notification": {...}}), which Slack and Teams incoming
webhooks accept. History backfill never delivers.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd

logger = logging.getLogger("AutoInfra.Notifications")

PRIORITIES: Dict[str, Dict[str, Any]] = {
    "P1": {"label": "Critical", "respond_within_hours": 1.0, "action": "Slow or stop the machine and inspect now."},
    "P2": {"label": "High", "respond_within_hours": 8.0, "action": "Inspect within this shift."},
    "P3": {"label": "Medium", "respond_within_hours": 72.0, "action": "Plan an inspection at the next maintenance window."},
    "P4": {"label": "Info", "respond_within_hours": None, "action": "No action; watch for a repeat."},
}
RANK = {"P1": 4, "P2": 3, "P3": 2, "P4": 1}
CONFIG: Dict[str, Any] = {
    "episode_run": 3,          # flagged readings in a row that start an episode (P3)
    "persistent_flags": 3,     # flagged readings among the last 12 for a persistent HIGH (P2)
    "clear_after": 6,          # normal readings in a row that resolve an open notification
    "signal_loss_rms_g": 0.01,
}


LATEST = "Latest reading: "


@dataclass
class Trigger:
    timestamp: pd.Timestamp
    priority: str
    kind: str
    reasons: List[str]
    risk_score: Optional[float]
    normal: bool                     # reading is below threshold with a valid signal


@dataclass
class Note:
    """In-memory notification used by the state machine before it is stored."""
    component_id: str
    priority: str
    kind: str
    first: pd.Timestamp
    last: pd.Timestamp
    reasons: List[str]
    risk_score: Optional[float]
    occurrences: int = 1
    status: str = "OPEN"
    note: Optional[str] = None
    notification_id: Optional[str] = None
    new: bool = True
    changed: bool = True

    @property
    def dedupe_key(self) -> str:
        return f"{self.component_id}:{self.priority}:{self.first.isoformat()}"


# --------------------------------------------------------------------------- rules

def evaluate_index(series: pd.DataFrame, bearing_id: str, idx: int, episodes=None, onsets: Optional[pd.DataFrame] = None) -> Trigger:
    """Apply the rules to row `idx` of a chronological series.

    `onsets` is the fleet alarm table from services.fleet_context; when given, a bearing that is following
    another bearing's earlier alarm (likely transmitted vibration) is capped at P2 with the reason stated.
    """
    from risk.risk_engine import compute_risk, inputs_from_series

    row = series.iloc[idx]
    ts = pd.Timestamp(row["timestamp"])
    rms = float(row.get("rms", 1.0) or 0.0)
    lost = rms < CONFIG["signal_loss_rms_g"]
    flagged = row["anomaly_status"] == "POTENTIAL_ANOMALY"
    inputs = inputs_from_series(series, bearing_id, idx, episodes=episodes)
    risk = compute_risk(inputs)
    ratio = float(row["reconstruction_error"]) / float(row["selected_threshold"])
    recent = series["anomaly_status"].iloc[max(0, idx - 11) : idx + 1].eq("POTENTIAL_ANOMALY")
    run = 0
    for v in reversed(recent.tolist()):
        if not v:
            break
        run += 1

    fired: List[tuple[str, str, str]] = []  # (priority, kind, reason)
    if lost:
        fired.append(("P2", "SENSOR_FAULT", f"No valid signal: RMS {rms:.4f} g is under {CONFIG['signal_loss_rms_g']} g, so the bearing is not being monitored."))
    else:
        if risk.level == "CRITICAL":
            fired.append(("P1", "RISK_CRITICAL", f"Risk {risk.score:.1f}/100 is critical."))
        if inputs.iso_zone == "Zone D":
            fired.append(("P1", "ISO_ZONE_D", "Indicative ISO 10816-3 Zone D (estimated from acceleration)."))
        if inputs.clipping_flag and flagged:
            fired.append(("P1", "DAQ_SATURATION", "The sensor hit the ±5 V limit on a flagged reading: true vibration is higher than recorded."))
        if risk.level == "HIGH" and int(recent.sum()) >= CONFIG["persistent_flags"]:
            fired.append(("P2", "RISK_HIGH", f"Risk {risk.score:.1f}/100 is high and {int(recent.sum())} of the last {len(recent)} readings were flagged."))
        if inputs.iso_zone == "Zone C":
            fired.append(("P2", "ISO_ZONE_C", "Indicative ISO 10816-3 Zone C (estimated from acceleration): fix within 14 days."))
        if run >= CONFIG["episode_run"]:
            fired.append(("P3", "ANOMALY_EPISODE", f"{run} flagged readings in a row (error {ratio:.1f}× the threshold)."))
        elif flagged:
            fired.append(("P4", "THRESHOLD_CROSSING", f"One reading above the threshold (error {ratio:.2f}× the threshold)."))
    if not fired:
        return Trigger(ts, "", "", [], risk.score, normal=not lost and not flagged)
    fired.sort(key=lambda f: -RANK[f[0]])
    if onsets is not None and not lost and RANK[fired[0][0]] >= RANK["P3"]:
        from services.fleet_context import CONFIG as FLEET, leader_for

        lead = leader_for(bearing_id, ts, onsets() if callable(onsets) else onsets)
        if lead:
            cap = FLEET["follower_cap"]
            top = cap if RANK[fired[0][0]] > RANK[cap] else fired[0][0]
            fired = [(top, "LIKELY_TRANSMITTED", lead["reason"])] + [(cap if RANK[p] > RANK[cap] else p, k, r) for p, k, r in fired]
    return Trigger(ts, fired[0][0], fired[0][1], [f[2] for f in fired], risk.score, normal=False)


def step(open_note: Optional[Note], trig: Trigger, bearing_id: str, normal_run: int) -> tuple[Optional[Note], List[Note]]:
    """Advance one bearing's state by one reading. Returns (open note after the step, notes touched)."""
    touched: List[Note] = []
    if not trig.priority:
        if open_note and trig.normal and normal_run >= CONFIG["clear_after"] and open_note.status in ("OPEN", "ACKNOWLEDGED", "SNOOZED"):
            open_note.status = "RESOLVED"
            open_note.note = f"Cleared: {normal_run} normal readings in a row up to {trig.timestamp.isoformat()}."
            open_note.changed = True
            touched.append(open_note)
            return None, touched
        return open_note, touched
    if open_note and RANK[trig.priority] <= RANK[open_note.priority]:
        open_note.last = trig.timestamp
        open_note.occurrences += 1
        open_note.risk_score = trig.risk_score
        # Keep why it opened, plus one line for the newest reading, so the list never grows with near-duplicates.
        opening = [r for r in open_note.reasons if not r.startswith(LATEST)]
        first = trig.reasons[0]
        first = first[0].lower() + first[1:] if first[1:2].islower() else first
        open_note.reasons = opening + [LATEST + first]
        open_note.changed = True
        touched.append(open_note)
        return open_note, touched
    if open_note:
        open_note.status = "SUPERSEDED"
        open_note.note = f"Escalated to {trig.priority} at {trig.timestamp.isoformat()}."
        open_note.changed = True
        touched.append(open_note)
    new = Note(bearing_id, trig.priority, trig.kind, trig.timestamp, trig.timestamp, list(trig.reasons), trig.risk_score)
    touched.append(new)
    return new, touched


def title_for(note: Note) -> str:
    p = PRIORITIES[note.priority]
    words = {
        "RISK_CRITICAL": "critical risk", "ISO_ZONE_D": "estimated ISO Zone D", "DAQ_SATURATION": "sensor saturated on a flagged reading",
        "RISK_HIGH": "high risk, persistent alarms", "ISO_ZONE_C": "estimated ISO Zone C", "SENSOR_FAULT": "signal lost",
        "ANOMALY_EPISODE": "anomaly episode started", "THRESHOLD_CROSSING": "reading above threshold",
        "LIKELY_TRANSMITTED": "rising with an earlier fault elsewhere",
    }
    return f"{note.priority} {p['label']}: {note.component_id}, {words.get(note.kind, note.kind.lower())}"


# --------------------------------------------------------------------------- storage

def _to_row(note: Note, backfilled: bool) -> Dict[str, Any]:
    p = PRIORITIES[note.priority]
    return {
        "notification_id": uuid.UUID(note.notification_id) if note.notification_id else uuid.uuid5(uuid.NAMESPACE_URL, f"autoinfra:notification:{note.dedupe_key}"),
        "machine_id": "IMS-RIG-01",
        "component_id": note.component_id,
        "priority": note.priority,
        "kind": note.kind,
        "title": title_for(note),
        "message": f"{note.reasons[0]} {p['action']}",
        "reasons": note.reasons,
        "respond_within_hours": p["respond_within_hours"],
        "first_event_at": note.first.to_pydatetime(),
        "last_event_at": note.last.to_pydatetime(),
        "occurrences": note.occurrences,
        "risk_score": note.risk_score,
        "status": note.status,
        "note": note.note,
        "backfilled": backfilled,
        "dedupe_key": note.dedupe_key,
    }


def _save(notes: Iterable[Note], backfilled: bool) -> List[Dict[str, Any]]:
    from sqlalchemy import update
    from sqlalchemy.dialects.postgresql import insert

    from database.connection import get_session
    from database.models.models import Notification

    out = []
    with get_session() as session:
        for n in notes:
            row = _to_row(n, backfilled)
            if n.new:
                stmt = insert(Notification).values(**row).on_conflict_do_update(
                    constraint="uq_notification_dedupe",
                    set_={k: row[k] for k in ("last_event_at", "occurrences", "risk_score", "status", "note", "reasons", "message")},
                )
                session.execute(stmt)
                n.notification_id = str(row["notification_id"])
            else:
                session.execute(update(Notification).where(Notification.notification_id == uuid.UUID(n.notification_id)).values(
                    last_event_at=row["last_event_at"], occurrences=row["occurrences"], risk_score=row["risk_score"],
                    status=row["status"], note=row["note"], reasons=row["reasons"], message=row["message"]))
            out.append({**row, "notification_id": str(row["notification_id"])})
        session.commit()
    return out


def _load_open(bearing_id: str) -> Optional[Note]:
    from sqlalchemy import desc, select

    from database.connection import get_session
    from database.models.models import Notification

    with get_session() as session:
        n = session.scalars(select(Notification).where(
            Notification.component_id == bearing_id,
            Notification.status.in_(["OPEN", "ACKNOWLEDGED", "SNOOZED"]),
        ).order_by(desc(Notification.last_event_at)).limit(1)).first()
        if n is None:
            return None
        return Note(n.component_id, n.priority, n.kind, pd.Timestamp(n.first_event_at), pd.Timestamp(n.last_event_at),
                    list(n.reasons or []), n.risk_score, n.occurrences, n.status, n.note, str(n.notification_id), new=False, changed=False)


def _normal_run_before(series: pd.DataFrame, idx: int) -> int:
    run = 0
    for j in range(idx, -1, -1):
        r = series.iloc[j]
        if r["anomaly_status"] == "POTENTIAL_ANOMALY" or float(r.get("rms", 1.0) or 0.0) < CONFIG["signal_loss_rms_g"]:
            break
        run += 1
    return run


def evaluate_new_snapshots(snapshots: Iterable[Any]) -> List[Dict[str, Any]]:
    """Live path: called by the ingest service with the snapshots it just stored."""
    from services.history_service import derive_fault_episodes, load_series

    by_bearing: Dict[str, List[pd.Timestamp]] = {}
    for s in snapshots:
        by_bearing.setdefault(s.bearing_id, []).append(pd.Timestamp(s.timestamp))
    saved: List[Dict[str, Any]] = []
    from services import fleet_context

    fleet_context.invalidate()
    onsets = fleet_context._fleet_onsets  # built on first use only: most live readings fire nothing
    for bearing, stamps in by_bearing.items():
        series, _ = load_series(bearing)
        series = series.sort_values("timestamp").reset_index(drop=True)
        episodes, _ = derive_fault_episodes(series, bearing)
        open_note = _load_open(bearing)
        touched: Dict[str, Note] = {}
        for ts in sorted(stamps):
            hits = series.index[series["timestamp"] == ts]
            if len(hits) == 0:
                continue
            idx = int(hits[0])
            trig = evaluate_index(series, bearing, idx, episodes, onsets)
            open_note, t = step(open_note, trig, bearing, _normal_run_before(series, idx))
            for n in t:
                touched[n.dedupe_key] = n
        rows = _save(touched.values(), backfilled=False)
        for row, note in zip(rows, touched.values()):
            row["change"] = "new" if note.new else ("resolved" if note.status == "RESOLVED" else "escalated" if note.status == "SUPERSEDED" else "updated")
            if note.new and note.priority in ("P1", "P2") and note.status == "OPEN":
                row["delivered"] = deliver(row)
        saved.extend(rows)
    return saved


def _webhook_paused() -> bool:
    """Administrator setting (auth/service.py SETTINGS_SCHEMA); False if it cannot be read."""
    try:
        from auth.service import get_setting

        return bool(get_setting("notification_webhook_paused"))
    except Exception:
        return False


def deliver(row: Dict[str, Any]) -> List[str]:
    """Send to the webhook if one is configured. Returns the channels used."""
    channels = ["in_app"]
    url = os.environ.get("AUTOINFRA_NOTIFY_WEBHOOK")
    if url and _webhook_paused():
        channels.append("webhook_paused")
        url = None
    if url:
        payload = {"text": f"[AutoInfra] {row['title']}. {row['message']}", "notification": {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in row.items()}}
        try:
            req = urllib.request.Request(url, data=json.dumps(payload, default=str).encode(), headers={"content-type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=5):
                pass
            channels.append("webhook")
        except Exception as exc:
            logger.warning("Webhook delivery failed: %s", exc)
            channels.append("webhook_failed")
    try:
        from sqlalchemy import update

        from database.connection import get_session
        from database.models.models import Notification

        with get_session() as session:
            session.execute(update(Notification).where(Notification.dedupe_key == row["dedupe_key"]).values(delivered=channels))
            session.commit()
    except Exception as exc:  # pragma: no cover
        logger.warning("Could not record delivery: %s", exc)
    return channels


def backfill(bearings: Optional[List[str]] = None) -> Dict[str, int]:
    """Replay every stored reading through the rules (idempotent). Never delivers."""
    from services.history_service import derive_fault_episodes, load_series

    from sqlalchemy import delete

    from database.connection import get_session
    from database.models.models import Notification
    from services import fleet_context

    fleet_context.invalidate()
    onsets = fleet_context._fleet_onsets()
    counts: Dict[str, int] = {}
    for bearing in bearings or ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]:
        series, _ = load_series(bearing)
        series = series.sort_values("timestamp").reset_index(drop=True)
        episodes, _ = derive_fault_episodes(series, bearing)
        open_note: Optional[Note] = None
        all_notes: Dict[str, Note] = {}
        normal_run = 0
        for i in range(len(series)):
            trig = evaluate_index(series, bearing, i, episodes, onsets)
            normal_run = normal_run + 1 if trig.normal else 0
            open_note, touched = step(open_note, trig, bearing, normal_run)
            for n in touched:
                all_notes[n.dedupe_key] = n
        _save(all_notes.values(), backfilled=True)
        # Drop rebuilt history the current rules no longer produce (e.g. after a rule change); live alerts stay.
        with get_session() as session:
            session.execute(delete(Notification).where(
                Notification.component_id == bearing, Notification.backfilled.is_(True),
                Notification.dedupe_key.notin_(list(all_notes)),
            ))
            session.commit()
        counts[bearing] = len(all_notes)
    return counts


# --------------------------------------------------------------------------- queries and actions

def _public(n, now: datetime) -> Dict[str, Any]:
    p = PRIORITIES[n.priority]
    overdue = False
    if n.status == "OPEN" and not n.backfilled and p["respond_within_hours"] is not None and n.created_at is not None:
        overdue = now - n.created_at > timedelta(hours=p["respond_within_hours"])
    return {
        "notification_id": str(n.notification_id), "component_id": n.component_id, "priority": n.priority,
        "priority_label": p["label"], "kind": n.kind, "title": n.title, "message": n.message, "reasons": n.reasons or [],
        "respond_within_hours": n.respond_within_hours, "action": p["action"],
        "first_event_at": n.first_event_at.isoformat(), "last_event_at": n.last_event_at.isoformat(),
        "occurrences": n.occurrences, "risk_score": n.risk_score, "status": n.status,
        "acknowledged_by": n.acknowledged_by, "acknowledged_at": n.acknowledged_at.isoformat() if n.acknowledged_at else None,
        "snoozed_until": n.snoozed_until.isoformat() if n.snoozed_until else None, "note": n.note,
        "backfilled": n.backfilled, "delivered": n.delivered or [], "overdue": overdue,
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


def list_notifications(status: Optional[str] = "active", priority: Optional[str] = None, bearing_id: Optional[str] = None, limit: int = 100,
                       bearing_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """bearing_ids (optional) limits items and counts to those bearings: a technician's assigned assets."""
    from sqlalchemy import desc, func, select

    from database.connection import get_session
    from database.models.models import Notification

    now = datetime.now(timezone.utc)
    with get_session() as session:
        # snoozes that have ended become OPEN again
        for n in session.scalars(select(Notification).where(Notification.status == "SNOOZED", Notification.snoozed_until <= now)).all():
            n.status = "OPEN"
        session.commit()
        stmt = select(Notification)
        if status == "active":
            stmt = stmt.where(Notification.status.in_(["OPEN", "ACKNOWLEDGED", "SNOOZED"]))
        elif status and status != "all":
            stmt = stmt.where(Notification.status == status.upper())
        if priority:
            stmt = stmt.where(Notification.priority == priority.upper())
        if bearing_id:
            stmt = stmt.where(Notification.component_id == bearing_id)
        scope = [Notification.component_id.in_(bearing_ids)] if bearing_ids is not None else []
        stmt = stmt.where(*scope)
        items = session.scalars(stmt.order_by(Notification.priority.asc(), desc(Notification.last_event_at)).limit(limit)).all()
        counts = {p: 0 for p in PRIORITIES}
        for p, c in session.execute(select(Notification.priority, func.count()).where(Notification.status == "OPEN", *scope).group_by(Notification.priority)).all():
            counts[p] = int(c)
        total = int(session.scalar(select(func.count()).select_from(Notification).where(*scope)) or 0)
        return {"items": [_public(n, now) for n in items], "open_by_priority": counts, "total": total, "priorities": PRIORITIES}


def notification_component(notification_id: str) -> Optional[str]:
    """The bearing a notification is about (None if there is no such notification)."""
    from database.connection import get_session
    from database.models.models import Notification

    try:
        nid = uuid.UUID(str(notification_id))
    except ValueError:
        return None
    with get_session() as session:
        n = session.get(Notification, nid)
        return n.component_id if n else None


def act(notification_id: str, action: str, user: Optional[str] = None, snooze_hours: Optional[float] = None, note: Optional[str] = None) -> Dict[str, Any]:
    from database.connection import get_session
    from database.models.models import Notification

    now = datetime.now(timezone.utc)
    with get_session() as session:
        n = session.get(Notification, uuid.UUID(notification_id))
        if n is None:
            raise KeyError(notification_id)
        if action == "acknowledge":
            n.status, n.acknowledged_by, n.acknowledged_at = "ACKNOWLEDGED", user, now
        elif action == "snooze":
            hours = max(0.25, min(float(snooze_hours or 4), 168))
            n.status, n.snoozed_until = "SNOOZED", now + timedelta(hours=hours)
        elif action == "resolve":
            n.status = "RESOLVED"
        elif action == "reopen":
            n.status, n.snoozed_until = "OPEN", None
        else:
            raise ValueError(f"Unknown action {action!r}")
        if note:
            n.note = note
        session.commit()
        session.refresh(n)
        return _public(n, now)


if __name__ == "__main__":
    # Rebuild notifications from the recorded history (idempotent; nothing is delivered).
    print(backfill())
