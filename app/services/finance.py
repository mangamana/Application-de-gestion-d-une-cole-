"""Règles de calcul de la scolarité : reste = montant dû − paiements valides.

Les paiements annulés ne sont jamais comptés. Les statuts sont calculés,
jamais stockés, pour éviter toute incohérence.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config.constants import PAYMENT_STATUS_PAID, PAYMENT_STATUS_PARTIAL, PAYMENT_STATUS_UNPAID
from app.models import Enrollment, Payment
from app.services.tuition_service import get_fee_amount


def compute_status(due: int, paid: int) -> str:
    if paid <= 0:
        return PAYMENT_STATUS_UNPAID
    if paid < due:
        return PAYMENT_STATUS_PARTIAL
    return PAYMENT_STATUS_PAID


@dataclass(frozen=True)
class Balance:
    enrollment_id: int
    due: int
    paid: int
    remaining: int
    status: str
    fee_defined: bool


def paid_total(session: Session, enrollment_id: int, up_to_payment_id: int | None = None) -> int:
    stmt = select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.enrollment_id == enrollment_id, Payment.is_cancelled.is_(False)
    )
    if up_to_payment_id is not None:
        stmt = stmt.where(Payment.id <= up_to_payment_id)
    return int(session.scalar(stmt) or 0)


def make_balance(enrollment_id: int, due: int | None, paid: int) -> Balance:
    due_value = int(due or 0)
    return Balance(
        enrollment_id=enrollment_id,
        due=due_value,
        paid=paid,
        remaining=max(due_value - paid, 0),
        status=compute_status(due_value, paid),
        fee_defined=due is not None,
    )


def compute_balance(session: Session, enrollment: Enrollment) -> Balance:
    due = get_fee_amount(session, enrollment.class_id, enrollment.school_year_id)
    return make_balance(enrollment.id, due, paid_total(session, enrollment.id))
