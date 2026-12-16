"""FastAPI dependencies: who is calling, what they may do, and which bearings they may see.

A request is authenticated by `Authorization: Bearer <token>` or by the httpOnly session cookie.
Every request re-reads the user from PostgreSQL, so a deactivation, role change or password change
takes effect at once (the token carries a version number that must match the user's current one),
and a logged-out token is refused by its id.

Cookie-authenticated requests that change state (POST, PUT, PATCH, DELETE) must carry the header
`X-Requested-With: AutoInfra`. Browsers do not let another site add that header without a CORS
preflight, which this API does not grant with credentials, so this blocks cross-site request forgery.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, FrozenSet, Iterable, List, Optional

from fastapi import Depends, HTTPException, Request, status

from auth.permissions import P, SCOPED_ROLES, Role, permissions_for
from auth.security import TokenError, decode_token

SESSION_COOKIE = "autoinfra_session"
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "autoinfra"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass
class Principal:
    user_id: uuid.UUID
    full_name: str
    email: str
    role: str
    permissions: FrozenSet[P]
    assigned_assets: List[str] = field(default_factory=list)
    jti: Optional[str] = None
    expires_at: Optional[datetime] = None
    auth_time: Optional[datetime] = None
    via_cookie: bool = False

    @property
    def scoped(self) -> bool:
        """True when this user may only see their assigned bearings."""
        try:
            return Role(self.role) in SCOPED_ROLES
        except ValueError:
            return True

    def can(self, perm: P) -> bool:
        return perm in self.permissions

    def can_see(self, component_id: Optional[str]) -> bool:
        return not self.scoped or (component_id is not None and component_id in self.assigned_assets)

    def visible(self, ids: Iterable[str]) -> List[str]:
        return [i for i in ids if self.can_see(i)]


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail,
                         headers={"WWW-Authenticate": "Bearer"})


def _token_from(request: Request) -> tuple[Optional[str], bool]:
    auth = request.headers.get("authorization", "")
    if auth[:7].lower() == "bearer ":
        return auth[7:].strip() or None, False
    cookie = request.cookies.get(SESSION_COOKIE)
    return (cookie or None), bool(cookie)


def get_current_user(request: Request) -> Principal:
    """The signed-in user, or 401. Raises 503 (via the app's handlers) when PostgreSQL is down."""
    token, via_cookie = _token_from(request)
    if not token:
        raise _unauthorized("Sign in to use this endpoint.")
    try:
        claims = decode_token(token)
    except TokenError as exc:
        raise _unauthorized(str(exc))
    from auth import service

    if service.is_revoked(claims["jti"]):
        raise _unauthorized("This session has been signed out. Sign in again.")
    rec = service.load_auth_record(claims["sub"])
    if rec is None or int(claims["ver"]) != rec.token_version:
        raise _unauthorized("This session is no longer valid. Sign in again.")
    if not rec.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account is deactivated.")
    if via_cookie and request.method.upper() in UNSAFE_METHODS and \
            request.headers.get(CSRF_HEADER, "").lower() != CSRF_VALUE:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Missing X-Requested-With header on a cookie-authenticated change.")
    return Principal(
        user_id=rec.user_id, full_name=rec.full_name, email=rec.email, role=rec.role,
        permissions=permissions_for(rec.role), assigned_assets=rec.assigned_assets, jti=claims["jti"],
        expires_at=datetime.fromtimestamp(claims["exp"], timezone.utc),
        auth_time=datetime.fromtimestamp(claims.get("auth_time", claims["iat"]), timezone.utc),
        via_cookie=via_cookie,
    )


def require(*perms: P) -> Callable[..., Principal]:
    """Dependency: the caller must hold every listed permission (403 otherwise)."""
    def dep(user: Principal = Depends(get_current_user)) -> Principal:
        missing = [p.value for p in perms if not user.can(p)]
        if missing:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                                detail=f"Your role ({user.role.lower()}) does not allow this: needs {', '.join(missing)}.")
        return user
    dep.__name__ = "require_" + "_".join(p.name.lower() for p in perms)
    dep.required_permissions = perms  # type: ignore[attr-defined]  (read by the route audit test)
    return dep


def ensure_asset(user: Principal, component_id: Optional[str]) -> None:
    """403 when a scoped user (technician) asks for a bearing not assigned to them."""
    if not user.can_see(component_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"{component_id or 'This asset'} is not assigned to you.")
