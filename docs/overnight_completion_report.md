# Overnight completion report

Branch: `feature/auth-dataset-generalization`. Base commit: `d44d4bc`. All commits are pushed to origin.
The protected branches `claude/nifty-pasteur-uou547` and `backup/pre-auth-dataset` were not touched.
Nothing was force-pushed and no history was rewritten.

Each task is given one of these statuses: **Fully implemented**, **Implemented but not fully validated**,
**Partially implemented**, **Blocked** or **Not implemented**.

## 1. Executive summary

| Area | Status |
|---|---|
| Authentication and RBAC (backend, PostgreSQL migration, frontend, admin bootstrap) | Fully implemented |
| Auth tests (backend and Playwright, three roles) | Fully implemented |
| Dataset research and acquisition (IMS 1–3, CWRU, FEMTO) | Fully implemented (FEMTO licence unknown; see §22) |
| Dataset adapters and preprocessing | Fully implemented |
| Within-dataset and cross-dataset experiments (four scenarios, five seeds) | Fully implemented |
| Dashboard integration | Fully implemented |
| Figures, tables, six-page IEEE paper | Implemented but not fully validated (authors are placeholders; no external review) |
| Regression testing | Fully implemented |

**Main research finding.** The IMS Test 2 autoencoder does **not** generalize zero-shot. Refitting only the
robust scaler on healthy target data recovers threshold-free separability:
- IMS-1: ROC-AUC 0.99;
- CWRU: ROC-AUC 0.99, F1 0.97 against real labels;
- FEMTO: ROC-AUC 0.87, F1 0.57.

The threshold does not transfer. Two evaluation pitfalls were found:
- The IMS Test 3 result depends entirely on files recorded after the end date the readme gives.
- The single-seed false-positive rate on IMS Test 2 is not stable across seeds.

## 2. Initial repository state

- Branch `feature/auth-dataset-generalization` at `d44d4bc`, the same commit as the original and backup
  branches. The working tree was clean.
- Baseline, run in a separate worktree: pytest 193 passed; Playwright 18 passed; checkpoint reproduction
  flag agreement 1.0. Details are in `docs/overnight_development_log.md` (Phase 0).
- The model checkpoints and the FAISS binary are gitignored. The 9 `.pt` files were restored from the
  baseline worktree (the SHARED SHA-256 matches `checkpoint_verification.json`). The FAISS binary was
  rebuilt from the committed `manuals.index.npy` without re-embedding.

## 3. Features implemented

- **Authentication:**
  - Argon2id hashing.
  - HS256 JWT access tokens with expiry, server-side revocation (`revoked_tokens`) and `token_version`
    invalidation.
  - Refresh within a 12 h session limit.
  - httpOnly SameSite cookie, with a CSRF header required on cookie-authenticated writes.
  - Login throttling.
  - Password policy.
  - `/auth/*` and `/admin/*` routes.
  - Every API route requires a permission except `/health` and `/evaluation/lead-time`.
  - Technicians are scoped to their assigned bearings.
  - Sign-offs and acknowledgements are attributed to the signed-in user.
  - Secure bootstrap of the first administrator.
- **Frontend:**
  - Login page, account menu with sign-out, role-aware navigation.
  - Middleware and server-side route protection.
  - Access-denied page.
  - Admin pages for users and settings.
- **Datasets:** adapters for IMS (tests 1–3), CWRU and FEMTO; feature extraction; checksum-verified
  download script; dataset documentation.
- **ML:** leakage-safe evaluation units, four transfer scenarios, metrics, persistent-alarm lead time,
  versioned runs with manifests and protected-artifact hashes, and a summarizer that reproduces results
  from the saved checkpoints.
- **Dashboard:** `/app/datasets`, served by `/datasets` and `/datasets/results`.
- **Research:** `research/ieee_paper/`, containing the manuscript, the verified BibTeX, generated figures
  and tables, and the PDF.

## 4. Files created

- **Auth:**
  - `auth/{__init__,permissions,security,service,deps,router,bootstrap_admin}.py`
  - `database/migrations/versions/f4a9c2d71e08_users_and_auth.py`
  - `docs/AUTHENTICATION.md`
  - `scripts/e2e_users.py`
  - `tests/test_auth.py`
  - `web/lib/{auth,csrf}.ts`
  - `web/middleware.ts`
  - `web/app/login/page.tsx`
  - `web/app/access-denied/page.tsx`
  - `web/app/app/admin/{users,settings}/page.tsx`
  - `web/components/auth/{LoginForm,AccountMenu,UserAdmin,SettingsForm}.tsx`
  - `web/tests/{auth.setup,auth.teardown,auth-helpers,auth.spec}.ts`
- **Data and ML:**
  - `ml/generalization/{__init__,records,extract,protocol,metrics,run,summarize}.py`
  - `ml/generalization/adapters/{__init__,ims,cwru,femto}.py`
  - `scripts/fetch_datasets.py`
  - `docs/datasets/{README.md,cwru_manifest.csv}`
  - `outputs/generalization/features/*` (6 tables and 6 provenance files)
  - `outputs/generalization/runs/v1/*`
  - `tests/test_generalization.py`
- **Dashboard:**
  - `api/datasets_router.py`
  - `web/app/app/datasets/page.tsx`
  - `web/components/charts/ErrorHistogram.tsx`
  - `web/lib/generalization.ts`
- **Paper:** `research/ieee_paper/{main.tex,main.pdf,main.bbl,references.bib,make_figures.py,README.md,.gitignore}`,
  plus `figures/*.pdf` and `tables/*`.
- **Docs:** `docs/overnight_development_log.md` and this report.

## 5. Files modified

- **Backend:**
  - `.env.example`
  - `api/main.py`, `api/schemas.py`
  - `database/db_service.py`, `database/models/models.py`, `database/schema/schema.sql`
  - `requirements/integration.txt` (adds `argon2-cffi` and `PyJWT`)
  - `services/notification_service.py`, `services/report_store.py`
  - `tests/conftest.py`, `tests/test_notification_service.py`
  - `README.md`
- **Web:**
  - `web/.gitignore`, `web/lib/api.ts`, `web/playwright.config.ts`
  - `web/components/Notice.tsx`
  - `web/components/app/{AppHeader,AppNav,NotificationActions,SignoffForm,UploadForm}.tsx`
  - `web/app/app/layout.tsx` and the 10 app pages (a permission check and the assigned-bearing picker)
  - `web/tests/pages.spec.ts`

The RAG pipeline, the manuals, the IMS Test 2 pipeline, the model checkpoints and the scalers are
unchanged.

## 6. Database migrations

`f4a9c2d71e08_users_and_auth`, revising `e2b8d4a61c35`. It is additive only:
- New tables: `users`, `user_asset_assignments`, `revoked_tokens`, `app_settings`.
- New nullable column `maintenance_records.performed_by`, a foreign key with ON DELETE SET NULL.
- Checks, unique constraints and indexes are listed in `docs/AUTHENTICATION.md`.

The migration was applied, downgraded and re-applied on the live database, and the 3,936 anomaly rows
were intact. The current revision is `f4a9c2d71e08 (head)`.

## 7. Authentication setup

1. Set `AUTOINFRA_JWT_SECRET` in `.env` (at least 32 characters; never committed).
2. Run `alembic upgrade head`.
3. Run `python -m auth.bootstrap_admin --email … --name …`. It asks for the password twice, or reads
   `AUTOINFRA_BOOTSTRAP_PASSWORD`, and refuses to run if an administrator already exists.
4. Create the other users in the web app under **Users**.

There are no default accounts and no public registration. Token lifetime is
`AUTOINFRA_TOKEN_TTL_MIN` (default 60 min); the session limit is `AUTOINFRA_SESSION_MAX_H` (default 12 h).

## 8. Role permission matrix

Generated from `auth/permissions.py`:

| Permission | ADMIN | ENGINEER | TECHNICIAN |
|---|---|---|---|
| `fleet:read` | yes | yes | yes (assigned bearings) |
| `telemetry:read` | yes | yes | yes (assigned) |
| `anomalies:read` | yes | yes | yes (assigned) |
| `risk:read` | yes | yes | yes (assigned) |
| `recommendations:read` | yes | yes | yes (assigned) |
| `reports:read` | yes | yes | yes (assigned) |
| `reports:generate` | yes | yes | |
| `rag:search` | yes | yes | |
| `iso:use` | yes | yes | |
| `compliance:run` | yes | yes | |
| `model:score` | yes | yes | |
| `maintenance:write` | yes | yes | yes (assigned) |
| `notifications:read` | yes | yes | yes (assigned) |
| `notifications:acknowledge` | yes | yes | yes (assigned) |
| `notifications:manage` | yes | yes | |
| `ingest:write` | yes | yes | |
| `evaluation:read` | yes | yes | |
| `users:manage` | yes | | |
| `settings:manage` | yes | | |

## 9. Dataset sources

| Dataset | Source | Licence |
|---|---|---|
| IMS 1–3 | `data.nasa.gov/docs/legacy/IMS.zip` (NASA Prognostics Data Repository); readme inside | public; cite Qiu et al. 2006 |
| CWRU | `engineering.case.edu/bearingdatacenter` | not stated on the pages; cite the Bearing Data Center |
| FEMTO/PRONOSTIA | mirror `wkzs111/phm-ieee-2012-data-challenge-dataset` (the original page is defunct) | **unknown**; cite Nectoux et al. 2012 |

## 10. Dataset acquisition status

All downloaded and verified. The data are local only, under the gitignored `data/raw/`.

- **IMS:** 2,156 / 984 / 6,324 files (zip SHA-256 recorded).
- **CWRU:** 40 files (per-file SHA-256 recorded).
- **FEMTO:** 7,534 files across the 6 learning bearings.

The test set and the full-test set of FEMTO were not downloaded, because they have no run-to-failure
ends.

## 11. Dataset loader status

Fully implemented and tested on synthetic files:
- Metadata a source does not state is stored as None.
- Malformed files are rejected.
- CWRU variables are selected by file id.

On IMS Test 2 the features match production to 7e-15.

## 12. Preprocessing methodology

- **Features:** the production RMS, excess kurtosis (population moments) and peak-to-peak, from the same
  function.
- **Channels:**
  - IMS-1: x channel;
  - CWRU: drive end, 2048-sample windows at 12 kHz; the normal baseline is run as 12 kHz and as
    48 kHz decimated by 4;
  - FEMTO: horizontal channel, full 2,560-sample snapshot.
- **Signal loss** (RMS < 0.01) is excluded from scoring.
- **Scaling:** a robust scaler fitted on training rows only.
- **No spectral features**, by design.

## 13. Experimental configuration

- **Model:** production architecture 3–6–2–6–3, LeakyReLU 0.1; Adam with lr 1e-3, weight decay 1e-5,
  batch 16; up to 150 epochs with early-stopping patience 15.
- **Threshold:** 99th percentile of validation errors. A persistent alarm is 3 consecutive flags.
- **Seeds:** 42–46 for S4.
- **Splits:**
  - IMS: 30/20/50 chronological per bearing (production protocol);
  - CWRU: leave-one-load-out by recording;
  - FEMTO: bearing-level per condition, both orders.
- **Source model:** production `autoencoder_SHARED.pt` with the GLOBAL scaler and τ = 0.5897.
- **Record of the run:** `outputs/generalization/runs/v1/manifest.json` (git commit, versions,
  configuration, units, split sizes, feature-table hashes, protected-artifact hashes before and after).

## 14. Actual results (run v1; pooled test metrics)

| Dataset | Labels | S1 zero-shot F1 / ROC-AUC | S2 target scaling | S3 target threshold | S4 retrained, mean over 5 seeds |
|---|---|---|---|---|---|
| IMS-1 | proxy | 0.33 / 0.79 | 0.85 / 0.99 | 0.65 / 0.99 | 0.69±0.10 / 0.91±0.08 |
| IMS-2 (source) | proxy | 0.31 / 0.71 | 0.56 / 0.99 | 0.56 / 0.99 | 0.27±0.02 / 0.97±0.02 |
| IMS-3 (all files) | proxy | 0.60 / 0.99 | 0.23 / 1.00 | 0.28 / 1.00 | 0.27±0.03 / 1.00±0.00 |
| IMS-3 (readme period) | proxy | 0.00 / 0.37 | 0.01 / 0.52 | 0.02 / 0.52 | 0.03±0.02 / 0.51±0.03 |
| CWRU (normal @12k) | real | 0.66 / 0.82 | 0.97 / 0.99 | 0.97 / 0.99 | 0.97±0.01 / 0.99±0.01 |
| CWRU (normal @48k) | real | 0.66 / 0.79 | 0.98 / 0.99 | 0.98 / 0.99 | 0.99±0.00 / 0.98±0.01 |
| FEMTO | proxy | 0.30 / 0.78 (FPR 0.78) | 0.57 / 0.87 | 0.33 / 0.87 | 0.62±0.03 / 0.81±0.03 |

- **Reproductions:**
  - S2 on IMS-2 equals the existing Phase 6 evaluation (P 0.385, R 1.0, FPR 0.109, ROC-AUC 0.987,
    lead time 56.7 h).
  - The S4 checkpoints reproduce their errors exactly.
- **Full metrics:** precision, recall, FPR, PR-AUC, lead times and CWRU recall by fault are in
  `summary.json` and the paper's Tables II–IV.

**Result classes:**
- **Existing results:** the Phase 6 IMS-2 metrics and the RAG retrieval figures (not re-measured).
- **Newly reproduced:** IMS-2 under S2.
- **Newly generated:** all other rows.

## 15. Generalization findings

1. Zero-shot transfer fails, because the input distributions differ. Healthy RMS sits at +2.3 (IMS-1),
   about −0.7 to −1.1 (CWRU) and +9 to +16 (FEMTO) in source-scaler units.
2. Target scaling, which needs unlabelled healthy target data, recovers separability on IMS-1 and CWRU.
   The source network itself transfers.
3. Thresholds do not transfer. The S2 false-positive rate ranges from 0.02 to 0.15 across datasets, and
   recalibration trades recall for a lower false-positive rate.
4. Retraining is not better than target scaling on short, drifting run-to-failure data (IMS-1, FEMTO).
5. IMS-3 is separable only because of the 1,876 files after the documented end. Within the documented
   period, ROC-AUC is 0.37–0.52 in every scenario.
6. With five seeds, the retrained IMS-2 FPR ranges from 0.31 to 0.41, against 0.11 for the deployed
   checkpoint. Single-seed threshold metrics are unreliable.
7. Every IMS and FEMTO score is anomaly detection against a stated proxy, not failure prediction.

## 16. Dashboard changes

New **Research → Dataset generalization** page at `/app/datasets`, for engineers and administrators.
It shows:
- a dataset picker;
- scenario metrics with the spread across seeds;
- the error distribution with the threshold;
- CWRU recall by fault;
- a cross-dataset table;
- dataset facts and the evaluation protocol;
- run and model provenance.

Labels are marked real or proxy, and datasets are never pooled into fleet statistics. The existing
dashboards are unchanged apart from the permission checks.

## 17. IEEE paper location

`research/ieee_paper/main.tex`, with the compiled `main.pdf`. The file uses `IEEEtran.cls`, the IEEE
conference class from TeX Live. The earlier, separate paper in `docs/paper/` is untouched.

## 18. IEEE PDF page count

**6 pages** (checked with `pdfinfo`), including figures, tables and references. The final compile had no
LaTeX errors, undefined citations or overfull boxes. All pages were rendered and inspected.

## 19. Reference verification status

All 20 entries were verified:
- 15 with a DOI against the Crossref API;
- PRONOSTIA via HAL (hal-00719503);
- RAG via papers.nips.cc, which gives no page numbers, so none are cited;
- Adam via arXiv:1412.6980;
- the IMS, CWRU and LangGraph sources against their sites.

Crossref corrected the SBERT pages to 3980–3990; the old paper had them wrong.

## 20. Test results (final run)

- **pytest:** 225 passed. This includes 18 + 1 auth tests, 12 generalization tests and the browser
  wrapper; it needs `PLAYWRIGHT_CHROMIUM_PATH=/opt/pw-browsers/chromium` in this container.
- **Playwright:** 31 tests plus setup and teardown passed (33).
- **Static checks:** `tsc --noEmit` and `eslint` are clean.
- **Database:** migration up/down/up OK; no test users left.
- **Artifacts:** checkpoint and scaler SHA-256 unchanged.

## 21. Git commit history

```
c34ce29 docs(research): add six-page IEEE paper on the cross-dataset study
af70b91 feat(dashboard): add dataset generalization views
eb423dd feat(ml): add cross-dataset evaluation pipeline and v1 results
6d98e0a feat(data): add multi-dataset bearing loaders and feature tables
c8fbf33 test(auth): add authentication and permission tests
17c80ce feat(auth): implement secure authentication and RBAC
```

A final `docs:` commit adds this report, the development log and the README sections.

## 22. Known limitations

- **Labels:** IMS and FEMTO use proxy labels. CWRU faults are artificial and stationary, with no lead
  time.
- **CWRU sampling rate:** the normal baseline's rate is undocumented. Both readings were run, and the
  conclusions hold under each.
- **FEMTO:**
  - The mirror's licence is unknown. Check the terms with FEMTO-ST before publishing.
  - Each condition has only 2 learning bearings.
  - Under the 48 kHz reading, a CWRU validation load has only 29–59 windows. Some S4 models stopped
    early at epoch 1.
- **RAG:** the figures in the paper are existing results measured with the hashed-projection fallback
  embedder, because `huggingface.co` is blocked here.
- **Paper:** the author block is a placeholder, and the paper has not been peer-reviewed or submitted.
- **Auth:**
  - No multi-factor authentication or password-reset e-mail.
  - The throttle is in-process (not shared across API workers).
  - The ephemeral signing key, used when `AUTOINFRA_JWT_SECRET` is unset, invalidates tokens on restart.
- **Landing page:** its live panels now show "Sign in" for anonymous visitors. The cited lead-time
  result stays public.

## 23. Failed experiments

- None failed to run.
- The first v1 run was stopped deliberately to add the IMS-3 readme-period variant, and its partial
  output was deleted before any result was used.
- **Negative results** (reported, not hidden): IMS-3 within the readme period (no separability) and FEMTO
  (no usable operating point).

## 24. Remaining work

1. Fill in the paper's authors, and decide whether to report the FEMTO results publicly (licence).
2. Optional: re-measure RAG with the sentence-transformer model on a machine that can download it.
3. Optional: a healthy-data budget study for target scaling, and drift-aware threshold selection.
4. Optional: shared login throttling (for example via PostgreSQL or Redis) for multi-worker deployments.
5. Review and merge, when the user decides. **Not done here**, by instruction: no merge into the original
   branch and no PR.

## 25. Exact commands to run the updated project

Set `AUTOINFRA_JWT_SECRET` in `.env` before starting. Apply the database migrations:

```bash
.venv/bin/alembic upgrade head
```

Create the first administrator (prompts for the password):

```bash
.venv/bin/python -m auth.bootstrap_admin --email you@example.com --name "Your Name"
```

Start the API and the web app, then sign in at http://localhost:3000/login:

```bash
.venv/bin/python scripts/run_app.py
```

Run the backend tests:

```bash
PLAYWRIGHT_CHROMIUM_PATH=/opt/pw-browsers/chromium .venv/bin/python -m pytest -q
```

Run the browser tests:

```bash
cd web && PLAYWRIGHT_CHROMIUM_PATH=/opt/pw-browsers/chromium npx playwright test --trace off
```

To repeat the generalization study, first download the raw data (into the gitignored `data/raw/`):

```bash
.venv/bin/python -m scripts.fetch_datasets --dataset all
```

Build the feature tables:

```bash
.venv/bin/python -m ml.generalization.extract --dataset all
```

Run the experiments under a new version name:

```bash
.venv/bin/python -m ml.generalization.run --version v2
```

Summarize the run:

```bash
.venv/bin/python -m ml.generalization.summarize --version v2
```

Rebuild the paper's figures and tables:

```bash
.venv/bin/python research/ieee_paper/make_figures.py --version v2
```

Compile the paper:

```bash
cd research/ieee_paper && pdflatex main && bibtex main && pdflatex main && pdflatex main
```
