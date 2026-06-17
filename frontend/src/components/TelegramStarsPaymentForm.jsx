import React, { useState, useEffect } from 'react';
import { Button, Card, message, Typography } from 'antd';
import { useTranslation } from 'react-i18next';
import logger from '../utils/logger';
import { trackPaymentStart, trackPaymentSuccess, trackPaymentError, trackPaymentMethodSelect } from '../utils/tgAnalytics';

const { Text, Title } = Typography;

const TelegramStarsPaymentForm = ({ subscriptionPrices, onSuccess, onError }) => {
    const { t } = useTranslation();
    const [isProcessing, setIsProcessing] = useState(false);
    const [telegramWebApp, setTelegramWebApp] = useState(null);
    const [isWebAppAvailable, setIsWebAppAvailable] = useState(false);

    useEffect(() => {
        // Проверяем доступность Telegram WebApp
        if (window.Telegram && window.Telegram.WebApp) {
            setTelegramWebApp(window.Telegram.WebApp);
            setIsWebAppAvailable(true);
            logger.log('Telegram WebApp is available');
        } else {
            setIsWebAppAvailable(false);
            logger.log('Telegram WebApp is not available');
        }
    }, []);

    // Получаем стоимость в Stars от бэкенда
    const getStarsAmount = () => {
        const starsAmount = subscriptionPrices?.stars_amount || 0;
        console.log('🌟 TelegramStarsPaymentForm - stars_amount:', starsAmount);
        return starsAmount;
    };

    const handleStarsPayment = async () => {
        if (!isWebAppAvailable || !telegramWebApp) {
            message.error(t('telegramStars.webAppNotAvailable'));
            return;
        }

        setIsProcessing(true);
        
        // Отправляем событие выбора способа оплаты
        trackPaymentMethodSelect('telegram_stars');
        
        try {
            const starsAmount = getStarsAmount();
            
            // Проверяем, что стоимость в Stars получена от бэкенда
            if (!starsAmount || starsAmount === 0) {
                throw new Error(t('telegramStars.starsAmountNotAvailable'));
            }
            
            // Отправляем событие начала оплаты
            trackPaymentStart('telegram_stars', starsAmount, 'stars');
            
            // Создаем уникальный ID для транзакции
            const paymentId = `stars_payment_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`;
            
            // Получаем данные пользователя из Telegram WebApp
            const user = telegramWebApp.initDataUnsafe?.user;
            const userId = user?.id || 2992;
            
            // Создаем инвойс для Telegram Stars
            const invoiceData = {
                user_id: userId,
                payment_id: paymentId,
                title: subscriptionPrices.description || t('telegramStars.subscriptionTitle'),
                description: t('telegramStars.subscriptionDescription'),
                photo_url: null, // Можно добавить фото товара
                price: subscriptionPrices.price,
                currency: subscriptionPrices.currency,
                stars_amount: starsAmount,
                payload: JSON.stringify({
                    type: 'subscription',
                    payment_id: paymentId,
                    user_id: userId,
                    original_price: subscriptionPrices.price,
                    original_currency: subscriptionPrices.currency,
                    timestamp: Date.now()
                })
            };

            // Создаем инвойс на сервере
            const response = await fetch('/api/payment/telegram-stars/create-invoice', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(invoiceData)
            });

            if (!response.ok) {
                const errorData = await response.json();
                throw new Error(errorData.message || t('telegramStars.createInvoiceError'));
            }

            const { invoice_link } = await response.json();
            
            // Открываем инвойс в Telegram WebApp
            telegramWebApp.openInvoice(invoice_link, async (status) => {
                logger.log('Invoice status:', status);
                
                if (status === 'paid') {
                    // Отправляем событие успешной оплаты
                    trackPaymentSuccess('telegram_stars', starsAmount, 'stars', paymentId);
                    
                    // Уведомляем бэкенд об успешной оплате
                    try {
                        await notifyBackendAboutPayment(paymentId, userId, starsAmount, 'paid');
                        logger.log('✅ Бэкенд уведомлен об успешной оплате Telegram Stars');
                    } catch (backendError) {
                        logger.error('❌ Ошибка уведомления бэкенда:', backendError);
                        // Не прерываем процесс, так как оплата уже прошла
                    }
                    
                    message.success(t('telegramStars.success'));
                    if (onSuccess) {
                        onSuccess({
                            payment_id: paymentId,
                            stars_amount: starsAmount,
                            status: 'paid'
                        });
                    }
                } else if (status === 'cancelled') {
                    message.info(t('telegramStars.cancelled'));
                } else if (status === 'failed') {
                    // Отправляем событие ошибки оплаты
                    trackPaymentError('telegram_stars', 'Payment failed');
                    
                    message.error(t('telegramStars.failed'));
                    if (onError) {
                        onError(new Error('Payment failed'));
                    }
                }
                
                setIsProcessing(false);
            });
        } catch (error) {
            logger.error('Telegram Stars payment error:', error);
            
            // Отправляем событие ошибки оплаты
            trackPaymentError('telegram_stars', error.message || 'Unknown error');
            
            let errorMessage = t('telegramStars.error');
            if (error.message?.includes('insufficient')) {
                errorMessage = t('telegramStars.insufficientStars');
            } else if (error.message?.includes('not_available')) {
                errorMessage = t('telegramStars.notAvailable');
            }
            
            message.error(errorMessage);
            if (onError) {
                onError(error);
            }
            setIsProcessing(false);
        }
    };

    // Функция для уведомления бэкенда об успешной оплате
    const notifyBackendAboutPayment = async (paymentId, userId, starsAmount, status) => {
        try {
            const notificationData = {
                payment_method: 'telegram_stars',
                payment_id: paymentId,
                user_id: userId,
                amount: starsAmount,
                currency: 'stars',
                status: status,
                timestamp: Date.now(),
                telegram_payment_data: {
                    stars_amount: starsAmount,
                    payment_id: paymentId
                }
            };

            logger.log('📤 Отправляем уведомление на бэкенд о Telegram Stars платеже:', notificationData);

            const response = await fetch('/api/payment/telegram-stars/notify', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify(notificationData),
            });

            if (!response.ok) {
                const errorText = await response.text();
                throw new Error(`HTTP ${response.status}: ${errorText}`);
            }

            const result = await response.json();
            logger.log('✅ Бэкенд успешно уведомлен о Telegram Stars платеже:', result);
            
            return result;
        } catch (error) {
            logger.error('❌ Ошибка уведомления бэкенда о Telegram Stars платеже:', error);
            throw error;
        }
    };

    if (!isWebAppAvailable) {
        return (
            <Card style={{ marginTop: '16px' }}>
                <div style={{ textAlign: 'center', padding: '20px' }}>
                    <Title level={4} style={{ color: '#ff4d4f' }}>
                        ⚠️ {t('telegramStars.webAppRequired')}
                    </Title>
                    <Text style={{ color: 'var(--tg-theme-hint-color)' }}>
                        {t('telegramStars.webAppRequiredDescription')}
                    </Text>
                </div>
            </Card>
        );
    }

    return (
        <Card style={{ marginTop: '16px' }}>
            <div style={{ textAlign: 'center' }}>
                <Title level={4} style={{ color: 'var(--tg-theme-text-color)', marginBottom: '16px' }}>
                    ⭐ {t('telegramStars.payWithStars')}
                </Title>
                
                <div style={{ marginBottom: '20px' }}>
                    <Text style={{ color: 'var(--tg-theme-hint-color)', fontSize: '14px' }}>
                        {t('telegramStars.description')}
                    </Text>
                </div>

                {subscriptionPrices && (
                    <div style={{ marginBottom: '20px' }}>
                        <div style={{ 
                            background: 'var(--tg-theme-secondary-bg-color)',
                            padding: '16px',
                            borderRadius: '12px',
                            marginBottom: '16px'
                        }}>
                            <div style={{ fontSize: '24px', fontWeight: 'bold', color: 'var(--tg-theme-text-color)' }}>
                                ⭐ {getStarsAmount()} Stars
                            </div>
                        </div>
                    </div>
                )}

                <Button
                    type="primary"
                    size="large"
                    style={{
                        width: '100%',
                        height: '50px',
                        borderRadius: '12px',
                        fontSize: '16px',
                        fontWeight: 'bold',
                        background: 'linear-gradient(90deg, #FFD700, #FFA500)',
                        border: 'none',
                        color: '#000'
                    }}
                    loading={isProcessing}
                    onClick={handleStarsPayment}
                    disabled={!subscriptionPrices || isProcessing}
                >
                    {isProcessing ? t('telegramStars.processing') : (
                        <>
                            ⭐ {t('telegramStars.payNow')}
                            {subscriptionPrices && getStarsAmount() > 0 && (
                                <span style={{ marginLeft: '8px' }}>
                                    ({getStarsAmount()} Stars)
                                </span>
                            )}
                        </>
                    )}
                </Button>

                <div style={{ marginTop: '16px' }}>
                    <Text style={{ color: 'var(--tg-theme-hint-color)', fontSize: '12px' }}>
                        {t('telegramStars.securePayment')}
                    </Text>
                </div>
            </div>
        </Card>
    );
};

export default TelegramStarsPaymentForm; 