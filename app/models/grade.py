"""Notes, appréciations par matière et bulletins archivés.

* Plusieurs notes par élève, matière et trimestre (interrogations, devoirs, composition).
* Moyenne de la matière = moyenne des notes ramenées sur 10 ; moyenne générale =
  somme (moyenne × coefficient) / somme des coefficients. Ces moyennes sont calculées.
* ``report_cards`` fige le résultat d'un bulletin généré (moyenne, rang, décision).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.constants import EVALUATION_TYPES, GRADE_MAX_SCORE
from app.models.base import Base, TimestampMixin, now

if TYPE_CHECKING:
    from app.models.enrollment import Enrollment
    from app.models.subject import ClassSubject
    from app.models.term import Term

_EVAL_SQL = ", ".join(f"'{e}'" for e in EVALUATION_TYPES)


class Grade(TimestampMixin, Base):
    __tablename__ = "grades"
    __table_args__ = (
        CheckConstraint("max_score > 0", name="max_score_positive"),
        CheckConstraint("score >= 0 AND score <= max_score", name="score_range"),
        CheckConstraint(f"evaluation_type IN ({_EVAL_SQL})", name="evaluation_type_valid"),
        Index("ix_grades_enrollment_term", "enrollment_id", "term_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("enrollments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    class_subject_id: Mapped[int] = mapped_column(
        ForeignKey("class_subjects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    term_id: Mapped[int] = mapped_column(ForeignKey("terms.id", ondelete="RESTRICT"), nullable=False, index=True)
    evaluation_type: Mapped[str] = mapped_column(String(20), nullable=False)
    label: Mapped[str | None] = mapped_column(String(100))
    score: Mapped[float] = mapped_column(Float, nullable=False)
    max_score: Mapped[float] = mapped_column(Float, default=GRADE_MAX_SCORE, nullable=False)
    grade_date: Mapped[date] = mapped_column(Date, default=date.today, nullable=False)
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    enrollment: Mapped["Enrollment"] = relationship()
    class_subject: Mapped["ClassSubject"] = relationship()
    term: Mapped["Term"] = relationship()

    @property
    def normalized_score(self) -> float:
        return self.score * GRADE_MAX_SCORE / self.max_score

    def __repr__(self) -> str:
        return f"<Grade {self.score}/{self.max_score} enrollment={self.enrollment_id}>"


class SubjectAppreciation(TimestampMixin, Base):
    """Appréciation de l'enseignant pour un élève, une matière et un trimestre."""

    __tablename__ = "subject_appreciations"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "class_subject_id", "term_id", name="uq_subject_appreciations_unique"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("enrollments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    class_subject_id: Mapped[int] = mapped_column(
        ForeignKey("class_subjects.id", ondelete="RESTRICT"), nullable=False
    )
    term_id: Mapped[int] = mapped_column(ForeignKey("terms.id", ondelete="RESTRICT"), nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False)


class ReportCard(Base):
    """Bulletin généré et archivé (une ligne par élève et par trimestre)."""

    __tablename__ = "report_cards"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "term_id", name="uq_report_cards_enrollment_term"),
        CheckConstraint("rank IS NULL OR rank >= 1", name="rank_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("enrollments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    term_id: Mapped[int] = mapped_column(ForeignKey("terms.id", ondelete="RESTRICT"), nullable=False, index=True)
    average: Mapped[float | None] = mapped_column(Float)
    # Barème de la moyenne archivée (les bulletins antérieurs à la version 1.2 étaient sur 20).
    average_on: Mapped[float] = mapped_column(Float, default=GRADE_MAX_SCORE, nullable=False)
    rank: Mapped[int | None] = mapped_column(Integer)
    class_size: Mapped[int | None] = mapped_column(Integer)
    appreciation: Mapped[str | None] = mapped_column(Text)
    decision: Mapped[str | None] = mapped_column(String(100))
    pdf_path: Mapped[str | None] = mapped_column(String(500))
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=now, nullable=False)
    generated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    enrollment: Mapped["Enrollment"] = relationship()
    term: Mapped["Term"] = relationship()
