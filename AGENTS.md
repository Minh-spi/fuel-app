# Fuel App — Codex project guide

## Product and architecture

Personal multi-vehicle fuel log. Preserve accurate historical entries and prioritize phone usability. Python 3.12/Flask serves JSON APIs and static HTML/CSS/vanilla JavaScript. PostgreSQL on Supabase is accessed directly with psycopg in short transactions; Supabase Auth identifies users. Vercel runs `app.py` as a Python Function and serves `public/` assets. OCR uses Tesseract.js in the browser.

## Project map

- `app.py`: Flask routes, auth gate, serialization and error responses.
- `backend/`: database connection/configuration, Auth client, serialization and fuel/price services.
- `public/`: responsive frontend and browser OCR.
- `migrations/`: ordered PostgreSQL schema migrations; do not edit applied migrations.
- `scripts/`: explicit local setup, migration, diagnostics and price-history import tools.
- `tests/`: currently safe unit tests; no database integration suite.
- `README.md`, `DATABASE.md`, `CONFIGURATION.md`, `DEPLOYMENT.md`, `ROADMAP.md`, `AUDIT.md`: project documentation.

## Windows development

From `D:\fuel-app`:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm.cmd ci
npm.cmd run setup:ocr
.venv\Scripts\python.exe server.py
```

The app listens on `http://127.0.0.1:8000`. Configure local values in the ignored `.env.local` as described by `CONFIGURATION.md`. Never print or commit secret values.

## Verification

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m py_compile app.py backend\*.py
node --check public\app.js
npm.cmd ls --depth=0
git diff --check
```

Only claim checks that were actually run. Current tests do not verify SQL behavior against PostgreSQL or the browser UI end to end.

## Engineering and business rules

- Keep existing Flask/vanilla JS architecture unless a concrete requirement justifies a change. Keep mobile behavior and avoid unrelated UI changes.
- Validate at backend boundaries; do not trust frontend ownership or computed fields. Keep changes small and avoid duplicating business rules.
- ODO is per vehicle. First recorded log is baseline; never infer distance before it or fill missing ODO. On add/edit/delete, maintain chronological nondecreasing ODO.
- A refueling log snapshots its fuel type, price, liters and zone. Later market-price changes must not rewrite old logs. Keep stored price on edit unless the user explicitly chooses a new one. Distinguish automatic and manual prices and observed/fetched time from effective time.
- Fuel bought is not fuel consumed. Do not claim exact consumption until a suitable full-tank data model and method exist. `tank_capacity_liters` is not a consumption estimate.
- Check authorization and ownership in Flask for each personal record. Shared market reference prices are distinct from user-owned manual prices.

## Database and delivery safety

- Never use production data for tests that write. No PostgreSQL integration tests currently exist; do not reintroduce tests that truncate/reset a database.
- Preserve existing records. Never reset production, modify an applied migration, or run migrations against production without explicit user approval. Add a new ordered migration for schema changes; migrations run explicitly, never at app startup.
- Before completing database-related work, compare every SQL table/column/privilege used by the changed code with migrations and runtime grants. Ensure `schema_migrations` records every source migration in order.
- Before a deployment that changes DB-dependent code, run `.venv\Scripts\python.exe scripts/check_database.py` against the intended environment. It must exit 0 and report the expected migration set, required tables/columns, indexes, primary/foreign/check constraints, sequences, fuel catalog and runtime grants. If not ready, report the exact missing items; do not auto-migrate or deploy around the failure. Apply migrations explicitly with `scripts/migrate.py --project-ref <ref>` only after user approval for the target database.
- Keep `SMTP_SETUP.md` and `CONFIGURATION.md` aligned with Supabase OTP expiry/template settings. If the Confirm signup template says five minutes, Supabase Email OTP expiration and `AUTH_OTP_TTL_SECONDS` must both be 300.
- Authentication requests must go through Flask `/api/auth/*`; browser code must not call Supabase Auth endpoints directly. Keep Supabase Auth as the identity/password/OTP authority, never persist OTPs or passwords in PostgreSQL, and never grant roles from client-provided metadata.
- OTP expiry displayed by the UI must match Supabase Auth's configured email OTP expiry and `AUTH_OTP_TTL_SECONDS`. Test registration/OTP only with mocked Auth or a disposable Supabase project and an address controlled by the user; never send test mail to unrelated people.
- Keep user-facing infrastructure errors generic. Server logs may include a request ID, safe error category and SQLSTATE, but never SQL parameters, credentials, passwords, OTPs, access/refresh tokens or raw Auth responses.
- `scripts/setup_database.py` is for explicit setup; never run it as an app startup hook. Require `--project-ref` and verify it matches `SUPABASE_URL`, `MIGRATION_DATABASE_URL` and `DATABASE_URL` before any connection. This protects against stale `.env.local` values when a Supabase project is replaced. Do not use production as a test database.
- Keep `.env.example` tracked and free of secrets; `.env.local` stays ignored. Database setup is one explicit `scripts/setup_database.py --project-ref <ref>` command after local variables point to the intended new project. Setup applies ordered migrations, provisions least-privilege runtime grants and runs readiness checks without resetting existing data. Do not silently bypass the project-ref guard.
- Do not edit `.env*`, expose credentials, or add secrets to documentation/Git. Do not overwrite user changes.
- Do not commit, push, deploy, or run production data imports without explicit user authorization. Never use `git reset --hard` or force push.

## Feature workflow

1. Read relevant code, docs and current Git status before changing anything.
2. Confirm data-flow, ownership and historical-data implications; state assumptions.
3. Implement only the requested scope and add/update focused tests that do not use production data.
4. Run appropriate checks and inspect the diff for accidental files, secrets and unrelated changes.
5. Update `ROADMAP.md` for progress; update `AUDIT.md` only when findings change. Report evidence, checks, limits and any action requiring user approval.
