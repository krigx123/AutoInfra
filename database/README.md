# Workstream 2: PostgreSQL Database & Data Architecture

## Overview
Persistent 3NF PostgreSQL 16 operational store for asset metadata, anomaly events, technician maintenance sign-offs, and technical document references.

## Implemented Modules
- `database/schema/schema.sql` — 3NF DDL (9 tables: `factories`, `machines`, `components`, `sensors`, `sensor_mappings`, `anomaly_events`, `maintenance_records`, `technical_documents`, `document_chunks`) + dashboard query indexes.
- `database/models/models.py` — SQLAlchemy 2.0 declarative ORM models.
- `database/connection.py` — Environment-configured engine, safe `get_session()` context manager, and `check_db_health()`.
- `database/migrations/` + `alembic.ini` — Clean-DB Alembic baseline migration (`5b69dc8cb7c6`).
- `database/db_service.py` (re-exported via `services/db_service.py`) — Parameterized fleet, asset, time/status-filtered anomaly, and maintenance queries.
- `database/seed_data.py` (re-exported via `services/db_ingest.py`) — Idempotent ingestion of `outputs/predictions/anomaly_predictions_shared.csv` (3,936 records, clipping flags, and telemetry metadata).

## Setup & Migration Commands
```bash
cp .env.example .env
.venv/bin/alembic upgrade head
.venv/bin/python -m services.db_ingest
```
