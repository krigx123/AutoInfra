"""Shared test setup.

Tests assert on the deterministic pipeline, so a developer's `.env` (for example
AUTOINFRA_AGENT_PROVIDER=gemini) must not switch the agents to a live LLM during
`pytest`. Set AUTOINFRA_TEST_LLM=1 to run the suite with your configured provider.
Tests that exercise the LLM path pass their provider explicitly with a local mock.
"""
import os

if not os.environ.get("AUTOINFRA_TEST_LLM"):
    os.environ["AUTOINFRA_AGENT_PROVIDER"] = "deterministic"


# --------------------------------------------------------------------------- authentication
# The API now requires a signed-in user. Tests written before authentication exercise the routes'
# behaviour, not access control, so they run as a real administrator account created for the session
# (dependency override of get_current_user). Tests marked `real_auth` (tests/test_auth*.py) get no
# override and sign in through /auth/login like any client.
import secrets
import uuid

import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "real_auth: run without the signed-in-administrator override")


_TEST_USERS: list[str] = []


def make_test_user(role: str, assets=(), password: str | None = None):
    """Create an account for a test; it is deleted at the end of the session. Returns (UserView, password)."""
    from auth import service

    password = password or f"T3st-{secrets.token_urlsafe(12)}"
    tag = uuid.uuid4().hex[:10]
    u = service.create_user(f"Pytest {role.title()} {tag}", f"pytest-{role.lower()}-{tag}@autoinfra.test", password, role, assets)
    _TEST_USERS.append(u.user_id)
    return u, password


@pytest.fixture(scope="session")
def test_admin():
    try:
        from services.db_service import check_database_health

        if not check_database_health()["ok"]:
            return None
        u, _ = make_test_user("ADMIN")
        return u
    except Exception:
        return None


@pytest.fixture(autouse=True)
def _signed_in_admin(request):
    import sys

    if request.node.get_closest_marker("real_auth") or not any(
            m.startswith(("api", "fastapi")) for m in sys.modules):
        yield
        return
    from api.main import app
    from auth.deps import Principal, get_current_user
    from auth.permissions import permissions_for

    admin = request.getfixturevalue("test_admin")
    uid = uuid.UUID(admin.user_id) if admin else uuid.uuid4()
    principal = Principal(user_id=uid, full_name=admin.full_name if admin else "Pytest Admin",
                          email=admin.email if admin else "pytest-admin@autoinfra.test", role="ADMIN",
                          permissions=permissions_for("ADMIN"))
    app.dependency_overrides[get_current_user] = lambda: principal
    yield
    app.dependency_overrides.pop(get_current_user, None)


def pytest_sessionfinish(session, exitstatus):
    """Delete every account the tests created. Matched by the reserved test domain, so it works even when
    a test module reached this file under a second import name (tests.conftest)."""
    try:
        from sqlalchemy import delete

        from database.connection import get_session
        from database.models.models import User

        with get_session() as s:
            s.execute(delete(User).where(User.email.like("pytest-%@autoinfra.test")))
            s.commit()
    except Exception as exc:  # database down: nothing was created
        print(f"[conftest] test accounts not cleaned up: {exc}")
