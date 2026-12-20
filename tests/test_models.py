"""Contraintes d'intégrité et relations des modèles."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import (
    Enrollment,
    Payment,
    Receipt,
    ReceiptSequence,
    SchoolClass,
    SchoolYear,
    Student,
    TuitionFee,
    User,
)
from app.models.base import now


def _enroll(session, student, klass, year) -> Enrollment:
    enrollment = Enrollment(student=student, school_class=klass, school_year=year)
    session.add(enrollment)
    session.commit()
    return enrollment


def _payment(enrollment, user, amount=50_000, **kwargs) -> Payment:
    return Payment(
        enrollment=enrollment,
        amount=amount,
        payment_method="Espèces",
        payer_name="Paul Doe",
        payment_date=date(2026, 10, 1),
        recorded_by=user.id,
        **kwargs,
    )


# ----------------------------------------------------------------- élèves
def test_student_full_name_and_defaults(student):
    assert student.full_name == "DOE Jean"
    assert student.gender_label == "Masculin"
    assert student.is_active
    assert student.created_at is not None


def test_duplicate_matricule_is_rejected(session, student):
    session.add(Student(matricule="MAT-0001", first_name="Autre", last_name="Élève"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_invalid_gender_is_rejected(session):
    session.add(Student(matricule="MAT-9", first_name="A", last_name="B", gender="X"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_empty_matricule_is_rejected(session):
    session.add(Student(matricule="   ", first_name="A", last_name="B"))
    with pytest.raises(IntegrityError):
        session.commit()


# ----------------------------------------------------------------- utilisateurs
def test_invalid_role_is_rejected(session):
    session.add(User(username="x", password_hash="h", full_name="X", role="superuser"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_duplicate_username_is_rejected(session, cashier):
    session.add(User(username="caisse1", password_hash="h", full_name="Y", role="cashier"))
    with pytest.raises(IntegrityError):
        session.commit()


# ----------------------------------------------------------------- années / classes
def test_only_one_active_school_year(session, school_year):
    session.add(
        SchoolYear(
            label="2027-2028",
            start_date=date(2027, 9, 1),
            end_date=date(2028, 7, 31),
            is_active=True,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_several_inactive_school_years_allowed(session, school_year):
    for label, start in (("2024-2025", 2024), ("2025-2026", 2025)):
        session.add(
            SchoolYear(
                label=label,
                start_date=date(start, 9, 1),
                end_date=date(start + 1, 7, 31),
                is_active=False,
            )
        )
    session.commit()
    assert len(session.scalars(select(SchoolYear)).all()) == 3


def test_school_year_end_must_follow_start(session):
    session.add(
        SchoolYear(label="bad", start_date=date(2027, 9, 1), end_date=date(2026, 9, 1))
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_duplicate_class_name_is_rejected(session, school_class):
    session.add(SchoolClass(name="4e A", level="4e"))
    with pytest.raises(IntegrityError):
        session.commit()


# ----------------------------------------------------------------- inscriptions
def test_student_can_be_enrolled_over_several_years(session, student):
    classes = [SchoolClass(name=n, level=n.split()[0]) for n in ("6e A", "5e A", "4e A")]
    years = [
        SchoolYear(
            label=f"{y}-{y + 1}",
            start_date=date(y, 9, 1),
            end_date=date(y + 1, 7, 31),
            is_active=(y == 2026),
        )
        for y in (2024, 2025, 2026)
    ]
    session.add_all(classes + years)
    session.commit()

    for klass, year in zip(classes, years):
        _enroll(session, student, klass, year)

    session.refresh(student)
    assert [e.school_class.name for e in student.enrollments] == ["6e A", "5e A", "4e A"]
    # Un seul élève en base : jamais dupliqué d'une année à l'autre.
    assert len(session.scalars(select(Student)).all()) == 1


def test_double_enrollment_same_year_is_rejected(session, student, school_class, school_year):
    _enroll(session, student, school_class, school_year)
    other_class = SchoolClass(name="4e B", level="4e")
    session.add(other_class)
    session.commit()

    session.add(Enrollment(student=student, school_class=other_class, school_year=school_year))
    with pytest.raises(IntegrityError):
        session.commit()


def test_student_with_enrollment_cannot_be_deleted(session, student, school_class, school_year):
    _enroll(session, student, school_class, school_year)
    with pytest.raises(IntegrityError):
        session.execute(text("DELETE FROM students WHERE id = :id"), {"id": student.id})
        session.commit()


# ----------------------------------------------------------------- frais
def test_tuition_fee_unique_per_class_and_year(session, school_class, school_year):
    session.add(TuitionFee(school_class=school_class, school_year=school_year, amount=150_000))
    session.commit()
    session.add(TuitionFee(school_class=school_class, school_year=school_year, amount=120_000))
    with pytest.raises(IntegrityError):
        session.commit()


def test_tuition_fee_amount_must_be_positive(session, school_class, school_year):
    session.add(TuitionFee(school_class=school_class, school_year=school_year, amount=0))
    with pytest.raises(IntegrityError):
        session.commit()


# ----------------------------------------------------------------- paiements
def test_payment_is_linked_to_enrollment(session, student, school_class, school_year, cashier):
    enrollment = _enroll(session, student, school_class, school_year)
    session.add_all([_payment(enrollment, cashier, 50_000), _payment(enrollment, cashier, 30_000)])
    session.commit()

    session.refresh(enrollment)
    assert sum(p.amount for p in enrollment.payments) == 80_000
    assert enrollment.payments[0].recorder.username == "caisse1"


@pytest.mark.parametrize("amount", [0, -1000])
def test_payment_amount_must_be_positive(
    session, student, school_class, school_year, cashier, amount
):
    enrollment = _enroll(session, student, school_class, school_year)
    session.add(_payment(enrollment, cashier, amount))
    with pytest.raises(IntegrityError):
        session.commit()


def test_payment_requires_existing_enrollment(session, cashier):
    session.add(
        Payment(
            enrollment_id=9999,
            amount=1000,
            payment_method="Espèces",
            payer_name="X",
            recorded_by=cashier.id,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_cancelled_payment_requires_reason(session, student, school_class, school_year, cashier):
    enrollment = _enroll(session, student, school_class, school_year)
    payment = _payment(enrollment, cashier)
    session.add(payment)
    session.commit()
    cashier_id = cashier.id

    payment.is_cancelled = True
    payment.cancelled_at = now()
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    payment.is_cancelled = True
    payment.cancelled_at = now()
    payment.cancelled_by = cashier_id
    payment.cancel_reason = "Erreur de saisie du montant"
    session.commit()
    assert payment.is_cancelled


# ----------------------------------------------------------------- reçus
def _paid_enrollment(session, student, school_class, school_year, cashier):
    enrollment = _enroll(session, student, school_class, school_year)
    payment = _payment(enrollment, cashier)
    session.add(payment)
    session.commit()
    return payment


def test_receipt_stores_signatures(session, student, school_class, school_year, cashier):
    payment = _paid_enrollment(session, student, school_class, school_year, cashier)
    png = b"\x89PNG\r\n\x1a\nfake-signature"
    receipt = Receipt(
        payment=payment,
        receipt_number="REC-2026-000001",
        payer_signature=png,
        agent_signature=png,
        issued_by=cashier.id,
    )
    session.add(receipt)
    session.commit()

    session.expire_all()
    stored = session.scalar(select(Receipt))
    assert stored.payer_signature == png
    assert stored.payment.receipt is stored
    assert stored.issuer.username == "caisse1"


def test_receipt_number_is_unique(session, student, school_class, school_year, cashier):
    payment = _paid_enrollment(session, student, school_class, school_year, cashier)
    second = _payment(payment.enrollment, cashier, 10_000)
    session.add(second)
    session.commit()

    session.add(Receipt(payment=payment, receipt_number="REC-2026-000001", issued_by=cashier.id))
    session.commit()
    session.add(Receipt(payment=second, receipt_number="REC-2026-000001", issued_by=cashier.id))
    with pytest.raises(IntegrityError):
        session.commit()


def test_only_one_receipt_per_payment(session, student, school_class, school_year, cashier):
    payment = _paid_enrollment(session, student, school_class, school_year, cashier)
    session.add(Receipt(payment=payment, receipt_number="REC-2026-000001", issued_by=cashier.id))
    session.commit()
    session.add(
        Receipt(payment_id=payment.id, receipt_number="REC-2026-000002", issued_by=cashier.id)
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_receipt_sequence_per_year(session):
    session.add(ReceiptSequence(year=2026, last_number=0))
    session.commit()
    session.add(ReceiptSequence(year=2026, last_number=5))
    with pytest.raises(IntegrityError):
        session.commit()
