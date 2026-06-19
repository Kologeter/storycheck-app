# Интеграция Telegram Stars для оплаты

## Обзор

Telegram Stars - это встроенная валюта Telegram, которая позволяет пользователям покупать цифровые товары и услуги. Пользователи могут купить Stars напрямую в приложении Telegram через Apple Pay или Google Pay.

## Архитектура

### 1. Фронтенд (React)
- **TelegramStarsPaymentForm.jsx** - основной компонент для обработки платежей
- Использует Telegram WebApp API для создания инвойсов
- Получает стоимость в Stars от бэкенда (поле `stars_amount` в ответе API цен)

### 2. Бэкенд API Endpoints

Для полной интеграции Telegram Stars необходимо реализовать следующие API endpoints:

#### POST `/api/subscription/price/user`
**ВАЖНО**: Этот endpoint должен быть обновлен для поддержки Telegram Stars.

**Параметры запроса:**
```json
{
  "user_id": 123456789
}
```

**Ответ (обновленный):**
```json
{
  "price": 2.99,
  "currency": "USD",
  "stars_amount": 231,
  "formattedPrice": "$2.99",
  "formattedOldPrice": "$4.99",
  "country": "US",
  "language": "en",
  "description": "Story Check Premium Subscription"
}
```

**Новое поле `stars_amount`:**
- Содержит стоимость подписки в Telegram Stars
- Рассчитывается на сервере с учетом текущего курса
- Примерный курс: 1 USD = 77 Stars (может изменяться)
- Минимальное значение: 1 Star

#### POST `/api/payment/telegram-stars/create-invoice`
Создает инвойс для оплаты через Telegram Stars.

**Параметры запроса:**
```json
{
  "user_id": 123456789,
  "payment_id": "stars_payment_1234567890_abc123def",
  "title": "Story Check Premium Subscription",
  "description": "Premium access to Story Check features",
  "photo_url": null,
  "price": 2.99,
  "currency": "USD",
  "stars_amount": 231,
  "payload": "{\"type\":\"subscription\",\"payment_id\":\"stars_payment_1234567890_abc123def\",\"user_id\":123456789,\"original_price\":2.99,\"original_currency\":\"USD\",\"timestamp\":1234567890}"
}
```

**Ответ:**
```json
{
  "invoice_link": "https://t.me/invoice/stars_abc123def456",
  "payment_id": "stars_payment_1234567890_abc123def",
  "stars_amount": 231
}
```

#### POST `/api/payment/telegram-stars/webhook`
Обрабатывает webhook уведомления от Telegram Bot API.

**Параметры запроса (от Telegram):**
```json
{
  "update_id": 123456789,
  "pre_checkout_query": {
    "id": "query_id_123",
    "from": {
      "id": 123456789,
      "first_name": "John",
      "username": "johndoe"
    },
    "currency": "XTR",
    "total_amount": 231,
    "invoice_payload": "{\"type\":\"subscription\",\"payment_id\":\"stars_payment_1234567890_abc123def\",\"user_id\":123456789,\"original_price\":2.99,\"original_currency\":\"USD\",\"timestamp\":1234567890}"
  }
}
```

**Ответ:**
```json
{
  "method": "answerPreCheckoutQuery",
  "pre_checkout_query_id": "query_id_123",
  "ok": true
}
```

#### POST `/api/payment/telegram-stars/successful-payment`
Обрабатывает успешные платежи.

**Параметры запроса (от Telegram):**
```json
{
  "update_id": 123456790,
  "message": {
    "message_id": 123,
    "from": {
      "id": 123456789,
      "first_name": "John",
      "username": "johndoe"
    },
    "chat": {
      "id": 123456789,
      "first_name": "John",
      "username": "johndoe",
      "type": "private"
    },
    "date": 1234567890,
    "successful_payment": {
      "currency": "XTR",
      "total_amount": 231,
      "invoice_payload": "{\"type\":\"subscription\",\"payment_id\":\"stars_payment_1234567890_abc123def\",\"user_id\":123456789,\"original_price\":2.99,\"original_currency\":\"USD\",\"timestamp\":1234567890}",
      "telegram_payment_charge_id": "charge_id_123",
      "provider_payment_charge_id": "provider_charge_id_123"
    }
  }
}
```

## Реализация на сервере

### 1. Telegram Bot Setup

```javascript
// Пример настройки бота для Telegram Stars
const { Telegraf } = require('telegraf');
const bot = new Telegraf(process.env.TELEGRAM_BOT_TOKEN);

// Обработка pre-checkout запросов
bot.on('pre_checkout_query', async (ctx) => {
  try {
    const { id, invoice_payload, total_amount, currency } = ctx.preCheckoutQuery;
    
    // Парсим payload
    const payload = JSON.parse(invoice_payload);
    const { payment_id, user_id, original_price, original_currency } = payload;
    
    // Валидируем платеж
    const isValid = await validatePayment(payment_id, user_id, total_amount);
    
    if (isValid) {
      await ctx.answerPreCheckoutQuery(true);
    } else {
      await ctx.answerPreCheckoutQuery(false, "Invalid payment details");
    }
  } catch (error) {
    console.error('Pre-checkout error:', error);
    await ctx.answerPreCheckoutQuery(false, "Server error");
  }
});

// Обработка успешных платежей
bot.on('successful_payment', async (ctx) => {
  try {
    const { successful_payment } = ctx.message;
    const { currency, total_amount, invoice_payload, telegram_payment_charge_id } = successful_payment;
    
    // Парсим payload
    const payload = JSON.parse(invoice_payload);
    const { payment_id, user_id, original_price, original_currency } = payload;
    
    // Активируем подписку
    await activateSubscription(user_id, payment_id, {
      stars_amount: total_amount,
      original_price,
      original_currency,
      charge_id: telegram_payment_charge_id
    });
    
    // Отправляем подтверждение пользователю
    await ctx.reply('✅ Платеж успешно обработан! Ваша подписка активирована.');
  } catch (error) {
    console.error('Successful payment error:', error);
  }
});
```

### 2. База данных

```sql
-- Таблица для хранения Telegram Stars транзакций
CREATE TABLE telegram_stars_payments (
    id SERIAL PRIMARY KEY,
    payment_id VARCHAR(255) UNIQUE NOT NULL,
    user_id BIGINT NOT NULL,
    stars_amount INTEGER NOT NULL,
    original_price DECIMAL(10,2) NOT NULL,
    original_currency VARCHAR(3) NOT NULL,
    status VARCHAR(20) DEFAULT 'pending',
    telegram_charge_id VARCHAR(255),
    provider_charge_id VARCHAR(255),
    invoice_payload TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    paid_at TIMESTAMP,
    INDEX idx_payment_id (payment_id),
    INDEX idx_user_id (user_id),
    INDEX idx_status (status)
);
```

### 3. Создание инвойса

```javascript
// Пример создания инвойса
const createTelegramStarsInvoice = async (req, res) => {
  try {
    const { user_id, payment_id, title, description, price, currency, stars_amount, payload } = req.body;
    
    // Сохраняем платеж в базу данных
    await db.query(
      'INSERT INTO telegram_stars_payments (payment_id, user_id, stars_amount, original_price, original_currency, status, invoice_payload) VALUES (?, ?, ?, ?, ?, ?, ?)',
      [payment_id, user_id, stars_amount, price, currency, 'pending', payload]
    );
    
    // Создаем инвойс через Telegram Bot API
    const invoiceLink = await bot.telegram.createInvoiceLink({
      title,
      description,
      payload,
      provider_token: '', // Должен быть пустой для Telegram Stars
      currency: 'XTR',
      prices: [{ amount: stars_amount, label: title }],
      photo_url: null
    });
    
    res.json({
      invoice_link: invoiceLink,
      payment_id,
      stars_amount
    });
  } catch (error) {
    console.error('Create invoice error:', error);
    res.status(500).json({ error: 'Failed to create invoice' });
  }
};
```

### 4. Конвертация валют

```javascript
// Функция для конвертации USD в Stars
const convertUsdToStars = (usdAmount) => {
  const STARS_PER_USD = 77; // Примерный курс согласно документации Telegram
  return Math.max(1, Math.round(usdAmount * STARS_PER_USD));
};

// Функция для конвертации Stars в USD
const convertStarsToUsd = (starsAmount) => {
  const USD_PER_STAR = 1 / 77;
  return Math.round(starsAmount * USD_PER_STAR * 100) / 100;
};

// Пример обновления API получения цен подписки
const getSubscriptionPrice = async (req, res) => {
  try {
    const { user_id } = req.body;
    
    // Получаем базовую цену и валюту для пользователя
    const basePrice = await calculateUserPrice(user_id);
    const currency = basePrice.currency;
    const price = basePrice.price;
    
    // Конвертируем в Stars
    let starsAmount = 0;
    if (currency === 'USD') {
      starsAmount = convertUsdToStars(price);
    } else {
      // Для других валют сначала конвертируем в USD, затем в Stars
      const usdPrice = await convertToUsd(price, currency);
      starsAmount = convertUsdToStars(usdPrice);
    }
    
    res.json({
      price: price,
      currency: currency,
      stars_amount: starsAmount, // Новое поле для Telegram Stars
      formattedPrice: formatPrice(price, currency),
      formattedOldPrice: formatPrice(price * 1.5, currency),
      country: basePrice.country,
      language: basePrice.language,
      description: "Story Check Premium Subscription"
    });
  } catch (error) {
    console.error('Error getting subscription price:', error);
    res.status(500).json({ error: 'Internal server error' });
  }
};
```

## Безопасность

### 1. Валидация платежей
- Всегда проверяйте соответствие суммы и payload
- Убедитесь, что платеж еще не был обработан
- Валидируйте user_id и payment_id

### 2. Webhook безопасность
- Используйте HTTPS для всех webhook endpoints
- Валидируйте запросы от Telegram Bot API
- Используйте rate limiting для предотвращения спама

### 3. Обработка ошибок
```javascript
// Пример обработки ошибок
const handlePaymentError = async (paymentId, error) => {
  await db.query(
    'UPDATE telegram_stars_payments SET status = ?, error_message = ? WHERE payment_id = ?',
    ['failed', error.message, paymentId]
  );
  
  // Логируем ошибку
  console.error('Payment error:', { paymentId, error: error.message });
};
```

## Рефанды

```javascript
// Пример обработки рефанда
const refundStarsPayment = async (userId, chargeId) => {
  try {
    await bot.telegram.refundStarPayment(userId, chargeId);
    
    // Обновляем статус в базе данных
    await db.query(
      'UPDATE telegram_stars_payments SET status = ? WHERE telegram_charge_id = ?',
      ['refunded', chargeId]
    );
    
    return { success: true };
  } catch (error) {
    console.error('Refund error:', error);
    return { success: false, error: error.message };
  }
};
```

## Тестирование

### Использование Telegram Test Environment
1. Создайте тестового бота через @BotFather
2. Используйте test environment для тестирования платежей
3. Покупайте минимальное количество Stars для реальных тестов

### Минимальные платежи
- Минимальная сумма: 1 Star
- Для тестирования используйте 1-10 Stars
- Всегда тестируйте рефанды

## Мониторинг

### Метрики для отслеживания
- Количество успешных платежей
- Сумма поступлений в Stars
- Коэффициент конверсии
- Время обработки платежей
- Количество ошибок

### Логирование
```javascript
// Пример логирования
const logPayment = (type, data) => {
  console.log(`[STARS_PAYMENT] ${type}:`, {
    timestamp: new Date().toISOString(),
    ...data
  });
};
```

## Важные изменения в коде

### Обновление компонента TelegramStarsPaymentForm
Компонент теперь **НЕ конвертирует** цены самостоятельно, а ожидает поле `stars_amount` от бэкенда:

```javascript
// Старый код (убран)
const convertToStars = (priceUSD) => {
  const starsUsdRate = 77;
  return Math.max(1, Math.round(priceUSD * starsUsdRate));
};

// Новый код
const getStarsAmount = () => {
  return subscriptionPrices?.stars_amount || 0;
};
```

### Проверка наличия stars_amount
Компонент проверяет наличие `stars_amount` и выводит ошибку, если значение не получено:

```javascript
if (!starsAmount || starsAmount === 0) {
  throw new Error(t('telegramStars.starsAmountNotAvailable'));
}
```

## Примеры использования

### 1. Простая подписка
```javascript
// Создание инвойса для подписки
app.post('/api/payment/telegram-stars/create-invoice', async (req, res) => {
  const { user_id, price } = req.body;
  const stars_amount = convertUsdToStars(price);
  
  const invoice = await createTelegramStarsInvoice({
    user_id,
    title: 'Premium Subscription',
    description: 'Monthly premium access',
    price,
    currency: 'USD',
    stars_amount
  });
  
  res.json(invoice);
});
```

### 2. Проверка статуса платежа
```javascript
// Endpoint для проверки статуса платежа
app.get('/api/payment/telegram-stars/status/:payment_id', async (req, res) => {
  const { payment_id } = req.params;
  
  const payment = await db.query(
    'SELECT * FROM telegram_stars_payments WHERE payment_id = ?',
    [payment_id]
  );
  
  if (payment.length === 0) {
    return res.status(404).json({ error: 'Payment not found' });
  }
  
  res.json(payment[0]);
});
```

## Поддержка

### Команда /paysupport
Согласно требованиям Telegram, ваш бот должен поддерживать команду `/paysupport`:

```javascript
bot.command('paysupport', (ctx) => {
  ctx.reply(`
💬 Поддержка по платежам

Если у вас есть вопросы по платежам Telegram Stars:
1. Напишите @your_support_username
2. Или отправьте email на support@yourdomain.com

Укажите ваш Payment ID для быстрого решения вопроса.
  `);
});
```

## Ссылки

- [Telegram Stars API Documentation](https://core.telegram.org/bots/payments-stars)
- [Telegram Bot API](https://core.telegram.org/bots/api)
- [Telegram Stars Test Environment](https://core.telegram.org/bots/payments-stars#testing-payments) 
