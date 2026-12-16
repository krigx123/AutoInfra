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

## Task 5 — LangGraph multi-agent workflow (`agents/graph.py`)

- `StateGraph(IncidentState)`: `START → diagnostic → history → maintenance → compliance → risk → report → END` (langgraph 1.3.2). Node logic reuses the existing agent classes; each node is timed into `workflow_trace`. If `langgraph` is missing, the same node functions run sequentially (`workflow_engine="sequential-fallback"`).
- **Diagnostic node** = existing `AnomalyInterpretationAgent` (feature attribution, clipping warning) + new `agents/diagnostic_agent.py` producing `DiagnosisPayload` (hypothesis, fault code, confidence 0–1 with breakdown, cited `EvidenceCitation`s, rationale, alternatives).
  - Hypothesis rules mirror the NSK troubleshooting matrix and are computed against each bearing's **own healthy train-split baseline** (RMS ratio, excess-kurtosis z-score). Kurtosis is "elevated" only if z ≥ 3 *and* Pearson kurtosis (excess + 3) > 4.0 — this fixes the excess-vs-Pearson mismatch noted in Task 2 (BRG-03's healthy excess kurtosis is 1.5, so an absolute rule would misfire).
  - Confidence = 0.30·model + 0.30·physical + 0.20·persistence + 0.20·literature, ×0.9 if clipped, **capped at 0.90** (telemetry alone never confirms a fault). *Alternative:* probability calibration (Platt/isotonic) — impossible without labelled faults; the rule is documented instead and its breakdown is shown.
  - Signal-loss snapshots get `SIGNAL_LOSS` ("not a measured bearing condition") instead of a fault.
- **History node** = `get_asset_history(asset, until=event time)` (tool node). **Maintenance/Compliance** = existing agents, now returning `chunk_id` with every citation. **Risk node** = `compute_risk` on the event (event error/threshold/clipping are authoritative). **Report node** = `ReportGenerationAgent` + new `agents/rca.py` + citation collector + provider.
- **Citation hygiene fixes (found while building the groundedness check):**
  - The maintenance agent previously appended an "Acoustic Stethoscopy" directive with a *hard-coded* citation "NSK Guide p.2" that was never retrieved (and p.2 is about temperature/grease). It is now added only if a retrieved chunk contains "stethoscopy" and cites that chunk (ISO p.3).
  - Compliance checklist items now each cite the specific ISO chunk that states the claim (zone thresholds → p.2 chunk with "mm/s"; LOTO/14 days → p.3; DAQ clause → p.3 §3.2).
- **RCA section**: problem statement, timeline (first threshold crossing, episode start, 10×/100× error, first clipping — each with an `anomaly_events:` or `episode:` reference), probable root cause (diagnosis + OEM "Root Cause:" text extracted only from a subsection that names the same failure mode — first attempt split on any "d.d" and picked up "3.0 prior…", fixed to line-start headings), contributing factors (episode + top risk drivers), corrective actions (cited), verification required.
- **LLM path**: provider prompt now includes diagnosis + risk factors and says "explain, do not change". New `guard_llm_text` rejects any LLM narrative containing numbers absent from the grounded report (falls back to deterministic and records why). Not exercised live — no API key in this environment; covered by a fake-provider test.
- `AgentOrchestrator.generate_incident_report` now runs the graph; the old sequential path is kept as `generate_incident_report_legacy` (used as a baseline in Phase 6). `agents/report_render.py` renders Markdown/JSON for dashboard, API and demo.
- Late-stage BRG-01 event (2004-02-19 04:12:39, error 126.66): ADVANCED_SPALLING, confidence 0.90, risk 75.0 (CRITICAL), indicative Zone B (2.31 mm/s), 12 citations.
- Tests: `tests/test_graph_workflow.py` (11). Suite: **76 passed**.

## Task 6 — FastAPI service (`api/`)

- `api/main.py` routes: `GET /health`, `/assets`, `/assets/{id}/history`, `/anomalies` (bearing_id, status [validated enum], start, end, limit), `/evidence?q=&top_k=`, `POST /diagnose`, `GET /risk/{bearing_id}?timestamp=`, `POST /signoff`. `api/schemas.py` holds Pydantic models mirroring every contract (event, chunk, citation, diagnosis, risk factor/assessment, report, episode, history, sign-off).
- *Decision:* `POST /diagnose` accepts either a full event payload or `{component_id, timestamp}` of an event stored in PostgreSQL (convenient for the dashboard/demo; the stored event also brings its physical telemetry). DB-backed routes return **503** with a setup hint if PostgreSQL is down instead of a stack trace; `/evidence` and `/risk` keep working from the FAISS index / CSV fallback.
- *Decision:* sign-off writes to the existing `maintenance_records` table (description carries technician id, action, confirmed-fault flag, event ref) rather than adding a migration for the master plan's extra columns — keeps the schema stable for teammates; noted as a follow-up.
- Run: `.venv/bin/uvicorn api.main:app --port 8000` → docs at `/docs`. Verified live with uvicorn (`/health` → status ok, `/risk/BRG-01` → 75.0 CRITICAL at 04:12:39).
- Tests: `tests/test_api.py` (7, FastAPI TestClient, includes a sign-off round-trip that deletes its own record).


## Task 7 — Dashboard revamp

**Design plan (frontend-design skill, reviewed against the brief before building).**
- Direction: an *annunciator HMI* in the spirit of ISA-101 high-performance HMI: a calm graphite
  screen where colour is reserved for abnormal states, so a lit tile means "look here".
  Rejected alternative: generic "dark mode + neon accent" (reads as a template, and neon on
  every chart defeats the purpose of status colour).
- Palette: graphite `#1A1F24` (screen), panel `#232A31`, rule `#36404A`, ink `#DCE2E8`, muted
  `#8995A1`. Status colours only: normal `#7FA89B` (muted sage, deliberately not bright green),
  advisory `#D9A441`, critical `#E0524F`, indeterminate / signal loss `#9A8FBF`, info / selection
  `#6F9FD8`.
- Type: Barlow Semi Condensed (display, headings, figures) + Barlow (body); tabular numerals
  everywhere so figures line up. Both are DIN-like industrial faces, which suits a plant screen.
- Signature element: the **bearing annunciator panel** on the fleet overview (one tile per
  bearing, lamp + state + risk/ISO/episode lines). Everything else stays quiet: KPI strip is
  ruled figures, not cards; sentence case; no all-caps eyebrows; no middle-dot meta strings.
- Charts: one Plotly template `autoinfra` (registered as default in `dashboard/utils/charts.py`)
  using the same palette; threshold drawn as an amber dashed line, anomalies as red markers,
  clipping as amber diamonds, split boundaries as dotted rules.
- Navigation: `st.navigation` with three task groups (Monitor / Diagnose / Act) instead of the
  numbered file list.

**Decisions.**
- Theme lives in `.streamlit/config.toml` (base colours) + `dashboard/assets/autoinfra.css`
  (injected once per page by `dashboard/utils/ui.inject_theme`). Shared components in
  `dashboard/utils/ui.py` (page header, section, badge, KPI strip, annunciator, callout,
  facts panel, meter). Reduced-motion is respected for the critical-lamp flash.
- Fleet tiles show each bearing on its **last snapshot with usable signal**; the final two
  near-zero snapshots are called out as signal loss instead of colouring every tile critical.
  Same rule for default selections on the inspector and report pages.
- New **Risk assessment** page (`dashboard/pages/8_risk_assessment.py`): gauge, points-by-factor
  bar (contribution vs weight), per-factor table with the engine's explanations, and the risk
  trend over the run.
- Report page shows diagnosis + confidence meter + confidence breakdown + rationale + evidence,
  risk summary, RCA (problem, timeline, root cause, contributing factors, verification), actions,
  checklist, a sources table, Markdown/JSON downloads, and the sign-off form (writes
  `maintenance_records`; uses `POST /signoff` when `AUTOINFRA_API_URL` is set).
- `dashboard/utils/api_client.py`: if `AUTOINFRA_API_URL` is set, report / risk / evidence calls
  go to the FastAPI service; otherwise services are called in-process.
- Fixed during visual review: material icon names rendering as text (CSS font override hit the
  icon spans), contradictory Zone C wording ("not permitted, act now" + "within 14 days"),
  clipped bar labels, markdown italics swallowing `*` in the rationale, middle dots / em dashes
  in chart titles. `use_container_width` replaced by `width="stretch"` (deprecation).
- Screenshots: `scripts/capture_screenshots.js` (Playwright). It grows the viewport to the
  content height because Streamlit scrolls inside its own container. Before: `docs/screenshots/before/`
  (old UI, viewport-only), after: `docs/screenshots/after/` incl. a generated report.
- Tests: page 8 added to the AppTest render list; new test clicks "Generate report" on page 7.
  Result: **85 passed**.

## Task 8 — Phase 6 evaluation

Scripts in `evaluation/`, results in `outputs/evaluation_phase6/`, write-up in `docs/EVALUATION.md`.

- **Proxy labels (ML).** Positives = last K BRG-01 test snapshots (K = 50/100/200/300); negatives =
  BRG-02/03/04 test snapshots. Primary protocol excludes the earlier BRG-01 transition windows
  (alternative "strict" protocol counts them as negatives; both reported). Signal-loss snapshots
  (RMS < 0.01 g) excluded by default (variant keeps them). Why: the brief's definition, plus
  avoiding scoring rig-stop artefacts as detections. Alternative considered: label by episode
  start — rejected as circular (episodes are derived from the same alarms).
- **Lead time** = first run of P consecutive anomalous test snapshots (P = 3 matches the episode
  definition; P = 6 also reported) to end of run; also to first DAQ clipping.
- **Spark.** No raw IMS / HDFS here → synthetic files in the exact raw format (984 × 20,480 × 4,
  524 MB) under git-ignored `data/raw/synthetic_ims_2nd_test/`, unchanged `extract_features`,
  Spark `local[*]`. Labelled synthetic everywhere. `--raw-dir` runs it on real files.
- **RAG labels** written from the chunk metadata before running the retriever; relevance at
  (document, page) level because chunks overlap within a page. Cut-off disabled for ranking
  metrics; production cut-off reported separately.
- **Grounding checker** (`evaluation/grounding.py`): chunk existence (index + PostgreSQL), page
  match, verbatim excerpt, and unit-bearing numbers must appear in retrieved text or the system's
  own measurements. First version accepted a fabricated 7.9 mm/s because it equals a rounded
  Pearson kurtosis (7.892) — documented as a rounding-tolerant lower bound; timestamps/UUIDs/IDs
  removed from the number pool to reduce collisions; tests use a forged directive.
- **Comparison.** No LLM key → deterministic stand-ins A (template, no RAG), B (legacy RAG
  pipeline), C (full workflow). Added `agents.provider.llm_complete` so LLM-only / LLM+RAG QA runs
  automatically when a key is set. Added escalation comparison vs proxy labels (risk engine vs
  severity rule vs raw alarm).
- Tests: `tests/test_evaluation_grounding.py` (3), `tests/test_evaluation_ml.py` (3). Full suite: **91 passed**.

## Task 9 — End-to-end demo

- `scripts/run_demo.py`: picks the last flagged BRG-01 snapshot with usable signal
  (2004-02-19 06:02:39; the 06:12/06:22 snapshots are signal loss), runs
  `AgentOrchestrator.generate_incident_report` (LangGraph workflow) and prints anomaly →
  diagnosis → retrieved evidence → safety/compliance requirement → risk → RCA, then saves
  `outputs/demo/incident_BRG-01_20040219T060239.{md,json}`. Uses the predictions CSV for the
  event so it runs without PostgreSQL; history uses the DB when reachable.
- Result in this run: ADVANCED_SPALLING, confidence 0.90, risk 73.7/100 HIGH, Zone C (3.19 mm/s est.).
- Wording fix found while reading the demo output: the Zone C checklist directive said
  "Immediate remedial action / inspection required" while the cited ISO text says continuous
  operation is not recommended and remedial action within 14 days. Directive is now zone-specific
  and follows the cited text. (Phase 6 evaluation ran before this wording change; the change adds
  no numbers, so groundedness/hallucination results are unaffected.)
- Test: `tests/test_run_demo.py`. Full suite: **92 passed**.

## Task 10 — Docs

- README rewritten around the new architecture (mermaid diagram with LangGraph nodes, risk engine,
  ISO estimator, history, API, dashboard), commands for API / demo / evaluation, per-file test
  table (92 tests), Phase 6 key numbers (copied from `outputs/evaluation_phase6/`), new
  screenshots, and the demo output from `scripts/run_demo.py`.
- Stated explicitly that `data/manuals/` are project-generated reference PDFs
  (`data/manuals/generate_manuals.py`), not vendor originals.
- Replaced the old "06:22 → Zone D" showcase: that snapshot is signal loss; the README now says so.
- Re-captured the after-screenshots once more so the report screenshot shows the corrected
  Zone C directive wording from Task 9.

## 2026-12-16: Windows test fixes and the MiniLM similarity cut-off

- **What:** the first Windows run of the suite (8 failed, 160 passed) exposed four environment issues, all fixed: text files are now read and written as UTF-8 (Windows defaults to cp1252); the Spark job takes the snapshot file name from both `/` and `\` paths; the Spark test builds `file:` URIs with `Path.as_uri()` and is skipped on Windows without `HADOOP_HOME`/winutils; `tests/conftest.py` forces the deterministic provider so a developer's `.env` (e.g. Gemini) does not change test results (opt in with `AUTOINFRA_TEST_LLM=1`).
- **Decision:** the MiniLM retrieval cut-off moves from 0.45 to 0.30 and is configurable with `AUTOINFRA_MIN_SIMILARITY`. The 0.45 in the master plan was never calibrated on MiniLM (this sandbox cannot download it), and on the team's laptop it rejected a plain on-topic query ("outer ring spalling kurtosis"). 0.30 is a conventional starting value, not a measured one.
- **How to settle it:** `python -m evaluation.calibrate_similarity` prints the best expected-page score for each of the 20 labelled questions and the best score of 8 off-topic questions, and suggests a cut-off between them. On the fallback engine here it suggests 0.23 (fallback keeps its 0.25). Run it on MiniLM and set the value it prints.
- **Alternatives:** keep 0.45 and loosen the test (rejected: that weakens a test); drop the cut-off (rejected: off-topic questions would then return unrelated passages instead of "Insufficient evidence").

## 2026-12-16: Technical manuals and RAG knowledge base upgrade

- **What:** the three manuals were rewritten as labelled engineering references (`REF-REX-ZA2115-R3`, `REF-NSK-INSPECT-R5`, `REF-VIB-ISO10816-R2`), generated from content modules in `data/manuals/manualgen/`. Seven NASA Glenn technical reports were added through `rag/fetch_research.py`, which reads their metadata from the NTRS API. The release also adds section-aware chunking, a source registry, provenance columns and hybrid retrieval. Details and results: `docs/RAG_KNOWLEDGE_BASE.md`.
- **Decision: document codes changed.** The old `OEM-…` and `STD-…` codes implied manufacturer or ISO authorship. The ISO reference keeps "ISO" in its code because the compliance agent filters on it.
- **Decision: the manuals keep the wording the agents parse.** These are `Root Cause:` and `Corrective Action:` under `8.x` headings, plus `mm/s`, `LOTO`, `14 days` and `DAQ` in the ISO reference. The agents are out of scope and unchanged.
- **Decision: hybrid score instead of dense only.** Dense retrieval (and the offline fallback embedder especially) missed exact technical terms: "sensor saturation" returned nothing. The blend is 0.65 × cosine + 0.35 × IDF-weighted term coverage. It keeps the `similarity_score` field, its 0..1 scale and its sort order, so the API contract and the existing sort test are unchanged. Alternative rejected: reciprocal rank fusion, which would break the "sorted by similarity" contract.
- **Decision: off-topic guard.** Adding long NASA reports raised the background cosine, and "boiling point of mercury" started returning passages. A passage with under 20 % term coverage now needs a cosine of at least 0.5. The guard is skipped when the cut-off is 0 or below, which evaluation and calibration use.
- **Decision: NASA research is opt-in for the agents and on for `/evidence` and `/ask`.** Research is always ranked after the references.
- **Decision: the RAG question set was relabelled.** The old set pointed at withdrawn documents and untraceable values. The previous set is in git history. New results go to `outputs/evaluation_phase6/rag_kb_v2*`, so the outputs that `docs/EVALUATION.md` cites are not overwritten.
- **Left out:** NTRS 20090028815, a scanned PDF whose text layer is garbled.
