# POST https://storynavigation.com/get-user-last-stories
# {"userName":"kosman.v","isPrivate":"","instagramUserId":1627605059}
# https://stories-cdn.fun/aHR0cHM6Ly9zY29udGVudC1hdGwzLTMuY2RuaW5zdGFncmFtLmNvbS9vMS92L3QxNi9mMi9tNzgvQVFQX2FCM1ZXOFM4RVBnbzF0NDVJUy02bDNkSjlwS0FXcDY1V21vZlY4bkNGNmlQYS1OQjZQay1YeC1FUHlYSUNFaTdMOUZMdi1JZzNnOUYxb1BNVVJMMFBtMS1rdm5NOGpRaGJ0MC5tcDQ/c3RwPWRzdC1tcDQmZWZnPWV5SnhaVjluY205MWNITWlPaUpiWENKcFoxOTNaV0pmWkdWc2FYWmxjbmxmZG5SelgyOTBabHdpWFNJc0luWmxibU52WkdWZmRHRm5Jam9pZG5SelgzWnZaRjkxY214blpXNHVjM1J2Y25rdVl6SXVOekl3TG1KaGMyVnNhVzVsSW4wJl9uY19jYXQ9MTA5JnZzPTEyMTA4NDEwODA4MzkyMDJfMzE1NzUxODUmX25jX3ZzPUhCa3NGUUlZVVdsblgzaHdkbDl3YkdGalpXMWxiblJmY0dWeWJXRnVaVzUwWDNZeUx6ZEJORGt3UmpNd01UazJRa1pDT0ROR09FTTFNVGRHTWtSRFJVWXhRMEpHWDNacFpHVnZYMlJoYzJocGJtbDBMbTF3TkJVQUFzZ0JFZ0FWQWhnNmNHRnpjM1JvY205MVoyaGZaWFpsY25OMGIzSmxMMGRRYVU1emVEWm1hWHBIT0ZnMlZVTkJRMnhYVld0WmRuZGhUVFZpY0d0M1FVRkJSaFVDQXNnQkVnQW9BQmdBR3dHSUIzVnpaVjl2YVd3Qk1SVUFBQ2FHem9LVzRPelVQeFVDS0FKRE15d1hRQ2xtWm1abVptWVlFbVJoYzJoZlltRnpaV3hwYm1WZk1WOTJNUkVBZGVnSFplaWRBUUElM0QmX25jX3JpZD0yZDYxZmJhYWM2JmNjYj05LTQmb2g9MDBfQWZSbTUwNVZfSEN1LU1DNlllaS01TE43Nl90dVJpLTI4bUYyR3ltUEtEZEFIdyZvZT02ODZDNEUxNyZfbmNfc2lkPWQ4ZDAyYg==

import asyncio
import base64
import os
import time
import urllib.parse
from datetime import datetime, timedelta

import aiohttp
from bs4 import BeautifulSoup

# Импортируем функции для работы с прокси
from conn_to_story import get_proxy_count, get_working_proxy_config, mark_proxy_failed
from logger_config import logger


async def test_storynavigation_availability() -> bool:
    """
    Быстрая проверка доступности storynavigation.com
    """
    try:
        timeout = aiohttp.ClientTimeout(total=10, connect=5)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(
                "https://storynavigation.com/",
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                },
            ) as resp:
                if resp.status == 200:
                    logger.info("Storynavigation.com доступен")
                    return True
                else:
                    logger.warning(f"Storynavigation.com вернул статус {resp.status}")
                    return False

    except Exception as e:
        logger.warning(f"Storynavigation.com недоступен: {e}")
        return False


_CIRCUIT_BREAKER_CAP = 1000


def _prune_circuit_breaker(breaker: dict, now: float) -> None:
    """Bound the per-user circuit-breaker dict (Phase 2): when it grows past the cap, drop the
    entries that are no longer open (opened_until in the past), so it can't leak memory across
    unbounded unique usernames. Currently-open breakers are kept.
    """
    if len(breaker) > _CIRCUIT_BREAKER_CAP:
        stale = [k for k, v in breaker.items() if v.get("opened_until", 0) <= now]
        for key in stale:
            del breaker[key]


async def get_user_last_stories(user_name, is_private, instagram_user_id):
    userAgent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0"
    cookies = None
    xsrf_token = None
    use_proxy = os.getenv("USE_PROXY", "true").lower() == "true"
    max_proxy_attempts = get_proxy_count() if use_proxy else 1
    last_error = None

    # Circuit breaker для storynavigation.com
    if not hasattr(get_user_last_stories, "_circuit_breaker"):
        get_user_last_stories._circuit_breaker = {}

    circuit_key = f"storynavigation_{user_name}"
    circuit_data = get_user_last_stories._circuit_breaker.get(
        circuit_key, {"failures": 0, "last_failure": 0, "opened_until": 0}
    )

    # Проверяем circuit breaker
    current_time = time.time()
    _prune_circuit_breaker(get_user_last_stories._circuit_breaker, current_time)
    if circuit_data["opened_until"] > current_time:
        time_remaining = circuit_data["opened_until"] - current_time
        logger.warning(
            f"Circuit breaker открыт для {user_name}, пропускаем запрос. Осталось: {time_remaining:.1f}s"
        )
        # Вместо исключения возвращаем пустой результат
        return None

    # Максимальное количество попыток для 500 ошибок
    max_server_error_retries = int(os.getenv("MAX_SERVER_ERROR_RETRIES", "3"))

    for attempt in range(max_proxy_attempts + 1):
        proxy_cfg = None
        if use_proxy:
            proxy_cfg = get_working_proxy_config(1)
            if proxy_cfg:
                logger.info(f"Попытка {attempt + 1}: используется прокси {proxy_cfg['server']}")
            else:
                logger.warning("Нет доступных прокси (все на кулдауне), пропускаем попытку и ждём.")
                await asyncio.sleep(float(os.getenv("PROXY_GLOBAL_BACKOFF", "5")))
                continue
        else:
            logger.info("USE_PROXY=false — запуск без прокси!")
        session_params = {}
        if proxy_cfg:
            # aiohttp ожидает строку формата 'http://user:pass@host:port' или 'http://host:port'
            session_params["proxy"] = proxy_cfg["server"]
            if proxy_cfg.get("username") and proxy_cfg.get("password"):
                session_params["proxy_auth"] = aiohttp.BasicAuth(
                    proxy_cfg["username"], proxy_cfg["password"]
                )

        # Добавляем тайм-аут для сессии
        timeout = aiohttp.ClientTimeout(total=30, connect=10)
        session_params["timeout"] = timeout

        try:
            async with aiohttp.ClientSession(**session_params) as session:
                headers = {
                    "User-Agent": userAgent,
                    "Accept": "application/json, text/plain, */*",
                    "Accept-Language": "ru-RU,ru;q=0.8,en-US;q=0.5,en;q=0.3",
                    "Referer": f"https://storynavigation.com/ru/user/{user_name}",
                    "Origin": "https://storynavigation.com",
                }
                # 1. Получаем страницу пользователя, чтобы получить cookies и XSRF-токен
                url_profile = f"https://storynavigation.com/ru/user/{user_name}"
                async with session.get(url_profile, headers=headers) as resp:
                    text = await resp.text()
                    cookies = resp.cookies
                    xsrf_token = cookies.get("XSRF-TOKEN")
                    if xsrf_token:
                        xsrf_token = urllib.parse.unquote(xsrf_token.value)
                    if not xsrf_token:
                        soup = BeautifulSoup(text, "html.parser")
                        meta = soup.find("meta", attrs={"name": "csrf-token"})
                        if meta:
                            xsrf_token = meta["content"]
                    if not xsrf_token:
                        logger.error("Не удалось получить XSRF-TOKEN!")
                        return None
                # 2. Готовим POST-запрос
                url_api = "https://storynavigation.com/get-user-last-stories"
                headers_post = headers.copy()
                headers_post.update(
                    {
                        "Content-Type": "application/json;charset=utf-8",
                        "X-XSRF-TOKEN": xsrf_token,
                    }
                )
                data = {
                    "userName": user_name,
                    "isPrivate": is_private,
                    "instagramUserId": instagram_user_id,
                }
                async with session.post(url_api, headers=headers_post, json=data) as response:
                    content_type = response.headers.get("Content-Type", "")
                    text = await response.text()

                    # Улучшенная обработка различных HTTP статусов
                    if response.status == 200:
                        logger.info(
                            f"POST {url_api} [{response.status} {content_type}]: {text[:200]}"
                        )

                        # Сбрасываем circuit breaker при успешном ответе
                        if circuit_data["failures"] > 0:
                            circuit_data["failures"] = 0
                            circuit_data["opened_until"] = 0
                            get_user_last_stories._circuit_breaker[circuit_key] = circuit_data
                            logger.info(
                                f"Circuit breaker сброшен для {user_name} после успешного ответа"
                            )

                        if "application/json" in content_type:
                            return await response.json()
                        else:
                            logger.error(f"Не JSON-ответ: {text}")
                            return None
                    elif response.status == 429:
                        # Rate limiting - увеличиваем задержку
                        retry_after = response.headers.get("Retry-After", "60")
                        delay = int(retry_after) if retry_after.isdigit() else 60
                        logger.warning(f"Rate limit (429) для {user_name}, ждем {delay}s")
                        await asyncio.sleep(delay)
                        raise Exception(f"Rate limit: retry after {delay}s")
                    elif response.status == 500:
                        # Server Error - возвращаем пустой результат вместо исключения
                        logger.warning(f"Server Error (500) для {user_name}: {text[:200]}")
                        return None
                    elif response.status == 503:
                        # Service Unavailable - возвращаем пустой результат вместо исключения
                        logger.warning(f"Service Unavailable (503) для {user_name}: {text[:200]}")
                        return None
                    elif response.status == 404:
                        # Not Found - может быть фатальная ошибка
                        logger.warning(f"Not Found (404) для {user_name}: {text[:200]}")
                        return None  # Возвращаем None вместо исключения
                    else:
                        # Другие ошибки
                        logger.error(
                            f"Unexpected status {response.status} для {user_name}: {text[:200]}"
                        )
                        raise Exception(f"HTTP {response.status}: {text[:200]}")
        except Exception as e:
            last_error = e
            error_str = str(e).lower()

            # Проверяем тип ошибки
            is_proxy_error = any(
                keyword in error_str
                for keyword in [
                    "proxy",
                    "timeout",
                    "connection",
                    "network",
                    "blocked",
                    "cannot connect",
                    "cannot assign requested address",
                ]
            )

            is_server_error = any(
                keyword in error_str
                for keyword in ["server error (500)", "service unavailable (503)", "rate limit"]
            )

            # Обработка серверных ошибок
            if is_server_error:
                circuit_data["failures"] += 1
                circuit_data["last_failure"] = current_time

                # Экспоненциальная задержка для серверных ошибок
                if circuit_data["failures"] <= max_server_error_retries:
                    delay = min(60, 2 ** circuit_data["failures"])  # Макс 60 секунд
                    logger.warning(
                        f"Серверная ошибка для {user_name} (попытка {circuit_data['failures']}/{max_server_error_retries}): {e}"
                    )
                    logger.info(f"Экспоненциальная задержка: {delay}s")
                    await asyncio.sleep(delay)

                    # Сохраняем обновленные данные circuit breaker
                    get_user_last_stories._circuit_breaker[circuit_key] = circuit_data

                    # Продолжаем попытки с тем же прокси
                    continue
                else:
                    # Превышено количество попыток - открываем circuit breaker
                    circuit_timeout = int(os.getenv("CIRCUIT_BREAKER_TIMEOUT", "300"))  # 5 минут
                    circuit_data["opened_until"] = current_time + circuit_timeout
                    get_user_last_stories._circuit_breaker[circuit_key] = circuit_data

                    logger.error(
                        f"Circuit breaker открыт для {user_name} на {circuit_timeout}s после {circuit_data['failures']} неудач"
                    )
                    # Вместо исключения возвращаем пустой результат
                    return None

            # Обработка прокси ошибок
            elif proxy_cfg and is_proxy_error:
                logger.warning(f"Ошибка с прокси {proxy_cfg['server']} для {user_name}: {e}")
                mark_proxy_failed(proxy_cfg)
                if attempt < max_proxy_attempts - 1:
                    logger.info(f"Пробуем следующий прокси для {user_name}")
                    continue

            # Обработка других ошибок
            else:
                logger.error(f"Ошибка при получении историй для {user_name}: {e}")

            if attempt == max_proxy_attempts - 1:
                # Вместо исключения возвращаем пустой результат
                logger.warning(
                    f"Все попытки исчерпаны для {user_name}, возвращаем пустой результат"
                )
                return None

    # Если у нас есть ошибка и мы дошли до сюда, возвращаем пустой результат
    if last_error:
        logger.warning(f"Возвращаем пустой результат после всех попыток для {user_name}")
        return None


async def get_user_highlights(user_name, user_id):
    """
    Получает highlights (основные моменты) пользователя Instagram через storynavigation.com API

    Args:
        user_name: Имя пользователя Instagram
        user_id: ID пользователя Instagram (можно получить из get_user_profile)

    Returns:
        dict: Список highlights или None при ошибке
    """
    userAgent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0"
    cookies = None
    xsrf_token = None
    use_proxy = os.getenv("USE_PROXY", "true").lower() == "true"
    max_proxy_attempts = get_proxy_count() if use_proxy else 1
    last_error = None

    # Circuit breaker для highlights
    if not hasattr(get_user_highlights, "_circuit_breaker"):
        get_user_highlights._circuit_breaker = {}

    circuit_key = f"highlights_{user_name}"
    circuit_data = get_user_highlights._circuit_breaker.get(
        circuit_key, {"failures": 0, "last_failure": 0, "opened_until": 0}
    )

    # Проверяем circuit breaker
    current_time = time.time()
    _prune_circuit_breaker(get_user_highlights._circuit_breaker, current_time)
    if circuit_data["opened_until"] > current_time:
        time_remaining = circuit_data["opened_until"] - current_time
        logger.warning(
            f"Circuit breaker открыт для highlights {user_name}, пропускаем запрос. Осталось: {time_remaining:.1f}s"
        )
        # Вместо исключения возвращаем пустой результат
        return []

    # Максимальное количество попыток для серверных ошибок
    max_server_error_retries = int(os.getenv("MAX_SERVER_ERROR_RETRIES", "3"))

    for attempt in range(max_proxy_attempts + 1):
        proxy_cfg = None
        if use_proxy:
            proxy_cfg = get_working_proxy_config(1)
            if proxy_cfg:
                logger.info(
                    f"Попытка {attempt + 1}: используется прокси {proxy_cfg['server']} для highlights {user_name}"
                )
            else:
                logger.warning("Нет доступных прокси для highlights, попытка без прокси!")
                # Если нет рабочих прокси, пробуем без прокси только один раз
                if attempt >= 1:
                    logger.error(
                        f"Все прокси исчерпаны для highlights {user_name}, прерываем попытки"
                    )
                    break
        else:
            logger.info("USE_PROXY=false — запуск без прокси для highlights!")

        session_params = {}
        if proxy_cfg:
            session_params["proxy"] = proxy_cfg["server"]
            if proxy_cfg.get("username") and proxy_cfg.get("password"):
                session_params["proxy_auth"] = aiohttp.BasicAuth(
                    proxy_cfg["username"], proxy_cfg["password"]
                )

        # Добавляем тайм-аут для сессии
        timeout = aiohttp.ClientTimeout(total=30, connect=10)
        session_params["timeout"] = timeout

        try:
            async with aiohttp.ClientSession(**session_params) as session:
                headers = {
                    "User-Agent": userAgent,
                    "Accept": "application/json, text/plain, */*",
                    "Accept-Language": "ru-RU,ru;q=0.8,en-US;q=0.5,en;q=0.3",
                    "Referer": f"https://storynavigation.com/ru/user/{user_name}",
                    "Origin": "https://storynavigation.com",
                }

                # 1. Получаем страницу пользователя для получения cookies и XSRF-токена
                url_profile = f"https://storynavigation.com/ru/user/{user_name}"
                async with session.get(url_profile, headers=headers) as resp:
                    text = await resp.text()
                    cookies = resp.cookies
                    xsrf_token = cookies.get("XSRF-TOKEN")
                    if xsrf_token:
                        xsrf_token = urllib.parse.unquote(xsrf_token.value)
                    if not xsrf_token:
                        soup = BeautifulSoup(text, "html.parser")
                        meta = soup.find("meta", attrs={"name": "csrf-token"})
                        if meta:
                            xsrf_token = meta["content"]
                    if not xsrf_token:
                        logger.error(f"Не удалось получить XSRF-TOKEN для highlights {user_name}!")
                        return None

                # 2. Готовим POST-запрос для получения highlights
                url_api = "https://storynavigation.com/get-user-highlights"
                headers_post = headers.copy()
                headers_post.update(
                    {
                        "Content-Type": "application/json;charset=utf-8",
                        "X-XSRF-TOKEN": xsrf_token,
                    }
                )
                data = {"userName": user_name, "userId": user_id}

                async with session.post(url_api, headers=headers_post, json=data) as response:
                    content_type = response.headers.get("Content-Type", "")
                    text = await response.text()

                    # Улучшенная обработка различных HTTP статусов
                    if response.status == 200:
                        logger.info(
                            f"POST {url_api} [{response.status} {content_type}]: Получены highlights для {user_name}"
                        )

                        # Сбрасываем circuit breaker при успешном ответе
                        if circuit_data["failures"] > 0:
                            circuit_data["failures"] = 0
                            circuit_data["opened_until"] = 0
                            get_user_highlights._circuit_breaker[circuit_key] = circuit_data
                            logger.info(
                                f"Circuit breaker сброшен для highlights {user_name} после успешного ответа"
                            )

                        if "application/json" in content_type:
                            highlights_data = await response.json()

                            # Отладочное логирование для понимания структуры данных от API
                            logger.info(f"🔍 API DEBUG: тип ответа: {type(highlights_data)}")
                            if hasattr(highlights_data, "__len__"):
                                logger.info(f"🔍 API DEBUG: размер ответа: {len(highlights_data)}")
                            if hasattr(highlights_data, "__iter__") and not isinstance(
                                highlights_data, str
                            ):
                                # Показываем первые 2 элемента для отладки
                                for i, item in enumerate(highlights_data[:2]):
                                    logger.info(
                                        f"🔍 API DEBUG: элемент {i}: тип={type(item)}, ключи={list(item.keys()) if isinstance(item, dict) else 'не словарь'}"
                                    )

                            # Если ответ - пустой массив, это нормально (у пользователя нет highlights)
                            if isinstance(highlights_data, list):
                                logger.info(
                                    f"Получено {len(highlights_data)} highlights для {user_name}"
                                )
                                return highlights_data
                            else:
                                logger.warning(
                                    f"Неожиданный формат ответа highlights для {user_name}: {type(highlights_data)}"
                                )
                                return highlights_data
                        else:
                            logger.error(f"Не JSON-ответ для highlights {user_name}: {text}")
                            return None
                    elif response.status == 429:
                        # Rate limiting - увеличиваем задержку
                        retry_after = response.headers.get("Retry-After", "60")
                        delay = int(retry_after) if retry_after.isdigit() else 60
                        logger.warning(
                            f"Rate limit (429) для highlights {user_name}, ждем {delay}s"
                        )
                        await asyncio.sleep(delay)
                        raise Exception(f"Rate limit: retry after {delay}s")
                    elif response.status == 500:
                        # Server Error - возвращаем пустой результат вместо исключения
                        logger.warning(
                            f"Server Error (500) для highlights {user_name}: {text[:200]}"
                        )
                        return []
                    elif response.status == 503:
                        # Service Unavailable - возвращаем пустой результат вместо исключения
                        logger.warning(
                            f"Service Unavailable (503) для highlights {user_name}: {text[:200]}"
                        )
                        return []
                    elif response.status == 404:
                        # Not Found - пользователь не найден или нет highlights
                        logger.info(f"Highlights не найдены (404) для {user_name}")
                        return []  # Возвращаем пустой массив вместо None
                    else:
                        # Другие ошибки
                        logger.error(
                            f"Unexpected status {response.status} для highlights {user_name}: {text[:200]}"
                        )
                        raise Exception(f"HTTP {response.status}: {text[:200]}")

        except Exception as e:
            last_error = e
            error_str = str(e).lower()

            # Проверяем тип ошибки
            is_proxy_error = any(
                keyword in error_str
                for keyword in [
                    "proxy",
                    "timeout",
                    "connection",
                    "network",
                    "blocked",
                    "cannot connect",
                    "cannot assign requested address",
                ]
            )

            is_server_error = any(
                keyword in error_str
                for keyword in ["server error (500)", "service unavailable (503)", "rate limit"]
            )

            # Обработка серверных ошибок
            if is_server_error:
                circuit_data["failures"] += 1
                circuit_data["last_failure"] = current_time

                # Экспоненциальная задержка для серверных ошибок
                if circuit_data["failures"] <= max_server_error_retries:
                    delay = min(60, 2 ** circuit_data["failures"])  # Макс 60 секунд
                    logger.warning(
                        f"Серверная ошибка для highlights {user_name} (попытка {circuit_data['failures']}/{max_server_error_retries}): {e}"
                    )
                    logger.info(f"Экспоненциальная задержка: {delay}s")
                    await asyncio.sleep(delay)

                    # Сохраняем обновленные данные circuit breaker
                    get_user_highlights._circuit_breaker[circuit_key] = circuit_data

                    # Продолжаем попытки с тем же прокси
                    continue
                else:
                    # Превышено количество попыток - открываем circuit breaker
                    circuit_timeout = int(os.getenv("CIRCUIT_BREAKER_TIMEOUT", "300"))  # 5 минут
                    circuit_data["opened_until"] = current_time + circuit_timeout
                    get_user_highlights._circuit_breaker[circuit_key] = circuit_data

                    logger.error(
                        f"Circuit breaker открыт для highlights {user_name} на {circuit_timeout}s после {circuit_data['failures']} неудач"
                    )
                    # Вместо исключения возвращаем пустой результат
                    return []

            # Обработка прокси ошибок
            elif proxy_cfg and is_proxy_error:
                logger.warning(
                    f"Ошибка с прокси {proxy_cfg['server']} для highlights {user_name}: {e}"
                )
                mark_proxy_failed(proxy_cfg)
                if attempt < max_proxy_attempts - 1:
                    logger.info(f"Пробуем следующий прокси для highlights {user_name}")
                    continue

            # Обработка других ошибок
            else:
                logger.error(f"Ошибка при получении highlights для {user_name}: {e}")

            if attempt == max_proxy_attempts - 1:
                # Вместо исключения возвращаем пустой результат
                logger.warning(
                    f"Все попытки исчерпаны для highlights {user_name}, возвращаем пустой результат"
                )
                return []

    # Если у нас есть ошибка и мы дошли до сюда, возвращаем пустой результат
    if last_error:
        logger.warning(f"Возвращаем пустой результат после всех попыток для highlights {user_name}")
        return []


async def get_user_highlights_with_profile(username):
    """
    Получает highlights пользователя, автоматически получая user_id из профиля

    Args:
        username: Имя пользователя Instagram

    Returns:
        dict: Словарь с профилем пользователя и его highlights
    """
    logger.info(f"Получение highlights для {username} с автоматическим определением user_id")

    # Сначала получаем профиль пользователя для получения user_id
    profile = await get_user_profile(username)
    if not profile or not profile.get("found") or not profile.get("accountInfo"):
        logger.warning(f"Профиль не найден для {username}")
        return {"user_info": None, "highlights": [], "error": "Profile not found"}

    account = profile["accountInfo"]
    user_id = account.get("id")

    if not user_id:
        logger.warning(f"User ID не найден в профиле для {username}")
        return {"user_info": account, "highlights": [], "error": "User ID not found"}

    # Формируем информацию о пользователе
    user_info = {
        "user_id": user_id,
        "username": account.get("username"),
        "is_private": account.get("isPrivate", False),
        "full_name": account.get("fullName"),
        "biography": account.get("biography"),
        "followers": account.get("followedByCount"),
        "following": account.get("followsCount"),
        "posts": account.get("mediaCount"),
        "profile_pic_url": add_cdn(account.get("profilePicUrl")),
    }

    # Получаем highlights
    try:
        highlights_raw = await get_user_highlights(username, user_id)
        if highlights_raw is None:
            logger.warning(f"Не удалось получить highlights для {username}")
            return {"user_info": user_info, "highlights": [], "error": "Failed to fetch highlights"}

        # Обрабатываем highlights
        processed_highlights = []
        for highlight in highlights_raw:
            # Формируем URL для thumbnail
            thumbnail_url = None
            thumbnail_b64 = highlight.get("imageThumbnail")
            if thumbnail_b64:
                # Используем CDN storyviewer.com для thumbnail
                thumbnail_url = f"https://cdn.storyviewer.com/{thumbnail_b64}"

            processed_highlight = {
                "node": {
                    "id": highlight.get("id"),
                    "title": highlight.get("title"),
                    "cover_media": {"thumbnail_src": thumbnail_url},
                }
            }

            processed_highlights.append(processed_highlight)

        logger.info(f"Успешно получено {len(processed_highlights)} highlights для {username}")

        return {"user_info": user_info, "highlights": processed_highlights}

    except Exception as e:
        logger.error(f"Ошибка при получении highlights для {username}: {e}")
        return {"user_info": user_info, "highlights": [], "error": str(e)}


def get_circuit_breaker_status(username: str = None) -> dict:
    """
    Получает текущее состояние circuit breaker для отладки и мониторинга

    Args:
        username: Имя пользователя для проверки конкретного circuit breaker
                 Если None, возвращает все circuit breaker

    Returns:
        dict: Состояние circuit breaker(ов)
    """
    if not hasattr(get_user_last_stories, "_circuit_breaker"):
        return {}

    circuit_breakers = get_user_last_stories._circuit_breaker
    current_time = time.time()

    if username:
        circuit_key = f"storynavigation_{username}"
        circuit_data = circuit_breakers.get(circuit_key, {})

        if not circuit_data:
            return {"username": username, "status": "not_found"}

        is_open = circuit_data.get("opened_until", 0) > current_time
        time_remaining = max(0, circuit_data.get("opened_until", 0) - current_time)

        return {
            "username": username,
            "status": "open" if is_open else "closed",
            "failures": circuit_data.get("failures", 0),
            "last_failure": circuit_data.get("last_failure", 0),
            "time_remaining": time_remaining if is_open else 0,
            "opened_until": circuit_data.get("opened_until", 0),
        }
    else:
        # Возвращаем все circuit breaker
        result = {}
        for circuit_key, circuit_data in circuit_breakers.items():
            if circuit_key.startswith("storynavigation_"):
                username = circuit_key.replace("storynavigation_", "")
                is_open = circuit_data.get("opened_until", 0) > current_time
                time_remaining = max(0, circuit_data.get("opened_until", 0) - current_time)

                result[username] = {
                    "status": "open" if is_open else "closed",
                    "failures": circuit_data.get("failures", 0),
                    "last_failure": circuit_data.get("last_failure", 0),
                    "time_remaining": time_remaining if is_open else 0,
                    "opened_until": circuit_data.get("opened_until", 0),
                }

        return result


def reset_circuit_breaker(username: str) -> bool:
    """
    Принудительно сбрасывает circuit breaker для указанного пользователя

    Args:
        username: Имя пользователя для сброса circuit breaker

    Returns:
        bool: True если circuit breaker был сброшен, False если не найден
    """
    if not hasattr(get_user_last_stories, "_circuit_breaker"):
        return False

    circuit_key = f"storynavigation_{username}"
    circuit_breakers = get_user_last_stories._circuit_breaker

    if circuit_key in circuit_breakers:
        circuit_breakers[circuit_key] = {"failures": 0, "last_failure": 0, "opened_until": 0}
        logger.info(f"Circuit breaker принудительно сброшен для {username}")
        return True

    return False


async def get_video_url_from_response(response_json):
    # Проверяем, что есть истории
    stories = response_json.get("lastStories", [])
    if not stories:
        logger.debug("Нет историй в ответе")
        return []

    result = []
    for story in stories:
        story_type = story.get("type")
        thumbnail_b64 = story.get("thumbnailUrl")
        entry = {"thumbnailUrl": thumbnail_b64}
        if story_type == "video":
            video_url_b64 = story.get("videoUrl")
            if video_url_b64:
                try:
                    video_url_decoded = base64.b64decode(video_url_b64).decode("utf-8")
                except Exception as e:
                    logger.error(f"Ошибка декодирования base64: {e}")
                    video_url_decoded = None
                if not video_url_decoded or not video_url_decoded.startswith("http"):
                    video_url_decoded = "https://stories-cdn.fun/" + video_url_b64
                entry["videoUrl_base64"] = video_url_b64
                entry["videoUrl_decoded"] = video_url_decoded
        result.append(entry)
    return result


async def get_user_profile(user_name):
    userAgent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0"
    async with aiohttp.ClientSession() as session:
        # 1. Получаем XSRF-TOKEN и laravel_session через GET-запрос к профилю
        url_profile = f"https://storynavigation.com/ru/user/{user_name}"
        headers = {
            "User-Agent": userAgent,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "ru-RU,ru;q=0.8,en-US;q=0.5,en;q=0.3",
            "Referer": url_profile,
            "Origin": "https://storynavigation.com",
        }
        async with session.get(url_profile, headers=headers) as resp:
            text = await resp.text()
            cookies = resp.cookies
            xsrf_token = cookies.get("XSRF-TOKEN")
            if xsrf_token:
                xsrf_token = urllib.parse.unquote(xsrf_token.value)
            if not xsrf_token:
                soup = BeautifulSoup(text, "html.parser")
                meta = soup.find("meta", attrs={"name": "csrf-token"})
                if meta:
                    xsrf_token = meta["content"]
            if not xsrf_token:
                logger.error("Не удалось получить XSRF-TOKEN!")
                return None
        # 2. Делаем POST-запрос к get-user-profile
        url_api = "https://storynavigation.com/get-user-profile"
        headers_post = headers.copy()
        headers_post.update(
            {
                "Content-Type": "application/json;charset=utf-8",
                "X-XSRF-TOKEN": xsrf_token,
            }
        )
        data = {"userName": user_name}
        async with session.post(url_api, headers=headers_post, json=data) as response:
            content_type = response.headers.get("Content-Type", "")
            text = await response.text()
            logger.debug(f"Response status: {response.status}, content_type: {content_type}")
            logger.debug(f"Response text: {text[:200]}...")
            if "application/json" in content_type:
                return await response.json()
            else:
                logger.error(f"Не JSON-ответ: {text}")
                return None


async def req_to_storyviewer(username):
    # Заглушка: здесь должен быть ваш основной способ получения историй
    # Верните None для теста fallback
    return None


def humanize_time(created_time_str):
    # created_time_str: '23:37:07' (пример)
    try:
        now = datetime.now()
        created_time = datetime.strptime(created_time_str, "%H:%M:%S")
        # Если время больше текущего, значит это было вчера
        if created_time > now:
            created_time = created_time - timedelta(days=1)
        delta = now - created_time.replace(year=now.year, month=now.month, day=now.day)
        seconds = int(delta.total_seconds())
        if seconds < 60:
            return f"{seconds} seconds ago"
        elif seconds < 3600:
            minutes = seconds // 60
            return f"{minutes} minutes ago"
        elif seconds < 86400:
            hours = seconds // 3600
            return f"{hours} hours ago"
        else:
            days = seconds // 86400
            return f"{days} days ago"
    except Exception:
        return created_time_str


def decode_base64_url(encoded_url: str) -> str:
    """Безопасное декодирование base64"""
    try:
        padding = "=" * (-len(encoded_url) % 4)
        return base64.urlsafe_b64decode(encoded_url + padding).decode("utf-8")
    except Exception as e:
        logger.error(f"Ошибка декодирования base64: {e}")
        return ""  # сохраняем контракт -> str (None ломал бы вызывающий код)


CDN_PREFIX = "https://cdn.storynavigation.com/?"


def add_cdn(url: str | None) -> str | None:
    """
    Если ссылка ещё не содержит CDN-префикс, добавляем его.
    Возвращаем None, если входной url пустой.
    """
    if url and not url.startswith(CDN_PREFIX):
        return f"{CDN_PREFIX}{url}"
    return url


async def get_stories_with_fallback(username):
    logger.info(f"Основной способ не дал результата для {username}, пробуем storynavigationapi...")

    # Быстрая проверка доступности сервиса
    if not await test_storynavigation_availability():
        logger.warning("Storynavigation.com недоступен, возвращаем пустой результат")
        return None

    profile = await get_user_profile(username)
    if not profile or not profile.get("found") or not profile.get("accountInfo"):
        logger.error("Профиль не найден или нет информации о пользователе.")
        return None

    account = profile["accountInfo"]
    user_id = account.get("id")
    username = account.get("username")
    is_private = account.get("isPrivate", False)
    profile_pic_raw = account.get("profilePicUrl")

    info_user = {
        "user_id": user_id,
        "username": username,
        "is_private": is_private,
        "full_name": account.get("fullName"),
        "biography": account.get("biography"),
        "followers": account.get("followedByCount"),
        "following": account.get("followsCount"),
        "posts": account.get("mediaCount"),
        "profile_pic_url": add_cdn(profile_pic_raw),
    }

    # Получаем stories
    stories = []
    response = await get_user_last_stories(username, is_private, user_id)
    if response and "lastStories" in response:
        stories_info = []

        for story in response["lastStories"]:
            story_type = story.get("type")
            thumbnail_b64 = story.get("thumbnailUrl")
            video_b64 = story.get("videoUrl")

            # decoded_thumbnail = decode_base64_url(thumbnail_b64) if thumbnail_b64 else None
            decoded_thumbnail = thumbnail_b64 if thumbnail_b64 else None
            decoded_video = (
                decode_base64_url(video_b64) if story_type == "video" and video_b64 else None
            )

            story_entry = {
                "type": story_type,
                "createdTime": story.get("createdTime"),
                "thumbnailUrl": decoded_thumbnail,
            }

            if decoded_video:
                story_entry["videoUrl_decoded"] = decoded_video

            stories_info.append(story_entry)

        for idx, story in enumerate(stories_info, 1):
            media_type = "video" if "videoUrl_decoded" in story else "image"

            # ► если видео — берём уже декодированный URL
            if media_type == "video":
                source = story["videoUrl_decoded"]

            # ► если картинка — подставляем CDN-префикс перед base64-строкой
            else:
                thumbnail = story["thumbnailUrl"]
                # защитимся от ситуации, когда thumbnail пустой или уже префиксован
                if thumbnail and not thumbnail.startswith(CDN_PREFIX):
                    source = f"{CDN_PREFIX}{thumbnail}"
                else:
                    source = thumbnail  # оставляем как есть (на всякий случай)

            taken_at = story.get("createdTime")
            taken_at_human = humanize_time(taken_at) if taken_at else None

            if source:
                stories.append(
                    {
                        "id": str(idx),
                        "media_type": media_type,
                        "source": source,
                        "taken_at": taken_at_human,
                    }
                )
    else:
        logger.warning(f"Истории не найдены для {username}")

    # Получаем highlights
    highlights = []
    try:
        logger.info(f"📌 Получение highlights для {username} inst_id: {user_id}")
        highlights_result = await get_user_highlights(username, user_id)

        # Отладочное логирование для понимания структуры данных
        logger.info(f"🔍 DEBUG: тип результата highlights: {type(highlights_result)}")
        if highlights_result is not None:
            logger.info(
                f"🔍 DEBUG: размер результата: {len(highlights_result) if hasattr(highlights_result, '__len__') else 'неизвестно'}"
            )
            if hasattr(highlights_result, "__iter__") and not isinstance(highlights_result, str):
                # Показываем первые 3 элемента для отладки
                for i, item in enumerate(highlights_result[:3]):
                    logger.info(f"🔍 DEBUG: элемент {i}: тип={type(item)}, содержание={item}")

        # get_user_highlights возвращает список напрямую, а не словарь с ключом "highlights"
        if highlights_result is not None:
            if isinstance(highlights_result, list):
                # Обрабатываем список highlights
                for i, highlight in enumerate(highlights_result):
                    try:
                        # Дополнительная проверка типа элемента
                        if not isinstance(highlight, dict):
                            logger.warning(
                                f"⚠️ Элемент {i} не является словарем: {type(highlight)}, пропускаем"
                            )
                            continue

                        # Формируем URL для thumbnail
                        thumbnail_url = None
                        thumbnail_b64 = highlight.get("imageThumbnail")
                        if thumbnail_b64:
                            # Используем CDN storyviewer.com для thumbnail
                            thumbnail_url = f"https://cdn.storyviewer.com/{thumbnail_b64}"

                        processed_highlight = {
                            "node": {
                                "id": highlight.get("id"),
                                "title": highlight.get("title"),
                                "cover_media": {"thumbnail_src": thumbnail_url},
                            }
                        }

                        highlights.append(processed_highlight)

                    except Exception as item_error:
                        logger.warning(f"⚠️ Ошибка обработки highlight {i}: {item_error}")
                        continue

                logger.info(f"✅ Получено {len(highlights)} highlights для {username}")
            else:
                logger.warning(
                    f"⚠️ Неожиданный тип результата highlights для {username}: {type(highlights_result)}"
                )
        else:
            logger.warning(f"⚠️ Highlights не найдены для {username}")

    except Exception as e:
        logger.warning(f"⚠️ Ошибка при получении highlights для {username}: {e}")

    return {"user_info": info_user, "stories": stories, "highlights": highlights}


async def detail_req_to_storynavigation_sync(
    user_id: int, highlight_id: str, username: str, proxy_cfg: dict = None
) -> dict:
    """
    Получение детальной информации о highlight stories через storynavigation.com API
    """
    logger.info(
        f"Начало получения детальной информации highlight для {username} (highlight_id: {highlight_id}) через storynavigation.com"
    )

    # Быстрая проверка доступности сервиса
    if not await test_storynavigation_availability():
        logger.warning(
            f"Storynavigation.com недоступен, возвращаем пустой результат для {username}"
        )
        return {"items": []}

    userAgent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0"
    use_proxy = os.getenv("USE_PROXY", "true").lower() == "true"
    max_proxy_attempts = get_proxy_count() if use_proxy else 1
    last_error = None

    # Circuit breaker для storynavigation.com
    if not hasattr(detail_req_to_storynavigation_sync, "_circuit_breaker"):
        detail_req_to_storynavigation_sync._circuit_breaker = {}

    circuit_key = f"storynavigation_highlights_{username}_{highlight_id}"
    circuit_data = detail_req_to_storynavigation_sync._circuit_breaker.get(
        circuit_key, {"failures": 0, "last_failure": 0, "opened_until": 0}
    )

    # Проверяем circuit breaker
    current_time = time.time()
    if circuit_data["opened_until"] > current_time:
        time_remaining = circuit_data["opened_until"] - current_time
        logger.warning(
            f"Circuit breaker открыт для highlights {username}, пропускаем запрос. Осталось: {time_remaining:.1f}s"
        )
        # Вместо исключения возвращаем пустой результат
        return {"items": []}

    # Максимальное количество попыток для 500 ошибок
    max_server_error_retries = int(os.getenv("MAX_SERVER_ERROR_RETRIES", "3"))

    for attempt in range(max_proxy_attempts + 1):
        proxy_cfg_local = None
        if use_proxy:
            proxy_cfg_local = get_working_proxy_config(1)
            if proxy_cfg_local:
                logger.info(
                    f"Попытка {attempt + 1}: используется прокси {proxy_cfg_local['server']}"
                )
            else:
                logger.warning("Нет доступных прокси, запуск без прокси!")
                if attempt > 0:  # Если это не первая попытка и нет прокси, прекращаем
                    logger.error("Все прокси исчерпаны, прерываем попытки")
                    break
        else:
            logger.info("USE_PROXY=false — запуск без прокси!")

        session_params = {}
        if proxy_cfg_local:
            session_params["proxy"] = proxy_cfg_local["server"]
            if proxy_cfg_local.get("username") and proxy_cfg_local.get("password"):
                session_params["proxy_auth"] = aiohttp.BasicAuth(
                    proxy_cfg_local["username"], proxy_cfg_local["password"]
                )

        # Добавляем тайм-аут для сессии
        timeout = aiohttp.ClientTimeout(total=30, connect=10)
        session_params["timeout"] = timeout

        try:
            async with aiohttp.ClientSession(**session_params) as session:
                headers = {
                    "User-Agent": userAgent,
                    "Accept": "application/json, text/plain, */*",
                    "Accept-Language": "ru-RU,ru;q=0.8,en-US;q=0.5,en;q=0.3",
                    "Referer": f"https://storynavigation.com/ru/user/{username}",
                    "Origin": "https://storynavigation.com",
                }

                # 1. Получаем страницу пользователя для получения cookies и XSRF-токена
                url_profile = f"https://storynavigation.com/ru/user/{username}"
                async with session.get(url_profile, headers=headers) as resp:
                    text = await resp.text()
                    cookies = resp.cookies
                    xsrf_token = cookies.get("XSRF-TOKEN")
                    if xsrf_token:
                        xsrf_token = urllib.parse.unquote(xsrf_token.value)
                    if not xsrf_token:
                        soup = BeautifulSoup(text, "html.parser")
                        meta = soup.find("meta", attrs={"name": "csrf-token"})
                        if meta:
                            xsrf_token = meta["content"]
                    if not xsrf_token:
                        logger.error(f"Не удалось получить XSRF-TOKEN для highlights {username}!")
                        return {"items": []}  # контракт -> dict, None ломал бы вызывающий код

                # 2. Готовим POST-запрос для получения highlight stories
                url_api = "https://storynavigation.com/get-highlight-stories"
                headers_post = headers.copy()
                headers_post.update(
                    {
                        "Content-Type": "application/json;charset=utf-8",
                        "X-XSRF-TOKEN": xsrf_token,
                    }
                )

                # Используем highlight_id как payload
                data = highlight_id

                async with session.post(url_api, headers=headers_post, json=data) as response:
                    content_type = response.headers.get("Content-Type", "")
                    text = await response.text()

                    # Улучшенная обработка различных HTTP статусов
                    if response.status == 200:
                        logger.info(
                            f"POST {url_api} [{response.status} {content_type}]: Получены highlight stories для {username}"
                        )

                        # Сбрасываем circuit breaker при успешном ответе
                        if circuit_data["failures"] > 0:
                            logger.info(f"Circuit breaker сброшен для highlights {username}")
                            circuit_data.update(
                                {"failures": 0, "last_failure": 0, "opened_until": 0}
                            )
                            detail_req_to_storynavigation_sync._circuit_breaker[circuit_key] = (
                                circuit_data
                            )

                        try:
                            json_data = await response.json()
                            logger.info(
                                f"Успешно получены highlight stories для {username}: {len(json_data) if isinstance(json_data, list) else 'не список'} элементов"
                            )

                            # Преобразуем ответ в формат, совместимый с detail_req_to_storyviewer_sync
                            if isinstance(json_data, list):
                                # Конвертируем в формат items
                                items = []
                                for story in json_data:
                                    if isinstance(story, dict):
                                        # Декодируем base64 URLs если они есть
                                        thumbnail_url = story.get("thumbnailUrl", "")
                                        video_url = story.get("videoUrl", "")

                                        # Декодируем base64 URL если нужно
                                        if thumbnail_url:
                                            try:
                                                decoded_thumbnail = base64.b64decode(
                                                    thumbnail_url
                                                ).decode("utf-8")
                                            except Exception:
                                                decoded_thumbnail = thumbnail_url
                                        else:
                                            decoded_thumbnail = ""

                                        if video_url:
                                            try:
                                                decoded_video = base64.b64decode(video_url).decode(
                                                    "utf-8"
                                                )
                                            except Exception:
                                                decoded_video = video_url
                                        else:
                                            decoded_video = ""

                                        item = {
                                            "id": story.get("id", f"story_{len(items)}"),
                                            "media_type": story.get("type", "image"),
                                            "source": decoded_video
                                            if story.get("type") == "video" and decoded_video
                                            else decoded_thumbnail,
                                            "thumbnail": decoded_thumbnail,
                                            "created_time": story.get("createdTime", ""),
                                            "type": story.get("type", "image"),
                                        }
                                        items.append(item)

                                return {"items": items}
                            else:
                                return {"items": []}

                        except Exception as e:
                            logger.error(
                                f"Ошибка парсинга JSON ответа для highlights {username}: {e}"
                            )
                            return {"items": []}

                    elif response.status == 429:
                        # Rate limiting с автоматической задержкой
                        retry_after = response.headers.get("Retry-After")
                        delay = int(retry_after) if retry_after and retry_after.isdigit() else 60
                        logger.warning(f"Rate limit (429) для highlights {username}, ждем {delay}s")
                        await asyncio.sleep(delay)
                        raise Exception(f"Rate limit: retry after {delay}s")
                    elif response.status == 500:
                        # Server Error - возвращаем пустой результат вместо исключения
                        logger.warning(
                            f"Server Error (500) для highlights {username}: {text[:200]}"
                        )
                        return {"items": []}
                    elif response.status == 503:
                        # Service Unavailable - возвращаем пустой результат вместо исключения
                        logger.warning(
                            f"Service Unavailable (503) для highlights {username}: {text[:200]}"
                        )
                        return {"items": []}
                    elif response.status == 404:
                        # Not Found - пользователь не найден или нет highlights
                        logger.info(f"Highlight stories не найдены (404) для {username}")
                        return {"items": []}
                    else:
                        # Другие ошибки
                        logger.error(
                            f"Неожиданный статус {response.status} для highlights {username}: {text[:200]}"
                        )
                        return {"items": []}

        except Exception as e:
            last_error = e
            error_str = str(e).lower()
            logger.error(f"Ошибка при получении highlights для {username}: {e}")

            # Проверяем тип ошибки
            is_proxy_error = any(
                keyword in error_str
                for keyword in [
                    "proxy",
                    "timeout",
                    "connection",
                    "network",
                    "blocked",
                    "cannot connect",
                    "cannot assign requested address",
                ]
            )

            is_server_error = any(
                keyword in error_str
                for keyword in ["server error (500)", "service unavailable (503)", "rate limit"]
            )

            # Обновляем circuit breaker при ошибке
            circuit_data["failures"] += 1
            circuit_data["last_failure"] = current_time

            # Открываем circuit breaker если слишком много ошибок
            failure_threshold = int(os.getenv("CIRCUIT_BREAKER_FAILURE_THRESHOLD", "5"))
            if circuit_data["failures"] >= failure_threshold:
                circuit_breaker_timeout = int(
                    os.getenv("CIRCUIT_BREAKER_TIMEOUT", "300")
                )  # 5 минут
                circuit_data["opened_until"] = current_time + circuit_breaker_timeout
                logger.warning(
                    f"Circuit breaker открыт для highlights {username} на {circuit_breaker_timeout}s"
                )

            detail_req_to_storynavigation_sync._circuit_breaker[circuit_key] = circuit_data

            # Если ошибка связана с прокси, помечаем его как неработающий
            if proxy_cfg_local and (is_proxy_error or is_server_error):
                logger.warning(f"Помечаем прокси {proxy_cfg_local['server']} как неработающий")
                mark_proxy_failed(proxy_cfg_local)

            # Продолжаем попытки с другими прокси, если они еще есть
            if attempt < max_proxy_attempts - 1:
                continue
            else:
                # Если все попытки исчерпаны, возвращаем пустой результат
                logger.warning(
                    f"Все попытки исчерпаны для highlights {username}, возвращаем пустой результат"
                )
                return {"items": []}

    # Если у нас есть ошибка и мы дошли до сюда, возвращаем пустой результат
    if last_error:
        logger.warning(f"Возвращаем пустой результат после всех попыток для highlights {username}")
        return {"items": []}
