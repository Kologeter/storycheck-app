# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); this project is pre-1.0 and not
yet versioned by release tags.

## [Unreleased]

Engineering-hardening pass — tooling, an incremental layered-architecture refactor of the
backend, observability, and security. Every change ships behind re-export shims and keeps the
test suite green.

### Added

- **Tooling & process:** `ruff` (lint + format), `mypy`, `pytest`/`coverage` config in
  `backend/pyproject.toml`; frontend `prettier` + `eslint-config-prettier`; root
  `.pre-commit-config.yaml` (ruff, prettier, hygiene, `detect-secrets` with a baseline);
  Dependabot for pip/npm/actions.
- **CI/CD:** CI gates `ruff check` + `ruff format --check` + coverage (→ Codecov) and runs
  `mypy` as a non-blocking baseline; frontend `prettier --check`. New `security.yml` runs
  Bandit (SAST), `pip-audit`, `npm audit`, Trivy (→ SARIF) and a Syft SBOM.
- **Layered backend package `app/`** (see [docs/REFACTOR-PLAN.md](docs/REFACTOR-PLAN.md)):
  `core/` (pydantic-settings config, logging, Celery, Telegram `initData` verification),
  `schemas/`, `db/` (base, single engine/session, ORM models), `bot/` (one shared `Bot`),
  `providers/` (`StoryProvider` Protocol, `ProviderChain`, network-free `MockStoryProvider`),
  `repositories/` (`user_repo`, `payment_repo`, `subscription_repo`), and pure `core/` utilities
  `geo` (IP→country + client-IP) and `story_cache` (on-disk media cache). An AST **import-graph
  guard** test keeps leaves acyclic.
- **Observability:** Prometheus `/metrics` (per-handler HTTP metrics + domain counters for the
  provider chain and payment funnel).
- **Security:** Telegram WebApp `initData` HMAC verification (`app/core/security.py`) — the
  root fix for the IDOR class of findings — with full unit tests.
- **Testing:** `docker-compose.test.yml` (ephemeral Postgres + Redis); the **integration suite now
  runs in CI** against a service Postgres (init_db seed + a `NullPool` test engine so the
  multi-event-loop TestClient/repo tests are reliable), with coverage appended to the unit run —
  unit gate `--cov-fail-under=25`, combined gate `28`. 144 backend unit + 21 real-DB integration
  tests (concurrency, idempotency, repositories, routers); frontend Jest/RTL + build.

### Changed

- Centralised ~90 scattered `os.getenv` reads into one `Settings` with **behaviour-preserving
  defaults** (the value the legacy code used when the env var was unset); the desired ops
  values live in `.env.example`. Collapsed three separate `Bot` instances into one; reconciled
  to a single SQLAlchemy engine.
- **Completed the backend decomposition:** `main.py` went from **3531 → ~430 lines** — every
  route now lives in `app/api/routers/*` (8 modules: diagnostics, admin, users, subscription,
  stories, payments, payments-ws, telegram), every payment webhook + helper in
  `app/services/payment_service.py` + `app/services/ton_service.py`, the aiogram `Dispatcher` in
  `app/bot/dispatcher.py`. `main.py` defines zero `@app` routes. Repositories cover
  user/subscription/payment; services cover subscription/story/notification/payment.
- **Decomposed `db_com.py` (3885 → 3177 lines):** extracted every data-access function and pure
  helper into the layered package — payment/user/trial/subscription data-access into the
  repositories, and the geolocation + on-disk-cache helpers into `app/core/geo.py` /
  `app/core/story_cache.py`. Each move is a re-export shim (identity-verified, `db_com.X is
  module.X`); what remains in db_com is legacy orchestration (story fetch/send, bot messaging,
  init/migrations), i.e. service-level code, not data access.

### Fixed

- Real lint findings surfaced during ruff adoption: two bare `except:` clauses, an unreachable
  duplicate `except` block, and a dead shadowed import. Removed an orphaned `logger.py`.
- **Concurrency & correctness (with regression tests):**
  - **Payment idempotency TOCTOU** — `is_payment_processed` was check-then-act; added an atomic
    `claim_payment` (new `processed_payments` table, `INSERT … ON CONFLICT DO NOTHING`) with
    release-on-failure, wired into the Robokassa, TON and Telegram-Stars webhooks so a
    concurrent/duplicate delivery credits a subscription only once (real-DB tests).
  - **Read-modify-write races** — the notify-toggle uses an atomic `UPDATE … WHERE … RETURNING`
    in production; an atomic trial-attempt decrement (`decrement_trial_notify_attempts`,
    `UPDATE … WHERE trial_notify_attempts > 0 … RETURNING`) is implemented and covered by real-DB
    concurrency tests (the production notification path still uses the session-scoped ORM decrement).
  - **Blocking I/O off the event loop** — IP geolocation runs in an executor with a per-IP cache.
  - Centralised FX table with warn-on-unknown-currency; guarded `int(user_id)` on untrusted
    webhook payloads (→ 400); bounded the per-user circuit-breaker dicts; demoted full
    webhook-payload logs to `debug`.
- **Adversarial-review follow-ups (a workflow re-audited the refactor; verified findings only):**
  - **Payment claim leak** — webhook handlers released the idempotency claim unconditionally in
    `except`, so a failure *after* the subscription grant committed could let a retry re-run a
    partial grant. A `granted` flag now releases the claim only when the grant was not committed
    (all five Robokassa/TON/Stars handlers).
  - **IDOR fail-closed** — the telegram-stars `/result` (GET+POST) and `/status/{id}` reads now
    require verified `initData` (`require_telegram_user`) instead of trusting a client `user_id`,
    closing unauthenticated payment-record enumeration.
  - Stripe create-payment-intent returned **500 instead of 422** on invalid input (the validation
    handler passed non-JSON-serializable `ValidationError` context); fixed via `json.loads(e.json())`.
  - Geo cache evicts the single oldest entry (FIFO) at capacity instead of clearing the whole map
    (no more thundering-herd of lookups); CI coverage gate made non-bypassable (`set -e` +
    independent unit-step gate); telegram router imports `celery_app` from `app.core.celery`.
  - Removed three unrepairable/superseded legacy test modules (patched `main.*` symbols that moved
    in the split); replaced the payment one with arch-aligned endpoint tests.

### Security

- Adversarial review of the refactor caught silent-behaviour-change traps (Celery's hardcoded
  `redis` host, dual-default env vars, a 3-valued `test` flag, `migrate_db.py` as an external
  consumer) — all preserved deliberately. Historical leaked credentials remain rotated
  (see [SECURITY.md](SECURITY.md), [docs/SECURITY-FINDINGS.md](docs/SECURITY-FINDINGS.md)).
