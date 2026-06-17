// TG Analytics utility functions
// Документация: https://docs.tganalytics.xyz/

let isInitialized = false;
let initializationPromise = null;

/**
 * Инициализация TG Analytics
 */
const initTGAnalytics = async () => {
    if (isInitialized) {
        return true;
    }

    if (initializationPromise) {
        return initializationPromise;
    }

    initializationPromise = new Promise(async (resolve) => {
        try {
            const { TG_ANALYTICS_TOKEN: token, TG_ANALYTICS_API_TOKEN: apiToken } = await import('../config');
            const appName = process.env.REACT_APP_TG_ANALYTICS_APP_NAME || 'storyviewer_anonymous_instagram';

            if (!token) {
                console.warn('⚠️ TG Analytics token not found in environment variables');
                resolve(false);
                return;
            }

            console.log('🔍 TG Analytics tokens:', {
                hasToken: !!token,
                hasApiToken: !!apiToken,
                appName: appName
            });

            // Проверяем что мы в Telegram WebApp
            if (!window.Telegram || !window.Telegram.WebApp) {
                console.warn('⚠️ Not running in Telegram WebApp context');
                resolve(false);
                return;
            }

            // Загружаем TG Analytics SDK
            if (!window.telegramAnalytics) {
                const script = document.createElement('script');
                script.src = 'https://tganalytics.xyz/widget.js';
                script.async = true;
                
                script.onload = () => {
                    // Инициализируем TG Analytics
                    if (window.telegramAnalytics) {
                        try {
                            console.log('🔍 TG Analytics SDK loaded, attempting initialization...');
                            console.log('🔍 Available methods:', Object.keys(window.telegramAnalytics));
                            
                            // Пробуем разные способы инициализации
                            let initSuccess = false;
                            
                            // Способ 1: только токен
                            try {
                                window.telegramAnalytics.init(token);
                                console.log('✅ Method 1 (token only) successful');
                                initSuccess = true;
                            } catch (e1) {
                                console.log('⚠️ Method 1 failed:', e1.message);
                                
                                // Способ 2: объект с токеном
                                try {
                                    window.telegramAnalytics.init({ token: token });
                                    console.log('✅ Method 2 (token object) successful');
                                    initSuccess = true;
                                } catch (e2) {
                                    console.log('⚠️ Method 2 failed:', e2.message);
                                    
                                    // Способ 3: объект с app_id
                                    try {
                                        window.telegramAnalytics.init({ app_id: appName });
                                        console.log('✅ Method 3 (app_id) successful');
                                        initSuccess = true;
                                    } catch (e3) {
                                        console.log('⚠️ Method 3 failed:', e3.message);
                                        throw new Error('All initialization methods failed');
                                    }
                                }
                            }
                            
                            if (initSuccess) {
                                isInitialized = true;
                                console.log('✅ TG Analytics initialized successfully');
                                resolve(true);
                            } else {
                                throw new Error('Initialization failed');
                            }
                        } catch (error) {
                            console.error('❌ Error initializing TG Analytics:', error);
                            resolve(false);
                        }
                    } else {
                        console.error('❌ TG Analytics SDK not loaded properly');
                        resolve(false);
                    }
                };
                
                script.onerror = () => {
                    console.error('❌ Failed to load TG Analytics SDK');
                    resolve(false);
                };
                
                document.head.appendChild(script);
            } else {
                // SDK уже загружен, просто инициализируем
                try {
                    console.log('🔍 TG Analytics SDK already loaded, attempting initialization...');
                    
                    // Пробуем разные способы инициализации
                    let initSuccess = false;
                    
                    // Способ 1: только токен
                    try {
                        window.telegramAnalytics.init(token);
                        console.log('✅ Method 1 (token only) successful');
                        initSuccess = true;
                    } catch (e1) {
                        console.log('⚠️ Method 1 failed:', e1.message);
                        
                        // Способ 2: объект с токеном
                        try {
                            window.telegramAnalytics.init({ token: token });
                            console.log('✅ Method 2 (token object) successful');
                            initSuccess = true;
                        } catch (e2) {
                            console.log('⚠️ Method 2 failed:', e2.message);
                            
                            // Способ 3: объект с app_id
                            try {
                                window.telegramAnalytics.init({ app_id: appName });
                                console.log('✅ Method 3 (app_id) successful');
                                initSuccess = true;
                            } catch (e3) {
                                console.log('⚠️ Method 3 failed:', e3.message);
                                throw new Error('All initialization methods failed');
                            }
                        }
                    }
                    
                    if (initSuccess) {
                        isInitialized = true;
                        console.log('✅ TG Analytics initialized successfully (SDK already loaded)');
                        resolve(true);
                    } else {
                        throw new Error('Initialization failed');
                    }
                } catch (error) {
                    console.error('❌ Error initializing TG Analytics:', error);
                    resolve(false);
                }
            }
        } catch (error) {
            console.error('❌ TG Analytics initialization failed:', error);
            resolve(false);
        }
    });

    return initializationPromise;
};

/**
 * Отправка пользовательского события в TG Analytics
 * @param {string} eventName - Название события
 * @param {object} parameters - Параметры события
 */
export const trackEvent = async (eventName, parameters = {}) => {
    try {
        const initialized = await initTGAnalytics();
        
        if (!initialized) {
            console.warn('⚠️ TG Analytics not initialized, skipping event:', eventName);
            return;
        }

        if (window.telegramAnalytics && typeof window.telegramAnalytics.track === 'function') {
            window.telegramAnalytics.track(eventName, parameters);
            console.log(`📊 TG Analytics event tracked: ${eventName}`, parameters);
        } else {
            console.warn('⚠️ TG Analytics track function unavailable');
        }
    } catch (error) {
        console.error('❌ Error tracking TG Analytics event:', error);
    }
};

/**
 * Отправка события начала оплаты
 * @param {string} paymentMethod - Способ оплаты
 * @param {number} amount - Сумма
 * @param {string} currency - Валюта
 */
export const trackPaymentStart = (paymentMethod, amount, currency) => {
    trackEvent('payment_start', {
        payment_method: paymentMethod,
        amount: amount,
        currency: currency,
        timestamp: Date.now()
    });
};

/**
 * Отправка события успешной оплаты
 * @param {string} paymentMethod - Способ оплаты
 * @param {number} amount - Сумма
 * @param {string} currency - Валюта
 * @param {string} transactionId - ID транзакции
 */
export const trackPaymentSuccess = (paymentMethod, amount, currency, transactionId) => {
    trackEvent('payment_success', {
        payment_method: paymentMethod,
        amount: amount,
        currency: currency,
        transaction_id: transactionId,
        timestamp: Date.now()
    });
};

/**
 * Отправка события ошибки оплаты
 * @param {string} paymentMethod - Способ оплаты
 * @param {string} error - Описание ошибки
 */
export const trackPaymentError = (paymentMethod, error) => {
    trackEvent('payment_error', {
        payment_method: paymentMethod,
        error: error,
        timestamp: Date.now()
    });
};

/**
 * Отправка события поиска Instagram аккаунта
 * @param {string} username - Имя пользователя
 * @param {boolean} success - Успешность поиска
 */
export const trackUserSearch = (username, success) => {
    trackEvent('user_search', {
        username: username,
        success: success,
        timestamp: Date.now()
    });
};

/**
 * Отправка события просмотра истории
 * @param {string} username - Имя пользователя
 * @param {number} storiesCount - Количество историй
 */
export const trackStoryView = (username, storiesCount) => {
    trackEvent('story_view', {
        username: username,
        stories_count: storiesCount,
        timestamp: Date.now()
    });
};

/**
 * Отправка события скачивания контента
 * @param {string} contentType - Тип контента (photo/video)
 * @param {string} username - Имя пользователя
 */
export const trackDownload = (contentType, username) => {
    trackEvent('content_download', {
        content_type: contentType,
        username: username,
        timestamp: Date.now()
    });
};

/**
 * Отправка события открытия модального окна подписки
 */
export const trackSubscriptionModalOpen = () => {
    trackEvent('subscription_modal_open', {
        timestamp: Date.now()
    });
};

/**
 * Отправка события выбора способа оплаты
 * @param {string} paymentMethod - Выбранный способ оплаты
 */
export const trackPaymentMethodSelect = (paymentMethod) => {
    trackEvent('payment_method_select', {
        payment_method: paymentMethod,
        timestamp: Date.now()
    });
};

/**
 * Отправка события смены языка
 * @param {string} fromLanguage - Предыдущий язык
 * @param {string} toLanguage - Новый язык
 */
export const trackLanguageChange = (fromLanguage, toLanguage) => {
    trackEvent('language_change', {
        from_language: fromLanguage,
        to_language: toLanguage,
        timestamp: Date.now()
    });
};

const tgAnalytics = {
    initTGAnalytics,
    trackEvent,
    trackPaymentStart,
    trackPaymentSuccess,
    trackPaymentError,
    trackUserSearch,
    trackStoryView,
    trackDownload,
    trackSubscriptionModalOpen,
    trackPaymentMethodSelect,
    trackLanguageChange
};

export { initTGAnalytics };
export default tgAnalytics;
