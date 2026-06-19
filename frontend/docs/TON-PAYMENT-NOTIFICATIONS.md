# TON Payment Notifications System

## Обзор

Система уведомлений о TON платежах обеспечивает надежное получение подтверждений об успешных криптовалютных платежах в сети TON.

## Архитектура

### 1. Фронтенд (React)
- **TonConnectPaymentForm.jsx** - основной компонент для обработки платежей
- Использует TON Connect UI для взаимодействия с кошельками
- Проверяет статус транзакций с интервалом 3 секунды
- Максимум 10 попыток проверки (30 секунд)

### 2. Бэкенд API Endpoints

#### `/api/ton-payment` (POST)
Получает уведомления о TON платежах от фронтенда.

**Параметры запроса:**
```json
{
  "transaction": {
    "boc": "base64_encoded_transaction_data"
  },
  "payment_id": "payment_1234567890_abc123def",
  "user_id": "telegram_user_id",
  "price": 1.99,
  "currency": "TON",
  "amount": "0.80",
  "status": "pending|confirmed",
  "wallet_address": "UQAbc123...",
  "timestamp": 1234567890
}
```

**Ответ:**
```json
{
  "status": "success",
  "payment_id": "payment_1234567890_abc123def",
  "message": "Payment notification received"
}
```

#### `/api/ton-transaction-status` (POST)
Проверяет статус транзакции в блокчейне TON.

**Параметры запроса:**
```json
{
  "transaction_hash": "base64_encoded_boc",
  "user_id": "telegram_user_id"
}
```

**Ответ:**
```json
{
  "status": "pending|confirmed|failed",
  "transaction_hash": "abc123...",
  "block_id": "12345",
  "timestamp": 1234567890,
  "amount": "800000000",
  "fee": "1000000"
}
```

### 3. Система мониторинга транзакций

#### Компоненты:
1. **Transaction Monitor** - сервис для мониторинга блокчейна TON
2. **Payment Processor** - обработка подтвержденных платежей
3. **Webhook Handler** - обработка уведомлений от TON API

#### Алгоритм работы:
1. Пользователь инициирует платеж через TON Connect
2. Фронтенд отправляет транзакцию в блокчейн
3. Получаем BOC (Bag of Cells) транзакции
4. Сохраняем транзакцию со статусом "pending"
5. Мониторим блокчейн каждые 3 секунды
6. При подтверждении обновляем статус на "confirmed"
7. Активируем подписку пользователя

## Реализация на сервере

### 1. База данных

```sql
-- Таблица для хранения TON транзакций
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
    block_id BIGINT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    confirmed_at TIMESTAMP,
    INDEX idx_payment_id (payment_id),
    INDEX idx_user_id (user_id),
    INDEX idx_status (status)
);
```

### 2. TON API Integration

```javascript
// Пример интеграции с TON API
const TonApi = require('@ton/ton');

class TonTransactionMonitor {
    constructor(apiKey) {
        this.client = new TonApi.TonApiClient({
            baseUrl: 'https://tonapi.io',
            apiKey: apiKey
        });
    }

    async checkTransaction(boc) {
        try {
            // Декодируем BOC
            const cell = Cell.fromBoc(Buffer.from(boc, 'base64'))[0];
            const hash = cell.hash().toString('hex');
            
            // Проверяем статус в блокчейне
            const transaction = await this.client.blockchain.getTransaction(hash);
            
            if (transaction.success) {
                return {
                    status: 'confirmed',
                    hash: hash,
                    block_id: transaction.block,
                    timestamp: transaction.now,
                    amount: transaction.in_msg?.value || '0',
                    fee: transaction.total_fees
                };
            } else {
                return {
                    status: 'pending',
                    hash: hash
                };
            }
        } catch (error) {
            if (error.code === 404) {
                return { status: 'pending' };
            }
            throw error;
        }
    }
}
```

### 3. Webhook обработчик

```javascript
// Express.js обработчик для TON платежей
app.post('/api/ton-payment', async (req, res) => {
    try {
        const {
            transaction,
            payment_id,
            user_id,
            price,
            currency,
            amount,
            status,
            wallet_address,
            timestamp
        } = req.body;

        // Сохраняем транзакцию в базу данных
        const tonTransaction = await db.query(`
            INSERT INTO ton_transactions 
            (payment_id, user_id, transaction_hash, wallet_address, 
             amount_ton, amount_usd, status, boc_data, created_at)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NOW())
            ON CONFLICT (payment_id) 
            DO UPDATE SET 
                status = EXCLUDED.status,
                confirmed_at = CASE WHEN EXCLUDED.status = 'confirmed' THEN NOW() ELSE confirmed_at END
            RETURNING *
        `, [
            payment_id,
            user_id,
            transaction.boc,
            wallet_address,
            parseFloat(amount),
            parseFloat(price),
            status,
            transaction.boc
        ]);

        // Если транзакция подтверждена, активируем подписку
        if (status === 'confirmed') {
            await activateUserSubscription(user_id, price);
        }

        res.json({
            status: 'success',
            payment_id: payment_id,
            message: 'Payment notification received'
        });

    } catch (error) {
        console.error('TON payment error:', error);
        res.status(500).json({
            status: 'error',
            message: 'Failed to process payment notification'
        });
    }
});

// Обработчик проверки статуса транзакции
app.post('/api/ton-transaction-status', async (req, res) => {
    try {
        const { transaction_hash, user_id } = req.body;
        
        const monitor = new TonTransactionMonitor(process.env.TON_API_KEY);
        const result = await monitor.checkTransaction(transaction_hash);
        
        // Обновляем статус в базе данных
        if (result.status === 'confirmed') {
            await db.query(`
                UPDATE ton_transactions 
                SET status = 'confirmed', confirmed_at = NOW(), block_id = $1
                WHERE transaction_hash = $2 AND user_id = $3
            `, [result.block_id, result.hash, user_id]);
            
            // Активируем подписку
            const transaction = await db.query(`
                SELECT * FROM ton_transactions 
                WHERE transaction_hash = $1 AND user_id = $2
            `, [result.hash, user_id]);
            
            if (transaction.rows.length > 0) {
                await activateUserSubscription(user_id, transaction.rows[0].amount_usd);
            }
        }
        
        res.json(result);
        
    } catch (error) {
        console.error('Transaction status check error:', error);
        res.status(500).json({
            status: 'error',
            message: 'Failed to check transaction status'
        });
    }
});
```

### 4. Активация подписки

```javascript
async function activateUserSubscription(userId, amountUsd) {
    try {
        // Определяем тип подписки по сумме
        let subscriptionType = 'basic';
        let durationDays = 30;
        
        if (amountUsd >= 1.99) {
            subscriptionType = 'premium';
            durationDays = 30;
        }
        
        // Обновляем подписку пользователя
        await db.query(`
            INSERT INTO user_subscriptions 
            (user_id, subscription_type, start_date, end_date, payment_method, amount_paid)
            VALUES ($1, $2, NOW(), NOW() + INTERVAL '${durationDays} days', 'ton', $3)
            ON CONFLICT (user_id) 
            DO UPDATE SET 
                subscription_type = EXCLUDED.subscription_type,
                end_date = GREATEST(COALESCE(user_subscriptions.end_date, NOW()), NOW()) + INTERVAL '${durationDays} days',
                payment_method = EXCLUDED.payment_method,
                amount_paid = user_subscriptions.amount_paid + EXCLUDED.amount_paid,
                updated_at = NOW()
        `, [userId, subscriptionType, amountUsd]);
        
        console.log(`Subscription activated for user ${userId}: ${subscriptionType} for ${durationDays} days`);
        
    } catch (error) {
        console.error('Failed to activate subscription:', error);
        throw error;
    }
}
```

## Мониторинг и логирование

### 1. Логирование событий

```javascript
// Логирование всех TON транзакций
const logTonTransaction = async (event, data) => {
    await db.query(`
        INSERT INTO ton_payment_logs 
        (event_type, user_id, payment_id, transaction_hash, data, created_at)
        VALUES ($1, $2, $3, $4, $5, NOW())
    `, [event, data.user_id, data.payment_id, data.transaction_hash, JSON.stringify(data)]);
};
```

### 2. Метрики и мониторинг

- Количество успешных TON платежей
- Среднее время подтверждения транзакций
- Процент неуспешных транзакций
- Мониторинг баланса получающего кошелька

## Безопасность

### 1. Валидация транзакций

```javascript
// Проверка подлинности TON транзакции
const validateTonTransaction = async (boc, expectedAmount, recipientAddress) => {
    try {
        const cell = Cell.fromBoc(Buffer.from(boc, 'base64'))[0];
        const transaction = parseTransaction(cell);
        
        // Проверяем получателя
        if (transaction.recipient !== recipientAddress) {
            throw new Error('Invalid recipient address');
        }
        
        // Проверяем сумму (с учетом комиссий)
        const receivedAmount = parseInt(transaction.amount);
        const expectedAmountNano = parseInt(expectedAmount * 1000000000);
        
        if (receivedAmount < expectedAmountNano * 0.95) { // 5% tolerance
            throw new Error('Insufficient payment amount');
        }
        
        return true;
    } catch (error) {
        console.error('Transaction validation failed:', error);
        return false;
    }
};
```

### 2. Защита от дублирования

- Уникальные payment_id для каждой транзакции
- Проверка дублирования по transaction_hash
- Идемпотентность API endpoints

## Обработка ошибок

### 1. Retry механизм

```javascript
const retryTonApiCall = async (fn, maxRetries = 3) => {
    for (let i = 0; i < maxRetries; i++) {
        try {
            return await fn();
        } catch (error) {
            if (i === maxRetries - 1) throw error;
            await new Promise(resolve => setTimeout(resolve, 1000 * Math.pow(2, i)));
        }
    }
};
```

### 2. Fallback стратегии

- Альтернативные TON API endpoints
- Локальное кэширование статусов транзакций
- Ручная проверка через TON Explorer

## Развертывание

### 1. Переменные окружения

```bash
# TON API Configuration
TON_API_KEY=your_ton_api_key
TON_RECIPIENT_ADDRESS=UQyour_ton_wallet_address_here
TON_NETWORK=mainnet # или testnet

# Database
DATABASE_URL=postgresql://user:password@localhost/database

# Мониторинг
SENTRY_DSN=your_sentry_dsn
```

### 2. Docker конфигурация

```dockerfile
# Добавить в Dockerfile
RUN npm install @ton/ton @ton/crypto
```

## Тестирование

### 1. Unit тесты

```javascript
// Тест валидации TON транзакции
describe('TON Transaction Validation', () => {
    it('should validate correct TON transaction', async () => {
        const validBoc = 'base64_encoded_valid_transaction';
        const result = await validateTonTransaction(validBoc, 0.8, recipientAddress);
        expect(result).toBe(true);
    });
});
```

### 2. Integration тесты

- Тестирование с TON testnet
- Мокирование TON API ответов
- End-to-end тестирование платежного процесса

## Заключение

Система уведомлений о TON платежах обеспечивает:

1. **Надежность** - множественные проверки и retry механизмы
2. **Безопасность** - валидация транзакций и защита от дублирования
3. **Масштабируемость** - асинхронная обработка и очереди
4. **Мониторинг** - полное логирование и метрики
5. **Отказоустойчивость** - fallback стратегии и обработка ошибок

Эта архитектура позволяет надежно получать уведомления об успешных TON платежах и автоматически активировать подписки пользователей. 
