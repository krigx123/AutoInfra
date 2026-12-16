"""/auth/* (sign in, sign out, profile, refresh, password) and /admin/* (users, settings) routes."""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from auth import service
from auth.deps import SESSION_COOKIE, Principal, get_current_user, require
from auth.permissions import P, matrix
from auth.security import PasswordPolicyError, issue_token, session_max_age

router = APIRouter(tags=["auth"])


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(_Base):
    email: str = Field(..., max_length=254)
    password: str = Field(..., max_length=256)


class PasswordChange(_Base):
    current_password: str = Field(..., max_length=256)
    new_password: str = Field(..., max_length=256)


class PasswordReset(_Base):
    new_password: str = Field(..., max_length=256)


class UserCreate(_Base):
    full_name: str = Field(..., max_length=150)
    email: str = Field(..., max_length=254)
    password: str = Field(..., max_length=256)
    role: str
    assigned_assets: List[str] = []


class UserUpdate(_Base):
    full_name: Optional[str] = Field(None, max_length=150)
    role: Optional[str] = None
    is_active: Optional[bool] = None
    assigned_assets: Optional[List[str]] = None


class SettingUpdate(_Base):
    value: Any


# --------------------------------------------------------------------------- brute-force throttle
class LoginThrottle:
    """At most `limit` failed sign-ins per email, and 4x that per client address, in `window` seconds."""

    def __init__(self, limit: int = 5, window: float = 900.0):
        self.limit, self.window = limit, window
        self._fails: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> Deque[float]:
        q = self._fails[key]
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def retry_after(self, email: str, ip: str) -> int:
        now = time.monotonic()
        with self._lock:
            waits = []
            for key, lim in ((f"e:{email}", self.limit), (f"i:{ip}", self.limit * 4)):
                q = self._recent(key, now)
                if len(q) >= lim:
                    waits.append(int(self.window - (now - q[0])) + 1)
            return max(waits, default=0)

    def fail(self, email: str, ip: str) -> None:
        now = time.monotonic()
        with self._lock:
            for key in (f"e:{email}", f"i:{ip}"):
                self._recent(key, now).append(now)

    def clear(self, email: str) -> None:
        with self._lock:
            self._fails.pop(f"e:{email}", None)

    def reset(self) -> None:
        with self._lock:
            self._fails.clear()


throttle = LoginThrottle()


def _cookie_secure(request: Request) -> bool:
    """AUTOINFRA_COOKIE_SECURE=1/0 forces it; default: Secure whenever the request came over HTTPS."""
    forced = os.getenv("AUTOINFRA_COOKIE_SECURE", "auto").lower()
    if forced in {"1", "true", "yes"}:
        return True
    if forced in {"0", "false", "no"}:
        return False
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "") == "https"


def _set_session(response: Response, request: Request, token: str, expires_at: datetime) -> None:
    max_age = max(0, int((expires_at - datetime.now(timezone.utc)).total_seconds()))
    response.set_cookie(SESSION_COOKIE, token, max_age=max_age, httponly=True, samesite="lax",
                        secure=_cookie_secure(request), path="/")


def _me(user: Principal) -> Dict[str, Any]:
    return {
        "user_id": str(user.user_id), "full_name": user.full_name, "email": user.email, "role": user.role,
        "permissions": sorted(p.value for p in user.permissions), "assigned_assets": user.assigned_assets,
        "scoped": user.scoped, "session_expires_at": user.expires_at.isoformat() if user.expires_at else None,
    }


# --------------------------------------------------------------------------- /auth
@router.post("/auth/login")
def login(body: LoginRequest, request: Request, response: Response):
    """Sign in. Returns the access token (for API clients) and sets it as an httpOnly cookie (for the web app)."""
    email = body.email.strip().lower()
    ip = request.client.host if request.client else "unknown"
    wait = throttle.retry_after(email, ip)
    if wait:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Too many failed sign-ins. Try again later.", headers={"Retry-After": str(wait)})
    rec = service.authenticate(email, body.password)
    if rec is None:
        throttle.fail(email, ip)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password.")
    if not rec.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account is deactivated. Contact an administrator.")
    throttle.clear(email)
    tok = issue_token(rec.user_id, rec.role, rec.token_version)
    _set_session(response, request, tok.token, tok.expires_at)
    return {"access_token": tok.token, "token_type": "bearer", "expires_at": tok.expires_at.isoformat(),
            "user": {"user_id": str(rec.user_id), "full_name": rec.full_name, "email": rec.email, "role": rec.role}}


@router.post("/auth/logout", status_code=200)
def logout(request: Request, response: Response, user: Principal = Depends(get_current_user)):
    """Revoke this session's token (it stops working at once) and clear the cookie."""
    if user.jti and user.expires_at:
        service.revoke_token(user.jti, user.user_id, user.expires_at)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=_cookie_secure(request))
    return {"signed_out": True}


@router.get("/auth/me")
def me(user: Principal = Depends(get_current_user)):
    return _me(user)


@router.post("/auth/refresh")
def refresh(request: Request, response: Response, user: Principal = Depends(get_current_user)):
    """Swap a valid token for a fresh one; the old one is revoked. Allowed until AUTOINFRA_SESSION_MAX_H after sign-in."""
    if user.auth_time and datetime.now(timezone.utc) - user.auth_time > session_max_age():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session too old to refresh. Sign in again.")
    rec = service.load_auth_record(str(user.user_id))
    tok = issue_token(rec.user_id, rec.role, rec.token_version, auth_time=user.auth_time)
    if user.jti and user.expires_at:
        service.revoke_token(user.jti, user.user_id, user.expires_at)
    _set_session(response, request, tok.token, tok.expires_at)
    return {"access_token": tok.token, "token_type": "bearer", "expires_at": tok.expires_at.isoformat()}


@router.post("/auth/password")
def change_password(body: PasswordChange, user: Principal = Depends(get_current_user)):
    """Change your own password. All your sessions end, including this one."""
    try:
        service.set_password(str(user.user_id), body.new_password, current_password=body.current_password)
    except (PasswordPolicyError, service.UserError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"changed": True, "signed_out": True}


@router.get("/auth/permissions")
def permissions_matrix(_: Principal = Depends(get_current_user)):
    return {"roles": matrix()}


# --------------------------------------------------------------------------- /admin
def _user_error(exc: Exception) -> HTTPException:
    if isinstance(exc, service.UserNotFound):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, service.UserError) and "already exists" in str(exc):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=422, detail=str(exc))


@router.get("/admin/users")
def admin_list_users(_: Principal = Depends(require(P.USERS_MANAGE))):
    return {"items": [u.to_dict() for u in service.list_users()]}


@router.post("/admin/users", status_code=201)
def admin_create_user(body: UserCreate, _: Principal = Depends(require(P.USERS_MANAGE))):
    try:
        return service.create_user(body.full_name, body.email, body.password, body.role, body.assigned_assets).to_dict()
    except (PasswordPolicyError, service.UserError) as exc:
        raise _user_error(exc)


@router.get("/admin/users/{user_id}")
def admin_get_user(user_id: str, _: Principal = Depends(require(P.USERS_MANAGE))):
    try:
        return service.get_user(user_id).to_dict()
    except service.UserError as exc:
        raise _user_error(exc)


@router.patch("/admin/users/{user_id}")
def admin_update_user(user_id: str, body: UserUpdate, actor: Principal = Depends(require(P.USERS_MANAGE))):
    try:
        return service.update_user(user_id, actor_id=str(actor.user_id), full_name=body.full_name, role=body.role,
                                   is_active=body.is_active, assigned_assets=body.assigned_assets).to_dict()
    except service.UserError as exc:
        raise _user_error(exc)


@router.post("/admin/users/{user_id}/password")
def admin_reset_password(user_id: str, body: PasswordReset, _: Principal = Depends(require(P.USERS_MANAGE))):
    """Set a new password for a user (for example after a lost password). Their sessions end."""
    try:
        service.set_password(user_id, body.new_password)
    except (PasswordPolicyError, service.UserError) as exc:
        raise _user_error(exc)
    return {"changed": True}


@router.get("/admin/settings")
def admin_settings(_: Principal = Depends(require(P.SETTINGS_MANAGE))):
    return service.get_settings()


@router.put("/admin/settings/{key}")
def admin_set_setting(key: str, body: SettingUpdate, actor: Principal = Depends(require(P.SETTINGS_MANAGE))):
    try:
        return service.set_setting(key, body.value, str(actor.user_id))
    except service.UserError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
