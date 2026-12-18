"""The health check must reuse the cached engine: it runs on every page load, and each new engine
used to leave its pooled connections open until PostgreSQL ran out of connection slots."""
import pytest
from sqlalchemy import text

from database import connection


def _backend_connections(eng) -> int:
    with eng.connect() as c:
        return c.execute(text(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()"
        )).scalar()


def test_health_check_reuses_engine_and_does_not_leak_connections():
    if not connection.check_db_health()["ok"]:
        pytest.skip("PostgreSQL not reachable")
    eng = connection.get_engine()
    before = _backend_connections(eng)
    for _ in range(50):
        assert connection.check_db_health()["ok"]
    assert connection.get_engine() is eng
    assert _backend_connections(eng) <= before + 1


def test_refresh_disposes_previous_engine():
    if not connection.check_db_health()["ok"]:
        pytest.skip("PostgreSQL not reachable")
    old = connection.get_engine()
    with old.connect() as c:
        c.execute(text("SELECT 1"))
    assert old.pool.checkedin() >= 1
    new = connection.get_engine(force_refresh=True)
    assert new is not old
    assert old.pool.checkedin() == 0
