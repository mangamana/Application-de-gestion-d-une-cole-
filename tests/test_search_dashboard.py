"""Phases 13 et 17 : tableau de bord enrichi, recherche globale (droits respectés)."""

from __future__ import annotations

from datetime import date

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from app.config.constants import ROLE_TEACHER
from app.services.library_service import BookData
from app.services.payment_service import PaymentInput
from app.services.teacher_service import TeacherData


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def data(services, admin, enrolled):
    result = services.payments.record_payment(admin, PaymentInput(enrolled["enrollment"].id, 50_000, "Espèces",
                                                                  "Paul Doe", reference="TX-77"))
    teacher = services.teachers.create(admin, TeacherData("ENS-1", "Agbeko", "Komla", phone="90112233"))
    book = services.library.save_book(admin, BookData("LIV-0001", "Le Petit Prince", "Saint-Exupéry"))
    return dict(receipt=result.receipt_number, receipt_id=result.receipt_id, teacher=teacher.id, book=book,
                **enrolled)


def kinds(hits):
    return {h.kind for h in hits}


def test_search_finds_every_kind(services, admin, data):
    s = services.search
    assert any(h.kind == "Élève" and "ELV-001" in h.label for h in s.search(admin, "doe"))
    assert any(h.kind == "Classe" and h.label == "4e A" for h in s.search(admin, "4e"))
    assert any(h.kind == "Enseignant" for h in s.search(admin, "agbeko"))
    assert any(h.kind == "Reçu" and h.label == data["receipt"] for h in s.search(admin, data["receipt"]))
    assert any(h.kind == "Reçu" for h in s.search(admin, "TX-77"))
    assert any(h.kind == "Livre" for h in s.search(admin, "petit prince"))
    assert any(h.kind == "Paiement" for h in s.search(admin, "50 000"))
    assert s.search(admin, "d") == []


def test_search_respects_permissions(services, admin, data, cashier_user):
    services.users.create_user(admin, "prof", "Prof", ROLE_TEACHER, "motdepasse1")
    teacher = services.auth.authenticate("prof", "motdepasse1")
    assert "Reçu" not in kinds(services.search.search(teacher, data["receipt"]))
    assert "Livre" not in kinds(services.search.search(teacher, "petit"))
    assert "Enseignant" not in kinds(services.search.search(cashier_user, "agbeko"))
    assert "Reçu" in kinds(services.search.search(cashier_user, data["receipt"]))


def test_global_search_dialog_opens_results(qapp, services, admin, data, monkeypatch):
    from app.views import global_search

    opened = []
    monkeypatch.setattr(global_search, "open_hit", lambda s, u, hit, p: opened.append(hit.kind))
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(a[2]))
    dialog = global_search.GlobalSearchDialog(services, admin, "doe")
    assert dialog.table.row_count() >= 1
    dialog.open_selected()
    assert opened == ["Élève"]


def test_open_hit_for_each_kind(qapp, services, admin, data, monkeypatch):
    from app.services.search_service import SearchHit
    from app.views.global_search import open_hit

    monkeypatch.setattr(QDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    for hit in (SearchHit("Élève", data["student"].id, "", ""), SearchHit("Classe", data["c4"].id, "", ""),
                SearchHit("Enseignant", data["teacher"], "", ""), SearchHit("Reçu", data["receipt_id"], "", ""),
                SearchHit("Livre", data["book"], "", "")):
        open_hit(services, admin, hit, None)


def test_dashboard_school_cards_and_charts(qapp, services, admin, data):
    from app.views.dashboard_window import DashboardPage

    services.attendance.record(admin, data["enrollment"].id, "absence", date(2026, 9, 15))
    page = DashboardPage(services, admin)
    page.refresh()
    values = {key: page.cards[key].value() for key in ("students", "classes", "teachers", "absences", "lates")}
    assert values == {"students": "1", "classes": "2", "teachers": "1", "absences": "1", "lates": "0"}
    assert services.reports.students_per_class(data["year"].id) == [("4e A", 1)]
    assert page.students_chart.chart() is not None and page.attendance_chart.chart() is not None
