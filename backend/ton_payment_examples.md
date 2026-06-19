# TON Payment Integration Examples

## Примеры запросов к API

### 1. Получение цены подписки в TON

```bash
curl -X POST http://localhost:8000/api/subscription/price/ton \
  -H "Content-Type: application/json" \
  -d '{
    "user_id": 123456789
  }'
```

**Ответ:**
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

### 2. Уведомление о TON платеже

```bash
curl -X POST http://localhost:8000/api/ton-payment \
  -H "Content-Type: application/json" \
  -d '{
    "transaction": {
      "boc": "te6ccgECBwEAAtQAART/APSkE/S88sgLAQIBYgMCAJav4JeJNTnLULiJ6JuI+8sYJf4wqVQqQA/B0rLqkf2SIQOgEAZ3qEwBgDAQIBAOAAwIDCAHGwS7lYHGZyYXuCLOW8i/gPyiHxGxjXcUmwLjQKvLrwsqKwAnIUQ+lEuBUIJWrFhzTpqrCZzGXr6OtJcYDgUCSCGgJqEjBT8XAJvfgFpAP0AQB/z4+HrOPGg9fNNXPmhVRXBJbqPGmvNlHcYcUFE/gBCiVEZ9WiHB/gAIB5g=="
    },
    "payment_id": "payment_123456789_1697564800",
    "user_id": "123456789",
    "price": 2.99,
    "currency": "TON",
    "amount": "1.5",
    "status": "pending",
    "wallet_address": "UQyour_ton_wallet_address_here",
    "timestamp": 1697564800
  }'
```

**Ответ:**
```json
{
  "status": "success",
  "payment_id": "payment_123456789_1697564800",
  "message": "Payment notification received"
}
```

### 3. Проверка статуса транзакции

```bash
curl -X POST http://localhost:8000/api/ton-transaction-status \
  -H "Content-Type: application/json" \
  -d '{
    "transaction_hash": "te6ccgECBwEAAtQAART/APSkE/S88sgLAQIBYgMCAJav4JeJNTnLULiJ6JuI+8sYJf4wqVQqQA/B0rLqkf2SIQOgEAZ3qEwBgDAQIBAOAAwIDCAHGwS7lYHGZyYXuCLOW8i/gPyiHxGxjXcUmwLjQKvLrwsqKwAnIUQ+lEuBUIJWrFhzTpqrCZzGXr6OtJcYDgUCSCGgJqEjBT8XAJvfgFpAP0AQB/z4+HrOPGg9fNNXPmhVRXBJbqPGmvNlHcYcUFE/gBCiVEZ9WiHB/gAIB5g=",
    "user_id": "123456789"
  }'
```

**Ответ:**
```json
{
  "status": "confirmed",
  "transaction_hash": "te6ccgECBwEAAtQAART...",
  "block_id": "12345678",
  "timestamp": 1697564800,
  "amount": "1500000000",
  "fee": "5000000"
}
```

## Примеры использования в JavaScript

### 1. Полная интеграция с TON Connect

```javascript
import { TonConnectUI } from '@tonconnect/ui';

class TonPaymentHandler {
  constructor() {
    this.tonConnectUI = new TonConnectUI({
      manifestUrl: 'https://yourapp.com/tonconnect-manifest.json',
      buttonRootId: 'ton-connect-button'
    });
  }

  async handlePayment(userId) {
    try {
      // 1. Получаем цену подписки
      const priceData = await this.getTonPrice(userId);
      console.log(`Цена подписки: ${priceData.price} TON`);

      // 2. Создаем транзакцию
      const transaction = {
        validUntil: Math.floor(Date.now() / 1000) + 360,
        messages: [
          {
            address: "UQyour_ton_wallet_address_here",
            amount: (priceData.price * 1_000_000_000).toString(),
            payload: "" // Можно добавить дополнительные данные
          }
        ]
      };

      // 3. Отправляем транзакцию
      const transactionResult = await this.tonConnectUI.sendTransaction(transaction);
      
      // 4. Уведомляем сервер
      await this.notifyServer(transactionResult, {
        user_id: userId,
        price: priceData.price_usd,
        amount: priceData.price
      });

      // 5. Проверяем статус
      await this.checkTransactionStatus(transactionResult.boc, userId);

    } catch (error) {
      console.error('Ошибка при обработке платежа:', error);
      throw error;
    }
  }

  async getTonPrice(userId) {
    const response = await fetch('/api/subscription/price/ton', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ user_id: userId })
    });

    if (!response.ok) {
      throw new Error('Failed to get TON price');
    }

    return await response.json();
  }

  async notifyServer(transactionResult, prices) {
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
        wallet_address: transactionResult.wallet_address || '',
        timestamp: Math.floor(Date.now() / 1000)
      })
    });

    if (!response.ok) {
      throw new Error('Server notification failed');
    }

    return await response.json();
  }

  async checkTransactionStatus(transactionHash, userId) {
    const maxAttempts = 10;
    const checkInterval = 3000; // 3 секунды

    for (let attempt = 0; attempt < maxAttempts; attempt++) {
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

        const status = await response.json();
        
        if (status.status === 'confirmed') {
          console.log('✅ Платеж подтвержден!');
          return true;
        } else if (status.status === 'failed') {
          console.log('❌ Платеж не удался');
          return false;
        } else {
          console.log(`⏳ Платеж в процессе... (попытка ${attempt + 1}/${maxAttempts})`);
          
          if (attempt < maxAttempts - 1) {
            await new Promise(resolve => setTimeout(resolve, checkInterval));
          }
        }
      } catch (error) {
        console.error(`Ошибка при проверке статуса (попытка ${attempt + 1}):`, error);
        
        if (attempt < maxAttempts - 1) {
          await new Promise(resolve => setTimeout(resolve, checkInterval));
        }
      }
    }

    throw new Error('Timeout: не удалось подтвердить платеж в течение 30 секунд');
  }
}

// Использование
const paymentHandler = new TonPaymentHandler();

document.getElementById('pay-button').addEventListener('click', async () => {
  try {
    await paymentHandler.handlePayment(123456789);
    alert('Платеж успешно завершен!');
  } catch (error) {
    alert('Ошибка при оплате: ' + error.message);
  }
});
```

### 2. Простая версия (ваш текущий код)

```javascript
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
        wallet_address: transactionResult.wallet_address || '',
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

// Использование
try {
  const result = await notifyServerAboutPayment(transactionResult, {
    user_id: 123456789,
    price: 2.99,
    amount: 1.5
  });
  console.log('Уведомление отправлено:', result);
} catch (error) {
  console.error('Ошибка:', error);
}
```

## Примеры SQL запросов

### 1. Получение транзакций пользователя

```sql
SELECT 
    payment_id,
    amount_ton,
    amount_usd,
    status,
    created_at,
    confirmed_at
FROM ton_transactions 
WHERE user_id = 123456789
ORDER BY created_at DESC
LIMIT 10;
```

### 2. Получение статистики по статусам

```sql
SELECT 
    status,
    COUNT(*) as count,
    SUM(amount_usd) as total_usd,
    SUM(amount_ton) as total_ton
FROM ton_transactions 
GROUP BY status;
```

### 3. Получение ожидающих транзакций

```sql
SELECT 
    payment_id,
    user_id,
    amount_ton,
    created_at,
    EXTRACT(EPOCH FROM (NOW() - created_at)) as seconds_waiting
FROM ton_transactions 
WHERE status = 'pending'
  AND created_at > NOW() - INTERVAL '1 hour'
ORDER BY created_at DESC;
```

### 4. Обновление статуса транзакции

```sql
UPDATE ton_transactions 
SET 
    status = 'confirmed',
    confirmed_at = NOW(),
    block_id = '12345678',
    fee = '5000000'
WHERE payment_id = 'payment_123456789_1697564800';
```

## Тестирование

### 1. Тестирование с помощью curl

```bash
# Создать тестовый файл с данными
cat > test_ton_payment.json << EOF
{
  "transaction": {
    "boc": "te6ccgECBwEAAtQAART/APSkE/S88sgLAQIBYgMCAJav4JeJNTnLULiJ6JuI+8sYJf4wqVQqQA/B0rLqkf2SIQOgEAZ3qEwBgDAQIBAOAAwIDCAHGwS7lYHGZyYXuCLOW8i/gPyiHxGxjXcUmwLjQKvLrwsqKwAnIUQ+lEuBUIJWrFhzTpqrCZzGXr6OtJcYDgUCSCGgJqEjBT8XAJvfgFpAP0AQB/z4+HrOPGg9fNNXPmhVRXBJbqPGmvNlHcYcUFE/gBCiVEZ9WiHB/gAIB5g="
  },
  "payment_id": "payment_test_$(date +%s)",
  "user_id": "123456789",
  "price": 2.99,
  "currency": "TON",
  "amount": "1.5",
  "status": "pending",
  "wallet_address": "UQyour_ton_wallet_address_here",
  "timestamp": $(date +%s)
}
EOF

# Отправить запрос
curl -X POST http://localhost:8000/api/ton-payment \
  -H "Content-Type: application/json" \
  -d @test_ton_payment.json
```

### 2. Тестирование с помощью Python

```python
import requests
import json
import time

def test_ton_payment():
    # Тестовые данные
    payment_data = {
        "transaction": {
            "boc": "te6ccgECBwEAAtQAART/APSkE/S88sgLAQIBYgMCAJav4JeJNTnLULiJ6JuI+8sYJf4wqVQqQA/B0rLqkf2SIQOgEAZ3qEwBgDAQIBAOAAwIDCAHGwS7lYHGZyYXuCLOW8i/gPyiHxGxjXcUmwLjQKvLrwsqKwAnIUQ+lEuBUIJWrFhzTpqrCZzGXr6OtJcYDgUCSCGgJqEjBT8XAJvfgFpAP0AQB/z4+HrOPGg9fNNXPmhVRXBJbqPGmvNlHcYcUFE/gBCiVEZ9WiHB/gAIB5g="
        },
        "payment_id": f"payment_test_{int(time.time())}",
        "user_id": "123456789",
        "price": 2.99,
        "currency": "TON",
        "amount": "1.5",
        "status": "pending",
        "wallet_address": "UQyour_ton_wallet_address_here",
        "timestamp": int(time.time())
    }
    
    # Отправляем запрос
    response = requests.post(
        'http://localhost:8000/api/ton-payment',
        headers={'Content-Type': 'application/json'},
        json=payment_data
    )
    
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}")
    
    # Проверяем статус
    status_data = {
        "transaction_hash": payment_data["transaction"]["boc"],
        "user_id": "123456789"
    }
    
    status_response = requests.post(
        'http://localhost:8000/api/ton-transaction-status',
        headers={'Content-Type': 'application/json'},
        json=status_data
    )
    
    print(f"Status check: {status_response.status_code}")
    print(f"Status response: {status_response.json()}")

if __name__ == "__main__":
    test_ton_payment()
```

## Обработка ошибок

### Примеры ошибок и их обработка

```javascript
async function handleTonPayment(userId) {
  try {
    // ... код обработки платежа
  } catch (error) {
    if (error.response?.status === 422) {
      // Ошибка валидации
      console.error('Ошибка валидации:', error.response.data.errors);
      alert('Некорректные данные платежа');
    } else if (error.response?.status === 404) {
      // Пользователь не найден
      console.error('Пользователь не найден');
      alert('Пользователь не найден в системе');
    } else if (error.response?.status === 500) {
      // Внутренняя ошибка сервера
      console.error('Внутренняя ошибка сервера:', error.response.data);
      alert('Внутренняя ошибка сервера, попробуйте позже');
    } else {
      // Другие ошибки
      console.error('Неизвестная ошибка:', error);
      alert('Произошла ошибка при обработке платежа');
    }
  }
}
```

## Мониторинг и отладка

### Полезные SQL запросы для мониторинга

```sql
-- Статистика по платежам за последние 24 часа
SELECT 
    status,
    COUNT(*) as count,
    SUM(amount_usd) as total_usd,
    AVG(amount_usd) as avg_usd,
    MIN(created_at) as first_payment,
    MAX(created_at) as last_payment
FROM ton_transactions 
WHERE created_at > NOW() - INTERVAL '24 hours'
GROUP BY status;

-- Длительность подтверждения транзакций
SELECT 
    payment_id,
    user_id,
    amount_ton,
    created_at,
    confirmed_at,
    EXTRACT(EPOCH FROM (confirmed_at - created_at)) as confirmation_time_seconds
FROM ton_transactions 
WHERE status = 'confirmed'
  AND confirmed_at IS NOT NULL
  AND created_at > NOW() - INTERVAL '7 days'
ORDER BY confirmation_time_seconds DESC;

-- Проблемные транзакции (не подтверждены > 10 минут)
SELECT 
    payment_id,
    user_id,
    amount_ton,
    created_at,
    EXTRACT(EPOCH FROM (NOW() - created_at)) as seconds_waiting
FROM ton_transactions 
WHERE status = 'pending'
  AND created_at < NOW() - INTERVAL '10 minutes'
ORDER BY created_at ASC;
``` 
