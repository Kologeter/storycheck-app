import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

// Импорт переводов
import translationEN from './locales/translationEN.json';
import translationRU from './locales/translationRU.json';
// import translationDE from './locales/de/translation.json';
import translationES from './locales/translationES.json';
import translationAR from './locales/translationAR.json';
import translationIT from './locales/translationIT.json';

// Ресурсы переводов
const resources = {
    en: { translation: translationEN },
    ru: { translation: translationRU },
    // de: { translation: translationDE },
    it: { translation: translationIT },
    es: { translation: translationES },
    ar: { translation: translationAR }
};

// Функция для определения языка пользователя
const getUserLanguage = () => {
    let userLanguage = 'en'; // значение по умолчанию
    try {
        // Более совместимый подход без использования optional chaining
        if (window.Telegram && window.Telegram.WebApp) {
            const tg = window.Telegram.WebApp;
            // Пытаемся получить язык пользователя из данных Telegram
            if (tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.language_code) {
                userLanguage = tg.initDataUnsafe.user.language_code;
            }
        }
    } catch (error) {
        // В случае ошибки оставляем значение 'en'
        console.warn('Error getting user language from Telegram WebApp:', error);
        userLanguage = 'en';
    }

    // Если полученный язык не поддерживается, используем 'en'
    if (!resources[userLanguage]) {
        userLanguage = 'en';
    }

    return userLanguage;
};

// Используем значение по умолчанию для начальной инициализации
let userLanguage = 'en';

// Инициализируем i18n с языком по умолчанию
i18n.use(initReactI18next).init({
    resources,
    lng: userLanguage,
    fallbackLng: 'en',
    interpolation: {
        escapeValue: false
    }
});

// После загрузки DOM пытаемся получить язык пользователя из Telegram WebApp
// и обновляем язык если нужно
if (typeof document !== 'undefined') {
    // Если мы в браузере, ждем загрузки DOM
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => {
            // Даем время для загрузки Telegram WebApp SDK
            setTimeout(() => {
                const detectedLanguage = getUserLanguage();
                if (detectedLanguage !== userLanguage) {
                    i18n.changeLanguage(detectedLanguage);
                }
            }, 100);
        });
    } else {
        // DOM уже загружен
        setTimeout(() => {
            const detectedLanguage = getUserLanguage();
            if (detectedLanguage !== userLanguage) {
                i18n.changeLanguage(detectedLanguage);
            }
        }, 100);
    }
}


export default i18n;
