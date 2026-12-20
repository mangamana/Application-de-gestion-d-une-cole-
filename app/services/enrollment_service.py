"""Inscriptions annuelles : un élève, une classe, une année scolaire."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config.constants import (
    AUDIT_ENROLLMENT_CREATE,
    AUDIT_ENROLLMENT_UPDATE,
    ENROLLMENT_ACTIVE,
    ENROLLMENT_STATUS_LABELS,
    ENROLLMENT_STATUSES,
)
from app.database.database import Database
from app.exceptions import BusinessRuleError, NotFoundError, ValidationError
from app.models import Enrollment, SchoolClass, SchoolYear, Student
from app.services.audit_service import log_action
from app.services.finance import Balance, compute_balance
from app.services.permissions import PERM_ENROLLMENTS_EDIT, CurrentUser, require_permission


@dataclass(frozen=True)
class EnrollmentRow:
    id: int
    student_id: int
    matricule: str
    student_name: str
    class_id: int
    class_name: str
    year_id: int
    year_label: str
    enrollment_date: date
    status: str
    status_label: str


def _row(e: Enrollment) -> EnrollmentRow:
    return EnrollmentRow(
        id=e.id,
        student_id=e.student_id,
        matricule=e.student.matricule,
        student_name=e.student.full_name,
        class_id=e.class_id,
        class_name=e.school_class.name,
        year_id=e.school_year_id,
        year_label=e.school_year.label,
        enrollment_date=e.enrollment_date,
        status=e.status,
        status_label=ENROLLMENT_STATUS_LABELS.get(e.status, e.status),
    )


def _check_capacity(session: Session, klass: SchoolClass, year_id: int, exclude_id: int | None = None) -> None:
    if not klass.capacity:
        return
    stmt = select(func.count(Enrollment.id)).where(
        Enrollment.class_id == klass.id,
        Enrollment.school_year_id == year_id,
        Enrollment.status == ENROLLMENT_ACTIVE,
    )
    if exclude_id:
        stmt = stmt.where(Enrollment.id != exclude_id)
    if int(session.scalar(stmt) or 0) >= klass.capacity:
        raise BusinessRuleError(
            f"La classe {klass.name} est complète ({klass.capacity} élèves maximum)."
        )


class EnrollmentService:
    def __init__(self, database: Database) -> None:
        self._db = database

    def enroll(
        self, actor: CurrentUser, student_id: int, class_id: int, year_id: int,
        enrollment_date: date | None = None,
    ) -> Enrollment:
        require_permission(actor, PERM_ENROLLMENTS_EDIT)
        with self._db.session_scope() as session:
            enrollment = enroll_student(session, actor, student_id, class_id, year_id, enrollment_date)
            return enrollment

    def update_enrollment(
        self, actor: CurrentUser, enrollment_id: int, class_id: int, status: str
    ) -> Enrollment:
        require_permission(actor, PERM_ENROLLMENTS_EDIT)
        if status not in ENROLLMENT_STATUSES:
            raise ValidationError("Statut d'inscription invalide.")
        with self._db.session_scope() as session:
            enrollment = session.get(Enrollment, enrollment_id)
            if enrollment is None:
                raise NotFoundError("Inscription introuvable.")
            klass = session.get(SchoolClass, class_id)
            if klass is None:
                raise NotFoundError("Classe introuvable.")
            changes = []
            if enrollment.class_id != class_id:
                if not klass.is_active:
                    raise BusinessRuleError(f"La classe {klass.name} est désactivée.")
                if status == ENROLLMENT_ACTIVE:
                    _check_capacity(session, klass, enrollment.school_year_id, exclude_id=enrollment.id)
                changes.append(f"classe {enrollment.school_class.name} → {klass.name}")
            if enrollment.status != status:
                changes.append(
                    f"statut {ENROLLMENT_STATUS_LABELS[enrollment.status]} → {ENROLLMENT_STATUS_LABELS[status]}"
                )
            enrollment.class_id = class_id
            enrollment.status = status
            session.flush()
            session.refresh(enrollment)
            log_action(
                session, actor, AUDIT_ENROLLMENT_UPDATE,
                f"{enrollment.student.full_name} ({enrollment.school_year.label}) : "
                f"{', '.join(changes) or 'aucun changement'}.",
                "enrollment", enrollment.id,
            )
            return enrollment

    def get(self, enrollment_id: int) -> EnrollmentRow:
        with self._db.session_scope() as session:
            enrollment = session.get(Enrollment, enrollment_id)
            if enrollment is None:
                raise NotFoundError("Inscription introuvable.")
            return _row(enrollment)

    def get_for_student(self, student_id: int, year_id: int) -> EnrollmentRow | None:
        with self._db.session_scope() as session:
            enrollment = session.scalar(
                select(Enrollment).where(
                    Enrollment.student_id == student_id, Enrollment.school_year_id == year_id
                )
            )
            return _row(enrollment) if enrollment else None

    def list_for_student(self, student_id: int) -> list[EnrollmentRow]:
        with self._db.session_scope() as session:
            enrollments = session.scalars(
                select(Enrollment)
                .join(SchoolYear)
                .where(Enrollment.student_id == student_id)
                .order_by(SchoolYear.start_date.desc())
            ).all()
            return [_row(e) for e in enrollments]

    def history_for_student(self, student_id: int) -> list[tuple[EnrollmentRow, Balance]]:
        """Parcours scolaire complet (de la plus récente à la plus ancienne année) avec les soldes."""
        with self._db.session_scope() as session:
            enrollments = session.scalars(
                select(Enrollment)
                .join(SchoolYear)
                .where(Enrollment.student_id == student_id)
                .order_by(SchoolYear.start_date.desc())
            ).all()
            return [(_row(e), compute_balance(session, e)) for e in enrollments]

    def reenrollment_candidates(self, from_year_id: int, from_class_id: int, to_year_id: int) -> list[EnrollmentRow]:
        """Élèves actifs d'une classe/année, pas encore inscrits pour l'année cible."""
        with self._db.session_scope() as session:
            already = select(Enrollment.student_id).where(Enrollment.school_year_id == to_year_id)
            enrollments = session.scalars(
                select(Enrollment)
                .join(Student)
                .where(
                    Enrollment.school_year_id == from_year_id,
                    Enrollment.class_id == from_class_id,
                    Enrollment.status == ENROLLMENT_ACTIVE,
                    Student.is_active.is_(True),
                    Enrollment.student_id.not_in(already),
                )
                .order_by(Student.last_name, Student.first_name)
            ).all()
            return [_row(e) for e in enrollments]

    def bulk_enroll(
        self, actor: CurrentUser, student_ids: list[int], class_id: int, year_id: int
    ) -> tuple[int, list[str]]:
        """Réinscription groupée ; retourne (nombre inscrit, messages de refus)."""
        require_permission(actor, PERM_ENROLLMENTS_EDIT)
        enrolled, errors = 0, []
        with self._db.session_scope() as session:
            for student_id in student_ids:
                try:
                    enroll_student(session, actor, student_id, class_id, year_id)
                    enrolled += 1
                except (BusinessRuleError, NotFoundError, ValidationError) as exc:
                    errors.append(str(exc))
        return enrolled, errors

    def balance(self, enrollment_id: int) -> Balance:
        with self._db.session_scope() as session:
            enrollment = session.get(Enrollment, enrollment_id)
            if enrollment is None:
                raise NotFoundError("Inscription introuvable.")
            return compute_balance(session, enrollment)


def enroll_student(
    session: Session, actor: CurrentUser | None, student_id: int, class_id: int, year_id: int,
    enrollment_date: date | None = None,
) -> Enrollment:
    """Inscription dans la transaction courante (utilisée aussi par l'import)."""
    student = session.get(Student, student_id)
    klass = session.get(SchoolClass, class_id)
    year = session.get(SchoolYear, year_id)
    if student is None:
        raise NotFoundError("Élève introuvable.")
    if klass is None:
        raise ValidationError("La classe est obligatoire.")
    if year is None:
        raise ValidationError("L'année scolaire est obligatoire.")
    if not student.is_active:
        raise BusinessRuleError(f"L'élève {student.full_name} est désactivé.")
    if not klass.is_active:
        raise BusinessRuleError(f"La classe {klass.name} est désactivée.")

    existing = session.scalar(
        select(Enrollment).where(
            Enrollment.student_id == student_id, Enrollment.school_year_id == year_id
        )
    )
    if existing is not None:
        raise BusinessRuleError(
            f"{student.full_name} est déjà inscrit(e) en {existing.school_class.name} "
            f"pour l'année {year.label}."
        )
    _check_capacity(session, klass, year_id)

    enrollment = Enrollment(
        student_id=student_id,
        class_id=class_id,
        school_year_id=year_id,
        enrollment_date=enrollment_date or date.today(),
        status=ENROLLMENT_ACTIVE,
    )
    session.add(enrollment)
    session.flush()
    log_action(
        session, actor, AUDIT_ENROLLMENT_CREATE,
        f"{student.full_name} → {klass.name} ({year.label}).", "enrollment", enrollment.id,
    )
    return enrollment
