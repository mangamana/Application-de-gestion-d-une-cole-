"""Liste « Mise en route » : ce qu'il reste à configurer pour utiliser l'application."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select

from app.config.constants import SCHOOL_NAME_PLACEHOLDERS, SETTING_SCHOOL_NAME
from app.database.database import Database
from app.models import ClassSubject, Enrollment, SchoolClass, SchoolYear, Teacher, TuitionFee, User
from app.services.settings_service import read_setting


@dataclass(frozen=True)
class SetupStep:
    key: str
    title: str
    hint: str
    done: bool
    target: str  # écran à ouvrir (clé du menu)


class SetupService:
    def __init__(self, database: Database, backups) -> None:
        self._db = database
        self._backups = backups

    def checklist(self) -> list[SetupStep]:
        with self._db.session_scope() as session:
            def count(stmt) -> int:
                return int(session.scalar(stmt) or 0)

            school_name = read_setting(session, SETTING_SCHOOL_NAME)
            year_id = session.scalar(select(SchoolYear.id).where(SchoolYear.is_active.is_(True)))
            classes = count(select(func.count(SchoolClass.id)).where(SchoolClass.is_active.is_(True)))
            fees = count(select(func.count(TuitionFee.id)).where(TuitionFee.school_year_id == year_id)) if year_id else 0
            assignments = count(select(func.count(ClassSubject.id)).where(
                ClassSubject.school_year_id == year_id)) if year_id else 0
            teachers = count(select(func.count(Teacher.id)))
            without_teacher = count(select(func.count(SchoolClass.id)).where(
                SchoolClass.is_active.is_(True), SchoolClass.head_teacher_id.is_(None)))
            enrolled = count(select(func.count(Enrollment.id)).where(
                Enrollment.school_year_id == year_id)) if year_id else 0
            users = count(select(func.count(User.id)))
        return [
            SetupStep("school", "Renseigner l'établissement", "Nom, adresse, téléphone et logo (en-tête des reçus "
                      "et bulletins).", school_name.strip() not in SCHOOL_NAME_PLACEHOLDERS,
                      "settings"),
            SetupStep("year", "Activer l'année scolaire", "Une seule année active à la fois.", year_id is not None,
                      "school"),
            SetupStep("classes", "Vérifier les classes", "CP1 à CM2, et les autres classes de l'école, avec leur "
                      "capacité.", classes > 0, "school"),
            SetupStep("fees", "Fixer les frais de scolarité", "Prix annuel de chaque classe pour l'année active.",
                      fees > 0, "fees"),
            SetupStep("teachers", "Enregistrer les enseignants", "Une fiche par enseignant, avec sa classe.",
                      teachers > 0, "teachers"),
            SetupStep("class_teachers", "Donner un enseignant à chaque classe",
                      "Un seul enseignant par classe : il a toutes les matières.",
                      classes > 0 and without_teacher == 0, "school"),
            SetupStep("subjects", "Attribuer matières et coefficients",
                      "Pour chaque classe : « Ajouter toutes les matières », puis les coefficients (nécessaire aux notes).",
                      assignments > 0, "subjects"),
            SetupStep("students", "Inscrire les élèves", "Un par un ou par import Excel / CSV.", enrolled > 0,
                      "students"),
            SetupStep("users", "Créer les comptes du personnel", "Comptable, secrétaire, enseignants, directeur…",
                      users > 1, "users"),
            SetupStep("backup", "Faire une sauvegarde", "Copier la base sur une clé USB chaque semaine.",
                      not self._backups.backup_overdue(), "system"),
        ]
