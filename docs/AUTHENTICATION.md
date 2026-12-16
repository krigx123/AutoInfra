# Authentication and role-based access control

AutoInfra has three roles: **Administrator**, **Engineer** and **Technician**. The API enforces every
permission; the web app only hides what a role cannot use. Code: [`auth/`](../auth/),
migration `f4a9c2d71e08`, tests [`tests/test_auth.py`](../tests/test_auth.py) and
[`web/tests/auth.spec.ts`](../web/tests/auth.spec.ts).

## Setup

1. Apply the migration (adds `users`, `user_asset_assignments`, `revoked_tokens`, `app_settings` and a
   nullable `maintenance_records.performed_by`; no existing table or row changes):

   ```bash
   .venv/bin/alembic upgrade head
   ```

2. Set a signing key in `.env` (never commit it). Without one, each API process makes a random key and
   everyone is signed out when it restarts.

   ```bash
   python -c "import secrets; print('AUTOINFRA_JWT_SECRET=' + secrets.token_urlsafe(48))" >> .env
   ```

3. Create the first administrator on the server. There is no public registration and no default
   password; the password is asked twice with a hidden prompt.

   ```bash
   .venv/bin/python -m auth.bootstrap_admin --email ops.lead@example.com --name "Ops Lead"
   ```

   For unattended setup, set `AUTOINFRA_BOOTSTRAP_PASSWORD` in the environment of that one command
   (not as an argument, so it stays out of shell history and the process list). The command refuses to
   run once an active administrator exists; `--allow-additional` is for recovering a locked-out
   installation by someone with shell and database access.

4. Sign in at `/login`. The administrator creates the other accounts on **Administer → Users**, sets
   their first password and hands it over in person or by another secure channel. Technicians are
   assigned bearings there too.

## Passwords and sessions

| Aspect | Implementation |
|---|---|
| Hashing | Argon2id (`argon2-cffi` defaults: t=3, m=64 MiB, p=4), rehashed on sign-in if parameters change |
| Policy | 12 to 128 characters, at least one letter and one digit, at least 6 distinct characters, not a listed common password, not containing the email name or a part of the full name |
| Unknown email | Verified against a dummy hash, so it takes as long as a wrong password; same message |
| Brute force | 5 failed sign-ins per email (20 per client address) in 15 minutes, then `429` with `Retry-After` (in memory, per API process) |
| Token | HS256 JWT, `iss`/`aud`/`exp`/`iat`/`jti`/`ver` required, algorithm pinned; 60 min (`AUTOINFRA_TOKEN_TTL_MIN`) |
| Transport | Returned in the JSON body for API clients (`Authorization: Bearer`), and set as an `HttpOnly`, `SameSite=Lax` cookie for the web app; `Secure` whenever the request arrived over HTTPS (`AUTOINFRA_COOKIE_SECURE=1` forces it) |
| CSRF | A cookie-authenticated `POST/PUT/PATCH/DELETE` must carry `X-Requested-With: AutoInfra`; other sites cannot add it without a CORS preflight, which is not granted with credentials |
| Sign out | `POST /auth/logout` records the token id in `revoked_tokens`; the token is refused at once |
| Refresh | `POST /auth/refresh` swaps a valid token for a new one and revokes the old; allowed up to `AUTOINFRA_SESSION_MAX_H` (12 h) after sign-in |
| Revocation on change | Deactivation, role change and password change increment the user's `token_version`; every older token is refused |
| Every request | Re-reads the user from PostgreSQL, so role and status changes apply immediately |
| Hashes | Never returned by any route (tested) |
| Safeguards | An administrator cannot deactivate or demote themselves, and the last active administrator cannot be removed |

## Permission matrix

Source of truth: [`auth/permissions.py`](../auth/permissions.py). `GET /auth/permissions` returns it.

| Permission | What it covers (routes) | Admin | Engineer | Technician |
|---|---|:-:|:-:|:-:|
| `fleet:read` | `/fleet`, `/machine`, `/assets` | ✓ | ✓ | assigned bearings |
| `telemetry:read` | `/bearings/{id}/series`, `/bearings/{id}/snapshots/{ts}` | ✓ | ✓ | assigned |
| `anomalies:read` | `/anomalies`, `/assets/{id}/history` | ✓ | ✓ | assigned |
| `risk:read` | `/risk/{id}`, `/risk/{id}/trend`, `/forecast/{id}` | ✓ | ✓ | assigned |
| `recommendations:read` | `POST /diagnose` (report shown, not stored) | ✓ | ✓ | assigned |
| `reports:read` | `/reports`, `/reports/{id}`, `/reports/render` | ✓ | ✓ | assigned |
| `reports:generate` | `/generate-report`, `/diagnose` with `save=true` | ✓ | ✓ | |
| `rag:search` | `/evidence`, `/ask` (manual search) | ✓ | ✓ | |
| `iso:use` | `/iso/estimate`, `/iso/check`, `/iso/{id}/timeline` | ✓ | ✓ | |
| `compliance:run` | `/compliance-check` | ✓ | ✓ | |
| `model:score` | `/detect-anomaly` | ✓ | ✓ | |
| `maintenance:write` | `POST /signoff` (records the signed-in user in `performed_by`) | ✓ | ✓ | assigned |
| `notifications:read` | `/notifications` | ✓ | ✓ | assigned |
| `notifications:acknowledge` | acknowledge an alert | ✓ | ✓ | assigned |
| `notifications:manage` | snooze, resolve, reopen, `/notifications/rebuild` | ✓ | ✓ | |
| `ingest:write` | `/ingest/raw`, `/ingest/features`, `/ingest/batches` | ✓ | ✓ | |
| `evaluation:read` | dataset generalization results (`/datasets/*`) | ✓ | ✓ | |
| `users:manage` | `/admin/users*` | ✓ | | |
| `settings:manage` | `/admin/settings*` | ✓ | | |

Public: `GET /health` (service status only) and `GET /evaluation/lead-time` (a published evaluation
figure cited on the landing page; no plant data). The landing page shows its live panels only to a
signed-in user. A test fails if any other route is added without a permission check.

"Assigned" means a technician sees and acts on only the bearings an administrator assigned to them:
lists are filtered (fleet figures are recomputed from the assigned bearings alone), a direct request
for another bearing answers `403`, and a stored report or alert of another bearing answers `404`.

**Interpretation choices.** The brief lists "maintenance recommendations" for technicians but
"run diagnostic reports" for engineers. Technicians can therefore open the incident report for an
assigned bearing (its recommendations and checklist) and sign it off, but cannot store reports, search
the manuals directly or use the ISO tools. Administrators hold every permission ("access all").

## Application settings

`/admin/settings` (page **Administer → Settings**) accepts only these keys, each validated:

| Key | Type | Effect |
|---|---|---|
| `notification_webhook_paused` | bool | Pauses delivery of new P1/P2 alerts to `AUTOINFRA_NOTIFY_WEBHOOK`; alerts still appear in the app |
| `default_dataset` | string | Dataset preselected on the dataset generalization page |

## Status codes

`401` no, expired, revoked or superseded session; `403` signed in but the role (or assignment) does not
allow it, or the account is deactivated, or a cookie change without the CSRF header; `404` a stored
report or notification the user may not see; `409` duplicate email; `422` invalid input or password
policy; `429` too many failed sign-ins.

## Tests

* `tests/test_auth.py` (18 tests, real sign-in, PostgreSQL): hashing and policy, token expiry,
  tampering, forged and `alg=none` tokens, valid and invalid logins per role, throttling, 401 on every
  protected route, a route audit, the permission matrix, technician and engineer restrictions and
  scoping, sign-off attribution, alert acknowledgement, the admin lifecycle (create, duplicate, weak
  password, role change, deactivate, reactivate, reset), self-lockout guards, settings, logout
  revocation, cookie flags, the CSRF guard, refresh, password change and the bootstrap command.
* `web/tests/auth.spec.ts` (10 tests, Playwright): redirect to sign-in and back, wrong password,
  no open redirect, API refuses without a session, technician navigation, access-denied pages and
  bearing picker, engineer restrictions, an administrator creating an account that then signs in,
  and sign-out revoking the token server-side.
* Existing tests run as a real administrator account created for the session (`tests/conftest.py`).
