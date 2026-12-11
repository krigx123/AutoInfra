# Overnight Work Log — Phases 4–6

Branch: `feature/overnight-phase4-6` (created from `main` @ `4970dbc`).
Every entry: **what / why / alternatives considered**. Numbers quoted here come from commands actually run in this session.

## Step 0 — Orientation & baseline

- **Environment found:** Python 3.13.18 venv (`.venv`, empty), PostgreSQL 16 installed but stopped, Java present, 4 CPUs, no GPU.
- **PostgreSQL:** started with `service postgresql start`; created role/database `autoinfra` with a local-only password; wrote `.env` from `.env.example` (gitignored, not committed).
- **Dependency install decisions:**
  - `download.pytorch.org` is blocked by this sandbox's network policy, so the pinned `torch==2.15.0+cpu` wheel could not be fetched. **Decision:** use `torch==2.15.0` from PyPI (pulled transitively by `sentence-transformers`), which runs on CPU. Alternative (skip torch) rejected because `ml/` and `sentence-transformers` import it. `requirements/ml.txt` is left unchanged so a normal machine still gets the CPU wheel.
  - `huggingface.co` is also blocked, so `sentence-transformers/all-MiniLM-L6-v2` **cannot be downloaded here**. `rag/embedder.py` already falls back to its deterministic hashed-projection embedder. **All RAG numbers in this session were produced with the fallback embedder**, not MiniLM. This is stated again in `docs/EVALUATION.md`.
  - Added `langgraph`, `fastapi`, `uvicorn`, `httpx` (see `requirements/integration.txt`).
- **Pipeline bootstrap:** `alembic upgrade head` ✔; `python -m services.db_ingest` → `{'csv_records': 3936, 'inserted': 3936, 'skipped_existing': 0}`; `python -m rag.ingest_docs` → 23 chunks, engine `faiss`.
- **Baseline test suite:** `.venv/bin/python -m pytest -q` → **32 passed, 0 failed** (10.6 s).
- Observation: `rag/chunker.py` assigns random `uuid4` chunk IDs, so every re-ingest rewrites `chunk_metadata.json`. Fixed in Task 4 (deterministic `uuid5`), which is also required for idempotent PostgreSQL writes.

## Task 1 — Reproducible setup

- Added `scripts/setup_local.sh` (venv + requirements + `.env` + PostgreSQL check/start + optional role/DB creation with `CREATE_DB=1` + `alembic upgrade head` + `services.db_ingest` + `rag.ingest_docs`) and `scripts/setup_local.py` (same DB/RAG steps, cross-platform, for an active venv).
  - *Why both:* the shell script handles system-level things (venv, `service postgresql start`, `su postgres`); the Python script works on Windows/macOS where those commands differ. *Alternative:* a Makefile — rejected, adds a tool dependency and still needs per-OS branches.
  - The shell script tries the CPU torch index first and falls back to PyPI torch (the exact failure seen in this sandbox).
- Made RAG chunk IDs deterministic (`uuid5(document_code, chunk_index, sha256(content))`) so re-ingest no longer churns `chunk_metadata.json` and so PostgreSQL chunk rows can be upserted idempotently. Test added (`test_chunk_ids_are_deterministic`). `chunk_metadata.json` changed once (IDs only, same 23 chunks/content).
- README: all `file:///home/ashis/AutoInfra/...` links → relative; clone URL → `krigx123/AutoInfra`; added a "One-command local setup" section.
- Verified: `SKIP_PIP=1 bash scripts/setup_local.sh` and `python scripts/setup_local.py --skip-rag` both complete against the local PostgreSQL; suite: **33 passed**.
- Added `scripts/capture_screenshots.js` (Playwright) and captured **before** screenshots of all 7 pages into `docs/screenshots/before/`.

