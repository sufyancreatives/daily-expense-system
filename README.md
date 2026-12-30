# HomeFlow — Multi-User Home Expense Manager

HomeFlow is a production-oriented, **multi-tenant** household money manager:

- **Frontend:** React 19 + TypeScript + Vite + Tailwind CSS v4 + Recharts + React Router
- **Backend:** Python 3.12 + FastAPI + SQLAlchemy 2 + Alembic + Pydantic v2
- **Database:** MySQL 8.0+ (InnoDB, `utf8mb4`). **No SQLite support.**
- **Money:** all amounts are `DECIMAL(12,2)` in MySQL and computed with Python/JS `Decimal`/integer-safe formatting — never floats in storage. Display currency is **PKR (`Rs.`)** by default.
- **Security:** cookie sessions with CSRF double-submit tokens, Origin checks, Argon2id password hashing, login lockout, idle + absolute session expiry, rate limiting, strict per-user tenant isolation with composite foreign keys, encrypted `.hfbak` backups, maintenance mode, security headers.

> The old PyQt6/SQLite desktop prototype in `app/`, `tests/`, `data/`, `exports/`, `backups/` (repository root) is **paused** and unused by the web app. Everything for the web app lives in `fastapi_backend/` and `frontend/`.

---

## 1. Architecture at a glance

```
Browser ──HTTPS──▶ Nginx ──/api/*──▶ FastAPI (uvicorn, 127.0.0.1:8000) ──▶ MySQL 8.0+
   │                    └─ /* ─────▶ React build (frontend/dist)
   └─ HttpOnly session cookie + readable CSRF cookie (same-origin)
```

### Two completely separate audiences

| | Household user workspace | Platform Super Admin Panel |
| --- | --- | --- |
| URL | `/auth/*`, `/dashboard`, `/income`, … | `/admin/login`, `/admin/dashboard`, … |
| Cookies | `hf_session` (HttpOnly) + `hf_csrf` | `hf_admin_session` (HttpOnly) + `hf_admin_csrf` |
| Accounts table | `users` (self-registration + email verification) | `platform_admins` (bootstrapped from env) |
| Sees | Only their own household data | Account-level stats/actions only — **no financial details, passwords, or tokens** |
| Support access | Off by default; explicit per-user consent required | Time-limited, reason-required, read-only, audited workspace view |

Every user-facing backend query/update/delete/export is scoped by the authenticated `user_id` derived from the session cookie. The client can never pass a `user_id` to reach another household. Composite foreign keys `(user_id, parent_id)` make cross-tenant references impossible at the database level too.

---

## 2. Feature summary

### User workspace (one private workspace per user)

- **Dashboard:** month navigation, opening / month-opening / closing / available balance, net cash flow, 6-month income vs expenses trend, expense-by-category donut, unpaid bills, udhar snapshot, recent activity.
- **Income:** regular and extra income with categories, month list, add/edit/delete.
- **Fixed expenses:** recurring **templates** (expected amount, due day, category, active flag), explicit **Generate bills** per month, manual fixed bills, partial/full payments, payment history, mark paid/unpaid. Duplicate prevention: unique `(user_id, recurring_template_id, billing_month)`.
- **Daily expenses:** add/edit/delete, search, month filter, totals.
- **Udhar & lending (loans):** money **borrowed** (liability) and **lent** (receivable) with repayments (borrowed) and receipts (lent). Transactions are tracked separately, cannot exceed the outstanding balance, and never count as income or expense.
- **Reports:** monthly report, annual report (12-month breakdown), category breakdowns, exports to **PDF (ReportLab), Excel (OpenPyXL), CSV**.
- **Monthly history:** every month since the first activity with cumulative available balance and a link to that month's report.
- **Categories:** separate income / fixed-expense / daily-expense lists, add, rename, activate/deactivate, delete when unused.
- **Settings:** household name, currency (PKR default), timezone (Asia/Karachi default), date format, theme, opening balance (optional), notification toggles, **support-access consent (off by default)**, list/revoke active support grants.
- **Notifications:** in-app notifications (security events, support-access opened/revoked, account status, monthly summaries) with unread badge, mark read / mark all read.
- **Backups:** create/download/restore/delete encrypted per-user workspace backups. Restoring replaces **only that user's** workspace and remaps IDs.
- **Account & Security:** edit profile name, change email (confirmation link sent to the new address, applied only after verification, then all sessions revoked), change password (sidebar), active sessions list with per-session revoke and "sign out other sessions", recent account activity, notifications.

### Auth flows

- Registration with full name, unique email, password policy, terms acceptance; Argon2id hashing; expiring single-use email verification token; resend verification with rate limiting.
- Login with generic failure message, account lockout after 5 failed attempts for 15 minutes, suspended/deactivated/unverified blocking.
- Generic forgot-password response; reset link expires in 30 minutes and is single-use; resetting revokes all sessions and notifies the user.
- Remember-me sessions (30 days, 7-day idle) vs normal sessions (12-hour absolute, 10-minute idle).
- Active session management + append-only audit trail of account events.
- Session revocation on password reset/change, email change, deactivate/suspend, admin "reset access", and deleting a user.

### Super Admin Panel

Routes: `/admin/login`, `/admin/dashboard`, `/admin/users` (+ `/admin/users/:id`), `/admin/settings`, `/admin/reports`, `/admin/audit-logs`, `/admin/support-access`, `/admin/backups`.

- **Dashboard:** total/active/inactive/suspended/pending/verified users, registrations this month/today, registration growth chart, monthly active users, daily registrations, account-status chart. Account-level only.
- **Users:** search/filter/paginate; activate a pending user, deactivate, suspend (reason required), reactivate, reset access (revokes sessions + emails password-reset link), controlled delete (only inactive/suspended; requires typing the user's email to confirm; cleans up dependent rows); detail page with account info and per-user support grants — never financial data.
- **Platform settings:** registration enabled, email verification required, maintenance mode, support access enabled, announcement, platform name/logo, session & lockout policy, password policy info. Email transport status is shown; production without SMTP returns a clear setup error on registration/reset/verification emails.
- **Platform reports:** account-level growth/usage charts and CSV/XLSX/PDF exports; no tenant financial data.
- **Audit logs:** platform admin actions (login, settings changes, user actions, support access open/view/revoke, backups/restores) with filters/search/pagination.
- **Support access:** create grant (user must have consented; reason + duration required; default durations are short), list active/history, revoke, **View workspace (read-only)**. Every grant and view is audited; the user is notified in-app and by email. User or admin can revoke at any time.
- **Platform backups:** create/download/restore full platform-level encrypted backups. Restoring replaces all tables and wipes all sessions.

### Financial rules (implemented in `fastapi_backend/app/services/calc.py`)

- `total_income = regular_income + extra_income + lent_money`
- `total_expenses = daily_expenses + fixed_expenses_billed + borrowed_money`
- `remaining_balance = total_income - total_expenses`
- **Lent money** is the original amount lent whose loan date falls in the period; it is included in total income. **Borrowed money** is the original amount borrowed whose loan date falls in the period; it is included in total expenses.
- Repayments (borrowed) and returns/receipts (lent) are tracked separately and never double-counted as new income or expenses. They only update outstanding borrowed/lent balances; original loan amounts are never reduced by repayments or returns.
- Fixed expenses use the full monthly billed amount (`fixed_expenses_billed`) for the billing month. Actual payments remain tracked separately via `fixed_expenses_paid` and bill status (`unpaid` / `partially_paid` / `paid`).
- `net_cash_flow` is kept as a backwards-compatible alias of `remaining_balance`.
- `available_balance = opening_balance + cumulative remaining_balance`, shown only when an opening balance is configured; without it, cumulative closing balance is reported without inventing an available balance.
- Repayment and return transactions are shown separately in reports and history for tracking, and outstanding borrowed and lent balances are displayed separately.
- Remaining balance is **never** labelled "savings".
- Dashboard summary cards: Regular Income, Extra Income, Lent Money, Total Income, Daily / Extra Expenses, Fixed Expenses, Borrowed Money, Total Expenses, Remaining Balance. Charts include income composition (Regular, Extra, Lent, Total Income), expense composition (Daily/Extra, Fixed, Borrowed, Total Expenses), and balance (Total Income - Total Expenses = Remaining Balance).

---

## 3. Project layout

```
HOUSE HOLD EXPENSE/
├─ fastapi_backend/                   # FastAPI + SQLAlchemy + Alembic backend
│  ├─ main.py                         # app entry (uvicorn main:app)
│  ├─ run_dev.py                      # local launcher
│  ├─ alembic.ini, migrations/        # Alembic env + initial multi-tenant schema
│  ├─ app/
│  │  ├─ core/                        # config, database, security (Argon2id), deps/auth, rate_limit
│  │  ├─ api/v1/                      # auth, admin_auth, admin, categories, income, expenses, loans, reports, settings, backups, public, dev
│  │  ├─ services/                    # calc, exports (PDF/XLSX/CSV), backup (Fernet), email, audit, bootstrap, settings_store, serializers
│  │  ├─ models.py                    # SQLAlchemy models with composite tenant FKs + DECIMAL(12,2)
│  │  └─ schemas.py                   # Pydantic request/response schemas
│  ├─ tests/                          # pytest suite (conftest + admin, auth, finance, isolation) — 44 tests
│  ├─ .env / .env.example             # local config (never commit real .env)
│  └─ requirements.txt
├─ frontend/                          # React + TypeScript + Vite + Tailwind
│  ├─ src/
│  │  ├─ pages/                       # public auth pages, admin pages, user pages
│  │  ├─ components/                  # ui.tsx (Button/Card/Field/Modal/ConfirmDialog…), charts.tsx, MonthNav.tsx
│  │  ├─ context/                     # AuthContext.tsx (user) + AdminAuthContext.tsx (admin)
│  │  ├─ api.ts                       # cookie/CSRF-aware fetch client, apiDownload, saveBlob
│  │  └─ utils/format.ts
│  ├─ .env / .env.example             # VITE_API_BASE (empty = same-origin /api proxy)
│  └─ package.json
├─ deploy/                            # sample Nginx HTTPS config + systemd unit
└─ README.md
```

---

## 4. Run locally on this machine (development)

### Prerequisites

- Embedded Python 3.12: `C:\Users\Admin\AppData\Local\Programs\Python\Python312-embed\python.exe` (not on `PATH`).
- Node.js + npm (Node 25 / npm 11 installed).
- MySQL 8.0.40 portable binaries: `C:\Users\Admin\AppData\Local\Temp\opencode\mysql\mysql-8.0.40-winx64\bin`, data dir `C:\Users\Admin\AppData\Local\Temp\opencode\mysql\data`, port `3306`.
- Local databases: `home_expense_db` (dev) and `homeflow_test` (tests); user `homeflow` / password `Homeflow#Dev2026` (URL-encoded `Homeflow%23Dev2026`).

### 1) Start MySQL (if not running)

```powershell
$base = 'C:\Users\Admin\AppData\Local\Temp\opencode\mysql\mysql-8.0.40-winx64'
$data = 'C:\Users\Admin\AppData\Local\Temp\opencode\mysql\data'
Start-Process -FilePath (Join-Path $base 'bin\mysqld.exe') -ArgumentList @(
  "--basedir=$base", "--datadir=$data", "--port=3306", "--bind-address=127.0.0.1",
  "--character-set-server=utf8mb4", "--collation-server=utf8mb4_0900_ai_ci", "--console"
) -RedirectStandardOutput 'C:\Users\Admin\AppData\Local\Temp\opencode\mysql-out.log' `
  -RedirectStandardError 'C:\Users\Admin\AppData\Local\Temp\opencode\mysql-err.log' -WindowStyle Hidden
```

Check: `Test-NetConnection 127.0.0.1 -Port 3306` (root has an empty password locally).

### 2) Run the backend

```powershell
$py = 'C:\Users\Admin\AppData\Local\Programs\Python\Python312-embed\python.exe'
Set-Location -LiteralPath 'D:\AL PROJECTS]\HOUSE HOLD EXPENSE\fastapi_backend'
# first time only:
& $py -m pip install -r requirements.txt
# start (migrations are applied via Alembic in production; dev creates tables + bootstraps admin):
& $py run_dev.py
```

- Health: `http://127.0.0.1:8000/health` → `{"status":"healthy","database":"connected","database_backend":"mysql",...}`
- Swagger UI: `http://127.0.0.1:8000/docs`
- First-run bootstrap creates the Super Admin from `SUPER_ADMIN_EMAIL` / `SUPER_ADMIN_PASSWORD` when `platform_admins` is empty.

### 3) Run the frontend

```powershell
Set-Location -LiteralPath 'D:\AL PROJECTS]\HOUSE HOLD EXPENSE\frontend'
npm install          # first time only
npm run dev          # Vite on http://localhost:5173, proxies /api -> http://127.0.0.1:8000
```

`frontend/.env` has `VITE_API_BASE=` (empty) so the browser calls `/api/v1/...` same-origin through the Vite proxy — cookies and CSRF work without CORS.

### Local dev credentials

- **Super Admin:** `admin@homeflow.app` / `Strong#Pass2026` at `http://localhost:5173/admin/login`
- **Household users:** self-register at `/auth/register`; each gets a private workspace.
- **Dev email outbox:** emails are written to `fastapi_backend/mail_outbox/` and listed at `http://localhost:5173/api/v1/dev/emails` (or `http://127.0.0.1:8000/api/v1/dev/emails`). Registration, resend-verification, forgot-password and admin reset-access responses also include `dev_verification_url` / `dev_reset_url` in development outbox mode. The dev endpoint is disabled outside dev/test.

### Restart helpers

```powershell
# restart backend on port 8000
$conns = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($conns) { $conns | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force } }
$py = 'C:\Users\Admin\AppData\Local\Programs\Python\Python312-embed\python.exe'
$root = 'D:\AL PROJECTS]\HOUSE HOLD EXPENSE\fastapi_backend'
Start-Process -FilePath $py -ArgumentList @("`"$root\run_dev.py`"") `
  -RedirectStandardOutput 'C:\Users\Admin\AppData\Local\Temp\opencode\hf-backend-out.log' `
  -RedirectStandardError  'C:\Users\Admin\AppData\Local\Temp\opencode\hf-backend-err.log' -WindowStyle Hidden
```

Frontend (already running): `npm --prefix "D:\AL PROJECTS]\HOUSE HOLD EXPENSE\frontend" run dev -- --host 127.0.0.1 --port 5173`.

---

## 5. Environment variables (`fastapi_backend/.env`)

| Variable | Purpose |
| --- | --- |
| `APP_ENV` | `development` / `test` / `production` |
| `PROJECT_NAME`, `HOST`, `PORT` | API metadata / bind address |
| `DATABASE_URL` | `mysql+pymysql://user:pass@host:3306/db?charset=utf8mb4` (URL-encode special chars, e.g. `#` → `%23`) |
| `SECRET_KEY` | Long random secret; also derives the Fernet backup key via PBKDF2 — **keep stable and backed up** |
| `COOKIE_SECURE` | `false` for local HTTP; **must be `true`** behind HTTPS in production |
| `FRONTEND_URL` | Public frontend origin, used in email links and Origin checks |
| `CORS_ORIGINS` | Comma-separated allowed origins (exact, no wildcards; `allow_credentials=True`) |
| `SUPER_ADMIN_EMAIL`, `SUPER_ADMIN_NAME`, `SUPER_ADMIN_PASSWORD` | First-run Super Admin bootstrap (only when no admin exists) |
| `EMAIL_TRANSPORT` | `auto` (SMTP if SMTP_HOST set; outbox in dev/test; else unconfigured) / `smtp` / `outbox` / `disabled`. **Production never uses the outbox**, even if explicitly set |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS`, `SMTP_USE_SSL`, `EMAIL_FROM_NAME` | SMTP delivery settings |
| `BACKUP_DIR` | Backup storage root (default `backups`, relative to `fastapi_backend`) |
| `OUTBOX_DIR` | Dev JSON outbox directory (default `mail_outbox`) |
| `ARGON2_TIME_COST`, `ARGON2_MEMORY_COST`, `ARGON2_PARALLELISM` | Optional Argon2id tuning (defaults 3 / 64 MB / 4) |

Platform-editable policies (registration enabled, email verification required, maintenance mode, support access enabled, announcement, platform name/logo, session idle/absolute lifetimes, remember-me lifetimes, max failed logins, lockout minutes) are stored in `platform_settings` and managed from **Admin → Platform settings**.

### Email behavior

- **Dev/test** (`EMAIL_TRANSPORT=auto` without SMTP): JSON outbox + `/api/v1/dev/emails`.
- **Production without SMTP:** public config reports `email_configured=false`; registration, resend-verification, forgot-password, email-change and admin reset-access return **HTTP 503** with a clear setup error (`Email service is not configured…`); admin settings shows the same status.
- **Production with SMTP:** `EMAIL_TRANSPORT=smtp` (or `auto` + `SMTP_HOST`), `SMTP_FROM` set.

---

## 6. Database & Alembic migrations

- Initial schema: `fastapi_backend/migrations/versions/d701e16b048d_initial_multi_tenant_schema.py` (users, platform_admins, sessions, tokens, settings, categories, income, recurring templates, fixed/daily expenses, fixed payments, loans, loan transactions, notifications, audit logs, support grants, backups metadata, platform settings).
- Dev: `main.py` lifespan runs `Base.metadata.create_all()` and bootstraps admin/settings when not in production.
- Production / schema changes:

```powershell
Set-Location -LiteralPath 'D:\AL PROJECTS]\HOUSE HOLD EXPENSE\fastapi_backend'
& $py -m alembic upgrade head
```

`migrations/env.py` reads `DATABASE_URL` from the backend `.env` (override with `ALEMBIC_DATABASE_URL`). MySQL database creation:

```sql
CREATE DATABASE home_expense_db CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'homeflow'@'127.0.0.1' IDENTIFIED BY 'CHANGE_ME_STRONG_DB_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES ON home_expense_db.* TO 'homeflow'@'127.0.0.1';
FLUSH PRIVILEGES;
```

---

## 7. Automated tests

Backend test suite: **44 tests** covering auth, email verification/resend, login lockout, idle/absolute session expiry, reset tokens & session revocation, email change, suspended/unverified/deactivated flows, tenant isolation (CRUD + composite FK + admin privacy), admin RBAC, support-access consent/grant/read-only view/revoke/audit, platform settings, financial calculations, recurring duplicate prevention, partial payments, loan caps, monthly/annual reports, exports, per-user and platform backups/restores.

```powershell
$py = 'C:\Users\Admin\AppData\Local\Programs\Python\Python312-embed\python.exe'
$env:PYTHONIOENCODING = 'utf-8'
& $py -c "import os,sys; os.chdir(r'D:\AL PROJECTS]\HOUSE HOLD EXPENSE\fastapi_backend'); sys.path.insert(0, r'D:\AL PROJECTS]\HOUSE HOLD EXPENSE\fastapi_backend'); import pytest; sys.exit(pytest.main(['tests/','-q','--no-header','-p','no:cacheprovider','-W','ignore']))"
```

- Tests use `APP_ENV=test`, the outbox email transport, the MySQL test database `homeflow_test`, and low Argon2 cost factors (see `tests/conftest.py`). They never touch `home_expense_db`.
- Last run: **43 passed**.

Frontend type-check + production build:

```powershell
Set-Location -LiteralPath 'D:\AL PROJECTS]\HOUSE HOLD EXPENSE\frontend'
npx tsc -b
npm run build
```

### Browser E2E verification performed (real Chrome via Playwright, live dev servers)

- Registration → dev outbox verification link → login; root routing; user crawl of every page.
- Account & Security: notifications, email change with confirmation link, old email rejected, new email login, old sessions revoked.
- Forgot password → dev reset link → reset → old password rejected → new password login.
- Settings: opening balance + support consent saved.
- Categories: add daily category; Income: regular + extra; Fixed: create template → generate bill → duplicate generation blocked → partial payment → status `partially paid`; Daily expense; Loans: borrowed + lent + repayment + receipt with capped outstanding.
- Dashboard, Monthly Report and Annual Report show exact expected figures (`total_income 52,500.00`, `total_expenses 6,500.00`, `net_cash_flow 45,000.00`, `available_balance 55,000.00`); pie chart renders.
- Reports export PDF, Excel and CSV downloads; monthly history loads; user backup created.
- Admin panel: login, all 7 routes, user search/detail (no monetary amounts shown), platform backup created, platform report PDF export.
- Support access: admin grant → read-only workspace view shows workspace data → revoke.

---

## 8. Production deployment (HTTPS)

HTTPS, a domain and real credentials are the only pieces that cannot be completed on this local machine. Steps:

### 8.1 Backend `.env`

```dotenv
APP_ENV=production
HOST=127.0.0.1
PORT=8000
DATABASE_URL=mysql+pymysql://homeflow:CHANGE_ME_STRONG_DB_PASSWORD@127.0.0.1:3306/home_expense_db?charset=utf8mb4
SECRET_KEY=<python -c "import secrets; print(secrets.token_urlsafe(48))">
COOKIE_SECURE=true
FRONTEND_URL=https://your-domain.example
CORS_ORIGINS=https://your-domain.example
SUPER_ADMIN_EMAIL=admin@your-domain.example
SUPER_ADMIN_NAME=Platform Administrator
SUPER_ADMIN_PASSWORD=CHANGE_ME_LONG_RANDOM_PASSWORD
EMAIL_TRANSPORT=smtp
SMTP_HOST=smtp.your-provider.example
SMTP_PORT=587
SMTP_USERNAME=CHANGE_ME
SMTP_PASSWORD=CHANGE_ME
SMTP_FROM=no-reply@your-domain.example
SMTP_USE_TLS=true
SMTP_USE_SSL=false
EMAIL_FROM_NAME=HomeFlow
BACKUP_DIR=/var/lib/homeflow/backups
```

Requirements:

- `COOKIE_SECURE=true` (cookies are `Secure`, `HttpOnly` for sessions, `SameSite=Lax`).
- Real SMTP credentials — without them registration/password-reset return HTTP 503 with a clear setup message.
- `SECRET_KEY` must stay stable and be backed up separately: it derives backup encryption keys.
- Keep `APP_ENV=production`; dev-only endpoints (`/api/v1/dev/emails`) are disabled and outbox transport is never used in production.
- Run `alembic upgrade head` before starting the API.
- The admin bootstrap only runs when `platform_admins` is empty.

### 8.2 Run API with systemd (sample in `deploy/homeflow-api.service`)

```ini
[Unit]
Description=HomeFlow FastAPI backend
After=network.target mysql.service

[Service]
User=homeflow
WorkingDirectory=/srv/homeflow/fastapi_backend
EnvironmentFile=/srv/homeflow/fastapi_backend/.env
ExecStart=/srv/homeflow/venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000 --workers 2 --proxy-headers --forwarded-allow-ips=127.0.0.1
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

### 8.3 Build the frontend

`frontend/.env` for production should leave `VITE_API_BASE=` empty when the API is served under the same HTTPS domain at `/api/`:

```dotenv
VITE_API_BASE=
```

```bash
cd frontend
npm ci
npm run build      # outputs frontend/dist/
```

(If you use a separate API origin such as `https://api.your-domain.example`, set `VITE_API_BASE=https://api.your-domain.example`, add it to `CORS_ORIGINS`, and rebuild.)

### 8.4 Nginx + Let's Encrypt (sample in `deploy/nginx.homeflow.conf`)

- Terminate TLS 1.2/1.3 with Let's Encrypt certificates; redirect HTTP → HTTPS.
- Serve `frontend/dist` with SPA fallback `try_files $uri $uri/ /index.html`.
- Proxy `/api/`, `/health`, `/docs`, `/redoc`, `/openapi.json` to `http://127.0.0.1:8000`, forwarding `Host`, `X-Real-IP`, `X-Forwarded-For`, `X-Forwarded-Proto`.
- Forward the original `Origin` header (Nginx does by default) — the backend rejects unsafe requests from unexpected origins.
- Add HSTS, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` headers (the backend also sets security headers).
- Expose only 80/443 publicly; keep 8000, 3306 and 5173 closed.

### 8.5 Persistence & verification checklist

- Persistent MySQL data directory (managed MySQL or volume) with regular `mysqldump` backups.
- Persistent backup directory (`BACKUP_DIR`) copied off-site; same `SECRET_KEY` needed to decrypt.
- After deployment verify: `GET https://your-domain.example/api/v1/public/config` shows `environment: production`, `email_transport: smtp`, `email_configured: true`, and `https://your-domain.example/health` shows `healthy` + MySQL `connected`.
- Register a test user → receive verification email → verify → sign in; run **Admin → Platform backups → Create backup**; confirm all cookies carry `Secure`.

---

## 9. Backups & restore

- **Format:** Fernet-encrypted JSON (`.hfbak`); key = PBKDF2-HMAC-SHA256(`SECRET_KEY`).
- **User backups:** stored under `BACKUP_DIR/user_{userId}/`; created/downloaded/restored/deleted from **Backups** in the user workspace. Restoring replaces only that user's workspace rows, remaps IDs, and signs out that user's sessions.
- **Platform backups:** stored directly under `BACKUP_DIR/` with `homeflow-platform-backup-*.hfbak`; created/downloaded/restored from **Admin → Platform backups**. Restoring replaces **all** tables and wipes all sessions.
- Restoring a backup made with a different `SECRET_KEY` fails gracefully (invalid token).
- Filenames are validated against a strict allow-list regex; path traversal is rejected.

---

## 10. Support access model

1. User enables **Allow read-only support access** in Settings (default off). Revoking consent immediately revokes any active grant.
2. Admin opens **Support access → Grant access**: chooses the user, enters a reason (min length enforced), chooses a short duration. The platform-wide `support_access_enabled` setting and the user's consent are both checked.
3. A grant is created with an expiry timestamp. The user receives an in-app notification and email.
4. Admin can **View workspace** — the API returns a read-only snapshot (summary, income, fixed bills, daily expenses, loans, categories) for the grant; each view increments `access_count`, updates `last_accessed_at`, and writes both user and platform audit entries. No write endpoint accepts a support grant.
5. Either the user (Settings) or the admin (Support access → Revoke) can revoke the grant at any time; expiry is enforced server-side on every request.

---

## 11. API overview (all routes under `/api/v1`)

| Group | Endpoints |
| --- | --- |
| Public | `GET /public/config`, `GET /public/password-policy` |
| Dev only | `GET /dev/emails` (enabled only in development/test with outbox) |
| User auth | `POST /auth/register`, `POST /auth/verify-email`, `POST /auth/resend-verification`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `PUT /auth/profile`, `POST /auth/change-password`, `POST /auth/change-email`, `POST /auth/verify-email-change`, `POST /auth/forgot-password`, `POST /auth/reset-password` |
| Sessions & activity | `GET /auth/sessions`, `DELETE /auth/sessions/{id}`, `POST /auth/sessions/revoke-others`, `GET /auth/activity`, `GET /auth/context` |
| Admin auth | `POST /admin/auth/login`, `POST /admin/auth/logout`, `GET /admin/auth/me` |
| Admin users | `GET /admin/users`, `GET /admin/users/{id}`, `GET /admin/users/{id}/activity`, `POST /admin/users/{id}/activate`, `POST .../deactivate`, `POST .../suspend` (reason required), `POST .../reactivate`, `POST .../reset-access`, `DELETE /admin/users/{id}` (`{confirm_email, reason}`) |
| Admin platform | `GET /admin/dashboard`, `GET/PUT /admin/settings`, `GET /admin/reports`, `GET /admin/reports/export`, `GET /admin/audit-logs` |
| Admin support access | `GET /admin/support-access`, `POST /admin/support-access`, `POST /admin/support-access/{id}/revoke`, `GET /admin/support-access/{id}/workspace` |
| Admin backups | `GET/POST /admin/backups`, `GET /admin/backups/{filename}/download`, `POST /admin/backups/restore` |
| Categories | `GET /categories`, `POST/PUT/DELETE /categories/income[/{id}]`, `POST/PUT/DELETE /categories/expense[/{id}]` |
| Income | `GET/POST /income`, `PUT/DELETE /income/{id}` |
| Fixed expenses | `GET/POST /expense-templates`, `PUT/DELETE /expense-templates/{id}`, `POST /expense-templates/generate`, `GET/POST /fixed-expenses`, `PUT/DELETE /fixed-expenses/{id}`, `POST /fixed-expenses/{id}/payments`, `DELETE /fixed-expenses/{id}/payments/{paymentId}`, `POST /fixed-expenses/{id}/mark-paid`, `POST /fixed-expenses/{id}/mark-unpaid` |
| Daily expenses | `GET/POST /daily-expenses`, `PUT/DELETE /daily-expenses/{id}` |
| Loans | `GET/POST /loans`, `PUT/DELETE /loans/{id}`, `POST /loans/{id}/transactions`, `DELETE /loans/{id}/transactions/{txId}` |
| Reports | `GET /dashboard?month=`, `GET /reports/monthly?month=`, `GET /reports/annual?year=`, `GET /reports/export?format=pdf\|xlsx\|csv&scope=monthly\|annual&month=\|year=`, `GET /history/months` |
| User settings & notifications | `GET/PUT /settings`, `GET /support/grants`, `POST /support/grants/{id}/revoke`, `GET /notifications`, `POST /notifications/{id}/read`, `POST /notifications/read-all` |
| User backups | `GET/POST /backups`, `GET /backups/{filename}/download`, `POST /backups/restore` |

All unsafe requests require the CSRF cookie value echoed in the `X-CSRF-Token` header (the frontend `api()` client does this automatically) and an allowed `Origin` header when sent by a browser. Interactive docs: `/docs` (Swagger UI) and `/redoc`.

---

## 12. Security notes

- Session and CSRF tokens are random 256-bit values; only SHA-256 hashes are stored in the database. User and admin cookies/tables are completely separate.
- Idle timeout is enforced server-side on every authenticated request (`last_seen_at`); absolute expiry is stored on the session row. Remember-me sets longer absolute + idle lifetimes up to policy maximums.
- Login lockout after 5 failed attempts for 15 minutes (policy-editable); lockout clears on successful login or admin reset-access.
- Rate limiting applied to registration, resend verification, forgot-password, login and admin login (`app/core/rate_limit.py`).
- Generic responses on login failure and forgot-password prevent account enumeration (except explicit 503 when email is unconfigured in production).
- All inputs validated with Pydantic v2 schemas (length caps, strict money/date/month parsing, `EmailStr`).
- Maintenance mode blocks all non-public/non-admin API routes with HTTP 503 and `Retry-After`, while admins can still sign in and manage settings.
- Security headers set in middleware: `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, `Cache-Control: no-store` on API responses, HSTS when secure.
- Admin endpoints never select or return tenant financial rows; admin user detail returns account metadata, counts of sessions/grants and platform audit entries only.

---

## 13. Troubleshooting

- **`ModuleNotFoundError` / wrong package**: run backend commands from `fastapi_backend/` (so `main:app` and the backend `app` package resolve).
- **Port already in use**: stop the old process on 8000/5173 (`Get-NetTCPConnection -LocalPort 8000 -State Listen`, then `Stop-Process -Id <pid> -Force`).
- **MySQL not running / `database: disconnected`**: start `mysqld.exe` as in §4.1 and check `mysql-err.log` in `C:\Users\Admin\AppData\Local\Temp\opencode\`.
- **`/api/api/v1/...` 404s or frontend network errors**: `frontend/.env` must have `VITE_API_BASE=` empty (same-origin proxy) and the Vite proxy or production Nginx must route `/api` to the backend. Restart `npm run dev` after changing `.env`.
- **Email links land on a 404 page**: links are built from `FRONTEND_URL` and use `/auth/verify-email`, `/auth/reset-password`, `/auth/verify-email-change`; make sure `FRONTEND_URL` matches the origin you actually open.
- **Production registration/reset returns HTTP 503**: SMTP is not configured. Set `SMTP_*` and `EMAIL_TRANSPORT=smtp` in the backend `.env` and restart.
- **Signed out after ~10 minutes**: required idle timeout. Sign in again.
- **Restored a backup and can't sign in**: restore replaced the user list with the backup's contents — use a credential from the backup. Platform restore also wipes all sessions.
- **Frontend dev page loads but redirects to the wrong login**: ensure both dev servers are running and you are opening `http://localhost:5173` (not a cached old build). `npm run build` produces `dist/` for production only.
- **Forgot local dev admin password**: with the platform admin table empty, restart the backend to re-bootstrap from `SUPER_ADMIN_*`; in production another admin can reset access.

---

## 14. Known scope notes

- Production HTTPS, public domain, real SMTP and production MySQL credentials are deployment-time inputs and are intentionally not hard-coded here.
- shadcn/ui is represented by local primitives in `frontend/src/components/ui.tsx` plus shadcn-style dependencies (`clsx`, `tailwind-merge`, `class-variance-authority`, `lucide-react`) — the full shadcn CLI was not installed.
- The Vite production bundle is a single JS chunk (~930 kB, ~250 kB gzip) with a chunk-size warning only; it is functional as-is and can be code-split later.
- The legacy PyQt6/SQLite prototype files at the repository root (`app/`, `tests/`, `data/`, `exports/`, `backups/`, `.pytest_cache/`, `pytest_output.txt`) are kept for history only and are not used by HomeFlow.
- `fastapi_backend/homeflow_dev.db` is an unused legacy artifact; the backend requires MySQL only.
