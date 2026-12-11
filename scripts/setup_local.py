"""
AutoInfra — cross-platform setup helper (Python equivalent of scripts/setup_local.sh).

Assumes the virtualenv is already active and requirements are installed. Runs:
  1. PostgreSQL connectivity check (with an attempt to start a local service on Linux)
  2. alembic upgrade head
  3. services.db_ingest   (idempotent)
  4. rag.ingest_docs      (FAISS index + technical_documents / document_chunks rows)

Usage:  python scripts/setup_local.py [--skip-rag] [--no-start]
"""

from __future__ import annotations

import argparse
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
    for cmd in (["sudo", "-n", "service", "postgresql", "start"], ["service", "postgresql", "start"]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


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
    args = parser.parse_args()

    env_file = REPO_ROOT / ".env"
    if not env_file.exists():
        shutil.copyfile(REPO_ROOT / ".env.example", env_file)
        _log("Created .env from .env.example — review DB credentials")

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
