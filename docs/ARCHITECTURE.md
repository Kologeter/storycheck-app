# StoryCheck — Architecture

StoryCheck is a Telegram-based service that lets users anonymously view Instagram
stories and highlights. It is delivered as a **Telegram bot** plus a **Telegram
Mini App** (web app opened inside Telegram), backed by a Python service that
scrapes Instagram content through several fallback providers and sells a premium
subscription via multiple payment rails.

The repository has two deployables:

- `backend/` — Python: FastAPI HTTP API + webhooks, an aiogram bot, and a Celery
  worker/beat pair, on PostgreSQL + Redis.
- `frontend/` — React (CRA/craco) single-page app served as static files; it is
  the Mini App UI and also the public marketing/SEO site.

---

## 1. High-level overview & end-to-end user flow

```
User → Telegram bot (/start) → "Open app" button → Mini App (React)
     → types an Instagram @username → backend scrapes stories/highlights
     → results rendered in the Mini App
     → optional: buy Premium (Stars / TON / Robokassa / Stripe)
     → subscription unlocks auto-notifications about new stories
```

1. **Onboarding.** The user opens the bot and sends `/start`. The bot
   (`bot_handlers.py`) upserts the user into PostgreSQL, sends a localized
   welcome message, and shows a reply keyboard with an **"Open app"** button that
   launches the Mini App at `SITE_URL` via `WebAppInfo`.
2. **Story lookup.** Inside the Mini App the user enters an Instagram username.
   The frontend calls `POST /api/getstory`. The backend resolves the profile and
   most recent stories through a chain of scraper providers and returns a JSON
   payload (`user_info`, `stories`, optionally `highlights`).
3. **Delivery.** Story/highlight media (images and videos) is returned as URLs (or
   CDN-prefixed data) and rendered directly in the Mini App. Highlights and
   highlight detail are fetched on demand via `POST /api/gethighlights` and
   `POST /api/detail`.
4. **Payment.** Story search itself is free. **Premium** (instant new-story
   notifications, turbo download, content saving, support) is a paid subscription.
   The Mini App offers Telegram Stars / TON / Robokassa / Stripe; the bot also
   sells Stars directly via `/buy`.
5. **Ongoing value.** Once subscribed, the user can enable notifications
   (`/notify`). A Celery batch job periodically re-checks watched usernames and
   pushes new-story alerts via the bot. A daily beat job reminds users whose
   subscription is about to expire.

---

## 2. Component architecture

```
                          ┌────────────────────────────────────────────┐
                          │              Telegram Cloud                 │
                          │   Bot API  •  Mini App host  •  Stars        │
                          └───────┬──────────────────────┬──────────────┘
       webhook updates / invoices │                      │ opens Mini App (WebApp)
                                  ▼                      ▼
   ┌───────────────────────────────────┐   ┌──────────────────────────────────┐
   │        FastAPI app (main.py)      │   │     Frontend (React SPA)         │
   │  • /api/webhook (Telegram)        │◄──┤  HomePage / Mini App UI          │
   │  • /api/getstory /gethighlights   │   │  fetch() → /api/*                │
   │  • /api/detail /api/start         │   │  WebSocket → /api/payment/status │
   │  • /api/subscription/price/*      │   │  Telegram.WebApp.openInvoice()   │
   │  • /api/payment/* (Stars/TON/     │   └──────────────────────────────────┘
   │       Robokassa/Stripe webhooks)  │
   │  • aiogram Dispatcher + routers   │
   │  • APScheduler (in-proc, webhook  │
   │       set/teardown on lifespan)   │
   └───┬───────────┬───────────┬───────┘
       │           │           │ enqueue Telegram updates / batch jobs
       │ SQLAlchemy│ Playwright │
       │  asyncpg  │ + HTTP     ▼
       ▼           ▼      ┌──────────────┐ broker/backend ┌───────────────────┐
 ┌───────────┐  ┌──────────────────────┐ │    Redis     │◄──────────────────►│  Celery worker    │
 │PostgreSQL │  │  Scraper providers   │ └──────────────┘                    │  (tasks.py)       │
 │ users     │  │ storynavigationapi   │                                     │  • process_update │
 │ payments  │  │ conn_to_story (PW)   │   ┌──────────────┐                   │  • send_notif.    │
 │ subscript.│  │ insta_viewer (IG API)│   │ Celery beat  │── schedule ──────►│  • reminders      │
 │ tg_stars  │  │ instagram_direct(PW) │   │ (tasks.py)   │                   │  shares bot/DB/   │
 └───────────┘  └──────────────────────┘   └──────────────┘                   │  scrapers w/ API  │
                          │                                                   └───────────────────┘
                          ▼  external HTTP
            storynavigation.com • storyviewer.com • i.instagram.com (+ proxies)
```

### 2.1 FastAPI API — `main.py`

The single FastAPI app is the HTTP entry point and the bot's webhook receiver.

- **Lifespan (`on_startup`)**: initializes the DB (`init_db()`), starts an
  in-process `AsyncIOScheduler` (APScheduler), and registers the Telegram webhook
  at `${SITE_URL}/api/webhook`. On shutdown it tears down the scheduler, deletes
  the webhook, and closes the bot session. (The two APScheduler jobs — periodic
  broadcast and subscription reminders — are currently commented out; scheduling
  is handled by Celery beat instead.)
- **CORS** is fully open (`allow_origins=["*"]`).
- **In-process `SimpleRateLimiter`** provides per-`user_id`+endpoint sliding-window
  rate limiting and a tiny 5-second response cache for hot endpoints.
- **aiogram wiring**: the same `Bot`/`Dispatcher` with `create_router()` and the
  Stars router are constructed here so the API can process Telegram updates
  directly when needed.

Key endpoint groups:

| Group | Endpoints | Purpose |
|---|---|---|
| Stories | `POST /api/getstory`, `/api/gethighlights`, `/api/detail` | Profile + stories + highlights lookup |
| Mini App session | `POST /api/start`, `/api/user/notify`, `/api/user/subscription-status`, `/api/delete_username` | Session bootstrap, notify toggle, status |
| Pricing | `POST /api/subscription/price`, `/price/user`, `/price/ton`, `/price/stars`, `/api/subscription/prices` | Geo/IP- and language-based pricing |
| Telegram | `POST /api/webhook` | Receives Bot API updates → Celery `process_update` (direct-processing fallback if Celery is down) |
| Payments | `POST /create-invoice`, `/api/payment/telegram-stars/*`, `/api/ton-payment*`, `/api/payment/robokassa/*`, `/api/payment/stripe/*`, unified `/api/payment/webhook` | Invoice creation + provider webhooks |
| Realtime | `WS /ws/payment/{user_id}`, `WS /api/payment/status` | Push payment status to the Mini App |
| Admin/ops | `/api/admin/*`, `/api/circuit-breaker-status`, `/api/reset-circuit-breaker`, `/api/debug/headers` | Diagnostics & manual triggers |

The unified `POST /api/payment/webhook` sniffs the request (content type,
`Stripe-Signature`, JSON shape, source IP) and dispatches to the correct
provider handler (`handle_stripe_webhook`, `handle_robokassa_webhook`,
`handle_ton_webhook`, `handle_telegram_stars_webhook`, or the generic Telegram
update handler). IP white-lists (`WHITE_LIST_IPS`, `WHITE_LIST_IPS_ROBOKASSA` in
`constants.py`) gate provider/Telegram traffic.

### 2.2 aiogram bot — `bot_handlers.py` + `stars.py`

`create_router()` builds the aiogram `Router` with the user-facing commands:

- `/start` — upsert user, localized welcome (`WELCOME_MESSAGES` covers ~11
  languages), and admin keyboard for users in `ADMIN_IDS`.
- `/buy` — sends a Telegram Stars invoice (`stars.create_stars_invoice`).
- `/notify` — toggles the `notify` flag in the DB.
- Admin-only flows: broadcast (`📣 Рассылка`, FSM state `UserStates.mail`),
  enqueue a broadcast Celery task, and "disable notifications for unsubscribed".

`stars.py` is a second aiogram router dedicated to the Telegram Stars payment
lifecycle: `pre_checkout_query` (always confirms), `successful_payment` (extends
the subscription by `PROBATION_PERIOD_DAYS`, records the payment, updates the
`telegram_stars_payments` row), plus admin commands `/stars_balance` and
`/stars_transactions` that call the Bot API directly.

Both routers are registered on the Dispatcher in **both** `main.py` and
`tasks.py`, so a Telegram update can be fed to the Dispatcher from either the
web process or a Celery worker.

### 2.3 Celery worker & beat — `tasks.py`, `celery_config.py`

`celery_config.py` builds the `celery_app` with Redis as both broker and result
backend (`redis://:<pwd>@redis:6379/0`). Notable config: late acks, restart on
worker loss, soft/hard time limits (15/16 min default), `max_tasks_per_child=500`
(memory-leak guard for Playwright), `prefetch_multiplier=1`, retries with a
60-second default delay.

`tasks.py` constructs its own `Bot` + `Dispatcher` (so workers can both send
messages and process updates) and defines:

| Task | Trigger | Role |
|---|---|---|
| `tasks.process_update` | webhook offload from `/api/webhook` | Validate the JSON update and feed it to the aiogram Dispatcher (with a `CELERY_TASK_TIMEOUT` guard). |
| `tasks.send_notifications` | beat / admin | Fan-out spawner: load users with `notify=True`, split into batches of 25, dispatch a child task per batch. |
| `tasks.process_user_batch` | spawned by above | Re-check a batch's watched usernames via `get_story_by_schedule_from_storyviewer` and push new-story alerts. |
| `tasks.send_subscription_reminders` | beat | Find subscriptions expiring in 1 day and message those users (bounded concurrency via semaphore). |
| `tasks.parse_user_stories` | *deprecated* | Old per-request scrape path; lookups now run inline in the API. |

The compose setup runs three backend replicas of the same image: `app`
(uvicorn), `celery` (`celery -A tasks worker --concurrency=1`), and
`celery-beat` (`celery -A tasks beat`).

### 2.4 PostgreSQL — `db_com.py`

Data access uses async SQLAlchemy over `asyncpg`
(`postgresql+asyncpg://…`), schema `public`. Core models:

- **`User`** — `telegram_id`, profile fields, `searched_username` (a `;`-joined
  list of watched usernames), `notify`, `subscription` (expiry datetime),
  `trial_notify_attempts`, `blocked`, `last_activity`, geo (`ip_address`,
  `country_code`).
- **`Payment`** — generic payment ledger across all providers (sum, invoice id,
  method, currency, status, raw provider payload as JSON).
- **`Subscription`** — per-`country_code`/language pricing rows (`price`,
  `currency`, `stars_amount`, `active`), seeded by `init_default_subscriptions()`.
- **`TelegramStarsPayment`** — Stars-specific state machine
  (`pending → success/failed`) with Telegram/provider charge ids.

`init_db()` creates tables, runs lightweight startup migrations
(`migrate_to_ip_pricing_on_startup`), and seeds default subscriptions. The module
also centralizes helpers for subscription checks, geo/IP pricing, USD↔Stars
conversion, the broadcast batch logic, and "bot blocked" handling
(`handle_bot_blocked_error` flips `User.blocked`).

### 2.5 Redis

Single Redis instance serving multiple roles: Celery broker + result backend,
and a general cache. (The lookup-level rate limiter and 5-second response cache
in `main.py` are in-process, not Redis-backed.)

### 2.6 Scraper / story-fetch layer

Story retrieval is a **provider chain with fallback and circuit breakers**:

- **`storynavigationapi.py`** — primary provider. Plain HTTP (`aiohttp`) client
  for `storynavigation.com` (`get-user-last-stories`, `get-user-highlights`,
  profile lookup). Implements per-username **circuit breakers** (open after N
  failures for `CIRCUIT_BREAKER_TIMEOUT` seconds, exponential backoff), base64
  media decoding, and CDN URL prefixing. `get_stories_with_fallback(username)` is
  the orchestrator the API calls: it checks availability, resolves the profile,
  collects stories + highlights, and normalizes them into the
  `{user_info, stories, highlights}` shape.
- **`conn_to_story.py`** — Playwright (headless Chromium) automation against
  `storyviewer.com` (`/api/data`, `/api/detail`). Adds an `AdaptiveRateLimiter`,
  a `ProxyManager` with rotation/cooldown, browser-context lifecycle management,
  and temp-file cleanup. Used for highlight detail
  (`detail_req_to_storyviewer_sync`) and as an alternate story source.
- **`instagram_direct.py`** — Playwright-driven direct Instagram access
  (`InstagramDirectAPI`, GraphQL/web-profile scraping). Used as the path when
  `test=true`.
- **`insta_viewer.py`** — direct Instagram private API client
  (`i.instagram.com/api/v1/...` for `web_profile_info`, `reel_media`,
  `highlights_tray`) with its own header-spoofing and proxy handling.

Provider selection in `/api/getstory`: when `test=true` it calls
`get_instagram_stories_direct`; otherwise it calls `get_stories_with_fallback`
(storynavigation primary). Each lookup retries up to 3 times with backoff, and a
`503` from a provider triggers longer "service blocked" backoff.

Proxies for Instagram requests are loaded from `proxy.txt` (one URL per line) and
toggled via `USE_PROXY` and the `PROXY_*` env vars.

### 2.7 Payments

Multiple rails, all funneled into the `Payment` ledger and the `subscription`
expiry on `User`:

- **Telegram Stars** (primary) — invoice via `bot.create_invoice_link`
  (`currency=XTR`), opened with `Telegram.WebApp.openInvoice` in the Mini App or
  `send_invoice` from the bot. Status tracked in `telegram_stars_payments`.
- **TON Connect** — `/api/ton-payment*`; on-chain transaction verification +
  notify endpoints.
- **Robokassa** — `/api/payment/robokassa/*` with IP white-list and signature
  checks.
- **Stripe** — optional (`STRIPE_*`), `/api/payment/stripe/*` with signed
  webhooks.

On a confirmed payment, the relevant handler extends `User.subscription` by
`PROBATION_PERIOD_DAYS`, writes a `Payment` row, and (for Stars/TON) pushes status
to the Mini App over the payment WebSocket. Admins receive failure notifications
(`notify_admins_*_payment_failed`).

### 2.8 Frontend (Mini App + SEO site) — `frontend/`

React SPA (react-router) with bilingual routes (`/`, `/ru`, `/es`, `/it`, `/ar`,
plus `/articles`, `/privacy`, `/terms`, `/payment`, `/success`). It reads the
Telegram user from `window.Telegram.WebApp.initDataUnsafe` and calls the backend
via relative `fetch('/api/...')` (proxied through nginx in production; via
`setupProxy.js` → `REACT_APP_API_PROXY` in dev).

- `config.js` centralizes all build-time `REACT_APP_*` config (site URL, bot URL,
  support contacts, Stripe publishable key, analytics tokens).
- `utils/pricing.js` holds pure pricing/formatting helpers extracted from
  `App.jsx`.
- Payment UIs: `TelegramStarsPaymentForm`, `TonConnectPaymentForm`/
  `TonConnectButton`, plus Robokassa/Stripe flows; payment status arrives over
  `WS /api/payment/status`.
- `components/Home.jsx` drives the search experience (`/api/start`,
  `/api/getstory`, `/api/detail`, language/geo detection, notify toggle).

---

## 3. Request lifecycle: story lookup

```
Mini App                FastAPI (/api/getstory)            Providers              DB
   │  POST {user_id,           │                              │                   │
   │   searched_username} ────►│                              │                   │
   │                           │ validate username (non-empty)│                   │
   │                           │ update_user_activity() ──────────────────────────►│
   │                           │ loop attempt 1..3:           │                   │
   │                           │   test? → get_instagram_     │                   │
   │                           │     stories_direct (PW)      │                   │
   │                           │   else → get_stories_with_   │                   │
   │                           │     fallback ───────────────►│ storynavigation   │
   │                           │                              │  (+circuit breaker)│
   │                           │                              │  fallback: PW /    │
   │                           │                              │  storyviewer / IG  │
   │                           │ if user_info present:        │                   │
   │                           │   write_to_db_searched_users ────────────────────►│
   │                           │   update_user_stories_async ─────────────────────►│
   │  ◄── {user_info, stories, │                              │                   │
   │       highlights}         │                              │                   │
   │  render media             │                              │                   │
```

On no data it returns `{"status":"not_found"}`; on a provider `503` it backs off
and retries, finally returning `{"status":"service_blocked"}`.

## 4. Request lifecycle: payment (Telegram Stars)

```
Mini App                 FastAPI                       Telegram          DB / Worker
   │ check subscription      │                            │                  │
   │  POST create-invoice ──►│                            │                  │
   │                         │ already subscribed? → return│                  │
   │                         │ convert price → stars       │                  │
   │                         │ save_telegram_stars_payment(pending) ─────────►│
   │                         │ bot.create_invoice_link ───►│                  │
   │  ◄── {invoice_link}     │                            │                  │
   │ Telegram.WebApp                                       │                  │
   │  .openInvoice() ─────────────────────────────────────►│ user pays Stars  │
   │                         │  pre_checkout_query ◄───────│                  │
   │                         │  answer(ok=True) ──────────►│                  │
   │                         │  successful_payment ◄───────│ (via /api/webhook│
   │                         │                            │  → Celery         │
   │                         │  extend subscription, save_payment,            │
   │                         │  mark tg_stars=success ───────────────────────►│
   │                         │  WS push 'paid' ──────────►│ (Mini App)        │
   │ /success                │                            │                  │
```

Webhook updates that carry payments arrive at `POST /api/webhook`, are enqueued
as `tasks.process_update`, and are fed to the aiogram Dispatcher in a worker
(with a direct-processing fallback in the web process if Celery is unavailable).

---

## 5. Scheduled jobs & caching

**Scheduled jobs (Celery beat / APScheduler):**

- `tasks.send_notifications` — periodic broadcast spawner: batches `notify=True`
  users and re-checks their watched usernames, pushing new-story alerts. Reports a
  run summary to `PRIMARY_ADMIN_ID`. Can also be triggered manually by an admin.
- `tasks.send_subscription_reminders` — reminds users whose subscription expires
  in ~1 day (daily cadence; bounded concurrency).
- The `app` process additionally runs APScheduler in-process (currently with its
  jobs commented out) and owns Telegram webhook registration on startup/shutdown.

**Caching:**

- In-process 5-second response cache + sliding-window rate limiting in
  `SimpleRateLimiter` (per `user_id`+endpoint) for hot Mini App endpoints.
- Per-username **circuit breakers** in `storynavigationapi.py` act as a negative
  cache, short-circuiting requests to a failing provider for
  `CIRCUIT_BREAKER_TIMEOUT` seconds.
- An on-disk **story cache** for fetched media (`STORY_CACHE_*` env vars: dir,
  TTL, size cap, purge interval) plus a Telegram `file_id` cache
  (`TG_FILE_ID_TTL_SECONDS`) to avoid re-uploading media.
- Redis backs the Celery broker/result backend and general caching.

---

## 6. Key environment variables (by concern)

See `backend/.env.example` and `frontend/.env.example` for the authoritative,
documented lists. Grouped overview (names only — fill real values locally):

**Runtime / logging**
`ENVIRONMENT`, `LOG_LEVEL`, `LOG_TO_FILE`, `LOG_FILE_PATH`, `LOG_*` rotation
settings.

**Database (PostgreSQL)**
`HOST`, `PORT`, `USER`, `PASSWORD`, `DATABASE`, `SCHEMA`, plus
`POSTGRES_USER`/`POSTGRES_PASSWORD`/`POSTGRES_DB` for the bundled compose service.

**Telegram bot / app**
`API_TOKEN` (from @BotFather), `ADMIN_IDS` (comma-separated; first = primary
admin / `PRIMARY_ADMIN_ID`), `SITE_URL` (public Mini App URL used for the
webhook), `WHITE_LIST_IPS` (Telegram/Robokassa source networks).

**Redis / Celery**
`REDIS_URL`, `REDIS_PORT`, `REDIS_DB`, `REDIS_PASSWORD`, `CELERY_BROKER_URL`,
`CELERY_RESULT_BACKEND`, `CELERY_TASK_TIMEOUT`.

**Scraping / proxies / timeouts**
`USE_PROXY`, `PROXY_FILE`, `PROXY_ROTATION_ENABLED`, `PROXY_*` cooldown/health
settings, `CIRCUIT_BREAKER_TIMEOUT`, `BROWSER_TIMEOUT`, `PLAYWRIGHT_TIMEOUT`,
`PLAYWRIGHT_BROWSERS_PATH`, `DOWNLOAD_TIMEOUT`, `API_MAX_RETRIES`,
`MAX_SERVER_ERROR_RETRIES`, the `ADAPTIVE_*` rate-limiter knobs.

**Subscriptions & payments**
`PROBATION_PERIOD_DAYS`, `STARS_PRICE`; Robokassa
(`ROBOKASSA_MERCHANT_LOGIN`, `ROBOKASSA_PASSWORD_1`, `ROBOKASSA_PASSWORD_2`,
`ROBOKASSA_IS_TEST`); Stripe (`STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`,
`STRIPE_WEBHOOK_SECRET`).

**Media delivery & cache**
`TELEGRAM_MEDIA_RETRY_*`, `MEDIA_DOWNLOAD_*`, `MAX_DOWNLOADS_PER_USER`,
`STORY_CACHE_*`, `TG_FILE_ID_TTL_SECONDS`.

**Concurrency / broadcast pacing**
`MAX_CONCURRENT_API_REQUESTS`, `API_REQUEST_DELAY`, `MAX_CONCURRENT_SENDS`,
`SEND_DELAY_SECONDS`, `TELEGRAM_REQUEST_TIMEOUT`.

**Frontend (build-time, `REACT_APP_*`)**
`REACT_APP_SITE`, `REACT_APP_ENV`, `REACT_APP_BOT_URL`,
`REACT_APP_SUPPORT_EMAIL`, `REACT_APP_SUPPORT_TELEGRAM`,
`REACT_APP_STRIPE_PUBLISHABLE_KEY`, `REACT_APP_TG_ANALYTICS_*`,
`REACT_APP_API_PROXY` (dev proxy target). These are baked into the static bundle —
only publishable/public values belong here.

---

## 7. Deployment topology

`docker-compose.prod.yml` builds one backend image and runs it as `app`
(uvicorn on `:5001`), `celery` worker, and `celery-beat`, alongside `redis`
(7-alpine, ACL-protected) and `postgres` (15-alpine), plus a `frontend` nginx
container (`:6000`) serving the built SPA and proxying `/api`. The `app` and
`frontend` services attach to an external `reverse-proxy` network for ingress;
everything else stays on the internal `default` network. Database and Redis
credentials are injected via `backend/.env.prod`.
