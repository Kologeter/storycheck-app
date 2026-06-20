"""IP geolocation + client-IP/country helpers (moved from db_com.py, Phase 1 split).

Pure utilities with no DB dependency: a blocking ip-api lookup (get_country_by_ip), its cached
async wrapper (get_country_by_ip_async), client-IP extraction from request headers, IP validation,
and the language→country / country→currency maps. db_com.py re-exports these.
"""

import asyncio
import json
import re
import urllib.request

from app.core.logging import logger


def get_country_by_ip(ip_address: str) -> str | None:
    """
    Определяет код страны по IP адресу
    Возвращает двухбуквенный код страны (например, 'RU', 'US', 'DE')
    """
    if not ip_address or ip_address in ["127.0.0.1", "localhost", "::1"]:
        logger.debug(f"Пропускаем локальный IP: {ip_address}")
        return None

    # Проверяем, что это валидный IP, а не домен
    if not is_valid_ip(ip_address):
        logger.warning(f"Получен невалидный IP или домен: {ip_address}")
        return None

    try:
        # Используем бесплатный API для определения геолокации
        url = f"http://ip-api.com/json/{ip_address}?fields=countryCode,status"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=5) as response:
            if response.status == 200:
                data = json.loads(response.read().decode())

                if data.get("status") == "success":
                    country_code = data.get("countryCode")
                    if country_code:
                        logger.info(f"✅ IP {ip_address} определен как страна: {country_code}")
                        return country_code.upper()
                    else:
                        logger.warning(f"API вернул пустой country_code для IP {ip_address}")
                else:
                    logger.warning(f"API вернул ошибку для IP {ip_address}: {data}")
            else:
                logger.warning(
                    f"API геолокации вернул статус {response.status} для IP {ip_address}"
                )
    except Exception as e:
        logger.warning(f"Ошибка при определении страны для IP {ip_address}: {e}")

    return None


# Per-IP geolocation cache (successful lookups only) so repeated IPs don't re-hit the blocking
# ip-api request. Bounded to avoid unbounded growth; failed lookups are not cached so transient
# API errors can retry.
_country_by_ip_cache: dict[str, str] = {}
_COUNTRY_CACHE_MAX = 5000


async def get_country_by_ip_async(ip_address: str) -> str | None:
    """Async wrapper around get_country_by_ip.

    Runs the blocking urllib geolocation lookup in the default executor so it never blocks the
    event loop, and caches successful results per IP. Use this from async code instead of
    calling get_country_by_ip directly.
    """
    if not ip_address:
        return None
    cached = _country_by_ip_cache.get(ip_address)
    if cached is not None:
        return cached
    loop = asyncio.get_running_loop()
    country_code = await loop.run_in_executor(None, get_country_by_ip, ip_address)
    if country_code:
        # Evict the single oldest entry at capacity (FIFO) instead of clearing the whole cache —
        # a full clear caused a thundering herd of geolocation lookups every _COUNTRY_CACHE_MAX-th IP.
        if len(_country_by_ip_cache) >= _COUNTRY_CACHE_MAX:
            del _country_by_ip_cache[next(iter(_country_by_ip_cache))]
        _country_by_ip_cache[ip_address] = country_code
    return country_code


def get_country_by_language(language_code: str) -> str | None:
    """
    Определяет вероятную страну по языковому коду как fallback
    """
    if not language_code:
        return None

    language_to_country = {
        "ru": "RU",
        "en": "US",
        "de": "DE",
        "fr": "FR",
        "it": "IT",
        "es": "ES",
        "pt": "BR",
        "tr": "TR",
        "uk": "UA",
        "uz": "UZ",
        "ar": "AE",
        "zh": "CN",
        "ja": "JP",
        "ko": "KR",
    }

    country = language_to_country.get(language_code.lower())
    if country:
        logger.info(f"Определена страна {country} по языку {language_code}")
    return country


def get_client_ip(request_headers: dict) -> str:
    """
    Извлекает реальный IP клиента из заголовков запроса
    """
    # Проверяем различные заголовки для получения реального IP
    ip_headers = [
        "X-Forwarded-For",
        "X-Real-IP",
        "X-Client-IP",
        "CF-Connecting-IP",  # Cloudflare
        "True-Client-IP",
        "HTTP_X_FORWARDED_FOR",
        "HTTP_X_REAL_IP",
    ]

    for header in ip_headers:
        ip = request_headers.get(header)
        if ip:
            # X-Forwarded-For может содержать несколько IP через запятую
            if "," in ip:
                ip = ip.split(",")[0].strip()

            # Проверяем, что это валидный IP
            if is_valid_ip(ip):
                logger.debug(f"Найден валидный IP в заголовке {header}: {ip}")
                return ip
            else:
                logger.debug(f"Невалидный IP в заголовке {header}: {ip}")

    # Fallback - пытаемся получить из host, но только если это IP
    host = request_headers.get("host", "127.0.0.1")
    if ":" in host:
        host = host.split(":")[0]  # Убираем порт

    if is_valid_ip(host):
        logger.debug(f"Используем IP из host: {host}")
        return host
    else:
        logger.warning(f"Host содержит домен вместо IP: {host}, используем localhost")

        # Дополнительная попытка - проверяем другие заголовки
        additional_headers = [
            "x-forwarded-for",  # lowercase
            "x-real-ip",  # lowercase
            "forwarded",
            "client-ip",
            "remote-addr",
        ]

        for header in additional_headers:
            ip = request_headers.get(header)
            if ip and is_valid_ip(ip.split(",")[0].strip()):
                logger.info(f"Найден IP в дополнительном заголовке {header}: {ip}")
                return ip.split(",")[0].strip()

        return "127.0.0.1"


def is_valid_ip(ip: str) -> bool:
    """Проверяет, является ли строка валидным IP адресом"""
    ipv4_pattern = re.compile(r"^(\d{1,3}\.){3}\d{1,3}$")
    ipv6_pattern = re.compile(r"^([0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}$")

    if ipv4_pattern.match(ip):
        # Проверяем диапазоны для IPv4
        parts = ip.split(".")
        return all(0 <= int(part) <= 255 for part in parts)
    elif ipv6_pattern.match(ip):
        return True

    return False


def get_country_subscription_mapping() -> dict[str, dict[str, str]]:
    """
    Возвращает маппинг стран на валюты и языки
    """
    return {
        # Русскоязычные страны
        "RU": {"currency": "RUB", "language": "ru", "price_coefficient": 1.0},
        "BY": {"currency": "BYN", "language": "ru", "price_coefficient": 0.8},
        "KZ": {"currency": "KZT", "language": "ru", "price_coefficient": 1.2},
        # Европа
        "DE": {"currency": "EUR", "language": "de", "price_coefficient": 1.0},
        "FR": {"currency": "EUR", "language": "fr", "price_coefficient": 1.0},
        "IT": {"currency": "EUR", "language": "it", "price_coefficient": 1.0},
        "ES": {"currency": "EUR", "language": "es", "price_coefficient": 1.0},
        "NL": {"currency": "EUR", "language": "en", "price_coefficient": 1.0},
        "AT": {"currency": "EUR", "language": "de", "price_coefficient": 1.0},
        "BE": {"currency": "EUR", "language": "en", "price_coefficient": 1.0},
        # Англоязычные страны
        "US": {"currency": "USD", "language": "en", "price_coefficient": 1.0},
        "GB": {"currency": "GBP", "language": "en", "price_coefficient": 1.1},
        "CA": {"currency": "CAD", "language": "en", "price_coefficient": 0.9},
        "AU": {"currency": "AUD", "language": "en", "price_coefficient": 0.9},
        # Другие страны
        "TR": {"currency": "TRY", "language": "tr", "price_coefficient": 0.7},
        "UZ": {"currency": "UZS", "language": "uz", "price_coefficient": 0.5},
        "UA": {"currency": "UAH", "language": "uk", "price_coefficient": 0.6},
        "BR": {"currency": "BRL", "language": "pt-br", "price_coefficient": 0.8},
        "AE": {"currency": "AED", "language": "ar", "price_coefficient": 1.0},
        "SA": {"currency": "SAR", "language": "ar", "price_coefficient": 1.0},
        # По умолчанию
        "DEFAULT": {"currency": "USD", "language": "en", "price_coefficient": 1.0},
    }
