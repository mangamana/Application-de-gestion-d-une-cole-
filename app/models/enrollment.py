"""Inscriptions : lien élève ↔ classe ↔ année scolaire.

Un élève peut avoir une inscription par année scolaire (contrainte unique).
Les paiements sont toujours rattachés à une inscription.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.constants import (
    ENROLLMENT_ACTIVE,
    ENROLLMENT_STATUS_LABELS,
    ENROLLMENT_STATUSES,
)
from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.class_model import SchoolClass
    from app.models.payment import Payment
    from app.models.school_year import SchoolYear
    from app.models.student import Student

_STATUSES_SQL = ", ".join(f"'{status}'" for status in ENROLLMENT_STATUSES)


class Enrollment(TimestampMixin, Base):
    __tablename__ = "enrollments"
    __table_args__ = (
        UniqueConstraint("student_id", "school_year_id", name="uq_enrollments_student_year"),
        CheckConstraint(f"status IN ({_STATUSES_SQL})", name="status_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    class_id: Mapped[int] = mapped_column(
        ForeignKey("classes.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    school_year_id: Mapped[int] = mapped_column(
        ForeignKey("school_years.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    enrollment_date: Mapped[date] = mapped_column(Date, default=date.today, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=ENROLLMENT_ACTIVE, nullable=False)

    student: Mapped["Student"] = relationship(back_populates="enrollments")
    school_class: Mapped["SchoolClass"] = relationship(back_populates="enrollments")
    school_year: Mapped["SchoolYear"] = relationship(back_populates="enrollments")
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="enrollment", order_by="Payment.payment_date"
    )

    @property
    def status_label(self) -> str:
        return ENROLLMENT_STATUS_LABELS.get(self.status, self.status)

    def __repr__(self) -> str:
        return (
            f"<Enrollment student={self.student_id} class={self.class_id} "
            f"year={self.school_year_id}>"
        )
