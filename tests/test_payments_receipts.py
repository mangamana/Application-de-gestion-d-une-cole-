"""Paiements, soldes, annulation et reçus PDF."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.config.constants import PAYMENT_STATUS_PAID, PAYMENT_STATUS_PARTIAL, PAYMENT_STATUS_UNPAID
from app.exceptions import BusinessRuleError, PermissionDeniedError, ValidationError
from app.models import AuditLog, Receipt
from app.services.finance import compute_status
from app.services.payment_service import PaymentInput
from app.services.receipt_service import format_receipt_number

def _png(color: str) -> bytes:
    from io import BytesIO

    from PIL import Image, ImageDraw

    image = Image.new("RGB", (300, 100), "white")
    ImageDraw.Draw(image).line([(10, 80), (150, 20), (290, 70)], fill=color, width=4)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


PNG = _png("black")
PNG_AGENT = _png("navy")


def pay(services, user, enrollment_id, amount, **kw):
    data = PaymentInput(
        enrollment_id=enrollment_id,
        amount=amount,
        payment_method=kw.pop("method", "Espèces"),
        payer_name=kw.pop("payer", "Paul Doe"),
        payer_phone=kw.pop("phone", "90000000"),
        payment_date=kw.pop("payment_date", date.today()),
        **kw,
    )
    return services.payments.record_payment(user, data)


# ----------------------------------------------------------------- règles de calcul
@pytest.mark.parametrize(
    "due,paid,status",
    [(150_000, 0, PAYMENT_STATUS_UNPAID), (150_000, 50_000, PAYMENT_STATUS_PARTIAL),
     (150_000, 150_000, PAYMENT_STATUS_PAID), (0, 0, PAYMENT_STATUS_UNPAID)],
)
def test_compute_status(due, paid, status):
    assert compute_status(due, paid) == status


def test_initial_balance(services, enrolled):
    b = services.payments.get_balance(enrolled["enrollment"].id)
    assert (b.due, b.paid, b.remaining, b.status) == (150_000, 0, 150_000, PAYMENT_STATUS_UNPAID)


# ----------------------------------------------------------------- paiements
def test_single_payment(services, cashier_user, enrolled):
    result = pay(services, cashier_user, enrolled["enrollment"].id, 50_000)
    assert result.balance.paid == 50_000
    assert result.balance.remaining == 100_000
    assert result.balance.status == PAYMENT_STATUS_PARTIAL
    assert result.receipt_number == f"REC-{date.today().year}-000001"


def test_multiple_payments_and_remaining(services, cashier_user, enrolled):
    eid = enrolled["enrollment"].id
    pay(services, cashier_user, eid, 50_000)
    result = pay(services, cashier_user, eid, "30 000 FCFA")
    assert (result.balance.paid, result.balance.remaining) == (80_000, 70_000)


def test_full_payment(services, cashier_user, enrolled):
    eid = enrolled["enrollment"].id
    pay(services, cashier_user, eid, 100_000)
    result = pay(services, cashier_user, eid, 50_000)
    assert result.balance.status == PAYMENT_STATUS_PAID
    assert result.balance.remaining == 0
    with pytest.raises(BusinessRuleError, match="entièrement payée"):
        pay(services, cashier_user, eid, 1000)


def test_payment_above_remaining_is_refused(services, cashier_user, enrolled):
    eid = enrolled["enrollment"].id
    pay(services, cashier_user, eid, 100_000)
    with pytest.raises(BusinessRuleError, match="supérieur au reste"):
        pay(services, cashier_user, eid, 60_000)
    assert services.payments.get_balance(eid).paid == 100_000


@pytest.mark.parametrize("amount", [0, -5000, "abc", "", None, 12.5])
def test_invalid_amount(services, cashier_user, enrolled, amount):
    with pytest.raises(ValidationError):
        pay(services, cashier_user, enrolled["enrollment"].id, amount)


def test_payer_name_required_and_future_date(services, cashier_user, enrolled):
    eid = enrolled["enrollment"].id
    with pytest.raises(ValidationError, match="personne ayant payé"):
        pay(services, cashier_user, eid, 1000, payer="  ")
    with pytest.raises(ValidationError, match="futur"):
        pay(services, cashier_user, eid, 1000, payment_date=date.today() + timedelta(days=1))
    with pytest.raises(ValidationError, match="mode de paiement"):
        pay(services, cashier_user, eid, 1000, method="Bitcoin")


def test_payment_requires_defined_fee(services, admin, cashier_user, setup):
    from app.services.student_service import StudentData

    klass = services.school.create_class(admin, "6e A", "6e")
    s = services.students.create_student(admin, StudentData("M9", "Ama", "Afi"))
    e = services.enrollments.enroll(admin, s.id, klass.id, setup["year"].id)
    with pytest.raises(BusinessRuleError, match="Aucun frais"):
        pay(services, cashier_user, e.id, 1000)


def test_director_cannot_record_payment(services, director_user, enrolled):
    with pytest.raises(PermissionDeniedError):
        pay(services, director_user, enrolled["enrollment"].id, 1000)


# ----------------------------------------------------------------- annulation
def test_cancel_payment(services, admin, cashier_user, enrolled, database):
    eid = enrolled["enrollment"].id
    result = pay(services, cashier_user, eid, 50_000)
    with pytest.raises(PermissionDeniedError):
        services.payments.cancel_payment(cashier_user, result.payment_id, "Erreur de saisie")
    with pytest.raises(ValidationError, match="motif"):
        services.payments.cancel_payment(admin, result.payment_id, " ")

    services.payments.cancel_payment(admin, result.payment_id, "Erreur de saisie")
    assert services.payments.get_balance(eid).paid == 0
    with pytest.raises(BusinessRuleError, match="déjà annulé"):
        services.payments.cancel_payment(admin, result.payment_id, "Encore une fois")

    rows = services.payments.list_payments(enrollment_id=eid)
    assert rows[0].is_cancelled and rows[0].cancel_reason == "Erreur de saisie"
    assert services.payments.list_payments(enrollment_id=eid, include_cancelled=False) == []
    with database.session_scope() as s:
        assert "PAYMENT_CANCEL" in s.scalars(select(AuditLog.action)).all()
    data = services.receipts.get_receipt_data(result.receipt_id)
    assert data.is_cancelled


# ----------------------------------------------------------------- reçus
def test_receipt_numbers_are_unique_and_sequential(services, cashier_user, enrolled):
    eid = enrolled["enrollment"].id
    numbers = [pay(services, cashier_user, eid, 10_000).receipt_number for _ in range(3)]
    year = date.today().year
    assert numbers == [format_receipt_number("REC", year, n) for n in (1, 2, 3)]
    assert len(set(numbers)) == 3


def test_receipt_pdf_is_generated(services, cashier_user, enrolled, app_settings):
    result = pay(services, cashier_user, enrolled["enrollment"].id, 50_000,
                 payer_signature=PNG, agent_signature=PNG_AGENT, reference="TX-123", method="TMoney")
    assert result.pdf_error is None
    assert result.pdf_path == app_settings.receipts_dir / f"{result.receipt_number}.pdf"
    content = result.pdf_path.read_bytes()
    assert content.startswith(b"%PDF")
    assert content.count(b"/Subtype /Image") >= 2  # les deux signatures sont intégrées


def test_receipt_data_is_correct(services, cashier_user, enrolled):
    eid = enrolled["enrollment"].id
    first = pay(services, cashier_user, eid, 50_000)
    second = pay(services, cashier_user, eid, 30_000, payer="Marie Doe",
                 payer_signature=PNG, agent_signature=PNG)
    data = services.receipts.get_receipt_data(second.receipt_id)
    assert data.student_name == "DOE Jean"
    assert data.matricule == "ELV-001"
    assert data.class_name == "4e A"
    assert data.year_label == "2026-2027"
    assert (data.total_due, data.amount, data.total_paid, data.remaining) == (150_000, 30_000, 80_000, 70_000)
    assert data.payer_name == "Marie Doe"
    assert data.agent_name == "Caissier"
    assert data.payer_signature == PNG and data.agent_signature == PNG
    # Le premier reçu reste figé à la situation de son propre paiement.
    old = services.receipts.get_receipt_data(first.receipt_id)
    assert (old.total_paid, old.remaining) == (50_000, 100_000)


def test_signatures_are_stored(services, cashier_user, enrolled, database):
    result = pay(services, cashier_user, enrolled["enrollment"].id, 5_000,
                 payer_signature=PNG, agent_signature=None)
    with database.session_scope() as s:
        receipt = s.get(Receipt, result.receipt_id)
        assert receipt.payer_signature == PNG
        assert receipt.agent_signature is None
        assert receipt.issued_by == cashier_user.id


def test_ensure_pdf_regenerates_missing_file(services, cashier_user, enrolled):
    result = pay(services, cashier_user, enrolled["enrollment"].id, 5_000)
    result.pdf_path.unlink()
    path = services.receipts.ensure_pdf(result.receipt_id)
    assert path.exists()


def test_pdf_failure_keeps_payment(services, cashier_user, enrolled, monkeypatch):
    def boom(*_a, **_k):
        raise OSError("disque plein")

    monkeypatch.setattr(services.receipts, "generate_pdf", boom)
    result = pay(services, cashier_user, enrolled["enrollment"].id, 5_000)
    assert result.pdf_error == "disque plein"
    assert services.payments.get_balance(enrolled["enrollment"].id).paid == 5_000


def test_list_receipts_search(services, cashier_user, enrolled):
    result = pay(services, cashier_user, enrolled["enrollment"].id, 5_000)
    rows = services.receipts.list_receipts("doe")
    assert [r.receipt_number for r in rows] == [result.receipt_number]
    assert services.receipts.list_receipts("inconnu") == []
