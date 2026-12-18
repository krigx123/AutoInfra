"""Password hashing (Argon2id), password policy and JWT access tokens.

Configuration (environment or .env):
  AUTOINFRA_JWT_SECRET     HMAC key for HS256, at least 32 characters. If unset, a random key is generated
                           for this process only: tokens then stop working when the API restarts.
  AUTOINFRA_TOKEN_TTL_MIN  access-token lifetime in minutes (default 60, 5..1440)
  AUTOINFRA_SESSION_MAX_H  a session can be refreshed for at most this many hours after login (default 12)
"""
from __future__ import annotations

import logging
import os
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

logger = logging.getLogger("AutoInfra.Auth")

ISSUER = "autoinfra"
AUDIENCE = "autoinfra-api"
ALGORITHM = "HS256"

# argon2-cffi defaults follow RFC 9106's second recommended option (Argon2id, t=3, m=64 MiB, p=4).
_hasher = PasswordHasher()
# Verified against when the email is unknown, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128
_COMMON = {
    "password1234", "123456789012", "qwertyuiop12", "letmein12345", "administrator", "welcome12345",
    "changeme1234", "password123!", "autoinfra123", "autoinfra2026",
}


class PasswordPolicyError(ValueError):
    pass


def validate_password(password: str, email: str = "", full_name: str = "") -> None:
    """Raise PasswordPolicyError with a user-facing reason if the password is not acceptable."""
    if not isinstance(password, str):
        raise PasswordPolicyError("Password must be text.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordPolicyError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordPolicyError(f"Password must be at most {MAX_PASSWORD_LENGTH} characters.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise PasswordPolicyError("Password must contain at least one letter and one digit.")
    if len(set(password)) < 6:
        raise PasswordPolicyError("Password must use at least 6 different characters.")
    low = password.lower()
    if low in _COMMON:
        raise PasswordPolicyError("Password is too common.")
    local = email.split("@", 1)[0].lower()
    if len(local) >= 4 and local in low:
        raise PasswordPolicyError("Password must not contain your email name.")
    for part in re.split(r"\s+", full_name.lower()):
        if len(part) >= 4 and part in low:
            raise PasswordPolicyError("Password must not contain your name.")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: Optional[str]) -> bool:
    """Constant-work check: an unknown user (hash None) still runs one Argon2 verification."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False


# --------------------------------------------------------------------------- tokens
_EPHEMERAL_SECRET: Optional[str] = None


def _secret() -> str:
    global _EPHEMERAL_SECRET
    key = os.getenv("AUTOINFRA_JWT_SECRET", "")
    if key:
        if len(key) < 32:
            raise RuntimeError("AUTOINFRA_JWT_SECRET must be at least 32 characters.")
        return key
    if _EPHEMERAL_SECRET is None:
        _EPHEMERAL_SECRET = secrets.token_urlsafe(48)
        logger.warning("AUTOINFRA_JWT_SECRET is not set: using a random per-process key. "
                       "Sessions end when the API restarts. Set it in .env for a stable key.")
    return _EPHEMERAL_SECRET


def _int_env(name: str, default: int, lo: int, hi: int) -> int:
    try:
        v = int(os.getenv(name, default))
    except ValueError:
        v = default
    return max(lo, min(hi, v))


def token_ttl() -> timedelta:
    return timedelta(minutes=_int_env("AUTOINFRA_TOKEN_TTL_MIN", 60, 5, 1440))


def session_max_age() -> timedelta:
    return timedelta(hours=_int_env("AUTOINFRA_SESSION_MAX_H", 12, 1, 168))


@dataclass(frozen=True)
class IssuedToken:
    token: str
    jti: str
    expires_at: datetime


def issue_token(user_id: uuid.UUID, role: str, token_version: int, auth_time: Optional[datetime] = None,
                now: Optional[datetime] = None, ttl: Optional[timedelta] = None) -> IssuedToken:
    now = now or datetime.now(timezone.utc)
    exp = now + (ttl or token_ttl())
    jti = secrets.token_hex(16)
    claims = {
        "iss": ISSUER, "aud": AUDIENCE, "sub": str(user_id), "role": role, "ver": int(token_version),
        "jti": jti, "iat": int(now.timestamp()), "exp": int(exp.timestamp()),
        "auth_time": int((auth_time or now).timestamp()), "typ": "access",
    }
    return IssuedToken(jwt.encode(claims, _secret(), algorithm=ALGORITHM), jti, exp)


class TokenError(Exception):
    """The token is missing, malformed, expired or signed with another key."""


def decode_token(token: str) -> Dict[str, Any]:
    try:
        claims = jwt.decode(
            token, _secret(), algorithms=[ALGORITHM], audience=AUDIENCE, issuer=ISSUER,
            options={"require": ["exp", "iat", "sub", "jti", "ver", "aud", "iss"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Session expired. Sign in again.") from exc
    except jwt.PyJWTError as exc:
        raise TokenError("Invalid session token.") from exc
    if claims.get("typ") != "access":
        raise TokenError("Invalid session token.")
    return claims
