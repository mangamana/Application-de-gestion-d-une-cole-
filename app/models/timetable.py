"""Créneaux d'emploi du temps (une classe, une matière, un enseignant, une salle).

Les conflits (enseignant, classe ou salle occupés au même moment) sont
contrôlés par le service : SQLite ne sait pas exprimer un chevauchement d'horaires.
"""

from __future__ import annotations

from datetime import time
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Time
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.class_model import SchoolClass
    from app.models.school_year import SchoolYear
    from app.models.subject import Subject
    from app.models.teacher import Teacher


class TimetableSlot(TimestampMixin, Base):
    __tablename__ = "timetables"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 1 AND 7", name="weekday_valid"),
        CheckConstraint("end_time > start_time", name="times_order"),
        Index("ix_timetables_year_day", "school_year_id", "weekday"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    school_year_id: Mapped[int] = mapped_column(
        ForeignKey("school_years.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="RESTRICT"), nullable=False, index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False)
    teacher_id: Mapped[int | None] = mapped_column(
        ForeignKey("teachers.id", ondelete="SET NULL"), index=True
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    room: Mapped[str | None] = mapped_column(String(50))

    school_year: Mapped["SchoolYear"] = relationship()
    school_class: Mapped["SchoolClass"] = relationship()
    subject: Mapped["Subject"] = relationship()
    teacher: Mapped["Teacher | None"] = relationship()

    def __repr__(self) -> str:
        return f"<TimetableSlot class={self.class_id} day={self.weekday} {self.start_time}-{self.end_time}>"
