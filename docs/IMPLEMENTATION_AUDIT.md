# Implementation-plan audit

This audit checks the repository against the original *AutoInfra — Semester Project Implementation
Plan* (11 pages) and asks two questions for each item:

1. **Is it built?**
2. **Does it compute its output from its input, or is the output fixed?**

Each answer points to code and to a test that was run on 16 Dec 2026. Every test in the
"Evidence" column passed in that run. The full suite result is in [§ 6](#6-how-this-was-checked).

Status key: **Done** = built and tested · **Partial** = built, with a stated gap · **Not done** =
not built.

## 1. Summary

| Plan area | Status | One-line verdict |
|---|---|---|
| Datasets (§5) | Partial, by decision | IMS Bearings is used end to end. **C-MAPSS, the plan's "primary" dataset, is not used.** The later master plan narrowed the scope to IMS, and the team confirmed on 16 Dec 2026 to keep IMS only. |
| HDFS + PySpark (§7, steps 4–5) | Done | Configurable job with validation, rolling features and Parquet output; checked against numpy/pandas. |
| Autoencoder (§8.1, step 6) | Done | Trained on the healthy split, scaler fitted on train only, threshold chosen on validation data. |
| Optional fault classifier (§8.2) | Not done | Optional in the plan. Diagnosis uses a documented rule table instead (see § 4). |
| ML metrics (§8.3) | Done | Precision, recall, F1, ROC-AUC, FPR, FNR and lead time. ROC-AUC and FNR were added in this audit. |
| PostgreSQL (§9, step 7) | Done | Assets, sensors, anomaly events, maintenance records, documents and chunks, notifications. **Generated reports are now stored** (added in this audit). |
| Document corpus (§5.4, step 8) | Done | 3 project-written reference PDFs, labelled as such. Metadata is parsed from each PDF. |
| RAG retrieval (§10.1–10.2, step 9) | Done | FAISS + Sentence Transformers; queries built from the diagnosis. |
| Grounded generation + "Insufficient evidence" (§10.3) | Done | Added in this audit: `/ask`, and maintenance directives that say "Insufficient evidence". |
| LLM (§6.1, step 10) | Done | Run against Google Gemini (`gemini-3.5-flash-lite`) on 16 Dec 2026, and tested against a local OpenAI-compatible server. |
| Agents (§11) | Done | Diagnostic, history tool, maintenance, compliance, risk and report nodes in LangGraph. |
| Deterministic risk (§12) | Done | Six-factor engine; the LLM cannot change it. High risk sets a human-review flag. |
| API (§13) | Done | All plan routes now exist: `/detect-anomaly`, `/assets`, `/assets/{id}/history`, `/diagnose`, `/compliance-check`, `/generate-report`, `/reports/{id}`. |
| Dashboard (§13) | Done, different stack | Next.js web app instead of Streamlit (replaced at the team's request). All six plan pages are covered. |
| Evaluation (§14) | Done | ML, RAG, agents, latency, Spark scaling, the deterministic A/B/C comparison, and the real-LLM comparison of LLM only, LLM + RAG and full AutoInfra (`evaluation/eval_llm.py`). |
| Optional extensions | Not done | MLflow, Kafka, LSTM, cloud deployment: listed as optional in the plan. |

## 2. Item by item

### 2.1 Data and big data

| Plan item | Status | Where | Evidence |
|---|---|---|---|
| Unified schema without invented measurements (§5.5) | Done | `spark/feature_engineering.py` (machine, bearing, sensor ids, timestamp, features); `services/ingest_service.py` for uploads | `test_spark_features.py`, `test_ingest_service.py` |
| HDFS layout `/autoinfra/raw`, `/processed/features`, `/processed/aggregates` (§7) | Done | Job writes `features/`, `aggregates/` and `quality/` under the output path | `test_spark_features.py::test_spark_job_validates_and_adds_rolling_features` (local mode) |
| Validate schema, timestamps, missing values, duplicates, invalid readings (§7) | Done (this audit) | `quality_report()`: expected rows = files × channels, duplicates, short snapshots, non-finite samples, DAQ saturation, dead channels | same test: 8 files → 16 rows, 1 saturated snapshot found |
| Rolling mean / std, min / max, rate of change (§7) | Done (this audit) | `add_rolling_features()` | rolling mean equals pandas `rolling(3)`; rate per hour checked |
| Validate Spark against pandas on a sample (step 5) | Done | `extract_features` vs numpy | `test_spark_features.py::test_features_match_numpy_and_pandas` |
| Scalability study, clearly labelled (§14.4) | Done | `evaluation/bench_spark.py` | Synthetic scale-up, labelled as such in `docs/EVALUATION.md` |

**Hard-coding removed in this audit:** the Spark job had the input path, output path, Spark master
and a fixed "984 files × 4 bearings" row check built in. All four now come from arguments or
environment variables, and the row check is computed from what was read.

### 2.2 Machine learning

| Plan item | Status | Where | Evidence |
|---|---|---|---|
| MLP autoencoder trained on normal data (§8.1) | Done | `ml/autoencoder.py`, `ml/train_autoencoder.py` | Chronological 30 / 20 / 50 split; first 30 % (healthy) for training |
| Training-only scaler (§8.1) | Done | `ml/prepare_data.py` (RobustScaler fitted on the train split) | `ml/reproduce_checkpoint.py` re-trains and matches the stored scores |
| Threshold from validation data (§8.1) | Done | Q99 of validation reconstruction error = 0.5897 | `docs/phase3_autoencoder.md` |
| Architecture | Changed | 3 → 6 → 2 → 6 → 3, not the plan's 32-16-8 | There are only 3 input features per snapshot (RMS, kurtosis, peak-to-peak); a 32-wide layer on 3 inputs would memorise rather than compress |
| Model outputs are computed, not fixed | Verified | `POST /detect-anomaly` | `test_audit_no_hardcoding.py::test_model_rescores_stored_events_from_their_features`: 10 stored events re-scored from their raw features reproduce the stored errors. `::test_model_responds_to_new_unseen_telemetry`: a healthy-baseline row scores NORMAL; the same row with damage-like values scores POTENTIAL_ANOMALY with over 10× the error |
| Precision, recall, F1, FPR, lead time (§8.3) | Done | `evaluation/eval_ml.py` | `docs/EVALUATION.md` § 1 |
| ROC-AUC, false-negative rate (§8.3) | Done (this audit) | same script | Shared model ROC-AUC 0.981–0.992; FNR 0 for K ≤ 300. `test_evaluation_ml.py::test_roc_auc_and_fnr` |
| Optional fault classifier (§8.2) | Not done | — | IMS has one labelled failure, so a supervised classifier would have one positive example |
| C-MAPSS (§5.1) | Not done, by decision | — | Scope narrowed to IMS in the system-integration master plan; the team decided on 16 Dec 2026 to keep IMS only |

### 2.3 PostgreSQL

| Plan table | Implemented as | Status |
|---|---|---|
| `assets` | `factories`, `machines`, `components`, `sensors`, `sensor_mappings` | Done |
| `sensor_summary` | `anomaly_events` (features, error, status per snapshot) | Done |
| `maintenance_history` | `maintenance_records` (technician sign-offs) | Done |
| `fault_history` | Derived from consecutive alarms by `services/history_service.py` (fault episodes) | Done, derived rather than stored: the dataset has no recorded fault log, and inventing one is not allowed |
| `diagnosis_reports` | `incident_reports` (fault, confidence, risk score and level, ISO zone, human-review flag, full report JSON) | **Done (this audit)**: migration `c7e3b5a90f12`, `services/report_store.py`, `POST /generate-report`, `GET /reports/{id}`. `test_audit_no_hardcoding.py::test_generate_report_is_stored_and_read_back_identically` |
| Agents query through controlled functions (§9) | `services/db_service.py`, `history_service.py`, parameterised SQLAlchemy queries | Done |

### 2.4 Documents and RAG

| Plan item | Status | Where | Evidence |
|---|---|---|---|
| PyMuPDF → cleaning → section-aware chunking → embeddings → FAISS (§10.1) | Done | `rag/chunker.py`, `rag/embedder.py`, `rag/index_builder.py`, `rag/ingest_docs.py` | `test_chunker.py`, `test_embedder.py` |
| Chunk metadata: document name, equipment type, category, section, page, revision (§10.1) | Done (this audit) | Parsed from the PDF header ("DOCUMENT CODE", "REVISION", "EQUIPMENT TYPE", "DOCUMENT TYPE") | `test_audit_no_hardcoding.py::test_a_brand_new_document_is_parsed_indexed_and_retrieved`: a new pump-seal SOP generated in the test is parsed as `SOP-PUMP-SEAL-77` rev `REV3`, indexed, and returned first for a seal-leakage question |
| Query from asset type, suspected fault, abnormal sensors and task (§10.2) | Done (this audit) | `agents/maintenance_agent.py::build_query` uses the diagnosis, the dominant feature and the clipping flag; the asset type (read from the `components` table) re-ranks results | `::test_maintenance_query_is_built_from_the_diagnosis`, `::test_retrieval_depends_on_the_question` |
| Keep source ids for the report (§10.2) | Done | Every directive and citation carries `chunk_id`, document code and page | `test_evaluation_grounding.py` |
| Evidence-only prompt and "Insufficient evidence" (§10.3) | Done (this audit) | `services/qa_service.py` (`GET /ask`); maintenance agent | `test_llm_and_qa.py` (7 tests); `::test_ask_answers_from_the_manuals_or_says_insufficient` |
| RAG metrics (§10.4) | Done | `evaluation/eval_rag.py` | `docs/EVALUATION.md` § 3. Numbers there come from the offline fallback embedder; re-run on a machine with MiniLM |

**Hard-coding removed in this audit:**

* The chunker mapped three known filenames to fixed document codes. It now reads the code from
  the PDF, so a new manual needs no code change.
* The maintenance agent ran the same three queries for every event and always added a fixed
  "use a stethoscope" directive. It now builds one query from the diagnosis, and if nothing
  relevant is retrieved it says "Insufficient evidence".
* The compliance agent returned a fixed list of missing evidence. It now checks the asset
  register for velocity, tachometer and temperature sensors, checks the maintenance records for a
  lubricant analysis, and checks that the ISO limits it applies actually appear in the retrieved
  standard.

### 2.5 LLM

| Plan item | Status | Notes |
|---|---|---|
| API-based LLM (§6.1, §21) | Done, run live | `agents/llm_client.py` speaks the OpenAI-compatible chat API over HTTP, with no vendor SDK. Providers: OpenAI, Gemini, Groq, local Ollama, or any compatible URL |
| LLM explains, never decides (§11.3, §12) | Done | The narrative and `/ask` answers pass a guard: any number not in the retrieved passages or the computed telemetry, a missing citation, or a citation to a passage that was not retrieved, rejects the answer and the deterministic text is used. Risk, zone and diagnosis are computed before the LLM is called |
| Tested | Yes | `test_llm_and_qa.py` runs a local server that speaks the same protocol: it checks the request (path, auth header, system prompt, temperature 0), that the passages are in the prompt, that a grounded answer is accepted, and that an invented "11.7", an un-retrieved citation and an uncited answer are rejected. `evaluation/eval_llm.py` then ran the real model (`docs/EVALUATION.md` § 5b): on 20 questions the LLM alone gave 19 numbers not on the page that holds the answer and cited nothing; with retrieval it cited the right page in 19 answers and gave 0 such numbers. The run also found a bug in the narrative check (it rejected a narrative that quoted a risk factor's points), now fixed and tested |

### 2.6 Agents

| Plan agent | Built as | Inputs → outputs | Evidence that output follows input |
|---|---|---|---|
| Diagnostic (§11.1) | `agents/diagnostic_agent.py` + history tool node (`get_asset_history`) | Event, telemetry, baseline, history → fault hypothesis, confidence (0–1) with breakdown, cited evidence, rationale, alternatives | `::test_diagnosis_and_risk_change_with_the_event`: a late BRG-01 event gives ADVANCED_SPALLING with risk ≥ 30 points above a healthy BRG-04 event, which gives NOMINAL; a borderline BRG-03 event gets a lower confidence |
| Compliance (§11.2) | `agents/compliance_agent.py` | Asset, diagnosis, telemetry → indicative ISO zone, cited checklist, missing evidence, `iso_limits_in_source` | `::test_compliance_check_follows_the_telemetry_sent`: 0.05 g gives Zone A/B, 1.5 g gives Zone C/D. `::test_iso_velocity_is_the_stated_formula_and_zones_are_monotonic` |
| Maintenance (RAG) | `agents/maintenance_agent.py` | Diagnosis, asset type → cited directives or "Insufficient evidence" | see § 2.4 |
| Reporter (§11.3) | `agents/graph.py` report node + `agents/report_render.py` | All of the above → report with RCA and a source for every claim; no risk score of its own | `::test_two_events_give_two_different_reports`; `test_graph_workflow.py` (11 tests) |
| Risk (§12) | `risk/risk_engine.py` | Error ratio, persistence, trend, ISO zone, clipping, past episodes → score 0–100, level, per-factor contributions | `::test_risk_score_matches_the_risk_engine_for_the_same_event`; `test_risk_engine.py` (17 tests, including monotonic behaviour) |
| LangGraph flow (§11.4) | `agents/graph.py` `StateGraph` | diagnostic → history → maintenance → compliance → risk → report | `test_graph_workflow.py` |

### 2.7 API and dashboard

All seven plan routes exist and are tested: `POST /detect-anomaly`, `GET /assets`,
`GET /assets/{id}/history`, `POST /diagnose`, `POST /compliance-check`, `POST /generate-report`,
`GET /reports/{id}` (`test_api.py`, `test_audit_no_hardcoding.py`).

Plan dashboard page → web-app page: Overview → Fleet overview; Asset Monitoring → Telemetry
trends and Asset register; Anomaly Detection → Anomaly inspector; AI Diagnosis and RCA Report →
Incident report; Compliance → Manual search and ISO 10816-3 check. The incident report page now
saves each generated report and shows its database id. The Manual search page now shows a
grounded answer above the passages.

## 3. Bugs found by the audit tests

* `POST /detect-anomaly` crashed when a row left out the optional `min_value` / `max_value`.
  Fixed in `services/ingest_service.py`.
* The Manual search answer quoted the Group 1 zone limits (2.3 / 4.5 / 7.1 mm/s) without the
  heading that says they are for Group 1, next to the Group 2 limits the system actually uses
  (1.4 / 2.8 / 4.5 mm/s). Quoted sentences now carry their section heading.
* The report renderer rejected a report that carried its new `report_id`. Fixed in
  `agents/report_render.py`.
* The real-LLM run found the narrative check rejecting a correct narrative that quoted a risk
  factor's points ("trend (4.54 pts)"). Fixed in `agents/provider.py`.
* After the LLM client rewrite, the "LLM not configured" message no longer said which variable
  was missing. It now names it (for example "OPENAI_API_KEY not set").

## 4. What is a rule table, and why that is not hard-coding

Some values in the code are fixed on purpose. They are inputs to a calculation, each with a
stated source, not answers:

| Fixed value | Source | What it is used for |
|---|---|---|
| ISO 10816-3 zone limits, group 2: 1.4 / 2.8 / 4.5 mm/s | The standard | Classifying an estimated velocity |
| Shaft speed 2000 RPM; BPFO 236.4 Hz | IMS dataset documentation; ZA-2115 geometry | Converting acceleration to velocity |
| Threshold 0.5897 | Q99 of the validation errors | Calling a snapshot anomalous |
| Kurtosis > 4 (Pearson) for an impulsive signal | NSK guide, cited in the rationale | One input to the fault rules |
| Diagnosis rules (e.g. kurtosis elevated and RMS ≥ 2× baseline → advanced spalling) | Bearing-diagnostics literature, documented in `agents/diagnostic_agent.py` | Choosing the hypothesis |
| Risk weights | `risk/risk_engine.py` config, documented | Combining the six factors |
| Confidence ceiling 0.90 | Design rule: telemetry alone cannot confirm a fault | Capping confidence until a technician inspects |

If one of these changes, the outputs change with it; the tests above show that when the
telemetry changes, the hypothesis, confidence, zone, risk and report change too. The fault
labels themselves (ADVANCED_SPALLING, etc.) are a fixed vocabulary, as any classifier's are.

## 5. Real-world readiness: honest limits

* **One failure.** Every detection and forecasting number comes from one run-to-failure on one
  rig. It shows the method works on that run, not that it generalises.
* **Three features.** The model sees RMS, kurtosis and peak-to-peak per snapshot. It cannot tell
  inner-race from outer-race from rolling-element faults; that needs envelope spectra.
* **The ISO zone is an estimate** from acceleration, not a measured velocity.
* **The manuals were written for the project.** A real deployment needs the plant's own OEM
  manuals and SOPs; the pipeline ingests them without code changes (tested above).
* **One LLM tested.** Gemini `gemini-3.5-flash-lite` on 20 questions and 14 incidents; other models are untested, and answers vary between runs. The deterministic path is complete without any LLM.
* **Retrieval numbers** in `docs/EVALUATION.md` use the offline fallback embedder; MiniLM should
  do better and should be re-measured.
* **No login or roles.** Anyone who can reach the API can sign off a report.
* **C-MAPSS not used.** The plan's primary dataset was dropped when the scope narrowed to IMS.

## 6. How this was checked

Run on 16 Dec 2026 in a Linux sandbox with PostgreSQL 16, the offline fallback embedder and no
LLM key, with the API and web app running for the browser tests:

```bash
E2E_BASE_URL=http://127.0.0.1:3000 .venv/bin/python -m pytest -q
```

Result: **166 passed, 0 failed** (65 s). After the real-LLM run added two tests: **168 passed, 0 failed**.

Evaluations re-run for this audit (outputs in `outputs/evaluation_phase6/`):

* `python -m evaluation.eval_ml`: adds ROC-AUC and FNR; all earlier figures unchanged.
* `python -m evaluation.eval_agents`: 54 of 55 items cite an existing chunk (was 64 / 64 with the
  old fixed queries); the other is an "Insufficient evidence" directive. 0 of 58 numbers with
  units ungrounded.
* `python -m evaluation.eval_comparison`: updated A / B / C table in `docs/EVALUATION.md` § 5.
