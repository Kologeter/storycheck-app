"""On-disk media (story) cache utilities (moved from db_com.py, Phase 1 split).

Pure file-system helpers with no DB dependency: cache-dir + path building, validity/TTL checks,
and size-bounded purging. Configuration comes from STORY_CACHE_* env vars. db_com.py re-exports
these (and re-imports the config constants, which its story-send orchestration still references).
"""

import hashlib
import os
import time

from app.core.logging import logger

STORY_CACHE_ENABLED = os.getenv("STORY_CACHE_ENABLED", "true").lower() == "true"
STORY_CACHE_DIR = os.getenv("STORY_CACHE_DIR", "/tmp/story_cache")
STORY_CACHE_TTL_SECONDS = int(os.getenv("STORY_CACHE_TTL_SECONDS", "86400"))  # 1 day
STORY_CACHE_MAX_SIZE_MB = int(os.getenv("STORY_CACHE_MAX_SIZE_MB", "1024"))  # 1 GB
STORY_CACHE_PURGE_INTERVAL_SEC = int(os.getenv("STORY_CACHE_PURGE_INTERVAL_SEC", "1800"))  # 30 min
_story_cache_last_purge_ts = 0


def ensure_story_cache_dir() -> str:
    try:
        os.makedirs(STORY_CACHE_DIR, exist_ok=True)
    except Exception as e:
        logger.warning(f"Не удалось создать каталог кэша сторис '{STORY_CACHE_DIR}': {e}")
    return STORY_CACHE_DIR


def build_story_cache_path(source_url: str, media_type: str) -> str:
    ext = ".jpg" if media_type == "image" else ".mp4"
    url_hash = hashlib.sha256(source_url.encode("utf-8")).hexdigest()
    cache_dir = ensure_story_cache_dir()
    return os.path.join(cache_dir, f"{url_hash}{ext}")


def is_story_cache_valid(path: str) -> bool:
    try:
        st = os.stat(path)
        if st.st_size <= 0:
            return False
        age = time.time() - st.st_mtime
        return age <= STORY_CACHE_TTL_SECONDS
    except Exception:
        return False


def get_dir_size_bytes(path: str) -> int:
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            fp = os.path.join(root, name)
            try:
                total += os.path.getsize(fp)
            except Exception:
                pass
    return total


def purge_story_cache_if_needed(force: bool = False) -> None:
    global _story_cache_last_purge_ts
    if not STORY_CACHE_ENABLED:
        return
    now = time.time()
    if not force and (now - _story_cache_last_purge_ts) < STORY_CACHE_PURGE_INTERVAL_SEC:
        return
    _story_cache_last_purge_ts = now

    cache_dir = ensure_story_cache_dir()
    try:
        # Удаляем просроченные файлы
        for name in os.listdir(cache_dir):
            fp = os.path.join(cache_dir, name)
            try:
                if not is_story_cache_valid(fp):
                    os.remove(fp)
            except Exception:
                pass

        # Проверяем общий размер и, если превышен, чистим самые старые
        max_bytes = STORY_CACHE_MAX_SIZE_MB * 1024 * 1024
        total_size = get_dir_size_bytes(cache_dir)
        if total_size > max_bytes:
            files = []
            for name in os.listdir(cache_dir):
                fp = os.path.join(cache_dir, name)
                try:
                    st = os.stat(fp)
                    files.append((st.st_mtime, st.st_size, fp))
                except Exception:
                    pass
            files.sort()  # старые сначала
            for _, sz, fp in files:
                try:
                    os.remove(fp)
                    total_size -= sz
                    if total_size <= max_bytes:
                        break
                except Exception:
                    pass
    except Exception as e:
        logger.warning(f"Ошибка очистки кэша сторис: {e}")
