"""Élèves. Un élève est créé une seule fois puis inscrit chaque année."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Date, Index, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.constants import GENDER_LABELS
from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.enrollment import Enrollment


class Student(TimestampMixin, Base):
    __tablename__ = "students"
    __table_args__ = (
        CheckConstraint("gender IS NULL OR gender IN ('M', 'F')", name="gender_valid"),
        CheckConstraint("length(trim(matricule)) > 0", name="matricule_not_empty"),
        Index("ix_students_names", "last_name", "first_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    matricule: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    gender: Mapped[str | None] = mapped_column(String(1))
    birth_date: Mapped[date | None] = mapped_column(Date)
    birth_place: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(String(255))
    guardian_name: Mapped[str | None] = mapped_column(String(150))
    guardian_phone: Mapped[str | None] = mapped_column(String(30))
    guardian_address: Mapped[str | None] = mapped_column(String(255))
    # Photo réduite (JPEG/PNG) stockée en base : incluse dans les sauvegardes.
    photo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    enrollments: Mapped[list["Enrollment"]] = relationship(
        back_populates="student", order_by="Enrollment.enrollment_date"
    )

    @property
    def full_name(self) -> str:
        return f"{self.last_name.upper()} {self.first_name}"

    @property
    def gender_label(self) -> str:
        return GENDER_LABELS.get(self.gender or "", "")

    def __repr__(self) -> str:
        return f"<Student {self.matricule} {self.full_name}>"
