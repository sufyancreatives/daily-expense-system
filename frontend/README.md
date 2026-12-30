# HomeFlow Frontend

React 19 + TypeScript + Vite 8 + Tailwind CSS v4 UI for **HomeFlow — Home Expense Manager**.

See the [root README](../README.md) for full setup, deployment and API documentation.

## Quick start

```powershell
# Backend (separate terminal) — from fastapi_backend/
python -m uvicorn main:app --host 127.0.0.1 --port 8000

# Frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

Open http://localhost:5173 and sign in. The API base URL comes from `.env`:

```dotenv
VITE_API_BASE=http://localhost:8000
```

Set `VITE_API_BASE` to your HTTPS API origin before `npm run build` for production (it is baked in at build time).

## Scripts

| Command | Purpose |
| --- | --- |
| `npm run dev` | Vite dev server with HMR |
| `npm run build` | Type-check (`tsc -b`) + production build to `dist/` |
| `npm run preview` | Serve the production build locally |
| `npm run lint` | oxlint |

## Structure

- `src/pages/` — Login, Dashboard, Income, Fixed Expenses, Daily Expenses, Udhar & Lending, Reports, Monthly History, Categories, Users, Audit Logs, Settings, Backups, 404.
- `src/components/` — `Layout` (sidebar, topbar, change-password modal), shared `ui` kit, SVG `charts`, `MonthNav`.
- `src/context/AuthContext.tsx` — session token handling, current user, inactivity expiry, permission helper `hasPerm`.
- `src/api.ts` — fetch wrapper, auth header, error parsing, file download helper.
- `src/types.ts`, `src/utils/format.ts` — API types and PKR/date formatting.
