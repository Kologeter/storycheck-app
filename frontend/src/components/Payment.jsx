import React, { useEffect, useState, useRef, useCallback } from 'react';
import { Helmet } from 'react-helmet-async';
import { useTranslation } from 'react-i18next';
import { Button, Card, message } from 'antd';

// Утилиты
import logger from '../utils/logger';
import { apiFetch } from '../utils/api';

function Payment() {
  const { t } = useTranslation();
  const [isScriptLoaded, setIsScriptLoaded] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [subscriptionPrices, setSubscriptionPrices] = useState(null);

  // Добавляем защиту от повторных запросов
  const [isFetchingPrices, setIsFetchingPrices] = useState(false);
  const lastPricesFetch = useRef(0);
  const PRICES_FETCH_COOLDOWN = 10000; // 10 секунд между загрузками цен

  // Функция для определения региона СНГ
  const isCISRegion = (countryCode) => {
    const cisCountries = ['RU', 'BY', 'KZ', 'KG', 'UZ', 'TJ', 'TM', 'AM', 'AZ', 'GE', 'MD'];
    return cisCountries.includes(countryCode);
  };

  // Функция для форматирования цены с валютой
  const formatPrice = useCallback((price, currency) => {
    const currencySymbols = {
      RUB: '₽',
      USD: '$',
      EUR: '€',
      SAR: ' ريال',
      GBP: '£',
    };

    const symbol = currencySymbols[currency] || currency;

    // Для арабских риалов символ идет после цены
    if (currency === 'SAR') {
      return `${price}${symbol}`;
    }

    // Для доллара и евро символ идет перед ценой
    if (currency === 'USD' || currency === 'EUR' || currency === 'GBP') {
      return `${symbol}${price}`;
    }

    // Для рублей символ идет после цены
    return `${price}${symbol}`;
  }, []);

  // Функция для конвертации валют в поддерживаемые Robokassa (RUB, USD, EUR)
  const convertCurrencyForRobokassa = (price, currency, country) => {
    // Валидация входных параметров
    if (!price || price <= 0) {
      logger.warn('⚠️ Некорректная цена для конвертации:', price);
      return { price: 99, currency: 'RUB' }; // Возвращаем дефолтные значения
    }

    if (!currency) {
      logger.warn('⚠️ Отсутствует валюта для конвертации');
      return { price, currency: 'RUB' };
    }

    // Определяем какую валюту должна использовать Robokassa для данной страны
    const getRobokassaCurrency = (country, originalCurrency) => {
      // Европейские страны - EUR
      const europeanCountries = [
        'DE',
        'FR',
        'IT',
        'ES',
        'NL',
        'BE',
        'AT',
        'PT',
        'IE',
        'GR',
        'FI',
        'LU',
        'CY',
        'MT',
        'SI',
        'SK',
        'EE',
        'LV',
        'LT',
      ];

      if (country === 'RU' || country === 'BY' || country === 'KZ') {
        return 'RUB';
      } else if (europeanCountries.includes(country)) {
        return 'EUR';
      } else {
        return 'USD';
      }
    };

    const robokassaCurrency = getRobokassaCurrency(country, currency);

    // Если валюта уже подходящая для Robokassa, возвращаем как есть
    if (currency === robokassaCurrency) {
      return { price: Math.round(price * 100) / 100, currency };
    }

    // Курсы конвертации (примерные, в реальном приложении лучше получать актуальные курсы)
    const exchangeRates = {
      // К USD
      SAR_USD: 0.27, // 1 SAR = 0.27 USD
      RUB_USD: 0.011, // 1 RUB = 0.011 USD
      EUR_USD: 1.08, // 1 EUR = 1.08 USD

      // К EUR
      USD_EUR: 0.92, // 1 USD = 0.92 EUR
      SAR_EUR: 0.25, // 1 SAR = 0.25 EUR
      RUB_EUR: 0.01, // 1 RUB = 0.010 EUR

      // К RUB
      USD_RUB: 95, // 1 USD = 95 RUB
      EUR_RUB: 103, // 1 EUR = 103 RUB
      SAR_RUB: 25, // 1 SAR = 25 RUB
    };

    const conversionKey = `${currency}_${robokassaCurrency}`;
    const rate = exchangeRates[conversionKey];

    if (rate) {
      const convertedPrice = Math.round(price * rate * 100) / 100; // округляем до 2 знаков
      logger.log(
        `💱 Конвертация для Robokassa в Payment.jsx: ${price} ${currency} → ${convertedPrice} ${robokassaCurrency} (курс: ${rate})`
      );
      return { price: convertedPrice, currency: robokassaCurrency };
    } else {
      // Если курс не найден, используем RUB по умолчанию для максимальной совместимости
      logger.warn(`⚠️ Курс конвертации ${conversionKey} не найден, используем RUB с базовой ценой`);
      return { price: 99, currency: 'RUB' }; // Безопасное значение по умолчанию
    }
  };

  // Функция для получения цен с бэкенда
  const fetchSubscriptionPrices = useCallback(
    async (force = false) => {
      // Проверяем кулдаун, если не принудительная загрузка
      const now = Date.now();
      if (!force && now - lastPricesFetch.current < PRICES_FETCH_COOLDOWN) {
        logger.log('💰 Payment.jsx: Пропускаем загрузку цен (кулдаун)');
        return;
      }

      if (isFetchingPrices) {
        logger.log('💰 Payment.jsx: Загрузка цен уже выполняется');
        return;
      }

      setIsFetchingPrices(true);
      lastPricesFetch.current = now;

      try {
        // Получаем user_id из Telegram WebApp
        let userId = 2992; // значение по умолчанию
        if (
          window.Telegram &&
          window.Telegram.WebApp &&
          window.Telegram.WebApp.initDataUnsafe &&
          window.Telegram.WebApp.initDataUnsafe.user
        ) {
          userId = window.Telegram.WebApp.initDataUnsafe.user.id;
        }

        logger.log('💰 Payment.jsx: Загружаем цены для пользователя:', userId);

        const response = await apiFetch(`/api/subscription/price/user?t=${Date.now()}`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({ user_id: userId }),
        });

        if (response.ok) {
          const priceData = await response.json();
          logger.log('💰 Получен ответ с ценой в Payment.jsx:', priceData);
          setSubscriptionPrices(priceData);
        } else {
          logger.error('❌ Failed to fetch subscription prices in Payment.jsx');
          setSubscriptionPrices(null);
        }
      } catch (error) {
        logger.error('❌ Error fetching subscription prices in Payment.jsx:', error);
        setSubscriptionPrices(null);
      } finally {
        setIsFetchingPrices(false);
      }
    },
    [isFetchingPrices]
  );

  // Dynamically load Robokassa iFrame script
  useEffect(() => {
    if (window.Robokassa) {
      logger.log('✅ Robokassa скрипт уже загружен в Payment.jsx');
      setIsScriptLoaded(true);
      return;
    }

    logger.log('🏦 Загружаем Robokassa скрипт в Payment.jsx...');
    const script = document.createElement('script');
    script.src = 'https://auth.robokassa.ru/Merchant/bundle/robokassa_iframe.js';
    script.async = true;
    script.onload = () => {
      logger.log('✅ Robokassa скрипт загружен в Payment.jsx');
      setIsScriptLoaded(true);
    };
    script.onerror = () => {
      logger.error('❌ Ошибка загрузки Robokassa скрипта в Payment.jsx');
      setIsScriptLoaded(false);
    };
    document.body.appendChild(script);

    return () => {
      try {
        if (script && script.parentNode) {
          script.parentNode.removeChild(script);
          logger.log('🗑️ Robokassa скрипт удален из Payment.jsx');
        }
      } catch (error) {
        logger.warn('⚠️ Не удалось удалить Robokassa скрипт в Payment.jsx:', error);
      }
    };
  }, []);

  // Загружаем цены при инициализации (ТОЛЬКО ОДИН РАЗ)
  useEffect(() => {
    fetchSubscriptionPrices(true); // Принудительно при первой загрузке
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []); // Убираем fetchSubscriptionPrices из зависимостей!

  const handlePaymentClick = async () => {
    if (!isScriptLoaded) return;
    setIsLoading(true);
    try {
      // Получаем данные Telegram WebApp или дефолтные значения
      let userId = 2992;
      let languageCode = 'en';
      if (
        window.Telegram &&
        window.Telegram.WebApp &&
        window.Telegram.WebApp.initDataUnsafe &&
        window.Telegram.WebApp.initDataUnsafe.user
      ) {
        userId = window.Telegram.WebApp.initDataUnsafe.user.id;
        languageCode = window.Telegram.WebApp.initDataUnsafe.user.language_code;
      }

      // Получаем параметры для Robokassa с бэкенда
      // Передаем цену и данные о локации, полученные из fetchSubscriptionPrices
      let finalPrice = subscriptionPrices ? subscriptionPrices.price : 99; // Устанавливаем дефолтную цену
      let finalCurrency = subscriptionPrices ? subscriptionPrices.currency : 'RUB'; // Дефолтная валюта

      // Конвертируем валюту для Robokassa (поддерживает только RUB, USD, EUR)
      if (
        subscriptionPrices &&
        subscriptionPrices.price &&
        subscriptionPrices.currency &&
        subscriptionPrices.country
      ) {
        const converted = convertCurrencyForRobokassa(
          subscriptionPrices.price,
          subscriptionPrices.currency,
          subscriptionPrices.country
        );
        finalPrice = converted.price;
        finalCurrency = converted.currency;
        logger.log(`🏦 Для Robokassa в Payment.jsx используем: ${finalPrice} ${finalCurrency}`);
      }

      // Валидация параметров перед отправкой
      if (!finalPrice || finalPrice <= 0) {
        logger.error('❌ Некорректная цена для Robokassa:', finalPrice);
        throw new Error('Некорректная сумма платежа');
      }

      if (!['RUB', 'USD', 'EUR'].includes(finalCurrency)) {
        logger.error('❌ Неподдерживаемая валюта для Robokassa:', finalCurrency);
        finalCurrency = 'RUB'; // Принудительно устанавливаем RUB
        logger.log('🔄 Переключаемся на RUB для совместимости с Robokassa');
      }

      // Обрезаем описание до допустимой длины (максимум 100 символов для Robokassa)
      let description = subscriptionPrices
        ? subscriptionPrices.description
        : t('payment.description');
      if (description && description.length > 100) {
        description = description.substring(0, 97) + '...';
        logger.log('✂️ Обрезали описание до 100 символов для Robokassa');
      }

      const paymentRequestData = {
        user_id: userId,
        description: description || 'Premium subscription',
        // Передаем сконвертированную цену для Robokassa
        price: Math.round(finalPrice * 100) / 100, // Округляем до 2 знаков
        currency: finalCurrency,
        country: subscriptionPrices ? subscriptionPrices.country : 'RU',
        language: subscriptionPrices ? subscriptionPrices.language : languageCode,
        // Дополнительно передаем оригинальные данные для логирования
        original_price: subscriptionPrices ? subscriptionPrices.price : null,
        original_currency: subscriptionPrices ? subscriptionPrices.currency : null,
      };

      // Устанавливаем WebSocket соединение для отслеживания статуса оплаты
      const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const wsHost =
        window.location.hostname === 'localhost' ? 'localhost:3000' : window.location.host;
      const ws = new WebSocket(`${wsProtocol}//${wsHost}/api/payment/status`);

      // Таймаут для закрытия WebSocket если платеж не завершился
      const wsTimeout = setTimeout(() => {
        if (ws.readyState === WebSocket.OPEN) {
          logger.warn('⏰ WebSocket таймаут в Payment.jsx, закрываем соединение');
          ws.close();
          setIsLoading(false);
        }
      }, 300000); // 5 минут

      ws.onopen = () => {
        logger.log('🔌 WebSocket соединение установлено в Payment.jsx');
        // Отправляем идентификатор пользователя для отслеживания его платежей
        ws.send(
          JSON.stringify({
            user_id: userId,
            payment_method: 'robokassa',
            timestamp: Date.now(),
          })
        );
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          logger.log('📨 WebSocket сообщение получено в Payment.jsx:', data);

          if (data.status === 'success') {
            // Платеж успешно завершен
            logger.log('✅ Платеж успешен в Payment.jsx!', data.message);
            clearTimeout(wsTimeout);
            setIsLoading(false);
            message.success('Платеж успешно завершен!');
            ws.close();
            // Перенаправляем на страницу успешной оплаты
            window.location.href = '/success';
          } else if (data.status === 'failed') {
            logger.error('❌ Платеж отклонен в Payment.jsx:', data.message);
            clearTimeout(wsTimeout);
            setIsLoading(false);
            message.error(data.message || 'Платеж отклонен');
            ws.close();
          } else if (data.status === 'pending') {
            logger.log('⏳ Платеж в обработке в Payment.jsx:', data.message);
            // Не закрываем соединение, ждем финального статуса
          }
        } catch (error) {
          logger.error('❌ Ошибка парсинга WebSocket сообщения в Payment.jsx:', error);
        }
      };

      ws.onerror = (error) => {
        logger.error('❌ WebSocket ошибка в Payment.jsx:', error);
        clearTimeout(wsTimeout);
        setIsLoading(false);
      };

      ws.onclose = (event) => {
        logger.log('🔌 WebSocket соединение закрыто в Payment.jsx, код:', event.code);
        clearTimeout(wsTimeout);
        if (isLoading) {
          setIsLoading(false);
        }
      };

      // Логируем финальные параметры для отладки
      logger.log('🏦 Финальные параметры для Robokassa в Payment.jsx:', paymentRequestData);

      // Запускаем диагностику параметров
      diagnoseRobokassaIssues(paymentRequestData, subscriptionPrices);

      const response = await apiFetch('/api/payment/robokassa/create', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(paymentRequestData),
      });

      if (!response.ok) {
        const errorData = await response.json();
        logger.error('❌ Ошибка от бэкенда при создании параметров Robokassa:', errorData);
        throw new Error(errorData.message || 'Не удалось создать параметры для оплаты.');
      }

      const data = await response.json();
      logger.log('🏦 Получены параметры Robokassa в Payment.jsx:', data);

      // Ожидаем, что бэкенд вернёт все нужные параметры для Robokassa.StartPayment
      if (window.Robokassa && typeof window.Robokassa.StartPayment === 'function') {
        logger.log('🚀 Запускаем Robokassa платеж из Payment.jsx с данными:', data);

        // Дополнительная валидация параметров от бэкенда
        if (!data.MerchantLogin || !data.OutSum || !data.InvId || !data.SignatureValue) {
          logger.error('❌ Отсутствуют обязательные параметры от бэкенда:', data);
          throw new Error('Получены некорректные параметры для оплаты');
        }

        window.Robokassa.StartPayment(data);
      } else {
        logger.error('❌ Robokassa iFrame скрипт не загружен в Payment.jsx');
        throw new Error('Система оплаты временно недоступна. Попробуйте обновить страницу.');
      }
    } catch (error) {
      logger.error('❌ Ошибка в процессе оплаты в Payment.jsx:', error.message);
      setIsLoading(false);

      // Специальная обработка для известных ошибок Robokassa
      let errorMessage = error.message || 'Произошла ошибка при создании платежа';

      if (error.message && error.message.includes('31')) {
        errorMessage = 'Оплата временно недоступна. Проверьте настройки платежной системы.';
      } else if (error.message && error.message.includes('параметры')) {
        errorMessage = 'Ошибка в параметрах платежа. Попробуйте обновить страницу.';
      } else if (error.message && error.message.includes('недоступна')) {
        errorMessage = 'Платежная система временно недоступна. Попробуйте позже.';
      }

      message.error(errorMessage);
    }
  };

  // Функция для диагностики проблем с Robokassa
  const diagnoseRobokassaIssues = (paymentData, subscriptionPrices) => {
    logger.log('🔍 Диагностика параметров для Robokassa:');

    const issues = [];

    // Проверяем основные параметры
    if (!paymentData.price || paymentData.price <= 0) {
      issues.push('❌ Некорректная цена: ' + paymentData.price);
    }

    if (!paymentData.currency || !['RUB', 'USD', 'EUR'].includes(paymentData.currency)) {
      issues.push('❌ Неподдерживаемая валюта: ' + paymentData.currency);
    }

    if (!paymentData.description || paymentData.description.length > 100) {
      issues.push('❌ Проблема с описанием: длина ' + (paymentData.description?.length || 0));
    }

    if (!paymentData.user_id) {
      issues.push('❌ Отсутствует user_id');
    }

    // Проверяем данные о ценах
    if (!subscriptionPrices) {
      issues.push('⚠️ Цены не загружены с сервера');
    }

    if (issues.length > 0) {
      logger.warn('🚨 Найдены проблемы с параметрами:');
      issues.forEach((issue) => logger.warn(issue));
    } else {
      logger.log('✅ Все параметры выглядят корректно');
    }

    return issues;
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        backgroundColor: 'var(--tg-theme-bg-color)',
        padding: '20px',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      <Helmet>
        <title>Оплата Premium подписки | Story Check</title>
        <meta name="description" content="Оплата Premium подписки для Story Check" />
        <meta name="robots" content="noindex, nofollow" />
        <link rel="canonical" href="https://example.com/payment" />
      </Helmet>

      <Card
        style={{
          width: '100%',
          maxWidth: '400px',
          backgroundColor: 'var(--tg-theme-secondary-bg-color)',
          border: '1px solid var(--tg-theme-hint-color)',
        }}
      >
        {/* Заголовок */}
        <div style={{ textAlign: 'center', marginBottom: '24px' }}>
          <h1
            style={{
              color: 'var(--tg-theme-text-color)',
              margin: '0 0 8px 0',
              fontSize: '24px',
              fontWeight: 'bold',
            }}
          >
            🔥 Premium подписка
          </h1>
          <p
            style={{
              color: 'var(--tg-theme-hint-color)',
              margin: '0',
              fontSize: '14px',
            }}
          >
            Мгновенный доступ ко всем функциям
          </p>
        </div>

        {/* Преимущества */}
        <div style={{ marginBottom: '24px' }}>
          <div style={{ display: 'grid', gap: '12px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <span style={{ fontSize: '20px' }}>🔔</span>
              <span style={{ color: 'var(--tg-theme-text-color)', fontSize: '14px' }}>
                Уведомления о новых историях
              </span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <span style={{ fontSize: '20px' }}>👻</span>
              <span style={{ color: 'var(--tg-theme-text-color)', fontSize: '14px' }}>
                100% анонимный просмотр
              </span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <span style={{ fontSize: '20px' }}>💾</span>
              <span style={{ color: 'var(--tg-theme-text-color)', fontSize: '14px' }}>
                Скачивание историй в HD
              </span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <span style={{ fontSize: '20px' }}>🎯</span>
              <span style={{ color: 'var(--tg-theme-text-color)', fontSize: '14px' }}>
                Приоритетная поддержка
              </span>
            </div>
          </div>
        </div>

        {/* Цена */}
        <div style={{ textAlign: 'center', marginBottom: '24px' }}>
          {subscriptionPrices ? (
            <div>
              <div
                style={{
                  textDecoration: 'line-through',
                  color: 'var(--tg-theme-hint-color)',
                  fontSize: '16px',
                }}
              >
                {formatPrice(
                  Math.round(subscriptionPrices.price * 1.5),
                  subscriptionPrices.currency
                )}
              </div>
              <div
                style={{
                  color: 'var(--tg-theme-text-color)',
                  fontSize: '28px',
                  fontWeight: 'bold',
                  lineHeight: '1',
                }}
              >
                {formatPrice(subscriptionPrices.price, subscriptionPrices.currency)}
              </div>
              <div
                style={{
                  color: 'var(--tg-theme-hint-color)',
                  fontSize: '14px',
                  marginTop: '4px',
                }}
              >
                за месяц
              </div>
              <div
                style={{
                  color: 'var(--tg-theme-button-color)',
                  fontSize: '12px',
                  fontWeight: 'bold',
                  marginTop: '4px',
                }}
              >
                🔥 Скидка 33% только сегодня!
              </div>
            </div>
          ) : (
            <div style={{ color: 'var(--tg-theme-hint-color)' }}>Загрузка цены...</div>
          )}
        </div>

        {/* Способ оплаты */}
        <div style={{ marginBottom: '24px' }}>
          {subscriptionPrices &&
          subscriptionPrices.country &&
          isCISRegion(subscriptionPrices.country) ? (
            // Показываем Robokassa для СНГ стран
            <div
              style={{
                backgroundColor: 'var(--tg-theme-bg-color)',
                padding: '16px',
                borderRadius: '8px',
                textAlign: 'center',
              }}
            >
              <div style={{ fontSize: '48px', marginBottom: '12px' }}>🏦</div>
              <div
                style={{
                  color: 'var(--tg-theme-text-color)',
                  fontSize: '16px',
                  fontWeight: 'bold',
                  marginBottom: '8px',
                }}
              >
                Robokassa
              </div>
              <div
                style={{
                  color: 'var(--tg-theme-hint-color)',
                  fontSize: '12px',
                  marginBottom: '12px',
                }}
              >
                Российские карты и платежные системы
              </div>
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'center',
                  gap: '8px',
                  flexWrap: 'wrap',
                  fontSize: '12px',
                  color: 'var(--tg-theme-hint-color)',
                }}
              >
                <span>💳 Мир</span>
                <span>💳 Visa</span>
                <span>💳 MasterCard</span>
                <span>🏦 СБП</span>
                <span>💰 ЮMoney</span>
              </div>
            </div>
          ) : (
            // Показываем альтернативу для других стран
            <div
              style={{
                backgroundColor: 'var(--tg-theme-bg-color)',
                padding: '16px',
                borderRadius: '8px',
                textAlign: 'center',
              }}
            >
              <div style={{ fontSize: '48px', marginBottom: '12px' }}>💳</div>
              <div
                style={{
                  color: 'var(--tg-theme-text-color)',
                  fontSize: '16px',
                  fontWeight: 'bold',
                  marginBottom: '8px',
                }}
              >
                Международные карты
              </div>
              <div
                style={{
                  color: 'var(--tg-theme-hint-color)',
                  fontSize: '12px',
                  marginBottom: '12px',
                }}
              >
                Безопасная оплата картой
              </div>
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'center',
                  gap: '8px',
                  flexWrap: 'wrap',
                  fontSize: '12px',
                  color: 'var(--tg-theme-hint-color)',
                }}
              >
                <span>💳 Visa</span>
                <span>💳 MasterCard</span>
                <span>💳 American Express</span>
                <span>🏦 Bank Transfer</span>
              </div>
            </div>
          )}
        </div>

        {/* Кнопка оплаты */}
        {subscriptionPrices &&
        subscriptionPrices.country &&
        isCISRegion(subscriptionPrices.country) ? (
          // Кнопка Robokassa для СНГ стран
          <div>
            <Button
              type="primary"
              onClick={handlePaymentClick}
              size="large"
              block
              disabled={!isScriptLoaded || isLoading || !subscriptionPrices}
              loading={isLoading}
              style={{
                height: '50px',
                fontSize: '18px',
                fontWeight: 'bold',
                backgroundColor: 'var(--tg-theme-button-color)',
                borderColor: 'var(--tg-theme-button-color)',
                color: 'var(--tg-theme-button-text-color)',
                marginBottom: '12px',
              }}
            >
              {isLoading
                ? '⏳ Обработка платежа...'
                : subscriptionPrices
                  ? `🚀 Оплатить ${formatPrice(subscriptionPrices.price, subscriptionPrices.currency)}`
                  : '💳 Оплатить Premium'}
            </Button>

            {/* Кнопка обновления цен */}
            <Button
              type="default"
              onClick={() => fetchSubscriptionPrices(true)}
              size="small"
              block
              disabled={isFetchingPrices}
              loading={isFetchingPrices}
              style={{
                height: '35px',
                fontSize: '12px',
                backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                borderColor: 'var(--tg-theme-hint-color)',
                color: 'var(--tg-theme-hint-color)',
                marginBottom: '16px',
              }}
            >
              {isFetchingPrices ? '🔄 Обновление...' : '🔄 Обновить цены'}
            </Button>
          </div>
        ) : (
          // Альтернативная кнопка для других стран
          <div style={{ marginBottom: '16px' }}>
            <Button
              type="primary"
              size="large"
              block
              disabled={true}
              style={{
                height: '50px',
                fontSize: '18px',
                fontWeight: 'bold',
                backgroundColor: 'var(--tg-theme-hint-color)',
                borderColor: 'var(--tg-theme-hint-color)',
                color: 'var(--tg-theme-button-text-color)',
                marginBottom: '12px',
              }}
            >
              🚧 Временно недоступно
            </Button>
            <div
              style={{
                textAlign: 'center',
                fontSize: '12px',
                color: 'var(--tg-theme-hint-color)',
                padding: '12px',
                backgroundColor: 'var(--tg-theme-bg-color)',
                borderRadius: '8px',
              }}
            >
              Для вашего региона используйте модальное окно подписки в главном приложении
            </div>
          </div>
        )}

        {/* Статус загрузки */}
        {subscriptionPrices &&
          subscriptionPrices.country &&
          isCISRegion(subscriptionPrices.country) &&
          !isScriptLoaded && (
            <div
              style={{
                textAlign: 'center',
                fontSize: '12px',
                color: 'var(--tg-theme-hint-color)',
                marginBottom: '16px',
              }}
            >
              ⏳ Загрузка системы оплаты Robokassa...
            </div>
          )}

        {/* Гарантии */}
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-around',
            padding: '12px',
            backgroundColor: 'var(--tg-theme-bg-color)',
            borderRadius: '8px',
          }}
        >
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontSize: '16px' }}>✅</div>
            <div
              style={{
                color: 'var(--tg-theme-text-color)',
                fontSize: '10px',
                fontWeight: 'bold',
              }}
            >
              Мгновенно
            </div>
          </div>
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontSize: '16px' }}>🔒</div>
            <div
              style={{
                color: 'var(--tg-theme-text-color)',
                fontSize: '10px',
                fontWeight: 'bold',
              }}
            >
              Безопасно
            </div>
          </div>
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontSize: '16px' }}>💸</div>
            <div
              style={{
                color: 'var(--tg-theme-text-color)',
                fontSize: '10px',
                fontWeight: 'bold',
              }}
            >
              Возврат 3 дня
            </div>
          </div>
        </div>
      </Card>
    </div>
  );
}

export default Payment;
