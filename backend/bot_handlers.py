import asyncio
import random

from aiogram import F, Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from celery_config import celery_app
from constants import ADMIN_IDS, SITE_URL, WELCOME_MESSAGES
from db_com import (
    UserStates,
    change_notify,
    get_user_notify,
    handle_bot_blocked_error,
    save_user,
    select_user,
    select_users,
)
from logger_config import logger
from stars import create_stars_invoice

# Клавиатуры (можно вынести в constants, если используются в нескольких местах)
reply_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Open app", web_app=WebAppInfo(url=SITE_URL))],
    ],
    resize_keyboard=True,
)

admin_reply_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Open app", web_app=WebAppInfo(url=SITE_URL))],
        [KeyboardButton(text="📣 Рассылка")],
        [KeyboardButton(text="Тест рассылки")],
        [KeyboardButton(text="Тест отключение подписок")],
    ],
    resize_keyboard=True,
)

hello_inline_keyboard = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text="🔥 open mini app", web_app=WebAppInfo(url=SITE_URL))]
    ]
)


def create_router():
    router = Router()

    @router.message(Command("start"))
    async def send_welcome(message: Message):
        user = message.from_user
        logger.info(
            f"Новый пользователь! id {user.id} @{user.username} {user.first_name} {user.last_name} LANG {user.language_code}"
        )
        existing_user = await select_user(user.id)
        is_new_user = existing_user is None
        await save_user(
            user.id, user.username, user.first_name, user.last_name, user.language_code, None
        )
        user_lang = user.language_code if user.language_code in WELCOME_MESSAGES else "en"
        welcome_text = random.choice(WELCOME_MESSAGES[user_lang])
        logger.debug(f"Отправка приветственного сообщения на языке {user_lang}")
        await message.answer("Hello!", reply_markup=reply_keyboard)
        if is_new_user:
            logger.info(f"Отправка специального приветствия новому пользователю {user.id}")
            await message.answer("🎉 Добро пожаловать в StoryCheck! Мы рады видеть вас впервые!")
        await message.answer(f"{welcome_text}\n", reply_markup=hello_inline_keyboard)

        for admin in ADMIN_IDS:
            if message.from_user.id == admin:
                logger.info(f"Отправка админ-функций пользователю {admin}")
                await message.answer("Админ функции", reply_markup=admin_reply_keyboard)

    @router.message(Command("buy"))
    async def buy_subscription(message: types.Message):
        await create_stars_invoice(message)

    @router.message(F.text == "📣 Рассылка")
    async def mailing(message: types.Message, state: FSMContext):
        logger.info(f"Выбрана рассылка от {message.from_user.username}")
        buttons = []
        buttons.append([types.InlineKeyboardButton(text="Отменить", callback_data="cancel")])
        keyboard = types.InlineKeyboardMarkup(inline_keyboard=buttons)
        await message.answer(
            "Отправьте сообщение для рассылки. Внимание! Отправленную рассылку удалить <b>невозможно</b>",
            reply_markup=keyboard,
        )
        await state.set_state(UserStates.mail)

    @router.message(UserStates.mail, flags={"long_operation": "typing"})
    async def mail_on(message: types.Message, state: FSMContext):
        logger.info(f"Начало рассылки сообщения: {message.html_text}")
        await state.clear()
        users = await select_users()
        logger.debug(f"Получено {len(users)} пользователей для рассылки")
        for admin in ADMIN_IDS:
            if admin == message.from_user.id:
                for i, user in enumerate(users):
                    try:
                        logger.debug(
                            f"Отправка сообщения пользователю {user.telegram_id} ({i + 1}/{len(users)})"
                        )
                        await message.bot.send_message(user.telegram_id, message.html_text)

                        # ИСПРАВЛЕНО: Добавлена задержка для избежания rate limiting
                        if i < len(users) - 1:  # Не ждем после последнего сообщения
                            await asyncio.sleep(0.1)  # 100ms между сообщениями

                    except Exception as e:
                        logger.error(f"Рассылка не удалась. Исключение {e}. User {user.id}")
                        await handle_bot_blocked_error(user.telegram_id, e)
                        # Дополнительная задержка после ошибки
                        await asyncio.sleep(1.0)
        logger.info(f"Рассылка с сообщением\n{message.html_text}\nзавершена!")
        return

    @router.message(F.text == "Тест рассылки")
    async def test_mailing(message: types.Message):
        logger.info(f"Запущена тестовая рассылка от {message.from_user.username}")

        # Проверяем права администратора
        if message.from_user.id not in ADMIN_IDS:
            await message.answer("У вас нет прав на запуск рассылки")
            return

        try:
            # Ставим задачу в очередь Celery
            celery_app.send_task("tasks.send_notifications")
            await message.answer("✅ Тестовая рассылка успешно запущена в фоновом режиме.")
            logger.info(
                f"Администратор {message.from_user.id} запустил задачу tasks.send_notifications"
            )
        except Exception as e:
            logger.error(f"Не удалось запустить задачу send_notifications: {e}", exc_info=True)
            await message.answer("❌ Ошибка при запуске рассылки. Проверьте логи Celery.")

    @router.message(F.text == "Тест отключение подписок")
    async def disable_unsubscribed_notifications(message: types.Message):
        logger.info(
            f"Запрошено отключение уведомлений для неподписанных от {message.from_user.username} (ID: {message.from_user.id})"
        )

        # Проверяем, что команду отправляет админ
        if message.from_user.id not in ADMIN_IDS:
            await message.answer("❌ У вас нет прав для выполнения этой команды")
            logger.warning(
                f"Попытка выполнения команды отключения уведомлений от неавторизованного пользователя {message.from_user.id}"
            )
            return

        try:
            # Отправляем сообщение о начале процесса
            status_message = await message.answer(
                "🔄 Начинаю отключение уведомлений для пользователей без подписки..."
            )

            # Импортируем функцию и выполняем отключение
            from db_com import disable_notifications_for_unsubscribed

            result = await disable_notifications_for_unsubscribed()

            if result["success"]:
                success_text = (
                    f"✅ Операция завершена!\n\n"
                    f"📊 Результат:\n"
                    f"• Отключено уведомлений: {result['disabled_count']} пользователей\n"
                    f"• Отправлено уведомлений о подписке: {result['notified_count']} пользователей\n"
                    f"• Статус: {result['message']}\n\n"
                    f"💎 Пользователям отправлено предложение купить подписку\n"
                    f"🎯 Теперь уведомления получают только пользователи с активной подпиской"
                )
                await status_message.edit_text(success_text)
                logger.info(
                    f"Админ {message.from_user.id} успешно отключил уведомления для {result['disabled_count']} пользователей"
                )
            else:
                await status_message.edit_text(
                    f"❌ Ошибка при выполнении операции: {result.get('message', 'Неизвестная ошибка')}"
                )

        except Exception as e:
            logger.error(f"Ошибка при отключении уведомлений: {e}")
            await message.answer(f"❌ Произошла ошибка при выполнении команды: {str(e)}")
        return

    # @router.message(F.text == "🔥 root vpn")
    # async def handle_root_vpn(message: types.Message):
    #     user_lang = message.from_user.language_code if message.from_user.language_code in HI_ROOT_VPN_MESSAGES else "en"
    #     text_rv = HI_ROOT_VPN_MESSAGES[user_lang]
    #     try:
    #         await message.answer(text_rv, reply_markup=vpn_inline_keyboard)
    #     except Exception as e:
    #         logger.error(f'Error sending message: {e}')
    #         await handle_bot_blocked_error(message.from_user.id, e)

    @router.message(Command("notify"))
    async def notify_command(message: Message):
        user_id = message.from_user.id
        result = await change_notify(user_id)
        if result:
            user_info = await get_user_notify(user_id)
            if user_info and user_info.get("notify"):
                await message.answer(
                    "Уведомления включены. Теперь вы будете получать оповещения о новых историях."
                )
            else:
                await message.answer(
                    "Уведомления отключены. Вы больше не будете получать оповещения о новых историях."
                )
        else:
            await message.answer("Не удалось изменить статус уведомлений. Попробуйте позже.")

    return router
