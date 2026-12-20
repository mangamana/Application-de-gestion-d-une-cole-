"""Phase 15 : sauvegarde (dossier au choix, dernière sauvegarde, rappel), logo inclus, restauration."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from PIL import Image

from app.exceptions import BusinessRuleError
from app.services.student_service import StudentData, prepare_photo
from app.services.teacher_service import TeacherData


@pytest.fixture
def disk_services(tmp_path):
    """Services sur une base fichier dans un dossier racine dédié (logo, sauvegardes…)."""
    from app.config.settings import load_settings
    from app.database.database import Database
    from app.database.init_db import initialize_database
    from app.services.container import build_services

    settings = load_settings(tmp_path / "home")
    settings.ensure_directories()
    database = Database(settings.database_url)
    initialize_database(database, seed_reference=False)
    yield build_services(database, settings), settings
    database.dispose()


def _logo(path):
    Image.new("RGB", (64, 64), (200, 30, 30)).save(path, "PNG")
    return path


def test_backup_to_chosen_folder_and_last_backup(disk_services, tmp_path):
    services, _ = disk_services
    admin = services.auth.authenticate("admin", "admin123")
    assert services.backups.last_backup() is None and services.backups.backup_overdue()
    usb = tmp_path / "CLE_USB" / "sauvegardes"
    path = services.backups.create_backup(admin, folder=usb)
    assert path.parent == usb and path.exists()
    when, where = services.backups.last_backup()
    assert where == str(path) and (datetime.now() - when).total_seconds() < 60
    assert not services.backups.backup_overdue()
    assert services.backups.backup_overdue(now=datetime.now() + timedelta(days=8))


def test_backup_to_unwritable_folder_is_explained(disk_services, tmp_path):
    services, _ = disk_services
    admin = services.auth.authenticate("admin", "admin123")
    blocker = tmp_path / "fichier"
    blocker.write_text("x")
    with pytest.raises(BusinessRuleError, match="accessible"):
        services.backups.create_backup(admin, folder=blocker / "sous-dossier")


def test_logo_is_stored_in_database_and_restored(disk_services, tmp_path):
    services, settings = disk_services
    admin = services.auth.authenticate("admin", "admin123")
    services.app_settings.update_school_info(admin, "Lycée Test", "Lomé", "", "", logo_source=_logo(tmp_path / "l.png"))
    logo = services.app_settings.school_info().logo_path
    assert logo is not None and logo.exists()
    logo.unlink()  # autre poste, dossier data/ perdu…
    assert services.app_settings.school_info().logo_path is None
    services.app_settings.sync_logo()
    assert services.app_settings.school_info().logo_path.exists()


def test_existing_logo_file_is_copied_into_database(disk_services, tmp_path):
    services, settings = disk_services
    admin = services.auth.authenticate("admin", "admin123")
    services.app_settings.update_school_info(admin, "Lycée", "", "", "", logo_source=_logo(tmp_path / "l.png"))
    from app.models import AppSetting

    with services.database.session_scope() as session:  # installation antérieure : pas de copie en base
        session.get(AppSetting, "school_logo_data").value = ""
    services.app_settings.sync_logo()
    with services.database.session_scope() as session:
        assert session.get(AppSetting, "school_logo_data").value


def test_restore_brings_back_all_modules_and_logo(disk_services, tmp_path):
    services, settings = disk_services
    admin = services.auth.authenticate("admin", "admin123")
    services.app_settings.update_school_info(admin, "Lycée", "", "", "", logo_source=_logo(tmp_path / "l.png"))
    year = services.school.create_year(admin, "2026-2027", date(2026, 9, 1), date(2027, 7, 31), make_active=True)
    klass = services.school.create_class(admin, "6ème A", "6ème")
    teacher = services.teachers.create(admin, TeacherData("ENS-1", "Agbeko", "Komla"))
    subject = services.subjects.create_subject(admin, "MATH", "Maths")
    assignment = services.subjects.set_assignment(admin, year.id, klass.id, subject.id, teacher.id, 4)
    student = services.students.create_student(admin, StudentData("E1", "Abalo", "Ama"))
    Image.new("RGB", (300, 400)).save(tmp_path / "p.png")
    services.students.set_photo(admin, student.id, prepare_photo(tmp_path / "p.png"))
    enrollment = services.enrollments.enroll(admin, student.id, klass.id, year.id)
    term = services.grades.list_terms(year.id)[0]
    services.grades.save_evaluation(admin, assignment.id, term.id, "devoir", "D1", date(2026, 10, 1), 20,
                                    {enrollment.id: 15})
    backup = services.backups.create_backup(admin)

    # Dégâts après la sauvegarde : élève supprimé de la classe, logo effacé.
    services.grades.delete_evaluation(admin, assignment.id, term.id, services.grades.list_evaluations(
        assignment.id, term.id)[0].key)
    services.app_settings.school_info().logo_path.unlink()

    services.backups.restore_backup(admin, backup)
    assert services.grades.list_evaluations(assignment.id, term.id)[0].count == 1
    assert services.students.get_photo(student.id) is not None
    assert services.teachers.get(teacher.id).full_name == "AGBEKO Komla"
    assert services.app_settings.school_info().logo_path.exists()
