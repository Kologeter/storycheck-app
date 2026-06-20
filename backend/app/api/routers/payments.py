"""Payment routes (moved from main.py, Phase 1, Slice 11).

Starts with Telegram Stars invoice-link creation; the payment webhooks (robokassa/stripe/
ton/stars) migrate here in later slices.
"""

# This router is legacy glue over webhook payloads: Starlette FormData.get() is typed
# UploadFile|str|None and request.client may be None, but Robokassa/Telegram send plain
# string fields at runtime. Disable the resulting arg-type/union-attr/list-item noise here
# (verbatim-faithful to the original main.py handlers).
# mypy: disable-error-code="arg-type, union-attr, list-item"

import hashlib
import ipaddress
import json
import time
from datetime import datetime, timedelta

import requests
import stripe
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import ValidationError

from app.api.deps import enforce_user_id_match, require_admin, require_telegram_user
from app.bot.instance import get_bot
from app.core.config import settings
from app.core.logging import logger
from app.repositories.payment_repo import (
    get_telegram_stars_payment,
    get_telegram_stars_payment_statistics,
    get_telegram_stars_payments_by_user,
    get_ton_transaction,
    save_telegram_stars_payment,
    save_ton_transaction,
    update_telegram_stars_payment_status,
)
from app.repositories.subscription_repo import update_user_subscription
from app.schemas.invoice import InvoiceRequest, InvoiceResponse
from app.schemas.payment import (
    CreateRobokassaPayment,
    CreateStripePayment,
    CreateTelegramStarsInvoice,
    TelegramStarsInvoiceResponse,
    TonPaymentNotification,
    TonTransactionStatusRequest,
    TonTransactionStatusResponse,
)
from app.services.notification_service import manager
from app.services.payment_service import (
    activate_subscription_for_stars_payment,
    activate_subscription_for_ton_payment,
    handle_robokassa_webhook,
    handle_stripe_webhook,
    handle_telegram_payment_webhook,
    handle_telegram_stars_webhook,
    handle_ton_webhook,
    notify_admins_payment_failed,
)
from app.services.subscription_service import convert_usd_to_stars
from app.services.ton_service import verify_ton_transaction
from db_com import (
    check_user_subscription,
    claim_payment,
    handle_bot_blocked_error,
    is_payment_processed,
    release_payment_claim,
    save_payment,
    select_user,
    update_user_activity,
)

router = APIRouter(tags=["payments"])

# Настройка Stripe (verbatim from main.py — same global stripe.api_key, idempotent).
if settings().stripe_secret_key:
    stripe.api_key = settings().stripe_secret_key
    logger.info("Stripe API key настроен успешно")
else:
    logger.warning("STRIPE_SECRET_KEY не найден в переменных окружения")


@router.post("/create-invoice", response_model=InvoiceResponse)
async def create_invoice(request_data: InvoiceRequest):
    logger.info(f"Получен запрос на создание инвойса: {request_data.dict()}")
    prices = [{"label": request_data.label, "amount": request_data.amount}]
    params = {
        "title": request_data.title,
        "description": request_data.description,
        "payload": request_data.payload,
        "currency": "XTR",
        "prices": prices,
    }
    api_url = settings().api_url
    try:
        logger.debug(f"Отправка запроса к Telegram API: {params}")
        # timeout added (was unbounded — Bandit B113) so a stuck Telegram call can't hang.
        resp = requests.post(api_url, json=params, timeout=10)
        resp.raise_for_status()
        result = resp.json()
        if not result.get("ok"):
            error_msg = result.get("description", "Unknown error")
            logger.error(f"Ошибка от Telegram API: {error_msg}")
            raise HTTPException(status_code=500, detail=error_msg)
        # В документации Telegram API v6.7 поле называется result, не result.invoice_link
        invoice_link = result["result"]
        logger.info(f"Успешно создан инвойс: {invoice_link}")
        return InvoiceResponse(invoiceLink=invoice_link)
    except requests.RequestException as e:
        logger.error(f"Ошибка при запросе к Telegram API: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.get("/api/payment/telegram-stars/status/{payment_id}")
async def get_telegram_stars_payment_status(
    payment_id: str, trusted_uid: int = Depends(require_telegram_user)
):
    """
    Возвращает статус Telegram Stars платежа.
    """
    try:
        payment = await get_telegram_stars_payment(payment_id)

        if not payment:
            raise HTTPException(status_code=404, detail="Payment not found")

        # IDOR-защита: при валидном initData платёж обязан принадлежать аутентифицированному юзеру.
        enforce_user_id_match(payment["user_id"], trusted_uid)

        return {
            "payment_id": payment["payment_id"],
            "user_id": payment["user_id"],
            "status": payment["status"],
            "stars_amount": payment["stars_amount"],
            "original_price": payment["original_price"],
            "original_currency": payment["original_currency"],
            "created_at": payment["created_at"].isoformat() if payment["created_at"] else None,
            "telegram_charge_id": payment["telegram_charge_id"],
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Ошибка получения статуса Telegram Stars платежа: {e}")
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.get("/api/payment/telegram-stars/statistics", dependencies=[Depends(require_admin)])
async def get_telegram_stars_statistics(days: int = 30):
    """
    Возвращает статистику по платежам Telegram Stars за указанное количество дней.
    Доступен только администраторам.
    """
    try:
        stats = await get_telegram_stars_payment_statistics(days)
        return {"success": True, "statistics": stats}

    except Exception as e:
        logger.error(f"Ошибка получения статистики Telegram Stars платежей: {e}")
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.post(
    "/api/payment/telegram-stars/create-invoice", response_model=TelegramStarsInvoiceResponse
)
async def create_telegram_stars_invoice(request: Request):
    """
    Создает инвойс для оплаты через Telegram Stars.
    """
    try:
        raw_data = await request.json()
        invoice_data = CreateTelegramStarsInvoice(**raw_data)
    except ValidationError as e:
        logger.error(f"Ошибка валидации данных для создания Telegram Stars инвойса: {e.errors()}")
        raise HTTPException(
            status_code=422, detail={"message": "Validation error", "errors": e.errors()}
        )
    except Exception as e:
        logger.error(f"Ошибка обработки запроса Telegram Stars инвойса: {e}")
        raise HTTPException(status_code=400, detail="Invalid request data")

    # Обновляем активность пользователя
    await update_user_activity(invoice_data.user_id)

    # Проверяем подписку пользователя
    user = await select_user(invoice_data.user_id)
    if user and await check_user_subscription(invoice_data.user_id):
        subscription_expires = user.subscription.isoformat() if user.subscription else None
        logger.info(
            f"Пользователь {invoice_data.user_id} уже имеет активную подписку до {subscription_expires}"
        )
        return {"status": "subscription_active", "message": "У вас уже есть активная подписка"}

    try:
        # Конвертируем цену в Stars если не указано
        stars_amount = invoice_data.stars_amount
        if not stars_amount:
            stars_amount = convert_usd_to_stars(invoice_data.price)

        # Создаем компактный payload для инвойса (лимит Telegram: 128 байт)
        import json

        timestamp = int(time.time())
        payload_data = {
            "pid": invoice_data.payment_id,
            "uid": invoice_data.user_id,
            "p": invoice_data.price,
            "c": invoice_data.currency,
            "t": timestamp,
        }
        payload = json.dumps(payload_data, separators=(",", ":"))  # Компактная сериализация

        # Проверяем длину payload
        if len(payload.encode("utf-8")) > 128:
            logger.error(f"Payload слишком длинный: {len(payload.encode('utf-8'))} байт > 128")
            # Сокращаем payload еще больше
            payload_data = {
                "pid": invoice_data.payment_id[:20],  # Обрезаем до 20 символов
                "uid": invoice_data.user_id,
                "t": timestamp,
            }
            payload = json.dumps(payload_data, separators=(",", ":"))

            if len(payload.encode("utf-8")) > 128:
                # В крайнем случае используем минимальный payload
                payload = f"stars_{invoice_data.user_id}_{timestamp}"
                if len(payload.encode("utf-8")) > 128:
                    payload = f"s_{invoice_data.user_id}_{timestamp}"[
                        :120
                    ]  # Обрезаем до 120 символов

        logger.info(f"Payload для инвойса (длина: {len(payload.encode('utf-8'))} байт): {payload}")

        # Сохраняем платеж в базу данных со статусом pending
        await save_telegram_stars_payment(
            payment_id=invoice_data.payment_id,
            user_id=invoice_data.user_id,
            stars_amount=stars_amount,
            original_price=invoice_data.price,
            original_currency=invoice_data.currency,
            status="pending",
            invoice_payload=payload,
        )

        # Создаем инвойс через Telegram Bot API
        try:
            invoice_link = await get_bot().create_invoice_link(
                title=invoice_data.title,
                description=invoice_data.description,
                payload=payload,
                provider_token="",  # Пустой для Telegram Stars
                currency="XTR",
                # aiogram types this as list[LabeledPrice]; a dict works at runtime (verbatim
                # from main.py) — keep behaviour, silence the stub mismatch.
                prices=[{"amount": stars_amount, "label": invoice_data.title}],  # type: ignore[list-item]
                photo_url=invoice_data.photo_url,
            )

            logger.info(
                f"Создан Telegram Stars инвойс: payment_id={invoice_data.payment_id}, user_id={invoice_data.user_id}, stars={stars_amount}"
            )

            return TelegramStarsInvoiceResponse(
                invoice_link=invoice_link,
                payment_id=invoice_data.payment_id,
                stars_amount=stars_amount,
            )

        except Exception as e:
            logger.error(f"Ошибка создания инвойса через Telegram Bot API: {e}")
            raise HTTPException(status_code=500, detail="Failed to create Telegram invoice")

    except Exception as e:
        logger.error(f"Неожиданная ошибка при создании Telegram Stars инвойса: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/api/payment/telegram-stars/webhook")
async def telegram_stars_webhook(request: Request):
    """
    Обрабатывает webhook уведомления от Telegram Bot API для Telegram Stars.
    """
    # Проверка IP
    client_ip = request.headers.get("X-Forwarded-For", request.client.host)  # type: ignore[union-attr]
    try:
        client_ip_obj = ipaddress.ip_address(client_ip)
        if not any(
            client_ip_obj in ipaddress.ip_network(ip_net, strict=False)
            for ip_net in settings().white_list_ips
        ):
            logger.warning(
                f"Ненадёжный IP {client_ip_obj} не в белом списке для Telegram Stars webhook"
            )
            return JSONResponse(status_code=403, content={"ok": False})
    except ValueError:
        logger.warning(f"Некорректный IP адрес в Telegram Stars webhook: {client_ip}")
        return JSONResponse(status_code=400, content={"ok": False})

    try:
        update_json = await request.json()
        # Full payload at debug only — it carries charge ids / payment details (Phase 2 hygiene).
        logger.debug(f"Получен Telegram Stars webhook: {update_json}")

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
                    # Простая строка payload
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
                    return JSONResponse(content={"ok": True})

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
                # Парсим payload - поддерживаем как новый сокращенный, так и старый полный формат
                payment_id = None
                original_price = None
                try:
                    payload_data = json.loads(invoice_payload)
                    # Новый сокращенный формат
                    payment_id = payload_data.get("pid")
                    original_price = payload_data.get("p")
                    if not payment_id:
                        # Старый полный формат
                        payment_id = payload_data.get("payment_id")
                        original_price = payload_data.get("original_price")
                except json.JSONDecodeError:
                    # Простая строка payload
                    logger.info(f"Простой payload в successful_payment: {invoice_payload}")

                if not payment_id:
                    # Ищем последний платеж для этого пользователя
                    payments = await get_telegram_stars_payments_by_user(user_id, limit=1)
                    if payments:
                        latest_payment = payments[0]
                        payment_id = latest_payment["payment_id"]
                        original_price = latest_payment["original_price"]
                    else:
                        payment_id = None
                        original_price = None

                if not payment_id:
                    logger.error(
                        f"Не удалось найти payment_id для successful_payment user_id={user_id}"
                    )
                    return JSONResponse(content={"ok": True})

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


@router.post("/api/payment/robokassa/create")
async def create_robokassa_payment(request: Request):
    """
    Генерирует параметры для оплаты через Robokassa на основе данных от фронтенда.
    Использует переданные цену, валюту и описание.
    """
    # Получаем и валидируем данные
    try:
        raw_data = await request.json()
        payment_data = CreateRobokassaPayment(**raw_data)
    except ValidationError as e:
        logger.error(f"Ошибка валидации платежных данных: {e.errors()}")
        raise HTTPException(
            status_code=422, detail={"message": "Validation error", "errors": e.errors()}
        )
    except Exception as e:
        logger.error(f"Ошибка обработки запроса платежа: {e}")
        raise HTTPException(status_code=400, detail="Invalid request data")

    # Обновляем активность пользователя
    await update_user_activity(payment_data.user_id)

    # Проверяем подписку пользователя
    user = await select_user(payment_data.user_id)
    if user and await check_user_subscription(payment_data.user_id):
        subscription_expires = user.subscription.isoformat() if user.subscription else None
        logger.info(
            f"Пользователь {payment_data.user_id} уже имеет активную подписку до {subscription_expires}"
        )
        return {
            "status": "subscription_active",
            "message": "У вас уже есть активная подписка",
            "subscription_expires": subscription_expires,
            "has_subscription": True,
        }

    # Проверяем конфигурацию Robokassa
    if not settings().robokassa_merchant_login or not settings().robokassa_password_1:
        logger.error("Не сконфигурированы учетные данные Robokassa")
        raise HTTPException(status_code=500, detail="Robokassa credentials not configured")

    # Создаем платеж
    out_sum = payment_data.price
    currency = payment_data.currency
    description = payment_data.description
    invid = int(time.time())
    out_sum_str = f"{out_sum:.2f}"

    # Формируем подпись
    extra_params = {"Shp_userId": str(payment_data.user_id)}
    extra_str = "".join(f":{k}={v}" for k, v in sorted(extra_params.items()))
    hash_string = f"{settings().robokassa_merchant_login}:{out_sum_str}:{invid}:{currency}:{settings().robokassa_password_1}{extra_str}"
    calculated_signature = hashlib.sha256(hash_string.encode("utf-8")).hexdigest().upper()

    # Формируем параметры платежа
    payment_params = {
        "MerchantLogin": settings().robokassa_merchant_login,
        "OutSum": out_sum_str,
        "InvId": invid,
        "Description": description,
        "OutSumCurrency": currency,
        "Shp_userId": payment_data.user_id,
        "Culture": payment_data.culture,
        "Encoding": "utf-8",
        "SignatureValue": calculated_signature,
    }

    if settings().robokassa_is_test:
        payment_params["IsTest"] = 1

    logger.info(
        f"Создан платеж Robokassa: InvId={invid}, Sum={out_sum} {currency}, User={payment_data.user_id}"
    )
    return payment_params


@router.post("/api/payment/robokassa/webhook")
async def robokassa_webhook(request: Request):
    logger.info("Получен вебхук Robokassa.")
    # Проверка IP адреса Robokassa
    client_ip = request.headers.get("X-Forwarded-For", request.client.host)  # type: ignore[union-attr]
    try:
        client_ip_obj = ipaddress.ip_address(client_ip)
        if str(client_ip_obj) not in settings().robokassa_ip_whitelist:
            logger.warning(
                f"Ненадёжный IP {client_ip_obj} не в белом списке Robokassa {settings().robokassa_ip_whitelist}"
            )
            # Уведомляем администраторов о подозрительном IP
            await notify_admins_payment_failed(
                out_sum="N/A",
                invid="N/A",
                user_id=0,
                reason=f"Подозрительный IP {client_ip_obj} не в белом списке Robokassa",
                raw_data={"ip": str(client_ip_obj), "headers": dict(request.headers)},
            )
            return PlainTextResponse("bad request", status_code=403)
    except ValueError:
        logger.warning(f"Некорректный IP адрес: {client_ip}")
        return PlainTextResponse("bad request", status_code=400)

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
            f"Данные вебхука: OutSum={out_sum}, InvId={invid}, SignatureValue={signature_value}, Shp_userId={shp_user_id}"
        )

        if not all([out_sum, invid, signature_value]):
            logger.warning("Недостаточно параметров в вебхуке Robokassa.")
            # Уведомляем администраторов о неудачной оплате
            await notify_admins_payment_failed(
                out_sum=out_sum or "N/A",
                invid=invid or "N/A",
                user_id=int(shp_user_id) if shp_user_id else 0,
                reason="Недостаточно параметров в webhook",
                raw_data=dict(form_data),
            )
            return PlainTextResponse("bad sign", status_code=400)

        # --- Вебхук: формирование строки для подписи строго по документации ---
        extra_params = {}
        if shp_user_id is not None:
            extra_params["Shp_userId"] = str(shp_user_id)
        extra_str = "".join(f":{k}={v}" for k, v in sorted(extra_params.items()))
        hash_string_check = f"{out_sum}:{invid}:{settings().robokassa_password_2}{extra_str}"
        # НЕ логируем hash_string_check — строка содержит ROBOKASSA_PASSWORD_2 (секрет).
        calculated_signature = hashlib.sha256(hash_string_check.encode("utf-8")).hexdigest().upper()
        logger.debug(f"Рассчитанная подпись: {calculated_signature}")
        logger.debug(f"Полученная подпись: {signature_value}")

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


@router.post("/api/payment/stripe/create-payment-intent")
async def create_stripe_payment_intent(request: Request):
    """
    Создает PaymentIntent для оплаты через Stripe на основе данных от фронтенда.
    Использует переданные цену, валюту и описание.
    """
    # Получаем и валидируем данные
    try:
        raw_data = await request.json()
        payment_data = CreateStripePayment(**raw_data)
    except ValidationError as e:
        logger.error(f"Ошибка валидации платежных данных Stripe: {e.errors()}")
        # json.loads(e.json()) yields JSON-safe error dicts. Passing e.errors() directly 500s:
        # its 'ctx' holds the raw ValueError, which the JSON encoder can't serialize.
        raise HTTPException(
            status_code=422,
            detail={"message": "Validation error", "errors": json.loads(e.json())},
        ) from e
    except Exception as e:
        logger.error(f"Ошибка обработки запроса платежа Stripe: {e}")
        raise HTTPException(status_code=400, detail="Invalid request data")

    # Обновляем активность пользователя
    await update_user_activity(payment_data.user_id)

    # Проверяем подписку пользователя
    user = await select_user(payment_data.user_id)
    if user and await check_user_subscription(payment_data.user_id):
        subscription_expires = user.subscription.isoformat() if user.subscription else None
        logger.info(
            f"Пользователь {payment_data.user_id} уже имеет активную подписку до {subscription_expires}"
        )
        return {
            "status": "subscription_active",
            "message": "У вас уже есть активную подписку",
            "subscription_expires": subscription_expires,
            "has_subscription": True,
        }

    # Проверяем конфигурацию Stripe
    if not settings().stripe_secret_key:
        logger.error("Не сконфигурированы учетные данные Stripe")
        raise HTTPException(status_code=500, detail="Stripe credentials not configured")

    try:
        # Конвертируем цену в центы (Stripe работает с наименьшими единицами валюты).
        # round(), а не int(): int() усекает (например 19.99 -> 1998 = недозаряд на 1 цент).
        amount_in_cents = round(payment_data.price * 100)

        # Создаем PaymentIntent
        payment_intent = stripe.PaymentIntent.create(
            amount=amount_in_cents,
            currency=payment_data.currency.lower(),
            description=payment_data.description,
            metadata={
                "user_id": str(payment_data.user_id),
                "country": payment_data.country,
                "language": payment_data.language,
            },
            automatic_payment_methods={
                "enabled": True,
            },
        )

        logger.info(
            f"Создан PaymentIntent Stripe: ID={payment_intent.id}, Amount={amount_in_cents} {payment_data.currency}, User={payment_data.user_id}"
        )

        return {
            "client_secret": payment_intent.client_secret,
            "payment_intent_id": payment_intent.id,
            "amount": amount_in_cents,
            "currency": payment_data.currency.lower(),
            "status": payment_intent.status,
        }

    except stripe.error.StripeError as e:  # type: ignore[attr-defined]
        logger.error(f"Ошибка Stripe при создании PaymentIntent: {e}")
        raise HTTPException(status_code=400, detail="Payment processing failed")
    except Exception as e:
        logger.error(f"Неожиданная ошибка при создании PaymentIntent: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/api/ton-payment/notify")
async def notify_ton_payment(request: Request):
    """
    Уведомляет сервер о завершенной TON транзакции от фронтенда.
    Этот эндпоинт вызывается после успешного выполнения транзакции через TON Connect.
    """
    # Получаем и валидируем данные
    try:
        raw_data = await request.json()
        notification_data = TonPaymentNotification(**raw_data)
    except ValidationError as e:
        logger.error(f"Ошибка валидации уведомления TON: {e.errors()}")
        raise HTTPException(
            status_code=422, detail={"message": "Validation error", "errors": e.errors()}
        )
    except Exception as e:
        logger.error(f"Ошибка обработки уведомления TON: {e}")
        raise HTTPException(status_code=400, detail="Invalid request data")

    # Обновляем активность пользователя
    await update_user_activity(notification_data.user_id)

    # Проверяем подписку пользователя
    user = await select_user(notification_data.user_id)
    if user and await check_user_subscription(notification_data.user_id):
        subscription_expires = user.subscription.isoformat() if user.subscription else None
        logger.info(
            f"Пользователь {notification_data.user_id} уже имеет активную подписку до {subscription_expires}"
        )
        return {
            "status": "subscription_active",
            "message": "У вас уже есть активную подписку",
            "subscription_expires": subscription_expires,
            "has_subscription": True,
        }

    try:
        transaction_hash = notification_data.transaction.get("hash", "")
        transaction_boc = notification_data.transaction.get("boc", "")

        if not transaction_hash:
            logger.error("Отсутствует hash транзакции в уведомлении")
            raise HTTPException(status_code=400, detail="Missing transaction hash")

        logger.info(
            f"Получено уведомление о TON транзакции: Hash={transaction_hash}, Amount={notification_data.amount} TON, User={notification_data.user_id}"
        )

        # On-chain проверка перед активацией (fail-closed)
        if not await verify_ton_transaction(
            transaction_hash, getattr(notification_data, "price", 0)
        ):
            logger.error(f"TON транзакция не прошла on-chain проверку: {transaction_hash}")
            raise HTTPException(status_code=400, detail="TON transaction not verified")

        # Активируем подписку
        if user:
            # Проверяем, есть ли у пользователя подписка или она истекла
            if user.subscription is None or user.subscription < datetime.utcnow():
                subscription_end_date = datetime.utcnow() + timedelta(
                    days=settings().probation_period_days
                )
                await update_user_subscription(notification_data.user_id, subscription_end_date)
                logger.info(
                    f"Для пользователя {notification_data.user_id} активирована подписка до {subscription_end_date} (TON фронтенд)."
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
                    await get_bot().send_message(chat_id=notification_data.user_id, text=message)
                except Exception as e:
                    logger.error(
                        f"Не удалось отправить сообщение пользователю {notification_data.user_id} о подписке (TON фронтенд): {e}"
                    )
                    await handle_bot_blocked_error(notification_data.user_id, e)
            else:
                logger.info(
                    f"У пользователя {notification_data.user_id} уже есть активная подписка до {user.subscription}. Не активируем новую."
                )
        else:
            logger.warning(
                f"Пользователь с Telegram ID {notification_data.user_id} не найден при обработке TON уведомления."
            )
            raise HTTPException(status_code=404, detail="User not found")

        # Сохраняем платеж в базу данных
        await save_payment(
            user_id=notification_data.user_id,
            out_sum=f"{notification_data.amount:.9f}",  # Сохраняем с точностью до nanoTON
            inv_id=f"ton_frontend_{int(time.time())}",
            fee="0",
            email="",
            payment_method="ton_frontend",
            inc_curr_label="TON",
            signature_value=transaction_hash,
            status="success",
            raw_data={
                "transaction_hash": transaction_hash,
                "transaction_boc": transaction_boc,
                "amount_ton": notification_data.amount,
                "price": notification_data.price,
                "source": "frontend_notification",
                "transaction_data": notification_data.transaction,
            },
        )

        # Отправляем успешное сообщение через WebSocket
        success_message = (
            f"TON payment successful! Your subscription is activated until {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC."
            if user and user.subscription
            else "TON payment successful! Your subscription is activated."
        )

        # Send to specific user
        websocket_result = await manager.send_payment_success(
            notification_data.user_id, success_message
        )
        if websocket_result:
            logger.info(
                f"Отправлено сообщение об успешной оплате TON через WebSocket пользователю {notification_data.user_id}"
            )
        else:
            logger.warning(
                f"Не удалось отправить сообщение об успешной оплате TON через WebSocket пользователю {notification_data.user_id}"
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

        return {
            "status": "success",
            "message": "Payment processed successfully",
            "subscription_expires": user.subscription.isoformat()
            if user and user.subscription
            else None,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Неожиданная ошибка при обработке уведомления TON: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/api/payment/ton/webhook")
async def ton_webhook(request: Request):
    """
    Отдельный endpoint для обработки webhook от TON Connect
    """
    logger.info("Получен вебхук TON Connect.")

    # Для TON Connect не проверяем IP, так как используется подпись транзакции
    return await handle_ton_webhook(request)


@router.post("/api/ton-payment")
async def handle_ton_payment(request: Request):
    """
    Обрабатывает уведомления о TON платежах от фронтенда.
    Создает запись в базе данных для транзакции со статусом pending.
    """
    try:
        raw_data = await request.json()
        payment_data = TonPaymentNotification(**raw_data)
    except ValidationError as e:
        logger.error(f"Ошибка валидации TON платежа: {e.errors()}")
        raise HTTPException(
            status_code=422, detail={"message": "Validation error", "errors": e.errors()}
        )
    except Exception as e:
        logger.error(f"Ошибка обработки TON платежа: {e}")
        raise HTTPException(status_code=400, detail="Invalid request data")

    # Конвертируем user_id в int
    user_id = int(payment_data.user_id)

    # Обновляем активность пользователя
    await update_user_activity(user_id)

    # Проверяем существование пользователя
    user = await select_user(user_id)
    if not user:
        logger.warning(f"Пользователь с ID {user_id} не найден")
        raise HTTPException(status_code=404, detail="User not found")

    # Проверяем активную подписку
    if await check_user_subscription(user_id):
        subscription_expires = user.subscription.isoformat() if user.subscription else None
        logger.info(f"Пользователь {user_id} уже имеет активную подписку до {subscription_expires}")
        return {
            "status": "subscription_active",
            "payment_id": payment_data.payment_id,
            "message": "У вас уже есть активная подписка",
        }

    try:
        # Извлекаем BOC данные
        boc_data = payment_data.transaction.get("boc", "")
        if not boc_data:
            logger.error("Отсутствуют BOC данные в транзакции")
            raise HTTPException(status_code=400, detail="Missing BOC data in transaction")

        # Сохраняем транзакцию в базу данных
        await save_ton_transaction(
            payment_id=payment_data.payment_id,
            user_id=user_id,
            transaction_hash=boc_data,
            wallet_address=payment_data.wallet_address,
            amount_ton=float(payment_data.amount),
            amount_usd=payment_data.price,
            status=payment_data.status,
            boc_data=boc_data,
            timestamp=payment_data.timestamp,
        )

        logger.info(
            f"Сохранена TON транзакция: payment_id={payment_data.payment_id}, user_id={user_id}, amount={payment_data.amount} TON"
        )

        # Если транзакция уже подтверждена, активируем подписку (после on-chain проверки)
        if payment_data.status == "confirmed":
            if not await verify_ton_transaction(
                payment_data.transaction.get("hash", ""), getattr(payment_data, "price", 0)
            ):
                logger.error("TON транзакция не прошла on-chain проверку")
                raise HTTPException(status_code=400, detail="TON transaction not verified")
            await activate_subscription_for_ton_payment(user_id, payment_data.price)
            logger.info(f"Подписка активирована для пользователя {user_id}")

        return {
            "status": "success",
            "payment_id": payment_data.payment_id,
            "message": "Payment notification received",
        }

    except Exception as e:
        logger.error(f"Ошибка при обработке TON платежа: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/api/ton-transaction-status")
async def check_ton_transaction_status(request: Request):
    """
    Проверяет статус транзакции в блокчейне TON.
    Возвращает текущий статус транзакции.
    """
    try:
        raw_data = await request.json()
        status_request = TonTransactionStatusRequest(**raw_data)
    except ValidationError as e:
        logger.error(f"Ошибка валидации запроса статуса TON: {e.errors()}")
        raise HTTPException(
            status_code=422, detail={"message": "Validation error", "errors": e.errors()}
        )
    except Exception as e:
        logger.error(f"Ошибка обработки запроса статуса TON: {e}")
        raise HTTPException(status_code=400, detail="Invalid request data")

    # Конвертируем user_id в int
    user_id = int(status_request.user_id)

    # Обновляем активность пользователя
    await update_user_activity(user_id)

    try:
        # Получаем транзакцию из базы данных
        transaction = await get_ton_transaction(status_request.transaction_hash, user_id)

        if not transaction:
            logger.warning(
                f"Транзакция не найдена: hash={status_request.transaction_hash}, user_id={user_id}"
            )
            return TonTransactionStatusResponse(
                status="pending", transaction_hash=status_request.transaction_hash
            )

        # В реальном приложении здесь должна быть проверка через TON API
        # Для демонстрации возвращаем статус из базы данных
        current_status = transaction.get("status", "pending")

        # Если статус подтвержден, активируем подписку (если еще не активирована)
        if current_status == "confirmed":
            user = await select_user(user_id)
            if user and not await check_user_subscription(user_id):
                expected_ton = transaction.get("amount_ton") or transaction.get("amount") or 0
                if not await verify_ton_transaction(status_request.transaction_hash, expected_ton):
                    logger.error("TON транзакция не прошла on-chain проверку (status)")
                else:
                    await activate_subscription_for_ton_payment(
                        user_id, transaction.get("amount_usd", 0)
                    )
                    logger.info(
                        f"Подписка активирована для пользователя {user_id} при проверке статуса"
                    )

        return TonTransactionStatusResponse(
            status=current_status,
            transaction_hash=status_request.transaction_hash,
            block_id=transaction.get("block_id"),
            timestamp=transaction.get("timestamp"),
            amount=str(
                int(float(transaction.get("amount_ton", 0)) * 1_000_000_000)
            ),  # Конвертируем в nanoTON
            fee=transaction.get("fee"),
        )

    except Exception as e:
        logger.error(f"Ошибка при проверке статуса TON транзакции: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/api/payment/telegram-stars/result")
async def telegram_stars_payment_result(
    payment_id: str | None = None,
    user_id: int | None = None,
    trusted_uid: int = Depends(require_telegram_user),
):
    """
    Возвращает результат платежа Telegram Stars для отображения на фронтенде.
    Аналогично result URL в Robokassa.
    """
    try:
        # Проверяем параметры
        if not payment_id and not user_id:
            raise HTTPException(status_code=400, detail="Required parameter payment_id or user_id")

        payment = None

        # Ищем платеж по payment_id
        if payment_id:
            payment = await get_telegram_stars_payment(payment_id)

        # Если не найден по payment_id, ищем последний платеж пользователя
        if not payment and user_id:
            payments = await get_telegram_stars_payments_by_user(user_id, limit=1)
            if payments:
                payment = payments[0]

        if not payment:
            return {"success": False, "error": "Payment not found", "message": "Платеж не найден"}

        # IDOR-защита: при валидном initData платёж обязан принадлежать аутентифицированному юзеру.
        enforce_user_id_match(payment["user_id"], trusted_uid)

        # Получаем информацию о пользователе
        user = await select_user(payment["user_id"])

        # Формируем ответ в зависимости от статуса платежа
        if payment["status"] == "success":
            subscription_info = ""
            if user and user.subscription:
                subscription_info = f" до {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC"

            return {
                "success": True,
                "status": "success",
                "payment_id": payment["payment_id"],
                "user_id": payment["user_id"],
                "stars_amount": payment["stars_amount"],
                "original_price": payment["original_price"],
                "original_currency": payment["original_currency"],
                "telegram_charge_id": payment["telegram_charge_id"],
                "created_at": payment["created_at"].isoformat() if payment["created_at"] else None,
                "message": f"⭐ Платеж успешно обработан! Подписка активирована{subscription_info}",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

        elif payment["status"] == "pending":
            return {
                "success": True,
                "status": "pending",
                "payment_id": payment["payment_id"],
                "user_id": payment["user_id"],
                "stars_amount": payment["stars_amount"],
                "message": "⏳ Платеж в обработке. Ожидайте подтверждения.",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

        elif payment["status"] == "failed":
            return {
                "success": False,
                "status": "failed",
                "payment_id": payment["payment_id"],
                "user_id": payment["user_id"],
                "stars_amount": payment["stars_amount"],
                "message": "❌ Платеж отклонен. Попробуйте еще раз или обратитесь в поддержку.",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

        else:
            return {
                "success": False,
                "status": payment["status"],
                "payment_id": payment["payment_id"],
                "message": f"Неизвестный статус платежа: {payment['status']}",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Ошибка получения результата Telegram Stars платежа: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/api/payment/telegram-stars/result")
async def telegram_stars_payment_result_post(
    request: Request, trusted_uid: int = Depends(require_telegram_user)
):
    """
    POST версия endpoint для результата платежа Telegram Stars.
    Принимает payment_id или user_id в теле запроса.
    """
    try:
        data = await request.json()
        payment_id = data.get("payment_id")
        user_id = data.get("user_id")

        # Проверяем параметры
        if not payment_id and not user_id:
            raise HTTPException(status_code=400, detail="Required parameter payment_id or user_id")

        # Конвертируем user_id в int если он передан как строка
        if user_id:
            user_id = int(user_id)

        payment = None

        # Ищем платеж по payment_id
        if payment_id:
            payment = await get_telegram_stars_payment(payment_id)

        # Если не найден по payment_id, ищем последний платеж пользователя
        if not payment and user_id:
            payments = await get_telegram_stars_payments_by_user(user_id, limit=1)
            if payments:
                payment = payments[0]

        if not payment:
            return {"success": False, "error": "Payment not found", "message": "Платеж не найден"}

        # IDOR-защита: при валидном initData платёж обязан принадлежать аутентифицированному юзеру.
        enforce_user_id_match(payment["user_id"], trusted_uid)

        # Получаем информацию о пользователе
        user = await select_user(payment["user_id"])

        # Формируем ответ в зависимости от статуса платежа
        if payment["status"] == "success":
            subscription_info = ""
            if user and user.subscription:
                subscription_info = f" до {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC"

            return {
                "success": True,
                "status": "success",
                "payment_id": payment["payment_id"],
                "user_id": payment["user_id"],
                "stars_amount": payment["stars_amount"],
                "original_price": payment["original_price"],
                "original_currency": payment["original_currency"],
                "telegram_charge_id": payment["telegram_charge_id"],
                "created_at": payment["created_at"].isoformat() if payment["created_at"] else None,
                "message": f"⭐ Платеж успешно обработан! Подписка активирована{subscription_info}",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

        elif payment["status"] == "pending":
            return {
                "success": True,
                "status": "pending",
                "payment_id": payment["payment_id"],
                "user_id": payment["user_id"],
                "stars_amount": payment["stars_amount"],
                "message": "⏳ Платеж в обработке. Ожидайте подтверждения.",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

        elif payment["status"] == "failed":
            return {
                "success": False,
                "status": "failed",
                "payment_id": payment["payment_id"],
                "user_id": payment["user_id"],
                "stars_amount": payment["stars_amount"],
                "message": "❌ Платеж отклонен. Попробуйте еще раз или обратитесь в поддержку.",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

        else:
            return {
                "success": False,
                "status": payment["status"],
                "payment_id": payment["payment_id"],
                "message": f"Неизвестный статус платежа: {payment['status']}",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

    except HTTPException:
        raise
    except ValueError as e:
        logger.error(f"Ошибка валидации данных в результате Telegram Stars платежа: {e}")
        raise HTTPException(status_code=400, detail="Invalid data format")
    except Exception as e:
        logger.error(f"Ошибка получения результата Telegram Stars платежа (POST): {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/api/payment/webhook")
async def payment_webhook(request: Request):
    client_ip = request.headers.get("X-Forwarded-For", request.client.host)
    content_type = request.headers.get("Content-Type", "")
    stripe_signature = request.headers.get("Stripe-Signature")
    user_agent = request.headers.get("User-Agent", "")

    logger.info(
        f"Получен webhook payment от IP: {client_ip}, Content-Type: {content_type}, Stripe-Signature: {'есть' if stripe_signature else 'нет'}, User-Agent: {user_agent}"
    )

    # Определяем тип webhook
    is_robokassa = "application/x-www-form-urlencoded" in content_type
    is_stripe = stripe_signature is not None
    is_ton = "ton" in user_agent.lower() or "ton-connect" in user_agent.lower()
    is_telegram_stars = False
    is_telegram = not is_robokassa and not is_stripe and not is_ton

    # Проверяем, является ли это Telegram Stars webhook
    if is_telegram:
        try:
            update_json = await request.json()
            if "pre_checkout_query" in update_json or (
                "message" in update_json and "successful_payment" in update_json.get("message", {})
            ):
                is_telegram_stars = True
                is_telegram = False
        except Exception:
            pass  # Если не удалось парсить JSON, продолжаем как обычный Telegram webhook

    # Выбираем соответствующий белый список IP
    if is_robokassa:
        white_list = settings().robokassa_ip_whitelist
    elif is_stripe:
        # Для Stripe не проверяем IP, так как они используют подпись
        white_list = None
    elif is_ton:
        # Для TON не проверяем IP, так как используем подпись транзакции
        white_list = None
    elif is_telegram_stars:
        white_list = settings().white_list_ips  # Telegram Stars
    else:
        white_list = settings().white_list_ips  # Telegram

    # Проверяем IP если это не Stripe и не TON
    if white_list is not None:
        try:
            client_ip_obj = ipaddress.ip_address(client_ip)
            if is_robokassa:
                # Для Robokassa проверяем точное соответствие IP
                if str(client_ip_obj) not in white_list:
                    logger.warning(
                        f"Ненадёжный IP {client_ip_obj} не в белом списке Robokassa {white_list}"
                    )
                    return PlainTextResponse("bad request", status_code=403)
            else:
                # Для Telegram проверяем подсети
                if not any(
                    client_ip_obj in ipaddress.ip_network(ip_net, strict=False)
                    for ip_net in white_list
                ):
                    logger.warning(
                        f"Ненадёжный IP {client_ip_obj} не в белом списке Telegram {white_list}"
                    )
                    return JSONResponse(status_code=403, content={"ok": False})
        except ValueError:
            logger.warning(f"Некорректный IP адрес: {client_ip}")
            return (
                JSONResponse(status_code=400, content={"ok": False})
                if not is_robokassa
                else PlainTextResponse("bad request", status_code=400)
            )

    # Обработка данных в зависимости от типа webhook
    if is_stripe:
        logger.info("Обработка webhook от Stripe")
        return await handle_stripe_webhook(request)
    elif is_robokassa:
        logger.info("Обработка webhook от Robokassa (form-data)")
        return await handle_robokassa_webhook(request)
    elif is_ton:
        logger.info("Обработка webhook от TON Connect")
        return await handle_ton_webhook(request)
    elif is_telegram_stars:
        logger.info("Обработка webhook от Telegram Stars")
        return await handle_telegram_stars_webhook(update_json)
    else:
        logger.info("Обработка webhook от Telegram (JSON)")
        try:
            if "update_json" not in locals():
                update_json = await request.json()
            logger.debug(f"Получен вебхук оплаты от Telegram: {update_json}")
        except Exception as e:
            logger.error(f"Ошибка парсинга JSON: {e}")
            return JSONResponse(status_code=400, content={"ok": False, "error": "Invalid JSON"})

        # Обработка Telegram данных после успешного парсинга JSON
        return await handle_telegram_payment_webhook(update_json)
