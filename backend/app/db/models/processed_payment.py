"""Payment-idempotency marker (Phase 2 — fixes the is_payment_processed TOCTOU).

One row per claimed payment inv_id. The PRIMARY KEY on inv_id makes claiming atomic:
`INSERT ... ON CONFLICT (inv_id) DO NOTHING` lets exactly one of two concurrent identical
webhooks win the claim, so a subscription is credited only once.
"""

from datetime import datetime

from sqlalchemy import Column, DateTime, String

from app.db.base import Base


class ProcessedPayment(Base):
    __tablename__ = "processed_payments"

    inv_id = Column(String, primary_key=True)
    claimed_at = Column(DateTime, default=datetime.utcnow, nullable=False)
