"""Enseignants : fiche, matières enseignées, classes (via les attributions), historique."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.config.constants import (
    AUDIT_TEACHER_CREATE,
    AUDIT_TEACHER_DELETE,
    AUDIT_TEACHER_UPDATE,
    GENDER_LABELS,
    TEACHER_MATRICULE_PREFIX,
)
from app.database.database import Database
from app.exceptions import BusinessRuleError, NotFoundError, ValidationError
from app.models import ClassSubject, SchoolClass, SchoolYear, Subject, Teacher, TimetableSlot
from app.services.audit_service import log_action
from app.services.permissions import PERM_TEACHERS_MANAGE, CurrentUser, require_permission
from app.utils.validators import optional_text, require_text, validate_gender, validate_phone

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_email(value: object, label: str = "E-mail") -> str | None:
    text = optional_text(value, label, 150)
    if text is not None and not _EMAIL_RE.match(text):
        raise ValidationError(f"L'adresse « {text} » ({label}) est invalide.", field=label)
    return text


@dataclass(frozen=True)
class TeacherData:
    matricule: str
    last_name: str
    first_name: str
    gender: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    subject_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class TeacherRow:
    id: int
    matricule: str
    last_name: str
    first_name: str
    gender: str | None
    gender_label: str
    phone: str | None
    email: str | None
    address: str | None
    is_active: bool
    subject_ids: tuple[int, ...]
    subjects: str
    classes: str

    @property
    def full_name(self) -> str:
        return f"{self.last_name.upper()} {self.first_name}"


@dataclass(frozen=True)
class AssignmentRow:
    id: int
    year_id: int
    year_label: str
    class_id: int
    class_name: str
    subject_id: int
    subject_name: str
    teacher_id: int | None
    teacher_name: str | None
    coefficient: float
    hours_per_week: int | None


def assignment_row(a: ClassSubject) -> AssignmentRow:
    return AssignmentRow(
        id=a.id, year_id=a.school_year_id, year_label=a.school_year.label, class_id=a.class_id,
        class_name=a.school_class.name, subject_id=a.subject_id, subject_name=a.subject.name,
        teacher_id=a.teacher_id, teacher_name=a.teacher.full_name if a.teacher else None,
        coefficient=a.coefficient, hours_per_week=a.hours_per_week,
    )


def validate_teacher_data(data: TeacherData) -> TeacherData:
    return replace(
        data,
        matricule=require_text(data.matricule, "Matricule", 30).upper(),
        last_name=require_text(data.last_name, "Nom", 100),
        first_name=require_text(data.first_name, "Prénom", 100),
        gender=validate_gender(data.gender),
        phone=validate_phone(data.phone, "Téléphone"),
        email=validate_email(data.email),
        address=optional_text(data.address, "Adresse", 255),
        subject_ids=tuple(sorted(set(data.subject_ids))),
    )


class TeacherService:
    def __init__(self, database: Database) -> None:
        self._db = database

    # ------------------------------------------------------------ lecture
    def list_teachers(self, query: str = "", include_inactive: bool = False) -> list[TeacherRow]:
        stmt = select(Teacher).options(selectinload(Teacher.subjects)).order_by(Teacher.last_name, Teacher.first_name)
        if not include_inactive:
            stmt = stmt.where(Teacher.is_active.is_(True))
        for term in query.split():
            like = f"%{term}%"
            stmt = stmt.where(or_(
                Teacher.last_name.ilike(like), Teacher.first_name.ilike(like), Teacher.matricule.ilike(like),
                Teacher.phone.ilike(like), Teacher.email.ilike(like),
                Teacher.subjects.any(Subject.name.ilike(like)),
            ))
        with self._db.session_scope() as session:
            teachers = session.scalars(stmt).all()
            classes = self._classes_by_teacher(session)
            return [self._row(t, classes.get(t.id, [])) for t in teachers]

    def get(self, teacher_id: int) -> TeacherRow:
        with self._db.session_scope() as session:
            teacher = self._get(session, teacher_id)
            return self._row(teacher, self._classes_by_teacher(session).get(teacher_id, []))

    def assignments(self, teacher_id: int, year_id: int | None = None) -> list[AssignmentRow]:
        """Historique des attributions (toutes les années si ``year_id`` est vide)."""
        stmt = (
            select(ClassSubject).join(SchoolYear, SchoolYear.id == ClassSubject.school_year_id)
            .where(ClassSubject.teacher_id == teacher_id)
            .order_by(SchoolYear.start_date.desc(), ClassSubject.class_id)
        )
        if year_id:
            stmt = stmt.where(ClassSubject.school_year_id == year_id)
        with self._db.session_scope() as session:
            return [assignment_row(a) for a in session.scalars(stmt)]

    def suggest_matricule(self) -> str:
        prefix = f"{TEACHER_MATRICULE_PREFIX}-"
        with self._db.session_scope() as session:
            existing = session.scalars(select(Teacher.matricule).where(Teacher.matricule.like(f"{prefix}%"))).all()
        numbers = [int(m[len(prefix):]) for m in existing if m[len(prefix):].isdigit()]
        return f"{prefix}{(max(numbers) + 1 if numbers else 1):04d}"

    def count(self, active_only: bool = True) -> int:
        stmt = select(func.count(Teacher.id))
        if active_only:
            stmt = stmt.where(Teacher.is_active.is_(True))
        with self._db.session_scope() as session:
            return int(session.scalar(stmt) or 0)

    # ------------------------------------------------------------ écriture
    def create(self, actor: CurrentUser, data: TeacherData) -> TeacherRow:
        require_permission(actor, PERM_TEACHERS_MANAGE)
        clean = validate_teacher_data(data)
        with self._db.session_scope() as session:
            self._ensure_unique_matricule(session, clean.matricule)
            teacher = Teacher(is_active=True)
            self._apply(session, teacher, clean)
            session.add(teacher)
            session.flush()
            log_action(session, actor, AUDIT_TEACHER_CREATE, f"{teacher.full_name} ({teacher.matricule}).",
                       "teacher", teacher.id)
            return self._row(teacher, [])

    def update(self, actor: CurrentUser, teacher_id: int, data: TeacherData) -> TeacherRow:
        require_permission(actor, PERM_TEACHERS_MANAGE)
        clean = validate_teacher_data(data)
        with self._db.session_scope() as session:
            teacher = self._get(session, teacher_id)
            self._ensure_unique_matricule(session, clean.matricule, exclude_id=teacher_id)
            self._apply(session, teacher, clean)
            log_action(session, actor, AUDIT_TEACHER_UPDATE, f"{teacher.full_name} ({teacher.matricule}).",
                       "teacher", teacher.id)
            return self._row(teacher, self._classes_by_teacher(session).get(teacher_id, []))

    def set_active(self, actor: CurrentUser, teacher_id: int, active: bool) -> None:
        require_permission(actor, PERM_TEACHERS_MANAGE)
        with self._db.session_scope() as session:
            teacher = self._get(session, teacher_id)
            teacher.is_active = active
            log_action(session, actor, AUDIT_TEACHER_UPDATE,
                       f"{'Réactivation' if active else 'Désactivation'} : {teacher.full_name}.", "teacher", teacher.id)

    def deletion_blockers(self, teacher_id: int) -> list[str]:
        with self._db.session_scope() as session:
            self._get(session, teacher_id)
            return self._blockers(session, teacher_id)

    def delete(self, actor: CurrentUser, teacher_id: int) -> None:
        """Suppression définitive d'un enseignant sans attribution ni cours planifié."""
        require_permission(actor, PERM_TEACHERS_MANAGE)
        with self._db.session_scope() as session:
            teacher = self._get(session, teacher_id)
            reasons = self._blockers(session, teacher_id)
            if reasons:
                raise BusinessRuleError(
                    f"Impossible de supprimer {teacher.full_name} : " + " et ".join(reasons) + ".\n"
                    "Désactivez-le plutôt : son historique sera conservé."
                )
            description = f"{teacher.full_name} ({teacher.matricule})."
            session.delete(teacher)
            log_action(session, actor, AUDIT_TEACHER_DELETE, description, "teacher", teacher_id)

    # ------------------------------------------------------------ outils
    @staticmethod
    def _blockers(session: Session, teacher_id: int) -> list[str]:
        reasons = []
        assignments = session.scalar(select(func.count(ClassSubject.id)).where(ClassSubject.teacher_id == teacher_id))
        if assignments:
            reasons.append(f"il a {assignments} attribution(s) de cours")
        slots = session.scalar(select(func.count(TimetableSlot.id)).where(TimetableSlot.teacher_id == teacher_id))
        if slots:
            reasons.append(f"il figure dans {slots} créneau(x) d'emploi du temps")
        head = session.scalar(select(func.count(SchoolClass.id)).where(SchoolClass.head_teacher_id == teacher_id))
        if head:
            reasons.append(f"il est l'enseignant de {head} classe(s)")
        return reasons

    @staticmethod
    def _apply(session: Session, teacher: Teacher, data: TeacherData) -> None:
        teacher.matricule = data.matricule
        teacher.last_name = data.last_name
        teacher.first_name = data.first_name
        teacher.gender = data.gender
        teacher.phone = data.phone
        teacher.email = data.email
        teacher.address = data.address
        subjects = session.scalars(select(Subject).where(Subject.id.in_(data.subject_ids))).all() \
            if data.subject_ids else []
        if len(subjects) != len(data.subject_ids):
            raise ValidationError("Une des matières sélectionnées est introuvable.")
        teacher.subjects = list(subjects)

    @staticmethod
    def _ensure_unique_matricule(session: Session, matricule: str, exclude_id: int | None = None) -> None:
        stmt = select(Teacher.id).where(func.upper(Teacher.matricule) == matricule.upper())
        if exclude_id:
            stmt = stmt.where(Teacher.id != exclude_id)
        if session.scalar(stmt):
            raise ValidationError(f"Le matricule « {matricule} » est déjà utilisé par un enseignant.")

    @staticmethod
    def _classes_by_teacher(session: Session) -> dict[int, list[str]]:
        """Classes dont il est l'enseignant, ou enseignées pendant l'année active."""
        result: dict[int, list[str]] = {}
        for teacher_id, name in session.execute(
                select(SchoolClass.head_teacher_id, SchoolClass.name)
                .where(SchoolClass.head_teacher_id.is_not(None), SchoolClass.is_active.is_(True))
                .order_by(SchoolClass.name)):
            result.setdefault(teacher_id, []).append(name)
        year_id = session.scalar(select(SchoolYear.id).where(SchoolYear.is_active.is_(True)))
        if not year_id:
            return result
        rows = session.execute(
            select(ClassSubject.teacher_id, SchoolClass.name).distinct()
            .join(SchoolClass, SchoolClass.id == ClassSubject.class_id)
            .where(ClassSubject.school_year_id == year_id, ClassSubject.teacher_id.is_not(None))
            .order_by(SchoolClass.name)
        )
        for teacher_id, name in rows:
            names = result.setdefault(teacher_id, [])
            if name not in names:
                names.append(name)
        return result

    @staticmethod
    def _row(t: Teacher, classes: list[str]) -> TeacherRow:
        return TeacherRow(
            id=t.id, matricule=t.matricule, last_name=t.last_name, first_name=t.first_name, gender=t.gender,
            gender_label=GENDER_LABELS.get(t.gender or "", ""), phone=t.phone, email=t.email, address=t.address,
            is_active=t.is_active, subject_ids=tuple(s.id for s in t.subjects),
            subjects=", ".join(s.name for s in t.subjects), classes=", ".join(classes),
        )

    @staticmethod
    def _get(session: Session, teacher_id: int) -> Teacher:
        teacher = session.get(Teacher, teacher_id)
        if teacher is None:
            raise NotFoundError("Enseignant introuvable.")
        return teacher
