"""Gestion des élèves : création, modification, recherche, doublons, photo, désactivation, suppression."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import date
from io import BytesIO
from pathlib import Path

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.config.constants import (
    AUDIT_STUDENT_CREATE,
    AUDIT_STUDENT_DEACTIVATE,
    AUDIT_STUDENT_DELETE,
    AUDIT_STUDENT_PHOTO,
    AUDIT_STUDENT_REACTIVATE,
    AUDIT_STUDENT_UPDATE,
    GENDER_LABELS,
    PHOTO_EXTENSIONS,
    PHOTO_MAX_SIZE,
    PHOTO_MAX_SOURCE_BYTES,
)
from app.database.database import Database
from app.exceptions import BusinessRuleError, NotFoundError, PossibleDuplicateError, ValidationError
from app.models import Enrollment, LibraryLoan, SchoolClass, SchoolYear, Student
from app.services.audit_service import log_action
from app.services.permissions import (
    PERM_STUDENTS_DEACTIVATE,
    PERM_STUDENTS_DELETE,
    PERM_STUDENTS_EDIT,
    CurrentUser,
    require_permission,
)
from app.utils.validators import (
    optional_text,
    require_text,
    validate_birth_date,
    validate_gender,
    validate_phone,
)


@dataclass(frozen=True)
class StudentData:
    matricule: str
    last_name: str
    first_name: str
    gender: str | None = None
    birth_date: date | None = None
    birth_place: str | None = None
    phone: str | None = None
    address: str | None = None
    guardian_name: str | None = None
    guardian_phone: str | None = None
    guardian_address: str | None = None


@dataclass(frozen=True)
class DuplicateCandidate:
    id: int
    matricule: str
    last_name: str
    first_name: str
    birth_date: date | None
    is_active: bool

    def describe(self) -> str:
        born = f", né(e) le {self.birth_date:%d/%m/%Y}" if self.birth_date else ""
        inactive = ", désactivé" if not self.is_active else ""
        return f"{self.last_name.upper()} {self.first_name} ({self.matricule}{born}{inactive})"


@dataclass(frozen=True)
class StudentRow:
    id: int
    matricule: str
    last_name: str
    first_name: str
    gender: str | None
    gender_label: str
    birth_date: date | None
    phone: str | None
    guardian_name: str | None
    guardian_phone: str | None
    is_active: bool
    enrollment_id: int | None
    class_id: int | None
    class_name: str | None

    @property
    def full_name(self) -> str:
        return f"{self.last_name.upper()} {self.first_name}"


def validate_student_data(data: StudentData) -> StudentData:
    """Retourne une copie nettoyée, ou lève ValidationError."""
    return replace(
        data,
        matricule=require_text(data.matricule, "Matricule", 30).upper(),
        last_name=require_text(data.last_name, "Nom", 100),
        first_name=require_text(data.first_name, "Prénom", 100),
        gender=validate_gender(data.gender),
        birth_date=validate_birth_date(data.birth_date),
        birth_place=optional_text(data.birth_place, "Lieu de naissance", 100),
        phone=validate_phone(data.phone, "Téléphone"),
        address=optional_text(data.address, "Adresse", 255),
        guardian_name=optional_text(data.guardian_name, "Parent / Tuteur", 150),
        guardian_phone=validate_phone(data.guardian_phone, "Téléphone parent"),
        guardian_address=optional_text(data.guardian_address, "Adresse du parent", 255),
    )


def _apply(student: Student, data: StudentData) -> None:
    student.matricule = data.matricule
    student.last_name = data.last_name
    student.first_name = data.first_name
    student.gender = data.gender
    student.birth_date = data.birth_date
    student.birth_place = data.birth_place
    student.phone = data.phone
    student.address = data.address
    student.guardian_name = data.guardian_name
    student.guardian_phone = data.guardian_phone
    student.guardian_address = data.guardian_address


def find_by_matricule(session: Session, matricule: str) -> Student | None:
    return session.scalar(
        select(Student).where(func.upper(Student.matricule) == matricule.strip().upper())
    )


def normalize_name(text: str | None) -> str:
    """Comparaison tolérante : sans accents, sans casse, tirets et espaces multiples ignorés."""
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[-'.]", " ", plain).lower().split())


class DuplicateIndex:
    """Recherche rapide de doublons probables.

    Même nom et prénom (éventuellement inversés, sans tenir compte des accents ni de la casse) et
    date de naissance compatible : identique, ou non renseignée d'un côté. Deux homonymes nés à des
    dates différentes ne sont pas des doublons.
    """

    def __init__(self) -> None:
        self._entries: dict[tuple[str, str], list[tuple[date | None, object]]] = {}

    @staticmethod
    def _key(last_name: str | None, first_name: str | None) -> tuple[str, str] | None:
        last, first = normalize_name(last_name), normalize_name(first_name)
        if not last or not first:
            return None
        return (last, first) if last <= first else (first, last)

    def add(self, last_name: str, first_name: str, birth_date: date | None, item: object) -> None:
        key = self._key(last_name, first_name)
        if key is not None:
            self._entries.setdefault(key, []).append((birth_date, item))

    def match(self, last_name: str, first_name: str, birth_date: date | None) -> list:
        key = self._key(last_name, first_name)
        if key is None:
            return []
        return [item for born, item in self._entries.get(key, ())
                if not (birth_date and born and born != birth_date)]

    @classmethod
    def from_database(cls, session: Session, exclude_id: int | None = None) -> "DuplicateIndex":
        index = cls()
        rows = session.execute(select(
            Student.id, Student.matricule, Student.last_name, Student.first_name,
            Student.birth_date, Student.is_active,
        ))
        for row in rows:
            if row.id != exclude_id:
                index.add(row.last_name, row.first_name, row.birth_date, DuplicateCandidate(
                    row.id, row.matricule, row.last_name, row.first_name, row.birth_date, row.is_active))
        return index


def find_possible_duplicates(
    session: Session, data: StudentData, exclude_id: int | None = None
) -> list[DuplicateCandidate]:
    """Élèves déjà enregistrés qui ressemblent à ``data`` (voir ``DuplicateIndex``)."""
    return DuplicateIndex.from_database(session, exclude_id).match(data.last_name, data.first_name, data.birth_date)


def _raise_if_duplicates(session: Session, data: StudentData, exclude_id: int | None = None) -> None:
    duplicates = find_possible_duplicates(session, data, exclude_id)
    if duplicates:
        listing = "\n".join(f"  • {d.describe()}" for d in duplicates)
        raise PossibleDuplicateError(
            f"Un élève semblable est déjà enregistré :\n{listing}\n\n"
            "S'agit-il bien d'un autre élève ?",
            duplicates,
        )


def prepare_photo(source: Path) -> bytes:
    """Lit une image, la redresse, la réduit et la convertit en JPEG prêt à être stocké."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    source = Path(source)
    if source.suffix.lower() not in PHOTO_EXTENSIONS:
        raise ValidationError("Format de photo non pris en charge (JPG, PNG, BMP ou WEBP).")
    if not source.is_file():
        raise ValidationError("Le fichier de la photo est introuvable.")
    if source.stat().st_size > PHOTO_MAX_SOURCE_BYTES:
        raise ValidationError("La photo est trop volumineuse (15 Mo au maximum).")
    try:
        with Image.open(source) as image:
            image = ImageOps.exif_transpose(image)
            image = image.convert("RGB")
            image.thumbnail(PHOTO_MAX_SIZE, Image.Resampling.LANCZOS)
            buffer = BytesIO()
            image.save(buffer, format="JPEG", quality=85, optimize=True)
    except (UnidentifiedImageError, OSError) as exc:
        raise ValidationError("Ce fichier n'est pas une image lisible.") from exc
    return buffer.getvalue()


def _check_photo_bytes(photo: bytes) -> None:
    from PIL import Image, UnidentifiedImageError

    if len(photo) > 2 * 1024 * 1024:
        raise ValidationError("La photo préparée est trop volumineuse.")
    try:
        with Image.open(BytesIO(photo)) as image:
            image.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValidationError("La photo est illisible.") from exc


def deletion_blockers(session: Session, student_id: int) -> list[str]:
    """Raisons empêchant la suppression définitive (l'historique doit être conservé)."""
    reasons = []
    enrollments = session.scalar(select(func.count(Enrollment.id)).where(Enrollment.student_id == student_id))
    if enrollments:
        reasons.append(f"{enrollments} inscription(s) (avec paiements, notes ou absences éventuels)")
    loans = session.scalar(select(func.count(LibraryLoan.id)).where(LibraryLoan.student_id == student_id))
    if loans:
        reasons.append(f"{loans} emprunt(s) à la bibliothèque")
    return reasons


def _like(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class StudentService:
    def __init__(self, database: Database) -> None:
        self._db = database

    def create_student(self, actor: CurrentUser, data: StudentData, allow_duplicate: bool = False) -> Student:
        """``allow_duplicate`` : l'utilisateur a confirmé qu'il ne s'agit pas d'un doublon."""
        require_permission(actor, PERM_STUDENTS_EDIT)
        clean = validate_student_data(data)
        with self._db.session_scope() as session:
            if find_by_matricule(session, clean.matricule):
                raise ValidationError(f"Le matricule « {clean.matricule} » est déjà utilisé.")
            if not allow_duplicate:
                _raise_if_duplicates(session, clean)
            student = Student(is_active=True)
            _apply(student, clean)
            session.add(student)
            session.flush()
            log_action(
                session, actor, AUDIT_STUDENT_CREATE,
                f"{student.full_name} ({student.matricule}).", "student", student.id,
            )
            return student

    def update_student(self, actor: CurrentUser, student_id: int, data: StudentData,
                       allow_duplicate: bool = False) -> Student:
        require_permission(actor, PERM_STUDENTS_EDIT)
        clean = validate_student_data(data)
        with self._db.session_scope() as session:
            student = self._get(session, student_id)
            other = find_by_matricule(session, clean.matricule)
            if other is not None and other.id != student_id:
                raise ValidationError(f"Le matricule « {clean.matricule} » est déjà utilisé.")
            # Contrôle des doublons seulement si l'identité change (nom, prénom ou naissance).
            before = (normalize_name(student.last_name), normalize_name(student.first_name), student.birth_date)
            after = (normalize_name(clean.last_name), normalize_name(clean.first_name), clean.birth_date)
            if before != after and not allow_duplicate:
                _raise_if_duplicates(session, clean, exclude_id=student_id)
            _apply(student, clean)
            log_action(
                session, actor, AUDIT_STUDENT_UPDATE,
                f"{student.full_name} ({student.matricule}).", "student", student.id,
            )
            return student

    def set_active(self, actor: CurrentUser, student_id: int, active: bool) -> Student:
        require_permission(actor, PERM_STUDENTS_DEACTIVATE)
        with self._db.session_scope() as session:
            student = self._get(session, student_id)
            student.is_active = active
            log_action(
                session, actor, AUDIT_STUDENT_REACTIVATE if active else AUDIT_STUDENT_DEACTIVATE,
                f"{student.full_name} ({student.matricule}).", "student", student.id,
            )
            return student

    def possible_duplicates(self, data: StudentData, exclude_id: int | None = None) -> list[DuplicateCandidate]:
        with self._db.session_scope() as session:
            return find_possible_duplicates(session, data, exclude_id)

    # ------------------------------------------------------------ photo
    def set_photo(self, actor: CurrentUser, student_id: int, photo: bytes | None) -> None:
        """Enregistre une photo préparée par ``prepare_photo`` (``None`` : retire la photo)."""
        require_permission(actor, PERM_STUDENTS_EDIT)
        if photo is not None:
            _check_photo_bytes(photo)
        with self._db.session_scope() as session:
            student = self._get(session, student_id)
            student.photo = photo
            action = "Photo enregistrée" if photo else "Photo retirée"
            log_action(
                session, actor, AUDIT_STUDENT_PHOTO,
                f"{action} : {student.full_name} ({student.matricule}).", "student", student.id,
            )

    def get_photo(self, student_id: int) -> bytes | None:
        with self._db.session_scope() as session:
            return session.scalar(select(Student.photo).where(Student.id == student_id))

    # ------------------------------------------------------------ suppression
    def deletion_blockers(self, student_id: int) -> list[str]:
        with self._db.session_scope() as session:
            self._get(session, student_id)
            return deletion_blockers(session, student_id)

    def delete_student(self, actor: CurrentUser, student_id: int) -> None:
        """Suppression définitive, réservée aux élèves sans aucun historique."""
        require_permission(actor, PERM_STUDENTS_DELETE)
        with self._db.session_scope() as session:
            student = self._get(session, student_id)
            reasons = deletion_blockers(session, student_id)
            if reasons:
                raise BusinessRuleError(
                    f"Impossible de supprimer {student.full_name} : l'élève a " + " et ".join(reasons) + ".\n"
                    "Désactivez-le plutôt : il disparaîtra des listes et son historique sera conservé."
                )
            description = f"{student.full_name} ({student.matricule})."
            session.delete(student)
            log_action(session, actor, AUDIT_STUDENT_DELETE, description, "student", student_id)

    def get_student(self, student_id: int) -> Student:
        with self._db.session_scope() as session:
            return self._get(session, student_id)

    def count_students(self, active_only: bool = True) -> int:
        stmt = select(func.count(Student.id))
        if active_only:
            stmt = stmt.where(Student.is_active.is_(True))
        with self._db.session_scope() as session:
            return int(session.scalar(stmt) or 0)

    def search(
        self,
        query: str = "",
        *,
        year_id: int | None = None,
        class_id: int | None = None,
        enrolled_only: bool = False,
        include_inactive: bool = False,
        limit: int | None = None,
    ) -> list[StudentRow]:
        """Recherche par nom, prénom, matricule, téléphone ou parent.

        La classe affichée est celle de l'année ``year_id`` (année active par défaut).
        """
        with self._db.session_scope() as session:
            if year_id is None:
                year_id = session.scalar(select(SchoolYear.id).where(SchoolYear.is_active.is_(True)))

            stmt = (
                select(Student, Enrollment.id, SchoolClass.id, SchoolClass.name)
                .outerjoin(
                    Enrollment,
                    and_(Enrollment.student_id == Student.id, Enrollment.school_year_id == year_id),
                )
                .outerjoin(SchoolClass, SchoolClass.id == Enrollment.class_id)
            )
            if not include_inactive:
                stmt = stmt.where(Student.is_active.is_(True))
            if enrolled_only or class_id:
                stmt = stmt.where(Enrollment.id.is_not(None))
            if class_id:
                stmt = stmt.where(Enrollment.class_id == class_id)
            compact = re.sub(r"[\s.\-+]", "", query)
            if len(compact) >= 3 and compact.isdigit():
                # Numéro de téléphone saisi avec des espaces : « 90 12 34 56 ».
                stmt = stmt.where(
                    or_(
                        Student.phone.like(f"%{compact}%"),
                        Student.guardian_phone.like(f"%{compact}%"),
                        Student.matricule.like(f"%{compact}%"),
                    )
                )
            else:
                for term in query.split():
                    like = _like(term)
                    digits = re.sub(r"\D", "", term)
                    conditions = [
                        Student.last_name.ilike(like, escape="\\"),
                        Student.first_name.ilike(like, escape="\\"),
                        Student.matricule.ilike(like, escape="\\"),
                        Student.guardian_name.ilike(like, escape="\\"),
                    ]
                    if len(digits) >= 3:
                        conditions += [
                            Student.phone.like(f"%{digits}%"),
                            Student.guardian_phone.like(f"%{digits}%"),
                        ]
                    stmt = stmt.where(or_(*conditions))
            stmt = stmt.order_by(Student.last_name, Student.first_name)
            if limit:
                stmt = stmt.limit(limit)

            return [
                StudentRow(
                    id=s.id,
                    matricule=s.matricule,
                    last_name=s.last_name,
                    first_name=s.first_name,
                    gender=s.gender,
                    gender_label=GENDER_LABELS.get(s.gender or "", ""),
                    birth_date=s.birth_date,
                    phone=s.phone,
                    guardian_name=s.guardian_name,
                    guardian_phone=s.guardian_phone,
                    is_active=s.is_active,
                    enrollment_id=enrollment_id,
                    class_id=klass_id,
                    class_name=klass_name,
                )
                for s, enrollment_id, klass_id, klass_name in session.execute(stmt)
            ]

    def suggest_matricule(self, year: int | None = None) -> str:
        """Propose le prochain matricule libre au format ELV-2026-0001."""
        prefix = f"ELV-{year or date.today().year}-"
        with self._db.session_scope() as session:
            existing = session.scalars(
                select(Student.matricule).where(Student.matricule.like(f"{prefix}%"))
            ).all()
        numbers = [int(m[len(prefix):]) for m in existing if m[len(prefix):].isdigit()]
        return f"{prefix}{(max(numbers) + 1 if numbers else 1):04d}"

    @staticmethod
    def _get(session: Session, student_id: int) -> Student:
        student = session.get(Student, student_id)
        if student is None:
            raise NotFoundError("Élève introuvable.")
        return student
