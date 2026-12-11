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

## Task 2 — ISO 10816-3 zone calculation

- **Problem:** `agents/compliance_agent.py` computed `velocity = feature_errors["rms"] * 8.5` — an autoencoder *reconstruction error* scaled by a magic number and labelled mm/s. Not physical.
- **New method** (`services/iso_estimator.py`): real acceleration RMS (g) from the feature store → `a [m/s²] = g × 9.80665` → `v_rms = a_rms / (2πf)` → ISO 10816-3 rigid-support boundaries (Group 2: 1.4/2.8/4.5 mm/s; Group 1: 2.3/4.5/7.1). Output is a typed `IsoZoneEstimate` (new contract) labelled **"Indicative ISO zone (estimated from acceleration)"**, carrying units, reference frequency, upper bound and notes.
- **Decision — reference frequency.** Default `f = BPFO = 236.4 Hz`, computed from 2000 RPM and the ZA-2115 geometry in the IMS documentation (16 rollers/row, Pd 2.815 in, Bd 0.331 in, 15.17°); also matches published IMS values (BPFI 296.9, BSF 139.9, FTF 14.8 Hz — asserted in tests). The shaft-1× value (33.3 Hz) is always reported as a *conservative upper bound* and selectable on page 6.
  - *Why not shaft 1× as default:* the IMS accelerometers are sampled at 20 kHz and their RMS is broadband; assigning all of it to 33 Hz puts every *healthy* bearing (0.055–0.11 g → 2.6–5.2 mm/s) in Zone B–D, which contradicts the run's known-healthy first days. BPFO puts healthy baselines at 0.36–0.73 mm/s (Zone A) and BRG-01's late degradation at 2–4.4 mm/s (B–C), with the clipped snapshot escalated to D. Dataset 2 ended with an outer-race failure on bearing 1, so BPFO is the physically relevant fault frequency.
  - *Alternatives:* (a) band-limited spectral integration 10–1000 Hz — the correct method, but needs raw waveforms (`data/raw` / HDFS not available here); left as a documented limitation. (b) empirical calibration against a velocity sensor — no such data exists.
  - Both options are shown, and the limitations are written on the page and in the report's "missing evidence".
- **Data-quality rules:** RMS < 0.01 g ⇒ `SIGNAL_LOSS` / "Indeterminate". The last two snapshots of the run (06:12 and 06:22 on 2004-02-19) have RMS 0.001–0.004 g on **all four** bearings (rig stopped / dropout). The old README showcased the 06:22 snapshot as "Zone D"; that was an artefact. DAQ clipping (|V| ≥ 4.99) ⇒ estimate is a lower bound, zone escalated to D (ISO manual §3.2).
- **Contract change:** `AnomalyEventPayload.telemetry: Dict[str, float]` (optional, default empty) so callers can pass physical features; otherwise looked up from `data/processed/*_features.parquet` via new `services/feature_store.py` (fallbacks: predictions CSV, then PostgreSQL `feature_errors.telemetry`).
- Note: the feature `kurtosis` in this project is **excess** kurtosis (Gaussian = 0; BRG-01 baseline ≈ 0.4–0.6), whereas the NSK/Rexnord manuals quote Pearson kurtosis (Gaussian ≈ 3.0). Agents must not compare them directly; noted for Task 5.
- Page 6 now defaults to "Estimate from IMS acceleration data" with a snapshot slider, method/assumptions expander, defect-frequency table and an estimated-velocity timeline with zone bands; manual mm/s entry kept as a second mode.
- `services/__init__.py` made lazy (PEP 562) to break an import cycle (`agents → services.iso_estimator → services/__init__ → agents`).
- Tests: `tests/test_iso_estimator.py` (8 tests: unit conversion, defect frequencies, boundaries, labelling, monotonicity, signal-loss/clipping/missing, real-feature lookup, independence from reconstruction error). Suite: **41 passed**.

