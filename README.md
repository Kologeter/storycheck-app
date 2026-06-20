# StoryCheck

[![CI](https://github.com/Kologeter/storycheck/actions/workflows/ci.yml/badge.svg)](https://github.com/Kologeter/storycheck/actions/workflows/ci.yml)
[![Security](https://github.com/Kologeter/storycheck/actions/workflows/security.yml/badge.svg)](.github/workflows/security.yml)
[![codecov](https://codecov.io/gh/Kologeter/storycheck/branch/main/graph/badge.svg)](https://codecov.io/gh/Kologeter/storycheck)
[![Ruff](https://img.shields.io/badge/lint-ruff-261230.svg)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)
[![React 18](https://img.shields.io/badge/react-18-61dafb.svg)](https://react.dev/)

A production-style **Telegram Mini App + bot** with a distributed Python backend and
**four payment rails** (Telegram Stars, TON Connect, Robokassa, Stripe). The product
use-case is an anonymous Instagram story viewer, but the interesting engineering is the
**payments + bot + mini-app + async task pipeline** that powers it.

> This repo is a cleaned, open-source cut of a real product. It’s primarily a **reference /
> portfolio** project — see [Scope & disclaimer](#scope--disclaimer) before deploying it.

## What this project demonstrates

- **Multiple real payment integrations** in one codebase — Telegram **Stars** (`XTR`),
  **TON Connect** (on-chain), **Robokassa** (signed webhooks), and **Stripe** — with
  signature verification, idempotency, and a unified webhook dispatcher.
- **Telegram Mini App + bot sharing one backend**: aiogram bot over webhooks, a React
  WebApp that reads `initData`, and a payment-status **WebSocket** push.
- **Distributed async backend**: FastAPI (API) + Celery worker/beat (scheduled story
  checks & broadcast fan-out) + Redis + PostgreSQL, with Playwright-based scraping behind
  rotating proxies and per-target **circuit breakers**.
- **Operational maturity**: Dockerised stack, GitHub Actions CI (lint + tests + build) and
  deploy, env-driven config, i18n (5 languages), SEO/JSON-LD, and a written
  [architecture](docs/ARCHITECTURE.md) / [API](docs/API.md) reference.
- **A security self-audit** ([docs/SECURITY-FINDINGS.md](docs/SECURITY-FINDINGS.md)):
  the codebase was reviewed across several passes; bugs and vulnerabilities found were
  either fixed or documented with remediation.
- **An incremental architecture refactor** ([docs/REFACTOR-PLAN.md](docs/REFACTOR-PLAN.md),
  [docs/adr/](docs/adr/)): the flat backend is being migrated into a layered `app/` package
  (config · logging · db · bot · providers · repositories) behind re-export shims, slice by
  slice, each keeping the suite green. Highlights: `pydantic-settings` with
  behaviour-preserving defaults, a `StoryProvider` interface with a network-free
  `MockStoryProvider`, an import-graph guard test, Prometheus `/metrics`, ruff + mypy +
  pre-commit + a [security-scanning workflow](.github/workflows/security.yml). See the
  [changelog](CHANGELOG.md).

## Architecture

```mermaid
flowchart LR
    subgraph TG[Telegram]
      Bot[Bot API / webhooks]
      MA[Mini App host]
      Stars[Stars / XTR]
    end
    User -->|/start, /buy| Bot
    User -->|opens| MA

    subgraph Backend
      API[FastAPI<br/>API + webhooks + aiogram]
      Worker[Celery worker/beat]
      API <-->|broker/results| Redis[(Redis)]
      Worker <--> Redis
      API -->|SQLAlchemy/asyncpg| PG[(PostgreSQL)]
      Worker --> PG
      API -->|Playwright + HTTP<br/>circuit breakers, proxies| Providers[Story providers<br/>storynavigation / storyviewer / IG]
    end

    MA -->|fetch /api/*| Frontend[React SPA<br/>served by nginx]
    Frontend --> API
    Bot --> API
    API -->|webhooks| Pay[Stripe · Robokassa · TON · Stars]
    API -->|WS status| MA
```

Monorepo layout:

```
storycheck/
├── backend/    FastAPI API + Celery worker/beat + aiogram bot (Python 3.12)
├── frontend/   React (CRA + craco) Telegram Mini App
├── docs/       ARCHITECTURE.md · API.md · SECURITY-FINDINGS.md
└── docker-compose.prod.yml   full stack
```

## Tech stack

| Layer | Tech |
|---|---|
| API / bot | FastAPI, Uvicorn, aiogram 3, Pydantic |
| Async / scheduling | Celery (worker + beat), Redis |
| Data | PostgreSQL, SQLAlchemy 2 (async) + asyncpg |
| Scraping | Playwright, instaloader, cloudscraper, BeautifulSoup |
| Payments | Telegram Stars, TON Connect, Robokassa, Stripe |
| Frontend | React 18, craco, antd, react-router, i18next, @tonconnect/ui-react |
| Infra | Docker Compose, nginx, GitHub Actions (CI + deploy) |

## Quick start (Docker)

```bash
cp backend/.env.example backend/.env.prod   # fill in real values
cp frontend/.env.example frontend/.env      # fill in real values
docker compose -f docker-compose.prod.yml up --build
```

Services: API on `:5001`, frontend on `:6000`, plus Redis and PostgreSQL.
Local dev: [backend/README.md](backend/README.md) · [frontend/README.md](frontend/README.md).

## Tests

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest                 # unit tests (no infrastructure required)
pytest -m integration  # endpoint/DB tests — needs PostgreSQL + Redis
```

The frontend is type-checked and linted by its production build (`CI=true npm run build`).
Both run on every push via [GitHub Actions](.github/workflows/ci.yml).

## Configuration

All config is via environment variables; `.env*` files are gitignored. Templates:
[`backend/.env.example`](backend/.env.example) · [`frontend/.env.example`](frontend/.env.example).

## Scope & disclaimer

- **Educational / reference use.** The product scrapes Instagram via a logged-in session,
  which violates Instagram’s Terms of Service and is brittle by design (Meta actively
  blocks scraping). You are responsible for how you deploy and use this code.
- **Don’t deploy the payment backend as-is to production** without reviewing
  [docs/SECURITY-FINDINGS.md](docs/SECURITY-FINDINGS.md) — some hardening (per-user
  `initData` auth, full idempotency) is documented but intentionally left open.
- Any credentials that ever appeared in this repo’s history have been **rotated** and are
  invalid. See [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
