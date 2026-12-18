# Limitations: what was measured, what was fixed, what is left

Every number here comes from a script in this repository. The command that produced it is next to it.
The system was run end to end on the NASA IMS second test (4 bearings, 984 snapshots each, 12 to 19 Feb 2004).

## Fixed in this round

### 1. Healthy bearings were treated as failing (cross-bearing transmission)

**What was wrong.** The four bearings share one shaft. Once BRG-01 was badly damaged, its vibration showed up
on the other three sensors. The system judged each sensor on its own, so the healthy bearings received
confident fault diagnoses (up to 0.90) and BRG-02 raised a "stop the machine" P1 alert, even though only BRG-01
failed in this test.

**Fix.** `services/fleet_context.py`. A bearing is a *likely follower* when another bearing went into sustained
alarm (6 flagged readings in a row) at least 12 hours earlier and is still in alarm. Followers are capped at P2
("inspect this shift") and their diagnosis confidence is multiplied by 0.6, with the reason written into the
alert, the diagnosis evidence and the report. Their risk score is not changed: it still describes the sensor's
own signal. Signal loss is never downgraded.

**Measured** (`python -m evaluation.eval_forecast`, `outputs/evaluation_phase6/fleet_context/`):

| Bearing | P1 readings before | P1 readings after | Diagnosis confidence from 18 Feb, median before → after | max before → after |
|---|---|---|---|---|
| BRG-01 (failed) | 14 | 14 | 0.900 → 0.900 | 0.900 → 0.900 |
| BRG-02 | 1 | 0 | 0.520 → 0.312 | 0.816 → 0.490 |
| BRG-03 | 0 | 0 | 0.407 → 0.244 | 0.534 → 0.321 |
| BRG-04 | 0 | 0 | 0.629 → 0.378 | 0.900 → 0.540 |

BRG-01's alerts and diagnosis are unchanged. BRG-02 and BRG-04 were followers by about 45 hours.

**What is still true.** BRG-02 and BRG-04 still get P2 alerts (19 and 30 readings). That is deliberate: a
follower is still inspected within the shift, because the rule cannot rule out a genuine second fault. The
rule was designed on the one run where the answer is known, so its 12-hour lead and 0.6 factor are not
validated on other data.

### 2. No way to add new data (the dataset was static)

**What was wrong.** The app only showed the 3,936 recorded predictions loaded at setup. The model checkpoint
was gitignored, so nothing could be scored again.

**Fix.**
* `ml/reproduce_checkpoint.py` retrains the shared autoencoder from its seed when the checkpoint is missing and
  refuses it unless it reproduces the stored results. Result (`outputs/models/checkpoint_verification.json`):
  538 of 538 flags agree, threshold 0.589657 vs 0.589656 stored, largest relative error difference 0.035%.
  The file also records SHA-256 hashes of the checkpoint, scalers, predictions and thresholds.
* Upload: `POST /ingest/raw` (an IMS snapshot file) and `POST /ingest/features` (a feature CSV), and the
  *Upload data* page. Same features, scaler, model and threshold as the recorded run. A check-only mode scores
  without storing. Re-uploads are skipped, not duplicated.
* Replay: `scripts/replay_stream.py` streams the recorded run into a separate database one snapshot at a time,
  so alerts open, escalate and clear as readings arrive.

**Measured.** Scoring the 3,936 recorded feature rows through the upload path reproduces every stored error
(flag agreement 1.0, largest relative difference 0.014%, both clipping events detected). The full replay
streamed 984 snapshots in 254 s and produced the same notifications as rebuilding them from history. After the
fleet-context rule (section 1) was added, the replay was run again into a fresh database: the 52 notifications
it raised are identical to the rebuilt history (bearing, priority, kind, status, times, occurrences). That rerun
was slower because the fleet table is rebuilt from the database after every stored snapshot; its time was not
recorded.

### 3. No alerting

**Fix.** `services/notification_service.py`, the *Notifications* page and the header badge.

| Priority | Raised when | Respond within |
|---|---|---|
| P1 Critical | risk CRITICAL, estimated ISO Zone D, or clipping on a flagged reading | 1 h |
| P2 High | risk HIGH with 3 of the last 12 readings flagged, estimated Zone C, signal lost, or a likely follower that would otherwise be P1 | 8 h |
| P3 Medium | 3 flagged readings in a row | 72 h |
| P4 Info | one reading above the threshold | none |

One alert per bearing stays open and is updated; a higher priority supersedes it; 6 normal readings in a row
resolve it. Acknowledge (named), snooze and resolve are recorded. New live P1/P2 alerts are posted to
`AUTOINFRA_NOTIFY_WEBHOOK` if set (Slack- and Teams-compatible JSON).

**Measured on the recorded run** (`python -m services.notification_service`): BRG-01 went P3 at 16 Feb 22:02,
P2 at 23:12 (about 55 hours before the end of the run) and P1 at 18 Feb 22:22. After the fleet-context fix the
only P1 in the run is BRG-01's.

### 4. No estimate of how long is left

**Fix.** `services/forecast.py`: time until the indicative Zone C level (RMS 0.424 g, the 2.8 mm/s boundary
converted at the BPFO frequency), from a robust trend of log RMS over the last 24 h. Shown on the Risk page
and at `GET /forecast/{bearing}`. No forecast is made outside an anomaly episode or when the trend is flat.

**Measured** (backtest on BRG-01 from its alarm onset to the first Zone C reading at 19 Feb 04:22,
`outputs/evaluation_phase6/forecast/`):

| Window | Forecasts made | Median error, central | Too optimistic, central | Median error, "as soon as" | Too optimistic, "as soon as" | Truth inside range | Control forecasts of Zone C within 72 h |
|---|---|---|---|---|---|---|---|
| 6 h | 173 of 328 | 21.7 h | 75% | 8.9 h | 44% | 49% | 15 |
| 12 h | 199 of 328 | 31.5 h | 79% | 16.2 h | 55% | 45% | 11 |
| 24 h (used) | 188 of 328 | 46.8 h | 100% | 11.9 h | 74% | 26% | 0 |

**Read this honestly.** The forecast is too optimistic: this bearing's decline sped up faster than a constant
growth rate, so the central estimate always said more time was left than there was. The UI therefore leads
with the "as soon as" figure and prints the backtest next to it. The 24 h window was kept because the shorter
windows forecast Zone C on the healthy bearings (none of which reached it). It is a lower bound on urgency,
not a date, and it is tested on one bearing.

## Still open

| Limitation | Effect | What would fix it |
|---|---|---|
| One run-to-failure, proxy labels | Precision, F1, the fleet-context rule and the forecast are all measured on the same single failure. | More run-to-failure data (IMS tests 1 and 3, CWRU, FEMTO/PRONOSTIA). |
| No real fault labels per snapshot | "False alarm" on a healthy bearing may be real transmitted vibration. | Labelled data or a maintenance log. |
| ISO zone is estimated, not measured | Velocity is derived from acceleration at one frequency; it is not a certified ISO 10816-3 measurement. | A velocity sensor or a spectrum-based integration. |
| Model uses 3 time-domain features | Cannot tell outer race from inner race or ball faults; the diagnosis uses rules on RMS and kurtosis. | Envelope spectrum at the bearing defect frequencies (BPFO 236.4 Hz, BPFI, BSF). |
| Forecast is optimistic | See section 4. | A model that allows accelerating growth, trained on more failures. |
| RAG corpus is three short project-written manuals (23 chunks) | Retrieval is easy; scores will not carry over to real OEM manuals. The overnight numbers used the offline fallback embedder; MiniLM was not measured in this sandbox. | Real OEM manuals; re-run `python -m evaluation.eval_rag` with MiniLM. |
| One LLM, small test set | The LLM path was run against Gemini `gemini-3.5-flash-lite` on 20 questions and 14 incidents (`docs/EVALUATION.md` § 5b). Other models are untested, answers vary between runs, and only 2 of the 14 incidents are proxy-faulty. | More models and more events; re-run `python -m evaluation.eval_llm`. |
| Spark timed on synthetic data in local mode | Not cluster or HDFS numbers. | Run `spark/feature_engineering.py` on a cluster with the raw files. |
| Uploads assume the IMS rig | 4 bearings, 20 kHz snapshots, the same healthy baseline. Another machine needs its own scaler and threshold. | Per-asset onboarding: fit scalers and threshold on its first healthy days. |
| No authentication | Anyone who can reach the API can upload, acknowledge and sign off. | Login and roles before any shared deployment. |
