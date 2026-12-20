"""Reçus de paiement et compteur annuel de numérotation.

Numéro au format ``REC-2026-000001`` : unique, un reçu par paiement.
Les signatures sont stockées en PNG (binaire) directement dans la base,
ce qui les inclut automatiquement dans les sauvegardes.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, now

if TYPE_CHECKING:
    from app.models.payment import Payment
    from app.models.user import User


class Receipt(Base):
    __tablename__ = "receipts"

    id: Mapped[int] = mapped_column(primary_key=True)
    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"), unique=True, nullable=False
    )
    receipt_number: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    pdf_path: Mapped[str | None] = mapped_column(String(500))
    payer_signature: Mapped[bytes | None] = mapped_column(LargeBinary)
    agent_signature: Mapped[bytes | None] = mapped_column(LargeBinary)
    issued_at: Mapped[datetime] = mapped_column(DateTime, default=now, nullable=False)
    issued_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    payment: Mapped["Payment"] = relationship(back_populates="receipt")
    issuer: Mapped["User"] = relationship()

    def __repr__(self) -> str:
        return f"<Receipt {self.receipt_number}>"


class ReceiptSequence(Base):
    """Dernier numéro attribué pour une année civile donnée."""

    __tablename__ = "receipt_sequences"
    __table_args__ = (CheckConstraint("last_number >= 0", name="last_number_positive"),)

    year: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    last_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
