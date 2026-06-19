"""Unit tests for app.core.config.Settings.

Focus: the centralised settings load, behaviour-preserving defaults (they must match the
legacy os.getenv fallbacks), the dual-default reconciliations, and the derived properties.
The required env vars (API_TOKEN/SITE_URL/STARS_PRICE/HOST/USER/PASSWORD/DATABASE/PORT) are
seeded by conftest.py before any import, so a bare Settings() reads them from os.environ.
"""

from app.core.config import Settings, settings


def _fresh() -> Settings:
    # _env_file=None keeps the test deterministic (ignore any local .env), reading os.environ.
    return Settings(_env_file=None)


def test_loads_required_fields_from_env():
    s = _fresh()
    assert s.api_token  # seeded by conftest
    assert s.site_url == "https://test.example.com"
    assert s.stars_price == 100
    assert s.db_name == "test"
    # db_user maps to the USER env var, which the ambient shell $USER can shadow (R8) — so we
    # only assert it resolved to *something*, not a specific value. This is the documented hazard.
    assert s.db_user


def test_user_env_is_shadowable_hazard(monkeypatch):
    # Pinning USER explicitly works; the danger is only the unset+ambient case (covered by R8).
    monkeypatch.setenv("USER", "explicit_db_user")
    assert _fresh().db_user == "explicit_db_user"


def test_behaviour_preserving_defaults_match_legacy_fallbacks():
    s = _fresh()
    # These intentionally match the legacy code's own os.getenv defaults, NOT the .env ops values.
    assert s.probation_period_days == 7
    assert s.log_level == "DEBUG"
    assert s.use_proxy is True
    assert s.send_max_concurrent == 2
    assert s.batch_max_concurrent == 5
    assert s.story_download_timeout == 30
    assert s.media_download_timeout == 60


def test_derived_properties():
    s = _fresh()
    assert s.database_url == (
        f"postgresql+asyncpg://{s.db_user}:{s.db_password}@{s.db_host}:{s.db_port}/{s.db_name}"
    )
    assert s.api_url == f"https://api.telegram.org/bot{s.api_token}/createInvoiceLink"
    # Celery must keep using host "redis", db 0 — not redis_host/redis_db.
    assert s.effective_celery_broker_url.endswith("@redis:6379/0")
    assert s.effective_celery_result_backend.endswith("@redis:6379/0")
    assert s.browser_timeout_ms == s.browser_timeout * 1000
    assert s.log_file_level_effective == s.log_level


def test_admin_ids_parsing(monkeypatch):
    monkeypatch.setenv("ADMIN_IDS", "111, 222 ,333")
    s = _fresh()
    assert s.admin_ids == [111, 222, 333]
    assert s.primary_admin_id == 111


def test_admin_ids_empty_by_default(monkeypatch):
    monkeypatch.delenv("ADMIN_IDS", raising=False)
    s = _fresh()
    assert s.admin_ids == []
    assert s.primary_admin_id is None


def test_download_timeout_env_overrides_both_paths(monkeypatch):
    monkeypatch.setenv("DOWNLOAD_TIMEOUT", "99")
    s = _fresh()
    assert s.story_download_timeout == 99
    assert s.media_download_timeout == 99


def test_max_concurrent_sends_env_overrides_both_paths(monkeypatch):
    monkeypatch.setenv("MAX_CONCURRENT_SENDS", "7")
    s = _fresh()
    assert s.send_max_concurrent == 7
    assert s.batch_max_concurrent == 7


def test_celery_task_timeout_default_is_behaviour_preserving():
    # Legacy tasks.py used os.getenv("CELERY_TASK_TIMEOUT", "60.0").
    assert _fresh().celery_task_timeout == 60.0


def test_api_request_delay_dual_default():
    s = _fresh()
    assert s.batch_request_delay == 1.0  # db_com batch loop
    assert s.scraper_initial_delay == 1.5  # conn_to_story AdaptiveRateLimiter


def test_api_request_delay_env_overrides_both(monkeypatch):
    monkeypatch.setenv("API_REQUEST_DELAY", "2.5")
    s = _fresh()
    assert s.batch_request_delay == 2.5
    assert s.scraper_initial_delay == 2.5


def test_test_flag_is_three_valued(monkeypatch):
    monkeypatch.setenv("test", "false")
    s = _fresh()
    assert s.is_test_false is True
    assert s.is_test_true is False

    monkeypatch.setenv("test", "true")
    s = _fresh()
    assert s.is_test_true is True
    assert s.is_test_false is False

    monkeypatch.delenv("test", raising=False)
    s = _fresh()
    # When unset, neither branch fires (this is exactly the legacy semantics that a bool breaks).
    assert s.is_test_true is False
    assert s.is_test_false is False


def test_settings_singleton_is_cached():
    assert settings() is settings()
