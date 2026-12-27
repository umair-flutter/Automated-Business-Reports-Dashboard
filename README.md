# ReportPilot: Automated Business Reports Dashboard

**Revenue, traffic and ad spend from Stripe, Shopify, GA4, Meta Ads and Google Ads in one dashboard, an AI-written report emailed every Monday, and alerts when a number moves unusually.**
Built for e-commerce owners, SaaS founders and **marketing agencies that resell it under their own brand**.

[![CI](https://github.com/umair-flutter/Automated-Business-Reports-Dashboard/actions/workflows/ci.yml/badge.svg)](https://github.com/umair-flutter/Automated-Business-Reports-Dashboard/actions)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-14-000000?logo=nextdotjs)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-compose-2496ED?logo=docker&logoColor=white)

![Dashboard](docs/screenshots/dashboard.png)

---

## Try it in 3 minutes

```bash
cp .env.example .env            # Windows: copy .env.example .env  (defaults work for a local demo)
docker compose up -d --build
docker compose exec api python -m app.cli seed-demo
```

Open **http://localhost:3000**, click **Try the live demo**, and choose a role. The login page has one-click buttons:

| Demo login | Password | What you see |
|---|---|---|
| `admin@demo.agency` | `demo12345` | **Agency admin**: all clients, settings, team, branding |
| `client@acme.example` | `demo12345` | **Client login**: one business only, read-only |

The seed creates an agency with 2 clients (USD and GBP, two timezones), **90 days of realistic demo data**, goals, alerts and a weekly report.
No API keys are needed: without `RESEND_API_KEY`, emails (with chart and PDF) are written to `./outbox/` so you can open them in a browser. Without `ANTHROPIC_API_KEY`, the weekly summary uses a built-in template.

> Port already in use? Set `WEB_PORT`, `API_PORT` or `DB_PORT` in `.env`.

## Screenshots

| Agency overview | Weekly AI report |
|---|---|
| ![Overview](docs/screenshots/overview.png) | ![Report](docs/screenshots/report.png) |
| **Alerts + sync log** | **Data sources and settings** |
| ![Alerts](docs/screenshots/alerts.png) | ![Settings](docs/screenshots/settings.png) |
| **Client (read-only) view** | **Mobile** |
| ![Viewer](docs/screenshots/viewer-dashboard.png) | <img src="docs/screenshots/mobile-dashboard.png" width="260"> |

Public landing page with features, pricing and FAQ: [docs/screenshots/landing.png](docs/screenshots/landing.png)

## Features

**Data and dashboard**
- 5 connectors behind one interface, `fetch(ctx, day) -> [MetricValue]`: Stripe (balance transactions, multi-currency safe), Shopify (GraphQL Admin API), GA4 Data API, Meta Marketing API, Google Ads API.
- One fact table `daily_metrics(client_id, date, source, metric, value)` with a unique key, so **re-running a sync never doubles numbers** (upsert).
- Nightly sync at **2am in each client's timezone**, re-pulling the last 3 days (ad platforms restate conversions late). 90-day backfill from the UI or CLI, and every run is logged.
- Dashboard with 17 KPIs: cards with % change vs the previous period, a daily trend vs the previous period, spend by platform, date presets and custom ranges, a source filter, and CSV export.
- KPIs are computed as **ratios of sums** (ROAS = Σrevenue ÷ Σspend), never averages of daily ratios.

**Automation and AI**
- **Weekly report every Monday at 8am**: Python computes every number, Claude writes 5 bullets from that fact sheet, and **every number in the text is checked against the facts**. Bad output is retried once, then replaced by a deterministic template.
- Branded **PDF** and chart attached to every email. Email preview, "send test to me", history and regenerate are in the UI.
- **Anomaly alerts**: any core metric moving more than X% (default 30%) vs its 7-day average, including "data stopped arriving" (−100%). Alerts are deduplicated.
- **Broken connector**: the error is logged and an email alert is sent (once a day), while the other connectors keep running.
- **"Ask your data"**: Claude writes SQL, which is parsed with sqlglot (single SELECT, only a virtual `metrics` table, blocked functions), forced to one client through an injected CTE, and run read-only with a 5s timeout. The SQL is shown to the user.
- **Goals** (week/month/quarter, above/below) with an end-of-period projection, and a **Slack daily digest**.

**For agencies (multi-tenant SaaS)**
- Organizations → clients → logins. **All clients overview** shows every client's revenue, spend, ROAS and conversion vs the last period, with health badges and open alerts.
- **White-label**: agency name, logo, brand colour and footer on the dashboard, emails and PDFs.
- **Team management**: add admins or client logins, reset passwords, deactivate or reactivate logins, and archive or restore clients (history is kept).
- **Accounts**: sign-up, profile, change password, and **forgot password by email** (single-use, 1-hour, hashed tokens).
- Public **landing page** with features, pricing and FAQ, plus one-click demo logins.

**Security**
- Connector credentials **encrypted at rest** (Fernet). Secrets are never returned by the API.
- bcrypt passwords and JWT auth. **Rate limits** on login (10 failures per 15 min), sign-up, password reset and AI questions.
- Role checks on every endpoint, covered by a permission-matrix test. Security headers on the API and the web app. Supabase RLS enabled with no public policies.
- Job locks so each scheduled job runs exactly once per client per period, even after downtime. HTTP retries with backoff on 429/5xx, and a currency-mismatch guard.

## Who can do what

| Action | Visitor | Client login (viewer) | Agency admin |
|---|:-:|:-:|:-:|
| Landing page, sign up, forgot password | ✓ | ✓ | ✓ |
| Dashboard, reports, PDF, alerts, CSV, Ask your data | | own business only | all clients |
| Change own name and password | | ✓ | ✓ |
| Generate/send reports, dismiss alerts, run checks | | | ✓ |
| Connect data sources, sync, settings, goals | | | ✓ |
| All-clients overview, branding, team, archive | | | ✓ |

Another agency's data is never visible: every lookup is scoped to the caller's organization, and a viewer's access is pinned to one client.

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    S[Stripe] & SH[Shopify] & G[GA4] & M[Meta Ads] & GA[Google Ads]
  end
  Sources -->|nightly, per-client timezone| C[Connectors]
  C -->|idempotent upsert| DB[(Postgres / Supabase<br/>daily_metrics)]
  DB --> API[FastAPI + APScheduler]
  API -->|KPIs, reports, alerts| WEB[Next.js dashboard]
  API -->|fact sheet| AI[Claude API]
  AI -->|5 bullets, numbers verified| API
  API -->|email + PDF| R[Resend / outbox]
  API -->|digest| SL[Slack]
```

```
backend/   Python 3.12 · FastAPI · SQLAlchemy 2 · APScheduler · Claude API · Resend · ReportLab · Matplotlib · sqlglot
web/       Next.js 14 (App Router) · TypeScript · Tailwind CSS · Recharts
backend/sql/schema.sql   Supabase schema with RLS
.github/workflows/ci.yml  pytest + typecheck + build + Docker on every push
```

## Testing

```bash
# Backend: 55 tests, including the role/permission matrix
docker build -t abr-api backend
docker run --rm -v "$PWD/backend:/app" -w /app abr-api python -m pytest -q
```

The tests cover:
- **Data:** re-syncing doesn't double numbers; a broken connector alerts while the others keep working.
- **Calculations:** AI summaries with unsupported numbers are rejected; KPI math; anomaly detection; the scheduler runs once per period.
- **Ask your data:** the SQL sandbox rejects unsafe queries and can't see other clients.
- **Permissions:** every endpoint checked for admin, viewer, another agency and anonymous callers.
- **Accounts and security:** forgot/reset password (single use), team rules (you can't lock yourself out, and there is always one active admin), archive/restore, login rate limiting, and security headers.

The whole app was also tested end to end in a real Chrome browser for every user type (visitor, agency admin, client viewer and a brand-new sign-up going from an empty workspace to its first emailed report), on desktop and mobile.

Before a client demo, it's still worth comparing one day's revenue in the dashboard with the Stripe dashboard by hand (same timezone).

## Connecting real accounts

| Source | What to enter in *Client settings → Data sources* |
|---|---|
| Stripe | Restricted key with read access to Balance transactions |
| Shopify | Shop domain + Admin API token from a custom app (scope `read_orders`) |
| GA4 | Property ID + service-account JSON; add the service-account email as *Viewer* in GA4 |
| Meta Ads | Ad account ID (`act_…`) + system-user token with `ads_read` |
| Google Ads | Customer ID (+ MCC ID) + OAuth refresh token; set `GOOGLE_ADS_DEVELOPER_TOKEN` and the OAuth client in `.env` |

Click **Save → Test connection → Backfill 90 days**.

## Deploying to production

The site and the API deploy separately: **Vercel** hosts the Next.js website, **Render** runs the FastAPI API (it needs an always-running process for the scheduler), and **Neon** (or Supabase) provides Postgres.

```
Browser → Vercel (Next.js, /api/* proxied) → Render (FastAPI + scheduler) → Neon Postgres
```

1. **Database:** create a free project on [neon.tech](https://neon.tech) and copy the connection string (`postgresql://…?sslmode=require`).
2. **API:** on [render.com](https://render.com), choose **New → Blueprint** and pick this repo. `render.yaml` creates the `abr-api` Docker service. Paste the Neon string into `DATABASE_URL`, and your Vercel URL into `APP_BASE_URL` and `CORS_ORIGINS`. `JWT_SECRET` and `ENCRYPTION_KEY` are generated for you. Leave `SEED_DEMO_ON_START=true` for a public demo, and set it to `false` for a real customer install.
3. **Website:** import the repo on [vercel.com](https://vercel.com), set **Root Directory = `web`**, and add the environment variable `API_URL=https://<your-render-service>.onrender.com`. Then deploy.
4. Optional: `ANTHROPIC_API_KEY` (AI summaries and Ask your data) and `RESEND_API_KEY` + `EMAIL_FROM` (real email delivery; otherwise emails are discarded on hosts with temporary disks).

Notes:
- Render's free plan sleeps after 15 minutes without traffic. The first request takes about 50s to wake it, and nightly jobs run when it wakes: missed days are synced automatically (up to 90). Use the Starter plan to keep the scheduler always on.
- Run **one** API instance (it runs the scheduler). Supabase works too: run `backend/sql/schema.sql` (tables are also created on start); it enables RLS with no public policies.
- Keep `ENCRYPTION_KEY` stable: changing it means re-entering every connector key.

To rebrand: set `NEXT_PUBLIC_PRODUCT_NAME` (or edit `web/lib/brand.ts`). Plans and prices are in `PLANS` at the top of `web/app/page.tsx`.

## CLI

```bash
docker compose exec api python -m app.cli backfill --client 1 --days 90
docker compose exec api python -m app.cli sync --client 1
docker compose exec api python -m app.cli weekly --client 1 --send
docker compose exec api python -m app.cli anomalies --client 1
docker compose exec api python -m app.cli create-admin --email you@x.com --password secret123 --org "My Agency"
```

Interactive API docs: **http://localhost:8000/docs** (or your `API_PORT`).

## Skills demonstrated

- **Backend engineering:** REST API design with FastAPI and Pydantic validation, SQLAlchemy 2 ORM on Postgres and SQLite, idempotent ETL, timezone-correct scheduling, and background jobs with distributed-safe locks.
- **Third-party integrations:** Stripe, Shopify GraphQL, Google Analytics 4, Meta Marketing API and Google Ads API, with retries and backoff.
- **Applied AI (LLM):** grounded generation (the model explains numbers the code computed), automatic validation of model output with retry and fallback, and natural-language-to-SQL behind a parser-based sandbox.
- **Security:** multi-tenant isolation, role-based access control, encrypted secrets, bcrypt and JWT, rate limiting, safe password-reset tokens, and SQL-injection-proof AI queries.
- **Frontend:** Next.js App Router, TypeScript, Tailwind, Recharts dashboards, responsive layout and white-label theming.
- **Data and reporting:** correct KPI math (ratios of sums), period-over-period comparison, anomaly detection, PDF and email rendering.
- **DevOps and quality:** Docker Compose, health checks, GitHub Actions CI, a pytest permission matrix, and end-to-end browser testing.

## Roadmap

- Subscription billing (Stripe Checkout + customer portal) wired to the pricing plans
- OAuth "Connect with Google/Meta" buttons instead of pasted tokens
- Scheduled monthly reports and custom KPI selection per client
