"""Génération de la fiche élève en PDF (consultation, impression, archivage)."""

from __future__ import annotations

import logging
from pathlib import Path

from app.config.constants import AUDIT_EXPORT
from app.config.settings import Settings
from app.database.database import Database
from app.exceptions import BusinessRuleError
from app.services.audit_service import log_action
from app.services.enrollment_service import EnrollmentService
from app.services.payment_service import PaymentService
from app.services.pdf.student_pdf import SchoolHeader, SheetEnrollment, SheetPayment, StudentSheet, render_student_sheet
from app.services.permissions import PERM_STUDENTS_VIEW, CurrentUser, require_permission
from app.services.settings_service import SettingsService
from app.utils.formatters import safe_filename
from app.services.student_service import StudentService

logger = logging.getLogger(__name__)

SHEETS_FOLDER = "fiches_eleves"


def _safe(text: str) -> str:
    return safe_filename(text, "eleve")


class StudentSheetService:
    def __init__(self, database: Database, settings: Settings, app_settings: SettingsService,
                 students: StudentService, enrollments: EnrollmentService, payments: PaymentService) -> None:
        self._db = database
        self._settings = settings
        self._app_settings = app_settings
        self._students = students
        self._enrollments = enrollments
        self._payments = payments

    def build(self, actor: CurrentUser, student_id: int) -> StudentSheet:
        require_permission(actor, PERM_STUDENTS_VIEW)
        s = self._students.get_student(student_id)
        info = self._app_settings.school_info()
        enrollments = []
        for row, balance in self._enrollments.history_for_student(student_id):
            enrollments.append(SheetEnrollment(
                year_label=row.year_label, class_name=row.class_name, enrollment_date=row.enrollment_date,
                status_label=row.status_label, due=balance.due if balance.fee_defined else None,
                paid=balance.paid, remaining=balance.remaining, payment_status=balance.status,
            ))
        payments = [
            SheetPayment(p.payment_date, p.receipt_number, p.year_label, p.amount, p.payment_method,
                         p.payer_name, p.is_cancelled)
            for p in self._payments.list_payments(student_id=student_id)
        ]
        return StudentSheet(
            school=SchoolHeader(info.name, info.address, info.phone, info.email, info.logo_path),
            matricule=s.matricule, last_name=s.last_name, first_name=s.first_name, gender=s.gender_label,
            birth_date=s.birth_date, birth_place=s.birth_place, phone=s.phone, address=s.address,
            guardian_name=s.guardian_name, guardian_phone=s.guardian_phone, guardian_address=s.guardian_address,
            is_active=s.is_active, photo=self._students.get_photo(student_id),
            enrollments=enrollments, payments=payments, generated_by=actor.full_name,
        )

    def generate(self, actor: CurrentUser, student_id: int, output: Path | None = None) -> Path:
        """Écrit la fiche (par défaut dans exports/fiches_eleves/) et retourne son chemin."""
        sheet = self.build(actor, student_id)
        path = output or self._settings.exports_dir / SHEETS_FOLDER / f"fiche_{_safe(sheet.matricule)}.pdf"
        try:
            render_student_sheet(sheet, Path(path))
        except PermissionError as exc:
            raise BusinessRuleError(
                f"Impossible d'écrire « {Path(path).name} » : fermez le fichier s'il est ouvert."
            ) from exc
        with self._db.session_scope() as session:
            log_action(session, actor, AUDIT_EXPORT,
                       f"Fiche élève {sheet.last_name.upper()} {sheet.first_name} ({sheet.matricule}).",
                       "student", student_id)
        logger.info("Fiche élève : %s", path)
        return Path(path)
