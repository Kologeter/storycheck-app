import os
from celery import Celery
from dotenv import load_dotenv

from logger_config import logger # Импортируем настроенный логгер

load_dotenv()

# Настройка Celery
REDIS_PASSWORD = os.getenv('REDIS_PASSWORD')
CELERY_BROKER_URL = f'redis://:{REDIS_PASSWORD}@redis:6379/0'
CELERY_RESULT_BACKEND = f'redis://:{REDIS_PASSWORD}@redis:6379/0'

# Создаем экземпляр Celery, указывая ему имя нашего логгера
celery_app = Celery('instastorybot', broker=CELERY_BROKER_URL, backend=CELERY_RESULT_BACKEND)

# Отключаем стандартную настройку логирования Celery,
# так как мы используем свой настроенный логгер.
celery_app.conf.worker_hijack_root_logger = False

# Базовая конфигурация Celery
celery_app.conf.update(
    worker_log_format='[%(asctime)s: %(levelname)s/%(processName)s] %(message)s',
    worker_task_log_format='[%(asctime)s: %(levelname)s/%(processName)s] %(task_name)s[%(task_id)s]: %(message)s',
    worker_log_color=True,
    
    # Настройки таймаутов для предотвращения зависания задач
    task_soft_time_limit=900,  # Мягкий лимит 15 минут - предупреждение
    task_time_limit=960,       # Жесткий лимит 16 минут - принудительное завершение
    
    # Настройки для обработки ошибок и повторных попыток
    task_acks_late=True,  # Подтверждать задачи только после успешного выполнения
    task_reject_on_worker_lost=True,  # Перезапускать задачи при потере воркера
    # Без глобального rate_limit: '10/m' душил и обработку вебхуков (process_update),
    # и веерную рассылку. Пейсинг рассылки задаётся в коде (SEND_DELAY_SECONDS и др.).
    task_default_rate_limit=None,
    
    # Настройки для предотвращения memory leaks
    worker_max_tasks_per_child=500,  # Перезапускать воркер после 500 задач
    worker_prefetch_multiplier=1,    # Предотвращает перегрузку воркера
    
    # Настройки мониторинга и событий
    worker_send_task_events=True,
    task_send_sent_event=True,
    task_track_started=True,
    
    # Настройки повторных попыток
    task_default_retry_delay=60,  # 1 минута между повторами
    task_max_retries=3,          # Максимум 3 попытки
    
    # Отключаем глобальные rate limits, используем per-task limits
    worker_disable_rate_limits=False,
) 