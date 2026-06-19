import asyncio
import json
import os
import random
from typing import Any

import aiohttp
import colorama
from aiohttp import BasicAuth, ClientResponseError
from colorama import Fore, Style

colorama.init()
BAD = Fore.RED + "[-]" + Style.RESET_ALL
GOOD = Fore.GREEN + "[+]" + Style.RESET_ALL
ALERT = Fore.YELLOW + "[Δ]" + Style.RESET_ALL


async def get_headers() -> dict:
    """
    Формирует заголовки для запросов, используя заданный COOKIE_JSON и user-agent.

    Куки Instagram-сессии берутся из переменной окружения INSTAGRAM_COOKIES_JSON
    (JSON-массив объектов {name, value, ...}). Никаких секретов в коде.
    """
    COOKIE_JSON = os.getenv("INSTAGRAM_COOKIES_JSON", "[]")
    cookies = json.loads(COOKIE_JSON)
    cookie_str = "; ".join([f"{cookie['name']}={cookie['value']}" for cookie in cookies])
    USER_AGENT = (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 12_3_1 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 "
        "Instagram 105.0.0.11.118 (iPhone11,8; iOS 12_3_1; en_US; "
        "en-US; scale=2.00; 828x1792; 165586599)"
    )
    return {
        "User-Agent": USER_AGENT,
        "cookie": cookie_str,
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "Referer": "https://www.instagram.com/",
    }


# Для вывода ошибок (если не определён, можно задать)


# Загружаем прокси из файла proxy.txt
def load_proxies_for_insta_viewer():
    """Загружает прокси из файла и конвертирует их в формат для insta_viewer"""
    proxies = []
    try:
        with open("proxy.txt", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    from urllib.parse import urlparse

                    parsed = urlparse(line)
                    proxy_dict = {
                        "server": f"{parsed.scheme}://{parsed.hostname}:{parsed.port}",
                    }
                    if parsed.username and parsed.password:
                        proxy_dict["username"] = parsed.username
                        proxy_dict["password"] = parsed.password
                    proxies.append(proxy_dict)
    except Exception as e:
        print(f"Ошибка при загрузке proxy.txt: {e}")
        # При ошибке чтения файла работаем без прокси (никаких захардкоженных креденшелов)
        proxies = []
    return proxies


PROXIES = load_proxies_for_insta_viewer()

# Глобальный счетчик для поочередного использования прокси
_proxy_index = 0


def get_next_proxy():
    """Возвращает следующий прокси по порядку"""
    global _proxy_index
    if not PROXIES:
        return None

    proxy = PROXIES[_proxy_index]
    _proxy_index = (_proxy_index + 1) % len(PROXIES)
    return proxy


# Множество неработающих прокси
_failed_proxies = set()


def mark_proxy_failed_local(proxy_dict):
    """Помечает прокси как неработающий локально для insta_viewer"""
    global _failed_proxies
    proxy_key = f"{proxy_dict['server']}"
    if "username" in proxy_dict:
        proxy_key += f":{proxy_dict['username']}"
    _failed_proxies.add(proxy_key)
    print(f"⚠️ Прокси {proxy_dict['server']} помечен как неработающий")


def get_working_proxy():
    """Возвращает рабочий прокси, пропуская неработающие"""
    global _proxy_index, _failed_proxies
    if not PROXIES:
        return None

    attempts = 0
    start_index = _proxy_index

    while attempts < len(PROXIES):
        proxy = get_next_proxy()
        proxy_key = f"{proxy['server']}"
        if "username" in proxy:
            proxy_key += f":{proxy['username']}"

        if proxy_key not in _failed_proxies:
            return proxy

        attempts += 1
        # Если все прокси неработающие, очищаем список
        if _proxy_index == start_index and attempts > 0:
            print("🔄 Все прокси помечены как неработающие, очищаем список")
            _failed_proxies.clear()
            return proxy

    return PROXIES[0] if PROXIES else None


RATE_LIMIT = asyncio.Semaphore(5)

BAD = "[-]"


async def getID(username: str, session: aiohttp.ClientSession) -> dict[str, Any] | None:
    """
    Возвращает данные пользователя Instagram или None.
    Три попытки при 429 с экспоненциальным backoff + jitter и ротацией прокси.
    """
    url = "https://i.instagram.com/api/v1/users/web_profile_info/"
    params = {"username": username}

    # 1) Берём базовые заголовки из get_headers()
    headers = await get_headers()

    # 2) Если get_headers вернул 'cookie' — переименуем в 'Cookie'
    if "cookie" in headers:
        headers["Cookie"] = headers.pop("cookie")

    # 3) Добавляем обязательные для мобильного API
    headers.update(
        {"X-IG-App-ID": "936619743392459", "Accept": "*/*", "Accept-Encoding": "gzip, deflate, br"}
    )

    backoff = 1.0
    max_retries = 3

    for attempt in range(1, max_retries + 1):
        proxy = get_working_proxy()
        if not proxy:
            print(f"❌ Нет доступных прокси для {username}")
            return None
        proxy_auth = (
            BasicAuth(proxy["username"], proxy["password"])
            if proxy.get("username") and proxy.get("password")
            else None
        )

        async with RATE_LIMIT:
            try:
                async with session.get(
                    url,
                    headers=headers,
                    params=params,
                    timeout=10,
                    proxy=proxy["server"],
                    proxy_auth=proxy_auth,
                ) as resp:
                    if resp.status == 400:
                        print(
                            f"❌ 400 Bad Request для {username}. "
                            "Проверьте правильность всех заголовков и COOKIE."
                        )
                        return None

                    if resp.status == 429:
                        # читаем Retry-After, если он есть
                        ra = resp.headers.get("Retry-After")
                        if ra and ra.isdigit():
                            wait = int(ra)
                        else:
                            # экспоненциальный backoff + jitter
                            wait = backoff * 2 + random.uniform(0, 1)
                            backoff *= 2
                        print(
                            f"⚠️ 429 для {username}, попытка "
                            f"{attempt}/{max_retries}, ждём {wait:.1f}s"
                        )
                        await asyncio.sleep(wait)
                        continue

                    resp.raise_for_status()

                    data = await resp.json()
                    user = data.get("data", {}).get("user")
                    if not user:
                        print(f"❌ Нет данных пользователя {username}")
                        return None

                    return {
                        "id": user.get("id"),
                        "followersNumber": (user.get("edge_follow") or {}).get("count", 0),
                        "isPrivate": user.get("is_private", False),
                        "followed_by_viewer": user.get("followed_by_viewer", False),
                    }

            except ClientResponseError as e:
                print(f"❌ HTTP {e.status} при getID({username}): {e}")
                # Если это proxy-related ошибка, помечаем прокси как неработающий
                if e.status in [407, 502, 503, 504] or attempt < max_retries:
                    mark_proxy_failed_local(proxy)
                    continue
                return None
            except Exception as e:
                # Проверяем, связана ли ошибка с прокси
                is_proxy_error = any(
                    keyword in str(e).lower()
                    for keyword in ["proxy", "timeout", "connection", "network", "blocked"]
                )
                if is_proxy_error and attempt < max_retries:
                    print(f"⚠️ Ошибка с прокси {proxy['server']} для {username}: {e}")
                    mark_proxy_failed_local(proxy)
                    continue
                print(f"❌ Ошибка при getID({username}): {e}")
                return None

    # Превышение числа ретраев
    print(f"❌ Превышено число попыток ({max_retries}) для {username}")
    return None


async def fetch_new_stories(
    username: str, redis_client, session: aiohttp.ClientSession
) -> list[dict[str, Any]] | bool:
    """
    Возвращает список новых историй или False.
    При 429 — одна попытка повторить с учётом Retry-After/экспоненциального backoff.
    Идентификатор сторис берётся из item['pk'] (стабильный).
    """
    # 1) Получаем данные юзера
    user_data = await getID(username, session)
    if not user_data:
        return False

    # 2) Приватный аккаунт — выходим
    if user_data.get("isPrivate") and not user_data.get("followed_by_viewer"):
        print(f"🔒 Аккаунт {username} приватный.")
        return False

    # 3) Запрос сторис
    url = f"https://i.instagram.com/api/v1/feed/user/{user_data['id']}/reel_media/"
    await asyncio.sleep(random.uniform(1.5, 5))  # анти‑роботный sleep

    backoff_base = 1
    proxy = get_working_proxy()
    if not proxy:
        print(f"❌ Нет доступных прокси для {username}")
        return False
    proxy_auth = (
        BasicAuth(proxy["username"], proxy["password"])
        if proxy.get("username") and proxy.get("password")
        else None
    )

    async with RATE_LIMIT:
        try:
            async with session.get(
                url, timeout=10, proxy=proxy["server"], proxy_auth=proxy_auth
            ) as resp:
                if resp.status == 429:
                    ra = resp.headers.get("Retry-After")
                    wait = (
                        int(ra)
                        if (ra and ra.isdigit())
                        else (backoff_base * 2 + random.uniform(0, 1))
                    )
                    print(f"⚠️ 429 в fetch_new_stories({username}), ждём {wait:.1f}s")
                    await asyncio.sleep(wait)
                    return False

                resp.raise_for_status()
                data = await resp.json()

        except ClientResponseError as e:
            print(f"❌ HTTP {e.status} при fetch_new_stories({username}): {e}")
            # Помечаем прокси как неработающий если это proxy-related ошибка
            if e.status in [407, 502, 503, 504]:
                mark_proxy_failed_local(proxy)
            return False
        except Exception as e:
            # Проверяем, связана ли ошибка с прокси
            is_proxy_error = any(
                keyword in str(e).lower()
                for keyword in ["proxy", "timeout", "connection", "network", "blocked"]
            )
            if is_proxy_error:
                print(f"⚠️ Ошибка с прокси {proxy['server']} для {username}: {e}")
                mark_proxy_failed_local(proxy)
            else:
                print(f"❌ Ошибка при fetch_new_stories({username}): {e}")
            return False

    # 4) Вытащили список items
    items = data.get("items", [])
    if not items:
        print(f"ℹ️ Для {username} нет сторис.")
        return False

    # 5) Ключ для глобального множества уже «обработанных» сторис по username
    key = f"stories:{username}"

    # Проверяем: новый ли самый свежий
    latest_pk = str(items[0]["pk"])
    if await redis_client.sismember(key, latest_pk):
        return False

    results: list[dict[str, Any]] = []
    for item in items:
        story_id = str(item["pk"])
        # сразу сохраняем, чтобы в следующий раз не пришла та же самая
        await redis_client.sadd(key, story_id)

        media_type = item.get("media_type")
        media_url = None
        if media_type == 1:
            candidates = item.get("image_versions2", {}).get("candidates", [])
            if candidates:
                media_url = candidates[0]["url"]
        elif media_type == 2:
            candidates = item.get("video_versions", [])
            if candidates:
                media_url = candidates[0]["url"]

        if media_url:
            results.append({"id": story_id, "media_url": media_url, "media_type": media_type})

    return results or False
