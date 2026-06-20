"""Payment activation + webhook helpers (moved from main.py, Phase 1).

Holds the per-provider webhook handlers (robokassa/stripe/telegram-stars/telegram-payment/ton)
behind the unified dispatcher, plus the subscription-activation and admin-notify helpers.
"""

# Legacy glue over webhook payloads: Starlette FormData.get() is typed UploadFile|str|None,
# request.client may be None, and the stripe stubs omit stripe.error — all fine at runtime.
# mypy: disable-error-code="arg-type, union-attr, attr-defined"

import hashlib
import json
from datetime import datetime, timedelta

import stripe
from fastapi import Request
from fastapi.responses import JSONResponse, PlainTextResponse

from app.bot.instance import get_bot
from app.core.config import settings
from app.core.logging import logger
from app.repositories.payment_repo import (
    get_telegram_stars_payment,
    get_telegram_stars_payments_by_user,
    update_telegram_stars_payment_status,
)
from app.repositories.subscription_repo import update_user_subscription
from app.services.notification_service import manager
from app.services.ton_service import verify_ton_transaction
from db_com import (
    check_user_subscription,
    claim_payment,
    handle_bot_blocked_error,
    is_payment_processed,
    release_payment_claim,
    save_payment,
    select_user,
)


async def activate_subscription_for_stars_payment(user_id: int, amount_usd: float):
    """
    Активирует подписку для пользователя после подтвержденного Telegram Stars платежа.
    """
    probation_days = settings().probation_period_days
    try:
        user = await select_user(user_id)
        if not user:
            logger.error(
                f"Пользователь {user_id} не найден при активации подписки (Telegram Stars)"
            )
            return

        # Проверяем, есть ли уже активная подписка
        if await check_user_subscription(user_id):
            logger.info(f"У пользователя {user_id} уже есть активная подписка")
            return

        # Активируем подписку
        subscription_end_date = datetime.utcnow() + timedelta(days=probation_days)
        await update_user_subscription(user_id, subscription_end_date)

        # Отправляем уведомление пользователю
        language_code = user.language_code or "en"
        messages = {
            "ru": f"⭐ Поздравляем! Ваша подписка активирована на {probation_days} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Спасибо за использование Telegram Stars!",
            "en": f"⭐ Congratulations! Your subscription has been activated for {probation_days} days until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Thank you for using Telegram Stars!",
            "es": f"⭐ ¡Felicitaciones! Tu suscripción ha sido activada por {probation_days} días hasta el {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. ¡Gracias por usar Telegram Stars!",
            "it": f"⭐ Congratulazioni! Il tuo abbonamento è stato attivato per {probation_days} giorni fino al {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Grazie per aver usato Telegram Stars!",
            "uz": f"⭐ Табриклаймиз! Сизнинг обунангиз {probation_days} кунга {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC гача фаоллаштирилди. Telegram Stars ишлатганингиз учун рахмат!",
        }

        message = messages.get(language_code, messages["en"])

        try:
            await get_bot().send_message(chat_id=user_id, text=message)
            logger.info(
                f"Отправлено уведомление о подписке пользователю {user_id} (Telegram Stars)"
            )
        except Exception as e:
            logger.error(f"Не удалось отправить уведомление пользователю {user_id}: {e}")
            await handle_bot_blocked_error(user_id, e)

        # Отправляем WebSocket уведомление
        success_message = f"Telegram Stars payment successful! Your subscription is activated until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC."

        await manager.send_payment_success(user_id, success_message)
        await manager.broadcast_payment_success(success_message)

        logger.info(
            f"Подписка активирована для пользователя {user_id} до {subscription_end_date} (Telegram Stars)"
        )

    except Exception as e:
        logger.error(
            f"Ошибка при активации подписки для пользователя {user_id} (Telegram Stars): {e}"
        )
        raise


async def notify_admins_payment_failed(
    out_sum: str, invid: str, user_id: int, reason: str, raw_data: dict | None = None
):
    """
    Отправляет уведомление администраторам о неудачной оплате
    """
    try:
        # Формируем сообщение для админов
        admin_message = (
            "🚨 <b>НЕУДАЧНАЯ ОПЛАТА ROBOKASSA</b>\n\n"
            f"💰 <b>Сумма:</b> {out_sum}\n"
            f"📝 <b>InvId:</b> {invid}\n"
            f"👤 <b>Пользователь:</b> {user_id}\n"
            f"❌ <b>Причина:</b> {reason}\n"
            f"⏰ <b>Время:</b> {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC\n"
        )

        if raw_data:
            admin_message += f"\n📋 <b>Данные:</b>\n<code>{raw_data}</code>"

        # Отправляем всем администраторам
        for admin_id in settings().admin_ids:
            try:
                await get_bot().send_message(
                    chat_id=admin_id, text=admin_message, parse_mode="HTML"
                )
                logger.info(f"Уведомление о неудачной оплате отправлено администратору {admin_id}")
            except Exception as e:
                logger.error(f"Ошибка отправки уведомления администратору {admin_id}: {e}")
                # Используем универсальную функцию для обработки блокировки
                await handle_bot_blocked_error(admin_id, e)

        return True

    except Exception as e:
        logger.error(f"Ошибка при отправке уведомлений администраторам о неудачной оплате: {e}")
        return False


async def activate_subscription_for_ton_payment(user_id: int, amount_usd: float):
    """
    Активирует подписку для пользователя после подтвержденного TON платежа.
    """
    probation_days = settings().probation_period_days
    try:
        user = await select_user(user_id)
        if not user:
            logger.error(f"Пользователь {user_id} не найден при активации подписки")
            return

        # Проверяем, есть ли уже активная подписка
        if await check_user_subscription(user_id):
            logger.info(f"У пользователя {user_id} уже есть активная подписка")
            return

        # Активируем подписку
        subscription_end_date = datetime.utcnow() + timedelta(days=probation_days)
        await update_user_subscription(user_id, subscription_end_date)

        # Отправляем уведомление пользователю
        language_code = user.language_code or "en"
        messages = {
            "ru": f"🎉 Поздравляем! Ваша подписка активирована на {probation_days} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Наслаждайтесь!",
            "en": f"🎉 Congratulations! Your subscription has been activated for {probation_days} days until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Enjoy!",
            "es": f"🎉 ¡Felicitaciones! Tu suscripción ha sido activada por {probation_days} días hasta el {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. ¡Disfrútala!",
            "it": f"🎉 Congratulazioni! Il tuo abbonamento è stato attivato per {probation_days} giorni fino al {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Divertiti!",
            "uz": f"🎉 Табриклаймиз! Сизнинг обунангиз {probation_days} кунга {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC гача фаоллаштирилди. Бахр олинг!",
        }

        message = messages.get(language_code, messages["en"])

        try:
            await get_bot().send_message(chat_id=user_id, text=message)
            logger.info(f"Отправлено уведомление о подписке пользователю {user_id}")
        except Exception as e:
            logger.error(f"Не удалось отправить уведомление пользователю {user_id}: {e}")
            await handle_bot_blocked_error(user_id, e)

        # Отправляем WebSocket уведомление
        success_message = f"TON payment successful! Your subscription is activated until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC."

        await manager.send_payment_success(user_id, success_message)
        await manager.broadcast_payment_success(success_message)

        logger.info(f"Подписка активирована для пользователя {user_id} до {subscription_end_date}")

    except Exception as e:
        logger.error(f"Ошибка при активации подписки для пользователя {user_id}: {e}")
        raise


async def notify_admins_ton_payment_failed(
    amount: str, transaction_id: str, user_id: int, reason: str, raw_data: dict | None = None
):
    """
    Отправляет уведомление администраторам о неудачной оплате TON
    """
    try:
        # Формируем сообщение для админов
        admin_message = (
            "🚨 <b>НЕУДАЧНАЯ ОПЛАТА TON</b>\n\n"
            f"💰 <b>Сумма:</b> {amount}\n"
            f"📝 <b>Transaction ID:</b> {transaction_id}\n"
            f"👤 <b>Пользователь:</b> {user_id}\n"
            f"❌ <b>Причина:</b> {reason}\n"
            f"⏰ <b>Время:</b> {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC\n"
        )

        if raw_data:
            admin_message += f"\n📋 <b>Данные:</b>\n<code>{json.dumps(raw_data, indent=2, ensure_ascii=False)}</code>"

        # Отправляем всем администраторам
        for admin_id in settings().admin_ids:
            try:
                await get_bot().send_message(
                    chat_id=admin_id, text=admin_message, parse_mode="HTML"
                )
                logger.info(
                    f"Уведомление о неудачной оплате TON отправлено администратору {admin_id}"
                )
            except Exception as e:
                logger.error(f"Ошибка отправки уведомления TON администратору {admin_id}: {e}")
                # Используем универсальную функцию для обработки блокировки
                await handle_bot_blocked_error(admin_id, e)

        return True

    except Exception as e:
        logger.error(f"Ошибка при отправке уведомлений администраторам о неудачной оплате TON: {e}")
        return False


async def handle_ton_webhook(request: Request):
    """
    Обрабатывает webhook от TON Connect
    """
    claim_key = None  # bound here so the except can release the claim if activation fails
    granted = False  # True once the subscription grant is committed — never release the claim after
    try:
        # Получаем JSON данные из запроса
        webhook_data = await request.json()

        # Full payload at debug only — it carries tx hash / amounts (Phase 2 hygiene).
        logger.debug(f"Получен TON webhook: {webhook_data}")

        # Извлекаем данные из webhook
        transaction_hash = webhook_data.get("transaction_hash")
        amount = webhook_data.get("amount")  # Сумма в nanoTON
        payload = webhook_data.get("payload")  # Закодированный payload
        status = webhook_data.get("status", "success")

        if not all([transaction_hash, amount, payload]):
            logger.error("Недостаточно данных в TON webhook")
            return JSONResponse(status_code=400, content={"error": "Missing required fields"})

        # Декодируем payload
        try:
            import base64

            decoded_payload = base64.b64decode(payload).decode()
            payment_data = json.loads(decoded_payload)
        except Exception as e:
            logger.error(f"Ошибка декодирования payload TON: {e}")
            return JSONResponse(status_code=400, content={"error": "Invalid payload"})

        # Извлекаем данные пользователя
        user_id = payment_data.get("user_id")
        description = payment_data.get("description", "TON Payment")
        transaction_id = payment_data.get("transaction_id")

        if not user_id:
            logger.error("Отсутствует user_id в payload TON")
            return JSONResponse(status_code=400, content={"error": "Missing user_id"})

        try:
            user_id = int(user_id)
        except (ValueError, TypeError):
            logger.error(f"Некорректный user_id в payload TON: {user_id!r}")
            return JSONResponse(status_code=400, content={"error": "Invalid user_id"})
        amount_in_ton = int(amount) / 1_000_000_000  # Конвертируем nanoTON в TON

        logger.info(
            f"TON платеж успешен: Hash={transaction_hash}, Amount={amount_in_ton} TON, User={user_id}"
        )

        # On-chain проверка перед активацией (fail-closed)
        if not await verify_ton_transaction(transaction_hash, amount_in_ton):
            logger.error(f"TON транзакция не прошла on-chain проверку: {transaction_hash}")
            return JSONResponse(status_code=400, content={"error": "TON transaction not verified"})

        # Идемпотентность (anti-TOCTOU): атомарно столбим транзакцию перед активацией —
        # повторный/конкурентный TON-вебхук не зачислит подписку дважды.
        claim_key = transaction_id or transaction_hash
        if not await claim_payment(claim_key):
            logger.info(f"TON транзакция {claim_key} уже обрабатывается/обработана — пропускаем")
            return JSONResponse(content={"status": "already_processed"})

        # Получаем пользователя
        user = await select_user(user_id)

        if user:
            # Проверяем, есть ли у пользователя подписка или она истекла
            if user.subscription is None or user.subscription < datetime.utcnow():
                subscription_end_date = datetime.utcnow() + timedelta(
                    days=settings().probation_period_days
                )
                await update_user_subscription(user_id, subscription_end_date)
                granted = True  # grant committed — a later failure must NOT release the claim
                logger.info(
                    f"Для пользователя {user_id} активирована подписка до {subscription_end_date} (TON)."
                )

                # Определяем сообщение в зависимости от языка пользователя
                language_code = user.language_code or "en"
                probation_days = settings().probation_period_days
                messages = {
                    "ru": f"🎉 Поздравляем! Ваша подписка активирована на {probation_days} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Наслаждайтесь!",
                    "en": f"🎉 Congratulations! Your subscription has been activated for {probation_days} days until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Enjoy!",
                    "es": f"🎉 ¡Felicitaciones! Tu suscripción ha sido activada por {probation_days} días hasta el {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. ¡Disfrútala!",
                    "it": f"🎉 Congratulazioni! Il tuo abbonamento è stato attivato per {probation_days} giorni fino al {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Divertiti!",
                    "uz": f"🎉 Табриклаймиз! Сизнинг обунангиз {probation_days} кунга {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC гача фаоллаштирилди. Бахр олинг!",
                }

                message = messages.get(language_code, messages["en"])

                try:
                    await get_bot().send_message(chat_id=user_id, text=message)
                except Exception as e:
                    logger.error(
                        f"Не удалось отправить сообщение пользователю {user_id} о подписке (TON): {e}"
                    )
                    await handle_bot_blocked_error(user_id, e)
            else:
                logger.info(
                    f"У пользователя {user_id} уже есть активная подписка до {user.subscription}. Не активируем новую."
                )
        else:
            logger.warning(
                f"Пользователь с Telegram ID {user_id} не найден при обработке TON webhook."
            )

        # Сохраняем платеж в базу данных
        await save_payment(
            user_id=user_id,
            out_sum=f"{amount_in_ton:.9f}",  # Сохраняем с точностью до nanoTON
            inv_id=transaction_id or transaction_hash,
            fee="0",  # TON не предоставляет fee в webhook
            email="",
            payment_method="ton",
            inc_curr_label="TON",
            signature_value=transaction_hash,
            status="success",
            raw_data={
                "transaction_hash": transaction_hash,
                "amount_nanoton": amount,
                "amount_ton": amount_in_ton,
                "description": description,
                "payload": payment_data,
                "webhook_data": webhook_data,
            },
        )

        # Отправляем успешное сообщение через WebSocket
        success_message = (
            f"TON payment successful! Your subscription is activated until {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC."
            if user and user.subscription
            else "TON payment successful! Your subscription is activated."
        )

        # Send to specific user
        websocket_result = await manager.send_payment_success(user_id, success_message)
        if websocket_result:
            logger.info(
                f"Отправлено сообщение об успешной оплате TON через WebSocket пользователю {user_id}"
            )
        else:
            logger.warning(
                f"Не удалось отправить сообщение об успешной оплате TON через WebSocket пользователю {user_id}"
            )

        # Broadcast to all status connections
        broadcast_result = await manager.broadcast_payment_success(success_message)
        if broadcast_result:
            logger.info(
                "Отправлено сообщение об успешной оплате TON через WebSocket всем status-соединениям"
            )
        else:
            logger.warning(
                "Не удалось отправить сообщение об успешной оплате TON через WebSocket status-соединениям"
            )

        return JSONResponse(content={"status": "success"})

    except Exception as e:
        logger.error(f"Ошибка при обработке TON webhook: {e}", exc_info=True)
        # Release the claim only if the grant was NOT committed — otherwise a retry would re-run a
        # partially-completed grant. If granted, keep the claim so the retry is a no-op.
        if not granted:
            await release_payment_claim(claim_key)
        return JSONResponse(status_code=500, content={"error": "Internal server error"})


async def handle_robokassa_webhook(request: Request):
    """
    Обрабатывает webhook от Robokassa (form-data)
    """
    invid = None  # bound here so the except can release the claim if activation fails
    granted = False  # True once the subscription grant is committed — never release the claim after
    try:
        form_data = await request.form()

        # Извлекаем параметры из формы
        out_sum = form_data.get("OutSum")
        invid = form_data.get("InvId")
        signature_value = form_data.get("SignatureValue")
        shp_user_id = form_data.get("Shp_userId")  # Большая S!

        logger.info(
            f"Данные вебхука Robokassa: OutSum={out_sum}, InvId={invid}, SignatureValue={signature_value}, Shp_userId={shp_user_id}"
        )

        if not all([out_sum, invid, signature_value]):
            logger.warning("Недостаточно параметров в вебхуке Robokassa.")
            return PlainTextResponse("bad sign", status_code=400)

        # --- Вебхук: формирование строки для подписи строго по документации ---
        extra_params = {}
        if shp_user_id is not None:
            extra_params["Shp_userId"] = str(shp_user_id)
        extra_str = "".join(f":{k}={v}" for k, v in sorted(extra_params.items()))
        hash_string_check = f"{out_sum}:{invid}:{settings().robokassa_password_2}{extra_str}"
        calculated_signature = hashlib.sha256(hash_string_check.encode("utf-8")).hexdigest().upper()

        if calculated_signature == signature_value.upper():
            logger.info(
                f"Подпись Robokassa успешно верифицирована для InvId={invid}, OutSum={out_sum}, UserId={shp_user_id}."
            )

            # Идемпотентность: уже сохранённый успешный платёж (бэкстоп, в т.ч. для старых данных).
            if await is_payment_processed(invid):
                logger.info(f"Robokassa InvId={invid} уже обработан — пропускаем (идемпотентность)")
                return PlainTextResponse(f"OK{invid}")

            # Атомарно столбим InvId (anti-TOCTOU): конкурентный одинаковый вебхук не зачислит дважды.
            if not await claim_payment(invid):
                logger.info(f"Robokassa InvId={invid} обрабатывается конкурентно — пропускаем")
                return PlainTextResponse(f"OK{invid}")

            # Получаем пользователя
            user_id = int(shp_user_id)  # shp_user_id приходит как строка, преобразуем в int
            user = await select_user(user_id)

            if user:
                # Проверяем, есть ли у пользователя подписка или она истекла
                if user.subscription is None or user.subscription < datetime.utcnow():
                    subscription_end_date = datetime.utcnow() + timedelta(
                        days=settings().probation_period_days
                    )
                    await update_user_subscription(user_id, subscription_end_date)
                    granted = True  # grant committed — a later failure must NOT release the claim
                    logger.info(
                        f"Для пользователя {user_id} активирована пробная подписка до {subscription_end_date}."
                    )
                    try:
                        await get_bot().send_message(
                            chat_id=user_id,
                            text=f"🎉 Поздравляем! Вам активирована пробная подписка на {settings().probation_period_days} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Наслаждайтесь!",
                        )
                    except Exception as e:
                        logger.error(
                            f"Не удалось отправить сообщение пользователю {user_id} о пробной подписке: {e}"
                        )
                else:
                    logger.info(
                        f"У пользователя {user_id} уже есть активная подписка до {user.subscription}. Не активируем пробную."
                    )
            else:
                logger.warning(
                    f"Пользователь с Telegram ID {user_id} не найден при обработке вебхука Robokassa."
                )

            # Получаем дополнительные параметры
            fee = form_data.get("Fee")
            email = form_data.get("EMail")
            payment_method = form_data.get("PaymentMethod")
            inc_curr_label = form_data.get("IncCurrLabel")
            await save_payment(
                user_id=user_id,
                out_sum=out_sum,
                inv_id=invid,
                fee=fee,
                email=email,
                payment_method=payment_method,
                inc_curr_label=inc_curr_label,
                signature_value=signature_value,
                status="success",
                raw_data=dict(form_data),
            )

            # Send success message through WebSocket if connection exists
            success_message = (
                f"Оплата успешно прошла! Ваша подписка активирована до {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC."
                if user and user.subscription
                else "Оплата успешно прошла! Ваша подписка активирована."
            )

            # Send to specific user
            websocket_result = await manager.send_payment_success(user_id, success_message)
            if websocket_result:
                logger.info(
                    f"Отправлено сообщение об успешной оплате через WebSocket пользователю {user_id}"
                )
            else:
                logger.warning(
                    f"Не удалось отправить сообщение об успешной оплате через WebSocket пользователю {user_id}"
                )

            # Broadcast to all status connections
            broadcast_result = await manager.broadcast_payment_success(success_message)
            if broadcast_result:
                logger.info(
                    "Отправлено сообщение об успешной оплате через WebSocket всем status-соединениям"
                )
            else:
                logger.warning(
                    "Не удалось отправить сообщение об успешной оплате через WebSocket status-соединениям"
                )

            return PlainTextResponse(f"OK{invid}")  # Robokassa ожидает "OK" + InvId
        else:
            logger.warning(
                f"Ошибка верификации подписи Robokassa для InvId={invid}. Calculated: {calculated_signature}, Received: {signature_value}"
            )
            return PlainTextResponse("bad sign", status_code=400)

    except Exception as e:
        logger.error(f"Ошибка при обработке вебхука Robokassa: {e}", exc_info=True)
        # Release the claim only if the grant was NOT committed (else a retry re-runs a partial grant).
        if not granted:
            await release_payment_claim(invid)
        return PlainTextResponse("error", status_code=500)


async def handle_stripe_webhook(request: Request):
    """
    Обрабатывает webhook от Stripe
    """
    try:
        # Получаем тело запроса и подпись
        payload = await request.body()
        sig_header = request.headers.get("Stripe-Signature")

        if not settings().stripe_webhook_secret:
            logger.error("STRIPE_WEBHOOK_SECRET не настроен")
            return PlainTextResponse("webhook secret not configured", status_code=500)

        # Проверяем подпись webhook
        try:
            event = stripe.Webhook.construct_event(
                payload, sig_header, settings().stripe_webhook_secret
            )
        except ValueError as e:
            # Неверный payload
            logger.error(f"Неверный payload в Stripe webhook: {e}")
            return PlainTextResponse("invalid payload", status_code=400)
        except stripe.error.SignatureVerificationError as e:
            # Неверная подпись
            logger.error(f"Неверная подпись в Stripe webhook: {e}")
            return PlainTextResponse("invalid signature", status_code=400)

        logger.info(f"Получен Stripe webhook: {event['type']}")

        # Обрабатываем событие payment_intent.succeeded
        if event["type"] == "payment_intent.succeeded":
            payment_intent = event["data"]["object"]

            # Извлекаем данные из metadata
            user_id = payment_intent["metadata"].get("user_id")
            country = payment_intent["metadata"].get("country", "Unknown")
            language = payment_intent["metadata"].get("language", "en")

            if not user_id:
                logger.error(f"Отсутствует user_id в metadata PaymentIntent {payment_intent['id']}")
                return PlainTextResponse("missing user_id", status_code=400)

            try:
                user_id = int(user_id)
            except (ValueError, TypeError):
                logger.error(f"Некорректный user_id в metadata Stripe: {user_id!r}")
                return PlainTextResponse("invalid user_id", status_code=400)
            amount = payment_intent["amount"]
            currency = payment_intent["currency"].upper()
            description = payment_intent["description"] or "StoryCheck Subscription"

            logger.info(
                f"Stripe платеж успешен: PaymentIntent={payment_intent['id']}, Amount={amount} {currency}, User={user_id}"
            )

            # Получаем пользователя
            user = await select_user(user_id)

            if user:
                # Проверяем, есть ли у пользователя подписка или она истекла
                if user.subscription is None or user.subscription < datetime.utcnow():
                    subscription_end_date = datetime.utcnow() + timedelta(
                        days=settings().probation_period_days
                    )
                    await update_user_subscription(user_id, subscription_end_date)
                    logger.info(
                        f"Для пользователя {user_id} активирована подписка до {subscription_end_date} (Stripe)."
                    )
                    try:
                        await get_bot().send_message(
                            chat_id=user_id,
                            text=f"🎉 Congratulations! Your subscription has been activated for {settings().probation_period_days} days until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Enjoy!",
                        )
                    except Exception as e:
                        logger.error(
                            f"Не удалось отправить сообщение пользователю {user_id} о подписке (Stripe): {e}"
                        )
                        await handle_bot_blocked_error(user_id, e)
                else:
                    logger.info(
                        f"У пользователя {user_id} уже есть активная подписка до {user.subscription}. Не активируем новую."
                    )
            else:
                logger.warning(
                    f"Пользователь с Telegram ID {user_id} не найден при обработке Stripe webhook."
                )

            # Сохраняем платеж в базу данных
            await save_payment(
                user_id=user_id,
                out_sum=f"{amount / 100:.2f}",  # Конвертируем центы в основную валюту
                inv_id=payment_intent["id"],
                fee="0",  # Stripe не предоставляет fee в webhook
                email="",  # Email может быть недоступен в webhook
                payment_method="stripe",
                inc_curr_label=currency,
                signature_value=sig_header,
                status="success",
                raw_data={
                    "payment_intent_id": payment_intent["id"],
                    "amount": amount,
                    "currency": currency,
                    "description": description,
                    "metadata": payment_intent["metadata"],
                },
            )

            # Отправляем успешное сообщение через WebSocket
            success_message = (
                f"Payment successful! Your subscription is activated until {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC."
                if user and user.subscription
                else "Payment successful! Your subscription is activated."
            )

            # Send to specific user
            websocket_result = await manager.send_payment_success(user_id, success_message)
            if websocket_result:
                logger.info(
                    f"Отправлено сообщение об успешной оплате Stripe через WebSocket пользователю {user_id}"
                )
            else:
                logger.warning(
                    f"Не удалось отправить сообщение об успешной оплате Stripe через WebSocket пользователю {user_id}"
                )

            # Broadcast to all status connections
            broadcast_result = await manager.broadcast_payment_success(success_message)
            if broadcast_result:
                logger.info(
                    "Отправлено сообщение об успешной оплате Stripe через WebSocket всем status-соединениям"
                )
            else:
                logger.warning(
                    "Не удалось отправить сообщение об успешной оплате Stripe через WebSocket status-соединениям"
                )

        # Обрабатываем неудачную оплату
        elif event["type"] == "payment_intent.payment_failed":
            payment_intent = event["data"]["object"]

            # Извлекаем данные из metadata
            user_id = payment_intent["metadata"].get("user_id")

            if user_id:
                try:
                    user_id = int(user_id)
                except (ValueError, TypeError):
                    logger.error(f"Некорректный user_id в metadata Stripe (failed): {user_id!r}")
                    return PlainTextResponse("invalid user_id", status_code=400)
                amount = payment_intent["amount"] / 100  # Конвертируем обратно из центов
                currency = payment_intent["currency"].upper()
                payment_intent_id = payment_intent["id"]

                # Получаем причину ошибки
                last_payment_error = payment_intent.get("last_payment_error", {})
                failure_reason = last_payment_error.get("message", "Unknown error")
                failure_code = last_payment_error.get("code", "unknown")

                # Логируем неудачную оплату
                logger.warning(
                    f"Stripe payment failed for user {user_id}, payment_intent: {payment_intent_id}, reason: {failure_reason}"
                )

                # Уведомляем администраторов
                await notify_admins_stripe_payment_failed(
                    amount=f"{amount:.2f} {currency}",
                    payment_intent_id=payment_intent_id,
                    user_id=user_id,
                    reason=f"{failure_code}: {failure_reason}",
                    raw_data=payment_intent,
                )

                # Сохраняем неудачный платеж в базу данных
                await save_payment(
                    user_id=user_id,
                    out_sum=f"{amount:.2f}",
                    inv_id=payment_intent_id,
                    fee="0",
                    email="",
                    payment_method="stripe",
                    inc_curr_label=currency,
                    signature_value=sig_header,
                    status="failed",
                    raw_data={
                        "payment_intent_id": payment_intent_id,
                        "amount": payment_intent["amount"],
                        "currency": currency,
                        "failure_reason": failure_reason,
                        "failure_code": failure_code,
                        "metadata": payment_intent["metadata"],
                    },
                )
            else:
                logger.error(
                    f"Отсутствует user_id в metadata для неудачного PaymentIntent {payment_intent['id']}"
                )

            return PlainTextResponse("payment_failed")

        else:
            logger.info(f"Необработанное событие Stripe: {event['type']}")

        return PlainTextResponse("success")

    except Exception as e:
        logger.error(f"Ошибка при обработке Stripe webhook: {e}", exc_info=True)
        return PlainTextResponse("error", status_code=500)


async def handle_telegram_stars_webhook(update_json: dict):
    """
    Обрабатывает webhook от Telegram Stars.
    """
    try:
        logger.debug(f"Обработка Telegram Stars webhook: {update_json}")

        # Обрабатываем pre_checkout_query
        if "pre_checkout_query" in update_json:
            pre_checkout = update_json["pre_checkout_query"]
            query_id = pre_checkout["id"]
            user_id = pre_checkout["from"]["id"]
            total_amount = pre_checkout["total_amount"]
            currency = pre_checkout["currency"]
            invoice_payload = pre_checkout["invoice_payload"]

            logger.info(f"Pre-checkout query: user_id={user_id}, amount={total_amount} {currency}")

            try:
                # Парсим payload - поддерживаем как новый сокращенный, так и старый полный формат
                payment_id = None
                try:
                    payload_data = json.loads(invoice_payload)
                    # Новый сокращенный формат
                    payment_id = payload_data.get("pid")
                    if not payment_id:
                        # Старый полный формат
                        payment_id = payload_data.get("payment_id")
                except json.JSONDecodeError:
                    # Простая строка payload - извлекаем payment_id из базы по user_id
                    logger.info(f"Простой payload: {invoice_payload}, ищем по user_id: {user_id}")

                if not payment_id:
                    # Ищем последний платеж для этого пользователя
                    payments = await get_telegram_stars_payments_by_user(user_id, limit=1)
                    if payments:
                        latest_payment = payments[0]
                        payment_id = latest_payment["payment_id"]
                    else:
                        payment_id = None

                if not payment_id:
                    logger.error(
                        f"Не удалось найти payment_id для user_id={user_id}, payload: {invoice_payload}"
                    )
                    await get_bot().answer_pre_checkout_query(
                        query_id, ok=False, error_message="Invalid payload"
                    )
                    return

                # Проверяем платеж в базе данных
                payment = await get_telegram_stars_payment(payment_id)

                if (
                    payment
                    and payment["user_id"] == user_id
                    and payment["stars_amount"] == total_amount
                ):
                    # Валидация прошла успешно
                    await get_bot().answer_pre_checkout_query(query_id, ok=True)
                    logger.info(f"Pre-checkout query одобрен: payment_id={payment_id}")
                else:
                    # Валидация не прошла
                    await get_bot().answer_pre_checkout_query(
                        query_id, ok=False, error_message="Invalid payment details"
                    )
                    logger.warning(f"Pre-checkout query отклонен: payment_id={payment_id}")

            except Exception as e:
                logger.error(f"Ошибка обработки pre-checkout query: {e}")
                await get_bot().answer_pre_checkout_query(
                    query_id, ok=False, error_message="Server error"
                )

        # Обрабатываем successful_payment
        elif "message" in update_json and "successful_payment" in update_json["message"]:
            message = update_json["message"]
            successful_payment = message["successful_payment"]
            user_id = message["from"]["id"]

            currency = successful_payment["currency"]
            total_amount = successful_payment["total_amount"]
            invoice_payload = successful_payment["invoice_payload"]
            telegram_charge_id = successful_payment["telegram_payment_charge_id"]
            provider_charge_id = successful_payment.get("provider_payment_charge_id")

            logger.info(
                f"Успешный Telegram Stars платеж: user_id={user_id}, amount={total_amount} {currency}"
            )

            granted = False  # True once activation is committed — never release the claim after
            try:
                # Парсим payload
                payload_data = json.loads(invoice_payload)
                payment_id = payload_data.get("payment_id")
                original_price = payload_data.get("original_price")

                # Идемпотентность (anti-TOCTOU): атомарно столбим charge id — конкурентный/повторный
                # successful_payment не активирует подписку дважды.
                if not await claim_payment(telegram_charge_id):
                    logger.info(
                        f"Telegram Stars charge {telegram_charge_id} уже обработан — пропускаем"
                    )
                    return JSONResponse(content={"ok": True})

                # Обновляем статус платежа
                await update_telegram_stars_payment_status(
                    payment_id=payment_id,
                    status="success",
                    telegram_charge_id=telegram_charge_id,
                    provider_charge_id=provider_charge_id,
                )

                # Активируем подписку
                await activate_subscription_for_stars_payment(user_id, original_price or 0)
                granted = True  # activation committed — a later failure must NOT release the claim

                logger.info(f"Подписка активирована для пользователя {user_id} (Telegram Stars)")

            except Exception as e:
                logger.error(f"Ошибка обработки successful_payment: {e}")
                # Release the claim only if activation was NOT committed (else a retry re-runs it).
                if not granted:
                    await release_payment_claim(telegram_charge_id)

        return JSONResponse(content={"ok": True})

    except Exception as e:
        logger.error(f"Ошибка обработки Telegram Stars webhook: {e}")
        return JSONResponse(status_code=500, content={"ok": False})


async def handle_telegram_payment_webhook(update_json: dict):
    """
    Обрабатывает webhook от Telegram Bot API (JSON)
    """
    # Пример базовой обработки pre_checkout_query
    if "pre_checkout_query" in update_json:
        pc_query = update_json["pre_checkout_query"]
        query_id = pc_query["id"]
        payload = pc_query["invoice_payload"]  # ваш payload при создании инвойса
        total_amount = pc_query["total_amount"]
        currency = pc_query["currency"]
        user_id = pc_query["from"]["id"]

        logger.info(
            f"Получен pre_checkout_query от пользователя {user_id} с payload: {payload}, суммой: {total_amount} {currency}"
        )

        logger.info(f"Отправлен положительный ответ на pre_checkout_query {query_id} (имитация)")
        return JSONResponse(content={"ok": True})  # Отвечаем Telegram, что запрос принят

    # Пример обработки successful_payment
    if "message" in update_json and "successful_payment" in update_json["message"]:
        successful_payment = update_json["message"]["successful_payment"]
        user_id = update_json["message"]["from"]["id"]
        currency = successful_payment["currency"]
        total_amount = successful_payment["total_amount"]
        invoice_payload = successful_payment["invoice_payload"]
        telegram_payment_charge_id = successful_payment["telegram_payment_charge_id"]
        provider_payment_charge_id = successful_payment["provider_payment_charge_id"]

        logger.info(
            f"Получен successful_payment от пользователя {user_id}: {total_amount} {currency}, payload: {invoice_payload}, Telegram Charge ID: {telegram_payment_charge_id}, Provider Charge ID: {provider_payment_charge_id}"
        )

        # Получаем пользователя для проверки подписки
        user = await select_user(user_id)

        # Обновляем подписку, если она не активна или истекла
        if user and (user.subscription is None or user.subscription < datetime.utcnow()):
            subscription_end_date = datetime.utcnow() + timedelta(
                days=settings().probation_period_days
            )
            await update_user_subscription(user_id, subscription_end_date)
            logger.info(
                f"Для пользователя {user_id} активирована подписка до {subscription_end_date}."
            )

            # Получаем пользователя из базы данных для определения языка
            user_data = await select_user(user_id)

            # Определяем сообщение в зависимости от языка пользователя
            probation_days = settings().probation_period_days
            if user_data and user_data.language_code:
                language_code = user_data.language_code

                # Словарь с сообщениями для разных языков
                messages = {
                    "ru": f"🎉 Поздравляем! Вы приобрели подписку на {probation_days} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')}. Наслаждайтесь!",
                    "en": f"🎉 Congratulations! You have purchased a subscription for {probation_days} days until {subscription_end_date.strftime('%Y-%m-%d %H:%M')}. Enjoy!",
                    "it": f"🎉 Congratulazioni! Hai acquistato un abbonamento per {probation_days} giorni fino al {subscription_end_date.strftime('%Y-%m-%d %H:%M')}. Divertiti!",
                    "uz": f"🎉 Табриклаймиз! Сиз {probation_days} кунлик обунани {subscription_end_date.strftime('%Y-%m-%d %H:%M')} гача сотиб олдингиз. Бахрини кўринг!",
                    "es": f"🎉 ¡Felicitaciones! Has comprado una suscripción por {probation_days} días hasta el {subscription_end_date.strftime('%Y-%m-%d %H:%M')}. ¡Disfrútala!",
                }

                # Получаем сообщение для языка пользователя или используем русский по умолчанию
                message = messages.get(language_code, messages["ru"])
            else:
                # Если язык не определен, используем русский по умолчанию
                message = f"🎉 Поздравляем! Вы приобрели подписку на {probation_days} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')}. Наслаждайтесь!"

            try:
                await get_bot().send_message(chat_id=user_id, text=message)
            except Exception as e:
                logger.error(
                    f"Не удалось отправить сообщение пользователю {user_id} о подписке: {e}"
                )

        # Send success message through WebSocket if connection exists
        success_message = (
            f"Оплата успешно прошла! Ваша подписка активирована до {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC."
            if user and user.subscription
            else "Оплата успешно прошла! Ваша подписка активирована."
        )

        # Send to specific user
        websocket_result = await manager.send_payment_success(user_id, success_message)
        if websocket_result:
            logger.info(
                f"Отправлено сообщение об успешной оплате через WebSocket пользователю {user_id}"
            )
        else:
            logger.warning(
                f"Не удалось отправить сообщение об успешной оплате через WebSocket пользователю {user_id}"
            )

        # Broadcast to all status connections
        broadcast_result = await manager.broadcast_payment_success(success_message)
        if broadcast_result:
            logger.info(
                "Отправлено сообщение об успешной оплате через WebSocket всем status-соединениям"
            )
        else:
            logger.warning(
                "Не удалось отправить сообщение об успешной оплате через WebSocket status-соединениям"
            )

        logger.info(
            f"Логика выдачи подписки для пользователя {user_id} с payload {invoice_payload} выполнена."
        )

        return JSONResponse(content={"ok": True})  # Отвечаем Telegram, что запрос обработан

    # Если обновление не pre_checkout_query и не successful_payment, но попало сюда
    logger.warning(f"Получен неизвестный тип обновления оплаты: {update_json}")
    return JSONResponse(content={"ok": False, "description": "Unknown payment update type"})


async def notify_admins_stripe_payment_failed(
    amount: str, payment_intent_id: str, user_id: int, reason: str, raw_data: dict | None = None
):
    """
    Отправляет уведомление администраторам о неудачной оплате Stripe
    """
    try:
        # Формируем сообщение для админов
        admin_message = (
            "🚨 <b>НЕУДАЧНАЯ ОПЛАТА STRIPE</b>\n\n"
            f"💰 <b>Сумма:</b> {amount}\n"
            f"📝 <b>PaymentIntent ID:</b> {payment_intent_id}\n"
            f"👤 <b>Пользователь:</b> {user_id}\n"
            f"❌ <b>Причина:</b> {reason}\n"
            f"⏰ <b>Время:</b> {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC\n"
        )

        if raw_data:
            admin_message += f"\n📋 <b>Данные:</b>\n<code>{json.dumps(raw_data, indent=2, ensure_ascii=False)}</code>"

        # Отправляем всем администраторам
        for admin_id in settings().admin_ids:
            try:
                await get_bot().send_message(
                    chat_id=admin_id, text=admin_message, parse_mode="HTML"
                )
                logger.info(
                    f"Уведомление о неудачной оплате Stripe отправлено администратору {admin_id}"
                )
            except Exception as e:
                logger.error(f"Ошибка отправки уведомления Stripe администратору {admin_id}: {e}")
                # Используем универсальную функцию для обработки блокировки
                await handle_bot_blocked_error(admin_id, e)

        return True

    except Exception as e:
        logger.error(
            f"Ошибка при отправке уведомлений администраторам о неудачной оплате Stripe: {e}"
        )
        return False
