"""Absences et retards : saisie (individuelle ou appel de classe), justification, statistiques."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, time

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.config.constants import (
    ATTENDANCE_ABSENCE,
    ATTENDANCE_JUSTIFIED_LABELS,
    ATTENDANCE_KIND_LABELS,
    ATTENDANCE_KINDS,
    ATTENDANCE_LATE,
    AUDIT_ATTENDANCE_CREATE,
    AUDIT_ATTENDANCE_DELETE,
    AUDIT_ATTENDANCE_UPDATE,
    ENROLLMENT_ACTIVE,
)
from app.database.database import Database
from app.exceptions import NotFoundError, PermissionDeniedError, ValidationError
from app.models import Attendance, ClassSubject, Enrollment, SchoolClass, SchoolYear, Student, User
from app.services.audit_service import log_action
from app.services.permissions import (
    PERM_ATTENDANCE_EDIT,
    PERM_ATTENDANCE_VIEW,
    CurrentUser,
    is_restricted_teacher,
    require_permission,
)
from app.services.timetable_service import parse_time
from app.utils.validators import optional_text, parse_date

MONTHS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")


def teacher_class_ids(session: Session, teacher_id: int | None, year_id: int) -> set[int]:
    """Classes d'un enseignant pour une année : ses cours et ses classes principales."""
    if not teacher_id:
        return set()
    taught = set(session.scalars(select(ClassSubject.class_id).where(
        ClassSubject.school_year_id == year_id, ClassSubject.teacher_id == teacher_id)))
    headed = set(session.scalars(select(SchoolClass.id).where(SchoolClass.head_teacher_id == teacher_id)))
    return taught | headed


@dataclass(frozen=True)
class AttendanceRow:
    id: int
    enrollment_id: int
    student_id: int
    matricule: str
    student_name: str
    class_name: str
    year_label: str
    kind: str
    event_date: date
    event_time: time | None
    minutes_late: int | None
    reason: str | None
    justification: str | None
    is_justified: bool
    recorded_by: str | None

    @property
    def kind_label(self) -> str:
        return ATTENDANCE_KIND_LABELS.get(self.kind, self.kind)

    @property
    def status_label(self) -> str:
        return ATTENDANCE_JUSTIFIED_LABELS[self.is_justified]


@dataclass(frozen=True)
class AttendanceStats:
    absences: int = 0
    lates: int = 0
    justified_absences: int = 0
    unjustified_absences: int = 0
    justified_lates: int = 0
    unjustified_lates: int = 0
    late_minutes: int = 0

    @classmethod
    def from_rows(cls, rows: list[AttendanceRow]) -> "AttendanceStats":
        absences = [r for r in rows if r.kind == ATTENDANCE_ABSENCE]
        lates = [r for r in rows if r.kind == ATTENDANCE_LATE]
        return cls(
            absences=len(absences), lates=len(lates),
            justified_absences=sum(r.is_justified for r in absences),
            unjustified_absences=sum(not r.is_justified for r in absences),
            justified_lates=sum(r.is_justified for r in lates),
            unjustified_lates=sum(not r.is_justified for r in lates),
            late_minutes=sum(r.minutes_late or 0 for r in lates),
        )


@dataclass(frozen=True)
class RollCallLine:
    enrollment_id: int
    matricule: str
    student_name: str
    absent: bool
    minutes_late: int | None


class AttendanceService:
    def __init__(self, database: Database) -> None:
        self._db = database

    # ------------------------------------------------------------ lecture
    def list_records(
        self, actor: CurrentUser | None, year_id: int | None = None, *, class_id: int | None = None,
        student_id: int | None = None, kind: str | None = None, justified: bool | None = None,
        date_from: date | None = None, date_to: date | None = None, query: str = "",
    ) -> list[AttendanceRow]:
        if actor is not None:
            require_permission(actor, PERM_ATTENDANCE_VIEW)
        recorder = aliased(User)
        stmt = (
            select(Attendance, Enrollment, Student, SchoolClass.name, SchoolYear.label, recorder.full_name)
            .join(Enrollment, Enrollment.id == Attendance.enrollment_id)
            .join(Student, Student.id == Enrollment.student_id)
            .join(SchoolClass, SchoolClass.id == Enrollment.class_id)
            .join(SchoolYear, SchoolYear.id == Enrollment.school_year_id)
            .outerjoin(recorder, recorder.id == Attendance.recorded_by)
            .order_by(Attendance.event_date.desc(), Student.last_name, Student.first_name)
        )
        if year_id:
            stmt = stmt.where(Enrollment.school_year_id == year_id)
        if class_id:
            stmt = stmt.where(Enrollment.class_id == class_id)
        if student_id:
            stmt = stmt.where(Enrollment.student_id == student_id)
        if kind:
            stmt = stmt.where(Attendance.kind == kind)
        if justified is not None:
            stmt = stmt.where(Attendance.is_justified.is_(justified))
        if date_from:
            stmt = stmt.where(Attendance.event_date >= date_from)
        if date_to:
            stmt = stmt.where(Attendance.event_date <= date_to)
        for term in query.split():
            like = f"%{term}%"
            stmt = stmt.where(or_(Student.last_name.ilike(like), Student.first_name.ilike(like),
                                  Student.matricule.ilike(like), Attendance.reason.ilike(like)))
        with self._db.session_scope() as session:
            if actor is not None and is_restricted_teacher(actor) and year_id:
                stmt = stmt.where(Enrollment.class_id.in_(teacher_class_ids(session, actor.teacher_id, year_id)
                                                          or {-1}))
            return [
                AttendanceRow(a.id, e.id, s.id, s.matricule, s.full_name, class_name, year_label, a.kind,
                              a.event_date, a.event_time, a.minutes_late, a.reason, a.justification, a.is_justified,
                              recorded_by)
                for a, e, s, class_name, year_label, recorded_by in session.execute(stmt)
            ]

    def stats(self, actor: CurrentUser | None, year_id: int | None = None, **filters) -> AttendanceStats:
        return AttendanceStats.from_rows(self.list_records(actor, year_id, **filters))

    def monthly_counts(self, year_id: int) -> list[tuple[str, int, int]]:
        """(mois, absences, retards) pour le tableau de bord."""
        stmt = (select(func.strftime("%Y-%m", Attendance.event_date), Attendance.kind, func.count(Attendance.id))
                .join(Enrollment, Enrollment.id == Attendance.enrollment_id)
                .where(Enrollment.school_year_id == year_id)
                .group_by(func.strftime("%Y-%m", Attendance.event_date), Attendance.kind)
                .order_by(func.strftime("%Y-%m", Attendance.event_date)))
        counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        with self._db.session_scope() as session:
            for month, kind, n in session.execute(stmt):
                counts[month][0 if kind == ATTENDANCE_ABSENCE else 1] += int(n)
        return [(f"{MONTHS[int(m[5:7]) - 1]} {m[:4]}", a, l) for m, (a, l) in sorted(counts.items())]

    def roll_call_sheet(self, actor: CurrentUser, class_id: int, year_id: int, event_date: date) -> list[RollCallLine]:
        """Liste d'appel de la classe, avec ce qui est déjà enregistré pour ce jour."""
        require_permission(actor, PERM_ATTENDANCE_VIEW)
        with self._db.session_scope() as session:
            enrollments = session.scalars(
                select(Enrollment).join(Student, Student.id == Enrollment.student_id)
                .where(Enrollment.class_id == class_id, Enrollment.school_year_id == year_id,
                       Enrollment.status == ENROLLMENT_ACTIVE)
                .order_by(Student.last_name, Student.first_name)).all()
            existing = defaultdict(dict)
            for a in session.scalars(select(Attendance).where(
                    Attendance.enrollment_id.in_([e.id for e in enrollments] or [-1]),
                    Attendance.event_date == event_date)):
                existing[a.enrollment_id][a.kind] = a
            return [RollCallLine(e.id, e.student.matricule, e.student.full_name,
                                 ATTENDANCE_ABSENCE in existing[e.id],
                                 existing[e.id][ATTENDANCE_LATE].minutes_late if ATTENDANCE_LATE in existing[e.id]
                                 else None) for e in enrollments]

    # ------------------------------------------------------------ écriture
    def record(self, actor: CurrentUser, enrollment_id: int, kind: str, event_date: object,
               event_time: object = None, minutes_late: int | None = None, reason: str | None = None,
               justification: str | None = None, is_justified: bool = False) -> int:
        require_permission(actor, PERM_ATTENDANCE_EDIT)
        values = self._validate(kind, event_date, event_time, minutes_late, reason, justification)
        with self._db.session_scope() as session:
            enrollment = self._enrollment(session, actor, enrollment_id)
            item = Attendance(enrollment_id=enrollment.id, kind=kind, recorded_by=actor.id,
                              is_justified=bool(is_justified), **values)
            session.add(item)
            session.flush()
            log_action(session, actor, AUDIT_ATTENDANCE_CREATE, self._describe(enrollment, item), "attendance", item.id)
            return item.id

    def update(self, actor: CurrentUser, attendance_id: int, kind: str, event_date: object,
               event_time: object = None, minutes_late: int | None = None, reason: str | None = None,
               justification: str | None = None, is_justified: bool = False) -> None:
        require_permission(actor, PERM_ATTENDANCE_EDIT)
        values = self._validate(kind, event_date, event_time, minutes_late, reason, justification)
        with self._db.session_scope() as session:
            item = self._get(session, attendance_id)
            enrollment = self._enrollment(session, actor, item.enrollment_id)
            item.kind, item.is_justified = kind, bool(is_justified)
            for key, value in values.items():
                setattr(item, key, value)
            log_action(session, actor, AUDIT_ATTENDANCE_UPDATE, self._describe(enrollment, item), "attendance", item.id)

    def justify(self, actor: CurrentUser, attendance_id: int, justification: str) -> None:
        require_permission(actor, PERM_ATTENDANCE_EDIT)
        text = optional_text(justification, "Justification", 1000)
        if not text:
            raise ValidationError("Indiquez la justification (certificat médical, mot des parents…).")
        with self._db.session_scope() as session:
            item = self._get(session, attendance_id)
            enrollment = self._enrollment(session, actor, item.enrollment_id)
            item.justification, item.is_justified = text, True
            log_action(session, actor, AUDIT_ATTENDANCE_UPDATE, "Justifiée : " + self._describe(enrollment, item),
                       "attendance", item.id)

    def delete(self, actor: CurrentUser, attendance_id: int) -> None:
        require_permission(actor, PERM_ATTENDANCE_EDIT)
        with self._db.session_scope() as session:
            item = self._get(session, attendance_id)
            enrollment = self._enrollment(session, actor, item.enrollment_id)
            description = self._describe(enrollment, item)
            session.delete(item)
            log_action(session, actor, AUDIT_ATTENDANCE_DELETE, description, "attendance", attendance_id)

    def save_roll_call(self, actor: CurrentUser, class_id: int, year_id: int, event_date: object,
                       lines: dict[int, tuple[bool, int | None]], reason: str | None = None) -> tuple[int, int]:
        """Appel de classe : ``lines`` = {inscription: (absent, minutes de retard)}.

        Synchronise la journée : ajoute ce qui est coché, retire ce qui a été décoché
        (sauf les absences déjà justifiées, qui sont conservées). Retourne (absences, retards).
        """
        require_permission(actor, PERM_ATTENDANCE_EDIT)
        when = parse_date(event_date, "Date de l'appel", required=True)
        if when > date.today():
            raise ValidationError("La date de l'appel ne peut pas être dans le futur.")
        clean_reason = optional_text(reason, "Motif", 255)
        with self._db.session_scope() as session:
            klass = session.get(SchoolClass, class_id)
            if klass is None:
                raise NotFoundError("Classe introuvable.")
            self._check_class_access(session, actor, class_id, year_id)
            valid = set(session.scalars(select(Enrollment.id).where(
                Enrollment.class_id == class_id, Enrollment.school_year_id == year_id)))
            if set(lines) - valid:
                raise ValidationError("Certains élèves n'appartiennent pas à cette classe.")
            existing = defaultdict(dict)
            for a in session.scalars(select(Attendance).where(Attendance.enrollment_id.in_(list(lines) or [-1]),
                                                              Attendance.event_date == when)):
                existing[a.enrollment_id][a.kind] = a
            absences = lates = 0
            for enrollment_id, (absent, minutes) in lines.items():
                if absent and minutes:
                    raise ValidationError("Un élève ne peut pas être à la fois absent et en retard.")
                for kind, wanted in ((ATTENDANCE_ABSENCE, absent), (ATTENDANCE_LATE, bool(minutes))):
                    current = existing[enrollment_id].get(kind)
                    if wanted and current is None:
                        session.add(Attendance(enrollment_id=enrollment_id, kind=kind, event_date=when,
                                               minutes_late=int(minutes) if kind == ATTENDANCE_LATE else None,
                                               reason=clean_reason, recorded_by=actor.id))
                    elif wanted and kind == ATTENDANCE_LATE:
                        current.minutes_late = int(minutes)
                    elif not wanted and current is not None and not current.is_justified:
                        session.delete(current)
                absences += bool(absent)
                lates += bool(minutes)
            log_action(session, actor, AUDIT_ATTENDANCE_CREATE,
                       f"Appel {klass.name} du {when:%d/%m/%Y} : {absences} absence(s), {lates} retard(s).",
                       "class", class_id)
            return absences, lates

    # ------------------------------------------------------------ outils
    @staticmethod
    def _validate(kind: str, event_date: object, event_time: object, minutes_late: int | None,
                  reason: str | None, justification: str | None) -> dict:
        if kind not in ATTENDANCE_KINDS:
            raise ValidationError("Type invalide : absence ou retard.")
        when = parse_date(event_date, "Date", required=True)
        if when > date.today():
            raise ValidationError("La date ne peut pas être dans le futur.")
        at = parse_time(event_time, "Heure") if event_time not in (None, "") else None
        minutes = int(minutes_late) if minutes_late not in (None, "", 0) else None
        if minutes is not None and not 0 < minutes <= 600:
            raise ValidationError("La durée du retard doit être comprise entre 1 et 600 minutes.")
        if kind == ATTENDANCE_ABSENCE:
            minutes = None
        return dict(event_date=when, event_time=at, minutes_late=minutes,
                    reason=optional_text(reason, "Motif", 255),
                    justification=optional_text(justification, "Justification", 1000))

    def _enrollment(self, session: Session, actor: CurrentUser, enrollment_id: int) -> Enrollment:
        enrollment = session.get(Enrollment, enrollment_id)
        if enrollment is None:
            raise NotFoundError("Inscription introuvable.")
        self._check_class_access(session, actor, enrollment.class_id, enrollment.school_year_id)
        return enrollment

    @staticmethod
    def _check_class_access(session: Session, actor: CurrentUser, class_id: int, year_id: int) -> None:
        if is_restricted_teacher(actor) and class_id not in teacher_class_ids(session, actor.teacher_id, year_id):
            raise PermissionDeniedError("Vous ne pouvez gérer les absences que de vos propres classes.")

    @staticmethod
    def _describe(enrollment: Enrollment, item: Attendance) -> str:
        label = ATTENDANCE_KIND_LABELS.get(item.kind, item.kind)
        extra = f" ({item.minutes_late} min)" if item.minutes_late else ""
        return f"{label}{extra} de {enrollment.student.full_name} le {item.event_date:%d/%m/%Y}."

    @staticmethod
    def _get(session: Session, attendance_id: int) -> Attendance:
        item = session.get(Attendance, attendance_id)
        if item is None:
            raise NotFoundError("Absence ou retard introuvable.")
        return item


__all__ = ["AttendanceRow", "AttendanceService", "AttendanceStats", "RollCallLine", "teacher_class_ids"]
