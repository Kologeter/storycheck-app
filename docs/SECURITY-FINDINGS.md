# Security & correctness findings

A multi-agent review of the codebase (find → adversarial verification) confirmed
the issues below. They are split into **fixed in this pass** and **open — require
your decision/coordination** (payment-critical changes that should be applied with
runtime testing against the real providers).

> ⚠️ Rotation reminder: the cleanup also found a **live Instagram session** and a
> **proxy credential** hardcoded in `insta_viewer.py` (now moved to env). That
> session/proxy and every previously-committed secret must be **rotated** — see the
> bottom of this file.

---

## ✅ Resolved in the engineering-hardening pass (PRs #2–#14)

A follow-up hardening effort (clean architecture → correctness/concurrency → tests) closed the
items below. Each landed behind CI with a regression test where testable; payment-flow changes
were behaviour-preserving and verified against a real Postgres (`docker-compose.test.yml`).

**Architecture (Phase 1):** `main.py` decomposed 3531 → ~430 lines into a layered `app/` package
(core / schemas / db / bot / providers / repositories / services / api with 8 router modules); the
aiogram Dispatcher and every route extracted; `pydantic-settings` config. `db_com.py` further
decomposed 3885 → ~3177 lines — all data-access + pure helpers moved into the repositories and the
`app/core/{geo,story_cache}.py` modules behind identity-verified re-export shims.

**Correctness & concurrency (Phase 2):**

| Finding (was open) | Sev | Fix |
|---|---|---|
| **IDOR** on `/api/user/subscription-status`, telegram-stars `/result`,`/status/{id}` | HIGH | initData HMAC verification wired in: subscription-status enforces a client `user_id` match when initData is present (PR #16); the payment-record reads are **fail-closed** via `require_telegram_user` (PR #22) — closes unauthenticated enumeration |
| Payment claim leak (claim released after a committed grant → retry re-runs it) | HIGH | `granted` flag gates `release_payment_claim` in all five Robokassa/TON/Stars handlers (PR #22) |
| Stripe create-payment-intent returned 500 (not 422) on invalid input | MED | non-JSON-serializable `ValidationError` ctx → `json.loads(e.json())` (PR #26) |
| `is_payment_processed` check-then-insert (TOCTOU) | HIGH | Atomic `claim_payment` — new `processed_payments` table, `INSERT … ON CONFLICT DO NOTHING` + release-on-failure, in both Robokassa handlers (PR #13) |
| TON & Telegram-Stars webhooks lack idempotency | MED | Same `claim_payment` on `transaction_id` / `telegram_payment_charge_id` (PR #14) |
| Subscription/trial read-modify-write races | HIGH | Atomic `UPDATE … WHERE … RETURNING` for trial-decrement + notify-toggle (PR #8) |
| `get_country_by_ip` blocking `urllib` in async | MED | `get_country_by_ip_async` via executor + per-IP cache (PR #7) |
| `convert_price_to_stars` hardcoded FX | MED | Centralised rate table + warn-on-unknown-currency (PR #7) |
| Stripe/TON `int(user_id)` unguarded | LOW | try/except → 400 (PR #9) |
| Unbounded circuit-breaker dicts | LOW | Bounded pruning (PR #10) |
| Full webhook payloads logged at info | LOW | Demoted to debug (PR #7) |
| Session leaks / `parse_user_stories` / `/api/debug/headers` | — | Confirmed already closed |

**Tests (Phase 3):** coverage gate + Codecov badge; backend service unit tests; the **real-DB
integration suite (concurrency, idempotency, repositories, routers) now runs in CI** against a
service Postgres; frontend Jest/RTL runs in CI. 144 unit + 21 integration green.

### Still open (need a decision / runtime conditions)

- `reset_trial_notify_attempts()` never called — product decision (free trial after a sub expires?).
- TON `boc` → `hash` mismatch — needs wiring + a test against a real wallet.
- `SimpleRateLimiter` per-process / `init_db` transaction / `ProxyManager` locks — infra (Redis) or
  lower-impact.
- Frontend depth (App.jsx split, default-user-2992, `AbortController`) — Phase 5.

---

## ✅ Fixed in this pass

| Area | File | What was wrong | Fix |
|---|---|---|---|
| Secret leak (critical) | `backend/insta_viewer.py` | Live Instagram session cookies (`sessionid`/`csrftoken`/`ds_user_id`) + a hardcoded auth proxy embedded in code | Cookies now read from `INSTAGRAM_COOKIES_JSON` env; proxy fallback creds removed |
| Dead code / PII | `backend/insta_viewer.py` | `getHighlights()` / `main()` were unrunnable (wrong call signatures, undefined names) and carried a real username | Deleted both functions |
| Payment correctness | `backend/main.py` (Stripe create) | `int(price*100)` truncates → 1-cent undercharge (19.99 → 1998) | Use `round(price*100)` |
| Secret in logs | `backend/main.py` (Robokassa webhook) | `logger.info` printed the hash string containing `ROBOKASSA_PASSWORD_2` | Removed that log; signature logs demoted to `debug` |
| TON payment bug | `frontend/src/App.jsx` | `formattedPrices` never set `user_id`, so TON notify/status sent `user_id=undefined` → backend 422, payment never credited | Added `user_id` to both price objects |
| Dead wiring | `backend/bot_handlers.py` | `Тест рассылки` handler had no button to trigger it | Added the button to the admin keyboard |
| Readability/correctness | `backend/storynavigationapi.py` | `decode_base64_url` annotated `-> str` but returned `None`; two bare `except:` | Return `''`; `except Exception:` |
| Off-by-one | `backend/conn_to_story.py` | `range(max_proxy_attempts + 1)` allocated an unreachable extra attempt; `range(0)` possible with empty proxy list | `range(max(1, get_proxy_count()))` |

---

## Payment-critical findings

The critical/high payment issues were addressed in pass 2 (below). They touch live
payment flows, so **validate them with runtime testing** (especially the TON on-chain
check against your real wallet) before relying on them.

### ✅ Fixed in pass 2

| Was | File | Fix applied |
|---|---|---|
| TON activates on unverified client hash (CRITICAL) | `backend/main.py` | `verify_ton_transaction()` via toncenter, **fail-closed**, gates all 4 TON activation paths. **You must set `TON_WALLET_ADDRESS` and validate the hash-matching against your wallet** — until configured, TON activation is refused (secure default). |
| Duplicate `/api/ton-payment` route (HIGH) | `backend/main.py` | Removed dead `create_ton_payment`; `handle_ton_payment` now serves the path (frontend no longer gets 422) |
| Admin HTTP endpoints unauthenticated (HIGH) | `backend/main.py` | `require_admin` dependency (`ADMIN_API_TOKEN`, fail-closed) on `/api/admin/*` + stats |
| Stars handler no amount validation (HIGH) | `backend/stars.py` | Require `currency==XTR`, `total_amount == pending stars_amount`, skip already-`success` (anti-replay) |
| No payment idempotency (MED) | `backend/db_com.py`, `main.py` | `is_payment_processed()`; Robokassa webhooks no-op on a repeated `InvId` |
| Duplicate stars functions in db_com (MED) | `backend/db_com.py` | Deleted the dead Payment-table set |

### Still open

| Sev | Item | Note |
|---|---|---|
| — | Telegram webhook `secret_token` | **Intentionally skipped** per your decision. The payment bypass it enabled is now blunted (TON verified, Stars amount-checked, Robokassa idempotent). For XFF hardening at the edge, run uvicorn with `--forwarded-allow-ips=<proxy-ip>`. |
| LOW | Full webhook payloads logged at `info` (`main.py` ~1462/1170/2837) | Demote to `debug`; log only `inv_id`/`user_id` |
| LOW | `App.jsx`/`Payment.jsx` WS+poll not cleaned up | Hold timers/ws in refs, clear in `useEffect`, one shared "settled" ref |
| LOW | `GET /api/debug/headers` echoes all headers | Gate behind `require_admin` or remove in prod |
| LOW | `tasks.py parse_user_stories` deprecated dead task | Remove |
| LOW | `storynavigationapi.humanize_time` same-day assumption | `strptime` yields year 1900 → "yesterday" branch dead; document or fix |

---

## Pass 3 — second bug-hunt round

### ✅ Fixed

- **insta_viewer**: `BasicAuth` crash for credential-less proxies; defensive profile parsing (`.get`).
- **db_com**: `save_user` no longer clobbers `country_code` with `None` on geo-API failure; `select_selected_username` uses `re.escape` (no regex injection); empty-string usernames filtered out of notify lists.
- **conn_to_story**: `cleanup_temp_files` no longer `rmtree`s the shared Playwright dir (was racing concurrent browsers → "Target closed" misread as proxy failure).
- **storynavigationapi**: `detail_req…` returns `{'items': []}` (its contract) instead of `None`.
- **main.py WS manager**: `connect()` closes a replaced socket; `send_payment_success` prunes dead sockets.
- **celery_config**: removed global `task_default_rate_limit='10/m'` (it throttled webhook processing and the broadcast fan-out).
- **tasks.py**: removed dead `parse_user_stories`.
- **Frontend TonConnectPaymentForm**: TON amount now fetched from `/api/subscription/price/ton` (was a hardcoded 2.5 USD/TON rate applied to any-currency price → up to ~95× overcharge); guards amount>0 and missing recipient; recipient wallet via `REACT_APP_TON_RECIPIENT`.
- **Frontend**: `Home.jsx` timeout branch matches `TimeoutError`; `HomePage` `<style jsx>` → `<style>` (styled-jsx not configured in CRA).

### Still open (lower impact / design)

| Sev | Item | Note |
|---|---|---|
| MED | `db_com` read-modify-write races (trial attempts / notify toggles) | Atomic SQL `UPDATE … WHERE … RETURNING` or `SELECT … FOR UPDATE` |
| MED | `db_com.get_country_by_ip` blocking `urllib` in async paths | Offload via `run_in_executor`; cache per-IP |
| MED | `convert_price_to_stars` hardcoded FX → inconsistent Stars prices | Compute at request time; reject unknown currencies |
| MED | `DynamicSEO` renders non-existent `t('seo.*')` keys | Add the `seo.*` key tree or use literals; reconcile with per-page Helmet |
| LOW | `Payment.jsx` WS opened before create-payment fetch; not closed on failure | Declare ws/timeout outside the `try`, close in `catch` (bounded by the 5-min timeout) |
| LOW | storynavigationapi off-by-one retry loops + stale circuit-breaker timestamp + unbounded breaker dict | Cosmetic / slow leak; align bounds, re-read time at open, prune expired entries |
| LOW | celery-beat has no `beat_schedule` and APScheduler jobs are commented out → recurring mailings never fire | Decide intent; wire `beat_schedule` or drop the beat service |
| LOW | `instagram_direct` brittle `_sharedData` string slicing | Use a JSON decoder if reactivated |

## Pass 4 — deep audit + actually running the code

Installing deps (Python 3.12) and running `import main` / `pytest` surfaced bugs that
static review and `py_compile` could not (the app failed to import).

### ✅ Fixed

- 🔴 **App could not import** — `main.py` referenced **undefined** Pydantic models
  `CreateTelegramStarsInvoice` and `TelegramStarsInvoiceResponse` (NameError in the
  route decorator at import). Defined both.
- 🔴 **TON endpoints crashed at call time** — `TonPaymentNotification`,
  `TonTransactionStatusRequest`, `TonTransactionStatusResponse` were used but never
  defined. Defined all three.
- 🔴 **Regression in my own TON gate** — `/api/ton-transaction-status` called
  `verify_ton_transaction(hash, 0)` → `value >= 0` always true (accepted any amount).
  Now passes the recorded transaction amount.
- **Test infra**: added `httpx` to `requirements.txt` (Starlette `TestClient` needs it);
  `conftest.py` now sets env **before** importing `main` and uses a valid-format token
  (it couldn't import otherwise); documented the **Python 3.12+** requirement.

### Still open (concurrency / design — verified, not auto-fixed)

| Sev | Item | Note |
|---|---|---|
| HIGH | **TON hash-format mismatch** | The frontend's `sendTransaction` returns a `boc`, not a tx `hash`; the backend verifies by `hash`. So TON activation is **fail-closed/non-functional** until you derive the hash from the boc (or have the wallet send it). Secure, but the happy path needs wiring + a test against your wallet. |
| HIGH | `is_payment_processed` is check-then-insert (TOCTOU) | Two concurrent identical webhooks can both pass. Add a UNIQUE index on the charge id / `INSERT … ON CONFLICT DO NOTHING`. |
| HIGH | Subscription/trial **read-modify-write races** (`db_com`) | Use atomic `UPDATE … WHERE … RETURNING` / row locks. |
| MED | TON paths lack idempotency (unlike Robokassa) | Add the same charge-id check before activation. |
| MED | `ProxyManager` / `AdaptiveRateLimiter` / circuit-breaker dicts mutated without locks | Add `asyncio.Lock` or move state to Redis. |
| MED | Some `db_com` functions don't use `async with` for the session → leaks on exception | Standardise on `async with AsyncSession(engine)`. |
| MED | `init_db` migrations not wrapped in a transaction / not idempotent on partial failure | Wrap + add idempotency checks. |
| MED | Duplicate Robokassa logic in two handlers (`handle_robokassa_webhook` + the dedicated route) | Refactor to a shared helper (both are real endpoints — don't delete either). |
| MED | Per-Celery-worker `Bot`/`Dispatcher` instances | Fine for sending; ensure only one path consumes webhook updates. |
| — | Test suite needs a live PostgreSQL/Redis (43 errors are the `TestClient` lifespan calling `init_db`) | Mock the lifespan or run against test infra for full coverage. |

## Pass 5 — fourth audit round (lifecycle / holistic)

### ✅ Fixed

- 🔴 **Trial attempts never persisted** — the broadcast's `finally` block decremented
  `trial_notify_attempts` but never `commit()`ed (the session rolled back on exit), so
  attempts never actually decreased; a redundant inline decrement also double-counted.
  Added the `commit()` and removed the inline call (now decremented once, persisted).
- **Unguarded diagnostic endpoints** — `/api/reset-circuit-breaker` and
  `/api/debug/headers` now require `require_admin`.
- **Error-detail leaks** — `/create-invoice` (500) and Stripe create-payment-intent
  (400) returned `str(e)` to clients; now generic messages (full error stays in logs).

### Still open

| Sev | Item | Note |
|---|---|---|
| HIGH | **IDOR on user-status endpoints** | `/api/user/subscription-status`, `/api/payment/telegram-stars/result` & `/status/{id}` accept a client `user_id` with no auth → anyone can read any user's subscription/payment status. Needs Telegram WebApp `initData` HMAC validation (same class as the skipped webhook secret-token). |
| HIGH | `reset_trial_notify_attempts()` is **defined but never called** | After a paid subscription expires, the user has no trial attempts left. Decide the intent and, if desired, call it from every activation path (stars/Robokassa/Stripe/TON). |
| MED | TON & Telegram-Stars webhook paths lack the idempotency check Robokassa has | Add `is_payment_processed`-style guards before crediting. |
| MED | Naive `datetime.utcnow()` comparisons + `>` vs `>=` expiry boundary | Consistent but tz-naive; pick aware datetimes and an explicit boundary. |
| MED | In-memory `SimpleRateLimiter` is per-process | Ineffective across multiple uvicorn workers; move to Redis. |
| LOW | DDL f-string in `_check_and_add_column` migration | Internal/constant args only (not user-reachable), but quote identifiers anyway. |
| LOW | Frontend: rapid-search race, recursive `checkTransactionStatus`, `message.destroy()` without key, `initDataUnsafe` → default user 2992, missing `AbortController` | UX/robustness; see round-2/4 notes. |
| LOW | Redis "stories sent" set updated after the batch (dup/lost-story race) | Update per-send. |
| LOW | Stripe webhook `int(user_id)` without try/except | Guard the conversion. |

> Verification this pass: deps installed (Python 3.12), `import main` succeeds, **pyflakes
> reports no undefined names in production code**, 13 unit tests pass (the 43 errors need a
> live PostgreSQL; 2 failures are self-referential test bugs).

## 🔑 Secrets to rotate (compromised — were committed)

Removing them from the repo does **not** un-leak them. Rotate all of:

- **Instagram account session** behind the `insta_viewer.py` cookies (change
  password / re-login / enable 2FA).
- **Telegram bot tokens** (@BotFather), **Stripe** `sk_live` + webhook secret,
  **Robokassa** passwords #1/#2, **PostgreSQL**, **Redis** (+ the separate Redis
  Cloud password), and the **proxy provider** credentials.
