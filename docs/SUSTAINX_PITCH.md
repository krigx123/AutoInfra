# AutoInfra at SUSTAIN-X 2026: pitch, technical walkthrough and demo script

Prepared for the SUSTAIN-X 2026 SDG Innovation Hackathon (RVCE, 17–18 December 2026).
Every project number below comes from a file in this repository; the file is named next to it so you
can show it if a judge asks. The two outside statistics (downtime cost, motor-failure share) have
their sources listed at the end of section 1.

How the marks work (from the college's PDFs):

| Round | When | Marks | What to focus on |
|---|---|---:|---|
| Evaluation 1 | 17 Dec, 2:00–4:00 PM | 20 | Problem, SDG target, stakeholders, root cause, proposed solution, expected impact. Part 1 and 2 of this document. |
| Evaluation 2 | 18 Dec, 9:30 AM–12:15 PM | 40 | Architecture, technical approach, tools, prototype, testing, challenges. Parts 3 to 6 and a short demo. |
| Evaluation 3 | 18 Dec, 1:30–4:00 PM | 60 | Final solution, live demo, validation results, feasibility, impact, paper/patent, future scope. Everything, led by the demo (part 9). |

The rubric (120 marks): SDG alignment 10, Innovation and impact 20, Technical excellence and
prototype 30, Feasibility and scalability 20, Presentation and teamwork 20, Paper or patent 20.
The rubric rewards "evidence", "testing", "limitations" and "measurable impact" in almost every row,
so this pitch leads with measured numbers and states limitations openly. That is a strength, not a
weakness: judges score "validation and testing address key risks" at 25–30 out of 30.

---

## Part 1. The problem and the SDG (Evaluation 1, rubric row 1: 10 marks)

### One-line problem

Rotating machines in factories, power plants and water pumping stations fail without warning when a
bearing wears out, and the people who maintain them cannot read raw vibration data or trust a
black-box alarm.

### Why it matters (evidence)

* **Bearings are the most common cause of motor failure.** The EPRI utility survey (about 4,800
  motors of 100 hp and above, 1982) put bearings at about 41% of failures; the IEEE-IAS industrial
  survey (1985) put them at about 44%. Quote these as "about four in ten"; the exact share differs
  between surveys.
* **Unplanned downtime is expensive.** Siemens' *True Cost of Downtime 2024* estimates that the
  world's 500 largest companies lose about 11% of their revenue, almost 1.4 trillion US dollars a
  year, to unplanned downtime.
* **A late bearing failure does more damage than the bearing.** It can damage the shaft and housing,
  stop a production line, and injure people nearby.

### Root causes (why failures are still missed)

1. **No labelled failure data.** A new machine has no history of failures to train a classifier on.
2. **Too much raw data.** One accelerometer at 20 kHz produces 20,480 readings per snapshot; nobody
   can read that by hand.
3. **Alarms without context.** A model score of "0.83" tells a technician nothing about what is
   wrong, how urgent it is, or what to do.
4. **Generic AI assistants invent things.** A chatbot can make up an ISO limit or a repair procedure,
   which is dangerous in a safety setting.
5. **Bad sensor data looks like a fault.** A saturated or dead sensor can trigger, or hide, an alarm.

### SDG alignment

**Primary: SDG 9 Industry, Innovation and Infrastructure.**

* **Target 9.4:** "By 2030, upgrade infrastructure and retrofit industries to make them sustainable,
  with increased resource-use efficiency and greater adoption of clean and environmentally sound
  technologies and industrial processes." AutoInfra is a software retrofit: it adds condition
  monitoring to existing machines with sensors they may already have, so machines last longer and
  fewer parts are scrapped early.
* **Target 9.1:** reliable, resilient infrastructure. Pumps, fans and turbines in water, power and
  transport depend on bearings.
* **Target 9.5:** upgrade the technological capabilities of industrial sectors. The whole stack is
  open source and runs on one laptop, so small and medium plants can adopt it.

**Secondary links (mention briefly, do not over-claim):** SDG 7 (a degrading bearing wastes energy as
friction and vibration; repairing on time avoids that waste), SDG 12 (replace parts when needed, not
on a fixed calendar and not after they destroy the shaft), and worker safety in SDG 8.8 (an ISO Zone D
alarm triggers a stop-and-lockout step).

### Stakeholders (who is affected and who uses it)

| Stakeholder | Their problem | What AutoInfra gives them |
|---|---|---|
| Maintenance technician | Can't read vibration data; gets vague alarms | A prioritised alert with a plain-language cause, steps from the manual, and a sign-off form |
| Plant / reliability engineer | Must decide what to repair first | A 0–100 risk score with the reason for every point, trends and history |
| Safety / compliance officer | Must prove the plant follows ISO 10816-3 | An indicative ISO zone and a compliance checklist that cites the clause |
| Plant manager | Downtime and spare-part cost | Earlier warning, fewer surprise stoppages, an audit trail |
| SMEs and utilities (water, power) | Can't afford commercial condition-monitoring suites | Open-source software that runs on a laptop |

> Before Evaluation 1, if you can, talk to one maintenance engineer (a faculty member, a family
> contact in a plant, or a mentor at the event) and write down one sentence they say about alarms or
> downtime. The rubric gives 7–8 marks for "stakeholder feedback validates relevance". Do not invent
> this quote.

### Proposed solution, in one paragraph

AutoInfra watches vibration from each bearing, learns what "healthy" looks like without needing any
failure labels, and raises an alarm when the signal stops looking healthy. It then explains the alarm:
the likely fault and how confident it is, the matching pages of the maintenance manual, an indicative
ISO 10816-3 severity zone, a 0–100 risk score with the reason for each point, the bearing's history,
and a full incident report with root cause analysis. Every statement in the report cites where it came
from, and nothing happens until a technician signs off.

---

## Part 2. Innovation and impact (rubric row 2: 20 marks)

### What is new (say these as the five novelties)

1. **Unsupervised, so it works on day one.** The autoencoder is trained only on the first 30% of the
   run, when the machine is healthy. No failure labels are needed.
2. **Grounded reports with an automatic hallucination check.** Every maintenance step must cite a
   retrieved manual passage, and a checker scans each report for numbers with units (mm/s, Hz, hours…)
   that do not appear in the retrieved text or in the system's own measurements. Result: 54 of 55
   report items cite a real passage (the other one says "Insufficient evidence" instead of
   inventing a step), and 0 of 58 numbers with units were ungrounded
   (`outputs/evaluation_phase6/agents/`).
3. **The AI may explain the risk, but never set it.** Risk is a deterministic formula with six
   documented factors and weights, so every score can be audited and reproduced. An LLM can write a
   narrative, but the number comes from the formula.
4. **Fleet context: "likely following" rule.** When a healthy bearing starts alarming within 12 hours
   of a neighbouring bearing's alarm, AutoInfra marks it as probably picking up the neighbour's
   vibration through the shaft, caps its alert and lowers its diagnosis confidence. This removed the
   false P1 alert on BRG-02 and cut the healthy bearings' median diagnosis confidence from
   0.41–0.63 to 0.24–0.38, without changing anything for the failing bearing
   (`outputs/evaluation_phase6/fleet_context/`).
5. **Signal-integrity awareness.** It detects DAQ clipping (sensor stuck at ±5 V) and signal loss
   (RMS below 0.01 g) and treats them differently from a fault, so a dead sensor is never reported as
   a healthy or failing bearing.

Also new compared with typical student projects: indicative ISO 10816-3 zone from acceleration with
the physics shown (v = a / 2πf), priority notifications P1–P4 with response deadlines, a time-to-Zone-C
forecast that was back-tested against the real failure, and technician sign-off stored in the database.

### How it improves on existing approaches

| Approach | Problem with it | AutoInfra |
|---|---|---|
| Fixed-interval maintenance | Replaces good parts; misses early failures | Repairs when the data says so |
| Simple RMS threshold alarm | Late, and no explanation | Model alarm plus diagnosis, risk and report |
| Isolation Forest (our own baseline) | Flagged about 36% of the healthy bearings' timelines (363 of 984 on BRG-02, 353 on BRG-04) | Shared autoencoder flagged 83 and 89 (`docs/phase3_autoencoder.md` §7) |
| Separate model per bearing (our own baseline) | 32.4% false-positive rate on healthy bearings | Shared model: 10.9% (`docs/EVALUATION.md` §1) |
| ChatGPT-style assistant | Can invent ISO limits and procedures | Every claim cites a passage; numbers are checked |
| Commercial condition-monitoring suites | Expensive, closed, need vendor hardware | Open source, runs on a laptop, reads standard CSV/raw files |

### Measurable impact (what we measured on the NASA data)

* **Warning time:** the first sustained alarm on BRG-01 (3 flagged snapshots in a row, threshold
  0.5897) came on 16 Feb at 21:42, **56.7 hours before the end of the run** and 55.3 hours before the
  sensor first clipped (`outputs/evaluation_phase6/ml/detection_lead_time.csv`). Say "before the end
  of the run", not "before failure": the dataset does not record the exact moment of failure.
* **Detection:** 100% of BRG-01's last 300 usable snapshots were caught (recall 1.0 for K = 50 to 300).
* **False alarms:** escalating only at risk HIGH or CRITICAL cut alarms on healthy bearings to 3.1%,
  against 7.0% for a simple "error at least 3× the threshold" rule and 10.9% for the raw model alarm
  (`docs/EVALUATION.md` §5). The trade-off: it caught 71% of the last 100 BRG-01 snapshots instead of
  100%, because risk waits for persistence.

**Impact indicators for a real deployment** (propose these as success measures): hours of warning
before a repair is needed, false alarms per machine per month, unplanned stoppages per year, and
share of alerts closed with a technician sign-off.

---

## Part 3. The dataset (Evaluation 2)

**NASA IMS Bearing Dataset, test 2** (Center for Intelligent Maintenance Systems, University of
Cincinnati; published in the NASA Prognostics Data Repository). Acknowledge it by name on a slide; the
hackathon rules ask teams to credit external datasets.

* **Rig:** four Rexnord ZA-2115 double-row bearings on one shaft, driven at **2,000 RPM** by an AC motor,
  with a radial load of 6,000 lb on the shaft.
* **Sensors:** one accelerometer per bearing in this test (4 channels), sampled at **20 kHz**.
* **Snapshots:** every 10 minutes, one file of **20,480 samples per channel** (about 1 second).
* **Run:** 12 Feb 2004 10:32 to 19 Feb 2004 06:22, **984 snapshots per bearing**, 3,936 in total.
* **Outcome:** the test ended with an **outer-race failure on bearing 1 (BRG-01)**. Bearings 2–4 did
  not fail; we use them as healthy controls.
* **Quirks we found and handled:** BRG-01's sensor clipped at ±5 V twice (19 Feb 05:02 and 05:42), and
  the last 2 snapshots read near zero on every channel (signal loss).

**Why this dataset:** it is a real run-to-failure test, it is the standard benchmark in bearing
prognostics papers, and it has no fault labels, which is exactly the situation in a real plant.

---

## Part 4. How we built it, from scratch to final (Evaluation 2, rubric row 3: 30 marks)

Explain it as six phases. Each team member can own one or two.

### Phase 1: Big-data feature extraction (PySpark + HDFS)

* The 984 raw files per channel are loaded into **Hadoop HDFS**; a **PySpark** job
  (`spark/feature_engineering.py`) reads every snapshot and computes, per channel: mean, standard
  deviation, RMS, min, max, peak-to-peak and kurtosis. Output is written as Parquet.
* Result: **3,936 feature rows** (984 snapshots × 4 bearings) from about 80 million raw samples.
* **Why Spark:** the job is embarrassingly parallel (one file per task), and it scales to a plant with
  hundreds of sensors without changing code. Benchmark (synthetic files with the same size and format,
  Spark local mode, 4 cores): 984 files (524 MB) in 8.9 s; time grows roughly linearly; 2.8× faster than
  single-process Python on the same function (`docs/EVALUATION.md` §2). Be honest that these timings
  used synthetic data, not a cluster.

### Phase 2: Exploratory data analysis and feature selection

* **std_dev was dropped** because it correlates with RMS at r = 0.999996 (the signal oscillates around
  zero, so they are almost the same number). Keeping both would double-count one quantity.
* **Final three features**, each with a physical meaning:
  * **RMS (g):** overall vibration energy; rises with wear.
  * **Kurtosis:** "peakiness"; rises when a crack or spall causes sharp impacts. An early-damage indicator.
  * **Peak-to-peak (g):** the largest swing; catches severe impacts.
* Two classical baselines were built for comparison: **Isolation Forest** and a **robust z-score**.

### Phase 3: Training the autoencoder (PyTorch)

**The idea.** An autoencoder squeezes the input through a narrow middle layer and tries to rebuild it.
Trained only on healthy data, it learns to rebuild healthy patterns well. A damaged bearing produces
patterns it has never seen, so it rebuilds them badly. The **reconstruction error** is the anomaly score.

**Chronological split, per bearing (no shuffling across time):**

| Split | Dates | Snapshots per bearing | Share | Used for |
|---|---|---:|---:|---|
| Train | 12 Feb 10:32 – 14 Feb 11:32 | 295 | 30% | Learning "healthy" |
| Validation | 14 Feb 11:42 – 15 Feb 20:22 | 197 | 20% | Early stopping and setting the alarm threshold |
| Test | 15 Feb 20:32 – 19 Feb 06:22 | 492 | 50% | Unseen data, where the degradation happens |

Source: `data/processed/dataset_split_metadata.json`.

**Why chronological?** If you shuffle time-series data, the model sees the future (the failure) while
training. That is called leakage and it makes results look better than they are. Shuffling was allowed
only inside the training window, for mini-batches.

**Why 30% for training?** We tested 20%, 25%, 30% and 35% on BRG-01. Validation loss stayed around
0.06–0.07 up to 30%, then jumped to 0.219 at 35% (more than 3×). That jump shows early degradation
starts soon after the 30% mark, so including more would teach the model that damage is "normal"
(`docs/phase3_autoencoder.md` §5.2).

**Scaling without leakage:** RobustScaler (median and interquartile range) fitted **only on the
training split**, then frozen and applied to validation and test. Robust scaling because vibration data
has heavy tails and spikes that would distort a mean/standard-deviation scaler.

**Architecture (77 trainable parameters):** 3 → 6 → **2** → 6 → 3, LeakyReLU (slope 0.1).
* Deliberately tiny: there are only 295 training snapshots per bearing (1,180 pooled), and a bigger
  network would memorise them.
* LeakyReLU instead of ReLU because robust-scaled inputs are often negative and plain ReLU would stop
  learning on them ("dead neurons").

**Training settings:** Adam, learning rate 0.001, weight decay 1e-5, batch size 16, up to 150 epochs,
early stopping with patience 15 (best checkpoint restored), random seed 42 everywhere.

**Two designs compared:**

| Model | Training snapshots | Validation loss (MSE) |
|---|---:|---:|
| One model per bearing (4 models) | 295 each | 0.075, 0.090, 0.330, 0.086 |
| **Shared model (deployed)** | 1,180 pooled | **0.069** |

The per-bearing model for BRG-03 stopped at epoch 13 because its validation loss was erratic; the
shared model learned what is common to all four bearings and ignored channel-specific noise. That is
why it has far fewer false alarms on healthy bearings.

**Alarm threshold:** the **99th percentile of the validation errors = 0.5897**. Chosen over mean + 3σ
because the errors are skewed and never negative, so Gaussian rules don't fit; Q99 fixes the false
alarm rate on validation data at 1% without assuming a distribution. Three other rules were compared
(median + 3·MAD, Tukey IQR, 3σ).

**Reproducibility:** `python -m ml.reproduce_checkpoint` retrains the shared model from seed 42 and
refuses it unless all 538 alarm flags match the stored ones; they do (538/538), and SHA-256 hashes of
the model, scalers and predictions are recorded in `outputs/models/checkpoint_verification.json`.

**Result on the whole run (shared model):** alarms on BRG-01 356, BRG-02 83, BRG-03 10, BRG-04 89 out
of 984 each. Isolation Forest gave 470, 363, 156 and 353. All methods agree BRG-01 failed; the
autoencoder raises far fewer alarms on healthy bearings.

### Phase 4: Database (PostgreSQL 16)

* Normalised schema, managed with SQLAlchemy and Alembic migrations: factories → machines → components
  (bearings) → sensors; `anomaly_events` (3,936 scored snapshots with error, threshold, status, clipping
  flag); `maintenance_records` (technician sign-offs); `technical_documents` and `document_chunks`
  (the manuals); `notifications`; `ingest_batches` (uploads). 12 tables including the migration table.
* Foreign keys, indexes on (machine, time) and on status, a uniqueness rule so re-loading data never
  duplicates rows.

### Phase 5: Evidence and reasoning layer

**RAG (retrieval-augmented generation).** Three reference manuals (ISO 10816-3 vibration severity, an
NSK-style maintenance guide, a Rexnord ZA-2115-style bearing manual) are split into 23 passages,
embedded with **all-MiniLM-L6-v2** (384 numbers per passage), indexed with **FAISS** and also stored in
PostgreSQL. Agents search them and cite document and page. **Important to say:** these three manuals
were written for this project as reference documents; they are not vendor originals.

**Diagnosis.** Rules based on the NSK troubleshooting matrix compare each reading with the bearing's own
healthy baseline. It outputs a fault hypothesis (statistical drift → incipient raceway defect → advanced
spalling…), a confidence and the evidence. Confidence = 0.3 × model + 0.3 × physical + 0.2 ×
persistence + 0.2 × literature, capped at 0.90 until someone inspects the bearing. On BRG-01 it moved
from drift (0.22) to incipient raceway defect (0.74) to advanced spalling (0.90).

**Indicative ISO 10816-3 zone.** ISO 10816-3 grades vibration by **velocity** (mm/s), but the dataset
has **acceleration** (g). We convert with v = a / (2πf), using f = 236.4 Hz, the outer-race defect
frequency (BPFO) of the ZA-2115 at 2,000 RPM, and also show a conservative bound using the shaft
frequency (33.3 Hz). Zones for machine group 2 (rigid support): A < 1.4, B 1.4–2.8, C 2.8–4.5,
D > 4.5 mm/s. **Always call it "indicative, estimated from acceleration"**: it is not a certified
velocity measurement.

**Risk engine (0–100).** Six factors with fixed weights:

| Factor | Weight | Meaning |
|---|---:|---|
| Error ratio | 0.30 | How far the error is above the threshold |
| Persistence | 0.25 | Share of the last 12 snapshots (2 hours) flagged |
| Trend | 0.15 | Is the error accelerating? |
| ISO zone | 0.15 | Physical severity |
| History | 0.10 | Previous fault episodes on this bearing |
| Clipping | 0.05 | Sensor saturated, so the real vibration is worse |

Levels: LOW < 25, MEDIUM 25–50, HIGH 50–75, CRITICAL ≥ 75. Clipping or Zone D forces at least HIGH.
The page shows the points from each factor, so anyone can check the score.

**Asset history.** A fault episode is at least 3 flagged snapshots in a row (one normal snapshot
allowed in between). Derived from stored data, never invented.

**Multi-agent workflow (LangGraph).** Diagnosis → history → maintenance (RAG) → compliance (RAG + ISO)
→ risk → report. Optional LLM narrative through OpenAI/Gemini if a key is set; by default the report
text is a deterministic template filled with computed values and retrieved passages, so it runs offline
and never invents a number.

**Priority notifications.**

| Priority | Raised when | Respond within |
|---|---|---|
| P1 Critical | Risk CRITICAL, indicative Zone D, or clipping on a flagged reading | 1 hour |
| P2 High | Risk HIGH with 3 of the last 12 flagged, Zone C, signal lost, or a "likely follower" that would otherwise be P1 | 8 hours |
| P3 Medium | 3 flagged readings in a row (an episode starts) | 72 hours |
| P4 Info | One reading above the threshold | No deadline |

Acknowledge / snooze / resolve, and optional webhook delivery for P1 and P2.

**Time-to-Zone-C forecast.** A robust trend line (Theil–Sen) over the last 24 hours of estimated
velocity predicts when the bearing will reach Zone C. **We tested it against what really happened and
report the result honestly:** the central estimate was always too optimistic (median error 46.8 h), so
the app leads with the "could be as soon as" figure (median error 11.9 h) and shows the test next to it.

**New data.** The Upload page accepts raw IMS snapshot files or a feature CSV, scores them with the
same frozen model and scaler, stores the events, and runs the notification rules. A replay mode streams
the recorded run as if it were live.

### Phase 6: Application (FastAPI + Next.js)

* **FastAPI** service wraps the Python logic (fleet, series, risk, ISO, evidence search, diagnose,
  reports, notifications, upload, sign-off) with typed request/response models.
* **Next.js + TypeScript + Tailwind** web app: a public landing page plus Fleet overview, Asset
  register, Telemetry trends, Anomaly inspector, Risk assessment, Manual search, ISO 10816-3 check,
  Incident report, Notifications and Upload. Dark control-room theme, keyboard accessible, works on
  tablets.
* Database down? The app shows a clear "database unavailable" panel with the fix, and a demo-data mode
  that is labelled on every screen so demo numbers are never mistaken for real ones.
* One command starts everything: `python scripts/run_app.py`.

### Tools and technologies (one slide)

Python 3.12+, Hadoop HDFS, PySpark, pandas, scikit-learn (baselines, scalers), PyTorch (autoencoder),
PostgreSQL 16, SQLAlchemy, Alembic, sentence-transformers (all-MiniLM-L6-v2), FAISS, LangGraph,
FastAPI, Next.js 15, TypeScript, Tailwind CSS, pytest, Playwright, LaTeX (paper).

---

## Part 5. Testing and validation (rubric row 3: "testing, iteration evident")

* **136 automated tests pass, 0 fail** (`pytest -q`), including browser tests that open every page,
  generate a report and save a sign-off. Clipping, signal-loss and database-down cases are covered.
* **Model validation:** proxy-label evaluation (below), lead time, baseline comparison, threshold
  sensitivity, baseline-window sensitivity, checkpoint reproduction (538/538).
* **Proxy labels, because the dataset has none:** last K snapshots of BRG-01 = faulty; all test
  snapshots of BRG-02/03/04 = healthy. Shared model: recall 1.0 at every K, false-positive rate on
  healthy bearings 10.9% (bearing-wise models: 32.4%). Precision changes with K only because the
  number of positives changes, so recall and false-positive rate are the honest figures.
* **RAG evaluation:** 20 labelled questions with the expected manual and page. MRR 0.875, hit@3 = 1.0,
  median search time 0.28 ms. **Caveat:** measured with the offline fallback embedder in our test
  environment. If you re-run `python -m evaluation.eval_rag` on your laptop (which has MiniLM) before
  the event, quote those numbers instead.
* **Real LLM test (Gemini, `docs/EVALUATION.md` § 5b):** asked 20 questions about the manuals,
  the LLM alone cited nothing and gave 19 numbers not in the manual (Zone C as 1.8 to 4.5 mm/s
  instead of 2.8 to 4.5; the ZA-2115 load rating as 34,100 lbs instead of 64,500 lbf). With our
  retrieval it cited the right page in 19 of 20 answers with 0 such numbers. On 14 incidents, the
  LLM alone escalated 4 of 9 healthy-bearing events, and both LLM variants called a dead sensor
  "healthy"; AutoInfra flagged it as signal loss.
* **Agent evaluation:** 14 events; 54/55 items cite a real passage, 1 says "Insufficient evidence"; 0 of 58 numbers with units
  ungrounded; a planted fake limit ("11.7 mm/s"), fake "37 hours" and fake passage id were all caught by
  the checker's test. Median report time about 0.1 s warm.
* **Layer comparison:** template without RAG vs RAG vs full AutoInfra on the same 14 events: only the
  full system produces a diagnosis with confidence, risk, history, RCA and a source list in every report.

**Iterations to mention (shows "testing and iteration evident"):**
1. Replaced per-bearing models with one shared model after it cut false alarms on healthy bearings.
2. Replaced an early ISO calculation that scaled model error into "mm/s" (physically wrong) with the
   acceleration-to-velocity conversion.
3. Found that healthy bearings got confident fault diagnoses late in the run; added the fleet-context
   rule and measured the improvement.
4. Back-tested the forecast, found it optimistic, and changed what the app shows first.
5. Moved from a Streamlit prototype to a FastAPI + Next.js application.

---

## Part 6. Limitations (say them before the judges ask)

| Limitation | Why it matters | Next step |
|---|---|---|
| One run-to-failure, proxy labels | All metrics come from one failed bearing | Add IMS tests 1 and 3, CWRU, FEMTO/PRONOSTIA |
| "False alarms" may be real | Late alarms on healthy bearings may be transmitted vibration | Labelled data or maintenance logs |
| ISO zone is estimated | Not a certified velocity measurement | Velocity sensor or spectral integration |
| Only 3 time-domain features | Can't tell outer-race from inner-race or ball faults | Envelope spectrum at BPFO 236.4 Hz, BPFI, BSF |
| Forecast is optimistic | Central estimate too late | Model accelerating growth; more failures |
| Small, project-written manuals | Retrieval is easy; won't carry over directly | Real OEM manuals |
| One LLM tested (Gemini), small set | 20 questions, 14 incidents; answers vary between runs | More models, more events |
| Spark timed on synthetic data, local mode | Not cluster numbers | Run on a cluster with the raw files |
| No login | Anyone on the network can sign off | Authentication and roles before deployment |

---

## Part 7. Feasibility, scalability, sustainability (rubric row 4: 20 marks)

**How it would be deployed in a real plant (pilot path):**
1. **Pick one critical machine** (e.g. a pump or fan in a campus water/HVAC plant or a partner factory).
2. **Fit sensors:** one industrial accelerometer per bearing housing plus a data-acquisition unit, or
   use the plant's existing vibration sensors and export their data as CSV.
3. **Learn healthy:** record the first days of normal operation; fit the scaler and threshold for that
   machine (the same 30%-baseline method).
4. **Run alongside existing maintenance for 1–3 months**, compare alarms with what technicians find, and
   tune the thresholds and rules.
5. **Expand** to more machines; each new machine needs only its own healthy-baseline period.

**Resources and cost:**
* **Software: no licence cost.** Everything is open source; it runs on an ordinary laptop (our tests ran
  on a 4-core machine). The LLM narrative is optional.
* **Hardware:** sensors and a DAQ per machine, or existing sensors. Get two or three quotes before the
  event if you want to show a cost per machine; do not guess a price on stage.
* **People:** one engineer to set up and maintain; technicians use the web app.

**Scalability:**
* Feature extraction is Spark: more sensors means more workers, same code.
* The model is tiny (77 parameters): scoring is effectively instant and could run on an edge device.
* PostgreSQL indexes by machine and time; the API is stateless, so it can run several copies.

**Sustainability (long-term):** open source, documented (README, evaluation, limitations, paper),
136 tests, reproducible model (seed + SHA-256), database migrations for schema changes, and no
dependency on a paid AI service.

**Possible partners:** the college's mechanical/industrial engineering labs, local MSMEs, water
utilities and pumping stations, and condition-monitoring sensor vendors.

---

## Part 8. Paper and patent (rubric row 6: 20 marks)

* **Done:** a 6-page IEEE conference paper with LaTeX source, figures and compiled PDF in `docs/paper/`.
  It reports only measured numbers and states every limitation. Replace the placeholder authors before
  showing it.
* **Rubric levels:** IEEE/ACM conference = 5–8 marks; Q2 journal 13–16; Q1 journal or patent 17–20.
  Present a concrete path upward:
  1. **Now:** submit the conference version.
  2. **Journal version (Q1/Q2 target):** add more run-to-failure datasets (IMS tests 1 and 3, CWRU,
     FEMTO), envelope-spectrum features, a statistical comparison with published methods, and the
     LLM vs no-LLM study. Candidate journals to check (verify current quartile and scope yourselves):
     *IEEE Access*, *Sensors* (MDPI), *Mechanical Systems and Signal Processing*, *Reliability
     Engineering & System Safety*, *Journal of Manufacturing Systems*.
* **Possible IP (be careful how you word it):** the combination of (a) a deterministic, auditable risk
  score that an LLM may explain but not change, (b) an automatic check that every number with a unit in
  a generated maintenance report exists in retrieved sources or measurements, and (c) the cross-bearing
  "likely follower" suppression rule. Say "potential for a patent search", not "patentable": a prior-art
  search has not been done.

---

## Part 9. Website walkthrough (the demo)

**Before you start:** PostgreSQL running, then `.venv\Scripts\python.exe scripts\run_app.py --prod`
(production mode, so pages open instantly; start it 5 minutes early). Open http://localhost:3000 and
click through every page once so nothing is slow during the demo. Keep the browser zoomed so the back of
the room can read it. One person drives the mouse, one person talks; swap for each section.

Suggested demo: 8 to 10 minutes. Say the **bold** line, then point at what is in brackets.

### 1. Landing page (`/`), 1 minute

**"This is AutoInfra. It flagged the failing bearing 56.7 hours before the run ended."**
[Point at the headline; it is read live from the evaluation file, not typed in.]
* [Scroll to the BRG-01 chart] "This is the model's error for bearing 1 over the whole week. The dashed
  line is the alarm threshold. Everything above it is an alarm; you can see it start on the 16th and
  explode on the 19th. The marks show where the sensor clipped and where the signal was lost."
* [Bearing table] "Live status of all four bearings from the database, with the indicative ISO zone."
* [How it works tabs, use the keyboard] "Five stages: sensors, anomaly model, risk, manual search,
  report. Each tab shows the real output of that stage for bearing 1."
* Click **Open dashboard**.

### 2. Fleet overview, 1 minute

**"This is what a maintenance lead sees first: which machine needs attention."**
* Status of each bearing (ok / advisory / high / critical), latest alarms, the trend lines.
* "BRG-01 is the one in trouble; the other three stay lower. Late in the run the healthy bearings also
  rise a little: they share the shaft, so they pick up BRG-01's vibration. We handle that on the Risk
  and Notifications pages."

### 3. Asset register, 20 seconds

"The plant hierarchy from the database: test rig, four bearings, their sensors and channels, and how the
data was acquired (20 kHz, 10-minute snapshots)."

### 4. Telemetry trends, 1 minute

**"Here is the raw evidence."**
* Pick BRG-01. Top chart: reconstruction error with the threshold. Bottom: the three features (RMS,
  kurtosis, peak-to-peak).
* "Kurtosis rises first, because a crack produces sharp impacts; RMS rises later as damage spreads.
  That is what bearing textbooks say should happen, and the model saw it without being told."
* Switch to BRG-03 to show a healthy bearing staying low.

### 5. Anomaly inspector, 1 minute

**"Click any snapshot to see why the model flagged it."**
* Pick a late BRG-01 snapshot: the error per feature ("what the model missed") and the physical reading.
* Show the clipping snapshot (19 Feb 05:02): "The sensor hit ±5 V. We flag this, because the real
  vibration is higher than recorded."
* Show the last snapshot: signal lost, so it is not treated as healthy.

### 6. Risk assessment, 1.5 minutes

**"The risk score is a formula, not an AI guess. Here is every point."**
* The gauge (0–100) and level; the bar chart of points per factor (error ratio, persistence, trend, ISO,
  history, clipping).
* "Risk over the run": it climbs as the alarms persist.
* Switch to BRG-02 late in the run: "This healthy bearing is marked as likely following BRG-01, so its
  alert is capped and its diagnosis confidence lowered, with the reason shown."
* "Time to estimated Zone C": "We tested this forecast against what actually happened. The central
  estimate was too optimistic, so we lead with 'could be as soon as' and show the test results right
  here." (Judges like honesty.)

### 7. Manual search (RAG), 1 minute

**"Technicians can ask the manuals directly."**
* Type: `what to do in ISO zone D` or `lubrication interval for spherical roller bearings`.
* Results show the passage, the document and page, and the match score. "The agents use exactly this
  search, which is why every step in the report has a page number."

### 8. ISO 10816-3 check, 1 minute

**"ISO grades vibration by velocity; our sensors measure acceleration."**
* Show the estimate for BRG-01: v = a / (2πf), the frequency used, the zone, and the conservative bound.
* "We label this *indicative, estimated from acceleration*. It is not a certified measurement."
* Optional: type a velocity in manually (e.g. 5 mm/s) to show Zone D and the "stop the machine" step.

### 9. Incident report, 2 minutes (the climax)

**"Now the full pipeline on one alarm."**
* Pick BRG-01, a late snapshot, click **Generate report**. It runs diagnosis → history → manuals →
  compliance → risk → report in about a tenth of a second.
* Walk down it: **Summary** → **Diagnosis** (fault hypothesis + confidence + evidence) → **Risk** →
  **Root cause analysis** → **Maintenance actions** (each with a manual citation) → **Compliance
  checklist** → **What this report could not see** (missing evidence, e.g. no temperature sensor) →
  **Sources**.
* "Every sentence with a number points to a measurement or a manual page. We automatically check for
  invented numbers: 0 out of 58 in our evaluation."
* Fill in the **technician sign-off** (name, finding, action) and save. "Nothing is closed until a
  human signs off; it is stored in the database as a maintenance record."

### 10. Notifications, 30 seconds

"Alerts are prioritised P1 to P4 with response deadlines, and each one says why it fired. Acknowledge, snooze, resolve. P1 and P2 can
be pushed to a webhook, e.g. a team chat."

### 11. Upload data, 30 seconds

"A plant uploads new readings here, raw sensor files or a CSV. They are scored by the same frozen model,
stored, and the notification rules run immediately. Replay mode streams the recorded run as if live."

**Close:** "Unsupervised, explainable, grounded, open source, and honest about what it cannot do yet.
That is AutoInfra."

### If something breaks during the demo

* Page says "database unavailable": PostgreSQL stopped. Start it (`services.msc`, postgresql-x64-16)
  and refresh. Meanwhile, use the screenshots in `docs/screenshots/web/`.
* Keep the terminal demo as a backup: `.venv\Scripts\python.exe scripts\run_demo.py` prints the whole
  chain (anomaly → diagnosis → evidence → safety requirement → risk → RCA) and saves the report to
  `outputs\demo\`.

---

## Part 10. Questions the panel is likely to ask

**"How do you know it's correct if there are no labels?"** We use a stated proxy: the last K snapshots of
the failed bearing are faulty and the other bearings are healthy. We report recall and false-positive
rate for several K. We also compare with Isolation Forest and z-score; all methods agree BRG-01 failed.

**"Why an autoencoder and not a classifier / LSTM?"** A classifier needs failure labels, which a new
machine doesn't have. An LSTM would need far more data than 295 healthy snapshots per bearing. The
77-parameter autoencoder is enough for 3 features and won't overfit.

**"Why only three features?"** std_dev duplicates RMS (r ≈ 1.0). RMS, kurtosis and peak-to-peak each
capture a different physical effect. The limitation is that they can't identify which part of the
bearing failed; envelope spectrum features are the next step.

**"Why did healthy bearings raise alarms?"** They share a shaft with the failing bearing, so they pick up
its vibration. Our fleet-context rule detects this and reduces their priority and confidence.

**"Is 56.7 hours before failure?"** It is before the end of the recorded run. The dataset does not mark
the exact failure moment. It is also 55.3 hours before the sensor first clipped.

**"Where does the AI come in? Isn't it just rules?"** Machine learning detects the anomaly (the
autoencoder); semantic search (MiniLM + FAISS) retrieves evidence; a multi-agent workflow (LangGraph)
assembles the report. Risk and the report numbers are deterministic on purpose: in a safety setting you
need auditability. An LLM can add a narrative but cannot change a number.

**"Is the RAG real?"** Yes: 23 passages embedded and indexed with FAISS, stored in PostgreSQL, evaluated
on 20 labelled questions. The manuals are project-written reference documents, which we state openly.

**"Is the report pre-written?"** No. It is generated for the snapshot you pick, from that snapshot's
values and the passages retrieved for it. The sentence structure is a template so it never invents
numbers.

**"What does it cost to deploy?"** The software is free and runs on a laptop; the cost is sensors and a
DAQ per machine, or none if the plant already logs vibration.

**"How would it work on a different machine?"** Record its first healthy days, fit its scaler and
threshold, and it works. The model architecture stays the same.

**"How is this different from commercial products?"** Open source, no vendor hardware lock-in, every
claim cited and checked, risk score fully auditable.

**"What did each of you do?"** Agree this before the event; every member must be able to explain their
part (the hackathon instructions require it).

---

## Part 11. Suggested split for a 4-person team (adjust to who actually built what)

| Member | Owns in the pitch | Owns in the demo |
|---|---|---|
| 1 | Problem, SDG, stakeholders, impact | Landing page, Fleet overview |
| 2 | Dataset, Spark, EDA, autoencoder training and results | Trends, Anomaly inspector |
| 3 | Database, RAG, agents, ISO, risk | Risk, Manual search, ISO check, Incident report |
| 4 | Testing, limitations, feasibility, paper and future scope | Notifications, Upload, Q&A lead |

---

## Part 12. Night-before checklist

1. `git pull`, then `.\scripts\setup_local.ps1 -SkipPip` (safe to re-run).
2. Optional but recommended: `.venv\Scripts\python.exe -m evaluation.eval_rag` on your laptop to get the
   MiniLM retrieval numbers; use them in the slides instead of the fallback ones.
3. `.venv\Scripts\python.exe -m pytest -q` and photograph the result for a slide.
4. Replace the placeholder authors in `docs/paper/autoinfra_ieee.tex`.
5. Practise the demo twice with `run_app.py --prod`; time it.
6. Put the key figures from `outputs/evaluation_phase6/` (lead time, metrics vs K, RAG metrics, report
   elements, forecast backtest) into the slides.
7. Bring a charger, and keep screenshots offline in case the laptop or network fails.

---

### Outside sources

* Siemens, *The True Cost of Downtime 2024*: https://assets.new.siemens.com/siemens/assets/api/uuid:1b43afb5-2d07-47f7-9eb7-893fe7d0bc59/TCOD-2024_original.pdf
* Motor-failure surveys (EPRI 1982, IEEE-IAS 1985), summarised at: https://reliamag.com/topics/guides/electric-motor-failure-statistics
* SDG 9 targets (UN): https://sdgs.un.org/goals/goal9
* NASA IMS bearing dataset: NASA Prognostics Center of Excellence Data Set Repository (IMS, University of Cincinnati).
