"""
AutoInfra: PostgreSQL Connection & Session Management
Provides environment-driven SQLAlchemy 2.0 engine creation, safe session context
management, and database health verification.
"""

from contextlib import contextmanager
import logging
import os
from pathlib import Path
from typing import Any, Dict, Generator, Optional

from dotenv import load_dotenv
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger("AutoInfra.Database")

BASE_DIR = Path(__file__).resolve().parent.parent


class DatabaseConfigError(ValueError):
    """Raised when required PostgreSQL environment variables are missing."""


def get_database_url(reload_env: bool = False) -> str:
    """Build PostgreSQL connection URL from environment variables or DATABASE_URL."""
    if reload_env or not os.getenv("DB_HOST"):
        load_dotenv(BASE_DIR / ".env")

    explicit_url = os.getenv("DATABASE_URL")
    if explicit_url:
        return explicit_url

    db_host = os.getenv("DB_HOST")
    db_port = os.getenv("DB_PORT")
    db_name = os.getenv("DB_NAME")
    db_user = os.getenv("DB_USER")
    db_password = os.getenv("DB_PASSWORD")

    missing = [
        name
        for name, val in [
            ("DB_HOST", db_host),
            ("DB_PORT", db_port),
            ("DB_NAME", db_name),
            ("DB_USER", db_user),
            ("DB_PASSWORD", db_password),
        ]
        if not val
    ]
    if missing:
        raise DatabaseConfigError(
            f"Missing PostgreSQL environment configuration: {', '.join(missing)}. "
            "Set them in .env (see .env.example)."
        )

    return f"postgresql+psycopg2://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"


_engine: Optional[Engine] = None
_session_factory: Optional[sessionmaker[Session]] = None


def get_engine(force_refresh: bool = False) -> Engine:
    """Return a cached SQLAlchemy 2.0 Engine instance."""
    global _engine, _session_factory
    if _engine is None or force_refresh:
        url = get_database_url(reload_env=force_refresh)
        previous = _engine
        _engine = create_engine(url, pool_pre_ping=True, echo=False)
        _session_factory = sessionmaker(
            bind=_engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
        if previous is not None:
            # Close the old pool's idle connections now. Without this, each refresh left a pool's
            # connections open until garbage collection, and PostgreSQL ran out of connection slots.
            previous.dispose()
    return _engine


def SessionLocal() -> Session:
    """Create a new SQLAlchemy Session bound to the configured engine."""
    global _session_factory
    if _session_factory is None:
        get_engine()
    assert _session_factory is not None
    return _session_factory()


@contextmanager
def get_session() -> Generator[Session, None, None]:
    """Safe context manager that commits on success, rolls back on error, and always closes."""
    session = SessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_db_health() -> Dict[str, Any]:
    """Verify PostgreSQL connectivity without raising unhandled exceptions."""
    try:
        # This runs on every page load and on many API requests, so reuse the cached engine and build
        # a new one only when the connection settings changed.
        url = make_url(get_database_url(reload_env=True))
        eng = _engine if _engine is not None and _engine.url == url else get_engine(force_refresh=True)
        with eng.connect() as connection:
            version = connection.execute(text("SELECT version()")).scalar()
        return {"ok": True, "version": str(version), "error": None}
    except Exception as exc:
        logger.warning("Database health check failed: %s", exc)
        return {"ok": False, "version": None, "error": str(exc)}


def test_connection() -> None:
    """CLI helper to verify PostgreSQL connectivity."""
    health = check_db_health()
    if not health["ok"]:
        raise RuntimeError(f"PostgreSQL connection failed: {health['error']}")
    print("PostgreSQL connection successful!")
    print(health["version"])


# Preserve module-level `engine` when environment is configured (e.g., Alembic / scripts)
try:
    engine = get_engine()
except DatabaseConfigError:
    engine = None  # Deferred until .env / environment variables are provided


if __name__ == "__main__":
    test_connection()
