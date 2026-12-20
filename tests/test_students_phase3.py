"""Élèves (phase 3) : doublons, adresse du parent, photo, suppression, fiche PDF, exports, import."""

from __future__ import annotations

from datetime import date
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook
from PIL import Image
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from app.config.constants import PHOTO_MAX_SIZE, ROLE_DIRECTOR
from app.exceptions import BusinessRuleError, PermissionDeniedError, PossibleDuplicateError, ValidationError
from app.models import LibraryBook, LibraryLoan, Student
from app.services.payment_service import PaymentInput
from app.services.student_service import StudentData, normalize_name, prepare_photo


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def messages(monkeypatch):
    seen: list[tuple[str, str]] = []

    def record(kind):
        def _show(_parent, title, text, *args, **kwargs):
            seen.append((kind, f"{title}: {text}"))
            return QMessageBox.StandardButton.Ok
        return _show

    for kind in ("warning", "critical", "information"):
        monkeypatch.setattr(QMessageBox, kind, record(kind))
    return seen


def make(services, admin, matricule, last="Kodjo", first="Awa", allow_duplicate=False, **extra):
    return services.students.create_student(
        admin, StudentData(matricule=matricule, last_name=last, first_name=first, **extra), allow_duplicate)


def image_file(path, size=(1600, 2000), fmt="PNG"):
    Image.new("RGB", size, (30, 90, 160)).save(path, fmt)
    return path


# ----------------------------------------------------------------- doublons
def test_normalize_name_ignores_accents_case_and_dashes():
    assert normalize_name("  KPODAR-Adjoa  ") == normalize_name("kpodar adjoa")
    assert normalize_name("Éléonore") == "eleonore"


def test_same_name_and_birth_date_is_a_possible_duplicate(services, admin):
    make(services, admin, "E1", birth_date=date(2012, 5, 14))
    with pytest.raises(PossibleDuplicateError) as error:
        make(services, admin, "E2", last="KODJO", first="awa", birth_date=date(2012, 5, 14))
    assert [d.matricule for d in error.value.duplicates] == ["E1"]
    assert "E1" in str(error.value) and "14/05/2012" in str(error.value)


def test_swapped_names_or_missing_birth_date_are_possible_duplicates(services, admin):
    make(services, admin, "E1", birth_date=date(2012, 5, 14))
    with pytest.raises(PossibleDuplicateError):
        make(services, admin, "E2", last="Awa", first="Kodjo")  # nom et prénom inversés
    with pytest.raises(PossibleDuplicateError):
        make(services, admin, "E3")  # date de naissance non renseignée


def test_homonyms_born_on_different_days_are_not_duplicates(services, admin):
    make(services, admin, "E1", birth_date=date(2012, 5, 14))
    other = make(services, admin, "E2", birth_date=date(2013, 1, 2))
    assert other.matricule == "E2"


def test_confirmed_duplicate_is_saved(services, admin):
    make(services, admin, "E1")
    assert make(services, admin, "E2", allow_duplicate=True).matricule == "E2"
    assert services.students.count_students() == 2


def test_update_checks_duplicates_only_when_identity_changes(services, admin):
    make(services, admin, "E1", birth_date=date(2012, 5, 14))
    other = make(services, admin, "E2", last="Mensah", first="Afi")
    with pytest.raises(PossibleDuplicateError):
        services.students.update_student(admin, other.id, StudentData("E2", "Kodjo", "Awa"))
    # Homonyme confirmé, puis simple changement de téléphone : plus de question.
    services.students.update_student(admin, other.id, StudentData("E2", "Kodjo", "Awa"), allow_duplicate=True)
    services.students.update_student(admin, other.id, StudentData("E2", "Kodjo", "Awa", phone="90112233"))
    assert services.students.get_student(other.id).phone == "90112233"


# ----------------------------------------------------------------- adresse du parent
def test_guardian_address_is_saved_and_validated(services, admin):
    s = make(services, admin, "E1", guardian_name="Paul", guardian_address="  Bè, Lomé  ")
    assert services.students.get_student(s.id).guardian_address == "Bè, Lomé"
    with pytest.raises(ValidationError):
        make(services, admin, "E2", last="Autre", guardian_address="x" * 256)


# ----------------------------------------------------------------- photo
def test_prepare_photo_resizes_and_converts_to_jpeg(tmp_path):
    data = prepare_photo(image_file(tmp_path / "grande.png"))
    with Image.open(BytesIO(data)) as img:
        assert img.format == "JPEG"
        assert img.width <= PHOTO_MAX_SIZE[0] and img.height <= PHOTO_MAX_SIZE[1]
        assert round(img.width / img.height, 1) == 0.8  # proportions conservées


def test_invalid_photos_are_rejected(tmp_path):
    with pytest.raises(ValidationError, match="Format"):
        prepare_photo(tmp_path / "photo.gif")
    with pytest.raises(ValidationError, match="introuvable"):
        prepare_photo(tmp_path / "absente.jpg")
    fake = tmp_path / "faux.jpg"
    fake.write_bytes(b"pas une image")
    with pytest.raises(ValidationError, match="lisible"):
        prepare_photo(fake)


def test_set_get_and_remove_photo(services, admin, tmp_path):
    s = make(services, admin, "E1")
    assert services.students.get_photo(s.id) is None
    photo = prepare_photo(image_file(tmp_path / "p.jpg", (400, 500), "JPEG"))
    services.students.set_photo(admin, s.id, photo)
    assert services.students.get_photo(s.id) == photo
    services.students.set_photo(admin, s.id, None)
    assert services.students.get_photo(s.id) is None
    actions = [r.action for r in services.audit.list_for_student(admin, s.id)]
    assert actions.count("STUDENT_PHOTO") == 2
    with pytest.raises(ValidationError):
        services.students.set_photo(admin, s.id, b"corrompu")


def test_photo_requires_edit_permission(services, admin, director_user, tmp_path):
    s = make(services, admin, "E1")
    with pytest.raises(PermissionDeniedError):
        services.students.set_photo(director_user, s.id, None)


# ----------------------------------------------------------------- suppression
def test_student_without_history_can_be_deleted(services, admin):
    s = make(services, admin, "E1")
    assert services.students.deletion_blockers(s.id) == []
    services.students.delete_student(admin, s.id)
    assert services.students.count_students(active_only=False) == 0
    logs = services.audit.list_logs(admin, action="STUDENT_DELETE")
    assert len(logs) == 1 and "E1" in logs[0].description


def test_student_with_enrollment_cannot_be_deleted(services, admin, enrolled):
    student_id = enrolled["student"].id
    assert services.students.deletion_blockers(student_id)
    with pytest.raises(BusinessRuleError, match="Désactivez-le"):
        services.students.delete_student(admin, student_id)
    assert services.students.get_student(student_id).matricule == "ELV-001"


def test_student_with_library_loan_cannot_be_deleted(services, admin, database):
    s = make(services, admin, "E1")
    with database.session_scope() as session:
        book = LibraryBook(code="L1", title="Livre", copies=1)
        session.add(book)
        session.flush()
        session.add(LibraryLoan(book_id=book.id, student_id=s.id, loan_date=date(2026, 10, 1),
                                due_date=date(2026, 10, 15)))
    with pytest.raises(BusinessRuleError, match="bibliothèque"):
        services.students.delete_student(admin, s.id)


def test_deletion_is_reserved_to_admin(services, admin, cashier_user):
    s = make(services, admin, "E1")
    with pytest.raises(PermissionDeniedError):
        services.students.delete_student(cashier_user, s.id)


# ----------------------------------------------------------------- historiques
def test_enrollment_history_with_balances(services, admin, enrolled):
    services.payments.record_payment(admin, PaymentInput(enrolled["enrollment"].id, 50_000, "Espèces", "Paul"))
    next_year = services.school.create_year(admin, "2027-2028", date(2027, 9, 1), date(2028, 7, 31))
    services.enrollments.enroll(admin, enrolled["student"].id, enrolled["c3"].id, next_year.id)
    history = services.enrollments.history_for_student(enrolled["student"].id)
    assert [(row.year_label, row.class_name) for row, _ in history] == [("2027-2028", "3e A"), ("2026-2027", "4e A")]
    latest, first = history[1][1], history[0][1]
    assert (latest.due, latest.paid, latest.remaining) == (150_000, 50_000, 100_000)
    assert first.fee_defined is False and first.paid == 0


def test_student_change_log_only_contains_this_student(services, admin, enrolled):
    services.payments.record_payment(admin, PaymentInput(enrolled["enrollment"].id, 10_000, "Espèces", "Paul"))
    make(services, admin, "AUTRE", last="Autre", first="Eleve")
    logs = services.audit.list_for_student(admin, enrolled["student"].id)
    actions = {log.action for log in logs}
    assert {"STUDENT_CREATE", "ENROLLMENT_CREATE", "PAYMENT_CREATE", "RECEIPT_CREATE"} <= actions
    assert not any("AUTRE" in log.description for log in logs)


def test_student_change_log_requires_audit_permission(services, admin, cashier_user, enrolled):
    with pytest.raises(PermissionDeniedError):
        services.audit.list_for_student(cashier_user, enrolled["student"].id)


# ----------------------------------------------------------------- fiche PDF
def test_student_sheet_pdf(services, admin, enrolled, tmp_path):
    services.payments.record_payment(admin, PaymentInput(enrolled["enrollment"].id, 50_000, "Flooz", "Paul Doe"))
    services.students.set_photo(admin, enrolled["student"].id,
                                prepare_photo(image_file(tmp_path / "p.png", (300, 400))))
    sheet = services.student_sheets.build(admin, enrolled["student"].id)
    assert sheet.enrollments[0].paid == 50_000 and sheet.enrollments[0].remaining == 100_000
    assert [p.method for p in sheet.payments] == ["Flooz"]
    path = services.student_sheets.generate(admin, enrolled["student"].id)
    assert path.parent.name == "fiches_eleves" and path.name == "fiche_ELV-001.pdf"
    content = path.read_bytes()
    assert content.startswith(b"%PDF") and b"/Subtype /Image" in content  # photo incluse
    assert services.audit.list_logs(admin, action="EXPORT")[0].description.startswith("Fiche élève")


def test_student_sheet_without_enrollment_or_photo(services, admin, director_user):
    s = make(services, admin, "SEUL", last="Seul", first="Eleve")
    path = services.student_sheets.generate(director_user, s.id)  # consultation suffit
    assert path.read_bytes().startswith(b"%PDF")


# ----------------------------------------------------------------- export de la liste
def test_export_student_list_includes_unenrolled_students_in_screen_order(services, admin, enrolled):
    other = make(services, admin, "LIBRE", last="Zoro", first="Libre", guardian_address="Agoè")
    path = services.exports.export_student_list(admin, [other.id, enrolled["student"].id], "xlsx", "Ma liste")
    ws = load_workbook(path).active
    assert ws["A1"].value == "Ma liste"
    header = [c.value for c in ws[3]]
    rows = [[c.value for c in row] for row in ws.iter_rows(min_row=4)]
    assert [r[0] for r in rows] == ["LIBRE", "ELV-001"]
    assert rows[0][header.index("Classe (année active)")] == "Non inscrit"
    assert rows[1][header.index("Classe (année active)")] == "4e A"
    assert rows[0][header.index("Adresse parent")] == "Agoè"
    for fmt in ("csv", "pdf"):
        assert services.exports.export_student_list(admin, [other.id], fmt).exists()
    with pytest.raises(ValidationError):
        services.exports.export_student_list(admin, [], "xlsx")


def test_year_export_has_guardian_address(services, admin, enrolled):
    path = services.exports.export_students(admin, enrolled["year"].id, "xlsx")
    assert "Adresse parent" in [c.value for c in load_workbook(path).active[3]]


# ----------------------------------------------------------------- import
def _xlsx(path, headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append(row)
    wb.save(path)
    return path


def test_import_detects_possible_duplicates(services, admin, tmp_path):
    make(services, admin, "BASE", last="Mensah", first="Afi", birth_date=date(2012, 5, 14))
    path = _xlsx(tmp_path / "f.xlsx", ["matricule", "nom", "prenom", "date_naissance", "adresse_parent"], [
        ["N1", "MENSAH", "afi", "14/05/2012", "Bè"],       # comme un élève existant
        ["N2", "Lawson", "Kofi", None, None],              # nouveau
        ["N3", "Kofi", "Lawson", None, None],              # comme la ligne précédente (inversé)
        ["N4", "Mensah", "Afi", "01/01/2010", None],       # homonyme né un autre jour
    ])
    preview = services.imports.preview(path)
    assert [r.data.matricule for r in preview.new_rows] == ["N2", "N4"]
    duplicates = {r.data.matricule: r.similar_to for r in preview.duplicate_rows}
    assert "BASE" in duplicates["N1"][0] and duplicates["N3"] == ["élève n° 2 du fichier"]
    assert preview.new_rows[0].data.guardian_address is None

    result = services.imports.execute(admin, preview)
    assert (result.created, result.skipped_duplicates) == (2, 2)
    result = services.imports.execute(admin, services.imports.preview(path), include_duplicates=True)
    assert result.created == 2  # N1 et N3, après vérification par l'utilisateur
    assert services.students.search("N1")[0].last_name == "MENSAH"


def test_import_reads_guardian_address(services, admin, tmp_path):
    path = _xlsx(tmp_path / "f.xlsx", ["matricule", "nom", "prenom", "Adresse du parent"],
                 [["N1", "Doe", "Jean", "Tokoin, Lomé"]])
    services.imports.execute(admin, services.imports.preview(path))
    student_id = services.students.search("N1")[0].id
    assert services.students.get_student(student_id).guardian_address == "Tokoin, Lomé"


def test_import_template_has_guardian_address_column(services, tmp_path):
    path = services.imports.write_template(tmp_path / "modele.xlsx")
    assert "adresse_parent" in [c.value for c in load_workbook(path).active[1]]


# ----------------------------------------------------------------- interface
def test_form_asks_before_saving_a_duplicate(qapp, services, admin, messages, monkeypatch, tmp_path):
    from app.widgets import student_form

    make(services, admin, "E1", birth_date=date(2012, 5, 14))
    answers = []
    monkeypatch.setattr(student_form, "confirm", lambda *a, **k: answers.append(a[2]) or True)
    dialog = student_form.StudentFormDialog(services, admin)
    dialog.matricule.setText("E2")
    dialog.last_name.setText("Kodjo")
    dialog.first_name.setText("Awa")
    dialog.guardian_address.setText("Adidogomé")
    dialog._set_photo(prepare_photo(image_file(tmp_path / "p.png", (300, 400))))
    dialog.save()
    assert answers and "KODJO Awa (E1" in answers[0]
    assert dialog.result() == QDialog.DialogCode.Accepted, messages
    saved = services.students.get_student(dialog.saved_student_id)
    assert saved.guardian_address == "Adidogomé"
    assert services.students.get_photo(saved.id) is not None


def test_form_refusing_a_duplicate_saves_nothing(qapp, services, admin, messages, monkeypatch):
    from app.widgets import student_form

    make(services, admin, "E1")
    monkeypatch.setattr(student_form, "confirm", lambda *a, **k: False)
    dialog = student_form.StudentFormDialog(services, admin)
    dialog.matricule.setText("E2")
    dialog.last_name.setText("Kodjo")
    dialog.first_name.setText("Awa")
    dialog.save()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert services.students.count_students() == 1


def test_students_page_delete_and_export(qapp, services, admin, enrolled, messages, monkeypatch):
    from app.views import students_window

    free = make(services, admin, "LIBRE", last="Zoro", first="Libre")
    page = students_window.StudentsPage(services, admin)
    page.refresh()
    monkeypatch.setattr(students_window, "confirm", lambda *a, **k: False)  # ne pas ouvrir le fichier
    page.export_list("xlsx")
    assert not [m for m in messages if m[0] in ("warning", "critical")], messages

    page.table.select_id(enrolled["student"].id)
    page.delete_student()  # a un historique : refus expliqué, rien n'est supprimé
    assert any("Suppression impossible" in m[1] for m in messages)
    assert services.students.count_students() == 2

    monkeypatch.setattr(students_window, "confirm", lambda *a, **k: True)
    page.table.select_id(free.id)
    page.delete_student()
    assert services.students.count_students() == 1


def test_details_dialog_shows_photo_history_and_sheet(qapp, services, admin, enrolled, messages, monkeypatch):
    from app.views import student_details_window

    shown = []
    monkeypatch.setattr(student_details_window.PdfPreviewDialog, "exec",
                        lambda self: shown.append(self.pdf_path) or QDialog.DialogCode.Accepted)
    dialog = student_details_window.StudentDetailsDialog(services, admin, enrolled["student"].id)
    assert dialog.audit_table is not None and dialog.audit_table.model().rowCount() >= 2
    assert dialog.enrollments_table.model().rowCount() == 1
    dialog.show_sheet()
    assert shown and shown[0].exists()
    assert not [m for m in messages if m[0] == "critical"], messages


def test_details_dialog_hides_change_log_without_permission(qapp, services, admin, enrolled):
    from app.views.student_details_window import StudentDetailsDialog

    row = services.users.create_user(admin, "dir", "Dir", ROLE_DIRECTOR, "motdepasse1")
    director = services.auth.authenticate(row.username, "motdepasse1")
    assert StudentDetailsDialog(services, director, enrolled["student"].id).audit_table is not None
    cashier_row = services.users.create_user(admin, "compta", "Compta", "cashier", "motdepasse1")
    cashier = services.auth.authenticate(cashier_row.username, "motdepasse1")
    assert StudentDetailsDialog(services, cashier, enrolled["student"].id).audit_table is None


def test_deleted_student_row_is_gone_from_database(services, admin, database):
    s = make(services, admin, "E1")
    services.students.delete_student(admin, s.id)
    with database.session_scope() as session:
        assert session.get(Student, s.id) is None
