"""Absences et retards, rattachés à l'inscription (donc à la classe et à l'année)."""

from __future__ import annotations

from datetime import date, time
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Index, Integer, String, Text, Time
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.constants import ATTENDANCE_KIND_LABELS, ATTENDANCE_KINDS
from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.enrollment import Enrollment

_KINDS_SQL = ", ".join(f"'{k}'" for k in ATTENDANCE_KINDS)


class Attendance(TimestampMixin, Base):
    __tablename__ = "attendance"
    __table_args__ = (
        CheckConstraint(f"kind IN ({_KINDS_SQL})", name="kind_valid"),
        CheckConstraint("minutes_late IS NULL OR minutes_late > 0", name="minutes_positive"),
        Index("ix_attendance_enrollment_date", "enrollment_id", "event_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("enrollments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    event_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    event_time: Mapped[time | None] = mapped_column(Time)
    minutes_late: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(255))
    justification: Mapped[str | None] = mapped_column(Text)
    is_justified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    enrollment: Mapped["Enrollment"] = relationship()

    @property
    def kind_label(self) -> str:
        return ATTENDANCE_KIND_LABELS.get(self.kind, self.kind)

    def __repr__(self) -> str:
        return f"<Attendance {self.kind} {self.event_date} enrollment={self.enrollment_id}>"
