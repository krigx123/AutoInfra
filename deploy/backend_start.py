"""
Container start-up for the AutoInfra API (Dockerfile.backend). Runs on every start; every step is idempotent.

  1. Wait for PostgreSQL (DATABASE_URL, or DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD).
  2. Apply the Alembic migrations (see migrate() for the one known quirk of a brand-new database).
  3. Load the recorded IMS predictions, the industrial demonstration plant and the alert history.
  4. Register the reference manuals in technical_documents / document_chunks, and rebuild the search
     index only if it was built with a different text encoder than the one available now.
  5. Optionally create the first administrator (AUTOINFRA_ADMIN_EMAIL, AUTOINFRA_ADMIN_NAME and
     AUTOINFRA_BOOTSTRAP_PASSWORD all set; skipped once any administrator exists).
  6. exec uvicorn on 0.0.0.0:$PORT (default 8000).

Nothing here changes a model, a threshold, a migration or a stored result.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

# Revision whose tables schema.sql (applied by the baseline revision) already creates. On an empty
# database `alembic upgrade head` therefore stops at f4a9c2d71e08 with "relation users already exists".
AUTH_REVISION, BEFORE_AUTH = "f4a9c2d71e08", "e2b8d4a61c35"
AUTH_TABLES = ("users", "user_asset_assignments", "revoked_tokens", "app_settings")


def log(msg: str) -> None:
    print(f"[start] {msg}", flush=True)


def wait_for_db(timeout_s: int = 180) -> None:
    from database.connection import check_db_health

    deadline = time.time() + timeout_s
    while True:
        h = check_db_health()
        if h.get("ok"):
            log(f"PostgreSQL OK: {str(h.get('version', '')).split(',')[0]}")
            return
        if time.time() > deadline:
            raise SystemExit(f"PostgreSQL unavailable after {timeout_s}s: {h.get('error')}")
        log("waiting for PostgreSQL ...")
        time.sleep(3)


def migrate() -> None:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect, text

    from database.connection import get_engine

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "database" / "migrations"))

    def current() -> str | None:
        with get_engine().connect() as c:
            if not inspect(c).has_table("alembic_version"):
                return None
            return c.execute(text("SELECT version_num FROM alembic_version")).scalar()

    rev = current()
    log(f"database revision: {rev or 'none (empty database)'}")
    if rev is None or rev == BEFORE_AUTH:
        command.upgrade(cfg, BEFORE_AUTH)
        with get_engine().connect() as c:
            have = [t for t in AUTH_TABLES if inspect(c).has_table(t)]
        if len(have) == len(AUTH_TABLES):
            # The baseline already created exactly the objects f4a9c2d71e08 would create; record it as applied.
            log(f"authentication tables already created by schema.sql; stamping {AUTH_REVISION}")
            command.stamp(cfg, AUTH_REVISION)
    command.upgrade(cfg, "head")
    log(f"database revision now: {current()}")


def seed() -> None:
    from database.seed_industrial import seed as seed_industrial
    from services.db_ingest import ingest_data
    from services.notification_service import backfill

    log("loading recorded IMS predictions (idempotent)")
    ingest_data()
    log("seeding the industrial demonstration plant (idempotent)")
    seed_industrial()
    log("rebuilding alerts from the recorded run (idempotent)")
    backfill()


def manuals() -> None:
    from rag.embedder import DenseEmbedder

    index_dir = ROOT / "outputs" / "faiss_index"
    manifest = json.loads((index_dir / "index_manifest.json").read_text()) if (index_dir / "index_manifest.json").exists() else {}
    engine = DenseEmbedder().engine_name
    if manifest.get("embedding_engine") != engine:
        log(f"search index built with {manifest.get('embedding_engine')!r}, queries use {engine!r}: rebuilding")
        from rag.ingest_docs import run_ingestion

        run_ingestion(manuals_dir=str(ROOT / "data" / "manuals"), output_dir=str(index_dir))
        return
    log(f"search index matches the query encoder ({engine}); registering manuals in PostgreSQL")
    from rag.chunker import DEFAULT_CHUNK_SIZE, chunk_all_documents
    from rag.db_sync import sync_chunks_to_postgres

    chunks = chunk_all_documents(ROOT / "data" / "manuals", chunk_size=manifest.get("chunk_size", DEFAULT_CHUNK_SIZE),
                                 overlap=manifest.get("overlap", 100))
    print(sync_chunks_to_postgres(chunks, manuals_dir=ROOT / "data" / "manuals", prune=True), flush=True)


def first_admin() -> None:
    email, name = os.getenv("AUTOINFRA_ADMIN_EMAIL"), os.getenv("AUTOINFRA_ADMIN_NAME")
    if not (email and name and os.getenv("AUTOINFRA_BOOTSTRAP_PASSWORD")):
        return
    r = subprocess.run([sys.executable, "-m", "auth.bootstrap_admin", "--email", email, "--name", name],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True)
    out = (r.stdout + r.stderr).strip().splitlines()
    log("first administrator: " + (out[-1] if out else f"exit {r.returncode}"))


def main() -> None:
    wait_for_db()
    migrate()
    seed()
    if os.getenv("AUTOINFRA_SKIP_RAG_SYNC") != "1":
        manuals()
    first_admin()
    port = os.getenv("PORT", "8000")
    log(f"starting uvicorn on 0.0.0.0:{port}")
    os.execvp(sys.executable, [sys.executable, "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", port,
                               "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"])


if __name__ == "__main__":
    main()
