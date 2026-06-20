"""Centralised application configuration (pydantic-settings).

This is the single source of truth that replaces the scattered ``os.getenv`` reads in
``main.py``/``db_com.py``/``constants.py``/``logger_config.py``/``celery_config.py`` and the
provider modules. It is a strict LEAF: it imports only stdlib + pydantic, never any domain
module (see docs/REFACTOR-PLAN.md, risk R1 and tests/test_import_graph.py).

Defaults are chosen to be **behaviour-preserving when the env var is unset** — i.e. they match
the value the legacy code used as its own ``os.getenv(..., default)`` fallback. The *desired ops*
values (e.g. LOG_LEVEL=INFO, USE_PROXY=false, PROBATION_PERIOD_DAYS=30) belong in ``.env`` /
``.env.example``, not here. Two legacy variables had different fallbacks in different code paths
(``DOWNLOAD_TIMEOUT`` 30 vs 60, ``MAX_CONCURRENT_SENDS`` 2 vs 5); each is modelled as one env
field plus two computed properties so both paths keep their exact historical value.

``settings()`` is ``lru_cache``-wrapped, so the singleton is built on first access — after the
test harness / ``load_dotenv`` has populated the environment (preserving the "env before import"
contract).
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # ── Telegram bot / site (required: fail fast at startup) ──
    api_token: str = Field(validation_alias="API_TOKEN")
    site_url: str = Field(validation_alias="SITE_URL")
    stars_price: int = Field(validation_alias="STARS_PRICE")

    # ── Admins / access control ──
    admin_ids_raw: str = Field(default="", validation_alias="ADMIN_IDS")
    admin_api_token: str = Field(default="", validation_alias="ADMIN_API_TOKEN")
    configured_ip_whitelist_raw: str = Field(default="", validation_alias="WHITE_LIST_IPS")
    # Constant whitelists (no env source today).
    telegram_ip_whitelist: list[str] = ["149.154.160.0/20", "91.108.4.0/22"]
    robokassa_ip_whitelist: list[str] = ["185.59.216.65", "185.59.217.65"]

    # ── PostgreSQL ──
    db_host: str = Field(validation_alias="HOST")
    db_port: int = Field(default=5432, validation_alias="PORT")
    # NOTE: env var is USER, which collides with the ambient shell $USER. Prefer migrating
    # to DB_USER later; for now we honour the existing USER var (see R8).
    db_user: str = Field(validation_alias="USER")
    db_password: str = Field(validation_alias="PASSWORD")
    db_name: str = Field(validation_alias="DATABASE")
    # SCHEMA is read by the legacy code but NEVER applied (metadata is hardcoded to "public").
    # Kept here for parity; do NOT wire it into MetaData without flagging a behaviour change.
    db_schema: str = Field(default="public", validation_alias="SCHEMA")

    # ── Redis (application cache; SEPARATE from Celery, see below) ──
    # REDIS_URL historically holds a *hostname*, not a full URL.
    redis_host: str = Field(default="localhost", validation_alias="REDIS_URL")
    redis_port: int = Field(default=6379, validation_alias="REDIS_PORT")
    redis_db: int = Field(default=0, validation_alias="REDIS_DB")
    redis_password: str | None = Field(default=None, validation_alias="REDIS_PASSWORD")

    # ── Celery ── (today hardcodes host "redis"; honour explicit URLs when provided)
    celery_broker_url: str | None = Field(default=None, validation_alias="CELERY_BROKER_URL")
    celery_result_backend: str | None = Field(
        default=None, validation_alias="CELERY_RESULT_BACKEND"
    )
    # Behaviour-preserving: the sole legacy consumer (tasks.py) used os.getenv(..., "60.0").
    celery_task_timeout: float = Field(default=60.0, validation_alias="CELERY_TASK_TIMEOUT")

    # ── Payments: Robokassa ──
    robokassa_merchant_login: str | None = Field(
        default=None, validation_alias="ROBOKASSA_MERCHANT_LOGIN"
    )
    robokassa_password_1: str | None = Field(default=None, validation_alias="ROBOKASSA_PASSWORD_1")
    robokassa_password_2: str | None = Field(default=None, validation_alias="ROBOKASSA_PASSWORD_2")
    robokassa_is_test: bool = Field(default=True, validation_alias="ROBOKASSA_IS_TEST")
    robokassa_payment_url: str = Field(
        default="https://auth.robokassa.ru/Merchant/Index.aspx",
        validation_alias="ROBOKASSA_PAYMENT_URL",
    )

    # ── Payments: Stripe ──
    stripe_secret_key: str | None = Field(default=None, validation_alias="STRIPE_SECRET_KEY")
    stripe_publishable_key: str | None = Field(
        default=None, validation_alias="STRIPE_PUBLISHABLE_KEY"
    )
    stripe_webhook_secret: str | None = Field(
        default=None, validation_alias="STRIPE_WEBHOOK_SECRET"
    )

    # ── Payments: TON ──
    ton_verify_enabled: bool = Field(default=True, validation_alias="TON_VERIFY_ENABLED")
    ton_wallet_address: str = Field(default="", validation_alias="TON_WALLET_ADDRESS")
    toncenter_api: str = Field(
        default="https://toncenter.com/api/v2", validation_alias="TONCENTER_API"
    )
    toncenter_api_key: str = Field(default="", validation_alias="TONCENTER_API_KEY")

    # ── Subscription / probation ──
    # Behaviour-preserving: code default is 7 in both stars.py and main.py (NOT 30).
    probation_period_days: int = Field(default=7, validation_alias="PROBATION_PERIOD_DAYS")

    # ── Flags ──
    testing: bool = Field(default=False, validation_alias="TESTING")
    # Lowercase `test` flag is 3-valued in the legacy code (compared to "true" AND "false");
    # a bool cannot represent it without inverting a branch, so keep the raw string (see R12).
    test_flag: str | None = Field(default=None, validation_alias="test")
    environment: str = Field(default="production", validation_alias="ENVIRONMENT")

    # ── Logging ── (behaviour-preserving default: DEBUG)
    log_level: str = Field(default="DEBUG", validation_alias="LOG_LEVEL")
    log_to_file: bool = Field(default=True, validation_alias="LOG_TO_FILE")
    log_file_path: str = Field(default="logs.txt", validation_alias="LOG_FILE_PATH")
    log_file_level: str | None = Field(default=None, validation_alias="LOG_FILE_LEVEL")
    log_rotate_when: str = Field(default="midnight", validation_alias="LOG_ROTATE_WHEN")
    log_rotate_interval: int = Field(default=1, validation_alias="LOG_ROTATE_INTERVAL")
    log_backup_count: int = Field(default=7, validation_alias="LOG_BACKUP_COUNT")
    log_compress: bool = Field(default=True, validation_alias="LOG_COMPRESS")

    # ── Telegram media delivery ──
    telegram_request_timeout: float = Field(
        default=30.0, validation_alias="TELEGRAM_REQUEST_TIMEOUT"
    )
    # MAX_CONCURRENT_SENDS had two fallbacks (send path 2, batch path 5); modelled via properties.
    max_concurrent_sends_env: int | None = Field(
        default=None, validation_alias="MAX_CONCURRENT_SENDS"
    )
    send_delay_seconds: float = Field(default=0.1, validation_alias="SEND_DELAY_SECONDS")
    min_send_delay: float = Field(default=1.0, validation_alias="MIN_SEND_DELAY")
    max_send_delay: float = Field(default=3.0, validation_alias="MAX_SEND_DELAY")
    telegram_media_retry_attempts: int = Field(
        default=3, validation_alias="TELEGRAM_MEDIA_RETRY_ATTEMPTS"
    )
    telegram_media_retry_delay: float = Field(
        default=2.0, validation_alias="TELEGRAM_MEDIA_RETRY_DELAY"
    )

    # ── Media download ──
    # DOWNLOAD_TIMEOUT had two fallbacks (scrape path 30, media path 60); modelled via properties.
    download_timeout_env: int | None = Field(default=None, validation_alias="DOWNLOAD_TIMEOUT")
    media_download_max_size_mb: int = Field(
        default=20, validation_alias="MEDIA_DOWNLOAD_MAX_SIZE_MB"
    )
    max_download_attempts: int = Field(default=3, validation_alias="MAX_DOWNLOAD_ATTEMPTS")
    max_downloads_per_user: int = Field(default=5, validation_alias="MAX_DOWNLOADS_PER_USER")
    max_url_media_per_group: int = Field(default=10, validation_alias="MAX_URL_MEDIA_PER_GROUP")
    combine_url_media_types: bool = Field(default=True, validation_alias="COMBINE_URL_MEDIA_TYPES")
    validate_urls_before_send: bool = Field(
        default=True, validation_alias="VALIDATE_URLS_BEFORE_SEND"
    )
    single_url_as_group: bool = Field(default=True, validation_alias="SINGLE_URL_AS_GROUP")

    # ── Story disk cache ──
    story_cache_enabled: bool = Field(default=True, validation_alias="STORY_CACHE_ENABLED")
    story_cache_dir: str = Field(default="/tmp/story_cache", validation_alias="STORY_CACHE_DIR")
    story_cache_ttl_seconds: int = Field(default=86400, validation_alias="STORY_CACHE_TTL_SECONDS")
    story_cache_max_size_mb: int = Field(default=1024, validation_alias="STORY_CACHE_MAX_SIZE_MB")
    story_cache_purge_interval_sec: int = Field(
        default=1800, validation_alias="STORY_CACHE_PURGE_INTERVAL_SEC"
    )
    tg_file_id_ttl_seconds: int = Field(default=604800, validation_alias="TG_FILE_ID_TTL_SECONDS")

    # ── Scraping: proxies / adaptive rate limiting / circuit breaker ──
    # Behaviour-preserving default: code default is true.
    use_proxy: bool = Field(default=True, validation_alias="USE_PROXY")
    proxy_global_backoff: float = Field(default=5.0, validation_alias="PROXY_GLOBAL_BACKOFF")
    proxy_cooldown_initial: int = Field(default=30, validation_alias="PROXY_COOLDOWN_INITIAL")
    proxy_cooldown_max: int = Field(default=1800, validation_alias="PROXY_COOLDOWN_MAX")
    proxy_cooldown_multiplier: float = Field(
        default=2.0, validation_alias="PROXY_COOLDOWN_MULTIPLIER"
    )
    failed_proxy_log_interval: int = Field(default=60, validation_alias="FAILED_PROXY_LOG_INTERVAL")
    adaptive_success_threshold: int = Field(
        default=5, validation_alias="ADAPTIVE_SUCCESS_THRESHOLD"
    )
    adaptive_min_delay: float = Field(default=0.8, validation_alias="ADAPTIVE_MIN_DELAY")
    adaptive_max_delay: float = Field(default=120.0, validation_alias="ADAPTIVE_MAX_DELAY")
    max_temp_connection_retries: int = Field(
        default=3, validation_alias="MAX_TEMP_CONNECTION_RETRIES"
    )
    temp_connection_retry_delay: float = Field(
        default=5.0, validation_alias="TEMP_CONNECTION_RETRY_DELAY"
    )
    max_server_error_retries: int = Field(default=3, validation_alias="MAX_SERVER_ERROR_RETRIES")
    circuit_breaker_timeout: int = Field(default=300, validation_alias="CIRCUIT_BREAKER_TIMEOUT")
    circuit_breaker_failure_threshold: int = Field(
        default=5, validation_alias="CIRCUIT_BREAKER_FAILURE_THRESHOLD"
    )

    # ── API / scraping requests ──
    api_max_retries: int = Field(default=3, validation_alias="API_MAX_RETRIES")
    max_concurrent_api_requests: int = Field(
        default=3, validation_alias="MAX_CONCURRENT_API_REQUESTS"
    )
    # API_REQUEST_DELAY had two fallbacks: 1.0 in the batch loop (db_com) and 1.5 for the
    # scraper's AdaptiveRateLimiter initial delay (conn_to_story). One env field, two properties.
    api_request_delay_env: float | None = Field(default=None, validation_alias="API_REQUEST_DELAY")
    browser_timeout: int = Field(default=20, validation_alias="BROWSER_TIMEOUT")
    playwright_timeout: int = Field(default=15, validation_alias="PLAYWRIGHT_TIMEOUT")

    # ── Instagram direct ──
    instagram_cookies_json: str = Field(default="[]", validation_alias="INSTAGRAM_COOKIES_JSON")

    # ── Story provider selection ──
    # "mock" forces the network-free MockStoryProvider (demo/E2E). "auto" uses the real chain
    # (settings.testing also forces the mock).
    story_provider: str = Field(default="auto", validation_alias="STORY_PROVIDER")

    # ──────────────────────────── Derived values ────────────────────────────
    @property
    def admin_ids(self) -> list[int]:
        return [int(x) for x in self.admin_ids_raw.split(",") if x.strip()]

    @property
    def primary_admin_id(self) -> int | None:
        ids = self.admin_ids
        return ids[0] if ids else None

    @property
    def configured_ip_whitelist(self) -> list[str]:
        return [x.strip() for x in self.configured_ip_whitelist_raw.split(",") if x.strip()]

    @property
    def white_list_ips(self) -> list[str]:
        # Verbatim of main.py's `os.getenv("WHITE_LIST_IPS", "").split(",")`: an empty value
        # yields [""] (not []), which the webhook IP check relies on — keep it byte-for-byte.
        return self.configured_ip_whitelist_raw.split(",")

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    @property
    def effective_celery_broker_url(self) -> str:
        if self.celery_broker_url:
            return self.celery_broker_url
        # Preserve legacy behaviour: Celery uses host "redis", db 0 — NOT redis_host/redis_db.
        return f"redis://:{self.redis_password or ''}@redis:6379/0"

    @property
    def effective_celery_result_backend(self) -> str:
        if self.celery_result_backend:
            return self.celery_result_backend
        return f"redis://:{self.redis_password or ''}@redis:6379/0"

    @property
    def api_url(self) -> str:
        return f"https://api.telegram.org/bot{self.api_token}/createInvoiceLink"

    @property
    def browser_timeout_ms(self) -> int:
        return self.browser_timeout * 1000

    @property
    def playwright_timeout_ms(self) -> int:
        return self.playwright_timeout * 1000

    @property
    def log_file_level_effective(self) -> str:
        return self.log_file_level or self.log_level

    # Dual-default reconciliations (env wins when set; else the path's historical fallback).
    @property
    def story_download_timeout(self) -> int:
        return self.download_timeout_env if self.download_timeout_env is not None else 30

    @property
    def media_download_timeout(self) -> int:
        return self.download_timeout_env if self.download_timeout_env is not None else 60

    @property
    def batch_request_delay(self) -> float:
        return self.api_request_delay_env if self.api_request_delay_env is not None else 1.0

    @property
    def scraper_initial_delay(self) -> float:
        return self.api_request_delay_env if self.api_request_delay_env is not None else 1.5

    @property
    def send_max_concurrent(self) -> int:
        return self.max_concurrent_sends_env if self.max_concurrent_sends_env is not None else 2

    @property
    def batch_max_concurrent(self) -> int:
        return self.max_concurrent_sends_env if self.max_concurrent_sends_env is not None else 5

    # 3-valued `test` flag helpers (preserve exact string comparisons of the legacy code).
    @property
    def is_test_true(self) -> bool:
        return self.test_flag == "true"

    @property
    def is_test_false(self) -> bool:
        return self.test_flag == "false"


@lru_cache
def settings() -> Settings:
    """Return the process-wide Settings singleton (built lazily on first access)."""
    return Settings()  # type: ignore[call-arg]  # values come from env/.env, not kwargs
