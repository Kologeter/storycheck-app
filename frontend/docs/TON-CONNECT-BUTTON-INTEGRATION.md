# Интеграция TonConnectButtonComponent в форму оплаты TON

## Выполненные изменения

### 1. Обновлен компонент TonConnectPaymentForm

**Файл:** `src/components/TonConnectPaymentForm.jsx`

#### Добавленные изменения:
- **Импорт:** Добавлен импорт компонента `TonConnectButtonComponent`
- **Улучшена UI логика:** Заменена простая кнопка "Connect TON Wallet" на полноценный компонент `TonConnectButtonComponent`
- **Обновлена структура:** Кнопка подключения теперь находится в отдельном блоке с пояснительным текстом

#### До изменений:
```jsx
<div style={{ 
    textAlign: 'center', 
    marginBottom: '16px',
    padding: '12px',
    backgroundColor: 'var(--tg-theme-bg-color)',
    borderRadius: '8px',
    border: '1px dashed var(--tg-theme-hint-color)'
}}>
    <p style={{ color: 'var(--tg-theme-hint-color)', margin: '0', fontSize: '14px' }}>
        {t('tonconnect.walletRequired')}
    </p>
</div>
```

#### После изменений:
```jsx
<div style={{ 
    textAlign: 'center', 
    marginBottom: '16px',
    padding: '16px',
    backgroundColor: 'var(--tg-theme-bg-color)',
    borderRadius: '8px',
    border: '1px dashed var(--tg-theme-hint-color)'
}}>
    <p style={{ color: 'var(--tg-theme-hint-color)', margin: '0 0 12px 0', fontSize: '14px' }}>
        {t('tonconnect.walletRequired')}
    </p>
    <TonConnectButtonComponent />
</div>
```

### 2. Обновлена логика кнопки оплаты

- **Изменен текст:** При отсутствии подключенного кошелька кнопка показывает `t('tonconnect.connectFirst')` вместо `t('tonconnect.connectWallet')`
- **Улучшена UX:** Теперь есть четкое разделение между кнопкой подключения и кнопкой оплаты

### 3. Добавлены новые переводы

**Новый ключ:** `tonconnect.connectFirst`

#### Переводы для всех языков:
- **EN:** "Connect wallet first"
- **RU:** "Сначала подключите кошелек"
- **ES:** "Conecta la billetera primero"
- **IT:** "Connetti prima il portafoglio"
- **AR:** "اربط المحفظة أولاً"

### 4. Файлы переводов обновлены:
- `src/locales/translationEN.json`
- `src/locales/translationRU.json`
- `src/locales/translationES.json`
- `src/locales/translationIT.json`
- `src/locales/translationAR.json`

## Результат

Теперь в форме оплаты TON:

1. **Когда кошелек НЕ подключен:**
   - Отображается пояснительный текст "Please connect your TON wallet first"
   - Отображается полноценная кнопка `TonConnectButtonComponent` для подключения кошелька
   - Основная кнопка оплаты неактивна и показывает "Connect wallet first"

2. **Когда кошелек подключен:**
   - Отображается информация о подключенном кошельке
   - Основная кнопка оплаты активна и показывает "💎 Pay with TON"

## Улучшения UX

- ✅ Четкое разделение действий (подключение vs оплата)
- ✅ Использование стандартного TON Connect UI компонента
- ✅ Локализация для всех поддерживаемых языков
- ✅ Улучшенная визуальная структура интерфейса
- ✅ Соответствие стандартам TON Connect
