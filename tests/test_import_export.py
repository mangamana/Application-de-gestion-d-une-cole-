"""Import Excel/CSV et exports."""

from __future__ import annotations

import re

from datetime import date, datetime

import pytest
from openpyxl import Workbook, load_workbook

from app.exceptions import PermissionDeniedError, ValidationError
from app.services.payment_service import PaymentInput
from app.services.student_service import StudentData

HEADERS = ["Matricule", "Nom", "Prénom", "Sexe", "Date_Naissance", "Téléphone", "Adresse",
           "Parent", "Telephone_Parent", "Classe"]


def xlsx(path, rows, headers=HEADERS):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append(row)
    wb.save(path)
    return path


# ----------------------------------------------------------------- import
def test_valid_file_preview_and_import(services, admin, setup, tmp_path):
    services.students.create_student(admin, StudentData("ELV-9", "Existant", "Déjà"))
    path = xlsx(tmp_path / "eleves.xlsx", [
        ["ELV-1", "Doe", "Jean", "M", datetime(2012, 5, 14), 90000000, "Lomé", "Paul", "91000000", "4e A"],
        ["ELV-2", "Amah", "Kossi", "Masculin", "03/02/2011", None, None, None, None, "3e a"],
        ["ELV-3", "Afi", "Ama", "F", None, None, None, None, None, None],
        ["elv-9", "Existant", "Déjà", "F", None, None, None, None, None, None],
        ["", "Sans", "Matricule", "M", None, None, None, None, None, None],
        ["ELV-4", "Mauvaise", "Classe", "M", None, None, None, None, None, "9e Z"],
        ["ELV-5", "Mauvais", "Tel", "M", None, "12", None, None, None, None],
        ["ELV-1", "Doublon", "Fichier", "M", None, None, None, None, None, None],
    ])
    preview = services.imports.preview(path)
    assert preview.total == 8
    assert len(preview.new_rows) == 3
    assert len(preview.existing_rows) == 1
    assert len(preview.error_rows) == 4
    errors = {r.line: " ".join(r.errors) for r in preview.error_rows}
    # Numérotation des élèves du fichier à partir de 1 (l'en-tête n'est pas compté).
    assert "obligatoire" in errors[5]
    assert "inconnue" in errors[6]
    assert "invalide" in errors[7]
    assert "double" in errors[8] and "n° 1" in errors[8]
    assert [r.line for r in preview.new_rows][0] == 1
    assert "3 nouvelles" in preview.summary()

    result = services.imports.execute(admin, preview, year_id=setup["year"].id)
    assert (result.created, result.enrolled, result.skipped_existing, result.skipped_errors) == (3, 2, 1, 4)

    rows = {r.matricule: r for r in services.students.search("")}
    assert rows["ELV-1"].class_name == "4e A" and rows["ELV-1"].phone == "90000000"
    assert rows["ELV-2"].class_name == "3e A"
    assert rows["ELV-3"].class_name is None
    # L'élève existant n'a pas été modifié.
    assert rows["ELV-9"].first_name == "Déjà"


def test_csv_import_semicolon_and_cp1252(services, admin, tmp_path):
    path = tmp_path / "eleves.csv"
    path.write_bytes("matricule;nom;prénom;sexe;date_naissance\nC-1;Kodjo;Élise;F;01/09/2010\n".encode("cp1252"))
    preview = services.imports.preview(path)
    assert len(preview.new_rows) == 1
    assert preview.new_rows[0].data.first_name == "Élise"
    assert preview.new_rows[0].data.birth_date == date(2010, 9, 1)


def test_empty_file(services, tmp_path):
    path = xlsx(tmp_path / "vide.xlsx", [])
    with pytest.raises(ValidationError, match="vide"):
        services.imports.preview(path)
    csv_path = tmp_path / "vide.csv"
    csv_path.write_text("", encoding="utf-8")
    with pytest.raises(ValidationError, match="vide"):
        services.imports.preview(csv_path)


def test_missing_columns(services, tmp_path):
    path = xlsx(tmp_path / "incomplet.xlsx", [["Doe", "M"]], headers=["nom", "sexe"])
    with pytest.raises(ValidationError, match="manquantes : matricule, prenom"):
        services.imports.preview(path)


def test_unsupported_format(services, tmp_path):
    path = tmp_path / "eleves.txt"
    path.write_text("x")
    with pytest.raises(ValidationError, match="Format"):
        services.imports.preview(path)


def test_nothing_to_import(services, admin, tmp_path):
    services.students.create_student(admin, StudentData("E1", "A", "B"))
    preview = services.imports.preview(xlsx(tmp_path / "f.xlsx", [["E1", "A", "B"]], ["matricule", "nom", "prenom"]))
    with pytest.raises(ValidationError, match="Aucune nouvelle"):
        services.imports.execute(admin, preview)


def test_import_requires_permission(services, cashier_user, tmp_path):
    preview = services.imports.preview(xlsx(tmp_path / "f.xlsx", [["E1", "A", "B"]], ["matricule", "nom", "prenom"]))
    with pytest.raises(PermissionDeniedError):
        services.imports.execute(cashier_user, preview)


def test_template_is_importable(services, admin, setup, tmp_path):
    services.school.create_class(admin, "CP2", "CP2")
    path = services.imports.write_template(tmp_path / "modele.xlsx")
    preview = services.imports.preview(path)
    assert len(preview.new_rows) == 1 and preview.new_rows[0].class_name == "CP2"


# ----------------------------------------------------------------- exports
@pytest.fixture
def with_payment(services, admin, enrolled):
    services.payments.record_payment(
        admin, PaymentInput(enrolled["enrollment"].id, 50_000, "Espèces", "Paul Doe")
    )
    return enrolled


@pytest.mark.parametrize("fmt", ["xlsx", "csv", "pdf"])
def test_exports_all_formats(services, admin, with_payment, app_settings, fmt):
    year_id = with_payment["year"].id
    paths = [
        services.exports.export_students(admin, year_id, fmt),
        services.exports.export_payments(admin, year_id, fmt),
        services.exports.export_unpaid(admin, year_id, fmt),
        services.exports.export_history(admin, year_id, fmt),
    ]
    # Nom = contenu + année + date et heure : un nouvel export n'écrase jamais le précédent.
    for path, name in zip(paths, ("eleves", "paiements", "impayes", "historique")):
        assert re.fullmatch(rf"{name}_2026_2027_\d{{4}}-\d{{2}}-\d{{2}}_\d{{2}}-\d{{2}}-\d{{2}}\.{fmt}", path.name)
    assert all(p.parent == app_settings.exports_dir and p.stat().st_size > 0 for p in paths)


def test_report_export_never_overwrites(services, admin, with_payment, monkeypatch):
    from datetime import datetime as real_datetime

    from app.services import export_service
    from app.services.report_service import ReportFilters

    report = services.reports.build_report(ReportFilters(year_id=with_payment["year"].id))
    first = services.exports.export_report(admin, report, "xlsx")

    class Later(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime(2030, 1, 1, 8, 0, 0)

    monkeypatch.setattr(export_service, "datetime", Later)
    second = services.exports.export_report(admin, report, "xlsx")
    assert first != second and first.exists() and second.exists()
    assert second.name == "rapport_2026_2027_2030-01-01_08-00-00.xlsx"


def test_students_excel_content(services, admin, with_payment):
    path = services.exports.export_students(admin, with_payment["year"].id, "xlsx")
    ws = load_workbook(path).active
    values = [[c.value for c in row] for row in ws.iter_rows(min_row=3)]
    header, first = values[0], values[1]
    assert header[0] == "Matricule"
    assert first[0] == "ELV-001"
    assert first[header.index("Reste")] == 100_000
    assert first[header.index("Statut")] == "PARTIELLE"


def test_unpaid_csv_content(services, admin, with_payment):
    path = services.exports.export_unpaid(admin, with_payment["year"].id, "csv")
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    assert lines[0].startswith("Matricule;Élève;Classe")
    assert "ELV-001;DOE Jean;4e A;150000;50000;100000" in lines[1]


def test_report_export(services, admin, with_payment):
    from app.services.report_service import ReportFilters

    report = services.reports.build_report(ReportFilters(year_id=with_payment["year"].id))
    for fmt in ("xlsx", "pdf"):
        assert services.exports.export_report(admin, report, fmt).exists()
    wb = load_workbook(services.exports.export_report(admin, report, "xlsx"))
    assert wb.sheetnames == ["Synthese", "Par mode", "Par classe", "Par mois", "Impayes", "Par eleve"]


def test_export_requires_year(services, admin):
    with pytest.raises(ValidationError):
        services.exports.export_students(admin, 0, "xlsx")
