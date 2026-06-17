// Pure pricing / region helpers extracted from App.jsx.
import logger from './logger';

const CURRENCY_SYMBOLS = {
    RUB: '₽',
    USD: '$',
    EUR: '€',
    SAR: ' ريال',
    GBP: '£',
};

// Форматирование цены с валютой (символ до/после в зависимости от валюты).
export const formatPrice = (price, currency) => {
    const symbol = CURRENCY_SYMBOLS[currency] || currency;

    if (currency === 'SAR') {
        return `${price}${symbol}`;
    }
    if (currency === 'USD' || currency === 'EUR' || currency === 'GBP') {
        return `${symbol}${price}`;
    }
    return `${price}${symbol}`;
};

// Текст скидки в зависимости от языка.
export const getDiscountText = (language) => {
    const discountTexts = {
        ru: 'Скидка 33% только сегодня!',
        en: '33% OFF today only!',
        es: '¡33% de descuento solo hoy!',
        it: '33% di sconto solo oggi!',
        ar: 'خصم 33% لليوم فقط!',
    };
    return discountTexts[language] || discountTexts.en;
};

// Текст кнопки покупки.
export const getBuyButtonText = (price, currency, language) => {
    const formattedPrice = formatPrice(price, currency);
    const buttonTexts = {
        ru: `Получить Premium за ${formattedPrice}`,
        en: `Get Premium for ${formattedPrice}`,
        es: `Obtener Premium por ${formattedPrice}`,
        it: `Ottieni Premium per ${formattedPrice}`,
        ar: `احصل على المميز مقابل ${formattedPrice}`,
    };
    return buttonTexts[language] || buttonTexts.en;
};

const CIS_COUNTRIES = ['RU', 'BY', 'KZ', 'KG', 'UZ', 'TJ', 'TM', 'AM', 'AZ', 'GE', 'MD'];

// Определение региона СНГ.
export const isCISRegion = (countryCode) => CIS_COUNTRIES.includes(countryCode);

// Рекомендуемый способ оплаты (Robokassa для всех регионов).
export const getRecommendedPaymentMethod = () => 'robokassa';

// Конвертация валют в поддерживаемые Robokassa (RUB, USD, EUR).
export const convertCurrencyForRobokassa = (price, currency, country) => {
    const getRobokassaCurrency = (c) => {
        const europeanCountries = [
            'DE', 'FR', 'IT', 'ES', 'NL', 'BE', 'AT', 'PT', 'IE', 'GR',
            'FI', 'LU', 'CY', 'MT', 'SI', 'SK', 'EE', 'LV', 'LT',
        ];
        if (c === 'RU') return 'RUB';
        if (europeanCountries.includes(c)) return 'EUR';
        return 'USD';
    };

    const robokassaCurrency = getRobokassaCurrency(country);

    // Если валюта уже подходящая для Robokassa, возвращаем как есть.
    if (currency === robokassaCurrency) {
        return { price, currency };
    }

    // Примерные курсы конвертации (в продакшене лучше получать актуальные).
    const exchangeRates = {
        SAR_USD: 0.27,
        RUB_USD: 0.011,
        EUR_USD: 1.08,
        USD_EUR: 0.92,
        SAR_EUR: 0.25,
        RUB_EUR: 0.010,
        USD_RUB: 95,
        EUR_RUB: 103,
        SAR_RUB: 25,
    };

    const conversionKey = `${currency}_${robokassaCurrency}`;
    const rate = exchangeRates[conversionKey];

    if (rate) {
        const convertedPrice = Math.round(price * rate * 100) / 100;
        logger.log(`💱 Конвертация для Robokassa: ${price} ${currency} → ${convertedPrice} ${robokassaCurrency} (курс: ${rate})`);
        return { price: convertedPrice, currency: robokassaCurrency };
    }

    logger.warn(`⚠️ Курс конвертации ${conversionKey} не найден, используем исходную цену в USD`);
    return { price, currency: 'USD' };
};
