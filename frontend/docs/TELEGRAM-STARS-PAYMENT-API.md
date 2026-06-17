# Telegram Stars Payment Notifications API

## Обзор

API endpoint для получения уведомлений об успешных платежах Telegram Stars от frontend приложения.

## Endpoint

**POST** `/api/payment/telegram-stars/notify`

### Описание

Этот endpoint принимает уведомления от frontend о том, что платеж Telegram Stars был успешно завершен. Фронтенд отправляет уведомление сразу после получения подтверждения от Telegram WebApp API.

### Request

#### Headers
```
Content-Type: application/json
```

#### Body Parameters

| Параметр | Тип | Обязательный | Описание |
|----------|-----|--------------|----------|
| `payment_method` | string | Да | Всегда `"telegram_stars"` |
| `payment_id` | string | Да | Уникальный ID платежа, сгенерированный фронтендом |
| `user_id` | number | Да | Telegram ID пользователя |
| `amount` | number | Да | Количество Telegram Stars |
| `currency` | string | Да | Всегда `"stars"` |
| `status` | string | Да | Статус платежа (`"paid"`) |
| `timestamp` | number | Да | Unix timestamp создания уведомления |
| `telegram_payment_data` | object | Да | Дополнительные данные о платеже |

#### telegram_payment_data Object

| Параметр | Тип | Описание |
|----------|-----|----------|
| `stars_amount` | number | Количество звезд (дублирует amount) |
| `payment_id` | string | ID платежа (дублирует payment_id) |

#### Пример запроса

```json
{
  "payment_method": "telegram_stars",
  "payment_id": "stars_payment_1721234567890_abc123def",
  "user_id": 123456789,
  "amount": 161,
  "currency": "stars",
  "status": "paid",
  "timestamp": 1721234567890,
  "telegram_payment_data": {
    "stars_amount": 161,
    "payment_id": "stars_payment_1721234567890_abc123def"
  }
}
```

### Response

#### Success Response

**Status Code:** `200 OK`

```json
{
  "success": true,
  "message": "Payment notification received successfully",
  "payment_id": "stars_payment_1721234567890_abc123def",
  "user_id": 123456789,
  "processed_at": 1721234567891
}
```

#### Error Response

**Status Code:** `400 Bad Request`

```json
{
  "success": false,
  "error": "Invalid payment data",
  "message": "Missing required fields: payment_id"
}
```

**Status Code:** `500 Internal Server Error`

```json
{
  "success": false,
  "error": "Database error",
  "message": "Failed to save payment notification"
}
```

### Логика обработки

1. **Валидация данных**: Проверка наличия всех обязательных полей
2. **Сохранение в БД**: Записываем информацию о платеже в базу данных
3. **Активация подписки**: Активируем premium подписку для пользователя
4. **Логирование**: Записываем успешную обработку в логи
5. **Ответ**: Возвращаем подтверждение получения уведомления

### Дополнительные проверки

- Проверка дублирования платежей по `payment_id`
- Валидация формата `user_id`
- Проверка разумности значения `amount`
- Валидация timestamp (не слишком старый/новый)

### Пример реализации на Node.js/Express

```javascript
app.post('/api/payment/telegram-stars/notify', async (req, res) => {
  try {
    const {
      payment_method,
      payment_id,
      user_id,
      amount,
      currency,
      status,
      timestamp,
      telegram_payment_data
    } = req.body;

    // Валидация
    if (!payment_id || !user_id || !amount) {
      return res.status(400).json({
        success: false,
        error: 'Missing required fields',
        message: 'payment_id, user_id, and amount are required'
      });
    }

    // Проверка дублирования
    const existingPayment = await checkExistingPayment(payment_id);
    if (existingPayment) {
      return res.status(200).json({
        success: true,
        message: 'Payment already processed',
        payment_id: payment_id
      });
    }

    // Сохранение в БД
    await savePaymentNotification({
      payment_method,
      payment_id,
      user_id,
      amount,
      currency,
      status,
      timestamp,
      telegram_payment_data
    });

    // Активация подписки
    await activatePremiumSubscription(user_id);

    // Логирование
    console.log(`✅ Telegram Stars payment processed: ${payment_id}, user: ${user_id}, amount: ${amount}`);

    res.json({
      success: true,
      message: 'Payment notification received successfully',
      payment_id: payment_id,
      user_id: user_id,
      processed_at: Date.now()
    });

  } catch (error) {
    console.error('❌ Error processing Telegram Stars payment:', error);
    res.status(500).json({
      success: false,
      error: 'Internal server error',
      message: 'Failed to process payment notification'
    });
  }
});
```

### Безопасность

- Все уведомления приходят от проверенного фронтенда
- Дополнительная валидация user_id через Telegram WebApp
- Защита от повторных обработок одного платежа
- Логирование всех операций для аудита

### Интеграция с TG Analytics

После успешной обработки платежа автоматически отправляется событие аналитики:
- Событие: `payment_success`
- Метод: `telegram_stars`
- Данные: amount, currency, transaction_id
