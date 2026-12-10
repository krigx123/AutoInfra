# AutoInfra: AI-Driven Predictive Maintenance & Compliance Assistant

[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![PySpark 4.3](https://img.shields.io/badge/PySpark-4.3.0-orange.svg)](https://spark.apache.org/)
[![PyTorch 2.15](https://img.shields.io/badge/PyTorch-2.15.0+cpu-red.svg)](https://pytorch.org/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16.16-336791.svg)](https://www.postgresql.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

An industrial predictive maintenance and compliance assistant engineered for large-scale vibration telemetry, unsupervised anomaly detection, evidence-grounded technical manual retrieval, and human-in-the-loop incident reporting.

---

## 1. Project Overview

**AutoInfra** integrates four engineering layers into a unified, verifiable workflow:
1. **Big Data Batch Pipeline**: PySpark feature engineering over 20 kHz accelerometer snapshots stored in Hadoop HDFS, persisted as Parquet.
2. **Unsupervised Deep Anomaly Detection**: A compact 77-parameter PyTorch Autoencoder (`3 -> 6 -> 2 -> 6 -> 3`, `LeakyReLU`) trained strictly chronologically with zero lookahead leakage and calibrated at the validation $Q_{99.0}$ cutoff.
3. **PostgreSQL Operational Store**: A 3NF PostgreSQL 16 database managed with SQLAlchemy 2.0 and Alembic migrations, storing fleet assets, 3,936 anomaly events, DAQ clipping flags, and technician maintenance sign-offs.
4. **RAG, Multi-Agent Engine & Web Console**: Dense semantic retrieval (`sentence-transformers/all-MiniLM-L6-v2` + `FAISS IndexFlatIP`) over OEM/ISO PDFs, a deterministic 4-agent diagnostic DAG (with optional env-configured LLM summary provider), and a 7-page Streamlit dashboard.

## 2. Problem Statement

Unplanned bearing failures in rotary industrial equipment cause costly downtime, secondary shaft damage, and safety risks. Raw 20 kHz vibration streams are difficult for operators to triage manually, black-box anomaly alerts lack physical context, and generic LLM assistants risk fabricating maintenance procedures or ISO severity limits.

## 3. Motivation & Real-World Relevance

- **Zero-Label Realism**: Industrial assets rarely have labeled failure datasets prior to deployment; unsupervised autoencoders learn nominal operating manifolds from early healthy baselines.
- **Signal Integrity**: Detecting hardware DAQ saturation (`±5.0 V` clipping) prevents misinterpreting truncated sensor measurements.
- **Auditability**: Maintenance recommendations and ISO 10816-3 severity decisions cite retrieved manual pages and require human technician sign-off.

---

## 4. System Architecture

```mermaid
flowchart TD
    A["Raw 20 kHz Vibration Files (NASA IMS Dataset 2)"] --> B["Hadoop HDFS (hdfs://localhost:9000/autoinfra/raw/sensors/2nd_test)"]
    B --> C["PySpark Feature Engine (spark/feature_engineering.py)"]
    C --> D["Parquet Feature Store & Processed Splits (data/processed/)"]
    D --> E["PyTorch Autoencoder 3-6-2-6-3 (ml/autoencoder.py, ml/anomaly_detector.py)"]
    E --> F["Shared Anomaly Predictions CSV (outputs/predictions/anomaly_predictions_shared.csv)"]
    F --> G["Idempotent DB Ingestion (services/db_ingest.py -> database/seed_data.py)"]
    G --> H[("PostgreSQL 16 (3NF Schema + Alembic)")]
    P["OEM & ISO PDF Manuals (data/manuals/)"] --> Q["PyMuPDF Chunker & all-MiniLM-L6-v2 (rag/ingest_docs.py)"]
    Q --> R["FAISS IndexFlatIP (outputs/faiss_index/manuals.index)"]
    H --> S["Database Service (services/db_service.py)"]
    R --> T["RAG Service (services/rag_service.py)"]
    S --> U["7-Page Streamlit Dashboard (dashboard/app.py)"]
    T --> V["4-Agent Orchestrator (services/agent_service.py)"]
    S --> V
    V --> U
```

---

## 5. Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Big Data & Storage** | Hadoop HDFS, PySpark `4.3.0`, PyArrow Parquet |
| **ML & EDA** | PyTorch `2.15.0+cpu`, scikit-learn, pandas, NumPy, Matplotlib, Seaborn |
| **Database & Migrations** | PostgreSQL `16.16`, SQLAlchemy `2.1.10`, Alembic `1.20.1`, `psycopg2-binary` |
| **RAG & Embeddings** | PyMuPDF (`pymupdf`), `sentence-transformers/all-MiniLM-L6-v2` (384d), `faiss-cpu` `1.16.1` |
| **AI Agents & UI** | Deterministic 4-agent DAG + optional OpenAI/Gemini provider, Streamlit `1.68.0`, Plotly `7.2.0` |
| **Testing** | `pytest 9.2.0`, `streamlit.testing.v1.AppTest` |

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

- Implemented in [`spark/feature_engineering.py`](file:///home/ashis/AutoInfra/spark/feature_engineering.py).
- Reads raw 4-channel files from `hdfs://localhost:9000/autoinfra/raw/sensors/2nd_test` and writes typed Parquet rows to `hdfs://localhost:9000/autoinfra/processed/features/ims_dataset2`.
- Assigns canonical identifiers (`IMS-RIG-01`, `BRG-01`..`BRG-04`, `S-001`..`S-004`).

## 8. Feature Engineering

- Extracted time-domain vibration features: `mean`, `std_dev`, `rms`, `min_value`, `max_value`, `peak_to_peak`, and excess `kurtosis`.
- Phase 2 EDA ([`ml/advanced_eda.py`](file:///home/ashis/AutoInfra/ml/advanced_eda.py)) identified `std_dev` vs. `rms` collinearity ($r = 0.999996$) and DAQ `±5.0 V` voltage clipping; `std_dev` is excluded from model inputs, leaving 3 scaled features (`rms`, `kurtosis`, `peak_to_peak`) via `RobustScaler` fit strictly on the training split.

## 9. Autoencoder Architecture

- Defined in [`ml/autoencoder.py`](file:///home/ashis/AutoInfra/ml/autoencoder.py) and documented in [`docs/phase3_autoencoder.md`](file:///home/ashis/AutoInfra/docs/phase3_autoencoder.md).
- Compact symmetric MLP (`3 -> 6 -> 2 -> 6 -> 3`, `LeakyReLU(0.1)`), **77 trainable parameters**, trained with Adam and MSE loss.

## 10. Anomaly Detection Methodology

- Scored in [`ml/anomaly_detector.py`](file:///home/ashis/AutoInfra/ml/anomaly_detector.py) and evaluated against Isolation Forest / Robust Z-score in [`ml/evaluate_model.py`](file:///home/ashis/AutoInfra/ml/evaluate_model.py).
- Shared model validation $Q_{99.0}$ threshold: `0.589656` (`outputs/predictions/anomaly_predictions_shared.csv`).
- Captures late-stage `BRG-01` degradation while flagging `538` `POTENTIAL_ANOMALY` events and `2` DAQ clipping events across all 4 bearings (`BRG-01`: 356, `BRG-02`: 83, `BRG-03`: 10, `BRG-04`: 89).

## 11. PostgreSQL Schema and Role

- **DDL & ORM**: [`database/schema/schema.sql`](file:///home/ashis/AutoInfra/database/schema/schema.sql) and [`database/models/models.py`](file:///home/ashis/AutoInfra/database/models/models.py) define 9 normalized tables (`factories`, `machines`, `components`, `sensors`, `sensor_mappings`, `anomaly_events`, `maintenance_records`, `technical_documents`, `document_chunks`).
- **Migrations**: [`alembic.ini`](file:///home/ashis/AutoInfra/alembic.ini) + [`database/migrations/`](file:///home/ashis/AutoInfra/database/migrations) apply cleanly from an empty database (`alembic upgrade head`).
- **Ingestion & Query Layer**: [`services/db_ingest.py`](file:///home/ashis/AutoInfra/services/db_ingest.py) (`database/seed_data.py`) idempotently inserts all `3,936` records; [`services/db_service.py`](file:///home/ashis/AutoInfra/services/db_service.py) (`database/db_service.py`) serves parameterized dashboard queries and commits technician sign-offs to `maintenance_records`.

## 12. RAG Architecture

- **Sources**: 3 PDF manuals in `data/manuals/` (`rexnord_za2115_bearing_manual.pdf`, `nsk_bearing_maintenance_guide.pdf`, `iso_10816_3_vibration_severity.pdf`).
- **Pipeline**: [`rag/chunker.py`](file:///home/ashis/AutoInfra/rag/chunker.py) (PyMuPDF, 500-char chunks / 100-char overlap, `23` chunks total) → [`rag/embedder.py`](file:///home/ashis/AutoInfra/rag/embedder.py) (`all-MiniLM-L6-v2`, 384d L2-normalized) → [`rag/index_builder.py`](file:///home/ashis/AutoInfra/rag/index_builder.py) (`faiss.IndexFlatIP` saved to `outputs/faiss_index/manuals.index` + `chunk_metadata.json`).
- **Retrieval API**: [`services/rag_service.py`](file:///home/ashis/AutoInfra/services/rag_service.py) returns typed [`RAGChunkPayload`](file:///home/ashis/AutoInfra/integration/contracts/interfaces.py) objects with document code, title, section, page number, and cosine similarity.

## 13. Four-Agent Workflow

Implemented in [`services/agent_service.py`](file:///home/ashis/AutoInfra/services/agent_service.py) with provider abstraction in [`agents/provider.py`](file:///home/ashis/AutoInfra/agents/provider.py) (**deterministic default**, optional env-configured `openai`/`gemini` summary enhancement with automatic fallback):

```mermaid
sequenceDiagram
    participant UI as Streamlit Dashboard
    participant DB as PostgreSQL (services/db_service.py)
    participant A1 as Agent 1: Interpretation
    participant A2 as Agent 2: Maintenance
    participant RAG as FAISS RAG (services/rag_service.py)
    participant A3 as Agent 3: Compliance
    participant A4 as Agent 4: Report

    UI->>DB: Fetch AnomalyEvent (BRG-01)
    UI->>A1: AnomalyEventPayload
    A1->>A2: Feature Attribution & Clipping State
    A2->>RAG: Query OEM Manuals (top_k=4)
    RAG-->>A2: Cited RAGChunkPayloads
    A2->>A3: OEM Maintenance Directives
    A3->>RAG: Query ISO 10816-3 Clauses
    A3->>A4: Severity Zone & Audit Checklist
    A4-->>UI: AgentReportPayload (Human Sign-Off Required)
    UI->>DB: Persist Technician Sign-Off (maintenance_records)
```

## 14. Dashboard Modules

[`dashboard/app.py`](file:///home/ashis/AutoInfra/dashboard/app.py) serves 7 Streamlit pages routed through [`dashboard/utils/data_provider.py`](file:///home/ashis/AutoInfra/dashboard/utils/data_provider.py):
1. [`1_system_overview.py`](file:///home/ashis/AutoInfra/dashboard/pages/1_system_overview.py) — Fleet KPIs, component status table, and recent alerts.
2. [`2_machine_monitoring.py`](file:///home/ashis/AutoInfra/dashboard/pages/2_machine_monitoring.py) — Factory → Rig → Bearing → Sensor asset hierarchy.
3. [`3_predictive_maintenance.py`](file:///home/ashis/AutoInfra/dashboard/pages/3_predictive_maintenance.py) — Reconstruction error vs. $Q_{99}$ cutoff and physical vibration timelines.
4. [`4_anomaly_details.py`](file:///home/ashis/AutoInfra/dashboard/pages/4_anomaly_details.py) — Feature error decomposition and DAQ `±5.0 V` saturation warning badge.
5. [`5_maintenance_assistance.py`](file:///home/ashis/AutoInfra/dashboard/pages/5_maintenance_assistance.py) — Interactive OEM/ISO manual RAG search with citations.
6. [`6_compliance_assistance.py`](file:///home/ashis/AutoInfra/dashboard/pages/6_compliance_assistance.py) — ISO 10816-3 severity gauge and compliance excerpts.
7. [`7_report_generation.py`](file:///home/ashis/AutoInfra/dashboard/pages/7_report_generation.py) — Multi-agent incident report synthesis, Markdown download, and PostgreSQL technician sign-off.

*(If PostgreSQL is unreachable, pages display connection diagnostics and offer an explicit opt-in sidebar toggle labeled **DEMO DATA**.)*

---

## 15. Testing Results

Executed via `.venv/bin/python -m pytest -v` on the integrated `main` branch: **`32 passed, 0 failed`** in `23.28s`.

| Test Suite | Scope | Result |
| :--- | :--- | :---: |
| [`tests/test_agent_service.py`](file:///home/ashis/AutoInfra/tests/test_agent_service.py) | ISO zone classification, 4-agent report generation, clipping alert | **3 passed** |
| [`tests/test_chunker.py`](file:///home/ashis/AutoInfra/tests/test_chunker.py) | Text splitting & PDF manual chunk metadata | **2 passed** |
| [`tests/test_embedder.py`](file:///home/ashis/AutoInfra/tests/test_embedder.py) | 384d normalized embeddings & `FlatIPIndex` search | **3 passed** |
| [`tests/test_rag_service.py`](file:///home/ashis/AutoInfra/tests/test_rag_service.py) | FAISS index loading, retrieval, empty query handling | **2 passed** |
| [`tests/test_mock_db_service.py`](file:///home/ashis/AutoInfra/tests/test_mock_db_service.py) | Opt-in CSV demo fallback service | **4 passed** |
| [`tests/test_database_integration.py`](file:///home/ashis/AutoInfra/tests/test_database_integration.py) | PostgreSQL health, assets, idempotent ingestion, filters, sign-off roundtrip | **4 passed** |
| [`tests/test_e2e_and_failures.py`](file:///home/ashis/AutoInfra/tests/test_e2e_and_failures.py) | E2E Postgres→RAG→Agent, all 7 Streamlit `AppTest` page renders, 6 failure modes | **14 passed** |

---

## 16. Installation and Setup (WSL2 / Ubuntu 24.04)

```bash
git clone https://github.com/GillStorm/AutoInfra.git
cd AutoInfra
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 17. Environment Configuration

Copy [`.env.example`](file:///home/ashis/AutoInfra/.env.example) to `.env` (gitignored) and set local PostgreSQL credentials:
```bash
cp .env.example .env
```
Required keys: `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, and `AUTOINFRA_AGENT_PROVIDER=deterministic` (optional: `OPENAI_API_KEY` or `GEMINI_API_KEY`).

## 18. Commands to Run the Project

```bash
# 1. Start PostgreSQL and verify connection
sudo service postgresql start
.venv/bin/python -m database.connection

# 2. Apply database schema migrations & idempotently ingest predictions
.venv/bin/alembic upgrade head
.venv/bin/python -m services.db_ingest

# 3. Build/verify FAISS RAG vector index from PDF manuals
.venv/bin/python -m rag.ingest_docs

# 4. Run full automated test suite
.venv/bin/python -m pytest -v

# 5. Launch the 7-page Streamlit Dashboard
.venv/bin/streamlit run dashboard/app.py
```

*(Optional offline ML reproduction: `PYTHONPATH=. .venv/bin/python -m ml.train_autoencoder`, `ml.anomaly_detector`, `ml.evaluate_model`.)*

---

## 19. Pitch-Ready Verified Outputs

- **PostgreSQL Fleet Summary (`get_fleet_summary()`)**:
  `active_rigs=1`, `monitored_bearings=4`, `total_telemetry_points=3936`, `flagged_anomalies=538`, `clipping_events=2` (`BRG-01`: 356 anomalies, `BRG-02`: 83, `BRG-03`: 10, `BRG-04`: 89).
- **RAG Retrieval (`query_knowledge_base("Rexnord ZA-2115 outer ring spalling kurtosis")`)**:
  - `OEM-REX-ZA2115-REV2 | p.3 | sim=0.5988 | SECTION 3: FAILURE MODES AND ROOT CAUSE TROUBLESHOOTING`
  - `OEM-NSK-GUIDE-REV4 | p.1 | sim=0.4857 | SECTION 1: VIBRATION MONITORING AND SIGNAL INTERPRETATION`
- **4-Agent Report (`AgentOrchestrator().generate_incident_report(...)` on `BRG-01` @ `2004-02-19T06:22:39+00:00`)**:
  - Provider: `deterministic`
  - Summary: `MSE: 652.7931 vs. Q99 Cutoff: 0.5897`, `CRITICAL DEGRADATION`, `ISO 10816-3 Zone D (Dangerous)`.
  - Directives cited: `OEM-NSK-GUIDE-REV4` (Page 3), `OEM-REX-ZA2115-REV2` (Page 2).

---

## 20. Known Limitations & Future Improvements

- **Known Limitations**:
  - `data/manuals/` contains compact project-curated technical reference PDFs (23 chunks) rather than full multi-hundred-page vendor catalogs.
  - Physical maintenance logs in `maintenance_records` start empty until technicians submit sign-offs on Dashboard Page 7 (no synthetic maintenance history is fabricated).
  - Optional OpenAI/Gemini LLM summary mode was tested on fallback behavior (`OPENAI_API_KEY` unset -> clean deterministic fallback); live remote LLM API calls remain unverified without credentials.
  - PySpark (`spark/feature_engineering.py`) requires an active Hadoop HDFS cluster for raw ingestion, though downstream ML/DB/RAG/UI run independently on local processed outputs.
- **Future Improvements**:
  - Add real-time streaming ingestion (Kafka / Spark Structured Streaming) into `anomaly_events`.
  - Expand `data/manuals/` with full OEM service bulletins and add role-based authentication for technician sign-offs.
