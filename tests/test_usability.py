"""Améliorations d'usage : mise en route, aide, confirmations, menu utilisateur, messages d'aide."""

from __future__ import annotations

import logging
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QComboBox, QMessageBox

from app.exceptions import ValidationError
from app.services.equipment_service import EquipmentData
from app.services.library_service import BookData
from app.services.teacher_service import TeacherData


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def no_dialogs(monkeypatch):
    for kind in ("warning", "critical", "information"):
        monkeypatch.setattr(QMessageBox, kind, lambda *a, **k: QMessageBox.StandardButton.Ok)


def steps(services):
    return {s.key: s.done for s in services.setup.checklist()}


def test_setup_checklist_follows_configuration(services, admin, setup):
    state = steps(services)
    assert state["year"] and state["classes"] and state["fees"]
    assert not state["school"] and not state["teachers"] and not state["subjects"] and not state["students"]
    services.app_settings.update_school_info(admin, "Lycée de Kpalimé", "", "", "")
    teacher = services.teachers.create(admin, TeacherData("ENS-1", "Agbeko", "Komla"))
    math = services.subjects.create_subject(admin, "MATH", "Maths")
    services.subjects.set_assignment(admin, setup["year"].id, setup["c4"].id, math.id, teacher.id, 4)
    state = steps(services)
    assert state["school"] and state["teachers"] and state["subjects"]
    assert not state["class_teachers"]  # une autre classe n'a pas encore d'enseignant
    for klass in services.school.list_classes():
        if klass.head_teacher_id is None:
            services.school.move_teacher(admin, teacher.id, None, klass.id)
    assert steps(services)["class_teachers"]


def test_dashboard_checklist_opens_the_right_page(qapp, services, admin, setup, no_dialogs):
    from app.views.main_window import MainWindow

    window = MainWindow(services, admin, start_key="dashboard")
    checklist = window.pages["dashboard"].checklist
    assert not checklist.isHidden() and "étape(s) sur 10" in checklist.title()
    window.pages["dashboard"].navigate_requested.emit("teachers")
    assert window.current_key == "teachers"
    window.close()


def test_checklist_is_hidden_for_non_admin(qapp, services, admin, cashier_user, no_dialogs):
    from app.views.dashboard_window import DashboardPage

    page = DashboardPage(services, cashier_user)
    page.refresh()
    assert page.checklist.isHidden()


def test_help_dialog_lists_topics(qapp):
    from app.views.help_dialog import SECTIONS, HelpDialog

    dialog = HelpDialog()
    assert dialog.topics.count() == len(SECTIONS) >= 6
    dialog.topics.setCurrentRow(2)
    assert "paiement" in dialog.text.toPlainText().lower()


def test_user_menu_holds_theme_and_password(qapp, services, admin):
    from app.views.main_window import MainWindow

    window = MainWindow(services, admin)
    texts = [a.text() for a in window.user_button.menu().actions()]
    assert texts == ["Mode sombre", "Changer mon mot de passe"]
    assert window.user_button.text() == "Administrateur"  # nom et rôle identiques : affichés une fois
    window.close()


@pytest.mark.parametrize("answer, expected_active", [(False, True), (True, False)])
def test_retiring_a_book_asks_first(qapp, services, admin, monkeypatch, no_dialogs, answer, expected_active):
    from app.views import library_window

    book = services.library.save_book(admin, BookData("LIV-0001", "Livre"))
    monkeypatch.setattr(library_window, "confirm", lambda *a, **k: answer)
    page = library_window.LibraryPage(services, admin)
    page.refresh()
    page.books.table.select_first()
    page.books.toggle()
    assert services.library.get_book(book).is_active is expected_active


def test_archiving_equipment_asks_first(qapp, services, admin, monkeypatch, no_dialogs):
    from app.views import equipment_window

    item = services.equipment.save_item(admin, EquipmentData("MAT-1", "Bancs"))
    asked = []
    monkeypatch.setattr(equipment_window, "confirm", lambda *a, **k: asked.append(a[2]) or False)
    page = equipment_window.EquipmentPage(services, admin)
    page.refresh()
    page.inventory.table.select_first()
    page.inventory.toggle()
    assert asked and "Archiver" in asked[0]
    assert services.equipment.get_item(item).is_active


def test_grade_entry_explains_missing_subjects(qapp, services, admin, setup, no_dialogs):
    from app.views.grades_window import EntryTab

    tab = EntryTab(services, admin)
    tab.refresh()
    assert not tab.empty_banner.isHidden()
    assert "Matières & coefficients" in tab.empty_banner.text()


def test_combos_are_wide_enough_to_read(qapp, services, admin, setup):
    from app.views.main_window import MainWindow

    window = MainWindow(services, admin, start_key="payments")
    for combo in window.pages["payments"].findChildren(QComboBox):
        if combo.count() and not combo.isEditable():
            widest = max(combo.fontMetrics().horizontalAdvance(combo.itemText(i)) for i in range(combo.count()))
            assert combo.minimumWidth() >= min(widest + 40, 300), combo.currentText()
    window.close()


def test_expected_refusals_are_logged_on_one_line(services, admin, setup, caplog):
    with caplog.at_level(logging.INFO), pytest.raises(ValidationError):
        services.school.create_class(admin, "4e A", "4e")  # classe déjà existante
    refusals = [r for r in caplog.records if "refusée" in r.getMessage()]
    assert refusals and all(r.exc_info is None for r in refusals)


# ----------------------------------------------------------------- demandes du 31/10/2026
def _buttons(widget):
    from PySide6.QtWidgets import QPushButton

    return {b.text().strip(): b for b in widget.findChildren(QPushButton)}


def test_receipts_page_has_refresh_instead_of_regenerate(qapp, services, admin, no_dialogs):
    from app.views.main_window import MainWindow

    window = MainWindow(services, admin, start_key="receipts")
    buttons = _buttons(window.pages["receipts"])
    assert "Actualiser la page" in buttons and "Régénérer le PDF" not in buttons
    services.school.create_year(admin, "2031-2032", date(2031, 9, 1), date(2032, 7, 31))
    buttons["Actualiser la page"].click()
    combo = window.pages["receipts"].year_combo
    assert any("2031-2032" in combo.itemText(i) for i in range(combo.count()))  # nouvelle année visible
    assert "actualisée" in window.statusBar().currentMessage()
    window.close()


def test_every_page_can_be_refreshed_with_feedback(qapp, services, admin, setup, no_dialogs):
    from app.views.main_window import MainWindow

    window = MainWindow(services, admin, start_key="school")
    assert "Actualiser" in _buttons(window.pages["school"])
    page = window.pages["school"]
    page.tabs.setCurrentWidget(page.classes_tab)
    services.school.create_class(admin, "Terminale Z", "Terminale")  # créée ailleurs, après l'ouverture
    _buttons(page)["Actualiser"].click()
    names = [page.classes_tab.table._model.row_values(r)[0] for r in range(page.classes_tab.table.row_count())]
    assert "Terminale Z" in names
    for entry in window.entries:
        window.navigate(entry.key)
        window.refresh_from_user()
        assert window.statusBar().currentMessage().startswith(f"✓ {entry.label} actualisé"), entry.key
    window.close()


def test_saving_an_export_moves_or_discards_the_file(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    from app.views import ui_helpers

    created = tmp_path / "exports" / "rapport_2026_2027_2026-10-31_10-00-00.xlsx"
    created.parent.mkdir()
    created.write_bytes(b"x")
    chosen = tmp_path / "Bureau" / "mon rapport"
    chosen.parent.mkdir()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(chosen), "")))
    saved = ui_helpers.deliver_export(None, created)
    assert saved == chosen.with_suffix(".xlsx") and saved.exists() and not created.exists()

    created.write_bytes(b"y")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: ("", "")))
    assert ui_helpers.deliver_export(None, created) is None and not created.exists()  # annulé : rien ne traîne


def test_import_preview_numbers_students_from_one(qapp, services, admin, tmp_path, no_dialogs):
    from openpyxl import Workbook

    from app.views.import_export_window import ImportTab

    wb = Workbook()
    ws = wb.active
    ws.append(["matricule", "nom", "prenom"])
    ws.append(["N1", "Abalo", "Ama"])
    ws.append(["N2", "Bawa", "Kofi"])
    wb.save(tmp_path / "f.xlsx")
    tab = ImportTab(services, admin)
    tab.refresh()
    tab.load(tmp_path / "f.xlsx")
    model = tab.new_table.model()
    assert model.headerData(0, Qt.Orientation.Horizontal) == "N°"
    assert [tab.new_table._model.row_values(r)[0] for r in range(2)] == [1, 2]


def test_reports_buttons_are_explicit(qapp, services, admin, no_dialogs):
    from app.views.reports_window import ReportsPage

    names = set(_buttons(ReportsPage(services, admin)))
    assert "Afficher le rapport" in names and "Enregistrer le rapport (Excel, CSV, PDF)" in names
