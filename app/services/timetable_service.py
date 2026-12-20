"""Emplois du temps : créneaux par classe et par enseignant, avec contrôle des conflits.

Deux créneaux d'une même année et d'un même jour sont en conflit s'ils se chevauchent
(début < fin de l'autre et fin > début de l'autre) et partagent la classe, l'enseignant
ou la salle.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import time

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config.constants import AUDIT_TIMETABLE_DELETE, AUDIT_TIMETABLE_UPDATE, WEEKDAYS
from app.database.database import Database
from app.exceptions import BusinessRuleError, NotFoundError, ValidationError
from app.models import ClassSubject, SchoolClass, SchoolYear, Subject, Teacher, TimetableSlot
from app.services.audit_service import log_action
from app.services.class_teacher import is_open_year, resolve_teacher
from app.services.permissions import PERM_TIMETABLE_EDIT, CurrentUser, require_permission
from app.utils.validators import optional_text

EARLIEST, LATEST = time(6, 0), time(20, 0)


def parse_time(value: object, label: str = "Heure") -> time:
    """« 8h », « 08:00 », « 8h30 » ou un objet ``time``."""
    if isinstance(value, time):
        return value.replace(second=0, microsecond=0)
    text = str(value or "").strip().lower().replace("h", ":")
    match = re.fullmatch(r"(\d{1,2})(?::(\d{0,2}))?", text)
    if not match:
        raise ValidationError(f"{label} invalide : utilisez le format 08:00.")
    hours, minutes = int(match.group(1)), int(match.group(2) or 0)
    if hours > 23 or minutes > 59:
        raise ValidationError(f"{label} invalide : utilisez le format 08:00.")
    return time(hours, minutes)


def hhmm(value: time) -> str:
    return value.strftime("%H:%M")


@dataclass(frozen=True)
class SlotRow:
    id: int
    year_id: int
    class_id: int
    class_name: str
    subject_id: int
    subject_name: str
    teacher_id: int | None
    teacher_name: str | None
    weekday: int
    start_time: time
    end_time: time
    room: str | None

    @property
    def weekday_label(self) -> str:
        return WEEKDAYS.get(self.weekday, str(self.weekday))

    @property
    def hours(self) -> str:
        return f"{hhmm(self.start_time)} - {hhmm(self.end_time)}"

    @property
    def duration_minutes(self) -> int:
        return (self.end_time.hour * 60 + self.end_time.minute) - (self.start_time.hour * 60 + self.start_time.minute)


def _row(s: TimetableSlot) -> SlotRow:
    return SlotRow(s.id, s.school_year_id, s.class_id, s.school_class.name, s.subject_id, s.subject.name,
                   s.teacher_id, s.teacher.full_name if s.teacher else None, s.weekday, s.start_time, s.end_time,
                   s.room)


def normalize_room(room: str | None) -> str:
    return " ".join((room or "").lower().split())


class TimetableService:
    def __init__(self, database: Database) -> None:
        self._db = database

    def list_slots(self, year_id: int, *, class_id: int | None = None, teacher_id: int | None = None,
                   room: str | None = None) -> list[SlotRow]:
        stmt = (select(TimetableSlot).where(TimetableSlot.school_year_id == year_id)
                .order_by(TimetableSlot.weekday, TimetableSlot.start_time))
        if class_id:
            stmt = stmt.where(TimetableSlot.class_id == class_id)
        if teacher_id:
            stmt = stmt.where(TimetableSlot.teacher_id == teacher_id)
        with self._db.session_scope() as session:
            rows = [_row(s) for s in session.scalars(stmt)]
        if room:
            rows = [r for r in rows if normalize_room(r.room) == normalize_room(room)]
        return rows

    def get_slot(self, slot_id: int) -> SlotRow:
        with self._db.session_scope() as session:
            return _row(self._get(session, slot_id))

    def rooms(self, year_id: int | None = None) -> list[str]:
        stmt = select(TimetableSlot.room).distinct().where(TimetableSlot.room.is_not(None))
        if year_id:
            stmt = stmt.where(TimetableSlot.school_year_id == year_id)
        with self._db.session_scope() as session:
            return sorted({r for r in session.scalars(stmt) if r}, key=str.lower)

    def default_teacher(self, year_id: int, class_id: int, subject_id: int) -> int | None:
        """Enseignant de la classe ; pour une année passée, celui qui avait la matière."""
        with self._db.session_scope() as session:
            klass, year = session.get(SchoolClass, class_id), session.get(SchoolYear, year_id)
            if klass is not None and klass.head_teacher_id and year is not None and is_open_year(session, year):
                return klass.head_teacher_id
            return session.scalar(select(ClassSubject.teacher_id).where(
                ClassSubject.school_year_id == year_id, ClassSubject.class_id == class_id,
                ClassSubject.subject_id == subject_id))

    def find_conflicts(self, year_id: int, weekday: int, start: time, end: time, class_id: int,
                       teacher_id: int | None, room: str | None, exclude_id: int | None = None) -> list[str]:
        with self._db.session_scope() as session:
            return self._conflicts(session, year_id, weekday, start, end, class_id, teacher_id, room, exclude_id)

    def save_slot(self, actor: CurrentUser, year_id: int, class_id: int, subject_id: int, teacher_id: int | None,
                  weekday: int, start: object, end: object, room: str | None = None,
                  slot_id: int | None = None) -> SlotRow:
        require_permission(actor, PERM_TIMETABLE_EDIT)
        if weekday not in WEEKDAYS:
            raise ValidationError("Jour invalide.")
        start_time, end_time = parse_time(start, "Heure de début"), parse_time(end, "Heure de fin")
        if end_time <= start_time:
            raise ValidationError("L'heure de fin doit être postérieure à l'heure de début.")
        if start_time < EARLIEST or end_time > LATEST:
            raise ValidationError(f"Les cours ont lieu entre {hhmm(EARLIEST)} et {hhmm(LATEST)}.")
        clean_room = optional_text(room, "Salle", 50)
        with self._db.session_scope() as session:
            year = session.get(SchoolYear, year_id)
            klass = session.get(SchoolClass, class_id)
            subject = session.get(Subject, subject_id)
            if year is None or klass is None or subject is None:
                raise NotFoundError("Année, classe ou matière introuvable.")
            teacher = session.get(Teacher, teacher_id) if teacher_id else None
            if teacher_id and teacher is None:
                raise NotFoundError("Enseignant introuvable.")
            slot = self._get(session, slot_id) if slot_id else TimetableSlot()
            same_class = slot.class_id == class_id
            teacher_id = resolve_teacher(session, klass, year, teacher_id, slot.teacher_id if same_class else None)
            teacher = session.get(Teacher, teacher_id) if teacher_id else None
            conflicts = self._conflicts(session, year_id, weekday, start_time, end_time, class_id, teacher_id,
                                        clean_room, slot_id)
            if conflicts:
                raise BusinessRuleError("Conflit d'emploi du temps :\n• " + "\n• ".join(conflicts))
            slot.school_year_id, slot.class_id, slot.subject_id, slot.teacher_id = year_id, class_id, subject_id, teacher_id
            slot.weekday, slot.start_time, slot.end_time, slot.room = weekday, start_time, end_time, clean_room
            if slot_id is None:
                session.add(slot)
            session.flush()
            log_action(session, actor, AUDIT_TIMETABLE_UPDATE,
                       f"{klass.name} {year.label} : {subject.name}, {WEEKDAYS[weekday]} {hhmm(start_time)}-"
                       f"{hhmm(end_time)}" + (f", {teacher.full_name}" if teacher else "")
                       + (f", salle {clean_room}" if clean_room else "") + ".", "timetable", slot.id)
            session.refresh(slot)
            return _row(slot)

    def delete_slot(self, actor: CurrentUser, slot_id: int) -> None:
        require_permission(actor, PERM_TIMETABLE_EDIT)
        with self._db.session_scope() as session:
            slot = self._get(session, slot_id)
            description = (f"{slot.school_class.name} : {slot.subject.name}, {WEEKDAYS.get(slot.weekday)} "
                           f"{hhmm(slot.start_time)}-{hhmm(slot.end_time)}.")
            session.delete(slot)
            log_action(session, actor, AUDIT_TIMETABLE_DELETE, description, "timetable", slot_id)

    def weekly_hours(self, year_id: int, class_id: int) -> dict[str, float]:
        """Heures hebdomadaires planifiées par matière (contrôle du volume horaire)."""
        totals: dict[str, float] = {}
        for slot in self.list_slots(year_id, class_id=class_id):
            totals[slot.subject_name] = totals.get(slot.subject_name, 0) + slot.duration_minutes / 60
        return totals

    # ------------------------------------------------------------ outils
    @staticmethod
    def _conflicts(session: Session, year_id: int, weekday: int, start: time, end: time, class_id: int,
                   teacher_id: int | None, room: str | None, exclude_id: int | None) -> list[str]:
        conditions = [TimetableSlot.class_id == class_id]
        if teacher_id:
            conditions.append(TimetableSlot.teacher_id == teacher_id)
        if room:
            conditions.append(func.lower(func.trim(TimetableSlot.room)) == normalize_room(room))
        stmt = select(TimetableSlot).where(
            TimetableSlot.school_year_id == year_id, TimetableSlot.weekday == weekday,
            TimetableSlot.start_time < end, TimetableSlot.end_time > start, or_(*conditions))
        if exclude_id:
            stmt = stmt.where(TimetableSlot.id != exclude_id)
        messages = []
        for other in session.scalars(stmt):
            when = f"le {WEEKDAYS[weekday].lower()} de {hhmm(other.start_time)} à {hhmm(other.end_time)}"
            if other.class_id == class_id:
                messages.append(f"la classe {other.school_class.name} a déjà {other.subject.name} {when}")
            if teacher_id and other.teacher_id == teacher_id:
                messages.append(f"{other.teacher.full_name} enseigne déjà en {other.school_class.name} {when}")
            if room and normalize_room(other.room) == normalize_room(room):
                messages.append(f"la salle {other.room} est déjà occupée par la {other.school_class.name} {when}")
        return messages

    @staticmethod
    def _get(session: Session, slot_id: int) -> TimetableSlot:
        slot = session.get(TimetableSlot, slot_id)
        if slot is None:
            raise NotFoundError("Créneau introuvable.")
        return slot
