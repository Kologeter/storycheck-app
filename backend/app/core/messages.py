"""Localized subscription-prompt copy (moved from db_com.py, Phase 1 split).

Pure i18n text builders — `language_code -> str`, English fallback. No DB or bot dependency; the
bot-sending orchestration that uses them stays in db_com. db_com.py re-exports these.
"""


def get_subscription_message(language_code: str = "en") -> str:
    """
    Возвращает сообщение о подписке на указанном языке
    """
    messages = {
        "ru": (
            "⏰ Ваша пробная подписка истекла. Функции:\n\n"
            "🔔 Уведомления о новых историях\n"
            "💾 Сохранение историй прямо в Telegram\n"
            "🎯 Премиум поддержка\n"
            "⚡ Ускоренные загрузки историй\n"
            "🚫 Отсутствие рекламы\n\n"
            "💎 Купить подписку прямо сейчас!"
        ),
        "en": (
            "⏰ Your trial subscription has expired. Features:\n\n"
            "🔔 Notifications about new stories\n"
            "💾 Save stories directly to Telegram\n"
            "🎯 Premium support\n"
            "⚡ Accelerated story downloads\n"
            "🚫 No ads\n\n"
            "💎 Buy subscription right now!"
        ),
        "es": (
            "⏰ Tu suscripción de prueba ha expirado. Funciones:\n\n"
            "🔔 Notificaciones sobre nuevas historias\n"
            "💾 Guardar historias directamente en Telegram\n"
            "🎯 Soporte premium\n"
            "⚡ Descargas aceleradas de historias\n"
            "🚫 Sin anuncios\n\n"
            "💎 ¡Compra la suscripción ahora mismo!"
        ),
        "de": (
            "⏰ Ihr Probe-Abo ist abgelaufen. Funktionen:\n\n"
            "🔔 Benachrichtigungen über neue Stories\n"
            "💾 Stories direkt in Telegram speichern\n"
            "🎯 Premium-Support\n"
            "⚡ Beschleunigte Story-Downloads\n"
            "🚫 Keine Werbung\n\n"
            "💎 Abonnement jetzt kaufen!"
        ),
        "fr": (
            "⏰ Votre abonnement d'essai a expiré. Fonctionnalités:\n\n"
            "🔔 Notifications sur les nouvelles histoires\n"
            "💾 Sauvegarder les histoires directement dans Telegram\n"
            "🎯 Support premium\n"
            "⚡ Téléchargements d'histoires accélérés\n"
            "🚫 Pas de publicité\n\n"
            "💎 Acheter un abonnement maintenant!"
        ),
        "it": (
            "⏰ Il tuo abbonamento di prova è scaduto. Funzioni:\n\n"
            "🔔 Notifiche sulle nuove storie\n"
            "💾 Salva storie direttamente in Telegram\n"
            "🎯 Supporto premium\n"
            "⚡ Download accelerati delle storie\n"
            "🚫 Nessuna pubblicità\n\n"
            "💎 Acquista l'abbonamento ora!"
        ),
        "pt-br": (
            "⏰ Sua assinatura de teste expirou. Recursos:\n\n"
            "🔔 Notificações sobre novas histórias\n"
            "💾 Salvar histórias diretamente no Telegram\n"
            "🎯 Suporte premium\n"
            "⚡ Downloads acelerados de histórias\n"
            "🚫 Sem anúncios\n\n"
            "💎 Compre a assinatura agora!"
        ),
        "tr": (
            "⏰ Deneme aboneliğinizin süresi doldu. Özellikler:\n\n"
            "🔔 Yeni hikayeler hakkında bildirimler\n"
            "💾 Hikayeleri doğrudan Telegram'a kaydet\n"
            "🎯 Premium destek\n"
            "⚡ Hızlandırılmış hikaye indirmeleri\n"
            "🚫 Reklam yok\n\n"
            "💎 Şimdi abonelik satın al!"
        ),
        "uz": (
            "⏰ Sizning sinov obunangiz tugadi. Funksiyalar:\n\n"
            "🔔 Yangi hikoyalar haqida bildirishnomalar\n"
            "💾 Hikoyalarni to'g'ridan-to'g'ri Telegramga saqlash\n"
            "🎯 Premium qo'llab-quvvatlash\n"
            "⚡ Tezlashtirilgan hikoya yuklamalari\n"
            "🚫 Reklamasiz\n\n"
            "💎 Hoziroq obuna sotib oling!"
        ),
        "ar": (
            "⏰ انتهت صلاحية اشتراكك التجريبي. الميزات:\n\n"
            "🔔 إشعارات حول القصص الجديدة\n"
            "💾 حفظ القصص مباشرة في تيليجرام\n"
            "🎯 الدعم المميز\n"
            "⚡ تحميلات القصص المتسارعة\n"
            "🚫 بدون إعلانات\n\n"
            "💎 اشتري الاشتراك الآن!"
        ),
        "uk": (
            "⏰ Термін дії вашої пробної підписки закінчився. Функції:\n\n"
            "🔔 Сповіщення про нові історії\n"
            "💾 Збереження історій прямо в Telegram\n"
            "🎯 Преміум підтримка\n"
            "⚡ Прискорені завантаження історій\n"
            "🚫 Відсутність реклами\n\n"
            "💎 Купити підписку прямо зараз!"
        ),
    }

    # Возвращаем сообщение на языке пользователя или английском по умолчанию
    return messages.get(language_code, messages["en"])


def get_subscription_button_text(language_code: str = "en") -> str:
    """
    Возвращает текст кнопки подписки на указанном языке
    """
    button_texts = {
        "ru": "💎 Купить подписку",
        "en": "💎 Buy Subscription",
        "es": "💎 Comprar Suscripción",
        "de": "💎 Abo kaufen",
        "fr": "💎 Acheter Abonnement",
        "it": "💎 Acquista Abbonamento",
        "pt-br": "💎 Comprar Assinatura",
        "tr": "💎 Abonelik Satın Al",
        "uz": "💎 Obuna Sotib Olish",
        "ar": "💎 شراء الاشتراك",
        "uk": "💎 Купити підписку",
    }

    return button_texts.get(language_code, button_texts["en"])
