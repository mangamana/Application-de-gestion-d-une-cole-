"""Périodes d'évaluation (trimestres) d'une année scolaire."""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.constants import TERM_LABEL, TERMS_PER_YEAR
from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.school_year import SchoolYear


class Term(TimestampMixin, Base):
    __tablename__ = "terms"
    __table_args__ = (
        UniqueConstraint("school_year_id", "number", name="uq_terms_year_number"),
        CheckConstraint("number >= 1", name="number_positive"),
        CheckConstraint(
            "start_date IS NULL OR end_date IS NULL OR end_date >= start_date", name="dates_order"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    school_year_id: Mapped[int] = mapped_column(
        ForeignKey("school_years.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(50), nullable=False)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    # Trimestre clôturé : notes et bulletins figés.
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    school_year: Mapped["SchoolYear"] = relationship()

    def __repr__(self) -> str:
        return f"<Term {self.label} year={self.school_year_id}>"


def default_terms(year: "SchoolYear") -> list[Term]:
    """Trois trimestres : rentrée → 31 décembre, janvier → mars, avril → fin d'année.

    Si les dates de l'année ne s'y prêtent pas, les trimestres sont créés sans dates.
    """
    start, end = year.start_date, year.end_date
    bounds: list[tuple[date | None, date | None]] = [(None, None)] * TERMS_PER_YEAR
    if start and end and TERMS_PER_YEAR == 3:
        first_end = date(start.year, 12, 31)
        third_start = date(start.year + 1, 4, 1)
        if start < first_end < third_start < end:
            bounds = [(start, first_end), (first_end + timedelta(days=1), third_start - timedelta(days=1)),
                      (third_start, end)]
    return [
        Term(school_year_id=year.id, number=n, label=TERM_LABEL.format(number=n),
             start_date=bounds[n - 1][0], end_date=bounds[n - 1][1])
        for n in range(1, TERMS_PER_YEAR + 1)
    ]
