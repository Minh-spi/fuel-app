# Fuel App — Authentication, Authorization & User Management Design

Status: design proposal only; written 2026-12-21. No application code, schema or production settings were changed for this document. Any rollout must use a new migration and preserve existing Auth UUIDs and data ownership.

## 1. Current authentication assessment

The current frontend in `public/app.js` calls Supabase Auth REST endpoints for signup, password login, refresh, logout and recovery. It stores the access/refresh token pair in browser `localStorage`; the app attempts refresh at startup. There is no Google flow, username, profile editor, role model, account-status model or admin area.

Flask `app.py` reads a bearer token and calls `backend.auth.current_user`, which asks Supabase Auth for the current identity. It then places the returned Auth UUID in `g.owner_id`. Vehicle queries are scoped by `vehicles.owner_id`; refueling logs are scoped by joining through their vehicle; manual fuel prices have their own nullable `owner_id`. Roles are not checked because only ordinary user routes exist. `auth.current_user` currently does not load an account status or role from PostgreSQL.

Signup passes email/password directly from browser to Supabase and does not create a `profiles` row or persist username/full name/terms acceptance. Registration and login share one form whose mode changes; this matches the reported issue that the login action disappears when signup mode is selected. Recovery currently handles an access token in a URL fragment; actual Supabase email templates, PKCE behavior, redirects and deliverability are external configuration and remain unverified.

Evidence: `public/app.js` around `readSession`, `authCall`, `setAuthMode`, `startApp`, signup/login/recovery handlers and `bootstrap`; `public/index.html` auth form; `backend/auth.py`; `app.py` request gate; migration 003 and owner-scoped queries in `backend/services.py`.

## 2. Gap analysis

| Requirement | Current state | Required work |
| --- | --- | --- |
| Public signup, no approval | Email/password signup exists | Add profile, terms acceptance, username validation and duplicate handling. |
| Email or username + password | Email only | Add a backend-only username-to-email resolution + Supabase password grant. Never return the resolved email separately. |
| Google OAuth | None | Configure Google provider in Supabase; implement PKCE callback and profile completion. |
| Email verification | Supabase is expected to send it | Persist verified state from trusted Auth response; implement clear confirmation result UX and validate email templates/redirect allowlist. |
| Password recovery | Basic request and fragment handler | Support configured Supabase callback/PKCE format, expired links, update result and redirect behavior. |
| Persistent session | Tokens in `localStorage`, refresh on load | Decide remember-me behavior, expiry and storage policy; validate cross-tab logout and locked-account behavior. |
| Personal profile | None | Add `profiles` and profile APIs/UI. |
| User/Admin roles | None | Add `user_roles`, server-side role checks and controlled bootstrap. |
| Admin user and data management | None | Add audited read-only PII/data views and limited account/price actions. |
| Account lock | None | Add server-side status check on every protected API and Supabase session revocation workflow. |
| Rate limiting | No app-level limit found | Set Supabase Auth limits and add controls for username lookup/admin endpoints, plus generic failure responses. |

## 3. Proposed architecture

Keep Flask, PostgreSQL, Supabase Auth, existing static frontend and Vercel. Supabase Auth remains the sole password store and identity provider. Never create a local password hash or treat browser-supplied metadata/role as authority.

1. Supabase Auth authenticates email/password and Google OAuth and owns immutable user UUIDs, credentials, provider identities and email verification.
2. Private `fuel_app.profiles` stores editable application profile fields and account status, keyed by the existing Auth UUID.
3. Private `fuel_app.user_roles` stores server-controlled roles. Missing role means ordinary `user`; only an explicitly provisioned row grants `admin`.
4. Flask validates access tokens with Supabase Auth and loads profile status/role from PostgreSQL. Each protected request checks identity, account state and required role before invoking a service.
5. User data queries keep using the existing UUID owner columns. Admin read-only views join through the selected user's UUID and do not change ownership.
6. Supabase Admin API operations (lock/revoke, reset email, user listing if needed) run only on the server. Proposed secret `SUPABASE_SERVICE_ROLE_KEY` is stored only in Vercel server environment and local secret config; it is never returned by `/api/config` or sent to the browser. A separate service object should keep this capability away from normal routes.
7. Audit records capture actor UUID, action, target type/UUID, timestamp and minimal structured metadata. Do not write passwords, tokens, full request bodies or unnecessary sensitive values.

Username login must not have a public username-availability/email-lookup endpoint. A login request submits one identifier and password to Flask. Flask normalizes and resolves a username internally, calls Supabase Auth password grant, and returns tokens only on successful authentication. Unknown username and wrong password receive the same public error. Email identifiers go through the same server path. Apply request size limits, rate controls and no-store responses.

## 4. User flows

### Email registration

1. Always-visible login and registration choices open distinct, reversible screens; registration cannot remove the login route.
2. Browser sends full name, username, email, password, confirmation and accepted policy version to `POST /api/auth/register`.
3. Flask validates fields, password equality, username policy/reserved names and consent; it does not log the password. PostgreSQL enforces case-insensitive uniqueness.
4. Flask calls Supabase Auth signup using the submitted credentials and public Auth key. On returned Auth UUID, it creates/updates the profile idempotently. If DB persistence fails after Auth signup, return a safe retryable error and support reconciliation; never create a second Auth user silently.
5. Supabase sends verification email. Until email is verified, protected APIs and admin are unavailable. Confirmation redirect displays success/failure and a clear sign-in action.

### Email/password login

One identifier field accepts email or username, plus password, show/hide, remember-me, recovery and Google actions. Flask resolves username internally; both paths call Supabase Auth. After success, frontend stores session according to the agreed remember policy and loads profile. Locked/unverified state is enforced server-side even if a session token exists.

### Google login and identity linking

Use Supabase OAuth authorization-code/PKCE flow with the production/local redirect allowlist. Google identity creation and linking are handled by Supabase. Do not link accounts solely because unverified email strings match. If the Auth user lacks username, route to an authenticated username-completion screen before normal app use. For an already existing email account, require an authenticated linking flow or provider proof accepted by Supabase; never merge by client-provided email. A Google-authenticated user can set a password through Supabase's supported authenticated password update flow after verifying control of the account.

### Password recovery

Request a reset through Supabase with the exact local/production redirect. Callback validates Supabase-issued PKCE/code or token format and establishes a temporary recovery session. Show a dedicated new-password/confirmation page; display generic request acknowledgement, useful expired-link state and success. Password changes remain in Supabase Auth.

### Admin and account lock

Admin signs in through the same Auth flow and passes a server-side role check. Users module supports search/profile view, lock/unlock and a reset-email request. Vehicle/refueling-log detail is read-only in v1. Each sensitive view/action writes an audit event. Lock transition is committed first, then revoke Supabase sessions via the server-only Admin API; regardless of revocation timing, every protected API checks `profiles.status`, so the old access token is rejected immediately after lock commit. Protect the final active admin from lock/demotion/deletion.

## 5. Proposed schema

Keep schema `fuel_app`; use `auth.users.id` UUID as the primary key and do not recreate or transform current UUIDs. Tables are private, not added to Supabase exposed schemas. Existing `vehicles.owner_id` and manual `fuel_prices.owner_id` remain unchanged; logs remain owned through `vehicle_id`. Add FKs from existing owner columns to Auth only after an inventory and orphan check, using a non-destructive migration and an agreed `ON DELETE` policy (recommended `RESTRICT`/soft-delete rather than cascading user deletion).

### `fuel_app.profiles`

| Column | Proposed definition / purpose |
| --- | --- |
| `user_id` | UUID PK, FK to `auth.users(id)`; same existing account UUID. |
| `username` | `VARCHAR(30) NOT NULL`; normalize to lowercase at the API boundary; constraint `^[a-z0-9._]{4,30}$`; unique index on `lower(username)`. |
| `full_name` | `VARCHAR(120) NOT NULL`; display name, independent of username. |
| `status` | `active` or `locked`; server-managed, default active. Verification remains sourced from Supabase Auth, not copied from client metadata. |
| `terms_accepted_at` | `TIMESTAMPTZ NOT NULL`; evidence of consent. |
| `terms_version`, `privacy_version` | `TEXT NOT NULL`; exact policy versions accepted. |
| timestamps | `created_at`, `updated_at` `TIMESTAMPTZ`. |

Reserved usernames should be represented by a protected `fuel_app.reserved_usernames` table (lowercase primary key) or a fixed server-side list mirrored by a database trigger/function. A CHECK constraint cannot safely query a separate table. Reserve route/system words such as admin, api, auth, support, root and system. Define final list before migration. Username updates, if allowed, must be audited and rate limited.

### `fuel_app.user_roles`

`user_id UUID REFERENCES auth.users(id) ON DELETE RESTRICT`, `role TEXT CHECK(role IN ('user','admin'))`, `granted_by UUID NULL REFERENCES auth.users(id)`, `created_at TIMESTAMPTZ`, optional reason. Primary key `(user_id, role)`. The server treats absence as user and reads roles only from this table. No role is accepted from signup payload, JWT user-editable metadata or frontend.

### `fuel_app.audit_logs`

Append-oriented table: identity `id`, nullable `actor_user_id` (retain event if an account is later removed), `action`, `target_type`, nullable `target_id`, `occurred_at`, minimal JSONB `metadata`, and request correlation ID. Index `(occurred_at DESC)`, `(actor_user_id, occurred_at DESC)`, `(target_type, target_id, occurred_at DESC)`. Deny update/delete to runtime role where feasible; retention and export policy must be decided. For PII views, log a `user.pii_view` event with target UUID and viewed section; avoid recording row contents.

### Supporting considerations

- `reserved_usernames` is recommended as a small protected table if administrators need to manage reserved names; otherwise use a DB function/trigger plus application list with consistency tests.
- Rate-limit storage may be a separate short-retention table or a managed edge limit. Do not add it to permanent audit events by default.
- Account lock status in `profiles` is authoritative for application access; Auth provider state/email verification stays with Supabase Auth.
- Profile creation must be idempotent and backfillable for existing users. Existing vehicles/prices keep their UUID ownership with no reassignment.

## 6. Proposed API endpoints

All routes are Flask endpoints. Public routes have explicit rate limits, generic errors and no-store responses. Protected routes validate Supabase token, user status and role server-side.

| Endpoint | Access | Purpose |
| --- | --- | --- |
| `POST /api/auth/register` | Public, throttled | Validate consent/profile fields, call Supabase signup, create profile safely. |
| `POST /api/auth/login` | Public, throttled | Accept email-or-username + password; proxy password grant; never return username-resolved email. |
| `GET /api/auth/google/start` or frontend Supabase OAuth start | Public | Begin Supabase Google PKCE flow; exact choice depends on callback implementation. |
| `GET /api/auth/callback` | Public callback | Complete/validate OAuth or confirmation callback and route to success/profile completion. |
| `POST /api/auth/recovery` | Public, throttled | Request reset; generic acknowledgement. |
| `POST /api/auth/password` | Authenticated recovery session | Change password through Supabase Auth. |
| `POST /api/auth/logout` | Authenticated | Revoke/sign out and clear client session. |
| `GET /api/me` | Authenticated active user | Return safe profile and server-derived roles. |
| `PATCH /api/me/profile` | Authenticated active user | Update full name and permitted profile fields. |
| `PUT /api/me/username` | Authenticated active user | Claim/replace username using DB uniqueness; audit change. |
| `GET /api/admin/overview` | Admin | Aggregate counts and safe system health. |
| `GET /api/admin/users` | Admin | Paginated/searchable user list; no password/token data. |
| `GET /api/admin/users/<uuid>` | Admin | Profile, role/status, verification summary from trusted source. |
| `GET /api/admin/users/<uuid>/vehicles` | Admin, audited | Read-only user vehicle details. |
| `GET /api/admin/users/<uuid>/refueling-logs` | Admin, audited | Read-only paginated fuel history. |
| `POST /api/admin/users/<uuid>/lock` | Admin | Lock user, audit, revoke sessions. |
| `POST /api/admin/users/<uuid>/unlock` | Admin | Unlock user, audit. |
| `POST /api/admin/users/<uuid>/password-reset` | Admin | Ask Supabase to send reset email; do not set/view a password. |
| `GET/POST/PATCH /api/admin/fuel-prices` | Admin | View/manage shared prices; preserve personal manual-price ownership and log changes. |
| `GET /api/admin/audit-logs` | Admin | Search audit events; access to this endpoint is itself audited where policy requires. |

`Analytics` and `Settings` admin modules can initially be read-only/placeholder navigation, but must not imply unsupported actions. No delete-user endpoint in v1. Paginate and bound every admin query; avoid returning raw Auth records.

## 7. Permission matrix

| Action | Public/unverified | Active user | Admin | Notes |
| --- | --- | --- | --- | --- |
| Register/sign in/recover | Yes, throttled | Yes | Yes | Supabase Auth owns credentials. |
| Read/update own profile | No | Yes | Yes | Only allowed fields; username unique in DB. |
| Read/write own vehicles/logs | No | Yes | Yes | Owner ID always comes from verified session, never request body. |
| Read shared fuel catalog/prices | No | Yes | Yes | Existing public reference data can be exposed through authenticated app API. |
| Read own manual prices | No | Yes | Yes | Existing ownership rule remains. |
| List/manage users or lock account | No | No | Yes | Server role lookup required; high-impact actions audited. |
| Read another user's vehicle/log detail | No | No | Read-only, audited | No writes to another user's records in v1. |
| Manage shared fuel prices | No | No | Yes | Audit before/after identifiers and effective values, no secrets. |
| Grant/revoke admin | No | No | Bootstrap/operator only in v1 | No self-service role change; confirm governance workflow. |
| Read passwords/tokens/secrets | Never | Never | Never | Not exposed by any API/UI/log. |

## 8. UI screens

- **Auth shell (mobile-first):** persistent, visible `Đăng nhập` and `Tạo tài khoản` choices; shared visual design, but switching does not destroy the other route. Login includes one identifier, password visibility toggle, remember checkbox, forgot-password link and Google button.
- **Registration:** full name, username, email, password, confirm password, explicit terms/privacy checkbox with links and policy versions; inline validation and username conflict message that does not expose private email.
- **Confirmation result:** clear sent/check inbox state; callback screen for confirmed, expired/invalid and already-confirmed links; action to return to login/resend with throttling.
- **Google callback/profile completion:** loading/error/success state; if username missing, require username and full name before normal app access.
- **Recovery request/reset:** generic email acknowledgement; callback screen and new-password/confirm form; visible expired-link recovery route.
- **Profile:** editable full name and username, read-only email/verification status, password setup/change action, session/logout controls. Never show tokens.
- **Admin shell `/admin`:** desktop sidebar and mobile navigation for Overview, Users, Vehicles, Refueling Logs, Fuel Prices, Analytics, Audit Logs, Settings. Backend returns 403 for all non-admin users, regardless of hidden navigation. Users detail shows selected identity/profile, status and read-only vehicle/log tabs. Lock/reset actions require clear confirmation and result feedback.

## 9. Migration plan

No migration is written or run in this phase. Proposed migration is a new `004_user_profiles_roles_audit.sql`, preceded by a verified inventory and explicit review of deployed migration versions.

1. Take a Supabase-managed backup and record row counts/UUID ownership for `vehicles`, `fuel_prices`, `refueling_logs`; inspect existing Auth users and orphan owner UUIDs read-only.
2. Create `profiles`, `user_roles`, `audit_logs` (and optionally reserved names) in private `fuel_app`; add indexes/checks/FKs without rewriting existing owner UUIDs. Prefer `NOT VALID` then validate owner FKs after orphan resolution.
3. Backfill one profile per existing `auth.users.id` without changing UUIDs/ownership. Username cannot safely be inferred; existing users must claim a unique username on next session or use a non-login-required completion flow. Do not infer consent; mark legacy consent with an explicit migration policy, not a fabricated timestamp.
4. Create no admin row automatically. Bootstrap only a UUID explicitly confirmed by the owner via an idempotent local admin provisioning script using migration credentials; add audit event and verify final-admin safeguards.
5. Deploy compatible backend that handles missing profile/role safely, then UI. Keep data routes unavailable to locked/unverified users as policy decides. Run read-only schema check and isolated tests before production cutover.
6. Roll back application code first if needed while retaining additive tables. Do not drop tables or cascade users/ownership. Any schema rollback requires reviewed migration and backup restore plan; preserve new audit/profile rows for diagnosis.

## 10. Test plan

Tests must not use production. Given the current repo has no PostgreSQL integration suite, first create a disposable DB/project or robust isolated mocks and make destructive tests refuse any URL that is not explicitly marked disposable. Test migration against a copy and prove owner UUID/count preservation.

| Scenario | Expected result |
| --- | --- |
| New email signup + accepted policies | Auth user and one profile; verification required; no role grant. |
| Missing consent, password mismatch, invalid username | Rejected before profile creation with field-level safe error. |
| Username 4/30 char boundaries, invalid chars, reserved names | Exact validation; normalized lowercase. |
| Duplicate username with case variation / concurrent claim | DB unique constraint rejects second request atomically. |
| Duplicate email | Generic safe response; no user enumeration. |
| Login by email and username | Both yield same session behavior; username lookup never reveals email on failure. |
| Wrong password/unknown username, spam | Same public failure; throttling works without logging credentials. |
| Google first login, existing identity, linked identity | Supabase identity behavior; no unsafe auto-link by unverified email. |
| Google user lacks username | Required completion screen; app data routes stay gated. |
| Email confirmation | Correct local/production redirect and visible success/error/expired state. |
| Password reset | Generic request response, valid callback form, password update, expired link handled. |
| Refresh, expiry, logout, cross-tab logout | Session maintained only per chosen remember policy; expired token rejected; state cleared. |
| Locked account with previously issued token | Protected APIs reject immediately based on DB status; session revocation attempted. |
| User attempts admin role/body spoof | 403; role from DB only. |
| Admin and normal user permissions | Admin routes 403 for user; admin can view audited PII but cannot edit/delete personal data. |
| Cross-user isolation | User A cannot read/write B; admin read path targets correct UUID and does not mutate ownership. |
| Final admin lock/demotion | Rejected unless an approved replacement admin exists. |
| Admin PII read and action | Audit actor, target, action and timestamp; no secrets/full records in audit metadata. |
| Existing-data migration | Auth UUIDs, owner UUIDs, vehicles, logs and prices unchanged; repeat migration is safe. |
| Responsive screens | Desktop and mobile layouts, accessible labels/focus, password toggle and OAuth callback states. |

## 11. External configuration

- **Supabase Auth:** enable email signup and Google provider; configure SMTP/sender and confirmation/recovery templates; set Site URL and exact local/production/preview redirect allowlist; choose email verification, password policy and Auth rate limits; review identity linking settings; ensure Auth callback returns to the app.
- **Google Cloud Console:** create OAuth consent screen; register web OAuth client; configure authorized origins for local and production; add the exact Supabase Auth callback URL as redirect URI (not merely the Vercel app URL); store client ID/secret only in Supabase provider settings. Confirm consent-screen publishing/test-user restrictions.
- **Vercel:** keep `SUPABASE_URL`, public anon/publishable key and DB runtime URL as currently required; add `SUPABASE_SERVICE_ROLE_KEY` only if the approved server-side Admin API design needs it; set local/preview/production values separately, redeploy after changes, never expose service key through `/api/config` or `NEXT_PUBLIC`-style variables.
- **Admin bootstrap:** no admin is selected yet. Confirm one exact Supabase Auth UUID before creating a local provisioning step. Do not use email matching or first-signup logic.
- **Privacy:** publish user-facing privacy terms explaining that admins can inspect account/profile and read vehicle/refueling data for support/operations, what actions are audited, who can access logs, retention and user contact/deletion process. Obtain legal/owner review before collecting consent.

## 12. Files likely to change in implementation

- **New:** `migrations/004_user_profiles_roles_audit.sql`; `backend/authorization.py` (or a small cohesive module); `backend/admin_service.py`; `scripts/bootstrap_admin.py`; focused safe auth/admin tests; optional Auth callback/terms static assets.
- **Modify:** `backend/auth.py` (OAuth callback/session/admin client separation); `backend/services.py` (only where profile/ownership service boundary requires); `app.py` (auth routes, profile/admin routes, status/role decorators); `public/index.html`, `public/app.js`, `public/auth.css`, possibly `public/admin.js`/`admin.css`; `backend/diagnostics.py`; `CONFIGURATION.md`, `DATABASE.md`, `DEPLOYMENT.md`, `README.md`, `ROADMAP.md`, `.env.local` guidance only (never secret values).
- Do not edit old migrations 001–003. Do not add service-role key to frontend code or test fixtures.

## 13. Risks and rollback

- **Account/profile mismatch:** Supabase signup may succeed before profile insert fails. Use idempotent profile creation, safe retry/reconciliation and alerting; never duplicate Auth users.
- **Username enumeration:** internal resolution still creates timing/rate risks. Use identical messages, bounded query, no-store, throttling and do not return email on failure.
- **Privilege escalation:** only DB role rows grant admin; provisioning is a reviewed local operation. Tests must prove metadata/body spoofing fails.
- **Service-role blast radius:** Admin API key bypasses Auth RLS. Keep server-only, isolated from normal DB role, restrict code paths, rotate on exposure and never log it.
- **Session lock delay:** always check `profiles.status` per API request; revocation is defense in depth, not the only lock control.
- **Migration/ownership risk:** preserve UUIDs and do not rewrite owner columns. Snapshot counts and validate orphans before constraints/backfill.
- **Privacy/audit overcollection:** log access metadata, not personal payloads; define retention/access policy before admin launch.
- **Rollback:** deploy prior compatible app code while keeping additive schema; do not drop new tables or cascade data in rollback. Restore database only from reviewed backup after explicit approval.

## 14. Decisions to confirm before implementation

1. Which exact Supabase Auth UUID should receive the initial `admin` role? None is selected by this design; first registrant will remain a user.
2. Should email verification be mandatory before any API/data access? Recommended: yes.
3. What exact terms/privacy policy text and version should signup record? This requires owner/legal review; do not fabricate consent.
4. Should “remember me” use persistent `localStorage` tokens (current behavior) or session-only storage by default? Recommended default is session-only with explicit remember opt-in, subject to Supabase client flow and threat review.
5. Confirm reserved username list and whether users may later rename usernames.
6. Confirm Admin may view email and profile details alongside vehicles/logs, and the proposed PII audit/retention policy.
7. Approve server-only `SUPABASE_SERVICE_ROLE_KEY` for narrowly scoped Admin API operations, or choose an alternative that does not require Supabase Admin API.
8. Confirm no admin writes/deletes to user vehicles/logs in v1; this design assumes read-only inspection.

These are design approvals only. No code, database migration or provider configuration has been changed.
