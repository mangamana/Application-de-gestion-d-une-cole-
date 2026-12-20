"""Impayés, rapports, tableau de bord, sauvegarde/restauration, audit, paramètres."""

from __future__ import annotations

from datetime import date

import pytest

from app.config.constants import PAYMENT_STATUS_PAID, PAYMENT_STATUS_PARTIAL, PAYMENT_STATUS_UNPAID
from app.exceptions import PermissionDeniedError, ValidationError
from app.services.payment_service import PaymentInput
from app.services.report_service import ReportFilters
from app.services.student_service import StudentData


@pytest.fixture
def school(services, admin, setup):
    """3 élèves en 4e A (150 000) : payé, partiel (50 000 TMoney), non payé ; 1 en 3e A partiel."""
    year_id = setup["year"].id
    enrollments = {}
    for mat, last, klass in (("P1", "Paye", "c4"), ("P2", "Partiel", "c4"), ("P3", "Rien", "c4"), ("P4", "Trois", "c3")):
        s = services.students.create_student(admin, StudentData(mat, last, "X", guardian_phone="90000000"))
        enrollments[mat] = services.enrollments.enroll(admin, s.id, setup[klass].id, year_id).id

    def pay(mat, amount, method="Espèces", day=date(2026, 9, 25)):
        services.payments.record_payment(
            admin, PaymentInput(enrollments[mat], amount, method, "Parent", payment_date=day)
        )

    pay("P1", 100_000, day=date(2026, 8, 28))
    pay("P1", 50_000)
    pay("P2", 50_000, "TMoney")
    pay("P4", 75_000, day=date(2026, 9, 20))
    return {**setup, "enrollments": enrollments}


def test_unpaid_list_sorted_by_remaining(services, school):
    rows = services.reports.unpaid(school["year"].id)
    assert [(r.matricule, r.remaining) for r in rows] == [("P3", 150_000), ("P2", 100_000), ("P4", 100_000)]
    assert [r.matricule for r in services.reports.unpaid(school["year"].id, class_id=school["c3"].id)] == ["P4"]
    assert [r.matricule for r in services.reports.unpaid(school["year"].id, query="rien")] == ["P3"]


def test_dashboard_stats(services, school):
    stats = services.reports.dashboard()
    assert stats.year_label == "2026-2027"
    assert (stats.enrolled_count, stats.paid_count, stats.partial_count, stats.unpaid_count) == (4, 1, 2, 1)
    assert stats.total_collected == 275_000
    assert stats.total_remaining == 350_000
    assert stats.monthly == [("août 2026", 100_000), ("sept. 2026", 175_000)]
    assert stats.by_class == [("4e A", 200_000, 250_000), ("3e A", 75_000, 100_000)]


def test_dashboard_updates_after_cancellation(services, admin, school):
    payment = services.payments.list_payments(enrollment_id=school["enrollments"]["P2"])[0]
    services.payments.cancel_payment(admin, payment.id, "Chèque sans provision")
    stats = services.reports.dashboard()
    assert stats.total_collected == 225_000
    assert (stats.partial_count, stats.unpaid_count) == (1, 2)


def test_dashboard_without_active_year(services):
    stats = services.reports.dashboard()
    assert stats.year_label is None and stats.enrolled_count == 0


def test_report_filters(services, school):
    year_id = school["year"].id
    full = services.reports.build_report(ReportFilters(year_id=year_id))
    assert (full.total_collected, full.payments_count, full.payers_count) == (275_000, 4, 3)
    assert full.status_counts == {PAYMENT_STATUS_UNPAID: 1, PAYMENT_STATUS_PARTIAL: 2, PAYMENT_STATUS_PAID: 1}
    assert dict((m, a) for m, _, a in full.by_method) == {"Espèces": 225_000, "TMoney": 50_000}
    assert len(full.unpaid) == 3

    october = services.reports.build_report(
        ReportFilters(year_id=year_id, date_from=date(2026, 9, 1), date_to=date(2026, 9, 30))
    )
    assert october.total_collected == 175_000

    tmoney = services.reports.build_report(ReportFilters(year_id=year_id, payment_method="TMoney"))
    assert (tmoney.total_collected, tmoney.payers_count) == (50_000, 1)

    partial = services.reports.build_report(ReportFilters(year_id=year_id, status=PAYMENT_STATUS_PARTIAL))
    assert {b.matricule for b in partial.balances} == {"P2", "P4"}
    assert partial.total_collected == 125_000

    klass = services.reports.build_report(ReportFilters(year_id=year_id, class_id=school["c3"].id))
    assert klass.class_name == "3e A" and klass.total_remaining == 100_000


# ----------------------------------------------------------------- sauvegarde
def test_backup_and_restore(services, admin, school, app_settings):
    backup = services.backups.create_backup(admin)
    assert backup.parent == app_settings.backups_dir
    assert backup.name.startswith("backup_") and backup.suffix == ".db"
    services.backups.validate_backup_file(backup)

    services.students.create_student(admin, StudentData("APRES", "Ajout", "Postérieur"))
    assert services.students.count_students() == 5

    safety = services.backups.restore_backup(admin, backup)
    assert safety.exists() and safety.name.startswith("avant_restauration_")
    assert services.students.count_students() == 4
    assert services.reports.dashboard().total_collected == 275_000
    assert len(services.backups.list_backups()) == 2


def test_restore_rejects_invalid_files(services, admin, tmp_path):
    bad = tmp_path / "faux.db"
    bad.write_bytes(b"pas une base")
    with pytest.raises(ValidationError):
        services.backups.restore_backup(admin, bad)
    with pytest.raises(ValidationError):
        services.backups.restore_backup(admin, tmp_path / "absent.db")


def test_backup_requires_permission(services, cashier_user):
    with pytest.raises(PermissionDeniedError):
        services.backups.create_backup(cashier_user)


# ----------------------------------------------------------------- audit
def test_audit_log_listing(services, admin, school, director_user, cashier_user):
    rows = services.audit.list_logs(director_user)
    actions = {r.action for r in rows}
    assert {"LOGIN", "PAYMENT_CREATE", "RECEIPT_CREATE", "STUDENT_CREATE", "ENROLLMENT_CREATE"} <= actions
    assert all(r.username for r in rows)
    payments = services.audit.list_logs(admin, action="PAYMENT_CREATE")
    assert len(payments) == 4 and payments[0].action_label == "Paiement"
    with pytest.raises(PermissionDeniedError):
        services.audit.list_logs(cashier_user)


# ----------------------------------------------------------------- paramètres
def test_school_info_and_logo(services, admin, tmp_path, app_settings):
    from PIL import Image

    logo = tmp_path / "logo_source.png"
    Image.new("RGB", (40, 40), "blue").save(logo)
    info = services.app_settings.update_school_info(
        admin, "Lycée de Tokoin", "BP 123 Lomé", "22 21 00 00", "contact@lycee.tg", logo_source=logo
    )
    assert info.name == "Lycée de Tokoin"
    assert info.logo_path == app_settings.data_dir / "logo.png"
    with pytest.raises(ValidationError):
        services.app_settings.update_school_info(admin, "", "", "", "")


def test_payment_methods_management(services, admin):
    method = services.app_settings.add_payment_method(admin, "Wave")
    assert "Wave" in [m.name for m in services.app_settings.list_payment_methods()]
    with pytest.raises(ValidationError):
        services.app_settings.add_payment_method(admin, "wave")
    services.app_settings.set_payment_method_active(admin, method.id, False)
    assert "Wave" not in [m.name for m in services.app_settings.list_payment_methods()]
