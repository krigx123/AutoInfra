# Frontend plan: Streamlit to Next.js

Status: built. All nine routes (landing page plus eight app pages) are live; Streamlit has been removed. Changes after review: the headline is cited to the evaluation (bearing, threshold, held-alarm rule, source file); demo data is labelled on every screen; no generated images. The design system is in [`../DESIGN.md`](../DESIGN.md).

## 1. Audit of the Streamlit dashboard

Everything below must exist in the new frontend. "Shell" items apply to every page.

| Page (file) | Views and metrics | Interactions |
|---|---|---|
| Shell (`dashboard/app.py`, `utils/data_provider.py`) | Nav groups Monitor / Diagnose / Act; DB-down error with the fix command; opt-in demo data when the DB is down | Page navigation; "use demo data" opt-in |
| Fleet overview (`1_system_overview.py`) | One tile per bearing: risk score and level, ISO zone, snapshots above threshold, current fault episode, signal-loss tail. KPIs: bearings at high or critical, snapshots above threshold (of 3,936), DAQ clipping events, fault episodes. Signal-loss callout for the last snapshots. Latest alarms table. Empty state with the ingest command | None besides navigation |
| Asset register (`2_machine_monitoring.py`) | Facility, location, duty (2000 RPM, 6,000 lbf), bearings (4 × Rexnord ZA-2115), commissioned date. Acquisition: transducer, 20,000 Hz sampling, 20,480 samples per snapshot, 10-minute interval, voltage range and clip level. Channel map table: bearing, name, model, sensor, DAQ channel, alarm summary. Empty state | None |
| Telemetry trends (`3_predictive_maintenance.py`) | Stats for the last valid snapshot: reconstruction error and ratio to threshold, RMS and ratio to baseline, excess kurtosis, snapshots above threshold. Signal-loss note. Chart: reconstruction error (log) with threshold, anomaly markers, clipping diamonds, train/test split lines. Chart: RMS, peak-to-peak and kurtosis over time | Bearing picker |
| Anomaly inspector (`4_anomaly_details.py`) | Signal-loss and clipping callouts. Stats: error, threshold, ratio, verdict. Per-feature reconstruction error bars. Physical reading: RMS (g), excess and Pearson kurtosis, peak-to-peak, voltage range, train/test split, status | Bearing; show above-threshold or all; snapshot (defaults to last valid) |
| Risk assessment (`8_risk_assessment.py`) | Risk score and level (was a gauge). Points by factor (contribution against weight). Factor table: observed value, sub-score, weight, points, why. Risk trend over the run. Count of snapshots per level | Bearing; snapshot slider |
| Manual search (`5_maintenance_assistance.py`) | Results: document, page, similarity, excerpt. Note that the manuals are project-generated reference PDFs | Example query pills; question input; number of passages; minimum similarity; search button |
| ISO 10816-3 check (`6_compliance_assistance.py`) | Zone (was a gauge). Facts: zone, acceleration RMS, reference frequency, estimated velocity, conservative upper bound, data quality, continuous-running verdict, corrective action, cited clauses. Method and assumptions. Velocity timeline with zone bands | Component; machine group (1 or 2); reference frequency (BPFO or shaft 1×); mode: estimate from acceleration or enter a measured mm/s; snapshot slider; citation expanders |
| Incident report (`7_report_generation.py`) | Summary; diagnosis with confidence, breakdown, rationale and evidence; risk facts; RCA: problem, timeline, probable root cause, contributing factors, verification; maintenance actions; compliance checklist; sources table | Bearing; flagged snapshot; Generate report; download Markdown and JSON; sign-off form: technician ID, outcome (confirmed / no fault / could not inspect), action taken, submit |

Two Streamlit charts break the chart rules and change form: the gauges become a stat plus a zone band, and the RMS/kurtosis dual-axis chart becomes two small charts sharing an x-axis.

## 2. Direction (Hallmark)

- **Theme:** Console, graphite (dealt 2 of 3, alongside Rim and Furrow). Picked because its material is an instrument record: hairline panels, a mono face only for measured values, nothing glowing. Rim needs aerial photographs we don't have; Furrow is a light paper theme and the brief is dark first.
- **Genre:** modern-minimal. "Dark" also points to atmospheric, but a monitoring tool needs clarity over mood.
- **Signature:** BRG-01's reconstruction error over the 7-day run, crossing the 0.5897 threshold, drawn from the API with real axes. It is the hero of the landing page and the lead chart on Telemetry trends.
- **Landing draw (218389):** Workbench shape, Banner hero, search-led top bar, index-column footer. One swap: the draw's "download" action becomes **Open dashboard**. The search pill in the top bar is real: it searches the manuals.
- **Material:** real: the 3,936 snapshots, 4 bearings, the threshold, risk scores, ISO estimates, 23 manual chunks, the 56.7 h detection lead time from `evaluation/eval_ml.py`. Pictures: screens of the app itself, rendered live. Absent: customers, logos, quotes, uptime. None of these will be invented.
- **Data honesty:** the data is a replay of a recorded run (February 2004), not a live plant. The landing page and the top bar say "recorded run, replayed" and show the snapshot time.

## 3. Wireframes

Desktop at 1280 wide. Under 960 px the sidebar becomes a top menu and two-column rows stack.

### "/" landing

```
+------------------------------------------------------------------------+
| AutoInfra   [ Search the manuals ............ / ]    Open dashboard     |  search-led bar
+------------------------------------------------------------------------+
| Flagged 56.7 hours before the run ended.                                |
| Condition monitoring for rotating machines, from                        |
| vibration to a signed-off repair.                                       |
| [ Open dashboard ]   How it works                                       |
|                                                                         |
| +--------------------------------------------------------------------+ |
| | BRG-01 reconstruction error, log scale        threshold 0.5897 ---- | |  signature, live
| |  ......................................................../\/\/|    | |
| |  12 Feb        14 Feb        16 Feb        18 Feb     19 Feb 06:02  | |
| +--------------------------------------------------------------------+ |
| | Bearing | Risk      | ISO zone (est.) | Above threshold | Status   | |  live fleet preview
| | BRG-01  | 73.7 High | C  3.19 mm/s    | 356 of 984      | [High]   | |
| | BRG-02  | ...                                                      | |
+------------------------------------------------------------------------+
| How it works: Switcher over the five stages                              |
| [Sensors] [Anomaly model] [Risk] [Manual search] [Report]               |
| Left: 2 sentences on the stage.  Right: that stage's real output       |
| (a snapshot reading, the error vs threshold, the factor table,         |
|  a retrieved passage with page, the RCA section)                        |
+------------------------------------------------------------------------+
| Before and after: one raw snapshot (RMS, kurtosis, p2p numbers)        |
| next to what AutoInfra makes of it (verdict, risk, zone, next action)  |
+------------------------------------------------------------------------+
| What it needs: Python 3.12+, PostgreSQL 16, Node 20, the IMS dataset   |
| One command to run it.  `python scripts/run_app.py`                    |
+------------------------------------------------------------------------+
| Close: Open dashboard, beside a capture of the incident report          |
+------------------------------------------------------------------------+
| Footer index columns: Monitor | Diagnose | Act | Project (repo, data   |
| source, manuals note, licence)                                          |
+------------------------------------------------------------------------+
```

Audience: maintenance engineers and reliability leads, plus the EL evaluators. One action: Open dashboard. States: if the API is down the preview panel says so and shows the run command; the rest of the page is static and still reads.

### App shell (all app routes)

```
+-----------+------------------------------------------------------------+
| AutoInfra | Fleet overview          Recorded run, snapshot 19 Feb 06:02 |
|           |                         API ok   DB ok                      |
| Monitor   +------------------------------------------------------------+
|  Fleet    |                                                            |
|  Assets   |   page content                                             |
|  Trends   |                                                            |
| Diagnose  |                                                            |
|  Inspector|                                                            |
|  Risk     |                                                            |
|  Manuals  |                                                            |
|  ISO check|                                                            |
| Act       |                                                            |
|  Report   |                                                            |
+-----------+------------------------------------------------------------+
```

Banners under the header when they apply: "Database unreachable" (with the start command and a demo-data switch), "Last 2 snapshots: signal lost".

### /app/fleet

```
| Fleet overview                                                         |
| Stats row: 3 bearings at high or critical | 538 of 3,936 above         |
|            threshold | 2 clipping events | N fault episodes            |
+-------------------+-------------------+-------------------+------------+
| BRG-01            | BRG-02            | BRG-03            | BRG-04     |  one surface,
| 73.7  [High]      | 66.5  [High]      | 7.0   [Low]       | 54.5 [High]|  1px seams
| ISO C (est.)      | ISO A (est.)      | ...               |            |
| 356 above thr.    | sparkline of error, no axes (rides in tile)        |
| Episode since ... | Signal lost: last 2 snapshots                      |
+-------------------+-------------------+-------------------+------------+
| Latest alarms (table): time | bearing | error | x threshold | link to inspector |
```

The stats row figures are computed by the API at load time; the numbers above are placeholders except the ones already measured.

### /app/assets

Facts panel (facility, duty, bearings, commissioned) beside the acquisition panel; channel map table below. Each bearing row links to its trends.

### /app/trends?bearing=BRG-01

```
| Telemetry trends     [BRG-01|BRG-02|BRG-03|BRG-04]                       |
| Stats: error (x threshold) | RMS g (x baseline) | kurtosis | above thr |
| Chart 1 (tall): reconstruction error, log y, threshold line, anomaly   |
|   markers, clipping diamonds, train/test split, signal-lost hatch      |
| Chart 2-4 (small multiples, shared x): RMS g | peak-to-peak g | kurtosis |
```

Brushing chart 1 zooms all four. Clicking a point opens it in the inspector.

### /app/inspector?bearing=&ts=

Left: snapshot list (filter: above threshold / all), keyboard navigable, defaults to the last valid snapshot. Right: stats (error, threshold, ratio, verdict chip), per-feature error bars (horizontal, sorted), physical reading table, callouts for signal loss and clipping. Actions: "Assess risk" and "Generate report" for this snapshot.

### /app/risk?bearing=&ts=

```
| 73.7  [High]   BRG-01 at 19 Feb 06:02           snapshot slider ------o |
| Points by factor: horizontal bars, points earned against weight         |
| Factor table: factor | observed | sub-score | weight | points | why     |
| Risk trend over the run: line with LOW/MEDIUM/HIGH/CRITICAL bands       |
| Stacked bar: snapshots per level                                         |
```

Footnote: "The score is computed by fixed rules. The language model never sets it."

### /app/manuals?q=

Search field (also reachable from the top-bar pill and the `/` key), example queries as chips, passages and minimum similarity as two small number inputs. Results list: document title, page, similarity, excerpt with the query terms marked. Note: "These manuals are reference PDFs written for this project, not vendor originals."

### /app/iso?bearing=&ts=

```
| Indicative ISO zone, estimated from acceleration (see note)            |
| Controls: component | machine group | reference frequency | mode       |
|   (estimate from acceleration | enter measured mm/s) | snapshot        |
| Zone band A | B | C | D with marker at 3.19 mm/s, Group 2 limits        |
| Facts table: accel RMS, f, v = a / (2*pi*f), upper bound at shaft 1x,  |
|   data quality, continuous running, corrective action                 |
| Velocity over the run with zone bands                                  |
| Method and assumptions (disclosure); cited clauses with page           |
```

### /app/report?bearing=&ts=

```
| Incident report   BRG-01  [flagged snapshot v]   [Generate report]      |
| Summary                                                                 |
| Diagnosis: hypothesis, confidence 0.xx (bar 0-1), rationale, evidence [1][2] |
| Risk facts                                                              |
| Root cause analysis: problem | timeline table | probable cause |        |
|   contributing factors | verification                                   |
| Maintenance actions [cites] | Compliance checklist [cites]              |
| Sources table: [n] document, page, excerpt                              |
| Download Markdown | Download JSON                                       |
| Sign-off: technician ID | outcome (3 choices) | action taken | Sign off |
```

Reading layout: one 72-character column for prose, tables allowed wider. Report generation shows the steps as they finish (diagnosis, history, maintenance, compliance, risk, report).

### States, designed for every data region

- **Loading:** skeleton in the shape of the content (chart frame with axes, table rows), no spinners over blank space.
- **Empty:** says what belongs here and gives the one command or action that fills it (for example `python -m services.db_ingest`).
- **Signal lost:** snapshots with RMS under 0.01 g are drawn as a hatched band and listed with a grey "Signal lost" chip, never as zero vibration or as healthy.
- **DB down:** API answers `/health` with `db: false`; the shell shows one banner with the start command, and each region shows its own error state. A "Use demo data" switch keeps the opt-in from Streamlit.
- **API down:** the web app shows the command to start the API.

## 4. API endpoints

Existing (kept as they are):

| Method | Path | Returns |
|---|---|---|
| GET | `/health` | API, DB and RAG index status |
| GET | `/assets` | bearings with metadata |
| GET | `/assets/{id}/history` | fault episodes and maintenance records |
| GET | `/anomalies` | anomaly records, filters: bearing, from, to, only_anomalies, limit |
| GET | `/evidence?q=&top_k=` | manual passages |
| POST | `/diagnose` | full incident report for an event |
| GET | `/risk/{bearing_id}?timestamp=` | risk assessment with factor contributions |
| POST | `/signoff` | writes a maintenance record |

New (each wraps existing Python; the logic now in `dashboard/utils/fleet.py` and `data_provider.py` moves into `services/` so nothing depends on Streamlit):

| Method | Path | Wraps | Used by |
|---|---|---|---|
| GET | `/fleet` | `fleet_status`, `load_fleet_summary`, `load_recent_alerts` | Landing preview, Fleet |
| GET | `/machine` | `load_machine_hierarchy` | Assets |
| GET | `/bearings/{id}/series?from=&to=&step=` | `load_telemetry_series` (error, threshold, anomaly, clipping, split, RMS, p2p, kurtosis, signal-lost flag) | Landing chart, Trends, ISO timeline |
| GET | `/bearings/{id}/snapshots/{ts}` | per-feature error and physical reading | Inspector |
| GET | `/risk/{bearing_id}/trend?step=` | `risk_trend` | Risk |
| GET | `/iso/estimate?bearing=&ts=&group=&freq=` | `estimate_for_snapshot` | ISO check |
| POST | `/iso/check` | zone for a measured velocity and group | ISO check, manual mode |
| GET | `/iso/{bearing}/timeline?group=&freq=` | velocity per snapshot | ISO check |
| POST | `/reports/render` | `render_report_markdown` for a report JSON | Report download |

Plumbing: Next.js rewrites `/api/*` to FastAPI on port 8000, so the browser stays same-origin and no CORS is needed in normal use (CORS for `localhost:3000` is added for direct calls). A `?demo=1` flag on read routes serves the demo dataset when the DB is down. Every new route gets a TestClient test.

## 5. Build order and how it is checked

1. FastAPI additions and tests.
2. `web/` scaffold: Next.js App Router, TypeScript, Tailwind mapped to `tokens.css`, fonts self-hosted with `next/font`.
3. Landing page, then Fleet, then Assets, Trends, Inspector, Risk, Manuals, ISO, Report. After each: Playwright screenshot at 1280 and 960, Hallmark `sloplint --render`, critique against `DESIGN.md`, fix.
4. Replace the Streamlit AppTest tests with Playwright tests that render every route against the API (same coverage: each page renders, the report generates with citations, sign-off posts).
5. Remove `dashboard/`, `.streamlit/`, `requirements/dashboard.txt` and the Streamlit screenshot script. Add `scripts/run_app.py` that starts the API and the web app together (works on Windows and Linux). Update the README.
6. Open the PR.
