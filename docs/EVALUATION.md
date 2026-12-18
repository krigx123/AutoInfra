# AutoInfra Phase 6 evaluation

Every number below was produced by the scripts in `evaluation/` in the overnight run
(2026-12-11, 4-CPU Linux container, Python 3.13). Raw results, per-item tables and plots are in
`outputs/evaluation_phase6/`. Re-run everything with:

```bash
python -m evaluation.eval_ml
python -m evaluation.bench_spark
python -m evaluation.eval_rag
python -m evaluation.eval_agents
python -m evaluation.eval_comparison
AUTOINFRA_AGENT_PROVIDER=gemini python -m evaluation.eval_llm   # needs GEMINI_API_KEY (section 5b)
```

**Read this first: conditions of this run.**

| Condition | Effect on the results |
|---|---|
| No raw IMS files and no HDFS in the environment | The Spark benchmark ran on **synthetic** files in the raw IMS format, in Spark local mode (section 2). |
| `huggingface.co` unreachable | `all-MiniLM-L6-v2` could not be downloaded. The index and every RAG number use the offline **hashed-projection fallback** embedder (`rag/embedder.py`). |
| No LLM key in the overnight run | Section 5 compares deterministic stand-ins. **The real-LLM comparison was run on 16 Dec 2026 with Gemini (`gemini-3.5-flash-lite`) and is in section 5b.** |
| No ground-truth fault labels in IMS | ML metrics use a stated **proxy label** (section 1). They measure agreement with that proxy, not true accuracy. |

---

## 1. Anomaly detection (ML)

Script: `evaluation/eval_ml.py`. Outputs: `outputs/evaluation_phase6/ml/`.

**Proxy labels.** IMS 2nd_test ends with an outer-race failure of bearing 1 (BRG-01); the
other three bearings did not fail.

* Positives: the last *K* test-split snapshots of BRG-01, with K ∈ {50, 100, 200, 300} (the test
  split has 492 snapshots per bearing; one snapshot every 10 minutes).
* Negatives: all test-split snapshots of BRG-02, BRG-03 and BRG-04 (the healthy controls).
* Primary protocol: the earlier BRG-01 test snapshots are an unlabelled transition and are left
  out. The strict protocol counts them as negatives; results for it are in `proxy_label_metrics.csv`.
* Snapshots with RMS below 0.01 g are left out. These are the last 2 snapshots of the run, where
  every channel reads near zero because the rig stopped or the sensors dropped out.

**Results.** Primary protocol, signal loss excluded, 1,470 control snapshots:

| Model | K | Precision | Recall | F1 | False-negative rate | ROC-AUC | False-positive rate on controls |
|---|---:|---:|---:|---:|---:|---:|---:|
| Shared autoencoder (deployed) | 50 | 0.238 | 1.000 | 0.385 | 0.000 | 0.992 | 0.109 |
| Shared autoencoder (deployed) | 100 | 0.385 | 1.000 | 0.556 | 0.000 | 0.987 | 0.109 |
| Shared autoencoder (deployed) | 200 | 0.556 | 1.000 | 0.714 | 0.000 | 0.981 | 0.109 |
| Shared autoencoder (deployed) | 300 | 0.652 | 1.000 | 0.789 | 0.000 | 0.981 | 0.109 |
| Bearing-wise autoencoders | 50 | 0.095 | 1.000 | 0.174 | 0.000 | 1.000 | 0.324 |
| Bearing-wise autoencoders | 100 | 0.174 | 1.000 | 0.296 | 0.000 | 0.999 | 0.324 |
| Bearing-wise autoencoders | 200 | 0.296 | 1.000 | 0.457 | 0.000 | 0.991 | 0.324 |
| Bearing-wise autoencoders | 300 | 0.387 | 1.000 | 0.558 | 0.000 | 0.989 | 0.324 |

How to read this:

* ROC-AUC ranks the raw reconstruction error with no threshold: how often a faulty snapshot
  scores above a healthy one. It is 0.98 to 0.99 for the shared model. Added 16 Dec; the other
  columns are unchanged by that rerun.
* Recall is 1.0 at every K up to 300 (false-negative rate 0). Every one of BRG-01's last 300 usable snapshots is above
  the threshold.
* The false positives are the same at every K (160 control snapshots for the shared model), so
  precision and F1 rise with K only because the number of positives grows. The informative
  figures are recall and the **false-positive rate on controls**: 10.9 % for the shared model,
  32.4 % for the bearing-wise models.
* The control alarms cluster in the last day of the run (see the lead-time table below). This is
  consistent with vibration from the failing BRG-01 reaching the other channels on the same
  shaft. The proxy counts every one of them as a false positive.

Plots: `metrics_vs_K.png`, `confusion_matrices_shared.png`.

**Detection lead time.** A *persistent alarm* is P consecutive anomalous test-split snapshots
(P = 3 and P = 6 gave the same times). The run ends at 2004-02-19 06:22:39.

| Model | Bearing | First persistent alarm | Hours before end of run | Hours before first DAQ clipping |
|---|---|---|---:|---:|
| Shared | BRG-01 (failed) | 2004-02-16 21:42 | **56.67** | **55.33** |
| Shared | BRG-02 (control) | 2004-02-18 19:32 | 10.83 | no clipping |
| Shared | BRG-03 (control) | none | – | – |
| Shared | BRG-04 (control) | 2004-02-18 18:52 | 11.50 | no clipping |
| Bearing-wise | BRG-01 (failed) | 2004-02-16 03:12 | 75.17 | 73.83 |
| Bearing-wise | BRG-02 / 03 / 04 | 02-18 12:42 / 02-18 12:12 (P=3) / 02-17 09:42 (P=3) | 17.67 / 18.17 / 44.67 | – |

![lead time](../outputs/evaluation_phase6/ml/lead_time_BRG01.png)

## 2. Big data: PySpark feature job

Script: `evaluation/bench_spark.py`. Outputs: `outputs/evaluation_phase6/spark/`.

**This benchmark ran on synthetic data, in Spark local mode.** The script generates 984 files
with the same names, row count (20,480) and 4-channel tab-separated format as IMS 2nd_test,
524 MB in total. The signals are random vibration-like noise, not real measurements. It then runs
the unchanged `extract_features` function and schema from `spark/feature_engineering.py` with
Spark 4.3 `local[*]` on 4 cores, reading from and writing to the local disk instead of HDFS. Each
time below is the median of 2 runs after a warm-up. Pass `--raw-dir <dir>` to benchmark real IMS
files.

| Share of files | Files | Input (MB) | Feature rows | Wall time, median (s) | Files/s |
|---:|---:|---:|---:|---:|---:|
| 25 % | 246 | 131 | 984 | 2.84 | 86.7 |
| 50 % | 492 | 262 | 1,968 | 4.77 | 103.1 |
| 100 % | 984 | 524 | 3,936 | 8.86 | 111.0 |
| 25 %, single-process Python, same function | 246 | 131 | 984 | 7.82 | 31.5 |

Spark session start-up took 4.34 s and is not included in the times. Time grows roughly linearly
with data size. On the 25 % subset, Spark local mode was about 2.8× faster than the
single-process baseline. No cluster or HDFS numbers were measured.

## 3. Retrieval (RAG)

Script: `evaluation/eval_rag.py`. Labelled set: `evaluation/rag_questions.json`. Outputs:
`outputs/evaluation_phase6/rag/`.

The set has 20 questions over the three project-generated manuals (23 chunks). Each question is
labelled with the expected document and page. A retrieved chunk counts as relevant when its
document and page match the label. Recall@k is measured against all chunks on the expected
page(s). The similarity cut-off was disabled so that ranking is measured on its own.

| Metric | k = 1 | k = 3 | k = 5 |
|---|---:|---:|---:|
| Precision@k | 0.750 | 0.467 | 0.360 |
| Recall@k | 0.335 | 0.588 | 0.748 |
| Hit@k | 0.750 | 1.000 | 1.000 |

* MRR is **0.875**.
* Median query latency is 0.28 ms (p95 0.33 ms) with the index already loaded.
* With the production cut-off (0.25 for the fallback embedder), 19 of the 20 questions
  (95 %) still get a relevant chunk in the top 4.
* All five top-1 misses land on a neighbouring page, or on a page of another manual that covers
  the same topic. Examples: the lubrication question went to NSK page 2 instead of Rexnord page 2,
  and the temperature-limit question went to NSK page 2 instead of Rexnord page 4.

All of these numbers come from the **hashed-projection fallback** embedder. They will change with
MiniLM: rebuild the index with `python -m rag.ingest_docs` and run the script again.

## 4. Agents: groundedness, hallucination, latency

Script: `evaluation/eval_agents.py`, with the checker in `evaluation/grounding.py`. Outputs:
`outputs/evaluation_phase6/agents/`.

**Event set.** 14 stored events: for each bearing, the first, middle and last flagged test
snapshot with usable signal, plus BRG-01's first DAQ clipping snapshot (02-19 05:02) and its final
signal-loss snapshot (02-19 06:22). The workflow ran with no LLM, so the deterministic narrative
is what was checked.

| Check | Result |
|---|---|
| Maintenance directives and compliance items that cite an existing chunk | **54 / 55 (98 %)**. All 54 chunk ids are also present in PostgreSQL `document_chunks`. The one other item is an explicit "Insufficient evidence" directive (BRG-01, 02-18 01:02, incipient raceway defect): with the offline fallback embedder no maintenance passage passed the similarity cut-off, so the agent says so instead of issuing a fixed instruction. Rerun on 16 Dec after the maintenance agent began building its query from the diagnosis; the previous run, with three fixed queries, measured 64 / 64. |
| Document citations that point to the right document and page | 100 % |
| Document citation excerpts that occur verbatim in the cited chunk | 100 % |
| Numbers with units (mm/s, Hz, g, deg C, days, hours, RPM, kW, V, %) checked | 58 |
| Numbers with units found in neither retrieved text nor the system's own measurements or calculations | **0** |
| End-to-end latency per report | 124.6 ms median warm; 4.7 s for the first, cold report (index and model loading) |
| Median latency by node | history 48.0 ms, diagnostic 44.3 ms, compliance 21.7 ms, report 6.1 ms, maintenance 5.5 ms, risk 1.6 ms |

The checker is tested in `tests/test_evaluation_grounding.py`. That test adds a forged directive
with an invented "11.7 mm/s" limit, an invented "37 hours" and a fake chunk id; the checker flags
all three. Two limits apply:

* Matching tolerates rounding. A report value matches a source value rounded to the same number
  of decimals, so an invented number that happens to equal a rounded measurement passes. The
  count of 0 is a lower bound on invented numbers, not a proof that there are none.
* Numbers without a unit are not checked.

**Diagnosis outputs on this event set** (`agent_groundedness.csv`):

* BRG-01 moves from statistical drift (confidence 0.22) to an incipient raceway defect (0.74) to
  advanced spalling (0.90).
* The control bearings' late alarms are diagnosed as distributed degradation, with confidence up
  to 0.90. Each channel is diagnosed on its own and coupling between bearings is not modelled, so
  this is a known false-attribution risk (section 6).

## 5. What each layer adds

Script: `evaluation/eval_comparison.py`. Outputs: `outputs/evaluation_phase6/comparison/`.

**The LLM variants were not run, because no API key was available.** The script compares the
deterministic counterparts on the same inputs:

* **A. template (no RAG):** severity from the anomaly interpretation plus a fixed text. It stands
  in for "LLM-only", meaning an answer with no evidence.
* **B. RAG:** the original 4-agent sequential pipeline, kept as
  `AgentOrchestrator.generate_incident_report_legacy`.
* **C. full AutoInfra:** the LangGraph workflow, which adds diagnosis, asset history, ISO
  estimate, risk, RCA and citations.

With `OPENAI_API_KEY` or `GEMINI_API_KEY` set, part 3 also runs LLM-only and LLM+RAG prompts
through `agents.provider.llm_complete`.

**Part 1: incident reports on the 14-event set.** Each element column is the share of reports
that contain it.

| Variant | Latency, median (ms) | Actionable items | Items citing a valid chunk | Document citations per report | Numbers with units not grounded | Diagnosis with confidence | ISO zone from acceleration | Risk score | Asset history | RCA | Source list |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A. template (no RAG) | 0.02 | 1.0 | 0 % | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| B. RAG | 24.6 | 3.8 | 89 %† | 0* | 0 | 0 | 1.0 | 0 | 0 | 0 | 0 |
| C. full AutoInfra | 150.3 | 3.9 | 96 %† | 5.6 | 0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |

\* B cites chunks inside its directives but produces no separate source list.

† The items that do not cite a chunk are explicit "Insufficient evidence" directives, issued when retrieval finds no passage above the cut-off (rerun 16 Dec; with the earlier fixed queries both B and C scored 100 %).

A cited ISO action requirement is present in 2 of the 14 reports (14 %) for both B and C. Those
are the only events that are in Zone C, are in Zone D or have clipping; the other events need no
such requirement.

**Part 2: when each variant escalates.** This uses every test snapshot with usable signal (1,570)
and the proxy labels from section 1 with K = 100.

| Escalation rule | Precision | Recall | F1 | False-positive rate on controls |
|---|---:|---:|---:|---:|
| Model alarm only (error above threshold) | 0.385 | 1.000 | 0.556 | 0.109 |
| A / B: interpretation severity "critical" (error at least 3× threshold) | 0.493 | 1.000 | 0.660 | 0.070 |
| C: risk level HIGH or CRITICAL | 0.612 | 0.710 | 0.657 | **0.031** |

The risk engine cuts control false alarms by more than half compared with the severity rule
(3.1 % against 7.0 %). The cost is recall: risk builds over persistence and trend, so 29 of the
last 100 BRG-01 snapshots fall short of HIGH.

**Part 3: question answering.** Keyword recall of the expected facts over the 20 questions:

| Variant | Keyword recall |
|---|---:|
| Extractive RAG, top-1 chunk | 0.750 |
| Extractive RAG, top-3 chunks | 0.975 |
| LLM-only, LLM + RAG | superseded by section 5b, which runs them on a real model |

![report elements](../outputs/evaluation_phase6/comparison/report_elements.png)

## 5b. Real LLM: LLM only vs LLM + RAG vs full AutoInfra

Script: `evaluation/eval_llm.py`. Outputs: `outputs/evaluation_phase6/llm/` (every answer and
report text is in the CSVs). Run on 16 Dec 2026 with Google Gemini `gemini-3.5-flash-lite` through
its OpenAI-compatible API, temperature 0, with the offline fallback embedder for retrieval.

This is the implementation plan's research question (§14.2), on the same inputs for each system:

* **LLM only:** the model answers from its own knowledge.
* **LLM + RAG:** the model gets the retrieved manual passages and an evidence-only instruction.
* **AutoInfra:** for questions, what `GET /ask` returns (the LLM + RAG answer after the number and
  citation check). For incidents, the LangGraph workflow: deterministic diagnosis, risk and ISO
  estimate, retrieved directives, with the LLM writing only the narrative, which is checked.

**Part 1: 20 manual questions** (`evaluation/rag_questions.json`, written before any run, with the
expected page and the facts a correct answer must contain).

| | LLM only | LLM + RAG | AutoInfra |
|---|---:|---:|---:|
| Answers given | 20 | 19 | 20 (1 "Insufficient evidence") |
| Answers containing every expected fact | 5 | 18 | 18 |
| Mean share of expected facts present | 0.48 | 0.97 | 0.93 |
| Answers citing the page that holds the answer | 0 | 19 | 19 |
| Numbers with units not found on the page that holds the answer | 19 | 0 | 0 |
| Citations to pages that do not exist | 0 | 0 | 0 |
| Median latency | 1.24 s | 0.84 s | 0.83 s |

The one question with no LLM + RAG answer (Q20, the technician sign-off checklist) retrieved no
passage above the cut-off, so no model was called and AutoInfra answered "Insufficient evidence";
the expected page was retrieved for the other 19 (95 %). The 19 answers are the same in both
columns; AutoInfra's mean is lower only because its refusal on Q20 counts as 0 out of 20. The
check rejected no LLM answer in this run.

What the LLM alone got wrong, from `llm_questions.csv`:

* **Q01**, Zone C for a group 2 machine on a rigid support: "1.8 mm/s to 4.5 mm/s". The manual,
  and the published standard, say 2.8 to 4.5 mm/s.
* **Q14**, the ZA-2115's dynamic load rating: "approximately 34,100 lbs". The manual says
  64,500 lbf.
* **Q13**, when a bearing must be locked out: it gave a temperature rule of its own (85 °C); the
  manual's rule is replacement within 48 operating hours.

Two caveats. The manuals are project-written, so for plant-specific values such as Q14 the
model cannot know the "right" number; that is the point of retrieval, since a real plant's
values are in its own documents. And the facts check is substring matching, so a correct answer
worded differently ("Lithium Complex" for "lithium-complex") counts as a miss; this affects the
LLM-only column most.

**Part 2: 14 incident events** (the set of section 4: early, middle and late alarms on every
bearing, BRG-01's first clipped snapshot and its final signal-loss snapshot). Each LLM variant
receives the rig description and the snapshot's RMS, kurtosis, peak-to-peak, min/max voltage,
reconstruction error and threshold, and returns a JSON diagnosis. Proxy labels as in section 1
(K = 100): 2 of the events are proxy-faulty, 9 are on healthy control bearings.

| | LLM only | LLM + RAG | AutoInfra |
|---|---:|---:|---:|
| Proxy-faulty events escalated to HIGH or CRITICAL | 2 of 2 | 1 of 2 | 2 of 2 |
| Healthy-bearing events escalated to HIGH or CRITICAL | 4 of 9 (3 CRITICAL) | 0 of 9 | 2 of 9 |
| Dead-sensor snapshot (BRG-01, 02-19 06:22, RMS 0.0015 g) | "no fault", LOW | "normal", LOW | **signal loss**, HIGH |
| ISO zone matching the acceleration-based estimate | 2 of 14 | 1 of 14 (13 "unknown") | 14 of 14 (by construction) |
| Recommended actions | 23 | 9 | 55 |
| Actions citing an existing manual passage | 0 | 7 | 54 |
| Numbers with units not in the variant's inputs | 0 | 0 | 0 |
| LLM narratives accepted by the check | n/a | n/a | 14 of 14 |
| Median latency per report | 1.41 s | 1.06 s | 1.71 s |

How to read it:

* **The dead sensor is the clearest difference.** Both LLM variants read a near-zero signal as a
  healthy bearing. AutoInfra measures the RMS against a floor, calls it signal loss and keeps the
  risk HIGH until someone checks the sensor.
* **The LLM alone over-escalates.** It put 3 healthy-bearing snapshots at CRITICAL and guessed
  ISO zones (C or D for healthy bearings) that the acceleration estimate does not support.
* **LLM + RAG becomes cautious rather than right.** It escalated no healthy bearing but missed one
  of the two faulty events, and left the ISO zone "unknown" in 13 of 14 because the passages give
  velocity limits and the model has no way to convert acceleration.
* **AutoInfra's escalations are the risk engine's**, so its 2 healthy-bearing escalations are the
  late-run BRG-02 and BRG-04 snapshots already discussed in sections 1 and 6.
* With only 2 proxy-faulty events, the escalation rows are illustrations, not rates.

**Development note.** The script ran three times. Run 1 lost one answer to a rate-limit error
(HTTP 429) after three retries; the client now retries rate limits and busy responses with
backoff (`AUTOINFRA_LLM_RETRIES`). Run 2 showed the narrative check wrongly rejecting a narrative
that quoted a risk factor's points ("trend (4.54 pts)"), because those points were missing from
the values a narrative may quote; that is fixed and tested
(`tests/test_llm_and_qa.py::test_narrative_may_quote_risk_factor_points`). The tables are from
run 3. LLM output varies between runs even at temperature 0, so individual answers differ. Across the
three runs: the LLM alone included 0.38 to 0.48 of the expected facts, against 0.97 to 1.0 for
LLM + RAG, and gave 18 to 20 numbers not on the answering page, against 0; it escalated 3 or 4 of
the 9 healthy-bearing events, against 0 or 1 for LLM + RAG; LLM + RAG escalated 1 of the 2
proxy-faulty events each time; and both LLM variants called the dead-sensor snapshot healthy in
every run.

![unsupported numbers](../outputs/evaluation_phase6/llm/llm_unsupported_numbers.png)

## 6. Fleet context and time-to-Zone-C forecast

Script: `python -m evaluation.eval_forecast`. Outputs: `outputs/evaluation_phase6/fleet_context/` and
`outputs/evaluation_phase6/forecast/` (CSV, JSON, `forecast_backtest_BRG01.png`).

**Fleet context.** The same notification rules and diagnostic agent, run with and without the follower rule
(`services/fleet_context.py`):

| Bearing | P1 readings without → with | Median diagnosis confidence from 18 Feb, without → with |
|---|---|---|
| BRG-01 | 14 → 14 | 0.900 → 0.900 |
| BRG-02 | 1 → 0 | 0.520 → 0.312 |
| BRG-03 | 0 → 0 | 0.407 → 0.244 |
| BRG-04 | 0 → 0 | 0.629 → 0.378 |

**Forecast backtest.** At each BRG-01 snapshot from its sustained-alarm onset to the first indicative Zone C
reading (19 Feb 04:22), a forecast was issued from the readings up to then and compared with the hours that
actually remained. With the 24 h window used in the app, 188 of 328 issue points produced a forecast; the
central estimate was too optimistic every time (median error 46.8 h); the "as soon as" bound had a median error
of 11.9 h and was too optimistic 74% of the time; no healthy bearing was forecast to reach Zone C within 72 h.
Shorter windows are less optimistic on BRG-01 but forecast Zone C on healthy bearings (table in
`docs/LIMITATIONS.md`). This is one failure; it is a description of behaviour here, not a validated accuracy.

## 7. Limitations

* **Proxy labels.** Real per-snapshot fault labels do not exist for IMS. Precision and F1 depend
  on the chosen K, and control alarms near the end of the run may be real coupled vibration
  rather than false alarms.
* **Synthetic Spark data, local mode only.** These are not cluster or HDFS numbers.
* **Fallback embedder for RAG.** The retrieval quality of `all-MiniLM-L6-v2` was not measured.
* **Small RAG corpus.** It has 23 chunks from three short project-generated manuals, so retrieval
  is easy and the scores will not carry over to real OEM documentation.
* **Hallucination check.** It is rounding-tolerant and only checks numbers with units (section 4).
* **No LLM variants.** The LLM-only and LLM+RAG rows are empty.
* **Cross-channel rule tuned on one run.** Controls used to receive confident "distributed degradation"
  diagnoses late in the run; the fleet-context rule (section 6) now lowers them, but its settings were chosen
  on the only failure available.
* **Forecast is optimistic.** See section 6.
* **ISO zone is estimated.** The zone is derived from acceleration at a stated frequency (BPFO
  236.4 Hz at 2000 RPM). It is indicative only, not a certified ISO 10816-3 velocity measurement.
