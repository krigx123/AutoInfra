# Progress against the integration master plan

Source: `docs/autoinfra_system_integration_master_plan.html` (11 milestones and a definition of done).
The audit against the original 11-page implementation plan, item by item, is in [`IMPLEMENTATION_AUDIT.md`](IMPLEMENTATION_AUDIT.md).
Each percentage is a judgement of how much of that milestone's stated scope is in the repository and working,
with the evidence next to it. Overall: **about 95%** (the mean of the milestone figures below). The real gaps
are the video demonstration and a raw-data rerun of the HDFS → Spark step.

| # | Milestone (plan) | Status | % | Evidence / what is missing |
|---|---|---|---|---|
| 1 | Freeze model checkpoints and scalers, record SHA-256 | Done, with a change | 95 | Checkpoints are gitignored, so `python -m ml.reproduce_checkpoint` rebuilds the shared model from its seed and refuses it unless 538/538 flags match. SHA-256 of the checkpoint, scalers, predictions and thresholds in `outputs/models/checkpoint_verification.json`. The per-bearing and sensitivity checkpoints are not rebuilt. |
| 2 | Shared typed contracts | Done | 100 | `integration/contracts/interfaces.py`, extended with risk and diagnosis payloads. |
| 3 | PostgreSQL schema | Done | 100 | Alembic migrations (`database/migrations/versions/`): the 9 planned tables plus `ingest_batches` and `notifications`. Runs on native Windows or Linux, not only WSL2. |
| 4 | Prediction ingestion | Done, extended | 100 | `python -m services.db_ingest` (3,936 rows, idempotent) and now live upload and replay (`services/ingest_service.py`). |
| 5 | Document ingestion and FAISS | Done | 100 | `python -m rag.ingest_docs`: 23 chunks, 384-d, FAISS index plus `technical_documents` / `document_chunks` rows. |
| 6 | RAG retrieval service (cutoff 0.45, citations) | Done | 95 | `services/rag_service.py` with `retrieve_evidence`. Median retrieval 0.28 ms with the offline fallback embedder; the < 100 ms target with MiniLM was not measured in this sandbox. |
| 7 | Agent pipeline (4 agents, grounded, human sign-off) | Done, extended | 100 | LangGraph workflow `agents/graph.py` (interpretation → history → maintenance → compliance → risk → report), sign-off form and `POST /signoff`. 54/55 report items cite an existing chunk; the other is an explicit "Insufficient evidence" directive. |
| 8 | Streamlit app, 7 pages | Replaced | 100 | Next.js app in `web/` with the same features on 8 pages plus Notifications and Upload. Streamlit removed at the user's request. |
| 9 | Full integration | Done | 100 | `python scripts/run_app.py` starts API and web; every page reads PostgreSQL through FastAPI. |
| 10 | End-to-end testing and validation | Done | 100 | `pytest -q`: 133 passed, 0 failed (includes Playwright browser tests). Clipping and signal-loss cases covered. |
| 11 | Documentation and video demonstration | Partial | 60 | README, `docs/EVALUATION.md`, `docs/LIMITATIONS.md`, this file. No video recorded; no ER diagram image in the repo (the plan's ER diagram is in the plan document). |

## Definition of done

| Criterion | Met? | Note |
|---|---|---|
| Pipeline runs from clean scripts (HDFS → Spark → PyTorch → PostgreSQL) | Partly | PyTorch → PostgreSQL → app runs from `scripts/setup_local.*`. The raw IMS files are not in the repo, so the Spark step was only timed on synthetic data in local mode. |
| PostgreSQL with all tables, foreign keys, indexes | Yes | Alembic head `a1c4e2f9d8b1`. |
| RAG returns cited excerpts in < 100 ms | Yes with the fallback embedder | MiniLM latency not measured here. |
| Agents produce grounded reports without invented regulations | Yes | 0 ungrounded numbers with units across 14 reports (`outputs/evaluation_phase6/agents/`). |
| Dashboard usable on all pages | Yes | Web app instead of Streamlit, as requested. |
| Tests pass, no hard-coded credentials or absolute paths | Yes | The last `/home/ashis/...` paths in `ml/` were removed in this round. |
| Architecture and reproduction documented | Yes | README. |

## Beyond the plan

Added after the plan was written: priority notifications with acknowledge/snooze/resolve and webhook delivery,
data upload and live replay, a cross-bearing "likely follower" rule, a time-to-Zone-C forecast with a
backtest, a deterministic risk engine, and the FastAPI service.
