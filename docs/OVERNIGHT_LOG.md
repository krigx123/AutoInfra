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

## Task 3 — Risk engine (`risk/risk_engine.py`)

- Deterministic 0–100 score = `100 × Σ wᵢ·sᵢ` over six factors; every factor returns raw value, sub-score, weight, points and a one-line explanation (`RiskFactorContribution`), wrapped in the new frozen `RiskAssessmentPayload` contract (immutable → an LLM provider cannot overwrite the score; tested).
- Weights (config dict `DEFAULT_RISK_CONFIG`, version `risk-v1.0`): error_ratio 0.30, persistence 0.25, trend 0.15, iso_zone 0.15, clipping 0.05, history 0.10.
  - *Why these:* the model's own evidence (how far beyond the calibrated Q99 cutoff, and whether it is sustained) carries most weight (0.55); physics (ISO estimate) and dynamics (trend) are corroborating (0.30); clipping is mostly handled by a level floor so its additive weight is small; history is low because the IMS run contains only one episode per bearing. *Alternative:* learned weights (logistic regression) — rejected: no failure labels beyond one run, and the brief asks for explainable, documented weights.
- Normalisations: ratio → `log10(r)/log10(100)` (log because errors span 4 orders of magnitude: 0.001 … 2553); persistence = fraction of the last 12 windows (2 h); trend = OLS slope of `log10(max(error, threshold))` in decades/hour, saturating at +0.25. *Decision:* flooring at the threshold so that sub-threshold noise has zero trend — the first version without the floor scored 12/100 on a healthy day purely from noise.
- Level bands 25/50/75; escalation floors (monotone): DAQ clipping or indicative Zone D ⇒ at least HIGH.
- Signal-loss windows (last 2 snapshots) are scored but carry `data_quality="SIGNAL_LOSS"` and an explicit warning in the summary, because their huge reconstruction errors come from a dead signal.
- Observed on real data (`risk_trend`, every window): BRG-01 LOW 645 / MEDIUM 130 / HIGH 195 / CRITICAL 14 windows; BRG-03 LOW 982 / HIGH 2. BRG-01 at 2004-02-19 06:02 → 73.7 (HIGH); at 2004-02-14 06:02 → 0.0 (LOW).
- `services/history_service.py` (shared with Task 4): `derive_fault_episodes` = maximal runs of POTENTIAL_ANOMALY windows bridging ≤1 NORMAL gap, ≥3 anomalous windows; shorter runs are "isolated alerts". *Alternatives:* fixed time-window clustering (rejected: arbitrary boundaries) or requiring zero gaps (rejected: BRG-01's degradation flickers around the threshold and would fragment into dozens of "episodes"). Result: one episode per bearing (BRG-01 starts 2004-02-16 21:12, 343 anomalous windows).
- History factor counts episodes that *ended before* the current 2-hour window — so it is 0 everywhere in this single-run dataset. Kept deliberately rather than inflating it with the ongoing episode (that is already covered by persistence).
- Tests: `tests/test_risk_engine.py` (17) and `tests/test_history_service.py` (4).

## Task 4 — Historical knowledge

- (a) `services/history_service.get_asset_history(asset_id, until=None)` → `AssetHistory` (episodes + isolated-alert count + `maintenance_records` rows from PostgreSQL, **never synthetic**). Source is PostgreSQL; if unreachable it falls back to the predictions CSV and reports `source="csv_fallback"`. Exposed as `services.get_asset_history`.
- (b) `rag/db_sync.py` + Step 4/4 in `rag.ingest_docs`: idempotent upsert of `technical_documents` (id = uuid5(document_code), `ON CONFLICT (document_code) DO UPDATE`) and `document_chunks` (id = the same deterministic chunk id stored in FAISS metadata, `ON CONFLICT (chunk_id) DO UPDATE`), plus deletion of stale chunks of re-synced documents. `--no-db` skips it; an unreachable DB prints a warning instead of failing the FAISS build. Verified twice in a row: 3 documents / 23 chunks / 0 stale removed.
  - *Alternative:* store FAISS row ids in PostgreSQL and hydrate text from the DB at query time (master plan §6). Not done: it would make every retrieval depend on PostgreSQL; instead chunk ids are shared, and `chunk_exists_in_postgres()` lets the evaluation verify that each cited chunk really exists in the DB.
- (c) `services.rag_service.retrieve_evidence(query, top_k=4, min_similarity=None)` — the master plan's named API. *Decision:* cut-off 0.45 (plan value, calibrated for MiniLM) when MiniLM is active, 0.25 when the hashed fallback is active; with the fallback, clearly relevant chunks score 0.3–0.6 (measured on 6 probe queries), so 0.45 would drop real evidence.
- Index provenance: `rag.ingest_docs` now writes `outputs/faiss_index/index_manifest.json` (embedding engine, dims, chunking params); `RAGEngine` logs a warning if the query embedder differs from the index's. The FAISS build also refreshes `manuals.index.npy` with the identical vectors (previously the committed `.npy` differed from the FAISS file by up to 0.024 per component).
- Chunks now record `source_file`; `rag/chunker.py` prefers `import pymupdf` (silences the `fitz` deprecation warning).
- Tests: `tests/test_rag_db_sync.py` (3). Suite: **65 passed**.

