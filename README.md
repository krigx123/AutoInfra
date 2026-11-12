# AutoInfra: AI-Driven Predictive Maintenance & Compliance Assistant

[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![PySpark 4.3](https://img.shields.io/badge/PySpark-4.3.0-orange.svg)](https://spark.apache.org/)
[![PyTorch 2.15](https://img.shields.io/badge/PyTorch-2.15.0+cpu-red.svg)](https://pytorch.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

An industrial predictive maintenance and compliance assistant engineered for large-scale vibration telemetry, real-time unsupervised anomaly detection, technical manual retrieval, and automated maintenance incident reporting.

---

## 1. Project Overview & Motivation

In heavy industrial infrastructure (rotary equipment, wind turbines, manufacturing drive-trains), catastrophic bearing failures result in extensive unplanned downtime, severe mechanical damage, and occupational safety hazards. 

**AutoInfra** addresses these challenges via a 4-tier pipeline:
1. **Big Data Batch Processing**: PySpark & Hadoop HDFS windowed feature engineering over continuous 20 kHz vibration streams.
2. **Unsupervised Deep Anomaly Detection**: Compact 77-parameter PyTorch Autoencoder trained under strict chronological partitioning (zero future lookahead leakage) with validation quantile ($Q_{99.0}$) threshold calibration.
3. **Retrieval-Augmented Generation (RAG)**: Dense semantic search across OEM maintenance manuals (Rexnord, NSK) and ISO 10816-3 vibration severity standards using FAISS.
4. **Multi-Agent Orchestration & Web Console**: A deterministic 4-agent state machine delivering evidence-backed diagnostic hypotheses and maintenance recommendations to an interactive Streamlit console with human-in-the-loop sign-off.

---

## 2. System Architecture

```
[ PHYSICAL ACCELEROMETERS ]
       │  20 kHz high-frequency raw vibration recordings (NASA IMS Dataset 2)
       ▼
[ HADOOP HDFS BATCH STORAGE ]
       │  hdfs://localhost:9000/autoinfra/raw/sensors/2nd_test
       ▼
[ PYSPARK FEATURE ENGINE ]
       │  spark/feature_engineering.py (Computes RMS, Kurtosis, Peak-to-Peak, etc.)
       ▼
[ PARQUET FEATURE STORE (HDFS) ]
       │  hdfs://localhost:9000/autoinfra/processed/features/ims_dataset2
       ▼
[ PYTORCH AUTOENCODER INFERENCE ]
       │  ml/autoencoder.py (Shared Model: 3 -> 6 -> 2 -> 6 -> 3, LeakyReLU)
       ▼
[ ANOMALY SCORING & THRESHOLDING ]
       │  ml/anomaly_detector.py (Reconstruction MSE vs. Validation Q99 Threshold)
       ▼
[ POSTGRESQL RELATIONAL DATABASE ]
       │  Operational single source of truth: machine assets, anomaly logs, maintenance actions
       ▼
[ RAG DOCUMENT RETRIEVAL (FAISS) ]
       │  Dense vector search over OEM manuals & ISO 10816-3 standards (384d all-MiniLM-L6-v2)
       ▼
[ 4-AGENT AI ORCHESTRATION ENGINE ]
       │  1. Interpretation -> 2. Knowledge -> 3. Compliance -> 4. Report Generation
       ▼
[ STREAMLIT WEB DASHBOARD ]
       │  Interactive fleet overview, Plotly vibration trends, and human technician sign-off
```

---

## 3. Implementation Status & Roadmap

| Subsystem / Phase | Modules & Location | Status | Details |
| :--- | :--- | :---: | :--- |
| **Phase 1: Big Data Pipeline** | `spark/feature_engineering.py` | **Complete** | Ingests 984 files from HDFS; outputs 3,936 Parquet rows. |
| **Phase 2: Advanced EDA & Baselines** | `ml/advanced_eda.py`, `outputs/eda/` | **Complete** | Identified collinearity ($r=0.999996$); detected DAQ clipping ($\pm 5.0\text{V}$). |
| **Phase 3: PyTorch Autoencoder** | `ml/autoencoder.py`, `outputs/evaluation/` | **Complete** | 77-parameter model, $Q_{99}$ threshold, 100% late-stage detection on BRG-01. |
| **Phase 4: PostgreSQL Database** | `database/`, `services/db_ingest.py` | **In Development** | 3NF relational schema, Alembic migrations, SQLAlchemy models. |
| **Phase 5: RAG Document Retrieval** | `rag/`, `outputs/faiss_index/` | **In Development** | PyMuPDF chunking, `all-MiniLM-L6-v2`, FAISS vector search. |
| **Phase 6: Multi-Agent Engine & UI** | `agents/`, `dashboard/` | **In Development** | Deterministic 4-agent DAG, multi-page Streamlit dashboard. |

---

## 4. Team Workstreams & Responsibilities

The project is developed collaboratively across three distinct, decoupled workstreams:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ WORKSTREAM 1: Big Data & Machine Learning Pipeline                          │
│ Owner: GillStorm (You)                                                      │
│ Scope: Hadoop HDFS, PySpark, PyTorch Autoencoder, Prediction Export         │
│ Environment: Ubuntu 24.04 on WSL2, Hadoop 3.5.0, PySpark 4.3.0, PyTorch CPU │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │ (Hands off CSV/Parquet predictions)
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ WORKSTREAM 2: PostgreSQL Database & Data Architecture                       │
│ Owner: Teammate 1                                                           │
│ Scope: PostgreSQL 16, 3NF DDL Schemas, SQLAlchemy ORM, Database Migrations  │
│ Environment: Native Windows or Linux (Zero Hadoop/WSL2 dependency)          │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │ (Exposes db_service query API)
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ WORKSTREAM 3: RAG, AI Agents & Streamlit Web Dashboard                      │
│ Owner: Teammate 2                                                           │
│ Scope: PDF Ingestion, FAISS Vector Index, 4-Agent DAG, Streamlit Dashboard  │
│ Environment: Native Windows or Linux (Zero Hadoop/WSL2 dependency)          │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 5. Quickstart & Modular Environment Setup

Teammates **do not need Hadoop or WSL2** to develop their assigned modules. Clone the repository and install only your module's requirements:

```bash
# 1. Clone the repository
git clone https://github.com/GillStorm/AutoInfra.git
cd AutoInfra

# 2. Create and activate a Python 3.12 virtual environment
python -m venv .venv
source .venv/bin/activate      # Linux / WSL2
# or: .venv\Scripts\activate   # Windows PowerShell
```

### Module-Specific Dependency Installation:
```bash
# Workstream 1 (ML & Big Data):
pip install -r requirements/ml.txt

# Workstream 2 (PostgreSQL Database):
pip install -r requirements/database.txt

# Workstream 3 (RAG & Vector Search):
pip install -r requirements/rag.txt

# Workstream 3 (Streamlit Dashboard):
pip install -r requirements/dashboard.txt

# Full Integration Environment:
pip install -r requirements.txt
```

---

## 6. How to Run the Machine Learning Pipeline Offline

Teammates can reproduce the PyTorch training, anomaly detection, and evaluation without running Hadoop, using pre-extracted features in `data/processed/`:

```bash
# 1. Train bearing-wise and shared autoencoders (includes baseline sensitivity analysis)
PYTHONPATH=. python -m ml.train_autoencoder

# 2. Score reconstruction errors and calibrate validation thresholds
PYTHONPATH=. python -m ml.anomaly_detector

# 3. Run baseline comparison (Isolation Forest, Robust Z-score) and generate all 7 plots
PYTHONPATH=. python -m ml.evaluate_model
```
Outputs and plots are automatically written to `outputs/evaluation/` and `outputs/predictions/`.

---

## 7. Git Branching & Pull Request Workflow

Development follows a strict branch-and-PR model to protect the `main` branch:

```
main (Production-ready releases)
  ▲
  │ (Release PR)
develop (Integration staging)
  ▲
  ├── feature/ml-integration    (Workstream 1)
  ├── feature/postgresql        (Workstream 2)
  └── feature/rag-dashboard     (Workstream 3)
```

### Contributor Workflow:
1. Check out your assigned feature branch:
   ```bash
   git checkout -b feature/<your-module>
   ```
2. Develop strictly inside your assigned folder (`database/`, `rag/`, `agents/`, or `dashboard/`).
3. Commit with clean, descriptive commit messages:
   ```bash
   git commit -m "feat(database): define 3NF schema and SQLAlchemy models"
   ```
4. Push your branch to GitHub and open a **Pull Request against `develop`**:
   ```bash
   git push origin feature/<your-module>
   ```
5. Request review from team members before merging.

---

## 8. Integration Contracts & Identifiers

All modules must strictly adhere to the following shared constants:
- **Machine ID**: `IMS-RIG-01`
- **Component / Bearing IDs**: `BRG-01`, `BRG-02`, `BRG-03`, `BRG-04`
- **Sensor IDs**: `S-001`, `S-002`, `S-003`, `S-004`
- **Timestamp Standard**: Strict ISO 8601 UTC string (`YYYY-MM-DDTHH:MM:SSZ`).
- **Python Data Contracts**: Defined as typed dataclasses in [integration/contracts/interfaces.py](file:///home/ashis/AutoInfra/integration/contracts/interfaces.py).

---

## 9. License & Academic Attribution
Developed as part of the academic project:  
*AI-Driven Predictive Maintenance and Compliance Assistant for Industrial Infrastructure*.  
Dataset courtesy of the NASA Ames Prognostics Center of Excellence (PCoE) & NSF IMS Center.
