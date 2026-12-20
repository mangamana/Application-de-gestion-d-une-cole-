"""Enregistrement, annulation et consultation des paiements.

Parcours d'un paiement (``record_payment``) :
1. validations (montant > 0, ≤ reste à payer, payeur, date…) ;
2. dans UNE transaction : paiement + numéro de reçu unique + signatures + audit ;
3. génération du PDF (si elle échoue, le paiement reste valide et le PDF
   pourra être régénéré depuis l'écran des reçus).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy import or_, select
from sqlalchemy.orm import aliased

from app.config.constants import (
    AUDIT_PAYMENT_CANCEL,
    AUDIT_PAYMENT_CREATE,
    AUDIT_RECEIPT_CREATE,
    ENROLLMENT_ACTIVE,
)
from app.database.database import Database
from app.exceptions import BusinessRuleError, NotFoundError, ValidationError
from app.models import Enrollment, Payment, PaymentMethod, Receipt, SchoolClass, SchoolYear, Student, User
from app.models.base import now
from app.services.audit_service import log_action
from app.services.finance import Balance, compute_balance
from app.services.permissions import (
    PERM_PAYMENTS_CANCEL,
    PERM_PAYMENTS_CREATE,
    CurrentUser,
    require_permission,
)
from app.services.receipt_service import ReceiptService
from app.utils.formatters import format_money
from app.utils.validators import optional_text, parse_amount, parse_date, require_text, validate_phone

logger = logging.getLogger(__name__)

MIN_CANCEL_REASON_LENGTH = 5


@dataclass(frozen=True)
class PaymentInput:
    enrollment_id: int
    amount: object
    payment_method: str
    payer_name: str
    payer_phone: str | None = None
    payment_date: date | None = None
    reference: str | None = None
    payer_signature: bytes | None = None
    agent_signature: bytes | None = None


@dataclass(frozen=True)
class PaymentResult:
    payment_id: int
    receipt_id: int
    receipt_number: str
    balance: Balance
    pdf_path: Path | None
    pdf_error: str | None


@dataclass(frozen=True)
class PaymentRow:
    id: int
    payment_date: date
    receipt_id: int | None
    receipt_number: str | None
    enrollment_id: int
    student_id: int
    matricule: str
    student_name: str
    class_name: str
    year_label: str
    amount: int
    payment_method: str
    payer_name: str
    payer_phone: str | None
    reference: str | None
    recorded_by: str
    created_at: object
    is_cancelled: bool
    cancel_reason: str | None
    cancelled_at: object
    cancelled_by: str | None


def _money(value: int) -> str:
    return format_money(value, sep=" ")


class PaymentService:
    def __init__(self, database: Database, receipts: ReceiptService) -> None:
        self._db = database
        self._receipts = receipts

    def get_balance(self, enrollment_id: int) -> Balance:
        with self._db.session_scope() as session:
            enrollment = session.get(Enrollment, enrollment_id)
            if enrollment is None:
                raise NotFoundError("Inscription introuvable.")
            return compute_balance(session, enrollment)

    def record_payment(
        self, actor: CurrentUser, data: PaymentInput, allow_overpayment: bool = False
    ) -> PaymentResult:
        require_permission(actor, PERM_PAYMENTS_CREATE)
        amount = parse_amount(data.amount, "Montant du paiement")
        payer_name = require_text(data.payer_name, "Nom de la personne ayant payé", 150)
        payer_phone = validate_phone(data.payer_phone, "Téléphone du payeur")
        payment_date = parse_date(data.payment_date or date.today(), "Date du paiement", required=True)
        assert payment_date is not None
        if payment_date > date.today():
            raise ValidationError("La date du paiement ne peut pas être dans le futur.")
        reference = optional_text(data.reference, "Référence", 100)
        method = require_text(data.payment_method, "Mode de paiement", 50)

        with self._db.session_scope() as session:
            active_methods = set(
                session.scalars(select(PaymentMethod.name).where(PaymentMethod.is_active.is_(True)))
            )
            if method not in active_methods:
                raise ValidationError(f"Le mode de paiement « {method} » n'est pas disponible.")

            enrollment = session.get(Enrollment, data.enrollment_id)
            if enrollment is None:
                raise NotFoundError("Inscription introuvable.")
            if enrollment.status != ENROLLMENT_ACTIVE:
                raise BusinessRuleError(
                    f"L'inscription de {enrollment.student.full_name} n'est plus active "
                    f"({enrollment.status_label})."
                )
            balance = compute_balance(session, enrollment)
            if not balance.fee_defined:
                raise BusinessRuleError(
                    f"Aucun frais de scolarité n'est défini pour la classe "
                    f"{enrollment.school_class.name} en {enrollment.school_year.label}."
                )
            if balance.remaining <= 0 and not allow_overpayment:
                raise BusinessRuleError("La scolarité de cet élève est déjà entièrement payée.")
            if amount > balance.remaining and not allow_overpayment:
                raise BusinessRuleError(
                    "Le montant du paiement ne peut pas être supérieur au reste à payer "
                    f"({_money(balance.remaining)})."
                )

            payment = Payment(
                enrollment_id=enrollment.id,
                amount=amount,
                payment_method=method,
                payer_name=payer_name,
                payer_phone=payer_phone,
                payment_date=payment_date,
                reference=reference,
                recorded_by=actor.id,
            )
            session.add(payment)
            session.flush()
            receipt = self._receipts.create_receipt_record(
                session, actor, payment, data.payer_signature, data.agent_signature
            )
            student = enrollment.student
            log_action(
                session, actor, AUDIT_PAYMENT_CREATE,
                f"{_money(amount)} pour {student.full_name} ({student.matricule}), "
                f"{method}, payé par {payer_name}.",
                "payment", payment.id,
            )
            log_action(
                session, actor, AUDIT_RECEIPT_CREATE, f"Reçu {receipt.receipt_number}.", "receipt", receipt.id
            )
            new_balance = compute_balance(session, enrollment)
            payment_id, receipt_id, receipt_number = payment.id, receipt.id, receipt.receipt_number

        pdf_path: Path | None = None
        pdf_error: str | None = None
        try:
            pdf_path = self._receipts.generate_pdf(receipt_id)
        except Exception as exc:  # le paiement est enregistré : on signale sans annuler
            logger.exception("Échec de génération du PDF du reçu %s", receipt_number)
            pdf_error = str(exc)

        return PaymentResult(
            payment_id=payment_id,
            receipt_id=receipt_id,
            receipt_number=receipt_number,
            balance=new_balance,
            pdf_path=pdf_path,
            pdf_error=pdf_error,
        )

    def cancel_payment(self, actor: CurrentUser, payment_id: int, reason: str) -> None:
        require_permission(actor, PERM_PAYMENTS_CANCEL)
        clean_reason = (reason or "").strip()
        if len(clean_reason) < MIN_CANCEL_REASON_LENGTH:
            raise ValidationError(
                f"Le motif d'annulation est obligatoire ({MIN_CANCEL_REASON_LENGTH} caractères minimum)."
            )
        with self._db.session_scope() as session:
            payment = session.get(Payment, payment_id)
            if payment is None:
                raise NotFoundError("Paiement introuvable.")
            if payment.is_cancelled:
                raise BusinessRuleError("Ce paiement est déjà annulé.")
            payment.is_cancelled = True
            payment.cancelled_at = now()
            payment.cancelled_by = actor.id
            payment.cancel_reason = clean_reason
            student = payment.enrollment.student
            receipt_id = session.scalar(select(Receipt.id).where(Receipt.payment_id == payment_id))
            log_action(
                session, actor, AUDIT_PAYMENT_CANCEL,
                f"Annulation de {_money(payment.amount)} ({student.full_name}). Motif : {clean_reason}",
                "payment", payment.id,
            )
        if receipt_id:
            try:  # le PDF est régénéré avec la mention « ANNULÉ »
                self._receipts.generate_pdf(receipt_id)
            except Exception:
                logger.exception("Impossible de régénérer le reçu du paiement annulé %s", payment_id)

    def list_payments(
        self,
        *,
        year_id: int | None = None,
        class_id: int | None = None,
        student_id: int | None = None,
        enrollment_id: int | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        payment_method: str | None = None,
        include_cancelled: bool = True,
        query: str = "",
        limit: int | None = None,
    ) -> list[PaymentRow]:
        recorder = aliased(User)
        canceller = aliased(User)
        stmt = (
            select(
                Payment, Receipt.id, Receipt.receipt_number, Student, SchoolClass.name,
                SchoolYear.label, recorder.full_name, canceller.full_name,
            )
            .join(Enrollment, Enrollment.id == Payment.enrollment_id)
            .join(Student, Student.id == Enrollment.student_id)
            .join(SchoolClass, SchoolClass.id == Enrollment.class_id)
            .join(SchoolYear, SchoolYear.id == Enrollment.school_year_id)
            .join(recorder, recorder.id == Payment.recorded_by)
            .outerjoin(canceller, canceller.id == Payment.cancelled_by)
            .outerjoin(Receipt, Receipt.payment_id == Payment.id)
            .order_by(Payment.payment_date.desc(), Payment.id.desc())
        )
        if year_id:
            stmt = stmt.where(Enrollment.school_year_id == year_id)
        if class_id:
            stmt = stmt.where(Enrollment.class_id == class_id)
        if student_id:
            stmt = stmt.where(Enrollment.student_id == student_id)
        if enrollment_id:
            stmt = stmt.where(Payment.enrollment_id == enrollment_id)
        if date_from:
            stmt = stmt.where(Payment.payment_date >= date_from)
        if date_to:
            stmt = stmt.where(Payment.payment_date <= date_to)
        if payment_method:
            stmt = stmt.where(Payment.payment_method == payment_method)
        if not include_cancelled:
            stmt = stmt.where(Payment.is_cancelled.is_(False))
        for term in query.split():
            like = f"%{term}%"
            stmt = stmt.where(
                or_(
                    Student.last_name.ilike(like),
                    Student.first_name.ilike(like),
                    Student.matricule.ilike(like),
                    Payment.payer_name.ilike(like),
                    Payment.reference.ilike(like),
                    Receipt.receipt_number.ilike(like),
                )
            )
        if limit:
            stmt = stmt.limit(limit)
        with self._db.session_scope() as session:
            return [
                PaymentRow(
                    id=p.id,
                    payment_date=p.payment_date,
                    receipt_id=receipt_id,
                    receipt_number=receipt_number,
                    enrollment_id=p.enrollment_id,
                    student_id=student.id,
                    matricule=student.matricule,
                    student_name=student.full_name,
                    class_name=class_name,
                    year_label=year_label,
                    amount=p.amount,
                    payment_method=p.payment_method,
                    payer_name=p.payer_name,
                    payer_phone=p.payer_phone,
                    reference=p.reference,
                    recorded_by=recorder_name,
                    created_at=p.created_at,
                    is_cancelled=p.is_cancelled,
                    cancel_reason=p.cancel_reason,
                    cancelled_at=p.cancelled_at,
                    cancelled_by=canceller_name,
                )
                for p, receipt_id, receipt_number, student, class_name, year_label, recorder_name, canceller_name
                in session.execute(stmt)
            ]
