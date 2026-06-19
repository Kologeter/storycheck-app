# 2. Centralise config in pydantic-settings with behaviour-preserving defaults

Date: 2026-06-19 · Status: Accepted

## Context

~90 configuration values were read via scattered `os.getenv(...)` calls across `main.py`,
`db_com.py`, `constants.py`, `logger_config.py`, `celery_config.py` and the providers. The
same variable was sometimes read in several places with **different fallback defaults**, there
was no validation of required values, and a missing `SITE_URL` silently became the string
`"None"`. An adversarial review of a naive "just move them all to one Settings" found several
ways it would *silently change runtime behaviour*.

## Decision

Introduce one `Settings(BaseSettings)` (`app/core/config.py`), accessed via an `@lru_cache`
`settings()` singleton so it's built lazily after the environment is populated. The guiding
rule: **each default is the value the legacy code used when the env var was unset** — the
desired ops values (e.g. `LOG_LEVEL=INFO`, `USE_PROXY=false`, `PROBATION_PERIOD_DAYS=30`) live
in `.env.example`, not in the field default. Specific reconciliations:

- Variables with two different code fallbacks (`DOWNLOAD_TIMEOUT` 30/60, `MAX_CONCURRENT_SENDS`
  2/5) → one env field + two computed properties, so each call path keeps its exact value.
- Celery broker/result fall back to host `redis` (Celery never used `REDIS_URL`/`PORT`/`DB`),
  but honour explicit `CELERY_BROKER_URL`/`RESULT_BACKEND`.
- The lowercase `test` flag is 3-valued (compared to both `"true"` and `"false"`), so it stays
  a `str | None` — a bool would invert a branch when unset.
- `SCHEMA` stays effectively hardcoded to `"public"` (it was read but never applied).
- `API_TOKEN`/`SITE_URL`/`STARS_PRICE` become **required** (import-time fail-fast) — a
  deliberate improvement, with the test env seeding them before import.

## Consequences

- **+** Single source of truth, typed, validated, with computed/derived values in one place.
- **+** No silent runtime change on migration; each deliberate change is flagged in its commit.
- **−** A few fields carry historical quirks (the `test` string flag, dual-default properties)
  rather than the "clean" model; these are documented and slated for a follow-up once call
  sites migrate.
