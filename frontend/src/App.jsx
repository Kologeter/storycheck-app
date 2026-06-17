import React, { useState, useEffect, useCallback, useRef } from 'react';
import { BrowserRouter as Router, Routes, Route, Link as RouterLink } from 'react-router-dom';
import { Layout, Button, Modal, Radio, Space, Card, Divider, message } from 'antd';
import { Helmet, HelmetProvider } from 'react-helmet-async';
import { TonConnectUIProvider } from '@tonconnect/ui-react';
import { useTranslation } from 'react-i18next';
import { trackPaymentStart, trackPaymentSuccess, trackPaymentError, trackLanguageChange, trackSubscriptionModalOpen, initTGAnalytics } from './utils/tgAnalytics';
import { BOT_URL, SITE_BASE } from './config';

// Компоненты
import Home from './components/Home';
import Contacts from './components/Contacts';
import Terms from './components/Terms';
import Privacy from './components/Privacy';
import Success from './components/Success';
import Payment from './components/Payment';
import Fail from './components/Fail';
import DynamicSEO from './components/DynamicSEO';
import TonConnectButtonComponent from './components/TonConnectButton';
import TonConnectPaymentForm from './components/TonConnectPaymentForm';
import TelegramStarsPaymentForm from './components/TelegramStarsPaymentForm';

// Стили
import './App.css';
import './i18n';

// Утилиты
import logger from './utils/logger';
import {
    formatPrice,
    getDiscountText,
    getBuyButtonText,
    isCISRegion,
    getRecommendedPaymentMethod,
    convertCurrencyForRobokassa,
} from './utils/pricing';

const { Header, Footer } = Layout;

function App() {
    const { t, i18n } = useTranslation();
    const [isSubscribeModalVisible, setIsSubscribeModalVisible] = useState(false);
    // const [isOfferModalVisible, setIsOfferModalVisible] = useState(false); // Commented out as not currently used
    const [isScriptLoaded, setIsScriptLoaded] = useState(false);
    const [isPaymentLoading, setIsPaymentLoading] = useState(false);
    const [subscriptionPrices, setSubscriptionPrices] = useState(null);
    const [isPricesLoading, setIsPricesLoading] = useState(false);
    const [isFetchingPrices, setIsFetchingPrices] = useState(false);
    const [userRegion, setUserRegion] = useState(null);
    const [selectedPaymentMethod, setSelectedPaymentMethod] = useState('auto');
    const lastPricesFetch = useRef(0);
    const PRICES_FETCH_COOLDOWN = 10000; // 10 секунд между загрузками цен

    /* 
     * Логика автоопределения языка:
     * 1. При загрузке приложения запрашиваем цену с бэкенда (по IP-адресу)
     * 2. Бэкенд возвращает не только цену, но и предпочтительный язык для данной страны
     * 3. Если пользователь ранее НЕ выбирал язык вручную (нет 'user-language' в localStorage),
     *    то автоматически переключаем язык приложения на тот, что вернул бэкенд
     * 4. Ручной выбор пользователя всегда имеет приоритет над автоопределением
     */

    // Функция для смены языка (ручной выбор пользователя)
    const changeLanguage = (lng) => {
        const previousLanguage = i18n.language;
        logger.log(`👆 Пользователь вручную выбрал язык: ${lng}`);
        
        // Отправляем событие смены языка в TG Analytics
        trackLanguageChange(previousLanguage, lng);
        
        i18n.changeLanguage(lng);
        // Сохраняем выбор пользователя в localStorage для приоритета над автоопределением по IP
        localStorage.setItem('user-language', lng);
        // Маркируем, что это ручной выбор пользователя
        localStorage.setItem('user-language-manual', 'true');
    };

    // Функция для получения цен на подписку (с автоматическим определением языка)
    const fetchSubscriptionPrices = useCallback(async (force = false) => {
        // Проверяем кулдаун, если не принудительная загрузка
        const now = Date.now();
        if (!force && now - lastPricesFetch.current < PRICES_FETCH_COOLDOWN) {
            logger.log('💰 Пропускаем загрузку цен (кулдаун)');
            return;
        }

        if (isFetchingPrices) {
            logger.log('💰 Загрузка цен уже выполняется');
            return;
        }

        setIsFetchingPrices(true);
        setIsPricesLoading(true);
        lastPricesFetch.current = now;

        try {
            // Получаем идентификатор пользователя из Telegram WebApp
            let userId = 2992; // дефолтное значение
            if (
                window.Telegram &&
                window.Telegram.WebApp &&
                window.Telegram.WebApp.initDataUnsafe &&
                window.Telegram.WebApp.initDataUnsafe.user
            ) {
                userId = window.Telegram.WebApp.initDataUnsafe.user.id;
            }
            
            logger.log('💰 Загружаем цены для пользователя:', userId);
            
            // Проверяем, является ли пользователь из Финляндии (особое предложение)
            const isFinlandUser = await checkIfFinlandIP();
            
            if (isFinlandUser) {
                logger.log('🇫🇮 Специальное предложение для финского IP');
                // Загружаем цены для финского пользователя
                const finlandResponse = await fetch(`/api/subscription/price/user?t=${Date.now()}`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({
                        user_id: userId,
                        force_country: 'FI' // Принудительно для Финляндии
                    }),
                });

                if (finlandResponse.ok) {
                    const finlandPriceData = await finlandResponse.json();
                    logger.log('🇫🇮 Цены для Финляндии:', finlandPriceData);
                    
                    const formattedPrices = {
                        user_id: userId, // нужен для TON-оплаты (иначе уходит undefined)
                        price: finlandPriceData.price,
                        currency: finlandPriceData.currency,
                        description: finlandPriceData.description,
                        language: finlandPriceData.language,
                        country: finlandPriceData.country,
                        stars_amount: finlandPriceData.stars_amount, // Добавляем количество звезд
                        oldPrice: Math.round(finlandPriceData.price * 1.5),
                        formattedPrice: formatPrice(finlandPriceData.price, finlandPriceData.currency),
                        formattedOldPrice: formatPrice(Math.round(finlandPriceData.price * 1.5), finlandPriceData.currency)
                    };
                    setSubscriptionPrices(formattedPrices);
                    return;
                }
            }
            
            const response = await fetch(`/api/subscription/price/user?t=${Date.now()}`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    user_id: userId
                }),
            });

            if (response.ok) {
                const priceData = await response.json();
                logger.log('💰 Получен ответ с ценой:', priceData);
                
                // Определяем регион пользователя и рекомендуемый способ оплаты
                if (priceData.country) {
                    setUserRegion(priceData.country);
                    const recommendedMethod = getRecommendedPaymentMethod(priceData.country);
                    if (selectedPaymentMethod === 'auto') {
                        setSelectedPaymentMethod(recommendedMethod);
                    }
                    logger.log(`🌍 Регион пользователя: ${priceData.country}, рекомендуемый способ оплаты: ${recommendedMethod}`);
                }
                
                // Автоматически меняем язык приложения, если пользователь не выбирал вручную
                const isManualLanguage = localStorage.getItem('user-language-manual') === 'true';
                
                if (!isManualLanguage && priceData.language && priceData.language !== i18n.language) {
                    logger.log(`🌍 Автоматически меняем язык приложения с "${i18n.language}" на "${priceData.language}" (определено по IP: ${priceData.country})`);
                    i18n.changeLanguage(priceData.language);
                    // Сохраняем автоматически определенный язык
                    localStorage.setItem('user-language', priceData.language);
                }
                
                // Формируем объект с ценами для отображения
                const formattedPrices = {
                    user_id: userId, // нужен для TON-оплаты (иначе уходит undefined)
                    price: priceData.price,
                    currency: priceData.currency,
                    description: priceData.description,
                    language: priceData.language,
                    country: priceData.country, // Добавляем информацию о стране
                    stars_amount: priceData.stars_amount, // Добавляем количество звезд
                    // Создаем старую цену (увеличиваем на 50%)
                    oldPrice: Math.round(priceData.price * 1.5),
                    // Форматируем цены с валютой
                    formattedPrice: formatPrice(priceData.price, priceData.currency),
                    formattedOldPrice: formatPrice(Math.round(priceData.price * 1.5), priceData.currency)
                };
                logger.log('📊 Сформированные цены:', formattedPrices);
                logger.log('🌟 App.jsx - Полученный ответ от бэкенда:', priceData);
                logger.log('🌟 App.jsx - stars_amount в formattedPrices:', formattedPrices.stars_amount);
                setSubscriptionPrices(formattedPrices);
            } else {
                logger.error('❌ Failed to fetch subscription prices from /api/subscription/price/user, status:', response.status);
                logger.error('Response:', await response.text());
                setSubscriptionPrices(null);
            }
        } catch (error) {
            logger.error('❌ Error fetching subscription prices from /api/subscription/price/user:', error);
            setSubscriptionPrices(null);
        } finally {
            setIsPricesLoading(false);
            setIsFetchingPrices(false);
        }
    }, [formatPrice, i18n, isFetchingPrices]); // eslint-disable-line react-hooks/exhaustive-deps

    // Загружаем цены при инициализации (ТОЛЬКО ОДИН РАЗ)
    useEffect(() => {
        console.log('🔄 App.jsx useEffect started');
        console.log('🔍 Environment variables check:');
        console.log('- TG_ANALYTICS_TOKEN:', process.env.REACT_APP_TG_ANALYTICS_TOKEN ? 'Present' : 'Missing');
        console.log('- TG_ANALYTICS_APP_NAME:', process.env.REACT_APP_TG_ANALYTICS_APP_NAME || 'Not set');
        console.log('- Telegram WebApp:', window.Telegram ? 'Available' : 'Not available');
        
        // Инициализируем TG Analytics
        initTGAnalytics().then((success) => {
            if (success) {
                logger.log('✅ TG Analytics инициализирован в App.jsx');
            } else {
                logger.warn('⚠️ TG Analytics не удалось инициализировать');
            }
        }).catch((error) => {
            console.error('❌ TG Analytics initialization error:', error);
        });

        fetchSubscriptionPrices(true); // Принудительно при первой загрузке
    // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []); // Убираем fetchSubscriptionPrices из зависимостей!

    // Функция для определения финского IP
    const checkIfFinlandIP = useCallback(async () => {
        try {
            // Метод 1: Проверяем временную зону
            const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
            if (timezone === 'Europe/Helsinki') {
                logger.log('🇫🇮 Определена финская временная зона:', timezone);
                return true;
            }

            // Метод 2: Проверяем язык браузера
            const languages = navigator.languages || [navigator.language];
            const hasFinlandLanguage = languages.some(lang => 
                lang.startsWith('fi') || lang.includes('FI')
            );
            if (hasFinlandLanguage) {
                logger.log('🇫🇮 Определен финский язык браузера:', languages);
                return true;
            }

            // Метод 3: Используем внешний сервис для определения IP (быстрый fallback)
            try {
                const controller = new AbortController();
                const timeoutId = setTimeout(() => controller.abort(), 3000); // 3 секунды timeout
                
                const ipResponse = await fetch('https://ipapi.co/json/', { 
                    method: 'GET',
                    signal: controller.signal
                });
                
                clearTimeout(timeoutId);
                
                if (ipResponse.ok) {
                    const ipData = await ipResponse.json();
                    logger.log('🌍 IP информация:', ipData);
                    if (ipData.country_code === 'FI') {
                        logger.log('🇫🇮 IP определен как финский');
                        return true;
                    }
                }
            } catch (ipError) {
                logger.warn('⚠️ Не удалось определить IP через внешний сервис:', ipError);
            }

            return false;
        } catch (error) {
            logger.warn('⚠️ Ошибка определения финского IP:', error);
            return false;
        }
    }, []);

    // Динамически подключаем Robokassa iFrame скрипт
    useEffect(() => {
        if (window.Robokassa) {
            logger.log('✅ Robokassa скрипт уже загружен в App.jsx');
            setIsScriptLoaded(true);
            return;
        }
        
        logger.log('🏦 Загружаем Robokassa скрипт в App.jsx...');
        const script = document.createElement('script');
        script.src = 'https://auth.robokassa.ru/Merchant/bundle/robokassa_iframe.js';
        script.async = true;
        script.onload = () => {
            logger.log('✅ Robokassa скрипт загружен в App.jsx');
            setIsScriptLoaded(true);
        };
        script.onerror = () => {
            logger.error('❌ Ошибка загрузки Robokassa скрипта в App.jsx');
            setIsScriptLoaded(false);
        };
        document.body.appendChild(script);
        
        return () => {
            // Убираем скрипт только если он все еще в DOM и мы его создали
            try {
                if (script && script.parentNode) {
                    script.parentNode.removeChild(script);
                    logger.log('🗑️ Robokassa скрипт удален из App.jsx');
                }
            } catch (error) {
                logger.warn('⚠️ Не удалось удалить Robokassa скрипт в App.jsx:', error);
            }
        };
    }, []);

    // Обработчики TON Connect платежей
    const handleTonConnectSuccess = (transactionResult) => {
        logger.log('✅ TON Connect платеж успешен:', transactionResult);
        setIsPaymentLoading(false);
        setIsSubscribeModalVisible(false);
        message.success(t('tonconnect.success'));
        
        // Небольшая задержка для корректного завершения всех операций
        setTimeout(() => {
            window.location.href = '/success';
        }, 500);
    };

    const handleTonConnectError = (error) => {
        logger.error('❌ Ошибка TON Connect платежа:', error);
        setIsPaymentLoading(false);
        message.error(t('tonconnect.error'));
    };

    // Обработчики Telegram Stars платежей
    const handleTelegramStarsSuccess = (paymentResult) => {
        logger.log('✅ Telegram Stars платеж успешен:', paymentResult);
        setIsPaymentLoading(false);
        setIsSubscribeModalVisible(false);
        message.success(t('telegramStars.success'));
        
        // Небольшая задержка для корректного завершения всех операций
        setTimeout(() => {
            window.location.href = '/success';
        }, 500);
    };

    const handleTelegramStarsError = (error) => {
        logger.error('❌ Ошибка Telegram Stars платежа:', error);
        setIsPaymentLoading(false);
        message.error(t('telegramStars.error'));
    };

    // Обработчик Robokassa платежей
    const handleRobokassaPayment = async () => {
        if (!isScriptLoaded) {
            logger.error('❌ Robokassa скрипт не загружен');
            message.error('Робокасса не загружена. Попробуйте позже.');
            return;
        }
        
        setIsPaymentLoading(true);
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
            let finalPrice = subscriptionPrices ? subscriptionPrices.price : null;
            let finalCurrency = subscriptionPrices ? subscriptionPrices.currency : null;
            
            // Конвертируем валюту для Robokassa (поддерживает только RUB, USD, EUR)
            if (subscriptionPrices && subscriptionPrices.price && subscriptionPrices.currency && subscriptionPrices.country) {
                const converted = convertCurrencyForRobokassa(
                    subscriptionPrices.price, 
                    subscriptionPrices.currency, 
                    subscriptionPrices.country
                );
                finalPrice = converted.price;
                finalCurrency = converted.currency;
                logger.log(`🏦 Для Robokassa в App.jsx используем: ${finalPrice} ${finalCurrency}`);
            }
            
            const paymentRequestData = {
                user_id: userId,
                description: (subscriptionPrices && subscriptionPrices.description) ? subscriptionPrices.description : 'Subscription for Story Check',
                // Передаем сконвертированную цену для Robokassa
                price: finalPrice,
                currency: finalCurrency,
                country: subscriptionPrices ? subscriptionPrices.country : null,
                language: subscriptionPrices ? subscriptionPrices.language : languageCode,
                // Дополнительно передаем оригинальные данные для логирования
                original_price: subscriptionPrices ? subscriptionPrices.price : null,
                original_currency: subscriptionPrices ? subscriptionPrices.currency : null,
            };

            logger.log('🏦 Отправляем параметры на создание Robokassa платежа:', paymentRequestData);

            // Отправляем событие начала оплаты в TG Analytics
            trackPaymentStart('robokassa', finalPrice, finalCurrency);

            // Устанавливаем WebSocket соединение для отслеживания статуса оплаты
            const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
            const wsHost = window.location.hostname === 'localhost' ? 'localhost:3000' : window.location.host;
            const ws = new WebSocket(`${wsProtocol}//${wsHost}/api/payment/status`);
            
            // Таймаут для закрытия WebSocket если платеж не завершился
            const wsTimeout = setTimeout(() => {
                if (ws.readyState === WebSocket.OPEN) {
                    logger.warn('⏰ WebSocket таймаут, закрываем соединение');
                    ws.close();
                    setIsPaymentLoading(false);
                }
            }, 300000); // 5 минут

            ws.onopen = () => {
                logger.log('🔌 WebSocket соединение установлено');
                // Отправляем идентификатор пользователя для отслеживания его платежей
                const wsMessage = { 
                    user_id: userId, 
                    payment_method: 'robokassa',
                    timestamp: Date.now()
                };
                logger.log('📤 Отправляем WebSocket сообщение:', wsMessage);
                ws.send(JSON.stringify(wsMessage));
            };

            ws.onmessage = (event) => {
                try {
                    logger.log('📨 Получено WebSocket сообщение (raw):', event.data);
                    const data = JSON.parse(event.data);
                    logger.log('📨 WebSocket сообщение распарсено:', data);

                    if (data.status === 'success') {
                        // Платеж успешно завершен
                        logger.log('✅ Платеж успешен!', data);
                        
                        // Отправляем событие успешной оплаты в TG Analytics
                        trackPaymentSuccess('robokassa', finalPrice, finalCurrency, data.transaction_id || data.id);
                        
                        clearTimeout(wsTimeout);
                        setIsPaymentLoading(false);
                        setIsSubscribeModalVisible(false);
                        message.success('Платеж успешно завершен!');
                        // Закрываем WebSocket
                        ws.close();
                        // Перенаправляем на страницу успешной оплаты с задержкой
                        setTimeout(() => {
                            window.location.href = '/success';
                        }, 500);
                    } else if (data.status === 'failed') {
                        logger.error('❌ Платеж отклонен:', data);
                        
                        // Отправляем событие ошибки оплаты в TG Analytics
                        trackPaymentError('robokassa', data.message || 'Payment failed');
                        
                        clearTimeout(wsTimeout);
                        setIsPaymentLoading(false);
                        message.error(data.message || 'Платеж отклонен');
                        ws.close();
                    } else if (data.status === 'pending') {
                        logger.log('⏳ Платеж в обработке:', data);
                        // Не закрываем соединение, ждем финального статуса
                    } else {
                        logger.warn('❓ Неизвестный статус WebSocket:', data);
                    }
                } catch (error) {
                    logger.error('❌ Ошибка парсинга WebSocket сообщения:', error);
                    logger.error('❌ Оригинальные данные:', event.data);
                }
            };

            ws.onerror = (error) => {
                logger.error('❌ WebSocket ошибка:', error);
                clearTimeout(wsTimeout);
                setIsPaymentLoading(false);
            };

            ws.onclose = (event) => {
                logger.log('🔌 WebSocket соединение закрыто, код:', event.code);
                clearTimeout(wsTimeout);
                if (isPaymentLoading) {
                    // Если соединение закрылось во время платежа, сбрасываем состояние
                    setIsPaymentLoading(false);
                }
            };

            // Отправляем запрос на создание параметров платежа
            const response = await fetch('/api/payment/robokassa/create', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify(paymentRequestData),
            });

            if (!response.ok) {
                const errorData = await response.json();
                throw new Error(errorData.message || 'Не удалось создать параметры для оплаты.');
            }

            const data = await response.json();
            logger.log('🏦 Получены параметры Robokassa в App.jsx:', data);
            
            // Ожидаем, что бэкенд вернёт все нужные параметры для Robokassa.StartPayment
            if (window.Robokassa && typeof window.Robokassa.StartPayment === 'function') {
                logger.log('🚀 Запускаем Robokassa платеж из App.jsx');
                logger.log('🏦 Параметры платежа для Robokassa:', data);
                
                // Сохраняем ID платежа для отслеживания
                const invoiceId = data.InvoiceID || data.InvId;
                if (invoiceId) {
                    logger.log('💳 Сохраняем ID платежа для отслеживания:', invoiceId);
                    
                    // Запускаем дополнительную проверку статуса через polling (резервный способ)
                    const startPolling = () => {
                        let pollAttempts = 0;
                        const maxPollAttempts = 60; // 5 минут (каждые 5 секунд)
                        
                        const pollPaymentStatus = async () => {
                            try {
                                pollAttempts++;
                                logger.log(`🔍 Проверка статуса платежа ${invoiceId}, попытка ${pollAttempts}/${maxPollAttempts}`);
                                
                                const statusResponse = await fetch(`/api/payment/robokassa/status/${invoiceId}`, {
                                    method: 'GET',
                                    headers: { 'Content-Type': 'application/json' }
                                });
                                
                                if (statusResponse.ok) {
                                    const statusData = await statusResponse.json();
                                    logger.log('📊 Статус платежа:', statusData);
                                    
                                    if (statusData.status === 'success' || statusData.status === 'paid') {
                                        logger.log('✅ Платеж подтвержден через polling!');
                                        clearTimeout(wsTimeout);
                                        setIsPaymentLoading(false);
                                        setIsSubscribeModalVisible(false);
                                        message.success('Платеж успешно завершен!');
                                        ws.close();
                                        setTimeout(() => {
                                            window.location.href = '/success';
                                        }, 500);
                                        return; // Останавливаем polling
                                    } else if (statusData.status === 'failed' || statusData.status === 'cancelled') {
                                        logger.error('❌ Платеж отклонен через polling');
                                        clearTimeout(wsTimeout);
                                        setIsPaymentLoading(false);
                                        message.error('Платеж отклонен');
                                        ws.close();
                                        return; // Останавливаем polling
                                    }
                                }
                                
                                // Продолжаем polling если статус pending или не определен
                                if (pollAttempts < maxPollAttempts) {
                                    setTimeout(pollPaymentStatus, 5000); // Проверяем каждые 5 секунд
                                } else {
                                    logger.warn('⏰ Превышено максимальное количество попыток polling');
                                }
                            } catch (error) {
                                logger.error('❌ Ошибка при проверке статуса платежа:', error);
                                if (pollAttempts < maxPollAttempts) {
                                    setTimeout(pollPaymentStatus, 5000);
                                }
                            }
                        };
                        
                        // Начинаем polling через 10 секунд после запуска платежа
                        setTimeout(pollPaymentStatus, 10000);
                    };
                    
                    startPolling();
                }
                
                window.Robokassa.StartPayment(data);
            } else {
                logger.error('❌ Robokassa iFrame скрипт не загружен или метод отсутствует в App.jsx');
                throw new Error('Система оплаты временно недоступна');
            }
        } catch (error) {
            logger.error('❌ Ошибка в процессе оплаты в App.jsx:', error.message);
            setIsPaymentLoading(false);
            message.error(error.message || 'Произошла ошибка при создании платежа');
        }
    };

    return (
        <TonConnectUIProvider manifestUrl={`${SITE_BASE || 'https://example.com'}/tonconnect-manifest.json`}>
            <HelmetProvider>
                <Router>
                    <DynamicSEO />
                    <Helmet>
                    {/* TG Analytics Script */}
                    <script 
                        async 
                        src="https://tganalytics.xyz/index.js" 
                        onload="initTelegramAnalytics()" 
                        type="text/javascript"
                    />
                    
                    {/* TG Analytics Initialization */}
                    <script>
                        {`
                            function initTelegramAnalytics() {
                                if (window.telegramAnalytics) {
                                    try {
                                        window.telegramAnalytics.init({
                                            token: '${process.env.REACT_APP_TG_ANALYTICS_TOKEN || 'YOUR_TOKEN'}',
                                            appName: '${process.env.REACT_APP_TG_ANALYTICS_APP_NAME || 'StoryCheck'}',
                                        });
                                        console.log('✅ TG Analytics initialized successfully');
                                    } catch (error) {
                                        console.error('❌ TG Analytics initialization failed:', error);
                                    }
                                } else {
                                    console.warn('⚠️ TG Analytics not available');
                                }
                            }
                        `}
                    </script>
                    
                    {/* Base structured data */}
                    <script type="application/ld+json">
                        {JSON.stringify({
                            "@context": "https://schema.org",
                            "@type": "WebSite",
                            "name": "Story Viewer",
                            "url": "https://example.com",
                            "description": "Anonymous Instagram story viewer and downloader",
                            "potentialAction": {
                                "@type": "SearchAction",
                                "target": "https://example.com/?q={search_term_string}",
                                "query-input": "required name=search_term_string"
                            }
                        })}
                    </script>
                    <script type="application/ld+json">
                        {JSON.stringify({
                            "@context": "https://schema.org",
                            "@type": "Organization",
                            "name": "Story Viewer",
                            "url": "https://example.com",
                            "description": "Anonymous Instagram story viewer service"
                        })}
                    </script>
                </Helmet>

                <Layout className="app-layout">
                    <Header className="header" style={{ 
                        backgroundColor: 'var(--tg-theme-bg-color)',
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        padding: '0 12px'
                    }}>
                        <div className="logo" style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 8,
                            flex: 1,
                            minWidth: 0
                        }}>
                            <RouterLink to="/" style={{ 
                                textDecoration: 'none', 
                                display: 'flex', 
                                alignItems: 'center', 
                                gap: 8,
                                minWidth: 0,
                                flex: 1
                            }}>
                                <img
                                    src="/android-chrome-192x192.png"
                                    alt="Story Viewer Logo"
                                    style={{
                                        width: 28,
                                        height: 28,
                                        display: 'block',
                                        flexShrink: 0
                                    }}
                                />
                                <span style={{
                                    fontSize: '1.2rem',
                                    fontWeight: 600,
                                    color: 'var(--tg-theme-text-color)',
                                    whiteSpace: 'nowrap',
                                    overflow: 'hidden',
                                    textOverflow: 'ellipsis',
                                    minWidth: 0
                                }}>
                                    Story Check
                                </span>
                            </RouterLink>
                        </div>
                        <div style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 8,
                            flexShrink: 0
                        }}>
                            <TonConnectButtonComponent />
                        </div>
                    </Header>

                    <Routes>
                        <Route path="/" element={<Home setIsSubscribeModalVisible={setIsSubscribeModalVisible} />} />
                        <Route path="/contacts" element={<Contacts />} />
                        <Route path="/terms" element={<Terms />} />
                        <Route path="/privacy" element={<Privacy />} />
                        <Route path="/success" element={<Success />} />
                        <Route path="/payment" element={<Payment />} />
                        <Route path="/fail" element={<Fail />} />
                    </Routes>

                    <Footer
                        className="footer"
                        style={{
                            color: 'var(--tg-theme-text-color)',
                            backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                            padding: '40px 20px 20px'
                        }}
                    >

                        <Divider style={{ borderColor: 'var(--tg-theme-hint-color)', margin: '32px 0 16px' }} />

                        {/* Нижняя часть футера */}
                        <div style={{ textAlign: 'center' }}>
                            {t('footer.copyright')}
                            <br />
                            <div style={{ marginTop: '8px' }}>
                                <RouterLink to="/privacy" style={{ color: 'var(--tg-theme-link-color)', textDecoration: 'none' }}>
                                    {t('footer.privacyPolicy')}
                                </RouterLink>
                                {' | '}
                                <RouterLink to="/terms" style={{ color: 'var(--tg-theme-link-color)', textDecoration: 'none' }}>
                                    {t('termsOfUse')}
                                </RouterLink>
                                {' | '}
                                <RouterLink to="/contacts" style={{ color: 'var(--tg-theme-link-color)', textDecoration: 'none' }}>
                                    {t('contacts.title')}
                                </RouterLink>
                                {' | '}
                                <span
                                    style={{ color: 'var(--tg-theme-link-color)', cursor: 'pointer' }}
                                    onClick={() => {
                                        trackSubscriptionModalOpen();
                                        setIsSubscribeModalVisible(true);
                                    }}
                                >
                                    {t('footer.subscription')}
                                </span>
                                {' | '}
                                <span
                                    style={{ color: 'var(--tg-theme-link-color)', cursor: 'pointer' }}
                                    onClick={handleRobokassaPayment}
                                >
                                    🏦 Payment Robokassa
                                </span>
                                {' | '}
                                <span
                                    style={{ color: 'var(--tg-theme-link-color)', cursor: 'pointer' }}
                                    // onClick={() => setIsOfferModalVisible(true)} // Commented out as the related state is not currently used
                                >
                                    {t('footer.terms.publicOffer')}
                                </span>
                            </div>
                            <div style={{ marginTop: '16px' }}>
                                <span
                                    style={{ cursor: 'pointer', marginRight: 8, color: 'var(--tg-theme-hint-color)' }}
                                    onClick={() => changeLanguage('en')}
                                >
                                    English
                                </span>
                                <span
                                    style={{ cursor: 'pointer', marginRight: 8, color: 'var(--tg-theme-hint-color)' }}
                                    onClick={() => changeLanguage('ru')}
                                >
                                    Русский
                                </span>
                                <span
                                    style={{ cursor: 'pointer', marginRight: 8, color: 'var(--tg-theme-hint-color)' }}
                                    onClick={() => changeLanguage('es')}
                                >
                                    Español
                                </span>
                                <span
                                    style={{ cursor: 'pointer', marginRight: 8, color: 'var(--tg-theme-hint-color)' }}
                                    onClick={() => changeLanguage('ar')}
                                >
                                    عربي
                                </span>
                                <span
                                    style={{ cursor: 'pointer', color: 'var(--tg-theme-hint-color)' }}
                                    onClick={() => changeLanguage('it')}
                                >
                                    Italiano
                                </span>
                            </div>
                        </div>
                    </Footer>
                    {/* Модальное окно подписки */}
                    <Modal
                        title={
                            <div style={{ textAlign: 'center' }}>
                                <h2 style={{ color: 'var(--tg-theme-text-color)', margin: 0, fontSize: '24px' }}>
                                    🔥 {t('subscription.title')} {t('subscription.premium.title')}
                                </h2>
                                <p style={{ color: 'var(--tg-theme-hint-color)', margin: '8px 0 0 0', fontSize: '14px' }}>
                                    {t('subscription.premium.subscriptionText')} — {t('subscription.premium.subtitle')}
                                </p>
                            </div>
                        }
                        open={isSubscribeModalVisible}
                        onCancel={() => setIsSubscribeModalVisible(false)}
                        centered
                        width={600}
                        footer={null}
                        style={{ color: 'var(--tg-theme-text-color)' }}
                    >
                        <div style={{ padding: '20px 0' }}>
                            {/* Главное предложение */}
                            <div style={{
                                backgroundColor: 'var(--tg-theme-button-color)',
                                color: 'var(--tg-theme-button-text-color)',
                                padding: '20px',
                                borderRadius: '12px',
                                textAlign: 'center',
                                marginBottom: '24px'
                            }}>
                                <h3 style={{ margin: '0 0 8px 0', fontSize: '20px' }}>
                                    ⚡ {t('subscription.premium.mainTitle')}
                                </h3>
                                <p style={{ margin: '0', fontSize: '16px', opacity: 0.9 }}>
                                    {t('subscription.premium.mainSubtitle')}
                                </p>
                            </div>

                            {/* Преимущества Premium */}
                            <div style={{ marginBottom: '24px' }}>
                                <h3 style={{ color: 'var(--tg-theme-text-color)', marginBottom: '16px', fontSize: '18px' }}>
                                    ✨ {t('subscription.premium.featuresTitle')}
                                </h3>

                                <div style={{ display: 'grid', gap: '12px' }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                        <span style={{ fontSize: '24px' }}>🔔</span>
                                        <div>
                                            <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.notifications.title')}</strong>
                                            <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                                {t('subscription.premium.features.notifications.description')}
                                            </p>
                                        </div>
                                    </div>

                                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                        <span style={{ fontSize: '24px' }}>👻</span>
                                        <div>
                                            <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.anonymity.title')}</strong>
                                            <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                                {t('subscription.premium.features.anonymity.description')}
                                            </p>
                                        </div>
                                    </div>

                                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                        <span style={{ fontSize: '24px' }}>💾</span>
                                        <div>
                                            <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.download.title')}</strong>
                                            <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                                {t('subscription.premium.features.download.description')}
                                            </p>
                                        </div>
                                    </div>

                                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                        <span style={{ fontSize: '24px' }}>🎯</span>
                                        <div>
                                            <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.support.title')}</strong>
                                            <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                                {t('subscription.premium.features.support.description')}
                                            </p>
                                        </div>
                                    </div>
                                </div>
                            </div>

                            {/* Социальные доказательства */}
                            <div style={{
                                backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                                padding: '16px',
                                borderRadius: '8px',
                                marginBottom: '24px',
                                borderLeft: '4px solid var(--tg-theme-button-color)'
                            }}>
                                <p style={{ color: 'var(--tg-theme-text-color)', margin: '0 0 8px 0', fontWeight: 'bold' }}>
                                    👥 {t('subscription.premium.social.title')}
                                </p>
                                <p style={{ color: 'var(--tg-theme-hint-color)', margin: '0', fontSize: '14px' }}>
                                    {t('subscription.premium.social.testimonial')}
                                </p>
                            </div>

                            {/* Ценовое предложение */}
                            <div style={{ textAlign: 'center', marginBottom: '24px' }}>
                                {isPricesLoading ? (
                                    <div style={{ padding: '20px', color: 'var(--tg-theme-hint-color)' }}>
                                        {t('subscription.premium.pricing.loading')}...
                                    </div>
                                ) : (
                                    <div style={{ display: 'inline-block' }}>
                                        <div style={{ textDecoration: 'line-through', color: 'var(--tg-theme-hint-color)', fontSize: '18px' }}>
                                            {(subscriptionPrices && subscriptionPrices.formattedOldPrice) ? subscriptionPrices.formattedOldPrice : t('subscription.premium.pricing.oldPrice')}
                                        </div>
                                        <div style={{ color: 'var(--tg-theme-text-color)', fontSize: '32px', fontWeight: 'bold', lineHeight: '1' }}>
                                            {(subscriptionPrices && subscriptionPrices.formattedPrice) ? subscriptionPrices.formattedPrice : t('subscription.premium.pricing.newPrice')}
                                        </div>
                                        <div style={{ color: 'var(--tg-theme-hint-color)', fontSize: '16px', marginTop: '4px' }}>
                                            {t('subscription.premium.pricing.period')}
                                        </div>
                                        <div style={{ color: 'var(--tg-theme-button-color)', fontSize: '14px', fontWeight: 'bold', marginTop: '4px' }}>
                                            🔥 {subscriptionPrices ? getDiscountText(subscriptionPrices.language) : t('subscription.premium.pricing.discount')}
                                        </div>
                                    </div>
                                )}
                            </div>

                            {/* Гарантии */}
                            <div style={{
                                display: 'flex',
                                justifyContent: 'space-around',
                                marginBottom: '24px',
                                backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                                padding: '16px',
                                borderRadius: '8px'
                            }}>
                                <div style={{ textAlign: 'center' }}>
                                    <div style={{ fontSize: '20px' }}>✅</div>
                                    <div style={{ color: 'var(--tg-theme-text-color)', fontSize: '12px', fontWeight: 'bold' }}>{t('subscription.premium.guarantees.instant')}</div>
                                </div>
                                <div style={{ textAlign: 'center' }}>
                                    <div style={{ fontSize: '20px' }}>🔒</div>
                                    <div style={{ color: 'var(--tg-theme-text-color)', fontSize: '12px', fontWeight: 'bold' }}>{t('subscription.premium.guarantees.secure')}</div>
                                </div>
                                <div style={{ textAlign: 'center' }}>
                                    <div style={{ fontSize: '20px' }}>💸</div>
                                    <div style={{ color: 'var(--tg-theme-text-color)', fontSize: '12px', fontWeight: 'bold' }}>{t('subscription.premium.guarantees.refund')}</div>
                                </div>
                            </div>

                            {/* Способы оплаты */}
                            <div style={{ marginBottom: '24px' }}>
                                <h3 style={{ color: 'var(--tg-theme-text-color)', marginBottom: '16px', fontSize: '18px', textAlign: 'center' }}>
                                    💳 {t('paymentMethods.title')}
                                </h3>
                                
                                <Radio.Group 
                                    value={selectedPaymentMethod}
                                    onChange={(e) => setSelectedPaymentMethod(e.target.value)}
                                    style={{ width: '100%' }}
                                >
                                    <Space direction="vertical" style={{ width: '100%' }} size="middle">
                                        <Card
                                            hoverable
                                            style={{
                                                backgroundColor: selectedPaymentMethod === 'robokassa' ? 'var(--tg-theme-button-color)' : 'var(--tg-theme-secondary-bg-color)',
                                                borderColor: selectedPaymentMethod === 'robokassa' ? 'var(--tg-theme-button-color)' : 'var(--tg-theme-hint-color)',
                                                color: selectedPaymentMethod === 'robokassa' ? 'var(--tg-theme-button-text-color)' : 'var(--tg-theme-text-color)',
                                                cursor: 'pointer'
                                            }}
                                            onClick={() => setSelectedPaymentMethod('robokassa')}
                                        >
                                            <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
                                                <Radio value="robokassa" style={{ color: 'inherit' }}>
                                                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                                                        <span style={{ fontSize: '24px' }}>🏦</span>
                                                        <div>
                                                            <div style={{ fontWeight: 'bold' }}>{t('paymentMethods.robokassa')}</div>
                                                            <div style={{ fontSize: '12px', opacity: 0.8 }}>
                                                                ⭐ {t('paymentMethods.recommended')}
                                                            </div>
                                                        </div>
                                                    </div>
                                                </Radio>
                                            </div>
                                        </Card>
                                        
                                        {/* Stripe временно отключен */}
                                        {/* <Card
                                            hoverable
                                            style={{
                                                backgroundColor: selectedPaymentMethod === 'stripe' ? 'var(--tg-theme-button-color)' : 'var(--tg-theme-secondary-bg-color)',
                                                borderColor: selectedPaymentMethod === 'stripe' ? 'var(--tg-theme-button-color)' : 'var(--tg-theme-hint-color)',
                                                color: selectedPaymentMethod === 'stripe' ? 'var(--tg-theme-button-text-color)' : 'var(--tg-theme-text-color)',
                                                cursor: 'pointer'
                                            }}
                                            onClick={() => setSelectedPaymentMethod('stripe')}
                                        >
                                            <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
                                                <Radio value="stripe" style={{ color: 'inherit' }}>
                                                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                                                        <span style={{ fontSize: '24px' }}>💳</span>
                                                        <div>
                                                            <div style={{ fontWeight: 'bold' }}>{t('paymentMethods.stripe')}</div>
                                                            {userRegion && !isCISRegion(userRegion) && (
                                                                <div style={{ fontSize: '12px', opacity: 0.8 }}>
                                                                    ⭐ {t('paymentMethods.recommended')}
                                                                </div>
                                                            )}
                                                        </div>
                                                    </div>
                                                </Radio>
                                            </div>
                                        </Card> */}
                                        
                                        <Card
                                            hoverable
                                            style={{
                                                backgroundColor: selectedPaymentMethod === 'tonconnect' ? 'var(--tg-theme-button-color)' : 'var(--tg-theme-secondary-bg-color)',
                                                borderColor: selectedPaymentMethod === 'tonconnect' ? 'var(--tg-theme-button-color)' : 'var(--tg-theme-hint-color)',
                                                color: selectedPaymentMethod === 'tonconnect' ? 'var(--tg-theme-button-text-color)' : 'var(--tg-theme-text-color)',
                                                cursor: 'pointer'
                                            }}
                                            onClick={() => setSelectedPaymentMethod('tonconnect')}
                                        >
                                            <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
                                                <Radio value="tonconnect" style={{ color: 'inherit' }}>
                                                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                                                        <span style={{ fontSize: '24px' }}>💎</span>
                                                        <div>
                                                            <div style={{ fontWeight: 'bold' }}>{t('paymentMethods.tonconnect')}</div>
                                                            <div style={{ fontSize: '12px', opacity: 0.8 }}>
                                                                {t('paymentMethods.crypto')}
                                                            </div>
                                                        </div>
                                                    </div>
                                                </Radio>
                                            </div>
                                        </Card>
                                        
                                        <Card
                                            hoverable
                                            style={{
                                                backgroundColor: selectedPaymentMethod === 'telegramstars' ? 'var(--tg-theme-button-color)' : 'var(--tg-theme-secondary-bg-color)',
                                                borderColor: selectedPaymentMethod === 'telegramstars' ? 'var(--tg-theme-button-color)' : 'var(--tg-theme-hint-color)',
                                                color: selectedPaymentMethod === 'telegramstars' ? 'var(--tg-theme-button-text-color)' : 'var(--tg-theme-text-color)',
                                                cursor: 'pointer'
                                            }}
                                            onClick={() => setSelectedPaymentMethod('telegramstars')}
                                        >
                                            <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
                                                <Radio value="telegramstars" style={{ color: 'inherit' }}>
                                                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                                                        <span style={{ fontSize: '24px' }}>⭐</span>
                                                        <div>
                                                            <div style={{ fontWeight: 'bold' }}>{t('paymentMethods.telegramStars')}</div>
                                                            <div style={{ fontSize: '12px', opacity: 0.8 }}>
                                                                {t('paymentMethods.instant')}
                                                            </div>
                                                        </div>
                                                    </div>
                                                </Radio>
                                            </div>
                                        </Card>
                                    </Space>
                                </Radio.Group>
                                
                                {/* Контент выбранного способа оплаты */}
                                <div style={{ marginTop: '24px' }}>
                                    {selectedPaymentMethod === 'robokassa' && (
                                        <Card style={{ backgroundColor: 'var(--tg-theme-secondary-bg-color)' }}>
                                            <div style={{ textAlign: 'center', padding: '20px' }}>
                                                <div style={{ fontSize: '48px', marginBottom: '16px' }}>🏦</div>
                                                <p style={{ color: 'var(--tg-theme-text-color)', marginBottom: '16px' }}>
                                                    {userRegion && isCISRegion(userRegion) ? 
                                                        'Оплата российскими картами и платежными системами' :
                                                        'Payment with international cards and payment systems'
                                                    }
                                                </p>
                                                <div style={{ 
                                                    fontSize: '12px', 
                                                    color: 'var(--tg-theme-hint-color)', 
                                                    marginBottom: '16px',
                                                    display: 'flex',
                                                    justifyContent: 'center',
                                                    gap: '8px',
                                                    flexWrap: 'wrap'
                                                }}>
                                                    {userRegion && isCISRegion(userRegion) ? (
                                                        <>
                                                            <span>💳 Мир</span>
                                                            <span>💳 Visa</span>
                                                            <span>💳 MasterCard</span>
                                                            <span>🏦 СБП</span>
                                                            <span>💰 ЮMoney</span>
                                                        </>
                                                    ) : (
                                                        <>
                                                            <span>💳 Visa</span>
                                                            <span>💳 MasterCard</span>
                                                            <span>💳 Maestro</span>
                                                        </>
                                                    )}
                                                </div>
                                                <Button
                                                    type="primary"
                                                    onClick={handleRobokassaPayment}
                                                    size="large"
                                                    block
                                                    disabled={!isScriptLoaded || isPaymentLoading}
                                                    loading={isPaymentLoading && selectedPaymentMethod === 'robokassa'}
                                                    style={{
                                                        height: '50px',
                                                        fontSize: '18px',
                                                        fontWeight: 'bold',
                                                        backgroundColor: 'var(--tg-theme-button-color)',
                                                        borderColor: 'var(--tg-theme-button-color)',
                                                        color: 'var(--tg-theme-button-text-color)'
                                                    }}
                                                >
                                                    {isPaymentLoading && selectedPaymentMethod === 'robokassa' ? 
                                                        t('subscription.premium.processing') : 
                                                        `🚀 ${subscriptionPrices ? getBuyButtonText(subscriptionPrices.price, subscriptionPrices.currency, subscriptionPrices.language) : t('subscription.premium.buyButton')}`
                                                    }
                                                </Button>
                                                {!isScriptLoaded && (
                                                    <div style={{ 
                                                        marginTop: '8px', 
                                                        fontSize: '12px', 
                                                        color: 'var(--tg-theme-hint-color)' 
                                                    }}>
                                                        ⏳ Загрузка системы оплаты...
                                                    </div>
                                                )}
                                            </div>
                                        </Card>
                                    )}
                                    
                                    {/* Stripe payment method removed */}
                                    
                                    {selectedPaymentMethod === 'tonconnect' && (
                                        <div>
                                            {subscriptionPrices && (
                                                <TonConnectPaymentForm
                                                    subscriptionPrices={subscriptionPrices}
                                                    onSuccess={handleTonConnectSuccess}
                                                    onError={handleTonConnectError}
                                                />
                                            )}
                                        </div>
                                    )}
                                    
                                    {selectedPaymentMethod === 'telegramstars' && (
                                        <div>
                                            {subscriptionPrices && (
                                                <TelegramStarsPaymentForm
                                                    subscriptionPrices={subscriptionPrices}
                                                    onSuccess={handleTelegramStarsSuccess}
                                                    onError={handleTelegramStarsError}
                                                />
                                            )}
                                        </div>
                                    )}
                                </div>
                            </div>

                            {/* Дополнительная кнопка для Telegram бота */}
                            <div style={{ textAlign: 'center' }}>
                                <Button 
                                    type="default"
                                    href={BOT_URL}
                                    target="_blank"
                                    size="large"
                                    style={{ height: '40px' }}
                                >
                                    📱 {t('subscription.goToBot')}
                                </Button>
                            </div>

                            {/* Дополнительная информация */}
                            <div style={{ textAlign: 'center', marginTop: '16px' }}>
                                <p style={{ color: 'var(--tg-theme-hint-color)', fontSize: '12px', margin: '0' }}>
                                    {t('subscription.premium.footer')}
                                </p>
                            </div>
                        </div>
                    </Modal>
                    {/* OfferModal component is currently not in use
                    <OfferModal visible={isOfferModalVisible} onClose={() => setIsOfferModalVisible(false)} /> */}
                </Layout>
            </Router>
        </HelmetProvider>
        </TonConnectUIProvider>
    );
}

export default App;
