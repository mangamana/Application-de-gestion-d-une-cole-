"""Matières et attributions : quelle matière, avec quel enseignant et quel coefficient, dans quelle classe."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config.constants import (
    AUDIT_ASSIGNMENT_DELETE,
    AUDIT_ASSIGNMENT_UPDATE,
    AUDIT_SUBJECT_CREATE,
    AUDIT_SUBJECT_DELETE,
    AUDIT_SUBJECT_UPDATE,
)
from app.database.database import Database
from app.exceptions import BusinessRuleError, NotFoundError, ValidationError
from app.models import ClassSubject, Grade, SchoolClass, SchoolYear, Subject, Teacher, TimetableSlot
from app.services.audit_service import log_action
from app.services.class_teacher import is_open_year, resolve_teacher
from app.services.permissions import PERM_SCHOOL_SETUP, CurrentUser, require_permission
from app.services.teacher_service import AssignmentRow, assignment_row
from app.utils.validators import require_text

MAX_COEFFICIENT = 20


@dataclass(frozen=True)
class SubjectRow:
    id: int
    code: str
    name: str
    is_active: bool
    assignments: int


def parse_coefficient(value: object) -> float:
    """Coefficient strictement positif ; « 2,5 » et « 2.5 » sont acceptés."""
    if isinstance(value, bool):
        raise ValidationError("Coefficient invalide.", field="Coefficient")
    try:
        number = float(str(value).replace(",", ".").strip()) if not isinstance(value, (int, float)) else float(value)
    except ValueError:
        raise ValidationError("Le coefficient doit être un nombre.", field="Coefficient") from None
    if not 0 < number <= MAX_COEFFICIENT:
        raise ValidationError(f"Le coefficient doit être compris entre 0 et {MAX_COEFFICIENT}.", field="Coefficient")
    return round(number, 2)


def format_coefficient(value: float) -> str:
    return f"{value:g}".replace(".", ",")


class SubjectService:
    def __init__(self, database: Database) -> None:
        self._db = database

    # ------------------------------------------------------------ matières
    def list_subjects(self, include_inactive: bool = True) -> list[SubjectRow]:
        counts = (select(ClassSubject.subject_id, func.count(ClassSubject.id).label("n"))
                  .group_by(ClassSubject.subject_id).subquery())
        stmt = (select(Subject, func.coalesce(counts.c.n, 0))
                .outerjoin(counts, counts.c.subject_id == Subject.id).order_by(Subject.name))
        if not include_inactive:
            stmt = stmt.where(Subject.is_active.is_(True))
        with self._db.session_scope() as session:
            return [SubjectRow(s.id, s.code, s.name, s.is_active, int(n)) for s, n in session.execute(stmt)]

    def create_subject(self, actor: CurrentUser, code: str, name: str) -> SubjectRow:
        require_permission(actor, PERM_SCHOOL_SETUP)
        clean_code, clean_name = self._validate(code, name)
        with self._db.session_scope() as session:
            self._ensure_unique(session, clean_code, clean_name)
            subject = Subject(code=clean_code, name=clean_name, is_active=True)
            session.add(subject)
            session.flush()
            log_action(session, actor, AUDIT_SUBJECT_CREATE, f"Matière {clean_name} ({clean_code}).",
                       "subject", subject.id)
            return SubjectRow(subject.id, subject.code, subject.name, True, 0)

    def update_subject(self, actor: CurrentUser, subject_id: int, code: str, name: str, is_active: bool) -> None:
        require_permission(actor, PERM_SCHOOL_SETUP)
        clean_code, clean_name = self._validate(code, name)
        with self._db.session_scope() as session:
            subject = self._get_subject(session, subject_id)
            self._ensure_unique(session, clean_code, clean_name, exclude_id=subject_id)
            subject.code, subject.name, subject.is_active = clean_code, clean_name, is_active
            log_action(session, actor, AUDIT_SUBJECT_UPDATE, f"Matière {clean_name} ({clean_code}).",
                       "subject", subject.id)

    def delete_subject(self, actor: CurrentUser, subject_id: int) -> None:
        require_permission(actor, PERM_SCHOOL_SETUP)
        with self._db.session_scope() as session:
            subject = self._get_subject(session, subject_id)
            used = session.scalar(select(func.count(ClassSubject.id)).where(ClassSubject.subject_id == subject_id))
            slots = session.scalar(select(func.count(TimetableSlot.id)).where(TimetableSlot.subject_id == subject_id))
            if used or slots:
                raise BusinessRuleError(
                    f"La matière « {subject.name} » est utilisée ({used} attribution(s), {slots} créneau(x)). "
                    "Désactivez-la plutôt."
                )
            name = subject.name
            session.delete(subject)
            log_action(session, actor, AUDIT_SUBJECT_DELETE, f"Matière {name}.", "subject", subject_id)

    # ------------------------------------------------------------ attributions
    def list_assignments(self, year_id: int, class_id: int | None = None,
                         teacher_id: int | None = None) -> list[AssignmentRow]:
        stmt = (
            select(ClassSubject)
            .join(SchoolClass, SchoolClass.id == ClassSubject.class_id)
            .join(Subject, Subject.id == ClassSubject.subject_id)
            .where(ClassSubject.school_year_id == year_id)
            .order_by(SchoolClass.name, Subject.name)
        )
        if class_id:
            stmt = stmt.where(ClassSubject.class_id == class_id)
        if teacher_id:
            stmt = stmt.where(ClassSubject.teacher_id == teacher_id)
        with self._db.session_scope() as session:
            return [assignment_row(a) for a in session.scalars(stmt)]

    def get_assignment(self, assignment_id: int) -> AssignmentRow:
        with self._db.session_scope() as session:
            return assignment_row(self._get_assignment(session, assignment_id))

    def set_assignment(
        self, actor: CurrentUser, year_id: int, class_id: int, subject_id: int,
        teacher_id: int | None, coefficient: object, hours_per_week: int | None = None,
    ) -> AssignmentRow:
        """Crée ou met à jour l'attribution (une seule par classe, matière et année).

        L'enseignant est celui de la classe ; si elle n'en a pas, ``teacher_id`` le devient.
        """
        require_permission(actor, PERM_SCHOOL_SETUP)
        coef = parse_coefficient(coefficient)
        if hours_per_week is not None and not 0 < int(hours_per_week) <= 40:
            raise ValidationError("Le volume horaire hebdomadaire doit être compris entre 1 et 40 heures.")
        with self._db.session_scope() as session:
            year = session.get(SchoolYear, year_id)
            klass = session.get(SchoolClass, class_id)
            subject = session.get(Subject, subject_id)
            if year is None or klass is None or subject is None:
                raise NotFoundError("Année, classe ou matière introuvable.")
            teacher = session.get(Teacher, teacher_id) if teacher_id else None
            if teacher_id and teacher is None:
                raise NotFoundError("Enseignant introuvable.")
            if teacher is not None and not teacher.is_active:
                raise BusinessRuleError(f"{teacher.full_name} est désactivé.")
            assignment = session.scalar(select(ClassSubject).where(
                ClassSubject.school_year_id == year_id, ClassSubject.class_id == class_id,
                ClassSubject.subject_id == subject_id))
            if assignment is None:
                assignment = ClassSubject(school_year_id=year_id, class_id=class_id, subject_id=subject_id)
                session.add(assignment)
            assignment.teacher_id = resolve_teacher(session, klass, year, teacher_id, assignment.teacher_id)
            teacher = session.get(Teacher, assignment.teacher_id) if assignment.teacher_id else None
            assignment.coefficient = coef
            assignment.hours_per_week = int(hours_per_week) if hours_per_week else None
            session.flush()
            log_action(
                session, actor, AUDIT_ASSIGNMENT_UPDATE,
                f"{klass.name} {year.label} : {subject.name}, coefficient {format_coefficient(coef)}"
                + (f", {teacher.full_name}" if teacher else ", sans enseignant") + ".",
                "class_subject", assignment.id,
            )
            session.refresh(assignment)
            return assignment_row(assignment)

    def assign_all_subjects(self, actor: CurrentUser, year_id: int, class_id: int) -> int:
        """Ajoute à la classe toutes les matières actives qu'elle n'a pas encore (coefficient 1)."""
        require_permission(actor, PERM_SCHOOL_SETUP)
        with self._db.session_scope() as session:
            year, klass = session.get(SchoolYear, year_id), session.get(SchoolClass, class_id)
            if year is None or klass is None:
                raise NotFoundError("Année ou classe introuvable.")
            present = set(session.scalars(select(ClassSubject.subject_id).where(
                ClassSubject.school_year_id == year_id, ClassSubject.class_id == class_id)))
            missing = [s for s in session.scalars(select(Subject).where(Subject.is_active.is_(True)))
                       if s.id not in present]
            teacher_id = resolve_teacher(session, klass, year, None)
            for subject in missing:
                session.add(ClassSubject(school_year_id=year_id, class_id=class_id, subject_id=subject.id,
                                         teacher_id=teacher_id, coefficient=1))
            if missing:
                log_action(session, actor, AUDIT_ASSIGNMENT_UPDATE,
                           f"{klass.name} {year.label} : {len(missing)} matière(s) ajoutée(s).", "class", class_id)
            return len(missing)

    def remove_assignment(self, actor: CurrentUser, assignment_id: int) -> None:
        require_permission(actor, PERM_SCHOOL_SETUP)
        with self._db.session_scope() as session:
            assignment = self._get_assignment(session, assignment_id)
            grades = session.scalar(select(func.count(Grade.id)).where(Grade.class_subject_id == assignment_id))
            if grades:
                raise BusinessRuleError(
                    f"Des notes ({grades}) existent déjà pour {assignment.subject.name} en {assignment.school_class.name} : "
                    "l'attribution ne peut pas être retirée."
                )
            description = f"{assignment.school_class.name} {assignment.school_year.label} : {assignment.subject.name}."
            session.delete(assignment)
            log_action(session, actor, AUDIT_ASSIGNMENT_DELETE, description, "class_subject", assignment_id)

    def copy_assignments(self, actor: CurrentUser, from_year_id: int, to_year_id: int) -> int:
        """Recopie les matières, coefficients et enseignants d'une année sur une autre (sans écraser)."""
        require_permission(actor, PERM_SCHOOL_SETUP)
        if from_year_id == to_year_id:
            raise ValidationError("Choisissez deux années différentes.")
        with self._db.session_scope() as session:
            existing = set(session.execute(select(ClassSubject.class_id, ClassSubject.subject_id)
                                           .where(ClassSubject.school_year_id == to_year_id)).all())
            created = 0
            target = session.get(SchoolYear, to_year_id)
            current = target is not None and is_open_year(session, target)
            for a in session.scalars(select(ClassSubject).where(ClassSubject.school_year_id == from_year_id)):
                if (a.class_id, a.subject_id) in existing:
                    continue
                teacher_id = a.teacher_id if a.teacher is not None and a.teacher.is_active else None
                if current and a.school_class.head_teacher_id:
                    teacher_id = a.school_class.head_teacher_id
                session.add(ClassSubject(school_year_id=to_year_id, class_id=a.class_id, subject_id=a.subject_id,
                                         teacher_id=teacher_id, coefficient=a.coefficient,
                                         hours_per_week=a.hours_per_week))
                created += 1
            log_action(session, actor, AUDIT_ASSIGNMENT_UPDATE,
                       f"{created} attribution(s) recopiée(s) vers {target.label if target else to_year_id}.")
            return created

    # ------------------------------------------------------------ outils
    @staticmethod
    def _validate(code: str, name: str) -> tuple[str, str]:
        clean_code = re.sub(r"\s+", "", require_text(code, "Code", 20)).upper()
        return clean_code, require_text(name, "Nom de la matière", 100)

    @staticmethod
    def _ensure_unique(session: Session, code: str, name: str, exclude_id: int | None = None) -> None:
        for column, value, label in ((Subject.code, code, "code"), (Subject.name, name, "nom")):
            stmt = select(Subject.id).where(func.lower(column) == value.lower())
            if exclude_id:
                stmt = stmt.where(Subject.id != exclude_id)
            if session.scalar(stmt):
                raise ValidationError(f"Une matière porte déjà ce {label} (« {value} »).")

    @staticmethod
    def _get_subject(session: Session, subject_id: int) -> Subject:
        subject = session.get(Subject, subject_id)
        if subject is None:
            raise NotFoundError("Matière introuvable.")
        return subject

    @staticmethod
    def _get_assignment(session: Session, assignment_id: int) -> ClassSubject:
        assignment = session.get(ClassSubject, assignment_id)
        if assignment is None:
            raise NotFoundError("Attribution introuvable.")
        return assignment
