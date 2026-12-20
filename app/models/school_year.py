"""Années scolaires. Une seule année peut être active à la fois."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Date, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.enrollment import Enrollment
    from app.models.tuition_fee import TuitionFee


class SchoolYear(TimestampMixin, Base):
    __tablename__ = "school_years"
    __table_args__ = (
        CheckConstraint("end_date > start_date", name="dates_order"),
        # Index unique partiel : au plus une ligne avec is_active = 1.
        Index(
            "uq_school_years_single_active",
            "is_active",
            unique=True,
            sqlite_where=text("is_active = 1"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    enrollments: Mapped[list["Enrollment"]] = relationship(back_populates="school_year")
    tuition_fees: Mapped[list["TuitionFee"]] = relationship(back_populates="school_year")

    def __repr__(self) -> str:
        return f"<SchoolYear {self.label}{' (active)' if self.is_active else ''}>"
