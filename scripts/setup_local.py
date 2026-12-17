"""
AutoInfra — cross-platform setup helper (Python equivalent of scripts/setup_local.sh).

Assumes the virtualenv is already active and requirements are installed. Runs:
  1. PostgreSQL connectivity check (with an attempt to start a local service on Linux)
  2. alembic upgrade head
  3. services.db_ingest   (idempotent), then database.seed_industrial (idempotent)
  4. rag.ingest_docs      (FAISS index + technical_documents / document_chunks rows)

Optionally (--create-db) creates the role and database named in .env, connecting as a
PostgreSQL superuser (PG_SUPERUSER, default "postgres"; password from PG_SUPERPASSWORD or a prompt).
Works on Windows (PowerShell), macOS and Linux.

Usage:  python scripts/setup_local.py [--create-db] [--skip-rag] [--no-start]
        (Windows: scripts\\setup_local.ps1 -CreateDb does venv + pip + this script)
"""

from __future__ import annotations

import argparse
import getpass
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _log(msg: str) -> None:
    print(f"[setup] {msg}", flush=True)


def _try_start_postgres() -> None:
    if os.name == "nt":
        # Windows service names from the EDB installer, e.g. postgresql-x64-16 (needs an elevated shell)
        for ver in (18, 17, 16, 15, 14):
            r = subprocess.run(["net", "start", f"postgresql-x64-{ver}"], capture_output=True, text=True, check=False)
            if r.returncode == 0 or "already been started" in (r.stdout + r.stderr):
                return
        _log("Could not start PostgreSQL from here. Start it from services.msc, or in an admin PowerShell: "
             "Start-Service postgresql-x64-16")
        return
    for cmd in (["sudo", "-n", "service", "postgresql", "start"], ["service", "postgresql", "start"],
                ["brew", "services", "start", "postgresql@16"]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def _server_reachable() -> bool:
    """True if something accepts TCP connections on DB_HOST:DB_PORT (no credentials needed)."""
    import socket

    from dotenv import load_dotenv

    load_dotenv(REPO_ROOT / ".env")
    try:
        with socket.create_connection((os.getenv("DB_HOST", "localhost"), int(os.getenv("DB_PORT", "5432"))), timeout=3):
            return True
    except OSError:
        return False


def create_role_and_database() -> None:
    """Create DB_USER / DB_NAME from .env if missing, connecting as a superuser (cross-platform)."""
    import psycopg2
    from dotenv import load_dotenv
    from psycopg2 import sql

    load_dotenv(REPO_ROOT / ".env", override=True)
    host, port = os.getenv("DB_HOST", "localhost"), os.getenv("DB_PORT", "5432")
    name, user, pwd = os.getenv("DB_NAME", "autoinfra"), os.getenv("DB_USER", "autoinfra"), os.getenv("DB_PASSWORD", "")
    su = os.getenv("PG_SUPERUSER", "postgres")
    su_pwd = os.getenv("PG_SUPERPASSWORD")
    if su_pwd is None:
        su_pwd = getpass.getpass(f"Password for PostgreSQL superuser '{su}' on {host}:{port}: ")
    conn = psycopg2.connect(host=host, port=port, dbname="postgres", user=su, password=su_pwd)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (user,))
            if cur.fetchone() is None:
                cur.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD %s").format(sql.Identifier(user)), (pwd,))
                _log(f"Created role '{user}'")
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,))
            if cur.fetchone() is None:
                cur.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(name), sql.Identifier(user)))
                _log(f"Created database '{name}'")
            else:
                _log(f"Role '{user}' and database '{name}' present")
    finally:
        conn.close()


def ensure_database(allow_start: bool = True) -> None:
    from database.connection import check_db_health

    health = check_db_health()
    if not health["ok"] and allow_start:
        _log("PostgreSQL unreachable — attempting to start the local service")
        _try_start_postgres()
        for _ in range(15):
            health = check_db_health()
            if health["ok"]:
                break
            time.sleep(1)
    if not health["ok"]:
        raise SystemExit(f"PostgreSQL unavailable: {health['error']}")
    _log(f"PostgreSQL OK: {str(health['version']).split(',')[0]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skip-rag", action="store_true", help="Do not rebuild the FAISS index")
    parser.add_argument("--no-start", action="store_true", help="Do not try to start PostgreSQL")
    parser.add_argument("--create-db", action="store_true",
                        help="Create the role/database from .env as a superuser (PG_SUPERUSER / PG_SUPERPASSWORD)")
    args = parser.parse_args()

    env_file = REPO_ROOT / ".env"
    if not env_file.exists():
        shutil.copyfile(REPO_ROOT / ".env.example", env_file)
        _log("Created .env from .env.example — review DB credentials")

    if args.create_db:
        if not args.no_start and not _server_reachable():
            _try_start_postgres()
        create_role_and_database()

    ensure_database(allow_start=not args.no_start)

    _log("alembic upgrade head")
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "database" / "migrations"))
    command.upgrade(cfg, "head")

    _log("Ingesting anomaly predictions")
    from services.db_ingest import ingest_data

    ingest_data()

    _log("Seeding the industrial demonstration facility (idempotent)")
    from database.seed_industrial import seed as seed_industrial

    print(seed_industrial()["inserted"])

    _log("Model checkpoint (retrained from seed only if missing, then verified against the stored scores)")
    from ml import reproduce_checkpoint

    reproduce_checkpoint.main([])

    _log("Rebuilding priority notifications from the recorded run (idempotent)")
    from services.notification_service import backfill

    print(backfill())

    if not args.skip_rag:
        _log("Rebuilding RAG index")
        from rag.ingest_docs import run_ingestion

        run_ingestion(
            manuals_dir=str(REPO_ROOT / "data" / "manuals"),
            output_dir=str(REPO_ROOT / "outputs" / "faiss_index"),
        )
    _log("Setup complete.")


if __name__ == "__main__":
    main()
