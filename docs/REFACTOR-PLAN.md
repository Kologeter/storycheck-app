# StoryCheck Backend — Phase 1 Refactor Blueprint

> **Status: execution-ready.** Follow it slice by slice (Section 5). This document is the
> output of a multi-agent analysis (5 parallel readers → synthesis → adversarial
> completeness review). The adversarial pass caught several *silent behavior-change traps*
> in a naive config consolidation; those corrections are folded into Sections 4–6 below and
> marked **⚠ behaviour**.

The backend today is a flat module set under `backend/`: `main.py` (~3.5k lines, FastAPI app
+ payments + bot wiring), `db_com.py` (~3.8k lines, ORM + data access + media delivery +
provider orchestration), `tasks.py` (Celery), `celery_config.py` (`celery_app` singleton),
`bot_handlers.py` (`create_router()` factory), `stars.py` (aiogram Router + Stars payments),
`constants.py`, the four story providers (`conn_to_story.py`, `storynavigationapi.py`,
`insta_viewer.py`, `instagram_direct.py`), `logger_config.py` (+ orphan `logger.py`), and
`handlers/{models,invoice_models}.py` (Pydantic). The live import graph is an **acyclic DAG**;
the prime directive of this refactor is to **keep it acyclic** by making `app/core/*` and
`app/bot/instance.py` pure leaves.

**Guiding rule:** every slice is leaf-first, keeps the old module importable via a *re-export
shim* (never a copy), and ends green on the import-smoke + `pytest` harness (Section 5). No
runtime behaviour changes except where marked **⚠ behaviour** — each such change is a
deliberate decision recorded in that slice's commit.

---

## 1. Target package tree

```
backend/app/
├── main.py                          # thin: create_app() factory + lifespan; NO business logic
├── core/
│   ├── config.py                    # pydantic-settings Settings + cached settings() (LEAF)
│   ├── celery.py                    # celery_app singleton (imports only config)
│   ├── logging.py                   # setup_logging()/get_logger() (replaces logger_config.py)
│   ├── security.py                  # require_admin dep, IP-whitelist, initData HMAC verify
│   └── exceptions.py                # ProviderError, StoryNotFound, PaymentError, ...
├── bot/
│   ├── instance.py                  # get_bot() -> single shared Bot(token=...) (LEAF)
│   ├── dispatcher.py                # build_dispatcher() -> Dispatcher w/ both routers
│   ├── keyboards.py                 # reply/inline/admin keyboards from settings.site_url
│   └── handlers/{commands.py, stars.py}
├── db/
│   ├── base.py                      # Base = declarative_base(MetaData(schema="public")) (LEAF)
│   ├── session.py                   # async engine + async_session + get_session() dep
│   └── models/{user,payment,stars_payment,states}.py
├── repositories/{user_repo,subscription_repo,payment_repo,media_cache_repo}.py
├── schemas/{user,invoice,payment}.py
├── providers/                       # STORY fetching (Instagram), NOT payments
│   ├── base.py                      # StoryProvider Protocol + StoryResult dataclasses
│   ├── chain.py                     # ProviderChain (ordered fallback)
│   ├── {cloudscraper,storynavigation,insta_viewer,instagram_direct}_provider.py
│   ├── mock_provider.py             # MockStoryProvider (fixture-backed, network-free)
│   └── _internal/                   # raw impls moved verbatim (conn_to_story is base of the other two)
├── payments/                        # MONEY providers (inline in main.py/stars.py today)
│   └── {base,robokassa,stripe,ton,stars}.py
├── services/{story,delivery,subscription,payment,notification,reminder}_service.py
├── tasks/{updates,batch,notifications,reminders}.py
└── api/
    ├── deps.py                      # get_session, require_admin, rate_limiter
    └── routers/{stories,users,subscription,webhook,payments_robokassa,
                 payments_stripe,payments_ton,payments_stars,payments_ws,admin}.py
```

---

## 2. Symbol → target mapping (summary)

- **`main.py`**: 14 inline Pydantic models → `app/schemas/{user,payment}.py`; ~40 routes → the
  11 routers; `ConnectionManager`/`manager` → `services/notification_service.py`;
  `SimpleRateLimiter`/`rate_limiter` + `require_admin` → `api/deps.py` (+ `core/security.py`);
  `verify_ton_transaction` → `payments/ton.py`; `Bot`/`Dispatcher`/keyboards → `app/bot/*`;
  `FastAPI(...)`/`on_startup` → `app/main.py::create_app()`.
- **`db_com.py`**: ORM models → `app/db/models/*`; engine/`Base` → `app/db/{session,base}.py`;
  pure reads/writes → `repositories/*`; media send/download → `services/delivery_service.py`;
  provider-orchestration calls → `services/story_service.py` (via `ProviderChain`);
  `convert_usd_to_stars`/`convert_price_to_stars` → `services/subscription_service.py`.
- **providers** (`conn_to_story`, `storynavigationapi`, `insta_viewer`, `instagram_direct`) →
  `app/providers/_internal/*` verbatim + thin adapters implementing `StoryProvider`.
- **payments** (inline today): TON/Robokassa/Stripe/Stars logic → `app/payments/*`.
- **`handlers/`** Pydantic → `app/schemas/*`; **`constants.py`/`logger_config.py`/
  `celery_config.py`** → `app/core/*`; **`tasks.py`** → `app/tasks/*` (+ `reminder_service`).
- **`logger.py`** → DELETE (orphan; opens `logs.txt` at import, nothing imports it).

### ⚠ Verified external consumer — `backend/migrate_db.py`
`migrate_db.py:12` does `from db_com import AsyncSession, User, engine, logger, select`. It is an
ops script **not covered by pytest**. Slices 5/7 db_com shims MUST re-export those exact five
names, and the import-smoke harness MUST include `python -c "import migrate_db"`.

### ⚠ Verified internal consumer — `bot_handlers.py`
`bot_handlers.py` does `from stars import create_stars_invoice`. When `stars.py` splits, keep
`create_stars_invoice` (a message handler) and `get_stars_product` importable at a stable path
and update `bot_handlers`' import **in the same slice**.

---

## 3. StoryProvider interface

A single normalized return contract decouples services from raw provider quirks. Every provider
already returns the same loose shape `{user_info, stories:[{id,media_type,source,taken_at}],
highlights:[...]}`; `StoryResult` formalizes it.

```python
# app/providers/base.py
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

@dataclass(frozen=True)
class StoryItem:
    id: str
    media_type: str          # "image" | "video"
    source: str              # CDN-prefixed / decoded URL
    taken_at: str | None = None

@dataclass(frozen=True)
class UserInfo:
    user_id: str | int | None
    username: str | None
    is_private: bool = False
    full_name: str | None = None
    profile_pic_url: str | None = None
    # ...followers/following/posts/biography as optional

@dataclass(frozen=True)
class StoryResult:
    user_info: UserInfo
    stories: list[StoryItem] = field(default_factory=list)
    highlights: list[dict] = field(default_factory=list)
    provider: str = ""       # telemetry: which provider produced this

@runtime_checkable
class StoryProvider(Protocol):
    name: str
    async def is_available(self) -> bool: ...
    async def fetch_stories(self, username: str) -> StoryResult | None: ...
    async def fetch_highlights(self, username: str, user_id: str | int | None = None) -> list[dict]: ...
    async def fetch_highlight_detail(self, username: str, highlight_id: str) -> StoryResult | None: ...
```

**Adapters** (one line each): `cloudscraper_provider` wraps `conn_to_story.req_to_storyviewer_*`
(primary, first in chain); `storynavigation_provider` wraps
`storynavigationapi.get_stories_with_fallback`/highlights/detail (`is_available()` delegates to
its circuit breaker); `insta_viewer_provider` wraps `insta_viewer.getID`/`fetch_new_stories`
(Redis + aiohttp injected via constructor); `instagram_direct_provider` wraps
`instagram_direct.get_instagram_stories_direct` (**⚠ live-called today** — see Section 6 R11);
`mock_provider` returns deterministic `StoryResult` from `app/providers/fixtures/*.json` with
**zero network/Playwright/Redis** — selected when `settings.testing` or `STORY_PROVIDER=mock`
(used by demo mode + E2E).

`ProviderChain(providers)` iterates in order `[cloudscraper, storynavigation, insta_viewer,
(instagram_direct)]`, skips `not is_available()`, swallows per-provider exceptions, returns the
first non-empty `StoryResult` — reproducing today's fallback order exactly.

---

## 4. Settings (pydantic-settings) — behaviour-preserving defaults

`Settings(BaseSettings)` in `app/core/config.py`, wrapped in `@lru_cache` `settings()` so it is a
singleton evaluated on **first access** (after `load_dotenv()`/env is set — preserves the
conftest "env before import" contract). ~90 config vars become fields. The full field list lives
in the code; the table below records only the **decisions that differ from a naive consolidation**
— each default is chosen to be *behaviour-preserving when the env var is unset*. The "desired ops
value" goes in `.env.example`, NOT in the field default.

| Field | Behaviour-preserving default | ⚠ Note |
|---|---|---|
| `probation_period_days` | **7** | Code default is 7 in both stars.py & main.py; there is NO code default of 30. 30 belongs in `.env.example` only. |
| `log_level` | **DEBUG** | Code default is DEBUG (logger_config + main). INFO is the desired ops value → `.env`. |
| `use_proxy` | **true** | Code default is true (conn_to_story). false is the desired ops value → `.env`. |
| `story_download_timeout` / `media_download_timeout` | **30** / **60** | Do NOT merge into one `download_timeout=10`: conn_to_story scrape=30 and db_com media=60 are semantically different. |
| `send_max_concurrent` / `batch_max_concurrent` | **2** / **5** | db_com send path=2, tasks batch path=5 are different paths; keep two fields. |
| `batch_request_delay` / `scraper_initial_delay` | **1.0** / **1.5** | `API_REQUEST_DELAY` is a THIRD dual-default (caught by the verification workflow): db_com batch loop=1.0, conn_to_story AdaptiveRateLimiter initial=1.5. One env field, two properties. |
| `celery_task_timeout` | **60.0** | Behaviour-preserving: the sole legacy consumer (tasks.py) used `os.getenv(..., "60.0")`. NOT 120. |
| `robokassa_is_test` (bool) / `robokassa_payment_url` (env) | — | ⚠ minor: pydantic bool widens truthiness beyond the legacy literal `"1"` (unset/`"0"` preserved); `ROBOKASSA_PAYMENT_URL` is newly env-overridable (default unchanged). Both edge-case/additive. |
| `test_flag` (`str \| None`) | **None** | The lowercase `test` env is 3-valued: main.py:772/954 compare `== "true"`, main.py:3930 compares `== "false"`. A bool would invert the 3930 branch when unset. Keep raw string + exact compares (or `is_test_true`/`is_test_false` helper props). |
| `db_schema` | `"public"` (**unused**) | SCHEMA env is read but never applied today (`MetaData(schema="public")` is hardcoded). Keep hardcoded `"public"`; do NOT wire `db_schema` into the metadata without flagging it. |
| app redis `redis_host/redis_port/redis_db` | `localhost`/`6379`/`0` | Matches db_com:2175. db_com:869 had NO defaults (built a broken `:None` URL when unset) — giving it sane defaults is a latent-bug fix; flag it. `REDIS_URL` env holds a *hostname* today, so `redis_host` is the right name. |
| celery broker/result fallback | `redis://:{pw}@redis:6379/0` | **Hardcode host `redis`** (celery ignores REDIS_URL/PORT/DB today). Honor `CELERY_BROKER_URL`/`CELERY_RESULT_BACKEND` env overrides when set. Keep celery redis config independent from app redis. |
| `db_port` | `5432` | The only LIVE DSN is portless (db_com:68); main's ported DSN is dead. Default 5432 keeps parity (conftest doesn't set PORT). |
| `api_token`, `site_url`, `stars_price` | **required** | Become import-time `ValidationError` if unset — desirable fail-fast. **Requires the pre-Slice-1 conftest commit** (Section 5). |

Computed properties: `primary_admin_id`, `database_url` (single portless-equivalent ported DSN),
`effective_celery_broker_url`/`_result_backend` (env-or-`redis` fallback), `api_url`,
`browser_timeout_ms`/`playwright_timeout_ms`, `log_file_level_effective`. Split the
`WHITE_LIST_IPS` name collision into `telegram_ip_whitelist` (CIDR consts),
`configured_ip_whitelist` (env), `robokassa_ip_whitelist` (consts).

---

## 5. Incremental migration plan

**Verification harness, run at the end of EVERY slice** (must stay green):
- Import smoke under `TESTING=1`: `python -c "import app.main"`, legacy `python -c "import main"`
  (until Slice 12), `python -c "import migrate_db"`, and `python -c "import app.tasks"` (celery autodiscover).
- `pytest backend/tests -q`.
- **Graph guard** `tests/test_import_graph.py`: assert `app.core.*` and `app.bot.instance` import
  no `app.db`/`app.services`/`app.providers`/`app.payments`/`app.repositories`; assert
  `app.providers._internal.*` import none of those either (intra-`_internal` edges
  conn_to_story ← storynavigation/instagram_direct are allowed).

| Slice | Moves | Shim | Key risk |
|---|---|---|---|
| **0** Scaffold | empty `app/` tree; delete orphan `logger.py`; add graph-guard + smoke tests | none | confirm `logger.py` truly orphan (`git grep "import logger\b"`) |
| **pre-1** conftest | add `SITE_URL`, `STARS_PRICE`, `PORT` to conftest `setdefault` block **before** `from main import` | — | these become required in Slice 1 |
| **1** `core/config.py` | all config consts → `Settings` (behaviour-preserving defaults, Section 4) | old modules set `API_TOKEN = settings.api_token` etc. (same names, import-time) | required fields; divergent defaults |
| **2** `core/logging.py` | `logger_config.setup_logger` → `setup_logging`/`get_logger` | `logger_config.py` re-exports | no double handlers |
| **3** `core/celery.py` | `celery_app` → here (env-honoring + `redis` fallback) | `celery_config.py` re-exports | ⚠ celery redis behaviour |
| **4** `schemas/*` | `handlers/*` + 14 inline `main.py` models | `handlers/*` + `main.py` re-export | request bodies validate identically |
| **5** `db/*` | `Base`, 4 ORM models, `UserStates`, engine | `db_com` re-exports incl. `AsyncSession,select,engine,User,logger` for **migrate_db** | ONE engine only |
| **6** `bot/*` | collapse 3 `Bot(token=...)` → one `get_bot()`; keyboards | `main.bot`/`db_com.bot`/`tasks.bot` bind it | `assert main.bot is db_com.bot is tasks.bot`; `patch("main.bot")` still valid |
| **7** `repositories/*` | pure DB reads/writes out of db_com | `db_com` re-exports | — |
| **8** `providers/*` | 4 scrapers → `_internal/*` + adapters + chain + mock | old paths re-export callables | ⚠ instagram_direct live-called main.py:773/3931 |
| **9** `payments/*` | TON/Robokassa/Stripe/Stars logic | `main.py` imports new names; `stripe.api_key` set lazily here | payment tests green |
| **10** `services/*` | story/delivery/subscription/payment/notification/reminder | re-export `manager`,`ConnectionManager`,`convert_*_to_stars` | ws + subscription tests |
| **11** `api/routers/*` + `deps.py` | all routes; `require_admin`/rate limiter | `main.py` does `include_router(api_router)` | path/status parity (test_api_endpoints) |
| **12** `tasks/*` + thin `main.py` + retire shims | split tasks; `create_app()`; keep top-level `main.py` re-exporting `app,bot,celery_app,manager` for conftest; delete Slice 1–10 shims | — | `celery -A app.tasks` registers 4 tasks |

---

## 6. Risk register

| # | Risk | Mitigation |
|---|---|---|
| R1 | New circular imports — `db_com` is a universal leaf; if `core/config`, `core/celery`, `bot/instance` import a domain module, cycles form. | Hard rule: `core/*` + `bot/instance` import only stdlib/3rd-party + `core.config`. Enforced by `test_import_graph.py` (Slice 0). |
| R2 | Provider → db_com back-edge. | Providers stay strict leaves; Redis/aiohttp/session injected via constructor from `story_service`. Graph guard covers `providers.*`. |
| R3 | Three `Bot(token=...)` (main:216, db_com:59, tasks:30) → one risks `from main import bot` / `patch("main.bot")` and aiogram session sharing. | `get_bot()` cached singleton; all three modules bind it; `assert main.bot is db_com.bot is tasks.bot`; keep `bot` name in `main`. |
| R4 | Dual dispatcher / double router attach (main + tasks each build a Dispatcher). | `build_dispatcher()` single builder; main (webhook) & tasks (celery) each call it — two dispatchers in two processes is intentional. `stars_router` is a module singleton. |
| R5 | Import-time side effects: valid-format token before import, `stripe.api_key` when key present, keyboards from `site_url`, engine built, log file handler, conftest env-before-import. | `settings()` is lazy `lru_cache`. Stripe key set in `payments/stripe.py` init. Keyboards read `settings.site_url` at module load. |
| R6 | Required-secret fail-mode change (`api_token`/`site_url`/`stars_price`). | Fail-fast is the goal; pre-Slice-1 conftest commit supplies them. |
| R7 | ⚠ Celery redis fallback host. | Hardcode `redis` host in computed fallback; honor `CELERY_BROKER_URL` env; document that celery ignores REDIS_URL/PORT/DB. |
| R8 | `USER` env collides with shell `$USER`. | Field `db_user` aliased to `USER`; doc recommends migrating to `DB_USER`; conftest pins `USER=test`; prod-startup assertion. |
| R9 | `WHITE_LIST_IPS` name collision (CIDR consts vs env). | Split into `telegram_ip_whitelist` / `configured_ip_whitelist` / `robokassa_ip_whitelist`; update all call sites in Slice 11. |
| R10 | Shim drift / two sources of truth (two engines, two `convert_*`). | Each slice DELETEs the original and replaces with a re-export; Slice 12 removes shims; `assert is` identity tests. |
| R11 | ⚠ `instagram_direct` is **live-called** at main.py:773 & 3931 (gated by lowercase `test` flag), not only commented out in db_com:2216. | Preserve those two call paths exactly through Slice 11, or explicitly decide to drop them and flag it. Keep chain order identical unless explicitly enabled. |
| R12 | ⚠ lowercase `test` flag is 3-valued; a bool inverts the main.py:3930 (`== "false"`) branch when unset. | Model as `str \| None`; preserve exact string compares per call site. |
| R13 | `migrate_db.py` (ops script, not in pytest) imports 5 names from db_com. | Slice 5/7 shims re-export `engine, AsyncSession, select, User, logger`; smoke runs `import migrate_db`. |
| R14 | conftest `mock_conn_to_story` patches non-existent `main.req_to_storyviewer` (main only imports `detail_req_to_storyviewer_sync`). | Pre-existing dead test wiring; fix the fixture during Slice 8 or document it. |

---
*Generated by the `backend-refactor-blueprint` workflow (5 readers → synthesis → adversarial
verification) and hand-reconciled against the verifier's findings. Run id on file in the session
transcript.*
