"""TON on-chain transaction verification (moved from main.py, Phase 1).

Fail-closed: returns False whenever verification is disabled, misconfigured, the tx is not
found among the wallet's recent transactions, or the toncenter call errors.
"""

from app.core.config import settings
from app.core.logging import logger


async def verify_ton_transaction(tx_hash: str, expected_ton: float = 0.0) -> bool:
    """Проверяет, что транзакция tx_hash существует, входящая на наш кошелёк и сумма >= expected_ton."""
    if not settings().ton_verify_enabled:
        logger.warning("TON verify отключён (TON_VERIFY_ENABLED=false) — активация запрещена")
        return False
    if not settings().ton_wallet_address or not tx_hash:
        logger.error("TON verify: не задан TON_WALLET_ADDRESS или пустой hash — отклоняем")
        return False
    try:
        import aiohttp

        params = {"address": settings().ton_wallet_address, "limit": 50}
        headers = (
            {"X-API-Key": settings().toncenter_api_key} if settings().toncenter_api_key else {}
        )
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{settings().toncenter_api}/getTransactions",
                params=params,  # type: ignore[arg-type]
                headers=headers,
                timeout=15,  # type: ignore[arg-type]  # aiohttp accepts a bare number (legacy)
            ) as resp:
                data = await resp.json()
        if not data.get("ok"):
            logger.error(f"TON verify: toncenter ответил не ok: {data}")
            return False
        expected_nano = int(float(expected_ton or 0) * 1e9)
        for tx in data.get("result", []):
            in_msg = tx.get("in_msg", {})
            tx_hash_candidates = {
                tx.get("transaction_id", {}).get("hash", ""),
                in_msg.get("hash", ""),
            }
            if tx_hash in tx_hash_candidates:
                value = int(in_msg.get("value", 0) or 0)
                if value >= expected_nano:
                    logger.info(f"TON verify OK: {tx_hash} value={value} >= {expected_nano}")
                    return True
                logger.error(f"TON verify: сумма {value} < ожидаемой {expected_nano} для {tx_hash}")
                return False
        logger.error(f"TON verify: транзакция {tx_hash} не найдена среди последних на кошельке")
        return False
    except Exception as e:
        logger.error(f"TON verify: ошибка обращения к toncenter: {e}")
        return False
