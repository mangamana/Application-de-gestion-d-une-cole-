"""Enseignants et matières qu'ils peuvent enseigner.

Les classes enseignées découlent des attributions (``class_subjects``) :
un enseignant n'est pas rattaché « en dur » à une classe.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Column, ForeignKey, Index, String, Table
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.constants import GENDER_LABELS
from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.subject import ClassSubject, Subject

teacher_subjects = Table(
    "teacher_subjects",
    Base.metadata,
    Column("teacher_id", ForeignKey("teachers.id", ondelete="CASCADE"), primary_key=True),
    Column("subject_id", ForeignKey("subjects.id", ondelete="CASCADE"), primary_key=True),
)


class Teacher(TimestampMixin, Base):
    __tablename__ = "teachers"
    __table_args__ = (
        CheckConstraint("gender IS NULL OR gender IN ('M', 'F')", name="gender_valid"),
        CheckConstraint("length(trim(matricule)) > 0", name="matricule_not_empty"),
        Index("ix_teachers_names", "last_name", "first_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    matricule: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    gender: Mapped[str | None] = mapped_column(String(1))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(150))
    address: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    subjects: Mapped[list["Subject"]] = relationship(secondary=teacher_subjects, order_by="Subject.name")
    assignments: Mapped[list["ClassSubject"]] = relationship(back_populates="teacher")

    @property
    def full_name(self) -> str:
        return f"{self.last_name.upper()} {self.first_name}"

    @property
    def gender_label(self) -> str:
        return GENDER_LABELS.get(self.gender or "", "")

    def __repr__(self) -> str:
        return f"<Teacher {self.matricule} {self.full_name}>"
