# AutoInfra: AI-Driven Predictive Maintenance & Compliance Assistant

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](https://www.python.org/)
[![PySpark 4.3](https://img.shields.io/badge/PySpark-4.3.0-orange.svg)](https://spark.apache.org/)
[![PyTorch 2.15](https://img.shields.io/badge/PyTorch-2.15.0-red.svg)](https://pytorch.org/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-336791.svg)](https://www.postgresql.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

AutoInfra is a predictive maintenance and compliance assistant for bearing vibration data. It
detects anomalies without labelled failures, diagnoses the likely fault, retrieves the relevant
manual pages, scores risk with explainable rules, and produces an incident report with root cause
analysis. Every claim in the report cites its source, and nothing happens until a technician signs
off.

![Fleet overview](docs/screenshots/web/fleet.png)

---

## 1. Project Overview

**AutoInfra** brings the following layers together in one workflow:

1. **Big data batch pipeline.** PySpark computes features from the 20 kHz accelerometer snapshots
   stored in Hadoop HDFS and writes them as Parquet.
2. **Unsupervised anomaly detection.** A compact PyTorch autoencoder with 77 parameters
   (`3 -> 6 -> 2 -> 6 -> 3`, `LeakyReLU`). It is trained in chronological order, so it never sees
   future data, and its alarm threshold is set at the validation-set Q99.
3. **PostgreSQL operational store.** PostgreSQL 16 in third normal form, managed with SQLAlchemy 2
   and Alembic. It holds the asset register, the anomaly events, the DAQ clipping flags, the
   technician sign-offs, and the indexed manual chunks.
4. **Evidence and reasoning.** This layer has four parts:
   * **RAG**: FAISS retrieval over the manuals.
   * **Diagnosis**: a fault hypothesis with a confidence score.
   * **Asset history**: fault episodes derived from the stored alarms.
   * **Indicative ISO 10816-3 zone**: estimated from acceleration.
5. **Deterministic risk engine** ([`risk/`](risk/)). It produces a 0–100 score and a risk level
   from six documented factors. An LLM may explain the score but never sets it.
6. **LangGraph multi-agent workflow** ([`agents/graph.py`](agents/graph.py)). The six steps run
   in order: diagnosis, history, maintenance (RAG), compliance (RAG and ISO), risk, report. The
   report includes root cause analysis and source citations. An LLM narrative is optional; the
   deterministic narrative is the default.
7. **FastAPI service** ([`api/`](api/)) and a **Next.js web app** ([`web/`](web/)): a public
   landing page plus eight app pages, server-rendered from the API.

## 2. Problem Statement

Unplanned bearing failures in rotary industrial equipment cause costly downtime, secondary shaft
damage, and safety risks. Operators cannot triage raw 20 kHz vibration streams by hand, and
anomaly alerts from a black-box model carry no physical context. Generic LLM assistants can also
invent maintenance procedures or ISO severity limits.

## 3. Motivation & Real-World Relevance

- **No labels needed.** Industrial assets rarely have labelled failure data before deployment.
  The unsupervised autoencoder learns what normal operation looks like from the early, healthy
  part of the run.
- **Signal integrity.** Detecting DAQ saturation (`±5.0 V` clipping) and signal loss avoids
  misreading truncated or dead measurements.
- **Auditability.** Every diagnosis, directive, compliance item and risk factor cites a stored
  measurement, a derived fault episode or a retrieved manual page. A human signs off before any
  action is taken.

---

## 4. System Architecture

```mermaid
flowchart TD
    A["Raw 20 kHz vibration files (NASA IMS dataset 2)"] --> B["Hadoop HDFS"]
    B --> C["PySpark feature job (spark/feature_engineering.py)"]
    C --> D["Parquet feature store (data/processed/)"]
    D --> E["PyTorch autoencoder (ml/)"]
    E --> F["Anomaly predictions (outputs/predictions/)"]
    F --> G["Idempotent ingestion (services/db_ingest.py)"]
    G --> H[("PostgreSQL 16: assets, anomaly_events, maintenance_records, technical_documents, document_chunks")]
    P["Reference manuals (data/manuals/)"] --> Q["Chunk + embed (rag/ingest_docs.py)"]
    Q --> R["FAISS index (outputs/faiss_index/)"]
    Q --> H
    H --> HS["Asset history: fault episodes (services/history_service.py)"]
    R --> RS["retrieve_evidence (services/rag_service.py)"]
    D --> ISO["Indicative ISO zone v = a / 2πf (services/iso_estimator.py)"]
    subgraph LG["LangGraph incident workflow (agents/graph.py)"]
        N1["Diagnostic"] --> N2["History tool"] --> N3["Maintenance (RAG)"] --> N4["Compliance (RAG + ISO)"] --> N5["Risk"] --> N6["Report + RCA + citations"]
    end
    HS --> N2
    RS --> N3
    RS --> N4
    ISO --> N4
    RK["Risk engine (risk/risk_engine.py)"] --> N5
    LLM["Optional LLM narrative (agents/provider.py, number-guarded)"] -.-> N6
    LG --> API["FastAPI (api/main.py)"]
    API -- "/api/* rewrite" --> UI["Next.js web app (web/)"]
    UI --> SO["Technician sign-off -> maintenance_records"]
```

---

## 5. Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Big Data & Storage** | Hadoop HDFS, PySpark `4.3.0`, PyArrow Parquet |
| **ML & EDA** | PyTorch `2.15.0`, scikit-learn, pandas, NumPy, Matplotlib, Seaborn |
| **Database & Migrations** | PostgreSQL `16`, SQLAlchemy `2.1`, Alembic `1.20`, `psycopg2-binary` |
| **RAG & Embeddings** | PyMuPDF, `sentence-transformers/all-MiniLM-L6-v2` (384-dim; offline hashed-projection fallback), `faiss-cpu` |
| **Agents & Risk** | LangGraph `StateGraph`, deterministic risk engine, optional OpenAI/Gemini narrative with a number guard |
| **API & UI** | FastAPI + Uvicorn; Next.js 15 (App Router), React 19, TypeScript, Tailwind 4, d3-scale for server-rendered SVG charts |
| **Testing** | `pytest`, FastAPI `TestClient`, Playwright (`@playwright/test`) for the web app |

---

## 6. Dataset Description

- **Source**: NASA Ames Prognostics Center of Excellence (PCoE) / NSF IMS Bearing Dataset 2 (`IMS-RIG-01`).
- **Topology**: 4 bearings (`BRG-01` to `BRG-04`) monitored by 4 accelerometers (`S-001` to `S-004`) at 20 kHz (20,480 samples per 10-minute snapshot).
- **Scale**: 984 chronological snapshots per channel (`3,936` bearing-level feature rows total) from `2004-02-12 10:32:39 UTC` to `2004-02-19 06:22:39 UTC`.
- **Chronological Partitioning**:
  - Train: first 30% (`295` obs/bearing)
  - Validation: next 20% (`197` obs/bearing) — threshold calibration
  - Test: final 50% (`492` obs/bearing) — out-of-sample evaluation

## 7. Big Data Pipeline

- Implemented in [`spark/feature_engineering.py`](spark/feature_engineering.py).
- Reads raw 4-channel files from `hdfs://localhost:9000/autoinfra/raw/sensors/2nd_test` and writes typed Parquet rows to `hdfs://localhost:9000/autoinfra/processed/features/ims_dataset2` (`features/`, plus `aggregates/` and a `quality/` report). Paths, Spark master, machine id and channel map come from `--input`, `--output`, `--master`, `--machine-id`, `--channel-map` or the `AUTOINFRA_RAW_PATH`, `AUTOINFRA_FEATURES_PATH`, `SPARK_MASTER`, `AUTOINFRA_CHANNEL_MAP` variables.
- Validates the data: expected rows (files × channels), duplicates, short snapshots, non-finite samples, DAQ saturation and dead channels; `--no-strict` writes the report instead of stopping.
- Adds rolling features over the last N snapshots (`rms_roll_mean/std`, `kurtosis_roll_mean/std`, `rms_rate_per_hour`).
- Assigns canonical identifiers (`IMS-RIG-01`, `BRG-01`..`BRG-04`, `S-001`..`S-004`).

## 8. Feature Engineering

- Extracted time-domain vibration features: `mean`, `std_dev`, `rms`, `min_value`, `max_value`, `peak_to_peak`, and excess `kurtosis`.
- Phase 2 EDA ([`ml/advanced_eda.py`](ml/advanced_eda.py)) identified `std_dev` vs. `rms` collinearity ($r = 0.999996$) and DAQ `±5.0 V` voltage clipping; `std_dev` is excluded from model inputs, leaving 3 scaled features (`rms`, `kurtosis`, `peak_to_peak`) via `RobustScaler` fit strictly on the training split.

## 9. Autoencoder Architecture

- Defined in [`ml/autoencoder.py`](ml/autoencoder.py) and documented in [`docs/phase3_autoencoder.md`](docs/phase3_autoencoder.md).
- Compact symmetric MLP (`3 -> 6 -> 2 -> 6 -> 3`, `LeakyReLU(0.1)`), **77 trainable parameters**, trained with Adam and MSE loss.

## 10. Anomaly Detection Methodology

- Scored in [`ml/anomaly_detector.py`](ml/anomaly_detector.py) and evaluated against Isolation Forest / Robust Z-score in [`ml/evaluate_model.py`](ml/evaluate_model.py).
- Shared model validation $Q_{99.0}$ threshold: `0.589656` (`outputs/predictions/anomaly_predictions_shared.csv`).
- Captures late-stage `BRG-01` degradation while flagging `538` `POTENTIAL_ANOMALY` events and `2` DAQ clipping events across all 4 bearings (`BRG-01`: 356, `BRG-02`: 83, `BRG-03`: 10, `BRG-04`: 89).

## 11. PostgreSQL Schema and Role

- **DDL & ORM**: [`database/schema/schema.sql`](database/schema/schema.sql) and [`database/models/models.py`](database/models/models.py) define 9 normalized tables (`factories`, `machines`, `components`, `sensors`, `sensor_mappings`, `anomaly_events`, `maintenance_records`, `technical_documents`, `document_chunks`).
- **Migrations**: [`alembic.ini`](alembic.ini) + [`database/migrations/`](database/migrations) apply cleanly from an empty database (`alembic upgrade head`).
- **Ingestion & Query Layer**: [`services/db_ingest.py`](services/db_ingest.py) (`database/seed_data.py`) idempotently inserts all `3,936` records; [`services/db_service.py`](services/db_service.py) (`database/db_service.py`) serves parameterized dashboard queries and commits technician sign-offs to `maintenance_records`.

## 12. RAG Architecture

- **Sources.** Three PDF manuals in `data/manuals/`. **These are project-generated reference
  documents, written for this project by [`data/manuals/generate_manuals.py`](data/manuals/generate_manuals.py).
  They are not vendor originals.** The NSK, Rexnord and ISO names describe what each document
  imitates; the documents are not copies of real NSK, Rexnord or ISO publications.
- **Pipeline:**
  1. [`rag/chunker.py`](rag/chunker.py) uses PyMuPDF to cut 500-character chunks with a
     100-character overlap, 23 chunks in total, each with a deterministic id.
  2. [`rag/embedder.py`](rag/embedder.py) embeds each chunk with `all-MiniLM-L6-v2`, or with a
     hashed-projection fallback when the model cannot be downloaded.
  3. [`rag/index_builder.py`](rag/index_builder.py) builds a `faiss.IndexFlatIP` index. The
     manifest file names the embedding engine.
  4. [`rag/db_sync.py`](rag/db_sync.py) writes the chunks into the `technical_documents` and
     `document_chunks` tables. Running it again does not create duplicates.
- **Retrieval API.** [`services/rag_service.py`](services/rag_service.py) exposes
  `retrieve_evidence(query, top_k)` and returns typed `RAGChunkPayload` objects (document code,
  title, section, page number, similarity).

## 13. Multi-Agent Workflow (LangGraph)

[`agents/graph.py`](agents/graph.py) builds a `StateGraph` whose nodes reuse the existing agent
classes. `AgentOrchestrator.generate_incident_report` calls the graph. The original 4-agent
pipeline is kept as `generate_incident_report_legacy` for comparison.

```mermaid
flowchart LR
    E["AnomalyEventPayload"] --> D["Diagnostic: hypothesis, confidence 0-1, cited evidence, rationale"]
    D --> H["History tool: get_asset_history (fault episodes + maintenance_records)"]
    H --> M["Maintenance: OEM directives from retrieved chunks"]
    M --> C["Compliance: indicative ISO zone + cited safety items"]
    C --> R["Risk: deterministic 0-100 score + factor contributions"]
    R --> P["Report: summary, RCA, sources, sign-off"]
```

* **Diagnosis.** Rules follow the NSK troubleshooting matrix and compare each reading with the
  bearing's healthy baseline from the training split. Confidence is computed as
  0.3 × model + 0.3 × physical + 0.2 × persistence + 0.2 × literature, capped at 0.90 until a
  physical inspection confirms it.
* **Asset history.** A fault episode is a run of at least 3 anomalous windows, allowing gaps of
  one normal window. No maintenance records are fabricated.
* **Indicative ISO 10816-3 zone.** Velocity is estimated as `v = a / (2πf)`. The acceleration is
  the measured RMS acceleration in g, and f defaults to BPFO = 236.4 Hz, the outer-race defect
  frequency of the ZA-2115 at 2000 RPM. A conservative bound assumes all the energy is at the
  shaft speed (33.3 Hz). Snapshots below 0.01 g are treated as signal loss. See
  [`services/iso_estimator.py`](services/iso_estimator.py).
* **Risk engine.** [`risk/risk_engine.py`](risk/risk_engine.py) combines six factors with these
  default weights:

  | Factor | Weight |
  |---|---:|
  | Error / threshold ratio | 0.30 |
  | Persistence over the last 12 windows | 0.25 |
  | Error trend | 0.15 |
  | ISO zone | 0.15 |
  | DAQ clipping | 0.05 |
  | Past fault episodes | 0.10 |

  The levels are LOW, MEDIUM, HIGH and CRITICAL, with boundaries at 25, 50 and 75. Clipping or
  Zone D raises the level to at least HIGH.
* **LLM (optional).** With `AUTOINFRA_AGENT_PROVIDER=openai|gemini` and a key set, an LLM rewrites
  the summary. The text is rejected if it contains any number that is not in the deterministic
  report.

## 14. API (FastAPI)

[`api/main.py`](api/main.py), with Pydantic models in [`api/schemas.py`](api/schemas.py) that
mirror the contracts:

| Route | Purpose |
|---|---|
| `GET /health` | Service, database and RAG status |
| `GET /assets` | Bearings with their anomaly counts |
| `GET /assets/{id}/history` | Fault episodes and maintenance records |
| `GET /anomalies` | Anomaly events, filtered by bearing, status, time and limit |
| `GET /evidence?q=` | Retrieved manual chunks with citations |
| `POST /diagnose` | An event, or `{component_id, timestamp}`, in; the full incident report out |
| `GET /risk/{bearing_id}` | Risk assessment, optionally at a given `timestamp` |
| `POST /signoff` | Technician sign-off, written to `maintenance_records` |
| `GET /fleet`, `GET /machine` | Fleet status per bearing (risk, estimated ISO zone, episodes, signal loss) and the rig register |
| `GET /bearings/{id}/series`, `GET /bearings/{id}/snapshots/{ts}` | Telemetry series with threshold and flags; one snapshot in detail |
| `GET /risk/{id}/trend` | Risk score over the run |
| `GET /iso/estimate`, `POST /iso/check`, `GET /iso/{id}/timeline` | Indicative ISO zone from acceleration, zone for a measured velocity, velocity estimate over the run |
| `POST /reports/render` | Markdown for a report payload |
| `POST /generate-report`, `GET /reports`, `GET /reports/{id}` | Generate an incident report and store it in PostgreSQL (`incident_reports`); list and read stored reports. `POST /diagnose` with `"save": true` does the same |
| `POST /detect-anomaly` | Score feature rows (`rms`, `kurtosis`, `peak_to_peak` per bearing) with the trained model; nothing is stored |
| `POST /compliance-check` | Compliance agent on its own: indicative ISO zone, cited checklist and the evidence still missing |
| `GET /ask?q=` | Answer a question from the manuals with citations, or `"Insufficient evidence"` when they do not cover it |
| `GET /evaluation/lead-time` | Detection lead time from `outputs/evaluation_phase6/ml/ml_summary.json` |
| `POST /ingest/raw`, `POST /ingest/features`, `GET /ingest/batches` | Upload an IMS snapshot file or a feature CSV; it is scored with the same model and threshold and stored (`dry_run=true` only scores) |
| `GET /notifications`, `POST /notifications/{id}/action`, `POST /notifications/rebuild` | Priority alerts (P1 to P4), acknowledge / snooze / resolve / reopen, rebuild from history |
| `GET /forecast/{bearing_id}` | Time until the indicative ISO Zone C level if the trend holds, whether the bearing is following another bearing's fault, and the backtest |

When PostgreSQL is down, data routes answer `503 {"code": "db_unavailable"}` unless `?demo=1` is
passed; then they read the predictions CSV and every payload says `"source": "demo_csv"`.

```bash
.venv/bin/uvicorn api.main:app --reload --port 8000     # docs at http://localhost:8000/docs
```

## 15. Web app

[`web/`](web/) is a Next.js app. `/` is the public landing page; `/app/*` holds the eight pages,
grouped under Monitor, Diagnose and Act, plus Notifications and Upload data. Pages are server components that call the API through a
`/api/*` rewrite, so the browser never talks to FastAPI directly. The design system (tokens, status
palette, chart rules) is in [`DESIGN.md`](DESIGN.md); the page plan and feature audit of the old
Streamlit console are in [`docs/FRONTEND_PLAN.md`](docs/FRONTEND_PLAN.md).

| Page | What it shows |
|---|---|
| Landing (`/`) | What AutoInfra does, BRG-01's error over the run with the cited lead time, live fleet table, how it works |
| Fleet overview | Fleet figures, signal-loss notice, a tile per bearing with risk, estimated ISO zone and trend, latest alarms |
| Asset register | Rig, acquisition settings and channel map |
| Telemetry trends | Reconstruction error on a log scale with the threshold, alarms, clipping and signal loss; RMS, peak to peak, kurtosis |
| Anomaly inspector | One snapshot: error vs threshold, per-feature error, physical reading |
| Notifications | Open alerts by priority with reasons, respond-by time and overdue flag; acknowledge, snooze, resolve; the priority rules. The header shows the open count on every page |
| Risk assessment | Score at any snapshot, points by factor, a "likely following BRG-01" notice when it applies, time to estimated Zone C with its backtest, factor table, risk over the run |
| Manual search | Retrieval over the reference manuals, with page numbers and match scores |
| ISO 10816-3 check | Indicative zone estimated from acceleration (labelled as such), or the zone for a measured velocity |
| Incident report | Diagnosis with confidence, risk, root cause analysis, actions, checklist, sources, Markdown/JSON download, sign-off |
| Upload data | Upload a raw snapshot or a feature CSV, see each reading scored, check-only mode, recent uploads, the replay command |

Loading, empty, signal-lost and database-down states are designed. With the database down, an
error panel gives the start command and offers demo data; while demo data is in use a yellow
"Demo data" banner stays at the top of every page and sign-off is disabled.

| | |
|---|---|
| ![Landing page](docs/screenshots/web/landing.png) | ![Risk assessment](docs/screenshots/web/risk.png) |
| ![Telemetry trends](docs/screenshots/web/trends.png) | ![ISO check](docs/screenshots/web/iso.png) |
| ![Incident report](docs/screenshots/web/report.png) | ![Fleet on a tablet](docs/screenshots/web/fleet-tablet.png) |
| ![Notifications](docs/screenshots/web/notifications.png) | ![Upload data](docs/screenshots/web/upload.png) |
| ![Risk with follower notice and forecast](docs/screenshots/web/risk-follower-forecast.png) | |

To regenerate the screenshots, start the app and run `npm run screenshots` in `web/`. Screenshots
of the retired Streamlit console are kept in [`docs/screenshots/after/`](docs/screenshots/after/)
and [`docs/screenshots/before/`](docs/screenshots/before/).

---

## 16. Testing Results

Run with `.venv/bin/python -m pytest -q` against a live local PostgreSQL 16: **168 passed, 0
failed**.

| Test suite | Scope | Tests |
| :--- | :--- | ---: |
| [`test_agent_service.py`](tests/test_agent_service.py) | ISO zone classification, report generation, clipping alert | 3 |
| [`test_audit_no_hardcoding.py`](tests/test_audit_no_hardcoding.py) | Each layer recomputes from new input: model re-scores stored events, unseen telemetry, ISO formula, retrieval per question, a new PDF indexed and retrieved, diagnosis/risk per event, stored-report round trip | 12 |
| [`test_llm_and_qa.py`](tests/test_llm_and_qa.py) | LLM client against a local OpenAI-compatible server: grounded answers accepted, invented numbers and citations rejected, "Insufficient evidence", report narrative guard and its audit copy, section headings kept in quoted answers, "Insufficient evidence" with citations, risk-factor points allowed in narratives | 15 |
| [`test_spark_features.py`](tests/test_spark_features.py) | Spark features match numpy, invalid samples counted, data-quality report, rolling features | 4 |
| [`test_api.py`](tests/test_api.py) | Core FastAPI routes via `TestClient` | 7 |
| [`test_api_web.py`](tests/test_api_web.py) | Web-app read routes, ISO routes, lead time, database-down 503 and demo fallback | 13 |
| [`test_chunker.py`](tests/test_chunker.py) | Chunking, PDF metadata, deterministic chunk ids | 3 |
| [`test_database_integration.py`](tests/test_database_integration.py) | PostgreSQL health, assets, idempotent ingestion, filters, sign-off round trip | 4 |
| [`test_e2e_and_failures.py`](tests/test_e2e_and_failures.py) | End to end PostgreSQL to RAG to report, failure modes | 7 |
| [`test_embedder.py`](tests/test_embedder.py) | Normalised embeddings and index search | 3 |
| [`test_evaluation_grounding.py`](tests/test_evaluation_grounding.py) | Grounding checker passes real reports and catches forged ones | 3 |
| [`test_evaluation_ml.py`](tests/test_evaluation_ml.py) | Proxy-label protocol, persistent-alarm rule, ROC-AUC and false-negative rate | 4 |
| [`test_graph_workflow.py`](tests/test_graph_workflow.py) | LangGraph workflow end to end on BRG-01 with no LLM key, citations, RCA, LLM guard | 11 |
| [`test_fleet_context_and_forecast.py`](tests/test_fleet_context_and_forecast.py) | Alarm onsets, follower detection on the recorded run, P2 cap, confidence factor, forecast maths, no-forecast cases, `/forecast` | 14 |
| [`test_history_service.py`](tests/test_history_service.py) | Fault episode derivation and asset history | 4 |
| [`test_ingest_service.py`](tests/test_ingest_service.py) | Feature formulas, raw and CSV parsing, scoring reproduces stored errors, dry run, idempotent store with notifications | 13 |
| [`test_iso_estimator.py`](tests/test_iso_estimator.py) | `v = a / 2πf`, zone boundaries, signal loss, clipping | 8 |
| [`test_mock_db_service.py`](tests/test_mock_db_service.py) | Opt-in CSV demo service | 4 |
| [`test_notification_service.py`](tests/test_notification_service.py) | Open, update, escalate and resolve; rules on the recorded run; idempotent rebuild; actions via the API | 9 |
| [`test_rag_db_sync.py`](tests/test_rag_db_sync.py) | Writing chunks to PostgreSQL without duplicates | 3 |
| [`test_rag_service.py`](tests/test_rag_service.py) | Index loading, retrieval, empty query | 2 |
| [`test_risk_engine.py`](tests/test_risk_engine.py) | Each risk factor, monotonic behaviour, levels, floors | 17 |
| [`test_run_demo.py`](tests/test_run_demo.py) | Demo script writes a cited Markdown and JSON report | 1 |
| [`test_web_e2e.py`](tests/test_web_e2e.py) | Runs the Playwright suite in `web/tests/`: all 11 routes render live data, report with citations, sign-off, keyboard tabs, alert badge, upload check (skipped only if Node.js is missing) | 1 |

## 17. Evaluation (Phase 6)

The scripts are in [`evaluation/`](evaluation/) and the results in `outputs/evaluation_phase6/`.
[`docs/EVALUATION.md`](docs/EVALUATION.md) has the full method, tables, plots and limitations.
The key results from the overnight run:

* **Detection.** Labels are a proxy: the last 100 BRG-01 snapshots count as faulty and the other
  bearings as healthy. On that basis the shared autoencoder has recall 1.00 and a false-positive
  rate of 10.9 % on the control bearings. The first persistent alarm on BRG-01 came
  **56.7 h before the end of the run** and 55.3 h before the first DAQ clipping.
* **Risk engine.** Escalating at risk HIGH or above lowers control false alarms to 3.1 %,
  against 7.0 % for the "error ≥ 3× threshold" rule. Recall drops from 1.00 to 0.71.
* **RAG.** On 20 labelled questions, Hit@3 = 1.00 and MRR = 0.875 with the fallback embedder.
* **Agents.** In 14 reports, 54 of 55 directives and checklist items cite chunks that exist; the
  other one says "Insufficient evidence" rather than inventing a step. None of the 58 numbers with
  units is ungrounded. A warm report takes about 125 ms.
* **Real LLM (Gemini), LLM only vs LLM + RAG vs AutoInfra.** On 20 manual questions the LLM
  alone included 0.48 of the expected facts, cited no source and gave 19 numbers not on the page
  that holds the answer (e.g. Zone C as 1.8 to 4.5 mm/s instead of 2.8 to 4.5); with retrieval,
  0.97 of the facts, the right page cited in 19 answers and 0 such numbers. On 14 incidents the
  LLM alone escalated 4 of 9 healthy-bearing events, and both LLM variants called a dead sensor
  healthy; AutoInfra flagged it as signal loss. Section 5b of `docs/EVALUATION.md`.
* **Spark.** On synthetic IMS-format data in local mode, the feature job took 8.9 s for 984
  files (524 MB).

## 18. Installation and Setup

### Docker (whole app in one command) and Render

```bash
cp deploy/compose.env.example .env.docker   # then set POSTGRES_PASSWORD and AUTOINFRA_JWT_SECRET
docker compose --env-file .env.docker up --build
```

Open http://localhost:3000. Stop with `docker compose --env-file .env.docker down` (never `down -v`: it deletes the
database volume). Logs: `docker compose --env-file .env.docker logs -f backend`. Migrations run automatically on every
API start; by hand: `docker compose --env-file .env.docker exec backend alembic upgrade head`.

`render.yaml` deploys the same images to Render (public Next.js service, private FastAPI service, managed PostgreSQL).
Architecture, environment variables, costs, the first-administrator setup, storage limits and every command are in
[`deploy/DEPLOYMENT.md`](deploy/DEPLOYMENT.md).

### Local Python and Node

```bash
git clone https://github.com/krigx123/AutoInfra.git
cd AutoInfra
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

The web app also needs **Node.js 20 or newer** (`node --version`). `scripts/run_app.py` runs
`npm ci` in `web/` the first time. For the browser tests, install Playwright's Chromium once with
`cd web && npx playwright install chromium`.

**Run it.** After setup, one command starts the API and the web app:

```bash
.venv/bin/python scripts/run_app.py
```

On Windows: `.venv\Scripts\python.exe scripts\run_app.py`. Open http://localhost:3000.

### Sign-in and the first administrator

The API and the web app require a signed-in user with one of three roles: administrator,
engineer or technician. There are no default accounts, no default passwords and no public
registration.

1. Set the token signing key in `.env`:
   `AUTOINFRA_JWT_SECRET=<at least 32 random characters>`. You can generate one with
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. Apply the migrations (`.venv/bin/alembic upgrade head`).
3. Create the first administrator. The command prompts twice for a password that meets the policy
   (12 or more characters, letters and digits). It refuses to run if an administrator already
   exists.

```bash
.venv/bin/python -m auth.bootstrap_admin --email you@example.com --name "Your Name"
```

4. Sign in at http://localhost:3000/login. Create the other accounts under **Users**.

Roles, permissions, session settings and status codes are documented in `docs/AUTHENTICATION.md`.

### One-command local setup

With PostgreSQL 16 installed, `scripts/setup_local.sh` does the whole setup:

1. Creates the venv and installs the requirements.
2. Writes `.env` from `.env.example` if it is missing.
3. Checks PostgreSQL and starts it if needed.
4. Applies the migrations.
5. Ingests the predictions.
6. Rebuilds the RAG index, including the PostgreSQL chunk tables.

```bash
CREATE_DB=1 bash scripts/setup_local.sh   # CREATE_DB=1 also creates the role/database named in .env
.venv/bin/python -m pytest -q
```

For a venv that is already active, the Python equivalent is
`python scripts/setup_local.py [--create-db] [--skip-rag]`.

**Windows (PowerShell).** `CREATE_DB=1 bash ...` is bash syntax and does not work in PowerShell.
With PostgreSQL 16 installed from the EDB installer and its service running, use:

```powershell
.\scripts\setup_local.ps1 -CreateDb
.venv\Scripts\python.exe -m pytest -q
```

`-CreateDb` connects as the `postgres` superuser and prompts for its password (or reads
`$env:PG_SUPERPASSWORD`) to create the role and database named in `.env`. If PowerShell blocks the
script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once. On Windows, replace
`.venv/bin/<tool>` in the commands below with `.venv\Scripts\<tool>.exe`.

## 19. Environment Configuration

Copy [`.env.example`](.env.example) to `.env` (it is gitignored) and set your local PostgreSQL
credentials:

```bash
cp .env.example .env
```

Required keys are `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` and
`AUTOINFRA_AGENT_PROVIDER=deterministic`. Optional keys:

* An LLM, for the report narrative and the `/ask` answers (optional; without one both use the
  deterministic path). Set `AUTOINFRA_AGENT_PROVIDER` to `openai`, `gemini`, `groq`, `ollama` or
  `custom`, plus that provider's key (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`). Ollama
  runs locally with no key: install it, run `ollama pull llama3.2`, set
  `AUTOINFRA_AGENT_PROVIDER=ollama`. Every LLM answer is checked against the retrieved passages; one
  that adds a number or a citation that is not there is rejected and the deterministic text is used.
* `AUTOINFRA_API_URL`, where the web app finds the API (default `http://127.0.0.1:8000`).

## 20. Commands to Run the Project

```bash
# 1. Start PostgreSQL and verify connection
sudo service postgresql start
.venv/bin/python -m database.connection

# 2. Apply migrations and ingest predictions (idempotent)
.venv/bin/alembic upgrade head
.venv/bin/python -m services.db_ingest

# 3. Build the RAG index and sync chunks into PostgreSQL
.venv/bin/python -m rag.ingest_docs

# 3b. Model checkpoint (retrained from seed only if missing, then verified) and alerts from history
.venv/bin/python -m ml.reproduce_checkpoint
.venv/bin/python -m services.notification_service

# 4. Run the test suite
.venv/bin/python -m pytest -q

# 5. API and web app together (one command; installs web/node_modules on first run)
.venv/bin/python scripts/run_app.py          # web at http://localhost:3000, API docs at http://localhost:8000/docs
.venv/bin/python scripts/run_app.py --prod   # production build instead of dev servers

# 6. Browser tests on their own (also run by pytest via tests/test_web_e2e.py)
cd web && npx playwright test && cd ..

# 7. End-to-end demo: late-stage BRG-01 anomaly -> report in outputs/demo/
.venv/bin/python scripts/run_demo.py

# 8. Phase 6 evaluation
.venv/bin/python -m evaluation.eval_ml
.venv/bin/python -m evaluation.eval_rag
.venv/bin/python -m evaluation.eval_agents
.venv/bin/python -m evaluation.eval_comparison
.venv/bin/python -m evaluation.bench_spark    # synthetic data unless --raw-dir is given
.venv/bin/python -m evaluation.eval_forecast  # fleet-context before/after and the forecast backtest
AUTOINFRA_AGENT_PROVIDER=gemini .venv/bin/python -m evaluation.eval_llm  # real LLM: LLM only vs LLM + RAG vs AutoInfra (needs GEMINI_API_KEY in .env)

# 9. Live data: replay the run into its own database, then point the app at it
.venv/bin/python scripts/replay_stream.py --create --speed 5
.venv/bin/python scripts/run_app.py --db-name autoinfra_replay
```

New readings can also be uploaded on the *Upload data* page or with
`curl -F file=@2004.02.19.06.32.39 http://localhost:8000/ingest/raw`. Set
`AUTOINFRA_NOTIFY_WEBHOOK` to a Slack or Teams incoming-webhook URL to receive new P1/P2 alerts.

To reproduce the ML results offline, run
`PYTHONPATH=. .venv/bin/python -m ml.train_autoencoder`, then `ml.anomaly_detector` and
`ml.evaluate_model`.

---

### Multi-dataset generalization study

The production model is trained on IMS Test 2. `ml/generalization/` evaluates the same approach on
IMS Tests 1–3, CWRU and FEMTO/PRONOSTIA, under four scenarios: zero-shot, target scaling, target
threshold and retrained. Results appear in the web app under **Dataset generalization** (engineers and
administrators) and in `research/ieee_paper/`. The derived feature tables and run `v1` are committed;
the raw data are not.

Download the raw data:

```bash
.venv/bin/python -m scripts.fetch_datasets --dataset all
```

Build the feature tables:

```bash
.venv/bin/python -m ml.generalization.extract --dataset all
```

Run the experiments under a new version name (runs are never overwritten):

```bash
.venv/bin/python -m ml.generalization.run --version v2
```

Summarize the run for the API and the paper:

```bash
.venv/bin/python -m ml.generalization.summarize --version v2
```

Dataset sources, licences and known issues are in `docs/datasets/README.md`.

### Model validation and benchmarking

`ml/validation/` cross-validates the detector with dataset-specific, leakage-safe folds (IMS
forward-chaining per bearing, CWRU leave-one-load-out, FEMTO bearing holdout), stores every test
prediction, and benchmarks the AutoInfra autoencoder against Isolation Forest, One-Class SVM, LOF,
Deep SVDD, LSTM autoencoder and USAD on identical splits. Run `benchmark_v1` is committed; on these
datasets the autoencoder is **not** the best model by mean ROC-AUC or PR-AUC (see the report).

```bash
.venv/bin/python -m ml.validation.engine --kind benchmark --run-id <new-id> --workers 4
.venv/bin/python -m ml.validation.report --run-id <new-id>
```

Method and leakage rules: `docs/validation/README.md`; results: `docs/validation/BENCHMARK_REPORT.md`;
API (`/validation/...`): `docs/validation/API_CONTRACT.md`.

## 21. Verified Demo Output

These come from `scripts/run_demo.py`, run on BRG-01 at 2004-02-19 06:02:39 UTC: the last flagged
snapshot with usable signal. The 06:12 and 06:22 snapshots read near zero on every channel.

- **Anomaly.** The reconstruction error is 358.3 against a threshold of 0.5897 (607.6×). RMS is
  0.4838 g and excess kurtosis is 4.892.
- **Diagnosis.** Advanced rolling-contact fatigue spalling, most likely of the outer race, with
  confidence 0.90 (the cap). The evidence cites the telemetry, NSK p.3 and Rexnord p.3.
- **Indicative ISO zone.** Zone C, an estimated 3.19 mm/s from 0.484 g at 236.4 Hz. The safety
  item cites ISO p.3: notify the supervisor and schedule remedial action within 14 days.
- **Risk.** 73.7/100, HIGH. The points come from error ratio (30.0), persistence (25.0), ISO zone
  (10.0) and trend (8.7).
- **Root cause.** The OEM-documented cause is sub-surface cyclic shear stress from prolonged load,
  contaminated lubricant or inadequate RIC (Rexnord p.3).
- **Output.** [`outputs/demo/incident_BRG-01_20040219T060239.md`](outputs/demo/incident_BRG-01_20040219T060239.md)
  and the matching `.json` file.

The earlier version of this README showed a "Zone D" report at 06:22. That snapshot is signal
loss, not vibration; the ISO estimate now reports it as indeterminate.

---

## 22. Known Limitations & Future Improvements

Measured limitations, what was fixed and what is left: [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md).
Progress against the master plan: [`docs/PROGRESS.md`](docs/PROGRESS.md).

- **Known limitations:**
  - `data/manuals/` holds three short project-generated reference PDFs (23 chunks), not vendor
    catalogues.
  - `maintenance_records` starts empty until technicians sign off. No maintenance history is
    fabricated; asset history uses fault episodes derived from the stored alarms.
  - The ISO zone is estimated from acceleration at a stated frequency, not measured with a
    velocity transducer.
  - A "likely follower" rule now caps alerts and lowers diagnosis confidence on bearings that rise
    after BRG-01; its settings were chosen on the only failure in the data.
  - The time-to-Zone-C forecast was too optimistic in its backtest; the UI leads with the
    "as soon as" bound and shows the backtest next to it.
  - The LLM path was run against one model (Gemini `gemini-3.5-flash-lite`) on 20 questions and
    14 incidents; see `docs/EVALUATION.md` section 5b. Other models are untested.
  - The Spark job needs HDFS and the raw IMS files. The benchmark in this repo ran on synthetic
    files in local mode.
- **Future improvements:**
  - Cross-channel attribution of shared vibration.
  - Streaming ingestion with Kafka or Spark Structured Streaming.
  - Real OEM documentation and a MiniLM-based retrieval evaluation.
