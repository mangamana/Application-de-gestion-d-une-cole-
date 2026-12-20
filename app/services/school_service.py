"""Classes et années scolaires."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config.constants import (
    AUDIT_CLASS_CREATE,
    AUDIT_CLASS_DELETE,
    AUDIT_CLASS_UPDATE,
    AUDIT_SUBJECT_CREATE,
    AUDIT_SUBJECT_UPDATE,
    AUDIT_YEAR_ACTIVATE,
    AUDIT_YEAR_CREATE,
    AUDIT_YEAR_UPDATE,
    CLASS_LEVELS,
    DEFAULT_SUBJECTS,
    ENROLLMENT_ACTIVE,
    LEGACY_DEFAULT_CLASSES,
    LEGACY_SUBJECT_CODES,
    PRIMARY_LEVELS,
)
from app.database.database import Database
from app.exceptions import BusinessRuleError, NotFoundError, ValidationError
from app.models import (
    ClassSubject,
    Enrollment,
    SchoolClass,
    SchoolYear,
    Subject,
    Teacher,
    TimetableSlot,
    TuitionFee,
)
from app.models.term import default_terms
from app.services.audit_service import log_action
from app.services.class_teacher import set_class_teacher
from app.services.permissions import PERM_SCHOOL_SETUP, CurrentUser, require_permission
from app.utils.validators import optional_text, parse_date, require_text, validate_school_year_label


def clean_level_name(level: object) -> str:
    """Niveau saisi, avec l'écriture usuelle s'il est connu (« cp1 » → « CP1 »)."""
    text = require_text(level, "Niveau", 30)
    return next((known for known in CLASS_LEVELS if known.lower() == text.lower()), text)


@dataclass(frozen=True)
class PrimaryPlan:
    """Ce que « Passer au primaire » changera (ou a changé) dans la base."""

    create: tuple[str, ...]  # classes CP1 à CM2 à créer
    retire: tuple[str, ...]  # anciennes classes de lycée à retirer des listes
    occupied: tuple[str, ...]  # anciennes classes gardées : élèves inscrits dans l'année active

    @property
    def needed(self) -> bool:
        return bool(self.create or self.retire or self.occupied)


def level_sort_key(level: str) -> tuple[int, str]:
    rank = CLASS_LEVELS.index(level) if level in CLASS_LEVELS else len(CLASS_LEVELS)
    return rank, level.lower()


def class_sort_key(school_class: SchoolClass) -> tuple[tuple[int, str], str]:
    return level_sort_key(school_class.level), school_class.name.lower()


def _validate_capacity(capacity: int | None) -> int | None:
    if capacity in (None, 0):
        return None
    if capacity < 0:
        raise ValidationError("La capacité doit être un nombre positif.")
    return int(capacity)


class SchoolService:
    def __init__(self, database: Database) -> None:
        self._db = database

    # ------------------------------------------------------------ classes
    def list_classes(self, include_inactive: bool = True) -> list[SchoolClass]:
        stmt = select(SchoolClass)
        if not include_inactive:
            stmt = stmt.where(SchoolClass.is_active.is_(True))
        with self._db.session_scope() as session:
            return sorted(session.scalars(stmt).all(), key=class_sort_key)

    def list_levels(self) -> list[str]:
        """Niveaux à proposer : le primaire, puis les niveaux ajoutés par l'école."""
        with self._db.session_scope() as session:
            used = set(session.scalars(select(SchoolClass.level).where(SchoolClass.is_active.is_(True)).distinct()))
        return [*PRIMARY_LEVELS, *sorted(used - set(PRIMARY_LEVELS), key=level_sort_key)]

    def primary_plan(self) -> PrimaryPlan:
        with self._db.session_scope() as session:
            return self._primary_plan(session)

    def apply_primary(self, actor: CurrentUser) -> PrimaryPlan:
        """Passe une base créée pour un lycée au primaire, sans rien supprimer.

        Crée les classes CP1 à CM2 et les matières manquantes ; désactive les classes et matières
        que les versions 1.0.x avaient créées d'office, sauf celles qui servent dans l'année active.
        """
        require_permission(actor, PERM_SCHOOL_SETUP)
        with self._db.session_scope() as session:
            plan = self._primary_plan(session)
            for name in plan.create:
                klass = SchoolClass(name=name, level=name, is_active=True)
                session.add(klass)
                session.flush()
                log_action(session, actor, AUDIT_CLASS_CREATE, f"Classe {name} (passage au primaire).", "class",
                           klass.id)
            for klass in session.scalars(select(SchoolClass).where(SchoolClass.name.in_(plan.retire))):
                klass.is_active = False
                log_action(session, actor, AUDIT_CLASS_UPDATE,
                           f"Classe {klass.name} désactivée (passage au primaire).", "class", klass.id)
            self._apply_primary_subjects(session, actor)
            return plan

    @staticmethod
    def _primary_plan(session: Session) -> PrimaryPlan:
        classes = sorted(session.scalars(select(SchoolClass)), key=class_sort_key)
        present = {c.level.lower() for c in classes} | {c.name.lower() for c in classes}
        occupied_ids = set(session.scalars(
            select(Enrollment.class_id).join(SchoolYear, SchoolYear.id == Enrollment.school_year_id)
            .where(SchoolYear.is_active.is_(True), Enrollment.status == ENROLLMENT_ACTIVE).distinct()))
        legacy = [c for c in classes if c.is_active and c.name in LEGACY_DEFAULT_CLASSES]
        return PrimaryPlan(
            create=tuple(level for level in PRIMARY_LEVELS if level.lower() not in present),
            retire=tuple(c.name for c in legacy if c.id not in occupied_ids),
            occupied=tuple(c.name for c in legacy if c.id in occupied_ids),
        )

    @staticmethod
    def _apply_primary_subjects(session: Session, actor: CurrentUser) -> None:
        subjects = list(session.scalars(select(Subject)))
        known = {s.code.lower() for s in subjects} | {s.name.lower() for s in subjects}
        for code, name in DEFAULT_SUBJECTS:
            if code.lower() not in known and name.lower() not in known:
                subject = Subject(code=code, name=name, is_active=True)
                session.add(subject)
                session.flush()
                log_action(session, actor, AUDIT_SUBJECT_CREATE, f"Matière {name} ({code}).", "subject", subject.id)
        used = set(session.scalars(select(ClassSubject.subject_id).distinct()))
        for subject in subjects:
            if subject.code in LEGACY_SUBJECT_CODES and subject.is_active and subject.id not in used:
                subject.is_active = False
                log_action(session, actor, AUDIT_SUBJECT_UPDATE,
                           f"Matière {subject.name} désactivée (passage au primaire).", "subject", subject.id)

    def head_teachers(self) -> dict[int, str]:
        """Classe → nom de l'enseignant titulaire."""
        with self._db.session_scope() as session:
            rows = session.execute(select(SchoolClass.id, Teacher.last_name, Teacher.first_name)
                                   .join(Teacher, Teacher.id == SchoolClass.head_teacher_id))
            return {cid: f"{last.upper()} {first}" for cid, last, first in rows}

    def get_class(self, class_id: int) -> SchoolClass:
        with self._db.session_scope() as session:
            klass = session.get(SchoolClass, class_id)
            if klass is None:
                raise NotFoundError("Classe introuvable.")
            return klass

    def create_class(
        self, actor: CurrentUser, name: str, level: str, series: str | None = None,
        capacity: int | None = None, head_teacher_id: int | None = None,
    ) -> SchoolClass:
        require_permission(actor, PERM_SCHOOL_SETUP)
        clean_name = require_text(name, "Nom de la classe", 50)
        clean_level = clean_level_name(level)
        with self._db.session_scope() as session:
            self._ensure_unique_class_name(session, clean_name)
            klass = SchoolClass(
                name=clean_name,
                level=clean_level,
                series=optional_text(series, "Section", 20),
                capacity=_validate_capacity(capacity),
                is_active=True,
            )
            session.add(klass)
            session.flush()
            set_class_teacher(session, klass, self._check_teacher(session, head_teacher_id))
            log_action(session, actor, AUDIT_CLASS_CREATE, f"Classe {clean_name}.", "class", klass.id)
            return klass

    def update_class(
        self, actor: CurrentUser, class_id: int, name: str, level: str, series: str | None,
        capacity: int | None, is_active: bool, head_teacher_id: object = ...,
    ) -> SchoolClass:
        """``head_teacher_id`` : laisser par défaut pour ne pas changer l'enseignant titulaire."""
        require_permission(actor, PERM_SCHOOL_SETUP)
        clean_name = require_text(name, "Nom de la classe", 50)
        clean_level = clean_level_name(level)
        with self._db.session_scope() as session:
            klass = session.get(SchoolClass, class_id)
            if klass is None:
                raise NotFoundError("Classe introuvable.")
            self._ensure_unique_class_name(session, clean_name, exclude_id=class_id)
            klass.name = clean_name
            klass.level = clean_level
            klass.series = optional_text(series, "Section", 20)
            klass.capacity = _validate_capacity(capacity)
            klass.is_active = is_active
            if head_teacher_id is not ...:
                self._change_teacher(session, klass, head_teacher_id)
            log_action(session, actor, AUDIT_CLASS_UPDATE, f"Classe {clean_name}.", "class", klass.id)
            return klass

    def move_teacher(self, actor: CurrentUser, teacher_id: int, from_class_id: int | None,
                     to_class_id: int | None) -> None:
        """Change la classe d'un enseignant (il remplace l'enseignant éventuel de la nouvelle classe)."""
        require_permission(actor, PERM_SCHOOL_SETUP)
        with self._db.session_scope() as session:
            for class_id, new_teacher in ((from_class_id, None), (to_class_id, teacher_id)):
                if not class_id:
                    continue
                klass = session.get(SchoolClass, class_id)
                if klass is None:
                    raise NotFoundError("Classe introuvable.")
                self._change_teacher(session, klass, new_teacher)
                session.flush()
                name = session.get(Teacher, new_teacher).full_name if new_teacher else "aucun"
                log_action(session, actor, AUDIT_CLASS_UPDATE, f"Classe {klass.name} : enseignant {name}.", "class",
                           klass.id)

    def class_deletion_blockers(self, class_id: int) -> list[str]:
        with self._db.session_scope() as session:
            if session.get(SchoolClass, class_id) is None:
                raise NotFoundError("Classe introuvable.")
            return self._class_blockers(session, class_id)

    def delete_class(self, actor: CurrentUser, class_id: int) -> None:
        """Suppression d'une classe jamais utilisée (sinon : la désactiver)."""
        require_permission(actor, PERM_SCHOOL_SETUP)
        with self._db.session_scope() as session:
            klass = session.get(SchoolClass, class_id)
            if klass is None:
                raise NotFoundError("Classe introuvable.")
            reasons = self._class_blockers(session, class_id)
            if reasons:
                raise BusinessRuleError(
                    f"Impossible de supprimer la classe {klass.name} : elle a " + ", ".join(reasons) + ".\n"
                    "Désactivez-la plutôt : son historique sera conservé."
                )
            name = klass.name
            session.delete(klass)
            log_action(session, actor, AUDIT_CLASS_DELETE, f"Classe {name}.", "class", class_id)

    @staticmethod
    def _class_blockers(session: Session, class_id: int) -> list[str]:
        checks = (
            (Enrollment.class_id, "inscription(s)"), (TuitionFee.class_id, "frais de scolarité défini(s)"),
            (ClassSubject.class_id, "matière(s) attribuée(s)"), (TimetableSlot.class_id, "créneau(x) d'emploi du temps"),
        )
        reasons = []
        for column, label in checks:
            count = session.scalar(select(func.count()).where(column == class_id))
            if count:
                reasons.append(f"{count} {label}")
        return reasons

    @classmethod
    def _change_teacher(cls, session: Session, klass: SchoolClass, teacher_id: object) -> None:
        if (teacher_id or None) != klass.head_teacher_id:
            set_class_teacher(session, klass, cls._check_teacher(session, teacher_id))

    @staticmethod
    def _check_teacher(session: Session, teacher_id: object) -> int | None:
        if not teacher_id:
            return None
        teacher = session.get(Teacher, int(teacher_id))
        if teacher is None:
            raise NotFoundError("Enseignant introuvable.")
        if not teacher.is_active:
            raise BusinessRuleError(f"{teacher.full_name} est désactivé.")
        return teacher.id

    @staticmethod
    def _ensure_unique_class_name(session: Session, name: str, exclude_id: int | None = None) -> None:
        stmt = select(SchoolClass.id).where(func.lower(SchoolClass.name) == name.lower())
        if exclude_id:
            stmt = stmt.where(SchoolClass.id != exclude_id)
        if session.scalar(stmt):
            raise ValidationError(f"La classe « {name} » existe déjà.")

    # ------------------------------------------------------------ années
    def list_years(self) -> list[SchoolYear]:
        with self._db.session_scope() as session:
            return list(session.scalars(select(SchoolYear).order_by(SchoolYear.start_date)))

    def get_year(self, year_id: int) -> SchoolYear:
        with self._db.session_scope() as session:
            year = session.get(SchoolYear, year_id)
            if year is None:
                raise NotFoundError("Année scolaire introuvable.")
            return year

    def get_active_year(self) -> SchoolYear | None:
        with self._db.session_scope() as session:
            return session.scalar(select(SchoolYear).where(SchoolYear.is_active.is_(True)))

    def create_year(
        self, actor: CurrentUser, label: str, start_date: date, end_date: date,
        make_active: bool = False,
    ) -> SchoolYear:
        require_permission(actor, PERM_SCHOOL_SETUP)
        clean_label, start, end = self._validate_year(label, start_date, end_date)
        with self._db.session_scope() as session:
            self._ensure_unique_label(session, clean_label)
            if make_active:
                session.execute(update(SchoolYear).values(is_active=False))
            year = SchoolYear(label=clean_label, start_date=start, end_date=end, is_active=make_active)
            session.add(year)
            session.flush()
            session.add_all(default_terms(year))
            log_action(session, actor, AUDIT_YEAR_CREATE, f"Année {clean_label}.", "school_year", year.id)
            return year

    def update_year(
        self, actor: CurrentUser, year_id: int, label: str, start_date: date, end_date: date
    ) -> SchoolYear:
        require_permission(actor, PERM_SCHOOL_SETUP)
        clean_label, start, end = self._validate_year(label, start_date, end_date)
        with self._db.session_scope() as session:
            year = session.get(SchoolYear, year_id)
            if year is None:
                raise NotFoundError("Année scolaire introuvable.")
            self._ensure_unique_label(session, clean_label, exclude_id=year_id)
            year.label, year.start_date, year.end_date = clean_label, start, end
            log_action(session, actor, AUDIT_YEAR_UPDATE, f"Année {clean_label}.", "school_year", year.id)
            return year

    def set_active_year(self, actor: CurrentUser, year_id: int) -> SchoolYear:
        require_permission(actor, PERM_SCHOOL_SETUP)
        with self._db.session_scope() as session:
            year = session.get(SchoolYear, year_id)
            if year is None:
                raise NotFoundError("Année scolaire introuvable.")
            # Désactivation d'abord, sinon l'index unique partiel serait violé.
            session.execute(update(SchoolYear).where(SchoolYear.id != year_id).values(is_active=False))
            session.flush()
            year.is_active = True
            log_action(
                session, actor, AUDIT_YEAR_ACTIVATE, f"Année active : {year.label}.", "school_year", year.id
            )
            return year

    @staticmethod
    def _validate_year(label: str, start_date: object, end_date: object) -> tuple[str, date, date]:
        clean_label = validate_school_year_label(label)
        start = parse_date(start_date, "Date de début", required=True)
        end = parse_date(end_date, "Date de fin", required=True)
        assert start is not None and end is not None
        if end <= start:
            raise ValidationError("La date de fin doit être postérieure à la date de début.")
        return clean_label, start, end

    @staticmethod
    def _ensure_unique_label(session: Session, label: str, exclude_id: int | None = None) -> None:
        stmt = select(SchoolYear.id).where(SchoolYear.label == label)
        if exclude_id:
            stmt = stmt.where(SchoolYear.id != exclude_id)
        if session.scalar(stmt):
            raise ValidationError(f"L'année scolaire « {label} » existe déjà.")
