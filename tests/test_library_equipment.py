"""Phases 10 et 11 : bibliothèque (livres, emprunts, retards) et matériel (stock, mouvements)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from app.config.constants import ROLE_DIRECTOR, ROLE_SECRETARY
from app.exceptions import BusinessRuleError, NotFoundError, PermissionDeniedError, ValidationError
from app.services.equipment_service import EquipmentData
from app.services.library_service import BookData
from app.services.student_service import StudentData

TODAY = date.today()


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def messages(monkeypatch):
    seen = []
    for kind in ("warning", "critical", "information"):
        monkeypatch.setattr(QMessageBox, kind,
                            lambda _p, title, text, *a, k=kind, **kw: seen.append((k, f"{title}: {text}"))
                            or QMessageBox.StandardButton.Ok)
    return seen


@pytest.fixture
def students(services, admin):
    return [services.students.create_student(admin, StudentData(m, n, "X")).id for m, n in (("S1", "Abalo"),
                                                                                           ("S2", "Bawa"))]


@pytest.fixture
def book(services, admin):
    category = services.library.save_category(admin, "Romans africains")
    return services.library.save_book(admin, BookData(services.library.suggest_code(), "Une si longue lettre",
                                                      "Mariama Bâ", "NEA", 1979, None, category, 2, "Étagère A"))


def _user(services, admin, username, role):
    services.users.create_user(admin, username, username.title(), role, "motdepasse1")
    return services.auth.authenticate(username, "motdepasse1")


# ----------------------------------------------------------------- bibliothèque
def test_book_catalogue(services, admin, book):
    [row] = services.library.list_books()
    assert (row.code, row.copies, row.available, row.status, row.category) == (
        "LIV-0001", 2, 2, "Disponible", "Romans africains")
    assert services.library.suggest_code() == "LIV-0002"
    assert services.library.list_books("mariama")[0].id == book
    with pytest.raises(ValidationError, match="déjà utilisé"):
        services.library.save_book(admin, BookData("liv-0001", "Autre"))
    with pytest.raises(ValidationError, match="Année"):
        services.library.save_book(admin, BookData("LIV-9", "Futur", publication_year=3000))


def test_loans_availability_and_returns(services, admin, book, students):
    s1, s2 = students
    first = services.library.borrow(admin, book, s1)
    with pytest.raises(BusinessRuleError, match="déjà emprunté"):
        services.library.borrow(admin, book, s1)
    services.library.borrow(admin, book, s2)
    assert services.library.get_book(book).available == 0
    third = services.students.create_student(admin, StudentData("S3", "Dossou", "Esi")).id
    with pytest.raises(BusinessRuleError, match="Aucun exemplaire"):
        services.library.borrow(admin, book, third)
    assert services.library.list_books(available_only=True) == []
    with pytest.raises(BusinessRuleError, match="prêtés"):
        services.library.save_book(admin, BookData("LIV-0001", "Une si longue lettre", copies=1), book)
    services.library.return_book(admin, first)
    with pytest.raises(BusinessRuleError, match="déjà été rendu"):
        services.library.return_book(admin, first)
    assert services.library.get_book(book).available == 1
    loans = services.library.list_loans(admin, book_id=book)
    assert sorted(loan.status() for loan in loans) == ["Emprunté", "Rendu"]
    assert loans[0].due_date == TODAY + timedelta(days=14)


def test_overdue_loans(services, admin, book, students):
    services.library.borrow(admin, book, students[0], TODAY - timedelta(days=20), TODAY - timedelta(days=6))
    [loan] = services.library.list_loans(admin, status="En retard")
    assert loan.status() == "En retard" and loan.days_late() == 6
    stats = services.library.stats()
    assert (stats.titles, stats.copies, stats.on_loan, stats.overdue, stats.available) == (1, 2, 1, 1, 1)
    services.library.return_book(admin, loan.id)
    assert services.library.list_loans(admin, status="En retard") == []
    assert services.library.list_loans(admin, status="Rendu")[0].days_late() == 6


def test_book_retire_and_delete_rules(services, admin, book, students):
    services.library.borrow(admin, book, students[0])
    with pytest.raises(BusinessRuleError, match="historique"):
        services.library.delete_book(admin, book)
    services.library.set_book_active(admin, book, False)
    with pytest.raises(BusinessRuleError, match="retiré"):
        services.library.borrow(admin, book, students[1])
    assert services.library.list_books() == []
    other = services.library.save_book(admin, BookData("LIV-0002", "Sans emprunt"))
    services.library.delete_book(admin, other)
    with pytest.raises(NotFoundError):
        services.library.get_book(other)


def test_library_categories(services, admin, book):
    cat = services.library.list_categories()[0][0]
    with pytest.raises(ValidationError, match="existe déjà"):
        services.library.save_category(admin, "romans africains")
    services.library.delete_category(admin, cat)
    assert services.library.get_book(book).category is None


def test_library_permissions(services, admin, book, students, cashier_user):
    with pytest.raises(PermissionDeniedError):
        services.library.borrow(cashier_user, book, students[0])
    with pytest.raises(PermissionDeniedError):
        services.library.list_loans(cashier_user)
    director = _user(services, admin, "directeur2", ROLE_DIRECTOR)
    services.library.list_loans(director)  # consultation
    with pytest.raises(PermissionDeniedError):
        services.library.borrow(director, book, students[0])
    secretary = _user(services, admin, "secretaire", ROLE_SECRETARY)
    services.library.borrow(secretary, book, students[0])


# ----------------------------------------------------------------- matériel
@pytest.fixture
def item(services, admin):
    category = services.equipment.save_category(admin, "Mobilier")
    return services.equipment.save_item(admin, EquipmentData(services.equipment.suggest_code(), "Tables-bancs",
                                                             category, "new", "Magasin", "M. Koffi"), None, 40)


def test_equipment_item_and_initial_stock(services, admin, item):
    row = services.equipment.get_item(item)
    assert (row.code, row.quantity, row.condition_label, row.category) == ("MAT-0001", 40, "Neuf", "Mobilier")
    [movement] = services.equipment.list_movements(admin, item_id=item)
    assert (movement.type_label, movement.quantity, movement.reason) == ("Entrée", 40, "Stock initial")
    with pytest.raises(ValidationError, match="déjà utilisé"):
        services.equipment.save_item(admin, EquipmentData("mat-0001", "Doublon"))
    with pytest.raises(ValidationError, match="État"):
        services.equipment.save_item(admin, EquipmentData("MAT-9", "Bancs", condition="cassé"))


def test_equipment_movements_update_stock(services, admin, item):
    services.equipment.record_movement(admin, item, "out", 15, reason="Classe de 6ème A", person="M. Agbeko")
    services.equipment.record_movement(admin, item, "in", 5, reason="Don")
    assert services.equipment.get_item(item).quantity == 30
    with pytest.raises(BusinessRuleError, match="Stock insuffisant"):
        services.equipment.record_movement(admin, item, "out", 31)
    with pytest.raises(ValidationError):
        services.equipment.record_movement(admin, item, "out", 0)
    with pytest.raises(ValidationError, match="futur"):
        services.equipment.record_movement(admin, item, "in", 1, TODAY + timedelta(days=1))
    # Du plus récent au plus ancien : don (+5), sortie (-15), stock initial (+40).
    assert [(m.type_label, m.quantity) for m in services.equipment.list_movements(admin, item_id=item)] == [
        ("Entrée", 5), ("Sortie", 15), ("Entrée", 40)]
    assert len(services.equipment.list_movements(admin, movement_type="out")) == 1


def test_equipment_condition_stats_and_rules(services, admin, item):
    services.equipment.save_item(admin, EquipmentData("MAT-0001", "Tables-bancs", None, "damaged"), item)
    stats = services.equipment.stats()
    assert stats["items"] == 1 and stats["quantity"] == 40 and stats["damaged"] == 40
    assert [r.id for r in services.equipment.list_items(condition="damaged")] == [item]
    with pytest.raises(BusinessRuleError, match="archivez"):
        services.equipment.delete_item(admin, item)
    services.equipment.set_item_active(admin, item, False)
    assert services.equipment.list_items() == []
    empty = services.equipment.save_item(admin, EquipmentData("MAT-0002", "Craies"))
    services.equipment.delete_item(admin, empty)


def test_equipment_permissions(services, admin, item, cashier_user):
    with pytest.raises(PermissionDeniedError):
        services.equipment.record_movement(cashier_user, item, "in", 1)
    with pytest.raises(PermissionDeniedError):
        services.equipment.list_movements(cashier_user)


# ----------------------------------------------------------------- écrans
def test_library_page(qapp, services, admin, book, students, messages, monkeypatch):
    from app.views import library_window

    page = library_window.LibraryPage(services, admin)
    page.refresh()
    assert page.books.table.row_count() == 1 and page.cards["copies"].value() == "2"
    dialog = library_window.LoanDialog(services, admin)
    dialog._student_id = students[0]
    dialog.save()
    assert dialog.result() == QDialog.DialogCode.Accepted, messages
    page.tabs.setCurrentWidget(page.loans)
    page.refresh()
    assert page.loans.table.row_count() == 1 and page.cards["on_loan"].value() == "1"
    monkeypatch.setattr(library_window, "confirm", lambda *a, **k: True)
    page.loans.table.select_first()
    page.loans.give_back()
    assert page.cards["on_loan"].value() == "0"
    assert page.books.export("xlsx").exists()
    assert not [m for m in messages if m[0] == "critical"], messages


def test_equipment_page(qapp, services, admin, item, messages):
    from app.views import equipment_window

    page = equipment_window.EquipmentPage(services, admin)
    page.refresh()
    assert page.inventory.table.row_count() == 1 and page.cards["quantity"].value() == "40"
    row = services.equipment.get_item(item)
    dialog = equipment_window.MovementDialog(services, admin, row, "out")
    dialog.quantity.setValue(50)
    dialog.save()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert any("Stock insuffisant" in m[1] for m in messages)
    dialog.quantity.setValue(10)
    dialog.save()
    assert dialog.result() == QDialog.DialogCode.Accepted
    page.refresh()
    assert page.cards["quantity"].value() == "30"
    page.tabs.setCurrentWidget(page.movements)
    page.refresh()
    assert page.movements.table.row_count() == 2
    assert page.movements.export("csv").exists()
