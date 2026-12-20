"""Paiements de scolarité.

Un paiement n'est jamais supprimé : il peut être annulé (is_cancelled) avec
un motif obligatoire, la date et l'utilisateur ayant annulé.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, now

if TYPE_CHECKING:
    from app.models.enrollment import Enrollment
    from app.models.receipt import Receipt
    from app.models.user import User


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("length(trim(payer_name)) > 0", name="payer_name_not_empty"),
        CheckConstraint(
            "is_cancelled = 0 OR (cancel_reason IS NOT NULL "
            "AND length(trim(cancel_reason)) > 0 AND cancelled_at IS NOT NULL)",
            name="cancel_requires_reason",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("enrollments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(50), nullable=False)
    payer_name: Mapped[str] = mapped_column(String(150), nullable=False)
    payer_phone: Mapped[str | None] = mapped_column(String(30))
    payment_date: Mapped[date] = mapped_column(Date, default=date.today, nullable=False, index=True)
    reference: Mapped[str | None] = mapped_column(String(100))
    recorded_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, nullable=False)

    is_cancelled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancelled_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    cancel_reason: Mapped[str | None] = mapped_column(Text)

    enrollment: Mapped["Enrollment"] = relationship(back_populates="payments")
    recorder: Mapped["User"] = relationship(foreign_keys=[recorded_by])
    canceller: Mapped["User | None"] = relationship(foreign_keys=[cancelled_by])
    receipt: Mapped["Receipt | None"] = relationship(back_populates="payment", uselist=False)

    def __repr__(self) -> str:
        return f"<Payment {self.id} {self.amount} enrollment={self.enrollment_id}>"
