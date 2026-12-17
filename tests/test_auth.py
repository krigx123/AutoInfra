"""Authentication and role-based access control (auth/, api/main.py). Requires PostgreSQL at the head migration.

These tests sign in through /auth/login like any client: no dependency override (marker real_auth).
"""
from __future__ import annotations

import os
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from api.main import app
from auth import service
from auth.deps import SESSION_COOKIE
from auth.permissions import ROLE_PERMISSIONS, P, Role
from auth.router import throttle
from auth.security import PasswordPolicyError, decode_token, hash_password, issue_token, validate_password, verify_password
from services.db_service import check_database_health
from tests.conftest import make_test_user

pytestmark = [pytest.mark.real_auth,
              pytest.mark.skipif(not check_database_health()["ok"], reason="PostgreSQL not reachable")]

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = {("GET", "/health"), ("GET", "/evaluation/lead-time"), ("POST", "/auth/login")}


@pytest.fixture(autouse=True)
def _fresh_throttle():
    throttle.reset()
    yield
    throttle.reset()


def client() -> TestClient:
    return TestClient(app)


def login(email: str, password: str, c: TestClient | None = None):
    return (c or client()).post("/auth/login", json={"email": email, "password": password})


def bearer(email: str, password: str) -> dict:
    r = login(email, password)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def users():
    admin, ap = make_test_user("ADMIN")
    eng, ep = make_test_user("ENGINEER")
    tech, tp = make_test_user("TECHNICIAN", assets=["BRG-01"])
    return {"admin": (admin, ap), "engineer": (eng, ep), "technician": (tech, tp)}


def h(users, role):
    u, p = users[role]
    return bearer(u.email, p)


def _all_routes():
    for r in app.routes:
        if isinstance(r, APIRoute):
            for m in r.methods - {"HEAD", "OPTIONS"}:
                yield m, r


def _concrete(path: str) -> str:
    return (path.replace("{bearing_id}", "BRG-01").replace("{asset_id}", "BRG-01").replace("{timestamp}", "x")
            .replace("{report_id}", str(uuid.uuid4())).replace("{notification_id}", str(uuid.uuid4()))
            .replace("{user_id}", str(uuid.uuid4())).replace("{key}", "default_dataset"))


# --------------------------------------------------------------------------- passwords and tokens
def test_passwords_are_argon2id_and_policy_enforced():
    h1 = hash_password("Valid-pass-2026")
    assert h1.startswith("$argon2id$") and "Valid-pass-2026" not in h1
    assert verify_password("Valid-pass-2026", h1) and not verify_password("wrong-pass-2026", h1)
    assert not verify_password("anything12345", None)  # unknown user: still a full verification, still False
    for bad in ("short1", "alllettersnodigits", "123456789012345", "aaaaaaaaaaa1", "password1234"):
        with pytest.raises(PasswordPolicyError):
            validate_password(bad)
    with pytest.raises(PasswordPolicyError):
        validate_password("jsmith-2026-plant", email="jsmith@example.com")


def test_token_claims_expiry_and_tampering(users):
    u, _ = users["engineer"]
    tok = issue_token(uuid.UUID(u.user_id), "ENGINEER", 0)
    claims = decode_token(tok.token)
    assert claims["sub"] == u.user_id and claims["aud"] == "autoinfra-api" and claims["typ"] == "access"
    c = client()
    expired = issue_token(uuid.UUID(u.user_id), "ENGINEER", 0, now=datetime.now(timezone.utc) - timedelta(hours=3))
    r = c.get("/auth/me", headers={"Authorization": f"Bearer {expired.token}"})
    assert r.status_code == 401 and "expired" in r.json()["detail"].lower()
    head, body, sig = tok.token.split(".")
    tampered = f"{head}.{body}.{sig[:-2]}{'A' if sig[-2] != 'A' else 'B'}{sig[-1]}"
    assert c.get("/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401
    import jwt
    forged = jwt.encode({**claims, "role": "ADMIN"}, "x" * 48, algorithm="HS256")
    assert c.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    none_alg = jwt.encode({**claims}, None, algorithm="none")
    assert c.get("/auth/me", headers={"Authorization": f"Bearer {none_alg}"}).status_code == 401


# --------------------------------------------------------------------------- login
def test_valid_login_for_each_role_and_no_hash_leak(users):
    for role in ("admin", "engineer", "technician"):
        u, p = users[role]
        r = login(u.email.upper(), p)  # email is case-insensitive
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["user"]["role"] == u.role and body["token_type"] == "bearer"
        me = client().get("/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
        assert me.status_code == 200 and me.json()["email"] == u.email
        assert "password" not in r.text.lower() and "$argon2" not in r.text and "$argon2" not in me.text
    listed = client().get("/admin/users", headers=h(users, "admin"))
    assert listed.status_code == 200 and "$argon2" not in listed.text and "password_hash" not in listed.text


def test_invalid_logins_and_throttle(users):
    u, p = users["engineer"]
    assert login(u.email, p + "x").status_code == 401
    assert login("nobody-" + uuid.uuid4().hex + "@autoinfra.test", p).status_code == 401
    r = login("not-an-email", p)
    assert r.status_code == 401 and r.json()["detail"] == "Incorrect email or password."
    assert client().post("/auth/login", json={"email": u.email}).status_code == 422
    for _ in range(4):  # 1 failure above + 4 = 5 failures for this email
        login(u.email, "Wrong-pass-1234")
    r = login(u.email, p)  # even the right password waits now
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0


def test_unauthenticated_requests_are_refused_on_every_protected_route():
    c = client()
    for method, r in _all_routes():
        if (method, r.path) in PUBLIC:
            continue
        resp = c.request(method, _concrete(r.path), json={} if method in {"POST", "PATCH", "PUT"} else None)
        assert resp.status_code == 401, f"{method} {r.path} answered {resp.status_code} without a token"
    assert c.get("/health").status_code == 200


def test_every_route_declares_a_permission_or_is_public():
    """Audit: a new route cannot ship without access control by accident."""
    from auth.deps import get_current_user

    def has_auth(dep) -> bool:
        return dep.call is get_current_user or hasattr(dep.call, "required_permissions") or any(has_auth(d) for d in dep.dependencies)

    for method, r in _all_routes():
        if (method, r.path) in PUBLIC:
            continue
        assert any(has_auth(d) for d in r.dependant.dependencies), f"{method} {r.path} has no auth dependency"


# --------------------------------------------------------------------------- role permissions
def test_permission_matrix_is_as_documented():
    tech, eng = ROLE_PERMISSIONS[Role.TECHNICIAN], ROLE_PERMISSIONS[Role.ENGINEER]
    assert ROLE_PERMISSIONS[Role.ADMIN] == frozenset(P)
    assert P.USERS_MANAGE not in eng and P.SETTINGS_MANAGE not in eng
    assert tech < eng  # technicians hold a strict subset of engineer permissions
    for p in (P.RAG_SEARCH, P.INGEST_WRITE, P.NOTIFICATIONS_MANAGE, P.REPORTS_GENERATE, P.ISO_USE, P.USERS_MANAGE):
        assert p not in tech


def test_technician_is_restricted_and_scoped(users):
    th = h(users, "technician")
    c = client()
    for method, path in [("GET", "/evidence?q=bearing"), ("GET", "/ask?q=bearing"), ("GET", "/ingest/batches"),
                         ("GET", "/admin/users"), ("GET", "/admin/settings"), ("POST", "/notifications/rebuild"),
                         ("POST", "/iso/check"), ("GET", "/iso/estimate?bearing_id=BRG-01")]:
        r = c.request(method, path, headers=th, json={"bearing_id": "BRG-01", "velocity_mms": 2.0} if method == "POST" else None)
        assert r.status_code == 403, f"technician {method} {path}: {r.status_code}"
    fleet = c.get("/fleet", headers=th).json()
    assert [b["bearing_id"] for b in fleet["bearings"]] == ["BRG-01"]
    assert fleet["kpis"]["bearings"] == 1 and all(a["bearing_id"] == "BRG-01" for a in fleet["latest_alarms"])
    assert [x["id"] for x in c.get("/machine", headers=th).json()["components"]] == ["BRG-01"]
    assert c.get("/bearings/BRG-01/series?step=50", headers=th).status_code == 200
    for path in ("/bearings/BRG-02/series", "/risk/BRG-02", "/risk/BRG-03/trend", "/assets/BRG-04/history",
                 "/anomalies?bearing_id=BRG-02", "/forecast/BRG-02", "/notifications?bearing_id=BRG-02"):
        assert c.get(path, headers=th).status_code == 403, path
    anomalies = c.get("/anomalies?limit=50", headers=th).json()
    assert anomalies and {a["bearing_id"] for a in anomalies} == {"BRG-01"}
    notes = c.get("/notifications?status=all", headers=th).json()
    assert all(n["component_id"] == "BRG-01" for n in notes["items"])
    # recommendations (not stored) for an assigned bearing: allowed; storing a report: not
    series = c.get("/bearings/BRG-01/series", headers=th).json()["points"]
    ts = next(p["timestamp"] for p in series if p["anomaly"])
    assert c.post("/diagnose", headers=th, json={"component_id": "BRG-01", "timestamp": ts}).status_code == 200
    assert c.post("/diagnose", headers=th, json={"component_id": "BRG-02", "timestamp": ts}).status_code == 403
    assert c.post("/diagnose", headers=th, json={"component_id": "BRG-01", "timestamp": ts, "save": True}).status_code == 403
    assert c.post("/generate-report", headers=th, json={"component_id": "BRG-01", "timestamp": ts}).status_code == 403


def test_technician_signoff_and_alert_acknowledgement(users):
    from sqlalchemy import select

    from database.connection import get_session
    from database.models.models import MaintenanceRecord
    from services import notification_service as ns

    tech, _ = users["technician"]
    th, c = h(users, "technician"), client()
    body = {"component_id": "BRG-01", "action_taken": "Checked the housing, no change.", "maintenance_type": "PENDING_INSPECTION",
            "technician_id": "badge 41"}
    r = c.post("/signoff", headers=th, json=body)
    assert r.status_code == 201, r.text
    with get_session() as s:
        rec = s.scalar(select(MaintenanceRecord).where(MaintenanceRecord.maintenance_id == uuid.UUID(r.json()["maintenance_id"])))
        assert str(rec.performed_by) == tech.user_id and tech.email in rec.description and "badge 41" in rec.description
        s.delete(rec)
        s.commit()
    assert c.post("/signoff", headers=th, json={**body, "component_id": "BRG-02"}).status_code == 403

    ns.backfill(["BRG-01", "BRG-02"])
    mine = [n for n in c.get("/notifications?bearing_id=BRG-01", headers=th).json()["items"] if n["status"] == "OPEN"]
    other = ns.list_notifications(bearing_id="BRG-02")["items"]
    assert mine and other
    nid = mine[0]["notification_id"]
    try:
        ack = c.post(f"/notifications/{nid}/action", headers=th, json={"action": "acknowledge", "user": "forged"})
        assert ack.status_code == 200 and ack.json()["acknowledged_by"] == tech.full_name
        assert c.post(f"/notifications/{nid}/action", headers=th, json={"action": "resolve"}).status_code == 403
        assert c.post(f"/notifications/{other[0]['notification_id']}/action", headers=th,
                      json={"action": "acknowledge"}).status_code == 404  # not theirs: not even confirmed to exist
    finally:
        ns.backfill(["BRG-01", "BRG-02"])


def test_engineer_permissions(users):
    eh, c = h(users, "engineer"), client()
    assert c.get("/admin/users", headers=eh).status_code == 403
    assert c.put("/admin/settings/default_dataset", headers=eh, json={"value": "cwru"}).status_code == 403
    assert c.get("/evidence?q=outer race spalling", headers=eh).status_code == 200
    assert len(c.get("/fleet", headers=eh).json()["bearings"]) == 4  # engineers are not scoped
    assert c.get("/bearings/BRG-03/series?step=50", headers=eh).status_code == 200
    assert c.get("/ingest/batches", headers=eh).status_code == 200
    from services import notification_service as ns

    ns.backfill(["BRG-02"])
    nid = ns.list_notifications(bearing_id="BRG-02")["items"][0]["notification_id"]
    try:
        assert c.post(f"/notifications/{nid}/action", headers=eh, json={"action": "resolve"}).json()["status"] == "RESOLVED"
    finally:
        ns.backfill(["BRG-02"])


# --------------------------------------------------------------------------- administration
def test_admin_user_lifecycle(users):
    ah, c = h(users, "admin"), client()
    email = f"pytest-new-{uuid.uuid4().hex[:8]}@autoinfra.test"
    pw = "Fresh-start-2026"
    r = c.post("/admin/users", headers=ah, json={"full_name": "New Tech", "email": email, "password": pw,
                                                 "role": "TECHNICIAN", "assigned_assets": ["BRG-02"]})
    assert r.status_code == 201, r.text
    new = r.json()
    from tests import conftest
    conftest._TEST_USERS.append(new["user_id"])
    assert new["assigned_assets"] == ["BRG-02"] and new["is_active"] and "password" not in str(new).lower()
    assert c.post("/admin/users", headers=ah, json={"full_name": "Dup", "email": email.upper(), "password": pw,
                                                    "role": "ENGINEER"}).status_code == 409
    assert c.post("/admin/users", headers=ah, json={"full_name": "Weak", "email": "w" + email, "password": "short",
                                                    "role": "ENGINEER"}).status_code == 422
    assert c.post("/admin/users", headers=ah, json={"full_name": "Bad", "email": "b" + email, "password": pw,
                                                    "role": "ROOT"}).status_code == 422
    assert c.post("/admin/users", headers=ah, json={"full_name": "Bad", "email": "c" + email, "password": pw,
                                                    "role": "ENGINEER", "assigned_assets": ["BRG-99"]}).status_code == 422
    assert c.post("/admin/users", headers=ah, json={"full_name": "X", "email": "d" + email, "password": pw,
                                                    "role": "ENGINEER", "is_admin": True}).status_code == 422  # extra field

    tok = bearer(email, pw)
    assert c.get("/bearings/BRG-02/series?step=50", headers=tok).status_code == 200
    # role change ends existing sessions; new sign-in carries the new role
    assert c.patch(f"/admin/users/{new['user_id']}", headers=ah, json={"role": "ENGINEER"}).json()["role"] == "ENGINEER"
    assert c.get("/auth/me", headers=tok).status_code == 401
    tok = bearer(email, pw)
    assert c.get("/evidence?q=bearing", headers=tok).status_code == 200
    # deactivation: existing token refused, and sign-in refused with a distinct message
    assert c.patch(f"/admin/users/{new['user_id']}", headers=ah, json={"is_active": False}).json()["is_active"] is False
    assert c.get("/auth/me", headers=tok).status_code == 401
    r = login(email, pw)
    assert r.status_code == 403 and "deactivated" in r.json()["detail"]
    assert login(email, "Wrong-pass-2026").status_code == 401  # wrong password: no hint that the account exists
    # reactivation
    assert c.patch(f"/admin/users/{new['user_id']}", headers=ah, json={"is_active": True}).status_code == 200
    assert login(email, pw).status_code == 200
    # admin password reset ends sessions
    tok = bearer(email, pw)
    assert c.post(f"/admin/users/{new['user_id']}/password", headers=ah, json={"new_password": "Reset-by-admin-77"}).status_code == 200
    assert c.get("/auth/me", headers=tok).status_code == 401
    assert login(email, "Reset-by-admin-77").status_code == 200
    assert c.patch(f"/admin/users/{uuid.uuid4()}", headers=ah, json={"is_active": False}).status_code == 404


def test_admin_cannot_lock_themselves_out(users):
    admin, _ = users["admin"]
    ah, c = h(users, "admin"), client()
    r = c.patch(f"/admin/users/{admin.user_id}", headers=ah, json={"is_active": False})
    assert r.status_code == 422 and "your own" in r.json()["detail"]
    assert c.patch(f"/admin/users/{admin.user_id}", headers=ah, json={"role": "ENGINEER"}).status_code == 422


def test_settings(users):
    ah, c = h(users, "admin"), client()
    before = c.get("/admin/settings", headers=ah).json()
    assert before["default_dataset"]["default"] == "ims_test2"
    try:
        out = c.put("/admin/settings/notification_webhook_paused", headers=ah, json={"value": True}).json()
        assert out["notification_webhook_paused"]["value"] is True
        assert c.put("/admin/settings/notification_webhook_paused", headers=ah, json={"value": "yes"}).status_code == 422
        assert c.put("/admin/settings/nope", headers=ah, json={"value": 1}).status_code == 422
        from services.notification_service import _webhook_paused
        assert _webhook_paused() is True
    finally:
        c.put("/admin/settings/notification_webhook_paused", headers=ah,
              json={"value": before["notification_webhook_paused"]["value"]})


# --------------------------------------------------------------------------- sessions
def test_logout_revokes_the_token(users):
    u, p = users["engineer"]
    c = client()
    tok = bearer(u.email, p)
    assert c.get("/auth/me", headers=tok).status_code == 200
    assert c.post("/auth/logout", headers=tok).status_code == 200
    r = c.get("/auth/me", headers=tok)
    assert r.status_code == 401 and "signed out" in r.json()["detail"]
    assert c.get("/fleet", headers=tok).status_code == 401


def test_cookie_session_csrf_guard_and_refresh(users):
    u, p = users["engineer"]
    c = client()
    r = login(u.email, p, c)
    cookie = r.headers["set-cookie"]
    assert f"{SESSION_COOKIE}=" in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
    assert "Secure" not in cookie  # plain-HTTP test client: auto mode leaves Secure off; HTTPS turns it on
    assert c.get("/auth/me").status_code == 200  # cookie alone authenticates reads
    # a state-changing request authenticated only by the cookie needs the X-Requested-With header
    blocked = c.post("/auth/refresh")
    assert blocked.status_code == 403 and "X-Requested-With" in blocked.json()["detail"]
    old = c.cookies.get(SESSION_COOKIE)
    ref = c.post("/auth/refresh", headers={"X-Requested-With": "AutoInfra"})
    assert ref.status_code == 200 and ref.json()["access_token"] != old
    assert client().get("/auth/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401  # old one revoked
    assert client().get("/auth/me", headers={"Authorization": f"Bearer {ref.json()['access_token']}"}).status_code == 200
    out = c.post("/auth/logout", headers={"X-Requested-With": "AutoInfra"})
    assert out.status_code == 200 and f'{SESSION_COOKIE}=""' in out.headers["set-cookie"]


def test_secure_cookie_over_https(users, monkeypatch):
    u, p = users["engineer"]
    monkeypatch.setenv("AUTOINFRA_COOKIE_SECURE", "1")
    assert "Secure" in login(u.email, p).headers["set-cookie"]


def test_self_service_password_change(users):
    u, p = make_test_user("ENGINEER")
    c = client()
    tok = bearer(u.email, p)
    assert c.post("/auth/password", headers=tok, json={"current_password": "wrong", "new_password": "New-secret-9876"}).status_code == 422
    assert c.post("/auth/password", headers=tok, json={"current_password": p, "new_password": "short"}).status_code == 422
    assert c.post("/auth/password", headers=tok, json={"current_password": p, "new_password": "New-secret-9876"}).status_code == 200
    assert c.get("/auth/me", headers=tok).status_code == 401
    assert login(u.email, p).status_code == 401 and login(u.email, "New-secret-9876").status_code == 200


# --------------------------------------------------------------------------- bootstrap
def test_bootstrap_admin_cli(users):
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    email = f"pytest-boot-{uuid.uuid4().hex[:8]}@autoinfra.test"
    run = lambda *a, **kw: subprocess.run([sys.executable, "-m", "auth.bootstrap_admin", "--email", email, "--name", "Boot Admin", *a],
                                         cwd=ROOT, capture_output=True, text=True, stdin=subprocess.DEVNULL, **kw)
    r = run(env={**env, "AUTOINFRA_BOOTSTRAP_PASSWORD": "Initial-key-48291"})
    assert r.returncode == 2 and "already exists" in r.stderr  # an administrator exists (fixture)
    r = run("--allow-additional", env=env)
    assert r.returncode == 2 and "AUTOINFRA_BOOTSTRAP_PASSWORD" in r.stderr  # no tty, no env password: refuses
    r = run("--allow-additional", env={**env, "AUTOINFRA_BOOTSTRAP_PASSWORD": "weak"})
    assert r.returncode == 1 and "Not created" in r.stderr
    r = run("--allow-additional", env={**env, "AUTOINFRA_BOOTSTRAP_PASSWORD": "Initial-key-48291"})
    assert r.returncode == 0, r.stderr
    from tests import conftest
    created = next(x for x in service.list_users() if x.email == email)
    conftest._TEST_USERS.append(created.user_id)
    assert created.role == "ADMIN" and "Initial-key-48291" not in r.stdout
    assert login(email, "Initial-key-48291").status_code == 200


# --------------------------------------------------------------------------- dataset generalisation
def test_dataset_results_need_evaluation_read(users):
    c = client()
    assert c.get("/datasets/results").status_code == 401
    assert c.get("/datasets/results", headers=h(users, "technician")).status_code == 403
    eng = h(users, "engineer")
    r = c.get("/datasets/results", headers=eng)
    if r.status_code == 404:
        pytest.skip("no summarised generalisation run")
    assert r.status_code == 200
    body = r.json()
    assert {"ims_test1", "ims_test2", "femto"} <= set(body["summary"]["families"])
    assert body["run"]["protected_artifacts_unchanged"] is True
    assert c.get("/datasets", headers=h(users, "admin")).status_code == 200
    for bad in ("../../etc", "nope"):
        assert c.get("/datasets/results", params={"version": bad}, headers=eng).status_code == 404
