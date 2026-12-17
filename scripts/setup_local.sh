#!/usr/bin/env bash
# AutoInfra — reproducible local setup.
# Fresh clone -> this script -> `pytest` passes (requires a local PostgreSQL 16 server).
#
# Steps:
#   1. create .venv and install requirements (skip with SKIP_PIP=1)
#   2. create .env from .env.example if missing
#   3. check PostgreSQL is accepting connections; try to start it if not
#   4. optionally create the DB role/database (CREATE_DB=1, needs sudo / postgres user)
#   5. alembic upgrade head
#   6. python -m services.db_ingest        (idempotent)
#   7. python -m rag.ingest_docs            (rebuilds FAISS index + PostgreSQL document tables)
#
# Usage:  bash scripts/setup_local.sh            # full setup
#         SKIP_PIP=1 bash scripts/setup_local.sh  # reuse an existing .venv
#         CREATE_DB=1 bash scripts/setup_local.sh # also create role + database from .env values
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
PY="${PYTHON:-python3}"
VENV="$REPO_ROOT/.venv"

log() { printf '\033[1;36m[setup]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[setup] ERROR:\033[0m %s\n' "$*" >&2; exit 1; }

# 1. Python environment -------------------------------------------------------
if [[ ! -x "$VENV/bin/python" ]]; then
  log "Creating virtualenv at .venv"
  "$PY" -m venv "$VENV"
fi
if [[ "${SKIP_PIP:-0}" != "1" ]]; then
  log "Installing Python requirements (core + ml; CPU torch preferred)"
  "$VENV/bin/pip" install -q --upgrade pip
  "$VENV/bin/pip" install -q -r requirements.txt
  # CPU torch wheel index; if unreachable, fall back to the default PyPI torch build.
  if ! "$VENV/bin/pip" install -q --retries 0 --timeout 10 --extra-index-url https://download.pytorch.org/whl/cpu -r requirements/ml.txt; then
    log "CPU wheel index unreachable — installing ml requirements without the +cpu torch pin"
    grep -v '^torch' requirements/ml.txt > "$REPO_ROOT/.ml_requirements_notorch.txt"
    "$VENV/bin/pip" install -q torch -r "$REPO_ROOT/.ml_requirements_notorch.txt"
    rm -f "$REPO_ROOT/.ml_requirements_notorch.txt"
  fi
fi

# 2. Environment file -----------------------------------------------------------
if [[ ! -f .env ]]; then
  log "No .env found — copying .env.example (edit DB_PASSWORD before production use)"
  cp .env.example .env
fi
set -a; source .env; set +a
: "${DB_HOST:?DB_HOST missing in .env}" "${DB_PORT:?}" "${DB_NAME:?}" "${DB_USER:?}" "${DB_PASSWORD:?}"

# 3. PostgreSQL server ------------------------------------------------------------
pg_ready() { pg_isready -h "$DB_HOST" -p "$DB_PORT" >/dev/null 2>&1; }
if command -v pg_isready >/dev/null 2>&1; then
  if ! pg_ready; then
    log "PostgreSQL not accepting connections on $DB_HOST:$DB_PORT — trying to start it"
    if command -v service >/dev/null 2>&1; then
      (sudo -n service postgresql start || service postgresql start) >/dev/null 2>&1 || true
    fi
    if ! pg_ready && command -v brew >/dev/null 2>&1; then
      brew services start postgresql@16 >/dev/null 2>&1 || true
    fi
    for _ in $(seq 1 15); do pg_ready && break; sleep 1; done
    pg_ready || die "PostgreSQL is not running. Start it manually (e.g. 'sudo service postgresql start') and re-run."
  fi
  log "PostgreSQL is accepting connections on $DB_HOST:$DB_PORT"
else
  log "pg_isready not found — assuming PostgreSQL is reachable at $DB_HOST:$DB_PORT"
fi

# 4. Optional role / database creation ------------------------------------------
if [[ "${CREATE_DB:-0}" == "1" ]]; then
  log "Creating role '$DB_USER' and database '$DB_NAME' if missing (needs postgres superuser)"
  as_pg() { if [[ "$(id -u)" == "0" ]]; then su postgres -c "$1"; else sudo -u postgres bash -c "$1"; fi; }
  as_pg "psql -tAc \"SELECT 1 FROM pg_roles WHERE rolname='$DB_USER'\" | grep -q 1 || psql -c \"CREATE ROLE $DB_USER LOGIN PASSWORD '$DB_PASSWORD';\""
  as_pg "psql -tAc \"SELECT 1 FROM pg_database WHERE datname='$DB_NAME'\" | grep -q 1 || psql -c \"CREATE DATABASE $DB_NAME OWNER $DB_USER;\""
fi

# 5-7. Schema, data, documents ---------------------------------------------------
log "Verifying database connection"
"$VENV/bin/python" -m database.connection
log "Applying Alembic migrations"
"$VENV/bin/alembic" upgrade head
log "Ingesting anomaly predictions (idempotent)"
"$VENV/bin/python" -m services.db_ingest
log "Seeding the industrial demonstration facility (idempotent)"
"$VENV/bin/python" -m database.seed_industrial
log "Model checkpoint (retrained from seed only if missing, then verified)"
"$VENV/bin/python" -m ml.reproduce_checkpoint
log "Rebuilding priority notifications from the recorded run (idempotent)"
"$VENV/bin/python" -m services.notification_service
log "Rebuilding FAISS index and PostgreSQL document tables"
"$VENV/bin/python" -m rag.ingest_docs

log "Done. Next: '.venv/bin/python -m pytest -q'  |  '.venv/bin/python scripts/run_app.py'"
