# Overnight report: Phases 4–6

> Note (12 Dec 2026): the Streamlit console described below has since been replaced by the Next.js web app in `web/`. Start it with `python scripts/run_app.py`; see the README.

Branch: `feature/overnight-phase4-6`, created from `main` at `4970dbc`. It has 12 commits and
was pushed regularly. The pull request into `main` is open and has not been merged.

Every decision is recorded, with its reason and the alternatives considered, in
[`docs/OVERNIGHT_LOG.md`](OVERNIGHT_LOG.md). The evaluation method and results are in
[`docs/EVALUATION.md`](EVALUATION.md).

## Final test result

`.venv/bin/python -m pytest -q` against a local PostgreSQL 16: **92 passed, 0 failed, 0
skipped** (12.7 s).

The baseline on `main` before this work was 32 passed, 0 failed. No existing test was removed,
skipped or weakened. One test was only extended: the AppTest page list in
`tests/test_e2e_and_failures.py` now includes page 8.

## Environment limits in this run

* **No raw IMS files and no HDFS.** The Spark job could not run on real data. The benchmark ran
  on synthetic files in the raw IMS format, in Spark local mode, and is labelled that way
  everywhere. `--raw-dir` points it at real files.
* **`huggingface.co` was blocked.** `all-MiniLM-L6-v2` could not be downloaded, so the FAISS index
  and every RAG number use the offline hashed-projection fallback embedder. The index manifest
  records which engine built it, and the service warns if the query embedder does not match.
  Rebuild on a normal machine with `python -m rag.ingest_docs`.
* **`download.pytorch.org` was blocked.** Torch 2.15.0 was installed from PyPI instead of the
  `+cpu` wheel. `requirements/ml.txt` is unchanged.
* **No OpenAI or Gemini key.** The LLM paths are built and guarded:
  * The narrative is rejected if it contains numbers that are not in the report.
  * `llm_complete` is available for the evaluation comparison.
  * Both are tested with a fake provider.

  Live LLM calls and the LLM-only and LLM+RAG comparison rows were **not run**.

## What was done, task by task

| # | Task | Status | Main files |
|---|---|---|---|
| 1 | Reproducible setup and README links | Done | `scripts/setup_local.sh`, `scripts/setup_local.py`, deterministic chunk ids |
| 2 | Physically valid ISO 10816-3 zone | Done | `services/iso_estimator.py`, `agents/compliance_agent.py`, page 6 |
| 3 | Risk engine | Done | `risk/risk_engine.py`, `RiskAssessmentPayload` |
| 4 | Fault episodes, asset history, chunk sync to PostgreSQL, `retrieve_evidence` | Done | `services/history_service.py`, `rag/db_sync.py`, `services/rag_service.py` |
| 5 | LangGraph workflow with diagnosis, RCA and citations | Done | `agents/graph.py`, `agents/diagnostic_agent.py`, `agents/rca.py` |
| 6 | FastAPI service | Done | `api/main.py`, `api/schemas.py` |
| 7 | Dashboard redesign and risk page | Done | `.streamlit/config.toml`, `dashboard/assets/autoinfra.css`, `dashboard/utils/*`, page 8 |
| 8 | Phase 6 evaluation | Done; the LLM rows need a key | `evaluation/*`, `outputs/evaluation_phase6/`, `docs/EVALUATION.md` |
| 9 | End-to-end demo | Done | `scripts/run_demo.py`, `outputs/demo/` |
| 10 | Documentation | Done | `README.md` |

**1. Setup.**
* `scripts/setup_local.sh` checks PostgreSQL and starts it if needed, then runs
  `alembic upgrade head`, `services.db_ingest` and `rag.ingest_docs`. `CREATE_DB=1` also creates
  the role and the database.
* `scripts/setup_local.py` does the same for a venv that is already active.
* README links are now relative and the clone URL points to `krigx123/AutoInfra`.
* Chunk ids are now deterministic (uuid5), so a re-ingest no longer rewrites the metadata and the
  PostgreSQL writes stay idempotent.

**2. ISO zone.**
* The old code took reconstruction error × 8.5 and called it mm/s. The zone now comes from the
  measured acceleration RMS (g), converted with `v = a / (2πf)`.
* f defaults to BPFO = 236.4 Hz, from 2000 RPM and the ZA-2115 geometry. The shaft 1× (33.3 Hz)
  value is reported as a conservative upper bound.
* The output is labelled "Indicative ISO zone (estimated from acceleration)".
* Signal loss (below 0.01 g) gives "Indeterminate", and clipping raises the zone to D.
* The README's old "06:22 Zone D" example was a signal-loss artefact. It has been corrected.

**3. Risk.**
* The engine combines six weighted factors: error ratio 0.30, persistence 0.25, trend 0.15,
  ISO zone 0.15, clipping 0.05 and history 0.10.
* Each factor reports its raw value, sub-score, points and explanation.
* Levels have boundaries at 25, 50 and 75. Clipping or Zone D raises the level to at least HIGH.
* The payload is frozen, so an LLM cannot change the score.
* There are 17 tests, covering each factor, monotonic behaviour and the floors.

**4. History.**
* A fault episode is a run of at least 3 anomalous windows, allowing gaps of one normal window.
  No maintenance records are fabricated.
* `get_asset_history` reads from PostgreSQL and falls back to the predictions CSV.
* `rag.ingest_docs` now also upserts `technical_documents` and `document_chunks`.
* `retrieve_evidence(query, top_k)` is the named retrieval API.

**5. LangGraph.**
* The six nodes run diagnostic, history, maintenance, compliance, risk, report.
* The diagnosis gives a hypothesis, a confidence between 0 and 1 (capped at 0.90) with its
  breakdown, cited evidence and a rationale.
* The RCA section covers the problem, a timeline, the root cause, contributing factors and what
  to verify.
* Every claim cites telemetry, a fault episode or a manual chunk.
* `generate_incident_report` now calls the graph. The old pipeline is kept as `_legacy`.
* Two citation bugs were fixed along the way:
  * One directive carried a hard-coded citation to a page that was never retrieved.
  * Checklist items cited whole documents instead of the clause that states the requirement.

**6. API.**
* Eight routes, Pydantic models and seven TestClient tests.
* DB routes return 503 with a hint when PostgreSQL is down.

**7. Dashboard.** The redesign follows an "annunciator HMI" direction:

* **Look.** A graphite screen where colour appears only for abnormal states. Barlow and Barlow
  Semi Condensed with tabular numerals. Bearing annunciator tiles. One Plotly template.
  Navigation grouped into Monitor, Diagnose and Act.
* **New Risk assessment page.** Score gauge, points by factor, factor table and risk over the run.
* **Report page.** Shows the diagnosis confidence, the RCA, the sources, Markdown and JSON
  downloads, and the sign-off form.
* **API mode.** The pages use the API when `AUTOINFRA_API_URL` is set.
* **Screenshots.**
  * Before: [`docs/screenshots/before/`](screenshots/before/).
  * After: [`docs/screenshots/after/`](screenshots/after/), including a generated report.
* **Tests.** AppTest now covers page 8 and the click on "Generate report".

**8 and 9.** The evaluation and the demo are summarised below.

**10. README.** Rewritten with:
* the architecture diagram and the routes;
* all commands and the per-file test table;
* the evaluation figures, the screenshots and the demo output;
* a note that `data/manuals/` holds **project-generated reference PDFs, not vendor originals**.

## Key evaluation numbers

All of these come from `outputs/evaluation_phase6/`. See `docs/EVALUATION.md` for the method.

* **Anomaly detection.** Labels are a proxy: the last 100 BRG-01 snapshots count as faulty and
  the other bearings as healthy.

  | Model | Precision | Recall | F1 | False-positive rate on controls |
  |---|---:|---:|---:|---:|
  | Shared autoencoder | 0.385 | 1.00 | 0.556 | 10.9 % |
  | Bearing-wise autoencoders | 0.174 | 1.00 | 0.296 | 32.4 % |

  Precision and F1 depend on K; the false-positive rate on controls is the informative figure.

* **Lead time.** The first persistent alarm on BRG-01 came at 2004-02-16 21:42, which is
  **56.7 h before the end of the run** and 55.3 h before the first DAQ clipping.
* **When to escalate.** Compared on the same proxy labels:

  | Rule | Recall | False-positive rate on controls |
  |---|---:|---:|
  | Risk HIGH or above | 0.71 | 3.1 % |
  | Error ≥ 3× threshold | 1.00 | 7.0 % |
  | Raw alarm | 1.00 | 10.9 % |

* **Spark (synthetic data, local mode).** The feature job takes 2.84 s on 25 % of the files,
  4.77 s on 50 % and 8.86 s on 100 % (984 files, 524 MB). On the 25 % subset a single Python
  process took 7.82 s.
* **RAG.** 20 labelled questions, with the fallback embedder. Median latency 0.28 ms.

  | Metric | Value |
  |---|---:|
  | Precision@1 | 0.75 |
  | Hit@3 | 1.00 |
  | Recall@5 | 0.75 |
  | MRR | 0.875 |

* **Agents.** Checked on 14 reports:
  * All 64 directives and checklist items cite a chunk that exists in both the index and
    PostgreSQL.
  * Every citation points to the right page and quotes its chunk.
  * None of the 72 numbers with units is ungrounded.
  * A warm report takes a median 79 ms; the first, cold report takes 3.9 s.
* **Layer comparison (deterministic).** Only the full workflow produces a diagnosis with
  confidence, a risk score, the asset history, the RCA and a source list. The RAG-only variant
  has cited directives but no source list. The template variant has nothing cited.
* **Demo.** BRG-01 at 2004-02-19 06:02:39 is diagnosed as advanced spalling with confidence 0.90.
  Risk is 73.7/100 (HIGH) and the indicative zone is C (3.19 mm/s). The report is in
  `outputs/demo/`.

## Not done, blocked, or worth a look

* **LLM-only and LLM+RAG comparison.** Blocked by the missing API key. Running
  `python -m evaluation.eval_comparison` with `OPENAI_API_KEY` or `GEMINI_API_KEY` set fills
  those rows.
* **MiniLM retrieval numbers.** Blocked by the network. Rebuild the index, then re-run
  `evaluation.eval_rag` and `evaluation.eval_comparison`.
* **Spark on real data and HDFS.** Blocked because neither is available. Run
  `python -m evaluation.bench_spark --raw-dir <IMS 2nd_test dir>`.
* **Known modelling limit, not fixed.** Each channel is diagnosed on its own. Late in the run the
  control bearings receive "distributed degradation" diagnoses with up to 0.90 confidence,
  probably from vibration coupled in from BRG-01. A cross-channel attribution rule is the
  suggested next step.
* **Sign-off schema.** Sign-off writes to the existing `maintenance_records` columns. I added no
  migration for the master plan's extra sign-off fields, to keep the schema stable for the team.
* **Grounding check.** It tolerates rounding, so its count is a lower bound on invented numbers.
  The reason is explained in `evaluation/grounding.py`.
* **Synthetic data on disk.** The Spark benchmark leaves 524 MB of synthetic files in
  `data/raw/synthetic_ims_2nd_test/`. The folder is git-ignored and safe to delete.

## Commands for the morning

All commands run from the repository root.

1. Set up from a fresh clone (PostgreSQL 16 installed). On Linux, macOS or WSL:

   ```bash
   CREATE_DB=1 bash scripts/setup_local.sh
   ```

   On Windows PowerShell (prompts for the `postgres` superuser password):

   ```powershell
   .\scripts\setup_local.ps1 -CreateDb
   ```

   On Windows, use `.venv\Scripts\python.exe`, `.venv\Scripts\streamlit.exe` and
   `.venv\Scripts\uvicorn.exe` in place of the `.venv/bin/...` commands below.

2. Run the tests (expect 92 passed):

   ```bash
   .venv/bin/python -m pytest -q
   ```

3. Start the dashboard, then open http://localhost:8501:

   ```bash
   .venv/bin/streamlit run dashboard/app.py
   ```

4. Start the API, with interactive docs at http://localhost:8000/docs:

   ```bash
   .venv/bin/uvicorn api.main:app --port 8000
   ```

5. Optionally, point the dashboard at the API (run in a second terminal while the API is up):

   ```bash
   AUTOINFRA_API_URL=http://localhost:8000 .venv/bin/streamlit run dashboard/app.py
   ```

6. Run the end-to-end demo. It prints every stage and writes the report to `outputs/demo/`:

   ```bash
   .venv/bin/python scripts/run_demo.py
   ```

7. Re-run the Phase 6 evaluation, one script at a time:

   ```bash
   .venv/bin/python -m evaluation.eval_ml
   ```

   ```bash
   .venv/bin/python -m evaluation.eval_rag
   ```

   ```bash
   .venv/bin/python -m evaluation.eval_agents
   ```

   ```bash
   .venv/bin/python -m evaluation.eval_comparison
   ```

   ```bash
   .venv/bin/python -m evaluation.bench_spark
   ```
