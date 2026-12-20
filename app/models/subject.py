"""Matières et attributions (matière enseignée dans une classe pour une année).

Une attribution porte le coefficient et l'enseignant : c'est elle qui relie
enseignants, matières et classes. Les notes et l'emploi du temps s'y réfèrent.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.class_model import SchoolClass
    from app.models.school_year import SchoolYear
    from app.models.teacher import Teacher


class Subject(TimestampMixin, Base):
    __tablename__ = "subjects"
    __table_args__ = (CheckConstraint("length(trim(name)) > 0", name="name_not_empty"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    def __repr__(self) -> str:
        return f"<Subject {self.code} {self.name}>"


class ClassSubject(TimestampMixin, Base):
    __tablename__ = "class_subjects"
    __table_args__ = (
        UniqueConstraint("class_id", "subject_id", "school_year_id", name="uq_class_subjects_class_subject_year"),
        CheckConstraint("coefficient > 0", name="coefficient_positive"),
        CheckConstraint("hours_per_week IS NULL OR hours_per_week > 0", name="hours_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    school_year_id: Mapped[int] = mapped_column(
        ForeignKey("school_years.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    class_id: Mapped[int] = mapped_column(
        ForeignKey("classes.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    teacher_id: Mapped[int | None] = mapped_column(
        ForeignKey("teachers.id", ondelete="SET NULL"), index=True
    )
    coefficient: Mapped[float] = mapped_column(Float, default=1, nullable=False)
    hours_per_week: Mapped[int | None] = mapped_column(Integer)

    school_year: Mapped["SchoolYear"] = relationship()
    school_class: Mapped["SchoolClass"] = relationship()
    subject: Mapped["Subject"] = relationship()
    teacher: Mapped["Teacher | None"] = relationship(back_populates="assignments")

    def __repr__(self) -> str:
        return f"<ClassSubject class={self.class_id} subject={self.subject_id} year={self.school_year_id}>"
