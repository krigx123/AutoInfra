# Industrial demonstration facility

`/app/facility` in the web app; `GET /industrial/*` in the API. Owner: Change 3 (Industrial Multi-Machine
Demonstration).

**This facility is a demonstration. It is not connected to physical equipment and no sensor carries
live telemetry.** It shows how AutoInfra presents a plant with several machines: machine, component and
sensor health, alerts, events and maintenance. It is separate from the IMS Test 2 fleet overview
(`/app/fleet`) and from the offline dataset evaluations (`/app/datasets`, `/app/validation`).

## Hierarchy

Factory → Machine → Component → Sensor → Readings / Events, in the existing PostgreSQL tables
(`factories`, `machines`, `components`, `sensors`, `sensor_mappings`, `maintenance_records`). No schema
change. Single definition: `services/industrial/facility.py`.

| Machine | Components (sensors) |
| --- | --- |
| **PMP-101** Cooling-water pump P-101 (centrifugal, 1480 rpm) | Drive-end bearing (DE accelerometer **real**, DE temperature), Non-drive-end bearing (vibration, temperature), Shaft (displacement, speed), Impeller (discharge pressure, flow), Motor coupling (axial vibration, guard temperature) |
| **MTR-201** Induction motor M-201 (4-pole, 1750 rpm) | Drive-end bearing (DE accelerometer **real**, DE temperature), Non-drive-end bearing (vibration, temperature), Rotor (speed, 1× vibration), Stator (winding temperature, phase current) |
| **CMP-301** Process air compressor C-301 (single-stage centrifugal) | Bearings (accelerometer **real**, temperature), Shaft (displacement, speed), Compressor stage (discharge pressure, discharge temperature), Coupling (axial vibration, guard temperature), Drive motor (phase current, winding temperature) |

3 machines, 14 components, 28 sensors (3 real, 25 synthetic, 0 live). Every component has at least two
sensors; every id is unique and named after its machine (`PMP-101-BRG-DE`, `PMP-101-VA-DE`), and none
collides with the IMS rig (`IMS-RIG-01`, `BRG-0x`, `S-00x`).

Seeding (safe to repeat; a second run inserts nothing; rows that differ are reported, never overwritten):

```bash
python -m database.seed_industrial
```

```bash
python -m database.seed_industrial --check
```

In the database the origin is part of the stored value: every `sensors.sensor_type` starts with
`SYNTHETIC:` or `REPLAYED PUBLIC DATASET:`, every seeded maintenance record has a `SIMULATED_*` type and a
description starting `[Synthetic demonstration record]`.

**Not written to `anomaly_events`.** That table holds the production model's outputs on IMS Test 2 and
feeds the fleet overview, notifications and evaluation. The facility's readings come from
`outputs/industrial/telemetry.csv.gz` instead. The IMS fleet queries in `database/db_service.py`
(`get_bearing_ids`, `get_fleet_summary`, `get_machine_hierarchy`) now leave out the machines of the
demonstration factory, so `/fleet`, `/machine` and `/assets` are unchanged.

## Data origins

| Origin | Sensors | What it is |
| --- | --- | --- |
| Real, replayed public data | `PMP-101-VA-DE`, `MTR-201-VA-DE`, `CMP-301-VA-BRG` | Recorded vibration from public bearing datasets, copied unaltered from saved AutoInfra outputs, with the saved model score, threshold, flag and label. **They are measurements of the dataset's test rig, not of the pump, motor or compressor.** |
| Synthetic | the other 25 | Generated from the assumptions below. Alerts on them are simulated. |
| Live | none | Nothing is connected. |

Real sources:

| Sensor | Dataset and recording | Scored by | Labels |
| --- | --- | --- | --- |
| `PMP-101-VA-DE` | NASA IMS test 2, bearing 1 (BRG-01), 984 snapshots, 12-19 Feb 2004 | Production autoencoder `ae_shared_v1.0`, threshold 0.5897 (`outputs/predictions/anomaly_predictions_shared.csv`) | Proxy: bearing 1 failed (outer race) at the end of the test |
| `MTR-201-VA-DE` | CWRU 12 kHz drive end, 2 hp load: normal recording 99, then IR (107), B (120), OR@6 (132), all 0.007 in; 413 windows | Autoencoder retrained on CWRU, generalization run v1, S4_retrained, seed 42 | Real seeded-fault labels. Separate recordings shown one after another: **not a time series**, plotted against window index |
| `CMP-301-VA-BRG` | FEMTO PRONOSTIA Bearing1_1, condition 1, 2803 snapshots every 10 s | Autoencoder retrained on FEMTO (trained on Bearing1_2), generalization run v1, S4_retrained, seed 42 | Proxy: run to failure; positives = end of life |

The CWRU stand really is an induction motor with its drive-end bearing instrumented, which is why its
data sits on the motor. The IMS rig and PRONOSTIA are bearing test platforms, not pumps or compressors.

## Synthetic generation

`python -m services.industrial.telemetry` (deterministic; the manifest records the SHA-256 of the file and
of every real source file). Hourly samples for 14 days from 2026-11-01 00:00 UTC (a simulated clock):

```
value(h) = base + daily · sin(2π (h − 8) / 24) + drift · max(0, (t − drift_start) / (1 − drift_start))^1.5 + noise · N(0, 1)
t = h / (hours − 1)
```

Assumptions (profiles per sensor in `facility.py` and `outputs/industrial/manifest.json`):

* **Units and ranges.** Vibration velocity mm/s RMS (around 1 mm/s healthy); temperatures °C (bearings
  55-65 °C, windings ~100 °C); pressure bar(g); flow m³/h; speed rpm; current A; shaft displacement µm
  peak to peak. Values are clipped at zero.
* **Daily cycle.** Load and ambient temperature peak in the afternoon; motor speed falls slightly as
  load (current) rises.
* **Couplings.** Pump flow follows discharge pressure along the pump curve, Q = 120 · √(p / 4.2);
  compressor discharge temperature rises 25 °C per bar of discharge pressure.
* **Scenarios** (illustrative degradation, so the dashboard has something to show):
  * PMP-101 impeller wear: discharge pressure falls ~0.55 bar after day 6; flow follows → simulated advisory.
  * MTR-201 cooling-fan fouling: winding temperature creeps up ~27 °C after day 8 → simulated advisory.
  * CMP-301 coupling misalignment: axial vibration rises ~2.3 mm/s and the guard warms ~9 °C after day 5 → simulated advisory.
* **Limits.** Vibration: ISO 10816-3 group 2, rigid support, zone B/C 2.8 mm/s (advisory) and C/D
  4.5 mm/s (alarm), the same values as `services/iso_estimator.py`. All other limits are illustrative and
  say so in their `basis`; they are not taken from a manufacturer.

## Status rules (no invented health score)

* Synthetic sensor: beyond the advisory limit = ADVISORY, beyond the alarm limit = ALARM.
* Real sensor: the saved model flag; flagged = ADVISORY, flagged on ≥ 3 consecutive snapshots of one
  recording = ALARM (the persistent-alarm rule of the evaluation, `persistence_windows: 3`). Signal loss
  = NO_SIGNAL, assessed on the last valid snapshot as on the fleet overview.
* Event: ≥ 3 consecutive non-normal samples in one recording; active while open at the last valid sample.
* Component = worst latest sensor status; machine = worst component status.
* No remaining useful life or failure time is estimated: there is no ground truth for it here.
* The production autoencoder is **not** applied to synthetic channels: its normal baseline is the IMS
  rig, so a score on generated pump data would look like model evidence without being any.

## Dashboard (`/app/facility`)

The page reads only the three `GET /industrial/*` endpoints; it adds no data of its own. Selection lives in
the URL (`?machine=`, `?component=`, `?sensor=`), so every view can be linked and works without client JavaScript.

Top to bottom:

1. **Disclaimer**, then the **facility overview**: machines monitored / needing attention / healthy, the problem
   components by name, a component status bar, and sensor counts per data origin. Below it, the three machines on a
   schematic (one electrical supply feeds them, because all three are motor driven; *schematic, not to scale*), each with a small
   drawing, its status, running state and component, sensor, alarm and advisory counts.
2. **Machine selection**: the machine tiles or the `Machine` switch.
3. **Machine drawing** (`web/components/industrial/MachineArt.tsx`, inline SVG, no external images):
   end-suction centrifugal pump, TEFC induction motor (cut-away stator and rotor), single-stage centrifugal
   compressor. Every component of the facility definition has a marker; a component the drawing has no place
   for is listed under it, never guessed. Sensor markers sit on their component, chosen by unit (V vibration,
   T temperature, P pressure, F flow, N speed, X shaft position, I current); a solid ring is replayed real
   data, a dashed ring is synthetic. **The positions are illustrative, not surveyed mounting positions**, and the page says so.
   Parts drawn but not monitored (e.g. the pump's drive motor) are labelled "not monitored".
   The compressor's rated-speed text mentions a speed-increasing gear, but its shaft-speed sensor reads about 1,790 rpm,
   so no gearbox is drawn.
4. **Selected component**: what it does (the `role` field), its status, and a card per sensor: the latest
   reading, a gauge of that reading against the sensor's own limits (synthetic: the advisory and alarm limits;
   replayed real: reconstruction error as a multiple of the model threshold, log scale), and the last 60 points.
5. **Sensor health**: every sensor of the machine, worst first; the per-component tables are kept under
   "Table view". Selecting a sensor opens the full chart and provenance (unchanged).
6. **Active alerts** (all machines): an alarm and advisory count per machine, then a card per alert giving the machine,
   component, sensor, what was detected (limit and extreme value, or model flags and peak error against the threshold),
   the rule, the dataset label at the peak and the data origin. "Show on machine" opens the component.
7. **Event history** as timelines, one per clock: simulated time and each replayed recording's own axis
   (2004 timestamps, elapsed hours, CWRU window index) are never merged. **Maintenance records**, newest first.
   Both expand for details and keep a table view.

Colours: red alarm, amber advisory, green normal, grey no signal, always with a word or glyph (✓, !, ?).

## API

| Route | Permission | Returns |
| --- | --- | --- |
| `GET /industrial/facility` | `fleet:read` | factory, machines (status, simulated running state, component status counts, sensor origins), active alerts, recent maintenance, rules, telemetry manifest |
| `GET /industrial/machines/{id}` | `fleet:read` | components with sensors (latest reading, limits or model threshold, provenance, events, sparkline), active alerts, event history, maintenance |
| `GET /industrial/sensors/{id}/series?step=` | `telemetry:read` | every reading with status, label, recording; `step` thins NORMAL rows only |

Every payload has `source` (`postgresql`, or `demo_definition` with `?demo=1` while PostgreSQL is down;
503 otherwise) and `disclaimer`. Technicians see only their assigned components. If the facility has not
been seeded, the API answers 404 naming the seed command.

## Tests

`tests/test_industrial.py` (hierarchy, ids, reproducible file, unaltered real rows, labels, ranges,
couplings, status rules, idempotent seeding, foreign keys, fleet isolation, API) and
`web/tests/industrial.spec.ts` (pages, drill-down, origin labels, provenance, events, maintenance,
phone layout, fleet overview unchanged).
