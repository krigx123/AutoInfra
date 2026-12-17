# Deploying AutoInfra with Docker and Render

This guide covers running the whole application in Docker on one machine (Docker Compose) and
deploying it to [Render](https://render.com) from `render.yaml`.

## 1. Architecture

```
browser ──HTTPS──▶ web (Next.js 15, port 3000 / Render $PORT)
                     │  /api/*  is forwarded server-side (Next.js rewrite)
                     ▼
                   backend (FastAPI + Uvicorn, port 8000 / Render $PORT)
                     │  SQLAlchemy / psycopg2
                     ▼
                   PostgreSQL 16 (private: Docker network or Render internal URL)
```

- The browser only ever talks to the web service. It calls `/api/...`; Next.js forwards that to
  `AUTOINFRA_API_URL` (Compose: `http://backend:8000`; Render: `http://<api hostport>` on the private network).
  CORS is therefore not involved, and the session cookie stays first-party.
- The API is not meant to be reached directly from the internet. On Render it has an `onrender.com` URL
  like every web service, but the app never uses it; `/health` there is handy for monitoring.
- PostgreSQL is never published: in Compose it has no `ports:` entry, on Render `ipAllowList: []`.

### What runs where

| Piece | Image | Notes |
|---|---|---|
| Web | `web/Dockerfile` (node:20-bookworm-slim, Next.js standalone, ~400 MB) | Runs as user `node`. |
| API | `Dockerfile.backend` (python:3.13-slim, ~3.1 GB, 750 MB compressed) | Runs as user `app` (uid 10001). |
| Database | `postgres:16-alpine` (Compose) / Render PostgreSQL 16 | Operational data: assets, telemetry, scores, alarms, notifications, users, uploads, RAG chunk records. |

The API image installs `requirements/runtime.txt` only: PyTorch **CPU** wheel, scikit-learn, pandas,
SciPy, sentence-transformers, FAISS, FastAPI, SQLAlchemy/Alembic, LangGraph and the auth libraries.
PySpark/Hadoop, matplotlib, seaborn, reportlab and pytest are **not** installed: the API never imports
them (they are used by the offline pipeline, figures and tests, which still use `requirements/*.txt`).

### What the image builds for itself

1. **Autoencoder checkpoint.** `outputs/models/*.pt` is not in git. The build runs
   `python -m ml.reproduce_checkpoint`, which retrains the production autoencoder with the committed seed and
   config and **refuses to install it unless it flags exactly the same snapshots as the committed
   predictions** (`flag_agreement = 1.0`). Model, weights, thresholds and scoring are unchanged.
2. **Embedding model.** `sentence-transformers/all-MiniLM-L6-v2` is downloaded into the image (`HF_HOME=/opt/hf`)
   and the container runs with `HF_HUB_OFFLINE=1`, so start-up never depends on Hugging Face. If the
   download fails during the build, the build continues and logs it; manual search then uses the built-in
   hashed-projection encoder (lower quality).
3. **Manual index.** `python -m rag.ingest_docs --no-db` rebuilds `outputs/faiss_index/` with that encoder,
   so the index always matches the query encoder.

### What happens on every API start (`deploy/backend_start.py`)

Each step is idempotent, so restarts and redeploys are safe:

1. Wait (up to 3 min) for PostgreSQL.
2. `alembic upgrade head`. On a **brand-new** database one known quirk is handled without editing any
   migration: the baseline revision `5b69dc8cb7c6` applies `database/schema/schema.sql`, which already
   contains the auth tables that `f4a9c2d71e08` would create. The script upgrades to `e2b8d4a61c35`,
   checks that all auth tables exist, stamps `f4a9c2d71e08`, then upgrades to head. Existing databases go
   straight to `upgrade head`. Nothing is ever dropped.
3. Load the IMS fleet (the committed processed features and anomaly scores), seed the industrial
   demonstration plant and back-fill notifications. Existing rows are skipped.
4. Register the manual chunks in PostgreSQL (and rebuild the FAISS index first if it was built with a
   different encoder).
5. Create the first administrator if `AUTOINFRA_ADMIN_EMAIL`, `AUTOINFRA_ADMIN_NAME` and
   `AUTOINFRA_BOOTSTRAP_PASSWORD` are all set **and no administrator exists yet**.
6. Start Uvicorn on `0.0.0.0:$PORT` with proxy headers trusted (needed for Secure cookies behind Render's TLS).

## 2. Running locally with Docker Compose

Prerequisites: Docker Engine 24+ with the Compose plugin (Docker Desktop on Windows/macOS), ~8 GB free disk,
~2 GB free RAM. The first build downloads ~1 GB of Python wheels and takes 5–15 minutes.

```bash
cp deploy/compose.env.example .env.docker
```

Edit `.env.docker`: set `POSTGRES_PASSWORD` and `AUTOINFRA_JWT_SECRET` (both required; generate them with
`python -c "import secrets; print(secrets.token_urlsafe(48))"`). To create the first administrator, also set
`AUTOINFRA_ADMIN_EMAIL`, `AUTOINFRA_ADMIN_NAME` and `AUTOINFRA_BOOTSTRAP_PASSWORD` (at least 12 characters,
must not contain your name or e-mail); you can blank the password again after the first start.
`.env.docker` is git-ignored.

| Task | Command |
|---|---|
| Build and start | `docker compose --env-file .env.docker up --build` (add `-d` to run in the background) |
| Open the app | http://localhost:3000 (change with `WEB_PORT`) |
| Stop (data kept) | `docker compose --env-file .env.docker down` |
| Logs | `docker compose --env-file .env.docker logs -f backend` (or `web`, `db`) |
| Restart one service | `docker compose --env-file .env.docker restart backend` |
| Rebuild images only | `docker compose --env-file .env.docker build` |
| Status / health | `docker compose --env-file .env.docker ps` |
| Run migrations by hand | `docker compose --env-file .env.docker exec backend alembic upgrade head` |
| Migration status | `docker compose --env-file .env.docker exec backend alembic current` |
| Create an administrator later | `docker compose --env-file .env.docker exec -e AUTOINFRA_BOOTSTRAP_PASSWORD='…' backend python -m auth.bootstrap_admin --email you@example.com --name "Your Name"` |
| Database shell | `docker compose --env-file .env.docker exec db psql -U autoinfra autoinfra` |

Do **not** use `docker compose down -v` as a normal stop: `-v` deletes the `pgdata` volume, i.e. every user,
alarm, upload and sign-off.

Volumes: `pgdata` (database), `runs_generalization`, `runs_validation`, `jobs` (evaluation runs started from
the app). Back up the database with
`docker compose --env-file .env.docker exec db pg_dump -U autoinfra autoinfra > autoinfra.sql`.

## 3. Deploying to Render

### Cost (Render list prices, checked against the plans chosen in `render.yaml`)

| Resource | Plan | RAM | Approx. cost |
|---|---|---|---|
| `autoinfra-api` | Standard | 2 GB, 1 CPU | ~USD 25 / month |
| `autoinfra-web` | Starter | 512 MB | ~USD 7 / month |
| `autoinfra-db` | Basic-256mb, 1 GB storage | 256 MB | ~USD 6 / month |
| **Total** | | | **~USD 38 / month**, billed per second while the services exist |

Why not the free tier: the API idles at ~0.45 GB and needs headroom for PyTorch and the embedding model
(free/starter have 512 MB, and free services sleep and take minutes to wake with this image); free PostgreSQL
databases expire after 30 days. For a short demo you can drop the web service to Starter (already) and the
API to Starter at your own risk; manual-search indexing or dataset jobs may then run out of memory.

### Steps (Blueprint)

1. Sign in to https://dashboard.render.com and connect GitHub (grant access to `krigx123/AutoInfra`).
2. **New → Blueprint**, pick `krigx123/AutoInfra`, branch `feature/ui-simplification`. Render reads `render.yaml`
   and lists `autoinfra-api`, `autoinfra-web` and `autoinfra-db`.
3. Fill in the values it asks for (all on `autoinfra-api`):

   | Variable | Value |
   |---|---|
   | `AUTOINFRA_ADMIN_EMAIL` | the first administrator's e-mail |
   | `AUTOINFRA_ADMIN_NAME` | their full name |
   | `AUTOINFRA_BOOTSTRAP_PASSWORD` | a strong password (≥ 12 characters, not containing the name or e-mail) |
   | `GEMINI_API_KEY` | optional; leave empty for deterministic answers. If set, also change `AUTOINFRA_AGENT_PROVIDER` to `gemini`. |

   `DATABASE_URL` (internal URL), `AUTOINFRA_JWT_SECRET` (generated) and `AUTOINFRA_API_HOSTPORT` are filled
   in by Render. Nothing secret is stored in git.
4. **Apply**. Render creates the database, then builds both images (API ~10–15 min the first time).
5. Watch `autoinfra-api → Logs`: you should see `database revision: …`, the seeding lines,
   `first administrator: …` and `starting uvicorn`. The health check `/health` turns green.
6. Open the `autoinfra-web` URL (`https://autoinfra-web-xxxx.onrender.com`) and sign in with the administrator.
7. After the first successful sign-in, delete `AUTOINFRA_BOOTSTRAP_PASSWORD` from the API's environment
   (the account stays; the step is skipped whenever an administrator exists). Create other users from
   **Administration → Users**.

If you create the services by hand instead of the Blueprint, use exactly the settings in `render.yaml`:
Docker runtime, root directory = repository root, Dockerfile `./Dockerfile.backend` / `./web/Dockerfile`,
health checks `/health` / `/login`, and on the web service `AUTOINFRA_API_URL=http://<api internal hostname>:10000`
(from the API's **Connect → Internal** tab).

### Verifying a deployment

- `https://<api>.onrender.com/health` → `{"status":"ok","database":{"ok":true,…},"rag":{…}}` (check `rag.embedding_engine` reads `sentence-transformers:…`).
- Web: sign in → **Overview** → **Machines** (pick BRG-03) → **Alerts & Diagnosis** (select an alert: Summary,
  Evidence & Trend, Risk Assessment, ISO) → **Maintenance → Incident Reports** → **Manuals & Procedures**
  (answers carry `[manual p.N]` citations) → **Model Evaluation**.

## 4. Storage and its limits

| Data | Where | Survives a redeploy? |
|---|---|---|
| Users, sessions, assets, telemetry, scores, alarms, notifications, sign-offs, uploaded CSVs, RAG chunk records | PostgreSQL | **Yes** |
| Autoencoder checkpoint, FAISS index, embedding model | Built into the API image | Rebuilt identically on every deploy |
| Manual PDFs, committed evaluation results (`outputs/generalization`, `outputs/validation`, `outputs/benchmark` …) | In the image (from git) | Yes (from git) |
| Evaluation runs/jobs **started from the app** (`outputs/generalization/runs`, `…/jobs`, `outputs/validation/runs`) | Container filesystem on Render; Docker volumes in Compose | Compose: yes. Render: **no**, lost on redeploy or restart |

- Uploads go to PostgreSQL, not to disk, so nothing else needs a persistent disk.
- Running new generalisation jobs needs the raw public datasets under `data/raw/` (not in git, several GB).
  The deployed app shows the committed results and can start jobs only for datasets present in the image.
  To keep app-started runs on Render, attach a Render Disk to the API and point it at a new directory — not at
  `outputs/…` itself, which would hide the committed results.
- Backups: Render PostgreSQL paid plans include daily backups / point-in-time recovery; you can also run
  `pg_dump` with the **external** connection string from your machine after temporarily allowing your IP.

## 5. Security notes

- Secrets only come from the environment: `AUTOINFRA_JWT_SECRET` (≥ 32 chars, generated on Render),
  `DATABASE_URL`, `GEMINI_API_KEY`, the bootstrap password. None are in `render.yaml` or in git
  (`.env`, `.env.docker` are git-ignored and excluded from the Docker build context).
- No default administrator and no hard-coded password: the first administrator is created only from values
  you supply, and only when none exists.
- Cookies: `autoinfra_session` is HttpOnly, SameSite=Lax and, on Render (`AUTOINFRA_COOKIE_SECURE=1`), Secure.
- Uploads are limited to 8 MB (`MAX_UPLOAD_BYTES`). Uvicorn runs without `--reload` or debug; unhandled errors
  return a generic 500.
- Both containers run as non-root users.

## 6. Known limitations

- The API image is large (~3.1 GB) because of PyTorch; the first Render build takes 10–15 minutes.
- Manual-search answers are deterministic (evidence-grounded templates) unless an LLM key is configured.
- App-started evaluation runs are not persistent on Render without a disk (see §4); raw datasets are not shipped.
- A cold start (new deploy) takes ~1–2 minutes before `/health` is green: migrations, seeding, manual sync.
