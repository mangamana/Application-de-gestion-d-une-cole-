"""Tests de l'interface (Qt offscreen) : écrans, permissions et parcours complets."""

from __future__ import annotations

from datetime import date

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPushButton

from app.config.constants import ROLE_CASHIER, ROLE_DIRECTOR
from app.services.payment_service import PaymentInput
from app.services.system_service import get_database_overview
from app.views import payment_window, ui_helpers
from app.views.main_window import NAVIGATION, MainWindow


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def messages(monkeypatch):
    """Remplace les boîtes de message bloquantes et enregistre leur contenu."""
    seen: list[tuple[str, str]] = []

    def record(kind):
        def _show(_parent, title, text, *args, **kwargs):
            seen.append((kind, f"{title}: {text}"))
            return QMessageBox.StandardButton.Ok
        return _show

    monkeypatch.setattr(QMessageBox, "warning", record("warning"))
    monkeypatch.setattr(QMessageBox, "critical", record("critical"))
    monkeypatch.setattr(QMessageBox, "information", record("information"))
    return seen


@pytest.fixture
def paid(services, admin, enrolled):
    services.payments.record_payment(admin, PaymentInput(enrolled["enrollment"].id, 50_000, "Espèces", "Paul Doe"))
    return enrolled


def _user(services, admin, username, role):
    from app.services.permissions import CurrentUser

    row = services.users.create_user(admin, username, username.title(), role, "motdepasse1")
    return CurrentUser(row.id, row.username, row.full_name, row.role)


# ----------------------------------------------------------------- écrans et permissions
def test_every_page_builds_for_admin(qapp, services, admin, paid, messages):
    window = MainWindow(services, admin)
    assert [e.key for e in window.entries] == [e.key for e in NAVIGATION]
    for entry in window.entries:
        window.navigate(entry.key)
        assert window.stack.currentWidget() is window.pages[entry.key]
    assert not [m for m in messages if m[0] == "critical"], messages
    window.close()


def test_navigation_depends_on_role(qapp, services, admin, paid, messages):
    cashier = _user(services, admin, "caisse", ROLE_CASHIER)
    director = _user(services, admin, "direction", ROLE_DIRECTOR)
    cashier_keys = {e.key for e in MainWindow(services, cashier).entries}
    director_keys = {e.key for e in MainWindow(services, director).entries}
    assert {"payments", "students", "unpaid"} <= cashier_keys
    assert "reports" in cashier_keys  # comptable : rapports financiers
    assert not {"users", "system", "settings", "school"} & cashier_keys
    assert {"reports", "system"} <= director_keys
    assert "users" not in director_keys

    window = MainWindow(services, director)
    for key in director_keys:
        window.navigate(key)
    buttons = [b.text() for b in window.pages["payments"].findChildren(QPushButton)]
    assert "Nouveau paiement" not in buttons
    assert not [m for m in messages if m[0] in ("critical", "warning")], messages


def test_dashboard_reflects_database(qapp, services, admin, paid):
    window = MainWindow(services, admin)
    dashboard = window.pages["dashboard"]
    assert dashboard.cards["enrolled"].value() == "1"
    assert dashboard.cards["partial"].value() == "1"
    assert dashboard.cards["collected"].value() == "50 000 FCFA"
    assert dashboard.cards["remaining"].value() == "100 000 FCFA"


# ----------------------------------------------------------------- parcours paiement complet
def test_payment_dialog_full_flow(qapp, services, admin, enrolled, messages, monkeypatch):
    cashier = _user(services, admin, "caisse", ROLE_CASHIER)
    monkeypatch.setattr(payment_window, "confirm", lambda *a, **k: True)
    previews = []
    monkeypatch.setattr(payment_window.ReceiptPreviewDialog, "exec",
                        lambda self: previews.append(self.pdf_path) or QDialog.DialogCode.Accepted)

    dialog = payment_window.PaymentDialog(services, cashier, student_id=enrolled["student"].id)
    assert dialog.remaining_label.text() == "150 000 FCFA"
    assert dialog.payer_name.text() == "Paul Doe"  # prérempli avec le parent

    dialog.amount.setText("200000")
    assert not dialog.validate_button.isEnabled()
    assert "supérieur au reste" in dialog.amount_error.text()

    dialog.amount.setText("60 000")
    assert dialog.validate_button.isEnabled()
    dialog.payer_name.setText("Marie Doe")
    dialog.payer_pad.resize(400, 150)
    dialog.agent_pad.resize(400, 150)
    dialog.payer_pad.add_stroke([(20, 100), (80, 40), (150, 110), (260, 50)])
    dialog.agent_pad.add_stroke([(30, 90), (120, 60), (300, 95)])
    dialog.submit()

    result = dialog.result_data
    assert result is not None, messages
    assert result.receipt_number.startswith("REC-")
    assert result.balance.paid == 60_000 and result.balance.remaining == 90_000
    assert previews == [result.pdf_path]
    assert result.pdf_path.read_bytes().count(b"/Subtype /Image") >= 2
    data = services.receipts.get_receipt_data(result.receipt_id)
    assert data.payer_name == "Marie Doe" and data.agent_name == "Caisse"
    assert data.payer_signature and data.agent_signature

    # Historique, solde et tableau de bord à jour.
    assert [p.amount for p in services.payments.list_payments(enrollment_id=enrolled["enrollment"].id)] == [60_000]
    assert services.reports.dashboard().total_collected == 60_000


def test_payment_refused_without_fee(qapp, services, admin, setup, messages):
    from app.services.student_service import StudentData

    klass = services.school.create_class(admin, "6e A", "6e")
    s = services.students.create_student(admin, StudentData("X1", "Sans", "Frais"))
    services.enrollments.enroll(admin, s.id, klass.id, setup["year"].id)
    dialog = payment_window.PaymentDialog(services, admin, student_id=s.id)
    dialog.amount.setText("1000")
    assert not dialog.validate_button.isEnabled()
    assert "Aucun prix" in dialog.amount_error.text()


def test_signature_pad(qapp):
    from app.widgets.signature_pad import SignaturePad

    pad = SignaturePad()
    pad.resize(300, 120)
    assert pad.is_empty() and pad.to_png_bytes() is None
    pad.add_stroke([(10, 10), (100, 80)])
    png = pad.to_png_bytes()
    assert png.startswith(b"\x89PNG")
    pad.clear()
    assert pad.is_empty()


# ----------------------------------------------------------------- autres parcours
def test_login_dialog(qapp, services, messages):
    from app.views.login_window import LoginDialog

    dialog = LoginDialog(services)
    dialog.username.setText("admin")
    dialog.password.setText("mauvais")
    dialog.submit()
    assert dialog.current_user is None and "incorrect" in dialog.error.text()
    dialog.password.setText("admin123")
    dialog.submit()
    assert dialog.current_user.username == "admin"


def test_student_form_creates_and_enrolls(qapp, services, admin, setup, messages):
    from app.widgets.student_form import StudentFormDialog

    dialog = StudentFormDialog(services, admin)
    assert dialog.matricule.text() == "ELV-2026-0001"
    dialog.last_name.setText("Kodjo")
    dialog.first_name.setText("Awa")
    dialog.guardian_phone.setText("90 11 22 33")
    ui_helpers.select_combo_value(dialog.class_combo, setup["c4"].id)
    dialog.save()
    assert dialog.saved_student_id, messages
    row = services.students.search("kodjo")[0]
    assert row.class_name == "4e A" and row.guardian_phone == "90112233"


def test_student_form_shows_validation_error(qapp, services, admin, messages):
    from app.widgets.student_form import StudentFormDialog

    dialog = StudentFormDialog(services, admin)
    dialog.last_name.setText("")
    dialog.save()
    assert dialog.saved_student_id is None
    assert messages and "obligatoire" in messages[-1][1]


def test_student_details_dialog(qapp, services, admin, paid, messages):
    from app.views.student_details_window import StudentDetailsDialog

    dialog = StudentDetailsDialog(services, admin, paid["student"].id)
    assert dialog.title.text() == "DOE Jean"
    assert dialog.remaining.text() == "100 000 FCFA"
    assert dialog.status.text() == "PARTIELLE"
    assert dialog.payments_table.row_count() == 1
    assert dialog.receipts_table.row_count() == 1
    assert not messages


def test_import_tab_preview(qapp, services, admin, setup, tmp_path, messages):
    from app.views.import_export_window import ImportExportPage

    services.school.create_class(admin, "CP2", "CP2")
    path = services.imports.write_template(tmp_path / "modele.xlsx")
    page = ImportExportPage(services, admin)
    page.refresh()
    page.import_tab.load(path)
    assert page.import_tab.import_button.isEnabled()
    assert page.import_tab.new_table.row_count() == 1
    assert "1 lignes trouvées" in page.import_tab.summary.text()


def test_overview_counts(database, services, admin, paid):
    overview = get_database_overview(database)
    assert (overview.students, overview.enrollments, overview.payments, overview.receipts) == (1, 1, 1, 1)
    assert overview.active_school_year == "2026-2027"
    assert date.today()


def test_tuition_page_per_level(qapp, services, admin, messages, monkeypatch):
    from datetime import date as _date

    from app.views import tuition_window

    year = services.school.create_year(admin, "2026-2027", _date(2026, 9, 1), _date(2027, 7, 31), make_active=True)
    for level in ("Seconde", "Première", "Terminale"):
        for series in ("A4", "C", "D"):
            services.school.create_class(admin, f"{level} {series}", level, series)
    page = tuition_window.TuitionPage(services, admin)
    page.refresh()
    assert len(page.fields) == 9 and set(page.level_inputs) == {"Seconde", "Première", "Terminale"}
    assert not page.save_button.isEnabled()
    assert "0 / 9" in page.summary.text()

    page.level_inputs["Seconde"].setText("175 000")
    page.apply_to_level("Seconde")
    page.level_inputs["Terminale"].setText("200000")
    page.apply_to_level("Terminale")
    terminale_c = next(f for f in page.fields.values() if f.fee.class_name == "Terminale C")
    terminale_c.edit.setText("210000")  # série au prix différent
    assert page.save_button.isEnabled() and "6 modification(s)" in page.summary.text()

    page.save()
    fees = {f.class_name: f.amount for f in services.tuition.list_fees(year.id)}
    assert fees["Seconde A4"] == fees["Seconde D"] == 175_000
    assert fees["Terminale A4"] == 200_000 and fees["Terminale C"] == 210_000
    assert fees["Première C"] is None
    assert "6 / 9" in page.summary.text() and not page.save_button.isEnabled()
    assert any("6 prix enregistré" in m[1] for m in messages)
