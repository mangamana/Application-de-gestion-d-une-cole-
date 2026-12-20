"""Phase 9 : rapports financiers (filtre par élève, par mode, par élève, exports Excel / CSV / PDF)."""

from __future__ import annotations

from datetime import date

import pytest
from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication, QMessageBox

from app.services.payment_service import PaymentInput
from app.services.report_service import ReportFilters
from app.services.student_service import StudentData


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def school(services, admin, setup):
    """Doe : 100 000 payés (Espèces + TMoney) ; Amah : 25 000 (Flooz) ; Zoro : rien."""
    year = setup["year"].id
    ids = {}
    for mat, last in (("D1", "Doe"), ("A1", "Amah"), ("Z1", "Zoro")):
        s = services.students.create_student(admin, StudentData(mat, last, "X"))
        ids[mat] = (s.id, services.enrollments.enroll(admin, s.id, setup["c4"].id, year).id)
    pay = lambda mat, amount, method, day: services.payments.record_payment(  # noqa: E731
        admin, PaymentInput(ids[mat][1], amount, method, "Parent", payment_date=day))
    pay("D1", 60_000, "Espèces", date(2026, 9, 10))
    pay("D1", 40_000, "TMoney", date(2026, 9, 20))
    pay("A1", 25_000, "Flooz", date(2026, 9, 21))
    return {"year": year, "ids": ids}


def test_global_report_figures(services, school):
    r = services.reports.build_report(ReportFilters(year_id=school["year"]))
    assert (r.total_due, r.total_collected, r.total_remaining) == (450_000, 125_000, 325_000)
    assert r.payments_count == 3 and r.payers_count == 2
    assert r.status_counts == {"NON PAYÉE": 1, "PARTIELLE": 2, "PAYÉE": 0}
    assert [(m, n, a) for m, n, a in r.by_method] == [("Espèces", 1, 60_000), ("TMoney", 1, 40_000),
                                                      ("Flooz", 1, 25_000)]
    assert [b.matricule for b in r.by_student] == ["Z1", "A1", "D1"]  # du plus gros reste au plus petit


def test_report_for_one_student(services, school):
    student_id = school["ids"]["D1"][0]
    r = services.reports.build_report(ReportFilters(year_id=school["year"], student_id=student_id))
    assert r.student_name == "DOE X"
    assert (r.total_collected, r.payments_count, r.total_due, r.total_remaining) == (100_000, 2, 150_000, 50_000)
    assert [b.matricule for b in r.by_student] == ["D1"]


def test_report_by_period_and_method(services, school):
    r = services.reports.build_report(ReportFilters(year_id=school["year"], date_from=date(2026, 9, 15),
                                                    payment_method="TMoney"))
    assert r.total_collected == 40_000 and r.payments_count == 1


def test_report_exports_in_three_formats(services, admin, school):
    r = services.reports.build_report(ReportFilters(year_id=school["year"], student_id=school["ids"]["A1"][0]))
    xlsx = services.exports.export_report(admin, r, "xlsx")
    assert "Par eleve" in load_workbook(xlsx).sheetnames
    synthese = [row for row in load_workbook(xlsx)["Synthese"].iter_rows(values_only=True)]
    assert ("Total des frais attendus", "150 000 FCFA") in synthese
    lines = services.exports.export_report(admin, r, "csv").read_text(encoding="utf-8-sig").splitlines()
    assert lines[0].startswith("Matricule;Élève;Classe") and lines[1].startswith("A1;AMAH X")
    assert services.exports.export_report(admin, r, "pdf").read_bytes().startswith(b"%PDF")


def test_reports_page_with_student_filter(qapp, services, admin, school, monkeypatch):
    from app.views.reports_window import ReportsPage

    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(f"erreur : {a[2]}"))
    page = ReportsPage(services, admin)
    page.refresh()
    money = lambda key: page.cards[key].value().replace(chr(0x202F), " ")  # noqa: E731 (espace fine)
    assert money("due") == "450 000 FCFA"
    assert page.students_table.row_count() == 3
    page.student_id = school["ids"]["D1"][0]
    page.generate()
    assert page.students_table.row_count() == 1 and money("collected") == "100 000 FCFA"
    assert page.export("csv").exists()
