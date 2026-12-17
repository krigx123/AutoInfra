# Dataset evaluation mode: API contract

Fleet Overview (`/app/fleet`) has two modes:

- **Industrial fleet** (the default, `/app/fleet`): the existing PostgreSQL-backed IMS Test 2 fleet. It is unchanged.
- **Dataset evaluation** (`/app/fleet?mode=datasets`): offline results of the multi-dataset
  generalization study (`ml/generalization/`) for the seven dataset families. It shows no live
  telemetry, and its figures are never combined with the industrial fleet's.

Backend: `services/generalization_jobs.py` (catalog and run orchestration) and `api/datasets_router.py`
(routes). The existing `GET /datasets` and `GET /datasets/results` routes, used by
`/app/datasets`, are unchanged.

## Permissions

| Route | Needs |
|---|---|
| Every `GET` below | `evaluation:read` (administrators, engineers) |
| `POST /datasets/jobs`, `POST /datasets/jobs/all`, `POST /datasets/jobs/{id}/cancel` | `evaluation:read` **and** `model:score` (they train models) |

No new permission was added, because the permission matrix belongs to authentication. If the auth
owners add a dedicated `evaluation:run` permission later, change the three `require(...)` calls in
`api/datasets_router.py`. Browser `POST`s need the usual `X-Requested-With: AutoInfra` header.

## Routes

| Method and path | Returns |
|---|---|
| `GET /datasets/families` | `families[]` (below), `scenarios[]`, `default_seeds`, `blocked_reasons[]` (why runs cannot start on this server), `active_job`, `notice` |
| `GET /datasets/scenarios` | the four scenarios: `id`, `label`, `kind` (`transfer` or `within-dataset`), `uses_target_data`, `description` |
| `GET /datasets/families/{family}/results?version=` | one family's `result` (that family's entry of `summary.json`, served unchanged), `run` (manifest fields), `histogram_log10_bins`, `versions[]` (every completed run that holds this family), `source_files`. If `version` is omitted, the newest completed run that holds the family is used. Returns 404 if the family has not been evaluated. |
| `GET /datasets/aggregate?version=` or `?job_id=` | one row per family: `version` and `generated_utc` of the run it comes from, plus `scenarios.{id}.metrics` (and `seed_mean`/`seed_std` for S4). With no parameter, each row is that family's newest completed run. With `job_id`, a family that did not complete in that job has `version: null`. |
| `GET /datasets/runs` | every run folder that has a `manifest.json`, newest first: `version`, `families`, `status`, `has_summary`, `seeds`, `git_commit`, `job_id` (when started from this page) |
| `GET /datasets/jobs?limit=` | run history (`jobs[]`, newest first) and `active_job` |
| `GET /datasets/jobs/active` | `{ "active_job": Job or null }` |
| `GET /datasets/jobs/{job_id}` | one `Job` with live progress |
| `POST /datasets/jobs` | body `{"families": ["femto", ...], "seeds": [42, 43, 44, 45, 46]}` (`seeds` is optional). Answers **202** with a `Job`. |
| `POST /datasets/jobs/all` | body `{"seeds": [...]}` (optional). Runs all seven families. Answers **202** with a `Job`. |
| `POST /datasets/jobs/{job_id}/cancel` | the `Job`. Stops the current dataset; datasets not yet started are marked cancelled. |

Errors:

- `404` for an unknown family, run or job.
- `409` when a job is already running. The detail names the job.
- `422` for invalid input (an unknown family, duplicate seeds) or when this server cannot run the
  pipeline. The second case happens when the source model artifacts or PyTorch are missing; the
  detail lists the reasons.

### Family entry

`family`, `label`, `description`, `data_type`, `label_kind` (`real` for CWRU, `proxy` for IMS and
FEMTO), `label_note`, `lead_time_applicable` (false for CWRU), `evaluation_units`, `source`,
`sampling_hz`, `sampling_note`, `normal_sampling_assumed_hz`, `feature_rows`, `feature_table`.

It also has:

- `evaluation`: from the newest completed run, or `null`. Fields: `version`, `generated_utc`,
  `seeds`, `units`, `rows`, `test_rows`, `scored_positives`, `scored_negatives`.
- `scenarios_available`.
- `status`: `state` (`evaluated`, `not_evaluated`, `queued` or `running`), `job` (live progress),
  and `last_attempt` (the latest finished attempt from this page, including a failure and its error).
- `blocked_reasons`.

Source facts come from the feature tables' `*.provenance.json` and `docs/datasets/README.md`.
Counts come from the run manifests. Nothing is computed or estimated.

### Job

Top-level fields: `job_id` (`jYYYYMMDDTHHMMSS-xxxx`), `kind` (`single`, `multiple` or `all`),
`families`, `seeds`, `scenarios`, `requested_by`, `created_utc`, `started_utc`, `finished_utc`,
`git_commit`, `python`, `progress` (0 to 1) and `counts`.

`status` is one of:

| Status | Meaning |
|---|---|
| `queued`, `running` | in progress |
| `completed` | every dataset completed |
| `partial` | some datasets completed |
| `failed` | no dataset completed |
| `cancelled` | cancelled by a user |
| `interrupted` | the API process stopped during the job |

Each entry of `datasets[]` has `family`, `version` (its run folder name, `<job_id>-<family>`),
`status`, `phase` (`run` or `summarize`), `units_done` / `units_total`, `progress`,
`started_utc`, `finished_utc`, `returncode`, `error`, `commands` (exact command lines, for
reproducing the run), `log` and `run_folder`.

## Execution behavior

- A job runs its datasets **one after another**. Each dataset runs the existing pipeline in a subprocess:
  `python -m ml.generalization.run --version <job>-<family> --families <family> --seeds ...`,
  then `python -m ml.generalization.summarize --version <job>-<family>`. No other training code exists.
- Every dataset writes to its **own new run folder**. `run.py` refuses to reuse a folder, so saved
  results, including `runs/v1`, are never overwritten. When one dataset fails, the others' results
  are kept.
- **All four scenarios are evaluated in every run**, because `run.py` computes them together. The
  scenario selector chooses which saved result to view. It does not limit the run.
- A dataset counts as **completed only if** both commands exit 0, `manifest.json` has
  `"status": "completed"` and `summary.json` exists. Any other outcome is `failed`, with the exit
  code and the last log line.
- Progress is counted in evaluation units: run.py prints `<unit>: done` for each one. IMS has 1 unit,
  CWRU 4 (one per held-out load) and FEMTO 6.
- **Only one job runs at a time.** A lock file in `outputs/generalization/jobs/` enforces this
  across API worker processes. A second start answers `409`.
- Job records and logs are kept in `outputs/generalization/jobs/<job_id>.json` and
  `outputs/generalization/jobs/<job_id>/<family>.log`. If the API stops during a job, the job is
  reported as `interrupted`, never as completed.
- **Reproducibility.** Each job records its seeds (by default the v1 seeds 42–46), the exact
  commands and the git commit. Each run's manifest records the feature-table SHA-256s and the
  source-model checksums.
- **Prerequisites.** These must be present on the API host:
  - `outputs/models/autoencoder_SHARED.pt`, `data/processed/bearing_scalers.joblib` and
    `outputs/predictions/threshold_definitions.json` (production artifacts; they are only read);
  - PyTorch (`requirements/ml.txt`);
  - the feature tables in `outputs/generalization/features/`.

  If any is missing, the page disables the run buttons and shows why. Saved results stay viewable.
- **Duration.** S4 retrains one model per seed and evaluation unit. A full seven-dataset run trains
  5 seeds × 18 units = 90 small autoencoders on the CPU. Optionally, set
  `AUTOINFRA_GEN_RUN_TIMEOUT_S` to put a time limit on each command.

## Label and lead-time rules in the UI

- **CWRU** uses seeded-fault labels from short, stationary recordings. The UI shows no lead time and
  no degradation timeline for it.
- **IMS and FEMTO** use proxy labels: the end of a failed run is positive, and healthy controls or
  early life are negative. Their confusion matrix is labelled "against proxy labels; not verified
  fault diagnoses". Persistent-alarm times are given as hours before the **end of the recorded
  run**, not before a verified failure.
- **S4_retrained** is labelled "target-specific retraining", a within-dataset reference. It is
  not presented as generalization of the IMS Test 2 model.

## Tests

`tests/test_dataset_runs.py` replaces the two pipeline commands with
`tests/fake_generalization_runner.py`, which writes synthetic manifests and summaries in a temporary
folder. It covers:

- single runs and all-seven runs;
- partial failures and a manifest that is not complete;
- duplicate runs (also from a second manager), cancellation, and recovery after an interruption;
- the guarantee that run folders are never overwritten;
- every route, its permissions and input validation;
- consistency of the families, scenarios and labels with `ml/generalization/`;
- serving of run v1's metrics unchanged.

These tests need no PyTorch, PostgreSQL or training. The Playwright test "fleet overview keeps the
industrial fleet as default…" in `web/tests/pages.spec.ts` covers the two modes in the browser.
