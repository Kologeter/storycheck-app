import asyncio
import os
import random
import time
from typing import Any

import cloudscraper
from fastapi import HTTPException
from playwright.async_api import Browser, BrowserContext, Page, async_playwright

from logger_config import logger

# req = requests.post('https://storyviewer.com/api/data', json={'username': 'azaliya_salakhova'})
# print(req.json())

headers = {
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0",
}

# PROXY_CONFIG теперь динамически загружается из proxy.txt
PROXY_CONFIG = None


def get_proxy_config_for_playwright():
    """Получает первый прокси из proxy.txt для Playwright"""
    global PROXY_CONFIG
    if PROXY_CONFIG is None:
        try:
            from urllib.parse import urlparse

            with open("proxy.txt", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#"):
                        parsed = urlparse(line)
                        PROXY_CONFIG = {
                            "server": f"{parsed.scheme}://{parsed.hostname}:{parsed.port}",
                            "username": parsed.username,
                            "password": parsed.password,
                        }
                        break
        except Exception as e:
            logger.warning(f"Не удалось загрузить прокси для Playwright: {e}")
            PROXY_CONFIG = None
    return PROXY_CONFIG


# Получаем таймауты из переменных окружения
BROWSER_TIMEOUT = int(os.getenv("BROWSER_TIMEOUT", "20")) * 1000  # Convert to milliseconds
PAGE_TIMEOUT = int(os.getenv("PLAYWRIGHT_TIMEOUT", "15")) * 1000  # Convert to milliseconds
DOWNLOAD_TIMEOUT = int(os.getenv("DOWNLOAD_TIMEOUT", "30"))


def is_temporary_connection_error(error_str: str) -> bool:
    """Определяет, является ли ошибка временной проблемой соединения"""
    temporary_errors = [
        "connection aborted",
        "remote end closed connection without response",
        "connection reset by peer",
        "connection timeout",
        "read timed out",
        "ssl handshake timeout",
        "broken pipe",
        "connection refused temporarily",
        "remotedisconnected",
    ]
    error_lower = error_str.lower()
    return any(temp_error in error_lower for temp_error in temporary_errors)


class AdaptiveRateLimiter:
    """
    Адаптивный ограничитель скорости для предотвращения ошибок 429.
    Автоматически увеличивает задержки при получении ошибок 429
    и постепенно уменьшает их при успешных запросах.
    """

    def __init__(self, initial_delay: float = 1.0, min_delay: float = 0.5, max_delay: float = 60.0):
        self.current_delay = initial_delay
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.last_429_time = 0.0
        self.success_count = 0
        self.consecutive_successes_needed = int(os.getenv("ADAPTIVE_SUCCESS_THRESHOLD", "5"))
        self._lock = asyncio.Lock()

    async def wait_before_request(self):
        """Ждет перед выполнением запроса"""
        async with self._lock:
            if self.current_delay > 0:
                logger.debug(f"Адаптивная задержка: {self.current_delay:.2f} секунд")
                await asyncio.sleep(self.current_delay)

    async def report_429_error(self, retry_after_seconds: int = None):
        """Сообщает об ошибке 429 и увеличивает задержку"""
        async with self._lock:
            self.last_429_time = time.time()
            self.success_count = 0

            if retry_after_seconds:
                # Используем Retry-After из заголовков, но не меньше текущей задержки
                new_delay = max(retry_after_seconds, self.current_delay * 1.5)
            else:
                # Экспоненциальное увеличение задержки
                new_delay = min(self.current_delay * 2, self.max_delay)

            old_delay = self.current_delay
            self.current_delay = new_delay

            logger.warning(
                f"Ошибка 429: увеличиваем задержку с {old_delay:.2f}s до {self.current_delay:.2f}s"
            )

    async def report_success(self):
        """Сообщает об успешном запросе и потенциально уменьшает задержку"""
        async with self._lock:
            self.success_count += 1

            # Уменьшаем задержку только после нескольких успешных запросов подряд
            if self.success_count >= self.consecutive_successes_needed:
                old_delay = self.current_delay
                self.current_delay = max(self.current_delay * 0.8, self.min_delay)
                self.success_count = 0

                if old_delay != self.current_delay:
                    logger.info(
                        f"Серия успешных запросов: уменьшаем задержку с {old_delay:.2f}s до {self.current_delay:.2f}s"
                    )

    def get_current_delay(self) -> float:
        """Возвращает текущую задержку"""
        return self.current_delay

    async def reset_to_initial(self):
        """Сбрасывает задержку к начальному значению"""
        async with self._lock:
            old_delay = self.current_delay
            self.current_delay = max(1.0, self.min_delay)  # Минимум 1 секунда для storyviewer.com
            self.success_count = 0
            logger.info(
                f"Сброс адаптивной задержки с {old_delay:.2f}s до {self.current_delay:.2f}s"
            )


# Глобальный экземпляр адаптивного ограничителя скорости
adaptive_rate_limiter = AdaptiveRateLimiter(
    initial_delay=float(os.getenv("API_REQUEST_DELAY", "1.5")),
    min_delay=float(os.getenv("ADAPTIVE_MIN_DELAY", "0.8")),
    max_delay=float(os.getenv("ADAPTIVE_MAX_DELAY", "120.0")),
)


class ProxyManager:
    """Менеджер для поочередного использования прокси с обработкой неработающих"""

    def __init__(self, proxy_file="proxy.txt"):
        self.proxy_file = proxy_file
        self.proxies = []
        self.current_index = 0
        # Прокси с данными о сбоях: proxy_str -> {
        #   'until': epoch_seconds,  # когда снова пробовать
        #   'fails': int,            # счётчик подряд
        #   'last_log': epoch_seconds
        # }
        self.failed_proxies = {}
        self.cooldown_initial = int(os.getenv("PROXY_COOLDOWN_INITIAL", "30"))
        self.cooldown_max = int(os.getenv("PROXY_COOLDOWN_MAX", "1800"))
        self.cooldown_multiplier = float(os.getenv("PROXY_COOLDOWN_MULTIPLIER", "2.0"))
        self.failed_log_interval = int(os.getenv("FAILED_PROXY_LOG_INTERVAL", "60"))
        self.load_proxies()

    def load_proxies(self):
        """Загружает прокси из файла"""
        try:
            with open(self.proxy_file, encoding="utf-8") as f:
                self.proxies = []
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#"):
                        self.proxies.append(line)
            logger.info(f"Загружено {len(self.proxies)} прокси из {self.proxy_file}")
        except Exception as e:
            logger.error(f"Ошибка при загрузке {self.proxy_file}: {e}")
            self.proxies = []

    def get_next_proxy(self):
        """Возвращает следующий прокси по порядку"""
        if not self.proxies:
            return None

        proxy_str = self.proxies[self.current_index]
        self.current_index = (self.current_index + 1) % len(self.proxies)
        return proxy_str

    def get_working_proxy_config(self, max_attempts=None):
        """
        Возвращает конфиг рабочего прокси, пропуская временно неработающие.
        Если max_attempts не указан, пробует все прокси.
        """
        if not self.proxies:
            return None

        if max_attempts is None:
            max_attempts = len(self.proxies)

        attempts = 0
        start_index = self.current_index

        while attempts < max_attempts:
            proxy_str = self.get_next_proxy()
            if self._is_available(proxy_str):
                return self.parse_proxy(proxy_str)

            attempts += 1
            # Если вернулись к началу и все прокси на кулдауне — выходим без прокси
            if self.current_index == start_index and attempts > 0:
                break

        # Если не нашли доступных, возвращаем None
        return None

    def mark_proxy_failed(self, proxy_str):
        """Помечает прокси как временно неработающий с экспоненциальным кулдауном"""
        now = time.time()
        data = self.failed_proxies.get(proxy_str, {"until": 0, "fails": 0, "last_log": 0})
        fails = data["fails"] + 1
        # Экспоненциальный рост кулдауна
        cooldown = min(
            int(self.cooldown_initial * (self.cooldown_multiplier ** (fails - 1))),
            self.cooldown_max,
        )
        until = now + cooldown
        self.failed_proxies[proxy_str] = {
            "until": until,
            "fails": fails,
            "last_log": data.get("last_log", 0),
        }
        # Логируем не чаще чем раз в failed_log_interval на прокси
        if now - self.failed_proxies[proxy_str]["last_log"] >= self.failed_log_interval:
            logger.warning(
                f"Прокси {proxy_str} помечен как неработающий на {cooldown}s (fail #{fails})"
            )
            self.failed_proxies[proxy_str]["last_log"] = now

    def reset_failed_proxies(self):
        """Сбрасывает список неработающих прокси"""
        if self.failed_proxies:
            logger.info(f"Сброшен список из {len(self.failed_proxies)} неработающих прокси")
            self.failed_proxies.clear()

    def get_proxy_count(self):
        """Возвращает количество доступных прокси"""
        return len(self.proxies)

    def get_working_proxy_count(self):
        """Возвращает количество рабочих прокси"""
        available = 0
        now = time.time()
        for p in self.proxies:
            d = self.failed_proxies.get(p)
            if not d or d.get("until", 0) <= now:
                available += 1
        return available

    def parse_proxy(self, proxy_str):
        """Парсит строку прокси в словарь"""
        from urllib.parse import urlparse

        parsed = urlparse(proxy_str)
        proxy = {
            "server": f"{parsed.scheme}://{parsed.hostname}:{parsed.port}",
            "original_string": proxy_str,  # Добавляем оригинальную строку для идентификации
        }
        if parsed.username and parsed.password:
            proxy["username"] = parsed.username
            proxy["password"] = parsed.password
        return proxy

    def _is_available(self, proxy_str: str) -> bool:
        data = self.failed_proxies.get(proxy_str)
        if not data:
            return True
        return time.time() >= data.get("until", 0)


# Создаем глобальный экземпляр менеджера прокси
proxy_manager = ProxyManager()


async def cleanup_temp_files():
    """No-op в hot path запроса.

    Ранее тут делался shutil.rmtree(<tmp>/playwright) — общий для процесса каталог,
    которым пользуются ВСЕ одновременно работающие браузеры. При параллельной
    обработке одна корутина удаляла файлы, используемые браузером другой, что давало
    случайные 'Target closed' (ошибочно классифицируемые как proxy-ошибка).
    Ресурсы каждого запроса закрываются через cleanup_browser_resources(); сам
    Playwright чистит свои профили при browser.close(). Общий каталог из обработчика
    запроса трогать нельзя.
    """
    return


async def cleanup_browser_resources(context, browser, playwright_instance):
    """Безопасная очистка ресурсов браузера"""
    errors = []

    # Закрываем контекст
    if context is not None:
        try:
            await context.close()
            logger.debug("Контекст браузера закрыт")
        except Exception as e:
            # Игнорируем ошибки если контекст уже закрыт
            if "closed" not in str(e).lower():
                errors.append(f"context: {e}")

    # Закрываем браузер
    if browser is not None:
        try:
            if browser.is_connected():
                await browser.close()
                logger.debug("Браузер закрыт")
        except Exception as e:
            errors.append(f"browser: {e}")

    # Закрываем Playwright instance
    if playwright_instance is not None:
        try:
            await playwright_instance.stop()
            logger.debug("Playwright instance закрыт")
        except Exception as e:
            errors.append(f"playwright: {e}")

    # Логируем ошибки, если были
    if errors:
        logger.warning(f"Ошибки при закрытии ресурсов браузера: {'; '.join(errors)}")
    else:
        logger.debug("Все ресурсы браузера успешно закрыты")


async def create_browser_context(playwright) -> tuple[Browser, BrowserContext, Page]:
    """Создание и настройка браузера с контекстом и страницей"""
    try:
        proxy_config = get_proxy_config_for_playwright()
        browser = await playwright.chromium.launch(
            headless=True, proxy=proxy_config, args=["--disable-dev-shm-usage", "--no-sandbox"]
        )
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720}, user_agent=headers["User-Agent"]
        )
        page = await context.new_page()
        await page.set_default_timeout(PAGE_TIMEOUT)
        return browser, context, page
    except Exception as e:
        logger.error(f"Ошибка при создании браузера: {e}")
        raise


def load_proxies(proxy_file="proxy.txt"):
    """Загружает прокси из файла (оставлено для совместимости)"""
    return proxy_manager.proxies


def parse_proxy(proxy_str):
    """Парсит строку прокси (оставлено для совместимости)"""
    return proxy_manager.parse_proxy(proxy_str)


def get_next_proxy_config():
    """Получает следующий прокси конфиг по порядку"""
    proxy_str = proxy_manager.get_next_proxy()
    if proxy_str:
        return proxy_manager.parse_proxy(proxy_str)
    return None


def get_working_proxy_config(max_attempts=None):
    """Получает рабочий прокси конфиг, пропуская неработающие"""
    return proxy_manager.get_working_proxy_config(max_attempts)


def mark_proxy_failed(proxy_config):
    """Помечает прокси как неработающий"""
    if proxy_config and "original_string" in proxy_config:
        proxy_manager.mark_proxy_failed(proxy_config["original_string"])


def reset_failed_proxies():
    """Сбрасывает список неработающих прокси"""
    proxy_manager.reset_failed_proxies()


def get_proxy_count():
    """Возвращает количество доступных прокси"""
    return proxy_manager.get_proxy_count()


def get_working_proxy_count():
    """Возвращает количество рабочих прокси"""
    return proxy_manager.get_working_proxy_count()


async def req_to_storyviewer(username: str) -> dict[str, Any]:
    """
    Получение историй пользователя через Playwright с retry при смене прокси
    """
    logger.info(f"Начало получения историй для пользователя {username}")

    # --- Проверка переменной USE_PROXY ---
    use_proxy = os.getenv("USE_PROXY", "true").lower() == "true"
    # max(1, ...): даже при пустом proxy.txt делаем минимум одну попытку
    max_proxy_attempts = max(1, get_proxy_count()) if use_proxy else 1

    for attempt in range(max_proxy_attempts):
        proxy_cfg = None
        if use_proxy:
            if attempt == 0:
                proxy_cfg = get_working_proxy_config(1)  # Пробуем один рабочий прокси
            else:
                proxy_cfg = get_working_proxy_config(1)  # Пробуем следующий рабочий прокси

            if proxy_cfg:
                logger.info(f"Попытка {attempt + 1}: используется прокси {proxy_cfg['server']}")
            else:
                logger.warning("Нет доступных прокси, запуск без прокси!")
        else:
            logger.info("USE_PROXY=false — запуск без прокси!")

        browser = None
        context = None
        playwright_instance = None

        try:
            playwright_instance = await async_playwright().start()

            browser = await playwright_instance.chromium.launch(
                headless=True,
                proxy=proxy_cfg if proxy_cfg else None,
                args=["--disable-dev-shm-usage", "--no-sandbox", "--disable-gpu"],
            )
            context = await browser.new_context(
                viewport={"width": 1280, "height": 720},
                user_agent=headers.get(
                    "User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                ),
            )
            page = await context.new_page()

            # Устанавливаем таймауты
            page.set_default_timeout(PAGE_TIMEOUT)
            page.set_default_navigation_timeout(BROWSER_TIMEOUT)

            await page.goto("https://storyviewer.com", timeout=BROWSER_TIMEOUT)
            logger.debug(f"Успешно загружена страница для {username}")

            # Добавляем небольшую задержку для стабильности
            await asyncio.sleep(1)

            response = await page.request.post(
                "https://storyviewer.com/api/data",
                data={"username": username},
                timeout=BROWSER_TIMEOUT,
            )

            response_text = await response.text()
            logger.debug(f"Получен ответ для {username}: {response_text[:100]}...")

            # Проверяем что ответ не HTML (Cloudflare блокировка)
            if response_text.strip().startswith(
                "<!DOCTYPE html>"
            ) or response_text.strip().startswith("<html"):
                logger.warning(
                    f"Получен HTML ответ вместо JSON для {username} (возможна блокировка)"
                )
                raise HTTPException(status_code=503, detail="Service temporarily blocked")

            # Проверяем что ответ содержит валидный JSON
            try:
                content = await response.json()
            except Exception as e:
                logger.error(f"Ошибка парсинга JSON для {username}: {e}")
                raise HTTPException(status_code=502, detail=f"Invalid response format: {str(e)}")

            # Проверяем на ошибки API
            if isinstance(content, dict) and "message" in content:
                error_message = content.get("message", "") or ""  # Ensure it's always a string
                if "Key name cannot be empty" in error_message or "empty" in error_message.lower():
                    logger.warning(f"API вернул ошибку для {username}: {error_message}")
                    raise HTTPException(status_code=400, detail=f"API error: {error_message}")

            logger.info(f"Успешно получены истории для {username}")
            # Успешное выполнение - закрываем ресурсы и возвращаем результат
            await cleanup_browser_resources(context, browser, playwright_instance)
            return content

        except Exception as e:
            # Помечаем прокси как неработающий если это proxy-related ошибка
            is_proxy_error = any(
                keyword in str(e).lower()
                for keyword in [
                    "proxy",
                    "timeout",
                    "connection",
                    "network",
                    "blocked",
                    "target",
                    "closed",
                ]
            )

            if proxy_cfg and is_proxy_error:
                logger.warning(f"Ошибка с прокси {proxy_cfg['server']} для {username}: {e}")
                mark_proxy_failed(proxy_cfg)

                # Если это не последняя попытка, пробуем следующий прокси
                if attempt < max_proxy_attempts - 1:
                    logger.info(f"Пробуем следующий прокси для {username}")
                    # Закрываем ресурсы перед повторной попыткой
                    await cleanup_browser_resources(context, browser, playwright_instance)
                    continue

            logger.error(f"Ошибка при получении историй для {username}: {e}")
            # Закрываем ресурсы при ошибке
            await cleanup_browser_resources(context, browser, playwright_instance)

            if attempt == max_proxy_attempts - 1:  # Последняя попытка
                raise HTTPException(
                    status_code=500, detail=f"Ошибка при получении историй: {str(e)}"
                )

    # Если дошли до сюда и не вернули результат
    await cleanup_temp_files()
    raise HTTPException(
        status_code=500, detail=f"Не удалось получить истории для {username} после всех попыток"
    )


# async def req_to_storyviewer(username: str):
#     print(f'username in req_to_storyviewer {username}')
#     async with aiohttp.ClientSession() as session:
#         async with session.post('https://storyviewer.com/api/data', headers=headers, json={'username': username}) as resp:
#             print(f'resp {await resp.text()}')
#             if resp.status != 200:
#                 raise HTTPException(status_code=resp.status, detail="Не удалось получить фото")
#             content = await resp.json()
#     return content

# def detail_req_to_storyviewer_sync(user_id: int, highlight_id: str, username: str):
#     scraper = cloudscraper.create_scraper()
#     response = scraper.post('https://storyviewer.com/api/detail', headers=headers,
#                              json={'user_id': user_id, 'highlight_id': highlight_id, 'username': username})
#     print(f'response {response.text}')
#     if response.status_code != 200:
#         raise Exception("Не удалось получить фото")
#     return response.json()
#
# async def detail_req_to_storyviewer(user_id: int, highlight_id: str, username: str):
#     loop = asyncio.get_running_loop()
#     return await loop.run_in_executor(None, detail_req_to_storyviewer_sync, user_id, highlight_id, username)


# async def detail_req_to_storyviewer_sync(user_id: int, highlight_id: str, username: str):
#     async with aiohttp.ClientSession() as session:
#         async with session.post('https://storyviewer.com/api/detail', headers=headers, json={'user_id': user_id, 'highlight_id': highlight_id,
#                                                                             'username': username}) as resp:
#             if resp.status != 200:
#                 raise HTTPException(status_code=resp.status, detail="Не удалось получить фото")
#             content = await resp.json()
#     return content


async def detail_req_to_storyviewer_sync(
    user_id: int, highlight_id: str, username: str, proxy_cfg: dict = None
) -> dict[str, Any]:
    """
    Получение детальной информации о истории через cloudscraper
    """
    logger.info(f"Начало получения деталей истории для {username} (highlight_id: {highlight_id})")
    # Если proxy_cfg не передан, пробуем выбрать рабочий прокси
    if proxy_cfg is None:
        proxy_cfg = get_working_proxy_config(1)
        if proxy_cfg:
            logger.info(f"Используется прокси (поочередно): {proxy_cfg['server']}")
        else:
            logger.info("proxy.txt пуст или не найден, запуск без прокси!")

    max_retries = 3

    for attempt in range(1, max_retries + 1):
        scraper = cloudscraper.create_scraper()
        proxies = None
        auth = None
        if proxy_cfg:
            proxy_url = proxy_cfg["server"]
            if proxy_cfg.get("username") and proxy_cfg.get("password"):
                # Формируем строку с авторизацией
                from urllib.parse import urlparse

                parsed = urlparse(proxy_url)
                proxy_url = f"{parsed.scheme}://{proxy_cfg['username']}:{proxy_cfg['password']}@{parsed.hostname}:{parsed.port}"
            proxies = {"http": proxy_url, "https": proxy_url}
        post_data = {"user_id": user_id, "highlight_id": highlight_id, "username": username}
        try:
            # Адаптивная задержка перед запросом
            await adaptive_rate_limiter.wait_before_request()

            logger.debug(
                f"[{username}] Отправка POST запроса через cloudscraper (попытка {attempt})"
            )
            response = await asyncio.to_thread(
                scraper.post,
                "https://storyviewer.com/api/detail",
                json=post_data,
                headers={"Content-Type": "application/json"},
                timeout=BROWSER_TIMEOUT,
                proxies=proxies,
            )

            # Специальная обработка для ошибки 429 (Too Many Requests)
            if response.status_code == 429:
                logger.error(
                    f"[{username}] Неверный статус ответа: {response.status_code}, текст: {response.text[:200]}"
                )

                # Сообщаем адаптивному ограничителю об ошибке 429
                retry_after = response.headers.get("Retry-After")
                retry_after_int = (
                    int(retry_after) if retry_after and retry_after.isdigit() else None
                )
                await adaptive_rate_limiter.report_429_error(retry_after_int)

                # Дополнительная задержка для этого конкретного запроса
                if retry_after_int:
                    additional_delay = retry_after_int
                else:
                    # Экспоненциальная задержка: 15, 30, 60 секунд (уменьшено из-за адаптивной системы)
                    additional_delay = 15 * (2 ** (attempt - 1))
                    # Добавляем немного случайности чтобы избежать thundering herd
                    additional_delay += random.uniform(0, 5)

                logger.warning(
                    f"[{username}] Получена ошибка 429 (Rate Limit). Дополнительная задержка {additional_delay:.1f} секунд..."
                )
                await asyncio.sleep(additional_delay)

                # Продолжаем с тем же прокси
                continue

            # Проверяем HTTP‑статус для других ошибок
            if response.status_code != 200:
                logger.error(
                    f"[{username}] Неверный статус ответа: {response.status_code}, текст: {response.text[:200]}"
                )
                if attempt < max_retries:
                    await asyncio.sleep(random.uniform(5, 10))
                    continue
                raise HTTPException(
                    status_code=500, detail=f"Unexpected status code: {response.status_code}"
                )

            # Проверяем, что ответ — JSON
            content_type = response.headers.get("content-type", "")
            if not content_type.startswith("application/json"):
                logger.error(
                    f"[{username}] Некорректный Content-Type: {content_type}, текст: {response.text[:200]}"
                )
                raise HTTPException(
                    status_code=500, detail="Invalid response format from storyviewer"
                )

            # Парсим JSON
            try:
                content = response.json()
                logger.debug(f"[{username}] Ответ успешно преобразован в JSON")
            except ValueError as e:
                logger.error(
                    f"[{username}] Ошибка парсинга JSON: {e}, текст: {response.text[:200]}"
                )
                raise HTTPException(status_code=500, detail=f"JSON parsing error: {e}")

            # Валидация структуры
            if not isinstance(content, dict) or "items" not in content:
                logger.error(f"[{username}] Отсутствует поле 'items' в ответе: {content}")
                raise HTTPException(
                    status_code=500, detail="Некорректный формат ответа от storyviewer"
                )
            if not isinstance(content["items"], list):
                logger.error(f"[{username}] Поле 'items' не является списком: {content['items']}")
                raise HTTPException(
                    status_code=500, detail="Некорректный формат поля items в ответе"
                )

            # Проверяем каждый элемент
            for item in content["items"]:
                if not isinstance(item, dict):
                    logger.error(f"[{username}] Элемент в items не является словарем: {item}")
                    continue
                required_fields = ["id", "media_type", "source"]
                missing = [f for f in required_fields if f not in item]
                if missing:
                    logger.error(f"[{username}] В элементе отсутствуют поля {missing}: {item}")
                    continue
                if item["media_type"] not in ("image", "video"):
                    logger.error(
                        f"[{username}] Неизвестный media_type {item['media_type']} в {item}"
                    )
                    continue
                src = item["source"]
                if not (isinstance(src, str) and src.startswith(("http://", "https://"))):
                    logger.error(f"[{username}] Некорректный URL источника: {src}")
                    continue

            logger.info(f"[{username}] Успешно получены детали истории")
            await adaptive_rate_limiter.report_success()
            # очистка временных файлов, если требуется
            await cleanup_temp_files()
            return content

        except Exception as e:
            error_str = str(e)
            is_temp_connection_error = is_temporary_connection_error(error_str)

            if is_temp_connection_error and proxy_cfg:
                # Для временных ошибок соединения логируем по-особому
                logger.warning(
                    f"[{username}] Временная ошибка соединения с прокси {proxy_cfg['server']}: {e}"
                )
            else:
                logger.error(
                    f"[{username}] Ошибка при отправке POST запроса (попытка {attempt}): {e}"
                )

            if attempt < max_retries:
                # Для временных ошибок используем меньшую задержку
                if is_temp_connection_error:
                    delay = float(os.getenv("TEMP_CONNECTION_RETRY_DELAY", "5.0"))
                    logger.info(
                        f"[{username}] Повтор через {delay:.1f}s (временная ошибка соединения)"
                    )
                else:
                    delay = random.uniform(5, 10)
                    logger.info(f"[{username}] Повтор через {delay:.1f}s")

                await asyncio.sleep(delay)
                continue
            raise HTTPException(status_code=500, detail=f"Failed to send POST request: {e}")

    # Если все попытки неудачны
    await cleanup_temp_files()
    raise HTTPException(
        status_code=500, detail=f"Failed to send POST request after {max_retries} attempts"
    )


async def req_to_storyviewer_cloudscraper(username: str, proxy_cfg: dict = None) -> dict[str, Any]:
    """
    Получение историй пользователя через cloudscraper с retry и переключением прокси при ошибках
    """
    max_attempts = 3
    max_proxy_attempts = get_proxy_count() if proxy_cfg is None else 1

    for attempt in range(1, max_attempts + 1):
        logger.info(
            f"Начало получения историй для пользователя {username} через cloudscraper (попытка {attempt})"
        )

        # Пробуем разные прокси при ошибках
        for proxy_attempt in range(max_proxy_attempts):
            current_proxy_cfg = proxy_cfg

            # Если proxy_cfg не передан, выбираем рабочий прокси
            if current_proxy_cfg is None:
                current_proxy_cfg = get_working_proxy_config(1)
                if current_proxy_cfg:
                    logger.info(
                        f"Используется прокси (попытка {proxy_attempt + 1}): {current_proxy_cfg['server']}"
                    )
                else:
                    logger.info("proxy.txt пуст или не найден, запуск без прокси!")
            scraper = cloudscraper.create_scraper()
            proxies = None
            if current_proxy_cfg:
                proxy_url = current_proxy_cfg["server"]
                if current_proxy_cfg.get("username") and current_proxy_cfg.get("password"):
                    from urllib.parse import urlparse

                    parsed = urlparse(proxy_url)
                    proxy_url = f"{parsed.scheme}://{current_proxy_cfg['username']}:{current_proxy_cfg['password']}@{parsed.hostname}:{parsed.port}"
                proxies = {"http": proxy_url, "https": proxy_url}

            post_data = {"username": username}
            logger.debug(f"[{username}] Подготовка данных для запроса: {post_data}")

            try:
                # Адаптивная задержка перед запросом
                await adaptive_rate_limiter.wait_before_request()

                response = await asyncio.to_thread(
                    scraper.post,
                    "https://storyviewer.com/api/data",
                    json=post_data,
                    headers={"Content-Type": "application/json"},
                    timeout=BROWSER_TIMEOUT,
                    proxies=proxies,
                )

                # Специальная обработка для ошибки 429 (Too Many Requests)
                if response.status_code == 429:
                    logger.error(
                        f"[{username}] Неверный статус ответа: {response.status_code}, текст: {response.text[:200]}"
                    )

                    # Сообщаем адаптивному ограничителю об ошибке 429
                    retry_after = response.headers.get("Retry-After")
                    retry_after_int = (
                        int(retry_after) if retry_after and retry_after.isdigit() else None
                    )
                    await adaptive_rate_limiter.report_429_error(retry_after_int)

                    # Дополнительная задержка для этого конкретного запроса
                    if retry_after_int:
                        additional_delay = retry_after_int
                    else:
                        # Экспоненциальная задержка: 15, 30, 60 секунд (уменьшено из-за адаптивной системы)
                        additional_delay = 15 * (2 ** (attempt - 1))
                        # Добавляем немного случайности чтобы избежать thundering herd
                        additional_delay += random.uniform(0, 5)

                    logger.warning(
                        f"[{username}] Получена ошибка 429 (Rate Limit). Дополнительная задержка {additional_delay:.1f} секунд..."
                    )
                    await asyncio.sleep(additional_delay)

                    # Для 429 НЕ меняем прокси - проблема в rate limiting, а не в прокси
                    # Повторяем попытку с тем же прокси
                    continue

                # Специальная обработка для ошибки 403 (Forbidden)
                if response.status_code == 403:
                    logger.warning(
                        f"[{username}] Получена ошибка 403 (Forbidden), текст: {response.text[:200]}"
                    )

                    # Проверяем, является ли это Cloudflare challenge
                    response_text = response.text
                    if "Cloudflare" in response_text or "Just a moment" in response_text:
                        logger.warning(
                            f"[{username}] Обнаружен Cloudflare challenge - переключаемся на следующий прокси"
                        )
                        # Помечаем текущий прокси как неработающий для 403 ошибок
                        if current_proxy_cfg:
                            mark_proxy_failed(current_proxy_cfg)

                        # Если есть ещё прокси, пробуем следующий
                        if proxy_attempt < max_proxy_attempts - 1:
                            logger.info(
                                f"[{username}] Пробуем следующий прокси из-за 403 ошибки..."
                            )
                            continue
                        else:
                            # Если прокси кончились, переходим к следующему методу fallback
                            logger.warning(
                                f"[{username}] Все прокси получили 403, пробуем следующий способ..."
                            )
                            break
                    else:
                        # Обычная 403 ошибка, не связанная с Cloudflare
                        logger.error(
                            f"[{username}] HTTP 403 ошибка (не Cloudflare): {response.text[:200]}"
                        )
                        raise Exception(f"HTTP {response.status_code}")

                # Проверяем другие HTTP статусы
                if response.status_code != 200:
                    logger.error(
                        f"[{username}] Неверный статус ответа: {response.status_code}, текст: {response.text[:200]}"
                    )
                    raise Exception(f"HTTP {response.status_code}")

                # Проверяем на блокировку
                response_text = response.text
                if response_text.strip().startswith(
                    "<!DOCTYPE html>"
                ) or response_text.strip().startswith("<html"):
                    logger.warning(
                        f"[{username}] Получен HTML ответ вместо JSON - возможна блокировка"
                    )
                    raise Exception("Service temporarily blocked by Cloudflare")

                # Проверяем JSON
                try:
                    content = response.json()
                    logger.debug(f"[{username}] Ответ успешно преобразован в JSON")
                except ValueError as e:
                    logger.error(f"[{username}] Ошибка парсинга JSON: {e}")
                    raise Exception(f"JSON parsing error: {e}")

                # Проверяем на ошибки API
                if isinstance(content, dict) and "message" in content:
                    error_message = content.get("message", "") or ""
                    if (
                        "Key name cannot be empty" in error_message
                        or "empty" in error_message.lower()
                    ):
                        logger.warning(f"[{username}] API вернул ошибку: {error_message}")
                        raise Exception(f"API error: {error_message}")

                # Валидируем структуру
                if not isinstance(content, dict) or "stories" not in content:
                    logger.error(f"[{username}] Отсутствует поле 'stories' в ответе: {content}")
                    raise Exception("Некорректный формат ответа от storyviewer")

                if content["stories"] is None:
                    logger.debug(f"У «{username}» нет сторис (stories=None)")
                    content["stories"] = []
                    await cleanup_temp_files()
                    return content

                logger.info(f"[{username}] Успешно получены истории через cloudscraper")
                await adaptive_rate_limiter.report_success()
                await cleanup_temp_files()
                return content

            except Exception as e:
                error_str = str(e)

                # Проверяем, является ли это временной ошибкой соединения
                is_temp_connection_error = is_temporary_connection_error(error_str)

                # Исправляем определение is_proxy_error - исключаем 429 из proxy ошибок
                error_str_lower = error_str.lower()
                is_proxy_error = (
                    any(
                        keyword in error_str_lower
                        for keyword in ["proxy", "timeout", "connection", "network", "blocked"]
                    )
                    and "http 429" not in error_str_lower
                )  # Исключаем HTTP 429 из proxy ошибок

                if current_proxy_cfg and is_proxy_error:
                    if is_temp_connection_error:
                        # Для временных ошибок соединения делаем дополнительные попытки с тем же прокси
                        max_temp_retries = int(os.getenv("MAX_TEMP_CONNECTION_RETRIES", "3"))
                        temp_retry_delay = float(os.getenv("TEMP_CONNECTION_RETRY_DELAY", "5.0"))

                        logger.warning(
                            f"[{username}] Временная ошибка соединения с прокси {current_proxy_cfg['server']}: {e}"
                        )

                        # Проверяем, не превысили ли мы количество попыток для этого прокси
                        temp_retry_key = (
                            f"temp_retries_{current_proxy_cfg['server']}_{proxy_attempt}"
                        )

                        # Используем простой счетчик для временных попыток (можно улучшить позже)
                        if not hasattr(req_to_storyviewer_cloudscraper, "temp_retry_counts"):
                            req_to_storyviewer_cloudscraper.temp_retry_counts = {}

                        current_temp_retries = (
                            req_to_storyviewer_cloudscraper.temp_retry_counts.get(temp_retry_key, 0)
                        )

                        if current_temp_retries < max_temp_retries:
                            req_to_storyviewer_cloudscraper.temp_retry_counts[temp_retry_key] = (
                                current_temp_retries + 1
                            )

                            logger.info(
                                f"[{username}] Повтор с тем же прокси через {temp_retry_delay:.1f}s (попытка {current_temp_retries + 1}/{max_temp_retries})"
                            )
                            await asyncio.sleep(temp_retry_delay)
                            continue  # Повторяем с тем же прокси
                        else:
                            # Превысили лимит временных попыток, помечаем прокси как неработающий
                            logger.warning(
                                f"[{username}] Превышен лимит попыток для прокси {current_proxy_cfg['server']}, помечаем как неработающий"
                            )
                            mark_proxy_failed(current_proxy_cfg)
                            # Очищаем счетчик для этого прокси
                            if temp_retry_key in req_to_storyviewer_cloudscraper.temp_retry_counts:
                                del req_to_storyviewer_cloudscraper.temp_retry_counts[
                                    temp_retry_key
                                ]
                    else:
                        # Не временная ошибка - сразу помечаем прокси как неработающий
                        logger.warning(
                            f"[{username}] Ошибка с прокси {current_proxy_cfg['server']}: {e}"
                        )
                        mark_proxy_failed(current_proxy_cfg)

                    # Если это не последняя попытка прокси, пробуем следующий
                    if proxy_attempt < max_proxy_attempts - 1:
                        logger.info(f"[{username}] Пробуем следующий прокси...")
                        continue

                logger.error(f"[{username}] Ошибка при отправке POST запроса: {e}")

                # Если это не последняя попытка, делаем паузу и повторяем
                if attempt < max_attempts:
                    delay = random.uniform(10, 20)
                    logger.info(f"[{username}] Повтор через {delay:.1f} секунд...")
                    await asyncio.sleep(delay)
                    break  # Выходим из цикла прокси и переходим к следующей попытке
                else:
                    # Это была последняя попытка
                    await cleanup_temp_files()
                    raise HTTPException(status_code=500, detail=f"Failed to send POST request: {e}")

        # Если мы вышли из цикла прокси через break, продолжаем со следующей попытки
        continue

    # Если дошли сюда — все попытки неудачны
    await cleanup_temp_files()
    raise HTTPException(
        status_code=500,
        detail="Не удалось получить корректный ответ от storyviewer после всех попыток",
    )
