"""Règle du cours primaire : une classe = un seul enseignant, pour toutes les matières.

L'enseignant se choisit une fois, sur la classe. Les matières et l'emploi du temps de l'année en
cours (et des années préparées d'avance) le reprennent ; les années passées ne changent jamais.
"""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session, aliased

from app.config.constants import WEEKDAYS
from app.exceptions import BusinessRuleError
from app.models import ClassSubject, SchoolClass, SchoolYear, Teacher, TimetableSlot


def is_open_year(session: Session, year: SchoolYear) -> bool:
    """Année en cours ou à venir (tout est ouvert tant qu'aucune année n'est active)."""
    start = session.scalar(select(SchoolYear.start_date).where(SchoolYear.is_active.is_(True)))
    return start is None or year.start_date >= start


def set_class_teacher(session: Session, klass: SchoolClass, teacher_id: int | None) -> None:
    """Change l'enseignant de la classe, dans ses matières et son emploi du temps."""
    years = [y.id for y in session.scalars(select(SchoolYear)) if is_open_year(session, y)]
    if teacher_id:
        _check_timetable(session, klass, teacher_id, years)
    klass.head_teacher_id = teacher_id
    for model in (ClassSubject, TimetableSlot):
        session.execute(update(model).where(model.class_id == klass.id, model.school_year_id.in_(years))
                        .values(teacher_id=teacher_id))


def resolve_teacher(session: Session, klass: SchoolClass, year: SchoolYear, requested: int | None,
                    current: int | None = None) -> int | None:
    """Enseignant à inscrire sur une matière ou un cours de la classe."""
    if not is_open_year(session, year):
        return requested or current
    if klass.head_teacher_id is None:
        if requested is None:
            return current
        set_class_teacher(session, klass, requested)
    elif requested and requested != klass.head_teacher_id:
        raise BusinessRuleError(
            f"La classe {klass.name} a déjà son enseignant : {klass.head_teacher.full_name}.\n"
            "Une classe n'a qu'un seul enseignant ; changez-le dans « Classes & années »."
        )
    return klass.head_teacher_id


def _check_timetable(session: Session, klass: SchoolClass, teacher_id: int, years: list[int]) -> None:
    """Refuse un enseignant qui fait déjà cours ailleurs aux mêmes heures."""
    mine, other = aliased(TimetableSlot), aliased(TimetableSlot)
    clash = session.execute(
        select(other.weekday, SchoolClass.name)
        .join(mine, (mine.school_year_id == other.school_year_id) & (mine.weekday == other.weekday)
              & (mine.start_time < other.end_time) & (mine.end_time > other.start_time))
        .join(SchoolClass, SchoolClass.id == other.class_id)
        .where(mine.class_id == klass.id, mine.school_year_id.in_(years),
               other.class_id != klass.id, other.teacher_id == teacher_id)).first()
    if clash:
        teacher = session.get(Teacher, teacher_id)
        raise BusinessRuleError(
            f"{teacher.full_name} fait déjà cours en {clash.name} le {WEEKDAYS[clash.weekday].lower()} aux mêmes "
            f"heures que la classe {klass.name}. Modifiez d'abord l'emploi du temps."
        )
