"""Utilisateur connecté et permissions par rôle."""

from __future__ import annotations

from dataclasses import dataclass

from app.config.constants import (
    ROLE_ADMIN,
    ROLE_CASHIER,
    ROLE_DIRECTOR,
    ROLE_LABELS,
    ROLE_SECRETARY,
    ROLE_TEACHER,
    THEME_LIGHT,
)
from app.exceptions import PermissionDeniedError

PERM_DASHBOARD = "dashboard.view"
PERM_STUDENTS_VIEW = "students.view"
PERM_STUDENTS_EDIT = "students.edit"
PERM_STUDENTS_DEACTIVATE = "students.deactivate"
PERM_STUDENTS_DELETE = "students.delete"
PERM_ENROLLMENTS_EDIT = "enrollments.edit"
PERM_SCHOOL_SETUP = "school.setup"
PERM_FEES_MANAGE = "fees.manage"
PERM_PAYMENTS_VIEW = "payments.view"
PERM_PAYMENTS_CREATE = "payments.create"
PERM_PAYMENTS_CANCEL = "payments.cancel"
PERM_RECEIPTS_VIEW = "receipts.view"
PERM_UNPAID_VIEW = "unpaid.view"
PERM_REPORTS_VIEW = "reports.view"
PERM_IMPORT = "data.import"
PERM_EXPORT = "data.export"
PERM_USERS_MANAGE = "users.manage"
PERM_BACKUP = "system.backup"
PERM_AUDIT_VIEW = "audit.view"
PERM_SETTINGS = "system.settings"
PERM_TEACHERS_VIEW = "teachers.view"
PERM_TEACHERS_MANAGE = "teachers.manage"
PERM_GRADES_VIEW = "grades.view"
PERM_GRADES_EDIT = "grades.edit"
PERM_REPORT_CARDS = "report_cards.manage"
PERM_TIMETABLE_VIEW = "timetable.view"
PERM_TIMETABLE_EDIT = "timetable.edit"
PERM_ATTENDANCE_VIEW = "attendance.view"
PERM_ATTENDANCE_EDIT = "attendance.edit"
PERM_LIBRARY_VIEW = "library.view"
PERM_LIBRARY_MANAGE = "library.manage"
PERM_EQUIPMENT_VIEW = "equipment.view"
PERM_EQUIPMENT_MANAGE = "equipment.manage"

PERMISSION_LABELS: dict[str, str] = {
    PERM_DASHBOARD: "consulter le tableau de bord",
    PERM_STUDENTS_VIEW: "consulter les élèves",
    PERM_STUDENTS_EDIT: "ajouter ou modifier des élèves",
    PERM_STUDENTS_DEACTIVATE: "désactiver des élèves",
    PERM_STUDENTS_DELETE: "supprimer définitivement des élèves",
    PERM_ENROLLMENTS_EDIT: "gérer les inscriptions",
    PERM_SCHOOL_SETUP: "gérer les classes, années, matières et coefficients",
    PERM_FEES_MANAGE: "fixer les frais de scolarité",
    PERM_PAYMENTS_VIEW: "consulter les paiements",
    PERM_PAYMENTS_CREATE: "enregistrer des paiements",
    PERM_PAYMENTS_CANCEL: "annuler des paiements",
    PERM_RECEIPTS_VIEW: "consulter les reçus",
    PERM_UNPAID_VIEW: "consulter les impayés",
    PERM_REPORTS_VIEW: "consulter les rapports",
    PERM_IMPORT: "importer des données",
    PERM_EXPORT: "exporter des données",
    PERM_USERS_MANAGE: "gérer les utilisateurs",
    PERM_BACKUP: "sauvegarder ou restaurer la base",
    PERM_AUDIT_VIEW: "consulter le journal d'audit",
    PERM_SETTINGS: "modifier les paramètres",
    PERM_TEACHERS_VIEW: "consulter les enseignants",
    PERM_TEACHERS_MANAGE: "gérer les enseignants",
    PERM_GRADES_VIEW: "consulter les notes",
    PERM_GRADES_EDIT: "saisir des notes",
    PERM_REPORT_CARDS: "établir les bulletins",
    PERM_TIMETABLE_VIEW: "consulter les emplois du temps",
    PERM_TIMETABLE_EDIT: "modifier les emplois du temps",
    PERM_ATTENDANCE_VIEW: "consulter les absences et retards",
    PERM_ATTENDANCE_EDIT: "saisir les absences et retards",
    PERM_LIBRARY_VIEW: "consulter la bibliothèque",
    PERM_LIBRARY_MANAGE: "gérer la bibliothèque",
    PERM_EQUIPMENT_VIEW: "consulter le matériel",
    PERM_EQUIPMENT_MANAGE: "gérer le matériel",
}

ALL_PERMISSIONS = frozenset(PERMISSION_LABELS)

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    # Administrateur : accès complet.
    ROLE_ADMIN: ALL_PERMISSIONS,
    # Comptable (code « cashier » conservé) : paiements, reçus, rapports financiers.
    ROLE_CASHIER: frozenset({
        PERM_DASHBOARD, PERM_STUDENTS_VIEW, PERM_STUDENTS_EDIT, PERM_ENROLLMENTS_EDIT,
        PERM_PAYMENTS_VIEW, PERM_PAYMENTS_CREATE, PERM_RECEIPTS_VIEW, PERM_UNPAID_VIEW,
        PERM_REPORTS_VIEW, PERM_EXPORT,
    }),
    # Directeur : tableau de bord, rapports, consultation ; il arrête les bulletins.
    ROLE_DIRECTOR: frozenset({
        PERM_DASHBOARD, PERM_STUDENTS_VIEW, PERM_PAYMENTS_VIEW, PERM_RECEIPTS_VIEW, PERM_UNPAID_VIEW,
        PERM_REPORTS_VIEW, PERM_EXPORT, PERM_AUDIT_VIEW, PERM_TEACHERS_VIEW, PERM_GRADES_VIEW,
        PERM_REPORT_CARDS, PERM_TIMETABLE_VIEW, PERM_ATTENDANCE_VIEW, PERM_LIBRARY_VIEW, PERM_EQUIPMENT_VIEW,
    }),
    # Enseignant : notes, absences et emploi du temps (saisie limitée à ses classes et matières).
    ROLE_TEACHER: frozenset({
        PERM_STUDENTS_VIEW, PERM_GRADES_VIEW, PERM_GRADES_EDIT, PERM_ATTENDANCE_VIEW, PERM_ATTENDANCE_EDIT,
        PERM_TIMETABLE_VIEW,
    }),
    # Secrétaire : élèves, inscriptions, classes, enseignants, emplois du temps, absences,
    # bibliothèque et matériel ; aucun accès à l'argent.
    ROLE_SECRETARY: frozenset({
        PERM_STUDENTS_VIEW, PERM_STUDENTS_EDIT, PERM_ENROLLMENTS_EDIT, PERM_SCHOOL_SETUP, PERM_EXPORT,
        PERM_TEACHERS_VIEW, PERM_TEACHERS_MANAGE, PERM_TIMETABLE_VIEW, PERM_TIMETABLE_EDIT,
        PERM_ATTENDANCE_VIEW, PERM_ATTENDANCE_EDIT, PERM_GRADES_VIEW, PERM_REPORT_CARDS,
        PERM_LIBRARY_VIEW, PERM_LIBRARY_MANAGE, PERM_EQUIPMENT_VIEW, PERM_EQUIPMENT_MANAGE,
    }),
}


@dataclass(frozen=True)
class CurrentUser:
    id: int
    username: str
    full_name: str
    role: str
    must_change_password: bool = False
    ui_theme: str = THEME_LIGHT
    teacher_id: int | None = None

    @property
    def role_label(self) -> str:
        return ROLE_LABELS.get(self.role, self.role)

    def can(self, permission: str) -> bool:
        return has_permission(self, permission)


def has_permission(user: CurrentUser | None, permission: str) -> bool:
    if user is None:
        return False
    return permission in ROLE_PERMISSIONS.get(user.role, frozenset())


def require_permission(user: CurrentUser | None, permission: str) -> None:
    if not has_permission(user, permission):
        label = PERMISSION_LABELS.get(permission, permission)
        raise PermissionDeniedError(f"Vous n'avez pas l'autorisation de {label}.")


def is_restricted_teacher(user: CurrentUser | None) -> bool:
    """Enseignant : ses saisies sont limitées à ses propres classes et matières."""
    return user is not None and user.role == ROLE_TEACHER
