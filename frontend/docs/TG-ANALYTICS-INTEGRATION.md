# TG Analytics Integration Guide

## Обзор

TG Analytics - это платформа аналитики для Telegram Mini Apps, которая позволяет отслеживать поведение пользователей и взаимодействие с приложением.

## Установка и настройка

### 1. Регистрация в TG Analytics

1. Зайдите на https://tganalytics.xyz
2. Создайте аккаунт и зарегистрируйте ваше приложение
3. Получите API Token и App Name

### 2. Настройка переменных окружения

Добавьте в файл `.env`:

```bash
# TG Analytics Configuration
REACT_APP_TG_ANALYTICS_TOKEN=your_analytics_token_here
REACT_APP_TG_ANALYTICS_APP_NAME=your_app_name_here
```

### 3. Интеграция SDK

SDK автоматически инициализируется при загрузке приложения через скрипт:

```html
<script async src="https://tganalytics.xyz/index.js" onload="initTelegramAnalytics()"></script>
```

Функция инициализации:

```javascript
window.initTelegramAnalytics = function() {
    if (window.telegramAnalytics) {
        window.telegramAnalytics.init(
            process.env.REACT_APP_TG_ANALYTICS_TOKEN,
            process.env.REACT_APP_TG_ANALYTICS_APP_NAME
        );
    }
};
```

## Отслеживаемые события

### Платежные события

#### Начало оплаты
```javascript
trackPaymentStart(paymentMethod, amount, currency)
```
- `paymentMethod`: 'robokassa', 'telegram_stars', 'ton_connect'
- `amount`: Сумма платежа
- `currency`: Валюта ('RUB', 'USD', 'EUR', 'stars', 'TON')

#### Успешная оплата
```javascript
trackPaymentSuccess(paymentMethod, amount, currency, transactionId)
```
- `transactionId`: ID транзакции

#### Ошибка оплаты
```javascript
trackPaymentError(paymentMethod, error)
```
- `error`: Описание ошибки

#### Выбор способа оплаты
```javascript
trackPaymentMethodSelect(paymentMethod)
```

### Пользовательские события

#### Поиск аккаунта Instagram
```javascript
trackUserSearch(username, success)
```
- `username`: Имя пользователя Instagram
- `success`: true/false - успешность поиска

#### Просмотр историй
```javascript
trackStoryView(username, storiesCount)
```
- `storiesCount`: Количество найденных историй

#### Скачивание контента
```javascript
trackDownload(contentType, username)
```
- `contentType`: 'photo' или 'video'

### UI события

#### Открытие модального окна подписки
```javascript
trackSubscriptionModalOpen()
```

#### Смена языка
```javascript
trackLanguageChange(fromLanguage, toLanguage)
```

## Структура данных событий

Каждое событие автоматически включает:

- `timestamp`: Время события (Unix timestamp)
- Пользовательские параметры, специфичные для события
- Метаданные Telegram WebApp (если доступны)

## Использование в компонентах

### Импорт утилит

```javascript
import { 
    trackEvent, 
    trackPaymentStart, 
    trackUserSearch 
} from '../utils/tgAnalytics';
```

### Отправка кастомного события

```javascript
import { trackEvent } from '../utils/tgAnalytics';

// Отправка кастомного события
trackEvent('custom_action', {
    button_name: 'subscribe',
    page: 'home',
    user_type: 'premium'
});
```

## Проверка работы

### В консоли браузера

1. Откройте Developer Tools (F12)
2. Проверьте наличие сообщений:
   ```
   📊 TG Analytics event tracked: payment_start {amount: 99, currency: "RUB", ...}
   ```

### Проверка инициализации

```javascript
// В консоли браузера
console.log(window.telegramAnalytics);
```

Должен вернуть объект с методами `init`, `track` и др.

## Отладка

### Распространенные проблемы

1. **SDK не загружается**
   - Проверьте доступность https://tganalytics.xyz/index.js
   - Убедитесь, что переменные окружения настроены

2. **События не отправляются**
   - Проверьте валидность API Token
   - Убедитесь, что App Name соответствует зарегистрированному

3. **Ошибка инициализации**
   ```javascript
   ⚠️ TG Analytics not initialized or track function unavailable
   ```
   - Проверьте правильность токена и имени приложения

### Логирование

Все события автоматически логируются в консоль браузера с префиксом `📊`.

## Конфиденциальность

- TG Analytics работает только с анонимными пользовательскими данными
- Персональные данные пользователей не передаются
- Соответствует требованиям Telegram Mini Apps

## Производительность

- SDK загружается асинхронно и не блокирует загрузку приложения
- События отправляются в фоновом режиме
- Минимальное влияние на производительность приложения

## Дополнительная информация

- Документация TG Analytics: https://docs.tganalytics.xyz/
- Поддержка: support@tganalytics.xyz
- Статус сервиса: https://status.tganalytics.xyz/
