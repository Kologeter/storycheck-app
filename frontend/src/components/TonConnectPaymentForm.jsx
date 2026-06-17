import React, { useState, useEffect } from 'react';
import { Button, Card, message } from 'antd';
import { useTranslation } from 'react-i18next';
import { useTonConnectUI, useTonWallet } from '@tonconnect/ui-react';
import TonConnectButtonComponent from './TonConnectButton';
import { trackPaymentStart, trackPaymentSuccess, trackPaymentError, trackPaymentMethodSelect } from '../utils/tgAnalytics';
import { SITE_BASE, TON_RECIPIENT } from '../config';
import { Address, toNano } from '@ton/core';

const TonConnectPaymentForm = ({ subscriptionPrices, onSuccess, onError }) => {
    const { t } = useTranslation();
    const [tonConnectUI] = useTonConnectUI();
    const wallet = useTonWallet();
    const [isProcessing, setIsProcessing] = useState(false);
    const [transactionHash, setTransactionHash] = useState(null);
    // Цена в TON и USD, полученная с бэкенда (учитывает регион/валюту),
    // вместо пересчёта по захардкоженному курсу из (любой) валюты как из USD.
    const [tonPrice, setTonPrice] = useState(null);
    const [tonPriceUsd, setTonPriceUsd] = useState(null);

    // Адрес получателя — задаётся через REACT_APP_TON_RECIPIENT
    const RECIPIENT_ADDRESS = TON_RECIPIENT;

    // Берём актуальную цену в TON с сервера по user_id.
    useEffect(() => {
        const userId = subscriptionPrices?.user_id;
        if (!userId) return;
        let cancelled = false;
        (async () => {
            try {
                const resp = await fetch(`${SITE_BASE}/api/subscription/price/ton`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ user_id: userId })
                });
                const data = await resp.json();
                if (!cancelled && data && data.price) {
                    setTonPrice(Number(data.price));
                    setTonPriceUsd(data.price_usd ?? null);
                }
            } catch (e) {
                console.error('Не удалось получить цену в TON:', e);
            }
        })();
        return () => { cancelled = true; };
    }, [subscriptionPrices]);

    // Проверяем статус транзакции
    const checkTransactionStatus = async (txHash, retries = 0) => {
        const maxRetries = 10;
        const delay = 3000; // 3 секунды между проверками

        try {
            const response = await fetch(`${SITE_BASE}/api/ton-transaction-status`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    transaction_hash: txHash,
                    user_id: subscriptionPrices.user_id
                })
            });

            const data = await response.json();
            
            if (data.status === 'confirmed') {
                return { success: true, data };
            } else if (data.status === 'pending' && retries < maxRetries) {
                // Ждем и проверяем снова
                await new Promise(resolve => setTimeout(resolve, delay));
                return checkTransactionStatus(txHash, retries + 1);
            } else if (data.status === 'failed') {
                return { success: false, error: 'Transaction failed' };
            } else {
                return { success: false, error: 'Transaction timeout' };
            }
        } catch (error) {
            if (retries < maxRetries) {
                await new Promise(resolve => setTimeout(resolve, delay));
                return checkTransactionStatus(txHash, retries + 1);
            }
            return { success: false, error: error.message };
        }
    };

    const handleTonPayment = async () => {
        if (!wallet) {
            message.error(t('tonconnect.walletRequired'));
            return;
        }

        setIsProcessing(true);
        
        // Отправляем событие выбора способа оплаты
        trackPaymentMethodSelect('ton_connect');

        try {
            if (!tonPrice || tonPrice <= 0) {
                message.error(t('tonconnect.priceUnavailable', 'Цена в TON недоступна, попробуйте позже'));
                setIsProcessing(false);
                return;
            }
            if (!RECIPIENT_ADDRESS) {
                message.error('TON recipient is not configured');
                setIsProcessing(false);
                return;
            }
            const tonAmount = tonPrice;
            // Отправляем событие начала оплаты
            trackPaymentStart('ton_connect', tonAmount, 'TON');
            
            // Преобразуем в формат наноТОН
            const amount = toNano(tonAmount.toString()).toString();
            
            // Парсим адрес в корректном формате
            const recipient = Address.parse(RECIPIENT_ADDRESS)
            .toString({ bounceable: false, urlSafe: true, testOnly: false });
            
            // Создаем уникальный ID для транзакции
            const paymentId = `payment_${Date.now()}_${Math.random().toString(36).slice(2, 11)}`;            
            // Создаем транзакцию
            const transaction = {
                validUntil: Math.floor(Date.now() / 1000) + 300, // 5 минут
                messages: [
                    {
                address: recipient,
                amount
                // НЕ добавляем payload/stateInit для простого перевода
                }
            ]
            };
            
            console.log('Транзакция ->', transaction);

            // Отправляем транзакцию
            const result = await tonConnectUI.sendTransaction(transaction);
            
            if (!result?.boc) {
                throw new Error('Transaction failed to send');
            }
            
            // Сохраняем BOC транзакции
            const txHash = result.boc; // это не хеш, а BOC; храним как есть
            setTransactionHash(txHash);
                
            // Сначала уведомляем сервер о начале транзакции
            await notifyServerAboutPayment(result, subscriptionPrices, paymentId, 'pending');
            
            message.loading(t('tonconnect.verifying'), 0);
            
            // Проверяем статус транзакции
            const statusResult = await checkTransactionStatus(txHash);
            
            message.destroy(); // Убираем loading сообщение
            
            if (!statusResult.success) {
                throw new Error(statusResult.error || 'Transaction verification failed');
            }
            
            // Уведомляем сервер об успешной оплате
            await notifyServerAboutPayment(result, subscriptionPrices, paymentId, 'confirmed');
            
            // Отправляем событие успешной оплаты
            trackPaymentSuccess('ton_connect', tonAmount, 'TON', txHash);
            
            message.success(t('tonconnect.success'));
            if (onSuccess) {
                onSuccess(statusResult.data);
            }
        } catch (error) {
            console.error('TON payment error:', error);
            message.destroy(); // Убираем loading сообщение
            
            // Отправляем событие ошибки оплаты
            trackPaymentError('ton_connect', error.message || 'Unknown error');
            
            let errorMessage = t('tonconnect.error');
            
            if (error.message?.includes('insufficient')) {
                errorMessage = t('tonconnect.insufficientFunds');
            } else if (error.message?.includes('cancelled') || error.message?.includes('canceled')) {
                errorMessage = t('tonconnect.transactionCancelled');
            } else if (error.message?.includes('timeout')) {
                errorMessage = t('tonconnect.transactionTimeout');
            } else if (error.message?.includes('Payload is invalid')) {
                errorMessage = 'Некорректный payload или адрес/amount';
            }
            
            message.error(errorMessage);
            if (onError) {
                onError(error);
            }
        } finally {
            setIsProcessing(false);
            setTransactionHash(null);
        }
    };

    const notifyServerAboutPayment = async (transactionResult, prices, paymentId, status) => {
        try {
            const response = await fetch(`${SITE_BASE}/api/ton-payment`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    transaction: transactionResult,
                    payment_id: paymentId,
                    user_id: prices.user_id,
                    price: prices.price,
                    currency: 'TON',
                    amount: tonPrice,
                    status: status,
                    wallet_address: wallet?.account?.address,
                        // Добавляем идентификатор, чтобы серверная часть могла сопоставить платеж
                        payment_type: 'subscription',
                        timestamp: Date.now()
                    })
                });            if (!response.ok) {
                throw new Error('Server notification failed');
            }

            return await response.json();
        } catch (error) {
            console.error('Failed to notify server about TON payment:', error);
            throw error;
        }
    };

    return (
        <Card style={{ backgroundColor: 'var(--tg-theme-secondary-bg-color)' }}>
            <div style={{ textAlign: 'center', marginBottom: '16px' }}>
                <div style={{ fontSize: '24px', marginBottom: '8px' }}>💎</div>
                <p style={{ color: 'var(--tg-theme-text-color)', margin: '0', fontSize: '14px' }}>
                    {t('tonconnect.description')}
                </p>
            </div>

            {subscriptionPrices && (
                <div style={{ 
                    textAlign: 'center', 
                    marginBottom: '16px',
                    padding: '12px',
                    backgroundColor: 'var(--tg-theme-bg-color)',
                    borderRadius: '8px',
                    border: '1px solid var(--tg-theme-section-separator-color)'
                }}>
                    <div style={{ color: 'var(--tg-theme-text-color)', fontSize: '18px', fontWeight: 'bold' }}>
                        {tonPrice != null ? tonPrice : '…'} TON
                    </div>
                    <div style={{ color: 'var(--tg-theme-hint-color)', fontSize: '12px' }}>
                        {tonPriceUsd != null ? `≈ $${tonPriceUsd} USD` : ''}
                    </div>
                </div>
            )}

            {wallet ? (
                <div style={{ marginBottom: '16px' }}>
                    <div style={{ 
                        padding: '8px 12px', 
                        backgroundColor: 'var(--tg-theme-bg-color)',
                        borderRadius: '6px',
                        fontSize: '12px',
                        color: 'var(--tg-theme-hint-color)',
                        textAlign: 'center'
                    }}>
                        💰 {t('tonconnect.connectWallet')}: {wallet.account.address.slice(0, 6)}...{wallet.account.address.slice(-4)}
                    </div>
                </div>
            ) : (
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
            )}

            <Button
                type="primary"
                onClick={handleTonPayment}
                size="large"
                block
                disabled={!wallet || isProcessing}
                loading={isProcessing}
                style={{
                    height: '50px',
                    fontSize: '18px',
                    fontWeight: 'bold',
                    backgroundColor: wallet ? 'var(--tg-theme-button-color)' : 'var(--tg-theme-hint-color)',
                    borderColor: wallet ? 'var(--tg-theme-button-color)' : 'var(--tg-theme-hint-color)',
                    color: wallet ? 'var(--tg-theme-button-text-color)' : 'var(--tg-theme-bg-color)'
                }}
            >
                {isProcessing ? (
                    transactionHash ? t('tonconnect.verifying') : t('tonconnect.processing')
                ) : wallet ? (
                    `💎 ${t('tonconnect.payWithTon')}`
                ) : (
                    t('tonconnect.connectFirst')
                )}
            </Button>

            <div style={{ 
                textAlign: 'center', 
                marginTop: '12px',
                fontSize: '12px',
                color: 'var(--tg-theme-hint-color)'
            }}>
                {t('tonconnect.securePayment')}
            </div>
        </Card>
    );
};

export default TonConnectPaymentForm; 