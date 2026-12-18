"""User accounts, technician assignments, token revocation and application settings (PostgreSQL).

Password hashes never leave this module: every public function returns `UserView` or plain dicts.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from auth.permissions import Role
from auth.security import hash_password, needs_rehash, validate_password, verify_password
from database.connection import get_session
from database.models.models import AppSetting, Component, RevokedToken, User, UserAssetAssignment

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,189}\.[^@\s]{2,}$")


class UserError(ValueError):
    """A request about a user that cannot be carried out (message is safe to show)."""


class UserNotFound(UserError):
    pass


@dataclass
class UserView:
    user_id: str
    full_name: str
    email: str
    role: str
    is_active: bool
    assigned_assets: List[str] = field(default_factory=list)
    last_login_at: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _view(u: User, assets: Iterable[str]) -> UserView:
    return UserView(str(u.user_id), u.full_name, u.email, u.role, bool(u.is_active), sorted(assets),
                    _iso(u.last_login_at), _iso(u.created_at), _iso(u.updated_at))


def normalize_email(email: str) -> str:
    e = (email or "").strip().lower()
    if not EMAIL_RE.match(e):
        raise UserError("Enter a valid email address.")
    return e


def _role(role: str) -> str:
    try:
        return Role((role or "").upper()).value
    except ValueError:
        raise UserError(f"Role must be one of {', '.join(r.value for r in Role)}.")


def _name(name: str) -> str:
    n = " ".join((name or "").split())
    if not 1 <= len(n) <= 150:
        raise UserError("Full name must be 1 to 150 characters.")
    return n


def _assets(session, user_id: uuid.UUID) -> List[str]:
    return list(session.scalars(select(UserAssetAssignment.component_id).where(UserAssetAssignment.user_id == user_id)))


def _get(session, user_id: str) -> User:
    try:
        uid = uuid.UUID(str(user_id))
    except ValueError:
        raise UserNotFound("No such user.")
    u = session.get(User, uid)
    if u is None:
        raise UserNotFound("No such user.")
    return u


# --------------------------------------------------------------------------- accounts
def create_user(full_name: str, email: str, password: str, role: str, assigned_assets: Iterable[str] = ()) -> UserView:
    full_name, email, role = _name(full_name), normalize_email(email), _role(role)
    validate_password(password, email, full_name)
    with get_session() as s:
        u = User(user_id=uuid.uuid4(), full_name=full_name, email=email, password_hash=hash_password(password),
                 role=role, is_active=True, token_version=0)
        s.add(u)
        try:
            s.flush()
        except IntegrityError:
            s.rollback()
            raise UserError("A user with this email already exists.")
        _set_assets(s, u.user_id, assigned_assets)
        s.commit()
        s.refresh(u)
        return _view(u, _assets(s, u.user_id))


def _set_assets(session, user_id: uuid.UUID, assets: Iterable[str]) -> None:
    wanted = sorted({a.strip() for a in assets if a and a.strip()})
    if wanted:
        known = set(session.scalars(select(Component.component_id).where(Component.component_id.in_(wanted))))
        unknown = [a for a in wanted if a not in known]
        if unknown:
            raise UserError(f"Unknown asset(s): {', '.join(unknown)}.")
    session.execute(delete(UserAssetAssignment).where(UserAssetAssignment.user_id == user_id))
    for a in wanted:
        session.add(UserAssetAssignment(assignment_id=uuid.uuid4(), user_id=user_id, component_id=a))


def get_user(user_id: str) -> UserView:
    with get_session() as s:
        u = _get(s, user_id)
        return _view(u, _assets(s, u.user_id))


def list_users() -> List[UserView]:
    with get_session() as s:
        users = list(s.scalars(select(User).order_by(User.role, User.email)))
        rows = s.execute(select(UserAssetAssignment.user_id, UserAssetAssignment.component_id)).all()
        by_user: Dict[uuid.UUID, List[str]] = {}
        for uid, comp in rows:
            by_user.setdefault(uid, []).append(comp)
        return [_view(u, by_user.get(u.user_id, [])) for u in users]


def _active_admins(session, excluding: Optional[uuid.UUID] = None) -> int:
    q = select(func.count()).select_from(User).where(User.role == Role.ADMIN.value, User.is_active.is_(True))
    if excluding is not None:
        q = q.where(User.user_id != excluding)
    return int(session.scalar(q) or 0)


def update_user(user_id: str, *, actor_id: Optional[str] = None, full_name: Optional[str] = None,
                role: Optional[str] = None, is_active: Optional[bool] = None,
                assigned_assets: Optional[Iterable[str]] = None) -> UserView:
    """Change name, role, status or assignments. A role or status change ends the user's sessions.

    The last active administrator cannot be demoted or deactivated, and an administrator cannot
    demote or deactivate themselves (so nobody locks the system out by accident)."""
    with get_session() as s:
        u = _get(s, user_id)
        revoke_sessions = False
        if full_name is not None:
            u.full_name = _name(full_name)
        if role is not None:
            new_role = _role(role)
            if new_role != u.role:
                if u.role == Role.ADMIN.value:
                    if actor_id and str(u.user_id) == str(actor_id):
                        raise UserError("You cannot change your own role.")
                    if _active_admins(s, excluding=u.user_id) == 0:
                        raise UserError("At least one active administrator must remain.")
                u.role = new_role
                revoke_sessions = True
        if is_active is not None and bool(is_active) != bool(u.is_active):
            if not is_active:
                if actor_id and str(u.user_id) == str(actor_id):
                    raise UserError("You cannot deactivate your own account.")
                if u.role == Role.ADMIN.value and _active_admins(s, excluding=u.user_id) == 0:
                    raise UserError("At least one active administrator must remain.")
            u.is_active = bool(is_active)
            revoke_sessions = True
        if assigned_assets is not None:
            _set_assets(s, u.user_id, assigned_assets)
        if revoke_sessions:
            u.token_version = (u.token_version or 0) + 1
        u.updated_at = datetime.now(timezone.utc)
        s.commit()
        s.refresh(u)
        return _view(u, _assets(s, u.user_id))


def set_password(user_id: str, new_password: str, current_password: Optional[str] = None) -> None:
    """Set a password. With current_password, the old one must match (self-service change).
    Every existing session of the user ends."""
    with get_session() as s:
        u = _get(s, user_id)
        if current_password is not None and not verify_password(current_password, u.password_hash):
            raise UserError("Current password is incorrect.")
        validate_password(new_password, u.email, u.full_name)
        u.password_hash = hash_password(new_password)
        u.token_version = (u.token_version or 0) + 1
        u.updated_at = datetime.now(timezone.utc)
        s.commit()


@dataclass
class AuthRecord:
    """What the request guard needs about a user (no hash)."""
    user_id: uuid.UUID
    full_name: str
    email: str
    role: str
    is_active: bool
    token_version: int
    assigned_assets: List[str]


def authenticate(email: str, password: str) -> Optional[AuthRecord]:
    """The user if email and password match an account, else None. Inactive accounts are returned
    (the caller refuses them with a distinct message only after the password matched)."""
    try:
        email = normalize_email(email)
    except UserError:
        verify_password(password, None)
        return None
    with get_session() as s:
        u = s.scalar(select(User).where(User.email == email))
        if not verify_password(password, u.password_hash if u else None):
            return None
        if needs_rehash(u.password_hash):
            u.password_hash = hash_password(password)
        if u.is_active:
            u.last_login_at = datetime.now(timezone.utc)
        s.commit()
        return AuthRecord(u.user_id, u.full_name, u.email, u.role, bool(u.is_active), int(u.token_version), _assets(s, u.user_id))


def load_auth_record(user_id: str) -> Optional[AuthRecord]:
    with get_session() as s:
        try:
            u = _get(s, user_id)
        except UserNotFound:
            return None
        return AuthRecord(u.user_id, u.full_name, u.email, u.role, bool(u.is_active), int(u.token_version), _assets(s, u.user_id))


def any_admin_exists() -> bool:
    with get_session() as s:
        return _active_admins(s) > 0


# --------------------------------------------------------------------------- revocation
def revoke_token(jti: str, user_id: uuid.UUID, expires_at: datetime) -> None:
    now = datetime.now(timezone.utc)
    with get_session() as s:
        s.execute(delete(RevokedToken).where(RevokedToken.expires_at < now))  # housekeeping
        if s.get(RevokedToken, jti) is None:
            s.add(RevokedToken(jti=jti, user_id=user_id, expires_at=expires_at))
        s.commit()


def is_revoked(jti: str) -> bool:
    with get_session() as s:
        return s.get(RevokedToken, jti) is not None


# --------------------------------------------------------------------------- application settings
# Only these keys can be set, each with its validator, so the table never holds arbitrary input.
SETTINGS_SCHEMA: Dict[str, Dict[str, Any]] = {
    "notification_webhook_paused": {"type": bool, "default": False,
                                    "description": "Pause delivery of new P1/P2 alerts to AUTOINFRA_NOTIFY_WEBHOOK "
                                                   "(alerts still appear in the app)."},
    "default_dataset": {"type": str, "default": "ims_test2", "max_len": 40,
                        "description": "Dataset preselected on the dataset generalization page."},
}


def get_setting(key: str) -> Any:
    """One setting's value (its default when unset or when the database is unreachable)."""
    spec = SETTINGS_SCHEMA[key]
    try:
        with get_session() as s:
            row = s.get(AppSetting, key)
            return row.value.get("v", spec["default"]) if row else spec["default"]
    except Exception:
        return spec["default"]


def get_settings() -> Dict[str, Any]:
    with get_session() as s:
        stored = {r.key: r.value.get("v") for r in s.scalars(select(AppSetting))}
    return {k: {"value": stored.get(k, spec["default"]), "default": spec["default"], "description": spec["description"]}
            for k, spec in SETTINGS_SCHEMA.items()}


def set_setting(key: str, value: Any, actor_id: Optional[str]) -> Dict[str, Any]:
    spec = SETTINGS_SCHEMA.get(key)
    if spec is None:
        raise UserError(f"Unknown setting '{key}'.")
    if not isinstance(value, spec["type"]):
        raise UserError(f"Setting '{key}' must be {spec['type'].__name__}.")
    if spec["type"] is str and len(value) > spec.get("max_len", 200):
        raise UserError(f"Setting '{key}' is too long.")
    with get_session() as s:
        row = s.get(AppSetting, key)
        if row is None:
            row = AppSetting(key=key, value={"v": value})
            s.add(row)
        else:
            row.value = {"v": value}
        row.updated_by = uuid.UUID(actor_id) if actor_id else None
        s.commit()
    return get_settings()
