"""Unit tests for the pure (no-DB) helpers in db_com (Phase 3 coverage)."""

from db_com import (
    build_story_cache_path,
    get_client_ip,
    get_country_by_language,
    get_country_subscription_mapping,
    is_valid_ip,
)


class TestIsValidIp:
    def test_accepts_valid_ipv4(self):
        assert is_valid_ip("192.168.1.1") is True
        assert is_valid_ip("8.8.8.8") is True

    def test_rejects_out_of_range_ipv4(self):
        assert is_valid_ip("256.1.1.1") is False

    def test_rejects_partial_or_garbage(self):
        assert is_valid_ip("1.2.3") is False
        assert is_valid_ip("not-an-ip") is False
        assert is_valid_ip("example.com") is False

    def test_accepts_full_form_ipv6(self):
        assert is_valid_ip("2001:db8:85a3:0:0:8a2e:370:7334") is True


class TestGetCountryByLanguage:
    def test_known_language_maps_to_country(self):
        assert get_country_by_language("ru") == "RU"
        assert get_country_by_language("en") == "US"

    def test_is_case_insensitive(self):
        assert get_country_by_language("EN") == "US"

    def test_unknown_or_empty_returns_none(self):
        assert get_country_by_language("xx") is None
        assert get_country_by_language("") is None


def test_country_subscription_mapping_has_expected_entries():
    mapping = get_country_subscription_mapping()
    assert mapping["RU"]["currency"] == "RUB"
    assert mapping["US"]["language"] == "en"
    assert "price_coefficient" in mapping["DE"]


class TestGetClientIp:
    def test_returns_ip_from_x_forwarded_for(self):
        assert get_client_ip({"X-Forwarded-For": "1.2.3.4"}) == "1.2.3.4"

    def test_takes_first_ip_from_a_list(self):
        assert get_client_ip({"X-Forwarded-For": "1.2.3.4, 5.6.7.8"}) == "1.2.3.4"

    def test_reads_cloudflare_header(self):
        assert get_client_ip({"CF-Connecting-IP": "8.8.8.8"}) == "8.8.8.8"

    def test_falls_back_to_localhost_for_a_domain_host(self):
        assert get_client_ip({"host": "example.com"}) == "127.0.0.1"


class TestBuildStoryCachePath:
    def test_is_deterministic_per_url(self):
        a = build_story_cache_path("https://x/y.jpg", "image")
        b = build_story_cache_path("https://x/y.jpg", "image")
        assert a == b

    def test_distinct_urls_give_distinct_paths(self):
        a = build_story_cache_path("https://x/1", "image")
        b = build_story_cache_path("https://x/2", "image")
        assert a != b

    def test_extension_follows_media_type(self):
        assert build_story_cache_path("u", "image").endswith(".jpg")
        assert build_story_cache_path("u", "video").endswith(".mp4")
