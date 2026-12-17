# Overnight development log: authentication, multi-dataset generalization, IEEE paper

Branch: `feature/auth-dataset-generalization` (protected: `claude/nifty-pasteur-uou547`, `backup/pre-auth-dataset` branch and tag; not touched).
Started 2026-12-16. Times are UTC.

## Phase 0: repository audit and baseline

### Initial state
- Branch `feature/auth-dataset-generalization`, HEAD `d44d4bc` ("Upgrade the technical manuals and RAG knowledge base"),
  same commit as `claude/nifty-pasteur-uou547` and `backup/pre-auth-dataset`. Working tree clean.
- `origin/main` is ahead (`768320d`: audit fixes, `/health` speed-up, SUSTAIN-X pitch). Not merged here.
- Remote: `origin https://github.com/krigx123/AutoInfra`.
- Stack (README): PySpark feature job, PyTorch autoencoder 3-6-2-6-3 (77 params), PostgreSQL 16 + SQLAlchemy 2 + Alembic
  (4 migrations, head `e2b8d4a61c35`), FAISS RAG, LangGraph 6-node workflow, deterministic risk engine,
  FastAPI (`api/main.py`, ~35 routes, **no authentication**), Next.js 15 web app (landing + 10 app pages).
- Dataset: NASA IMS test 2 only, processed features committed in `data/processed/`; raw files not in the repo.
- Model checkpoints (`outputs/models/*.pt`) are gitignored; `ml.reproduce_checkpoint` retrains from seed when missing
  and verifies against the stored predictions.

### Environment
- Python 3.13.18 venv at `.venv` (README targets 3.12+). `download.pytorch.org` is blocked, so torch came from PyPI
  (`2.15.0+cu132`, used on CPU). scikit-learn 1.10.0 installed (artifacts were pickled with 1.9.1: an
  `InconsistentVersionWarning` appears; the checkpoint verification still matches, see below).
- PostgreSQL 16.15 local; role and database `autoinfra` created with a random password stored only in `.env` (gitignored).
- Node 22.23.5; Playwright Chromium at `/opt/pw-browsers/chromium`.
- Network: `huggingface.co` blocked, so the RAG embedder uses its documented hashed-projection fallback (as the
  committed index does). Dataset hosts `engineering.case.edu`, `data.nasa.gov`, `phm-datasets.s3.amazonaws.com`
  and `github.com`, and bibliographic hosts `doi.org`, `api.crossref.org`, `ieeexplore.ieee.org` are blocked.

### Baseline (run in a separate worktree of HEAD, before any change)
Commands: `alembic upgrade head`, `python -m services.db_ingest` (3936 rows inserted), `python -m rag.ingest_docs`,
`python -m ml.reproduce_checkpoint`, `python -m services.notification_service`, then `pytest -q`.
- `ml.reproduce_checkpoint`: retrained SHARED checkpoint from seed; flag agreement 1.0 (538/538), Q99 threshold
  0.5896566 rescored vs 0.5896558 stored. The reproduced `autoencoder_SHARED.pt` has SHA-256 `503a1bc2…9285`, identical to the hash recorded in `outputs/models/checkpoint_verification.json` (bit-for-bit reproduction).
- **Decision:** `rag.ingest_docs` rebuilds the index with 96 chunks because the NASA research PDFs
  (`data/manuals/research/`, gitignored) are absent; the committed index has 398. The committed FAISS index is
  therefore preserved and never rebuilt on this branch.
- **pytest (excluding browser test): 193 passed, 0 failed.** (A first run showed 1 failure in
  `test_rag_knowledge_base.py`; the cause was my setup: `manuals.index`, the gitignored FAISS binary, had been
  written by the 96-chunk rebuild while the committed metadata has 398 chunks. Regenerating the binary from the
  committed `manuals.index.npy` vectors, with no re-embedding, fixed it: 25/25 RAG tests pass.)
- The FAISS binary is regenerated the same way in the main checkout (gitignored file; tracked index files unchanged).
  The DB chunk tables keep the 3 locally available reference documents (syncing the 7 research documents
  whose PDFs are absent broke `test_rag_db_sync`, so that sync was reverted).
- The browser test needs `PLAYWRIGHT_CHROMIUM_PATH=/opt/pw-browsers/chromium` here (the bundled
  Chromium revision differs from the project's Playwright version).
- **Playwright web suite: 18 passed.**

## Phase 1–2: authentication and RBAC

Decisions
- **Architecture:** stateless HS256 JWT access tokens + server-side checks on every request (user re-read from
  PostgreSQL; `token_version` for invalidation on deactivate/role/password change; `revoked_tokens` for logout).
  Chosen over server-side sessions to keep API clients (Bearer) and the web app (httpOnly cookie) on one mechanism.
- **Hashing:** Argon2id via `argon2-cffi` (RFC 9106 defaults). PyJWT for tokens. Both added to `requirements/integration.txt`.
- **Web integration:** Next.js server components read the httpOnly cookie and forward it as `Authorization: Bearer`;
  browser fetches go through the existing `/api` rewrite, which carries the cookie. Middleware redirects
  `/app/*` without a cookie to `/login`; pages call `requirePermission(...)`.
- **CSRF:** custom header `X-Requested-With: AutoInfra` required on cookie-authenticated changes.
- **Policy interpretation:** documented in `docs/AUTHENTICATION.md` (technicians get recommendations for assigned
  bearings but not manual search/ISO/ingest/report storage; admins hold all permissions).
- **Public routes:** `/health` and `/evaluation/lead-time` only. A test audits that every other route has a permission.
- **Identity on records:** sign-off records `performed_by` (new nullable FK) and names the session user; alert
  acknowledgements use the session user's name. Client-supplied names are ignored. This changed one existing
  test (`test_notification_routes_and_actions`), updated accordingly.
- **Existing tests** run with a dependency override that signs in a real, session-scoped admin account.
- **Settings:** two validated keys; `notification_webhook_paused` is wired into `services/notification_service.deliver`.

Migration `f4a9c2d71e08` (additive): applied, downgraded and re-applied on the live database; 3936 anomaly rows intact.

Results
- `tests/test_auth.py`: 18 passed. Full pytest: 211 passed + browser wrapper (1) passed with the Chromium path = 212.
- Playwright: 30 passed (18 original page tests + 10 auth tests + setup + teardown).
- `npx tsc --noEmit` clean, `npx eslint` clean.

## Phase 3: dataset research and acquisition

- **Sources** (details, licences and limitations are in `docs/datasets/README.md`):
  - IMS: `https://data.nasa.gov/docs/legacy/IMS.zip`. The readme ships inside the archive.
  - CWRU: the Bearing Data Center pages. 40 files: 4 normal, plus inner race, ball and outer race @6
    faults at 0.007/0.014/0.021 in, loads 0–3 hp.
  - FEMTO: the GitHub mirror `wkzs111/phm-ieee-2012-data-challenge-dataset`. The FEMTO-ST page is
    defunct, and the mirror's licence is unknown.
- **Network:** NASA S3 `phm-datasets/*` answered AccessDenied, and the first CWRU attempts were blocked
  by the environment. The user approved adding data.nasa.gov, engineering.case.edu, api.crossref.org
  and doi.org. RAR extraction needed `libarchive-tools` (bsdtar).
- **IMS Test 3 discrepancy:** the readme gives 4,448 files ending 2004-04-04; the archive has 6,324 ending
  2004-04-18 (1,876 extra). Both variants are evaluated.
- **CWRU quirks:**
  - The normal-baseline sampling rate is not stated, so both 12 kHz and 48 kHz (decimated) are run.
  - `99.mat` also contains the X098 variables; variables are selected by file id.
  - Files 98 and 99 have no RPM variable, stored as None.
- **Reproducible acquisition:** `scripts/fetch_datasets.py` checks the IMS zip SHA-256, each CWRU file
  against `docs/datasets/cwru_manifest.csv`, and the FEMTO file counts. It is idempotent: re-run on the
  present data, it changed nothing.

## Phase 4: loaders and preprocessing

- **Layout:** `ml/generalization/adapters/{ims,cwru,femto}.py` produce a standard `SignalRecord` in
  `records.py`. `extract.py` builds the feature tables with `services.ingest_service.compute_features`,
  unchanged.
- **Parity:** IMS Test 2 features equal the production `data/processed/*_features.csv` on all 3,936 rows
  (max abs diff 7e-15).
- **Channels:** IMS-1 uses the x channel per bearing; CWRU the DE channel, 2048-sample non-overlapping
  windows at 12 kHz; FEMTO the horizontal channel.
- **Data quality:** no malformed files. Signal-loss rows (RMS < 0.01): 8 (IMS-2), 4 (IMS-3).
- **Committed outputs:** feature tables plus provenance JSON in `outputs/generalization/features/`
  (about 3.3 MB). Raw data stay in the gitignored `data/raw/`.

## Phase 5: experiments

- **Protocol:** `ml/generalization/protocol.py`. IMS per-bearing chronological 30/20/50 (production);
  CWRU leave-one-load-out by recording; FEMTO bearing-level per condition, both orders. A structural
  leakage check runs on every build.
- **Scenarios:** S1 zero-shot (IMS2 GLOBAL scaler, model and τ), S2 target scaling, S3 target Q99
  threshold, S4 retrained with seeds 42–46. Models are trained with the production
  `train_single_model` into the run folder.
- **Run v1:** 17 units, 85 trainings, about 25 min on 4 CPUs. Output in `outputs/generalization/runs/v1/`.
  The production checkpoint, scalers and thresholds have the same SHA-256 before and after.
- **Reproductions:**
  - S2 on IMS-2 reproduces the Phase 6 evaluation exactly (P 0.3846, R 1, FPR 0.1088, AUC 0.9873,
    lead time 56.7 h).
  - `summarize.py` reloads all S4 checkpoints; the seed-42 errors are identical (max deviation 0).
- **Restart:** the first v1 run was stopped and its partial output deleted, to add the IMS-3 readme-period
  variant before any result was used.
- **Tests:** `tests/test_generalization.py` has 12 tests covering adapters on synthetic files, parity,
  leakage, metrics and artifact hashes.

## Phase 6: dashboard

- **API:** `api/datasets_router.py` adds `/datasets` and `/datasets/results`, both requiring
  `evaluation:read`. Results are served exactly as written; the version is validated.
- **Page:** `/app/datasets` shows a dataset picker, scenario metrics with the seed spread, the error
  distribution with threshold, CWRU recall by fault, a cross-dataset table, dataset facts and the
  protocol. Label kind (real or proxy) is stated per dataset.
- **Tests:** an RBAC API test (401 / technician 403 / engineer 200 / bad version 404); Playwright tests
  for the render and for technician access denial.

## Phases 7–8: figures, tables and paper

- **Figures and tables:** `research/ieee_paper/make_figures.py` generates all figures and tables from
  run v1. The colours are the validated categorical slots 1–4.
- **References:** DOI entries checked against Crossref. NeurIPS, PHM and ICLR entries checked by web
  search against papers.nips.cc, HAL and arXiv. The Crossref record shows the old paper's SBERT pages
  were wrong; the correct pages are 3980–3990.
- **Build:** TeX Live (with IEEEtran) was installed with apt. `pdflatex` + `bibtex` give **6 pages**,
  with no errors, undefined references or overfull boxes.
- **Fixes during review:**
  - The `\input` + `\bottomrule` clash was fixed with `\@@input`.
  - Two wide tables and one equation were fixed.
  - Four numeric statements were corrected after checking against `tables/numbers.json`.
  - FEMTO "lead time" was replaced by early/late alarm counts, because zero-shot alarms fire at the
    start of life.

## Phase 9: regression (final)

- `pytest`: **225 passed** (with `PLAYWRIGHT_CHROMIUM_PATH=/opt/pw-browsers/chromium`; includes the
  browser wrapper).
- Playwright: 33 passed (31 app/auth tests plus setup/teardown) after one test-expectation fix.
- `tsc --noEmit` and `eslint` are clean.
- `alembic current` = `f4a9c2d71e08 (head)`. `anomaly_events` = 3,936 rows. No test users are left.
- Production checkpoint SHA-256 is unchanged (`503a1bc2…`).
- Known noise: the RAG embedder tries `huggingface.co`, which the network blocks, and falls back to its
  hashed projection. This behaviour predates this work.

## Phase 10: commits

`17c80ce` auth, `c8fbf33` auth tests, `6d98e0a` data, `eb423dd` ml, `af70b91` dashboard,
`c34ce29` paper, plus the docs commit. All were pushed to `origin/feature/auth-dataset-generalization`.
