# Workstream 2: PostgreSQL Database & Data Architecture

## Ownership
**Owner:** Teammate 1  
**Target Branch:** `feature/postgresql`  
**Dependencies:** `requirements/database.txt`

## Responsibilities
1. Establish a local PostgreSQL 16 database.
2. Implement 3NF schema tables in `schema/schema.sql` (Factories, Machines, Components, Sensors, Sensor Mappings, Anomaly Events, Maintenance Records, Technical Documents, Document Chunks).
3. Build SQLAlchemy 2.0 ORM models in `models/`.
4. Implement database migration scripts using Alembic in `migrations/`.
5. Implement query service functions in `db_service.py` to support the Streamlit dashboard.

## Development Setup (Windows or Linux)
You do **not** need Hadoop or WSL2 to work on this module.
```bash
python -m venv .venv
source .venv/bin/activate  # or: .venv\Scripts\activate on Windows
pip install -r ../requirements/database.txt
```
