# StoryCheck — backend

FastAPI + Celery + aiogram service that powers the StoryCheck Telegram bot and Mini App.

## Stack

- **FastAPI** / Uvicorn — HTTP API and payment webhooks (`main.py`).
- **aiogram** — Telegram bot handlers (`bot_handlers.py`).
- **Celery** worker + beat — scheduled story checks & broadcasts (`tasks.py`, `celery_config.py`).
- **PostgreSQL** via SQLAlchemy / asyncpg (`db_com.py`).
- **Redis** — Celery broker/backend and caching.
- **Playwright** + `instaloader` / `cloudscraper` / `beautifulsoup4` — story scraping
  (`insta_viewer.py`, `instagram_direct.py`, `conn_to_story.py`, `storynavigationapi.py`).
- Payments: Telegram Stars (`stars.py`), TON, Robokassa, Stripe (optional).

## Layout

```
backend/
├── main.py                 FastAPI app + bot wiring
├── bot_handlers.py         aiogram router
├── tasks.py                Celery tasks
├── celery_config.py        Celery app config
├── db_com.py               DB access layer
├── constants.py            env-driven constants (ADMIN_IDS, white-lists, …)
├── stars.py                Telegram Stars invoices
├── conn_to_story.py        story fetching orchestration
├── insta_viewer.py         Instagram viewer integration
├── instagram_direct.py     direct Instagram access
├── storynavigationapi.py   story navigation API client
├── handlers/               request/response models
├── tests/                  pytest suite
├── Dockerfile
└── .env.example
```

## Setup

> Requires **Python 3.12+** (the code uses PEP 701 f-strings that don't parse on ≤3.11).

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium        # if running scrapers locally
cp .env.example .env               # fill in real values

# API
uvicorn main:app --host 0.0.0.0 --port 5001 --reload

# Celery (separate terminals)
celery -A tasks worker --loglevel=INFO --concurrency=1
celery -A tasks beat   --loglevel=INFO
```

Requires running **PostgreSQL** and **Redis** instances (see the root
`docker-compose.prod.yml` for a ready-to-use setup).

## Configuration

See [`.env.example`](.env.example) for every supported variable (database, Redis,
bot token, `ADMIN_IDS`, proxies, payment providers, rate limits, caching, logging).

Proxies are read from the file named by `PROXY_FILE` (default `proxy.txt`,
gitignored) — one `http://user:pass@host:port` URL per line. See `proxy.txt.example`.

## Tests

```bash
pytest
```
