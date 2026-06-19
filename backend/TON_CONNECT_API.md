# TON Connect API Documentation

## Обзор

API для интеграции с TON Connect в приложении StoryCheck. Позволяет создавать платежи в TON и обрабатывать уведомления о транзакциях.

## Эндпоинты

### 1. Получение цены подписки в TON

**POST** `/api/subscription/price/ton`

Возвращает цену подписки в TON для пользователя на основе его данных.

#### Параметры запроса:

```json
{
  "user_id": 123456789
}
```

#### Ответ:

```json
{
  "country": "RU",
  "language": "ru",
  "price": 1.5,
  "currency": "TON",
  "description": "StoryCheck Subscription",
  "price_usd": 2.99,
  "exchange_rate": 2.00
}
```

### 2. Создание параметров TON платежа

**POST** `/api/ton-payment/create`

Создает параметры для оплаты через TON Connect.

#### Параметры запроса:

```json
{
  "user_id": 123456789,
  "description": "StoryCheck Subscription",
  "price": 1.5,
  "currency": "TON",
  "country": "RU",
  "language": "ru"
}
```

#### Ответ при успехе:

```json
{
  "amount": "1500000000",
  "description": "StoryCheck Subscription",
  "payload": "eyJ1c2VyX2lkIjoxMjM0NTY3ODksImRlc2NyaXB0aW9uIjoiU3RvcnlDaGVjayBTdWJzY3JpcHRpb24iLCJjb3VudHJ5IjoiUlUiLCJsYW5ndWFnZSI6InJ1IiwidHJhbnNhY3Rpb25faWQiOiJ0b25fMTIzNDU2Nzg5XzE2OTc1NjQ4MDAiLCJ0aW1lc3RhbXAiOjE2OTc1NjQ4MDB9",
  "transaction_id": "ton_123456789_1697564800",
  "currency": "TON",
  "status": "created"
}
```

### 3. Уведомление о TON платеже

**POST** `/api/ton-payment`

Обрабатывает уведомления о TON платежах от фронтенда.

#### Параметры запроса:

```json
{
  "transaction": {
    "boc": "base64_encoded_transaction_data"
  },
  "payment_id": "payment_1234567890_abc123def",
  "user_id": "123456789",
  "price": 1.99,
  "currency": "TON",
  "amount": "0.80",
  "status": "pending",
  "wallet_address": "UQAbc123...",
  "timestamp": 1697564800
}
```

#### Ответ:

```json
{
  "status": "success",
  "payment_id": "payment_1234567890_abc123def",
  "message": "Payment notification received"
}
```

### 4. Проверка статуса транзакции

**POST** `/api/ton-transaction-status`

Проверяет статус транзакции в блокчейне TON.

#### Параметры запроса:

```json
{
  "transaction_hash": "base64_encoded_boc",
  "user_id": "123456789"
}
```

#### Ответ:

```json
{
  "status": "pending",
  "transaction_hash": "abc123...",
  "block_id": "12345",
  "timestamp": 1697564800,
  "amount": "800000000",
  "fee": "1000000"
}
```

### 5. Webhook для обработки платежей

**POST** `/api/payment/ton/webhook`

Обрабатывает webhook уведомления от TON Connect (для внешних интеграций).

## Структура данных

### TonPaymentNotification

```typescript
interface TonPaymentNotification {
  transaction: {
    boc: string;           // Base64 encoded transaction data
  };
  payment_id: string;      // Уникальный идентификатор платежа
  user_id: string;         // Telegram ID пользователя как строка
  price: number;           // Цена в USD
  currency: string;        // Валюта (TON)
  amount: string;          // Сумма в TON как строка
  status: string;          // pending, confirmed, failed
  wallet_address?: string; // Адрес кошелька отправителя
  timestamp: number;       // Unix timestamp
}
```

### TonTransactionStatusRequest

```typescript
interface TonTransactionStatusRequest {
  transaction_hash: string; // BOC данные транзакции
  user_id: string;         // Telegram ID пользователя
}
```

## Интеграция с TON Connect

### 1. Получение цены подписки

```javascript
// Получение цены подписки в TON
const getTonPrice = async (userId) => {
  const response = await fetch('/api/subscription/price/ton', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      user_id: userId
    })
  });

  const data = await response.json();
  
  if (!response.ok) {
    throw new Error(data.detail || 'Failed to get TON price');
  }

  return data;
};
```

### 2. Уведомление о платеже

```javascript
// Уведомление сервера о TON платеже
const notifyServerAboutPayment = async (transactionResult, prices) => {
  try {
    const response = await fetch('/api/ton-payment', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        transaction: transactionResult,
        payment_id: `payment_${prices.user_id}_${Date.now()}`,
        user_id: prices.user_id.toString(),
        price: prices.price,
        currency: 'TON',
        amount: prices.amount.toString(),
        status: 'pending',
        wallet_address: transactionResult.wallet_address,
        timestamp: Math.floor(Date.now() / 1000)
      })
    });

    if (!response.ok) {
      throw new Error('Server notification failed');
    }

    return await response.json();
  } catch (error) {
    console.error('Failed to notify server about TON payment:', error);
    throw error;
  }
};
```

### 3. Проверка статуса транзакции

```javascript
// Проверка статуса транзакции
const checkTransactionStatus = async (transactionHash, userId) => {
  try {
    const response = await fetch('/api/ton-transaction-status', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        transaction_hash: transactionHash,
        user_id: userId.toString()
      })
    });

    if (!response.ok) {
      throw new Error('Status check failed');
    }

    return await response.json();
  } catch (error) {
    console.error('Failed to check transaction status:', error);
    throw error;
  }
};
```

### 4. Полный пример использования

```javascript
// Полный пример обработки TON платежа
const handleTonPayment = async (userId) => {
  try {
    // 1. Получаем цену подписки
    const priceData = await getTonPrice(userId);
    console.log(`Цена подписки: ${priceData.price} TON`);
    
    // 2. Инициируем транзакцию через TON Connect
    const transaction = {
      validUntil: Math.floor(Date.now() / 1000) + 360,
      messages: [
        {
          address: "0:YOUR_WALLET_ADDRESS",
          amount: (priceData.price * 1_000_000_000).toString(),
          payload: "" // Можно добавить дополнительные данные
        }
      ]
    };

    const transactionResult = await tonConnectUI.sendTransaction(transaction);
    
    // 3. Уведомляем сервер о платеже
    await notifyServerAboutPayment(transactionResult, {
      user_id: userId,
      price: priceData.price_usd,
      amount: priceData.price
    });
    
    // 4. Проверяем статус транзакции
    const checkStatus = async () => {
      const status = await checkTransactionStatus(transactionResult.boc, userId);
      
      if (status.status === 'confirmed') {
        console.log('Платеж подтвержден!');
        return true;
      } else if (status.status === 'failed') {
        console.log('Платеж не удался');
        return false;
      } else {
        // Продолжаем проверку через 3 секунды
        setTimeout(checkStatus, 3000);
      }
    };
    
    await checkStatus();
    
  } catch (error) {
    console.error('Ошибка при обработке TON платежа:', error);
    alert('Ошибка при обработке платежа');
  }
};
```

## База данных

### Таблица ton_transactions

```sql
CREATE TABLE ton_transactions (
  id SERIAL PRIMARY KEY,
  payment_id VARCHAR(255) UNIQUE NOT NULL,
  user_id BIGINT NOT NULL,
  transaction_hash VARCHAR(255),
  wallet_address VARCHAR(255),
  amount_ton DECIMAL(18,9),
  amount_usd DECIMAL(10,2),
  status VARCHAR(20) DEFAULT 'pending',
  boc_data TEXT,
  block_id VARCHAR(255),
  fee VARCHAR(255),
  timestamp BIGINT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  confirmed_at TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Индексы для оптимизации
CREATE INDEX idx_ton_payment_id ON ton_transactions(payment_id);
CREATE INDEX idx_ton_user_id ON ton_transactions(user_id);
CREATE INDEX idx_ton_status ON ton_transactions(status);
CREATE INDEX idx_ton_transaction_hash ON ton_transactions(transaction_hash);
```

## Безопасность

1. **Валидация данных** - Все входящие данные проходят валидацию через Pydantic модели
2. **Проверка пользователей** - Проверка существования пользователя в базе данных
3. **Уникальность платежей** - Использование уникальных payment_id для предотвращения дублирования
4. **Логирование** - Полное логирование всех операций с транзакциями

## Обработка ошибок

### Коды ошибок:

- **422** - Ошибка валидации данных
- **400** - Неверные данные запроса
- **404** - Пользователь или транзакция не найдены
- **500** - Внутренняя ошибка сервера

### Пример обработки ошибок:

```javascript
try {
  const result = await notifyServerAboutPayment(transactionResult, prices);
  console.log('Платеж обработан:', result);
} catch (error) {
  if (error.response?.status === 422) {
    console.error('Ошибка валидации:', error.response.data.errors);
  } else if (error.response?.status === 404) {
    console.error('Пользователь не найден');
  } else {
    console.error('Неизвестная ошибка:', error);
  }
}
```

## Тестирование

### Получение цены подписки в TON:

```bash
curl -X POST http://localhost:8000/api/subscription/price/ton \
  -H "Content-Type: application/json" \
  -d '{
    "user_id": 123456789
  }'
```

### Создание уведомления о платеже:

```bash
curl -X POST http://localhost:8000/api/ton-payment \
  -H "Content-Type: application/json" \
  -d '{
    "transaction": {
      "boc": "base64_encoded_transaction_data"
    },
    "payment_id": "payment_1234567890_abc123def",
    "user_id": "123456789",
    "price": 1.99,
    "currency": "TON",
    "amount": "0.80",
    "status": "pending",
    "wallet_address": "UQAbc123...",
    "timestamp": 1697564800
  }'
```

### Проверка статуса транзакции:

```bash
curl -X POST http://localhost:8000/api/ton-transaction-status \
  -H "Content-Type: application/json" \
  -d '{
    "transaction_hash": "base64_encoded_boc",
    "user_id": "123456789"
  }'
``` 
