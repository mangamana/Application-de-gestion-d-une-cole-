"""Reçus : numérotation unique, données, génération PDF, liste."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, aliased

from app.config.constants import AUDIT_RECEIPT_REGENERATE, RECEIPT_NUMBER_DIGITS
from app.config.settings import Settings
from app.database.database import Database
from app.exceptions import NotFoundError
from app.models import Enrollment, Payment, Receipt, ReceiptSequence, SchoolClass, SchoolYear, Student, User
from app.models.base import now
from app.services.audit_service import log_action
from app.services.finance import paid_total
from app.services.pdf.receipt_pdf import ReceiptData, render_receipt_pdf
from app.services.permissions import CurrentUser
from app.services.settings_service import SettingsService
from app.services.tuition_service import get_fee_amount

logger = logging.getLogger(__name__)


def format_receipt_number(prefix: str, year: int, number: int) -> str:
    return f"{prefix}-{year}-{number:0{RECEIPT_NUMBER_DIGITS}d}"


def next_receipt_number(session: Session, year: int, prefix: str) -> str:
    """Incrémente le compteur annuel dans la transaction courante.

    SQLite sérialise les écritures : deux transactions ne peuvent pas obtenir
    le même numéro, et la contrainte UNIQUE sur receipt_number le garantit en dernier recours.
    """
    sequence = session.get(ReceiptSequence, year)
    if sequence is None:
        sequence = ReceiptSequence(year=year, last_number=0)
        session.add(sequence)
    sequence.last_number += 1
    session.flush()
    return format_receipt_number(prefix, year, sequence.last_number)


@dataclass(frozen=True)
class ReceiptRow:
    id: int
    receipt_number: str
    issued_at: datetime
    payment_id: int
    payment_date: date
    matricule: str
    student_name: str
    class_name: str
    year_label: str
    amount: int
    payer_name: str
    issued_by: str
    is_cancelled: bool
    pdf_path: Path | None


class ReceiptService:
    def __init__(self, database: Database, settings: Settings, app_settings: SettingsService) -> None:
        self._db = database
        self._settings = settings
        self._app_settings = app_settings

    # ------------------------------------------------------------ création
    def create_receipt_record(
        self, session: Session, actor: CurrentUser, payment: Payment,
        payer_signature: bytes | None, agent_signature: bytes | None,
    ) -> Receipt:
        issued_at = now()
        number = next_receipt_number(session, issued_at.year, self._app_settings.receipt_prefix(session))
        receipt = Receipt(
            payment_id=payment.id,
            receipt_number=number,
            payer_signature=payer_signature,
            agent_signature=agent_signature,
            issued_at=issued_at,
            issued_by=actor.id,
        )
        session.add(receipt)
        session.flush()
        return receipt

    # ------------------------------------------------------------ données et PDF
    def pdf_file(self, receipt_number: str) -> Path:
        return self._settings.receipts_dir / f"{receipt_number}.pdf"

    def get_receipt_data(self, receipt_id: int) -> ReceiptData:
        with self._db.session_scope() as session:
            return self._receipt_data(session, receipt_id)

    def _receipt_data(self, session: Session, receipt_id: int) -> ReceiptData:
        receipt = session.get(Receipt, receipt_id)
        if receipt is None:
            raise NotFoundError("Reçu introuvable.")
        payment = receipt.payment
        enrollment = payment.enrollment
        student = enrollment.student
        due = get_fee_amount(session, enrollment.class_id, enrollment.school_year_id) or 0
        # Cumul à la date de ce paiement (les paiements ultérieurs ne modifient pas le reçu).
        cumulated = paid_total(session, enrollment.id, up_to_payment_id=payment.id)
        if payment.is_cancelled:
            cumulated += payment.amount
        info = self._app_settings.school_info(session)
        return ReceiptData(
            receipt_number=receipt.receipt_number,
            issued_at=receipt.issued_at,
            school_name=info.name,
            school_address=info.address,
            school_phone=info.phone,
            school_email=info.email,
            logo_path=info.logo_path,
            student_name=student.full_name,
            matricule=student.matricule,
            class_name=enrollment.school_class.name,
            year_label=enrollment.school_year.label,
            total_due=due,
            amount=payment.amount,
            total_paid=cumulated,
            remaining=max(due - cumulated, 0),
            payment_method=payment.payment_method,
            reference=payment.reference,
            payment_date=payment.payment_date,
            payer_name=payment.payer_name,
            payer_phone=payment.payer_phone,
            agent_name=receipt.issuer.full_name,
            payer_signature=receipt.payer_signature,
            agent_signature=receipt.agent_signature,
            is_cancelled=payment.is_cancelled,
            cancel_reason=payment.cancel_reason,
        )

    def generate_pdf(self, receipt_id: int, actor: CurrentUser | None = None) -> Path:
        with self._db.session_scope() as session:
            data = self._receipt_data(session, receipt_id)
            path = render_receipt_pdf(data, self.pdf_file(data.receipt_number))
            receipt = session.get(Receipt, receipt_id)
            receipt.pdf_path = path.name
            if actor is not None:
                log_action(
                    session, actor, AUDIT_RECEIPT_REGENERATE,
                    f"PDF du reçu {data.receipt_number} régénéré.", "receipt", receipt_id,
                )
        logger.info("Reçu généré : %s", path)
        return path

    def ensure_pdf(self, receipt_id: int) -> Path:
        """Chemin du PDF, régénéré s'il a été supprimé ou jamais créé."""
        with self._db.session_scope() as session:
            receipt = session.get(Receipt, receipt_id)
            if receipt is None:
                raise NotFoundError("Reçu introuvable.")
            existing = self._settings.receipts_dir / receipt.pdf_path if receipt.pdf_path else None
        if existing and existing.exists():
            return existing
        return self.generate_pdf(receipt_id)

    # ------------------------------------------------------------ consultation
    def receipt_id_for_payment(self, payment_id: int) -> int | None:
        with self._db.session_scope() as session:
            return session.scalar(select(Receipt.id).where(Receipt.payment_id == payment_id))

    def list_receipts(
        self,
        query: str = "",
        *,
        year_id: int | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        student_id: int | None = None,
        limit: int = 5000,
    ) -> list[ReceiptRow]:
        issuer = aliased(User)
        stmt = (
            select(Receipt, Payment, Student, SchoolClass.name, SchoolYear.label, issuer.full_name)
            .join(Payment, Payment.id == Receipt.payment_id)
            .join(Enrollment, Enrollment.id == Payment.enrollment_id)
            .join(Student, Student.id == Enrollment.student_id)
            .join(SchoolClass, SchoolClass.id == Enrollment.class_id)
            .join(SchoolYear, SchoolYear.id == Enrollment.school_year_id)
            .join(issuer, issuer.id == Receipt.issued_by)
            .order_by(Receipt.issued_at.desc(), Receipt.id.desc())
        )
        if year_id:
            stmt = stmt.where(Enrollment.school_year_id == year_id)
        if student_id:
            stmt = stmt.where(Student.id == student_id)
        if date_from:
            stmt = stmt.where(Receipt.issued_at >= datetime.combine(date_from, time.min))
        if date_to:
            stmt = stmt.where(Receipt.issued_at <= datetime.combine(date_to, time.max))
        for term in query.split():
            like = f"%{term}%"
            stmt = stmt.where(
                or_(
                    Receipt.receipt_number.ilike(like),
                    Student.last_name.ilike(like),
                    Student.first_name.ilike(like),
                    Student.matricule.ilike(like),
                    Payment.payer_name.ilike(like),
                )
            )
        with self._db.session_scope() as session:
            rows = []
            for receipt, payment, student, class_name, year_label, issuer_name in session.execute(stmt.limit(limit)):
                rows.append(
                    ReceiptRow(
                        id=receipt.id,
                        receipt_number=receipt.receipt_number,
                        issued_at=receipt.issued_at,
                        payment_id=payment.id,
                        payment_date=payment.payment_date,
                        matricule=student.matricule,
                        student_name=student.full_name,
                        class_name=class_name,
                        year_label=year_label,
                        amount=payment.amount,
                        payer_name=payment.payer_name,
                        issued_by=issuer_name,
                        is_cancelled=payment.is_cancelled,
                        pdf_path=(self._settings.receipts_dir / receipt.pdf_path) if receipt.pdf_path else None,
                    )
                )
            return rows
