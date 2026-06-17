# API Reference

This document describes the HTTP API and Telegram bot interface for StoryCheck.

The backend is a FastAPI application (`backend/main.py`) that also runs an aiogram-based Telegram bot via webhook. Bot handlers live in `backend/bot_handlers.py` (general commands) and `backend/stars.py` (Telegram Stars payments).

- CORS is fully open (`allow_origins=["*"]`).
- Admin actions are gated by `constants.ADMIN_IDS` (loaded from the `ADMIN_IDS` env var).
- IP whitelists come from `constants.WHITE_LIST_IPS` (Telegram, CIDR subnets) and `constants.WHITE_LIST_IPS_ROBOKASSA` (Robokassa, exact IPs).
- Several payment-activation endpoints grant a subscription of `PROBATION_PERIOD_DAYS` (env, default 7) days.

---

## HTTP Endpoints

### Stories / Instagram

#### `POST /api/getstory`
Fetch a user's Instagram stories.

- **Body** (`GetUser`): `{ "user_id": int, "searched_username": str | null }`
- **Behavior**: Validates `searched_username` is non-empty; retries up to 3 times. Uses `get_instagram_stories_direct` when env `test == "true"`, otherwise `get_stories_with_fallback`. Persists searched user and stories on success.
- **Response**: Stories payload (`{ "user_info": ..., "stories": [...] }`) on success, or an error object such as `{ "error": ..., "status": "invalid_input" | "not_found" | "service_blocked" | "api_error" | "error" }`.
- **Auth**: None.

#### `POST /api/gethighlights`
Fetch a user's Instagram highlights together with stories.

- **Body** (`GetUser`): `{ "user_id": int, "searched_username": str | null }`
- **Behavior**: Rate-limited to 10 requests / 60s per `user_id`. Retries up to `API_MAX_RETRIES` (env, default 3). Combines highlights + stories.
- **Response**: `{ "user_info": {...}, "highlights": [...], "stories": [...] }`, or an error object with `status` of `invalid_input`, `rate_limited`, `not_found`, `circuit_breaker_open` (includes `retry_after`), `error`, or `max_retries_exceeded`.
- **Auth**: None (per-user rate limit only).

#### `POST /api/detail`
Fetch detailed contents of a highlight / story set.

- **Body** (`DetailUser`): `{ "user_id": int, "highlight_id": str | null, "username": str | null }`
- **Behavior**: Uses `detail_req_to_storynavigation_sync` when env `test == "true"`, otherwise `detail_req_to_storyviewer_sync`.
- **Response**: Provider detail payload (e.g. `{ "items": [...] }`).
- **Auth**: None.

#### `POST /api/delete_username`
Remove a username from a user's searched-usernames list.

- **Body**: `{ "user_id": int, "username": str }`
- **Response**: `{ "success": true }` or `{ "success": false, "error": ... }`.
- **Auth**: None.

### Users / Subscription Status

#### `POST /api/start`
Initialize / upsert a user on Mini App launch.

- **Body** (`InitData`): `{ "user_id": int, "username": str?, "first_name": str?, "last_name": str?, "language_code": str? }`
- **Behavior**: Rate-limited to 2 requests / 10s per `user_id`, cached ~5s. Captures client IP from headers.
- **Response**: User notify-info object (from `get_user_notify`).
- **Auth**: None.

#### `POST /api/user/notify`
Toggle a user's story-notification setting.

- **Body** (`NotifyData`): `{ "user_id": int }`
- **Response**: `{ "success": bool, "status": "subscription_active" | "subscription_expired" | "trial_active" | "trial_expired", "had_subscription": bool, "trial_attempts": int | null }`
- **Auth**: None.

#### `POST /api/user/subscription-status`
Return a user's current subscription/trial status.

- **Body**: `{ "user_id": int }`
- **Behavior**: Rate-limited to 3 requests / 10s per `user_id`, cached ~5s.
- **Response**: `{ "success": bool, "status": "subscription_active" | "subscription_expired" | "trial_active" | "trial_expired", "has_subscription": bool, "subscription_expires": ISO8601 | null, "trial_attempts": int | null }`, or `{ "success": false, "error": ... }`.
- **Auth**: None.

### Pricing

#### `POST /api/subscription/prices`
Return all subscription prices for all languages.

- **Body**: None.
- **Response**: `{ "prices": { "<language_code>": { "price": float, "currency": str, "description": str, "stars_amount": int } } }`
- **Auth**: None.

#### `POST /api/subscription/price/user`
Return the subscription price for a user (resolved by stored country / IP).

- **Body** (`UserPriceRequest`): `{ "user_id": int }`
- **Behavior**: Rate-limited to 5 requests / 10s per `user_id`, cached ~5s.
- **Response**: `{ "country": str, "language": str, "price": float, "currency": str, "description": str, "stars_amount": int }`. `404` if no subscription found.
- **Auth**: None.

#### `POST /api/subscription/price`
**Deprecated** — return price by language code. Prefer `/api/subscription/price/user`.

- **Body** (`LanguageRequest`): `{ "language_code": str }` (`ru, en, es, de, fr, it, pt-br, tr, uz, ar, uk`; falls back to `en`)
- **Response**: `{ "language": str, "price": float, "currency": str, "description": str, "stars_amount": int }`. `400` if empty; `404` if no subscription.
- **Auth**: None.

#### `POST /api/subscription/price/ton`
Return the subscription price denominated in TON.

- **Body** (`UserPriceRequest`): `{ "user_id": int }`
- **Behavior**: Rate-limited to 5 requests / 10s per `user_id`, cached. TON/USD rate is hardcoded (`2.00`).
- **Response**: `{ "country": str, "language": str, "price": float (TON), "currency": "TON", "description": str, "price_usd": float, "exchange_rate": float }`. `404` if no subscription.
- **Auth**: None.

#### `POST /api/subscription/price/stars`
Return the subscription price in Telegram Stars.

- **Body** (`UserPriceRequest`): `{ "user_id": int }`
- **Behavior**: Rate-limited to 5 requests / 10s per `user_id`, cached. Uses `77 Stars = 1 USD`.
- **Response**: `{ "country": str, "language": str, "price": int (stars), "currency": "XTR", "description": str, "price_usd": float, "exchange_rate": 77, "stars_amount": int }`. `404` if no subscription.
- **Auth**: None.

### Payments — Creation

#### `POST /create-invoice`
Create a generic Telegram Stars invoice link via the Bot API.

- **Body** (`InvoiceRequest`): `{ "title": str, "description": str, "payload": str, "amount": int, "label": str }`
- **Response** (`InvoiceResponse`): `{ "invoiceLink": str }`. `500` on Telegram API error.
- **Auth**: None.

#### `POST /api/payment/robokassa/create`
Build signed Robokassa payment parameters.

- **Body** (`CreateRobokassaPayment`): `{ "user_id": int, "description": str, "price": float (>0), "currency": str, "country": str (2 chars), "language": str, "culture": str = "en", "encoding": str = "utf-8" }`
- **Response**: If the user already has an active subscription: `{ "status": "subscription_active", "message": ..., "subscription_expires": ..., "has_subscription": true }`. Otherwise the Robokassa params: `{ "MerchantLogin", "OutSum", "InvId", "Description", "OutSumCurrency", "Shp_userId", "Culture", "Encoding", "SignatureValue", "IsTest"? }`.
- **Errors**: `422` validation, `400` bad request, `500` if Robokassa not configured.
- **Auth**: None.

#### `POST /api/payment/stripe/create-payment-intent`
Create a Stripe PaymentIntent.

- **Body** (`CreateStripePayment`): `{ "user_id": int, "description": str, "price": float (>0), "currency": str, "country": str (2 chars), "language": str }`
- **Response**: Active-subscription short-circuit object (as above), or `{ "client_secret": str, "payment_intent_id": str, "amount": int (cents), "currency": str, "status": str }`.
- **Errors**: `422`, `400`, `500` (Stripe not configured / unexpected error).
- **Auth**: None.

#### `POST /api/ton-payment`
> Note: this path is **defined twice** in `main.py`. The later definition (`handle_ton_payment`) wins at import time and is the one actually served.

**Active handler (`handle_ton_payment`)** — record a TON payment notification.
- **Body** (`TonPaymentNotification`): `{ "transaction": {...}, "payment_id": str, "user_id": str, "price": float, "currency": "TON", "amount": str, "status": "pending"|"confirmed"|"failed", "wallet_address": str?, "timestamp": int }`
- **Behavior**: Requires the user to exist (`404` otherwise). Short-circuits if subscription active. Saves a TON transaction; if `status == "confirmed"`, activates the subscription.
- **Response**: `{ "status": "success" | "subscription_active", "payment_id": str, "message": str }`
- **Errors**: `422`, `400`, `404`, `500`.
- **Auth**: None.

The shadowed earlier definition (`create_ton_payment`, body `CreateTonPayment`) is unreachable; it would have returned TON Connect transfer params (`amount`, `payload`, `transaction_id`, etc.).

#### `POST /api/ton-payment/notify`
Confirm a completed TON transaction from the frontend and activate the subscription.

- **Body** (`TonPaymentNotification`): same shape as above (uses `transaction.hash` / `transaction.boc`).
- **Behavior**: `404` if user not found; short-circuits if subscription already active. Activates subscription and persists the payment.
- **Response**: `{ "status": "success" | "subscription_active", "message": str, "subscription_expires": ISO8601 | null }`
- **Errors**: `422`, `400`, `404`, `500`.
- **Auth**: None.

#### `POST /api/ton-transaction-status`
Check a TON transaction's status (from DB).

- **Body** (`TonTransactionStatusRequest`): `{ "transaction_hash": str, "user_id": str }`
- **Behavior**: If status is `confirmed` and user lacks an active subscription, activates it.
- **Response** (`TonTransactionStatusResponse`): `{ "status": str, "transaction_hash": str, "block_id": str?, "timestamp": int?, "amount": str? (nanoTON), "fee": str? }`
- **Errors**: `422`, `400`, `500`.
- **Auth**: None.

#### `POST /api/payment/telegram-stars/create-invoice`
Create a Telegram Stars invoice link and store a pending payment.

- **Body** (`CreateTelegramStarsInvoice`): `{ "user_id": int, "payment_id": str, "title": str, "description": str, "photo_url": str?, "price": float (>0), "currency": str = "USD", "stars_amount": int? (>=1), "payload": str }`
- **Response** (`TelegramStarsInvoiceResponse`): `{ "invoice_link": str, "payment_id": str, "stars_amount": int }`. If subscription already active: `{ "status": "subscription_active", "message": ... }`.
- **Errors**: `422`, `400`, `500`.
- **Auth**: None.

### Payments — Webhooks

#### `POST /api/payment/webhook`
Unified payment webhook. Dispatches by `Content-Type`, `Stripe-Signature`, `User-Agent`, and body shape to Stripe / Robokassa / TON / Telegram Stars / Telegram handlers.

- **Auth / IP whitelist**:
  - Robokassa (`application/x-www-form-urlencoded`): client IP must exactly match `WHITE_LIST_IPS_ROBOKASSA`, else `403`.
  - Stripe (`Stripe-Signature` present): no IP check; verified by Stripe signature.
  - TON (`User-Agent` contains `ton`/`ton-connect`): no IP check; verified by transaction signature.
  - Telegram / Telegram Stars: client IP must be in a `WHITE_LIST_IPS` subnet, else `403`.
- **Response**: Handler-specific (`{"ok": true}` JSON, Robokassa `OK<InvId>` plain text, etc.).

#### `POST /api/payment/robokassa/webhook`
Dedicated Robokassa result webhook.

- **IP whitelist**: client IP must be in `WHITE_LIST_IPS_ROBOKASSA` (`403` otherwise; admins notified). Validates SHA-256 signature using `ROBOKASSA_PASSWORD_2`.
- **Body**: form-data (`OutSum`, `InvId`, `SignatureValue`, `Shp_userId`, plus optional `Fee`, `EMail`, `PaymentMethod`, `IncCurrLabel`).
- **Response**: `OK<InvId>` (plain text) on success; `bad sign`/`bad request`/`error` with `400`/`403`/`500`.

#### `POST /api/payment/ton/webhook`
Dedicated TON Connect webhook (delegates to `handle_ton_webhook`).

- **Body** (JSON): `{ "transaction_hash": str, "amount": str (nanoTON), "payload": base64-JSON, "status": str }`. The base64 payload decodes to `{ "user_id", "description", "transaction_id", ... }`.
- **Auth**: No IP check (transaction signature based). Activates subscription and saves payment.
- **Response**: `{ "status": "success" }`, or `400`/`500` JSON error.

#### `POST /api/payment/telegram-stars/webhook`
Telegram Stars webhook (pre-checkout + successful payment).

- **IP whitelist**: client IP must be in a `WHITE_LIST_IPS` subnet (`403`/`400` otherwise).
- **Body** (JSON Telegram update): handles `pre_checkout_query` (validates against stored payment, answers via Bot API) and `message.successful_payment` (marks payment success, activates subscription).
- **Response**: `{ "ok": true }`, or `500`.

#### `POST /api/webhook`
Main Telegram Bot webhook (all bot updates).

- **IP whitelist**: client IP must be in a `WHITE_LIST_IPS` subnet (`403`), invalid IP → `400`.
- **Behavior**: Forwards update to Celery task `tasks.process_update`; on Celery failure, feeds the update directly to the aiogram dispatcher in the background.
- **Response**: `{ "ok": true }` (immediate).

### Payments — Status / Result

#### `GET /api/payment/telegram-stars/status/{payment_id}`
Return a single Telegram Stars payment record.

- **Path**: `payment_id` (str)
- **Response**: `{ "payment_id", "user_id", "status", "stars_amount", "original_price", "original_currency", "created_at", "telegram_charge_id" }`. `404` if not found.
- **Auth**: None.

#### `GET /api/payment/telegram-stars/result`
Human-facing Telegram Stars payment result (query params).

- **Query**: `payment_id: str?` and/or `user_id: int?` (at least one required; `400` otherwise).
- **Response**: `{ "success": bool, "status": "success"|"pending"|"failed"|..., "payment_id", "user_id", "stars_amount", "message", "subscription_active": bool, ... }`, or `{ "success": false, "error": "Payment not found" }`.
- **Auth**: None.

#### `POST /api/payment/telegram-stars/result`
POST variant of the above; accepts `{ "payment_id": str?, "user_id": int|str? }` in the JSON body. Same response shape. `400` if neither id provided or on invalid format.

#### `GET /api/payment/telegram-stars/statistics`
Telegram Stars payment statistics.

- **Query**: `days: int = 30`
- **Response**: `{ "success": true, "statistics": {...} }`. `500` on error.
- **Auth**: **Intended admin-only**, but **no admin check is currently enforced** (only a TODO comment).

### Admin / Ops

#### `POST /api/admin/test_subscription_reminders`
Manually trigger the subscription-reminder Celery task.

- **Body**: None.
- **Response**: `{ "success": true, "message": ..., "task_id": str }` or `{ "success": false, "error": ... }`.
- **Auth**: **Intended admin-only**, but **no admin check is enforced** in code.

#### `GET /api/admin/expiring_subscriptions`
List users whose subscriptions expire within `days`.

- **Query**: `days: int = 1`
- **Response**: `{ "success": true, "days_before_expiry": int, "users_count": int, "users": [{ "telegram_id", "username", "first_name", "last_name", "subscription_expires" }] }`.
- **Auth**: **No admin check is enforced** despite the `/admin/` path.

#### `GET /api/circuit-breaker-status`
Inspect circuit-breaker state for the story provider.

- **Query**: `username: str?` (optional, for a specific breaker)
- **Response**: `{ "success": true, "data": {...}, "timestamp": float }` or `{ "error": ... }`.
- **Auth**: None.

#### `POST /api/reset-circuit-breaker`
Force-reset the circuit breaker for a username.

- **Query**: `username: str` (required)
- **Response**: `{ "success": bool, "message": str, "username": str, "timestamp"? }` or `{ "error": ... }`.
- **Auth**: None.

#### `GET /api/debug/headers`
Debug endpoint echoing request headers and resolved client IP.

- **Response**: `{ "all_headers": {...}, "client_ip": str, "raw_client": str, "x_forwarded_for", "x_real_ip", "cf_connecting_ip", "host" }`.
- **Auth**: None. (Consider gating or removing for production — it leaks all inbound headers.)

### WebSocket

#### `WS /ws/payment/{user_id}`
Per-user payment-notification socket. On successful payment, the server pushes `{ "status": "success", "message": str }` to the matching `user_id`. The client only needs to keep the connection open.

#### `WS /api/payment/status`
User-agnostic payment-status socket. Receives broadcast `{ "status": "success", "message": str }` messages on any successful payment.

---

## Telegram Bot

The bot runs via webhook (`POST /api/webhook`). Handlers are registered from `bot_handlers.py` and `stars.py`.

### Commands (all users)

| Command | Description |
| --- | --- |
| `/start` | Registers/updates the user, sends a localized welcome plus an inline "open mini app" button and the "Open app" reply keyboard. New users get an extra welcome message. Admins additionally receive the admin reply keyboard. |
| `/buy` | Sends a Telegram Stars invoice for "Storycheck Premium 1 месяц" (price from `STARS_PRICE` env). |
| `/notify` | Toggles the user's story notifications on/off. |
| `/test_stars` | Diagnostic — replies confirming the Stars router is wired up. |

### Reply-keyboard / payment flows

- **`Open app`** — reply-keyboard button opening the Mini App (`SITE_URL`).
- **Pre-checkout query** (`stars.py`) — auto-approves Stars pre-checkout queries.
- **Successful payment** (`stars.py`) — on a successful Stars payment, activates a `PROBATION_PERIOD_DAYS`-day subscription, records the payment, updates the new Stars-payment record (if `pid` present), and confirms to the user.

### Admin-only actions

Admin checks compare `message.from_user.id` against `constants.ADMIN_IDS`.

| Trigger | Type | Admin gate |
| --- | --- | --- |
| `📣 Рассылка` (reply button) → free-text message | Broadcast a message to all users (loops over `select_users()`, ~100ms between sends). | Broadcast loop only executes for IDs in `ADMIN_IDS`. |
| `Тест рассылки` (text) | Enqueue Celery task `tasks.send_notifications`. | Rejects non-admins with "У вас нет прав на запуск рассылки". |
| `Тест отключение подписок` (text) | Disable notifications for users without an active subscription (`disable_notifications_for_unsubscribed`) and offer them to buy a subscription. | Rejects non-admins. |
| `/stars_balance` | Show the bot's Telegram Stars balance (`getMyStarsBalance`). | Rejects non-admins. |
| `/stars_transactions` | Show the last 10 Stars transactions (`getMyStarsTransactions`). | Rejects non-admins. |

> Note: The `📣 Рассылка` flow shows the broadcast prompt to anyone who sends that text, but only actually sends to users if the sender is an admin. The `Тест отключение подписок` button is only exposed via the admin reply keyboard.
