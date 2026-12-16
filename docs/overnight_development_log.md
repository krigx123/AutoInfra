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
