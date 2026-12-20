"""Frais de scolarité par classe et par année scolaire (montants entiers en FCFA)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.class_model import SchoolClass
    from app.models.school_year import SchoolYear


class TuitionFee(TimestampMixin, Base):
    __tablename__ = "tuition_fees"
    __table_args__ = (
        UniqueConstraint("class_id", "school_year_id", name="uq_tuition_fees_class_year"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(
        ForeignKey("classes.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    school_year_id: Mapped[int] = mapped_column(
        ForeignKey("school_years.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str | None] = mapped_column(String(255))

    school_class: Mapped["SchoolClass"] = relationship(back_populates="tuition_fees")
    school_year: Mapped["SchoolYear"] = relationship(back_populates="tuition_fees")

    def __repr__(self) -> str:
        return f"<TuitionFee class={self.class_id} year={self.school_year_id} {self.amount}>"
