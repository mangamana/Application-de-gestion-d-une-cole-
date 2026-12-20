"""Classes de l'établissement (CP1, CE2 A, CM2…), communes à toutes les années."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.enrollment import Enrollment
    from app.models.teacher import Teacher
    from app.models.tuition_fee import TuitionFee


class SchoolClass(TimestampMixin, Base):
    __tablename__ = "classes"
    __table_args__ = (
        CheckConstraint("capacity IS NULL OR capacity > 0", name="capacity_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    level: Mapped[str] = mapped_column(String(30), nullable=False)
    series: Mapped[str | None] = mapped_column(String(20))
    capacity: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    head_teacher_id: Mapped[int | None] = mapped_column(
        ForeignKey("teachers.id", ondelete="SET NULL"), index=True
    )

    head_teacher: Mapped["Teacher | None"] = relationship()
    enrollments: Mapped[list["Enrollment"]] = relationship(back_populates="school_class")
    tuition_fees: Mapped[list["TuitionFee"]] = relationship(back_populates="school_class")

    def __repr__(self) -> str:
        return f"<SchoolClass {self.name}>"
