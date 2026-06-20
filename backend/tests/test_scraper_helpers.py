"""Unit tests for the pure (no-network) helpers in the scraper modules (Phase 3 coverage)."""

import base64

from conn_to_story import is_temporary_connection_error, parse_proxy
from storynavigationapi import add_cdn, decode_base64_url, humanize_time


class TestIsTemporaryConnectionError:
    def test_detects_known_transient_errors(self):
        assert is_temporary_connection_error("Connection aborted by peer") is True
        assert is_temporary_connection_error("Read timed out") is True
        assert is_temporary_connection_error("RemoteDisconnected('...')") is True

    def test_is_case_insensitive(self):
        assert is_temporary_connection_error("BROKEN PIPE") is True

    def test_rejects_non_transient_errors(self):
        assert is_temporary_connection_error("404 Not Found") is False
        assert is_temporary_connection_error("invalid credentials") is False


class TestParseProxy:
    def test_parses_authenticated_proxy(self):
        cfg = parse_proxy("http://user:pass@1.2.3.4:8080")
        assert cfg["server"] == "http://1.2.3.4:8080"
        assert cfg["username"] == "user"
        assert cfg["password"] == "pass"
        assert cfg["original_string"] == "http://user:pass@1.2.3.4:8080"

    def test_parses_proxy_without_credentials(self):
        cfg = parse_proxy("http://1.2.3.4:8080")
        assert cfg["server"] == "http://1.2.3.4:8080"
        assert "username" not in cfg


class TestDecodeBase64Url:
    def test_roundtrips_a_string(self):
        encoded = base64.urlsafe_b64encode(b"hello world").decode().rstrip("=")
        assert decode_base64_url(encoded) == "hello world"

    def test_returns_empty_string_on_garbage(self):
        # Контракт -> str: невалидный вход даёт "", а не None/исключение.
        assert decode_base64_url("!!!not-base64!!!") == ""


class TestAddCdn:
    def test_adds_prefix_when_missing(self):
        assert add_cdn("http://x/y.jpg").startswith("https://cdn.storynavigation.com/?")

    def test_is_idempotent(self):
        once = add_cdn("http://x/y.jpg")
        assert add_cdn(once) == once

    def test_passes_none_through(self):
        assert add_cdn(None) is None


def test_humanize_time_returns_input_on_invalid_format():
    # The bare except returns the original string unchanged for an unparseable value.
    assert humanize_time("not-a-time") == "not-a-time"
