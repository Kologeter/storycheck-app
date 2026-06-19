# API для определения языка по IP адресу

## Endpoint: `/api/detect-language`

### Описание
API endpoint для автоматического определения предпочтительного языка пользователя на основе его IP адреса.

### Метод: POST

### Запрос
```json
{
    "user_id": 123456789
}
```

### Ответ
```json
{
    "language": "ru",
    "country": "RU",
    "ip": "185.104.251.124",
    "detected_by": "ip"
}
```

## Логика определения языка

### Маппинг стран на языки:

#### Русский (`ru`)
- Россия (RU), Беларусь (BY), Казахстан (KZ), Кыргызстан (KG)
- Украина (UA), Узбекистан (UZ), Таджикистан (TJ), Туркменистан (TM)
- Армения (AM), Азербайджан (AZ), Грузия (GE), Молдова (MD)

#### Испанский (`es`)
- Испания (ES), Аргентина (AR), Мексика (MX), Колумбия (CO)
- Перу (PE), Венесуэла (VE), Чили (CL), Эквадор (EC)
- Гватемала (GT), Куба (CU), Боливия (BO), Доминиканская Республика (DO)
- Гондурас (HN), Парагвай (PY), Сальвадор (SV), Никарагуа (NI)
- Коста-Рика (CR), Панама (PA), Уругвай (UY), Пуэрто-Рико (PR)

#### Итальянский (`it`)
- Италия (IT), Сан-Марино (SM), Ватикан (VA)

#### Арабский (`ar`)
- Саудовская Аравия (SA), ОАЭ (AE), Египет (EG), Иордания (JO)
- Ливан (LB), Сирия (SY), Ирак (IQ), Кувейт (KW)
- Катар (QA), Бахрейн (BH), Оман (OM), Йемен (YE)
- Ливия (LY), Тунис (TN), Марокко (MA), Алжир (DZ)
- Судан (SD), Сомали (SO), Джибути (DJ), Коморы (KM)
- Мавритания (MR), Палестина (PS)

#### Английский (`en`)
- Все остальные страны (по умолчанию)

## Пример реализации (Python/FastAPI)

```python
from fastapi import APIRouter, Request
import geoip2.database

router = APIRouter()

def get_client_ip(request: Request) -> str:
    """Получение реального IP клиента"""
    # Проверяем заголовки прокси
    forwarded_for = request.headers.get('X-Forwarded-For')
    if forwarded_for:
        return forwarded_for.split(',')[0].strip()
    
    real_ip = request.headers.get('X-Real-IP')
    if real_ip:
        return real_ip
    
    cf_ip = request.headers.get('CF-Connecting-IP')
    if cf_ip:
        return cf_ip
    
    return request.client.host

def get_language_by_country(country_code: str) -> str:
    """Определение языка по коду страны"""
    country_to_language = {
        # Русский
        'RU': 'ru', 'BY': 'ru', 'KZ': 'ru', 'KG': 'ru', 'UA': 'ru', 'UZ': 'ru',
        'TJ': 'ru', 'TM': 'ru', 'AM': 'ru', 'AZ': 'ru', 'GE': 'ru', 'MD': 'ru',
        
        # Испанский  
        'ES': 'es', 'AR': 'es', 'MX': 'es', 'CO': 'es', 'PE': 'es', 'VE': 'es',
        'CL': 'es', 'EC': 'es', 'GT': 'es', 'CU': 'es', 'BO': 'es', 'DO': 'es',
        'HN': 'es', 'PY': 'es', 'SV': 'es', 'NI': 'es', 'CR': 'es', 'PA': 'es',
        'UY': 'es', 'PR': 'es',
        
        # Итальянский
        'IT': 'it', 'SM': 'it', 'VA': 'it',
        
        # Арабский
        'SA': 'ar', 'AE': 'ar', 'EG': 'ar', 'JO': 'ar', 'LB': 'ar', 'SY': 'ar',
        'IQ': 'ar', 'KW': 'ar', 'QA': 'ar', 'BH': 'ar', 'OM': 'ar', 'YE': 'ar',
        'LY': 'ar', 'TN': 'ar', 'MA': 'ar', 'DZ': 'ar', 'SD': 'ar', 'SO': 'ar',
        'DJ': 'ar', 'KM': 'ar', 'MR': 'ar', 'PS': 'ar'
    }
    
    return country_to_language.get(country_code, 'en')

@router.post("/detect-language")
async def detect_language(request: Request, data: dict):
    """Определение языка по IP адресу пользователя"""
    user_id = data.get('user_id')
    client_ip = get_client_ip(request)
    
    try:
        # Используем GeoLite2 или другую базу данных IP
        with geoip2.database.Reader('GeoLite2-Country.mmdb') as reader:
            response = reader.country(client_ip)
            country_code = response.country.iso_code
            language = get_language_by_country(country_code)
            
            print(f"🌍 IP {client_ip} -> Страна {country_code} -> Язык {language}")
            
            return {
                "language": language,
                "country": country_code,
                "ip": client_ip,
                "detected_by": "ip"
            }
    
    except Exception as e:
        print(f"❌ Ошибка определения геолокации для {client_ip}: {e}")
        
        # Fallback - возвращаем английский
        return {
            "language": "en",
            "country": None,
            "ip": client_ip,
            "detected_by": "fallback"
        }
```

## Установка GeoLite2 базы данных

```bash
# Скачать GeoLite2-Country.mmdb
wget "https://download.maxmind.com/app/geoip_download?edition_id=GeoLite2-Country&license_key=YOUR_LICENSE_KEY&suffix=tar.gz"

# Или использовать бесплатную альтернативу
pip install geoip2
```

## Логирование

Рекомендуется добавить логирование для отладки:

```python
import logging

logger = logging.getLogger(__name__)

# В функции detect_language
logger.info(f"🌍 Пользователь {user_id}: IP {client_ip} -> {country_code} -> {language}")
```

## Обработка ошибок

- Локальные IP (127.0.0.1, 192.168.x.x) → fallback на английский
- Неопределенная страна → английский по умолчанию  
- Ошибки геолокации → английский по умолчанию

## Кэширование

Рекомендуется кэшировать результаты определения по IP для оптимизации:

```python
from functools import lru_cache

@lru_cache(maxsize=1000)
def get_country_by_ip(ip: str) -> str:
    # Кэшируем результаты геолокации
    pass
``` 
