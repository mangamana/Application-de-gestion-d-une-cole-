"""Fixtures partagées : base SQLite temporaire (jamais la base réelle)."""

from __future__ import annotations

import os
from datetime import date

# Doit être défini avant tout import de PySide6 : tests d'interface sans écran.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Coût bcrypt minimal en test uniquement (12 tours en production).
os.environ.setdefault("SYSGEST_BCRYPT_ROUNDS", "4")

import pytest
from sqlalchemy.engine import URL

from app.config.constants import ROLE_CASHIER
from app.database.database import Database
from app.database.init_db import initialize_database
from app.models import SchoolClass, SchoolYear, Student, User
from app.utils.security import hash_password


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "test_school.db"


@pytest.fixture
def database(db_path):
    db = Database(URL.create("sqlite", database=str(db_path)))
    # Base vierge : chaque test crée ses propres années et classes.
    initialize_database(db, seed_reference=False)
    yield db
    db.dispose()


@pytest.fixture
def session(database):
    s = database.new_session()
    yield s
    s.rollback()
    s.close()


@pytest.fixture
def cashier(session):
    user = User(
        username="caisse1",
        password_hash=hash_password("secret123"),
        full_name="Caissier Test",
        role=ROLE_CASHIER,
    )
    session.add(user)
    session.commit()
    return user


@pytest.fixture
def school_year(session):
    year = SchoolYear(
        label="2026-2027",
        start_date=date(2026, 9, 1),
        end_date=date(2027, 7, 31),
        is_active=True,
    )
    session.add(year)
    session.commit()
    return year


@pytest.fixture
def school_class(session):
    klass = SchoolClass(name="4e A", level="4e", capacity=50)
    session.add(klass)
    session.commit()
    return klass


# ---------------------------------------------------------------- services
@pytest.fixture
def app_settings(tmp_path):
    from app.config.settings import load_settings

    settings = load_settings(tmp_path / "home")
    settings.ensure_directories()
    return settings


@pytest.fixture
def services(database, app_settings):
    from app.services.container import build_services

    return build_services(database, app_settings)


@pytest.fixture
def admin(services):
    return services.auth.authenticate("admin", "admin123")


def _make_user(services, admin, username, role):
    from app.services.permissions import CurrentUser

    row = services.users.create_user(admin, username, username.title(), role, "motdepasse1")
    return CurrentUser(row.id, row.username, row.full_name, row.role)


@pytest.fixture
def cashier_user(services, admin):
    return _make_user(services, admin, "caissier", ROLE_CASHIER)


@pytest.fixture
def director_user(services, admin):
    from app.config.constants import ROLE_DIRECTOR

    return _make_user(services, admin, "directeur", ROLE_DIRECTOR)


@pytest.fixture
def setup(services, admin):
    """Année active 2026-2027, classes 4e A (150 000) et 3e A (175 000)."""
    year = services.school.create_year(admin, "2026-2027", date(2026, 9, 1), date(2027, 7, 31), make_active=True)
    c4 = services.school.create_class(admin, "4e A", "4e", capacity=40)
    c3 = services.school.create_class(admin, "3e A", "3e")
    services.tuition.set_fee(admin, c4.id, year.id, 150_000)
    services.tuition.set_fee(admin, c3.id, year.id, 175_000)
    return {"year": year, "c4": c4, "c3": c3}


@pytest.fixture
def enrolled(services, admin, setup):
    """Élève Jean DOE inscrit en 4e A pour 2026-2027."""
    from app.services.student_service import StudentData

    s = services.students.create_student(
        admin,
        StudentData(matricule="ELV-001", last_name="Doe", first_name="Jean", gender="M",
                    guardian_name="Paul Doe", guardian_phone="90 00 00 00"),
    )
    e = services.enrollments.enroll(admin, s.id, setup["c4"].id, setup["year"].id)
    return {"student": s, "enrollment": e, **setup}


@pytest.fixture
def student(session):
    s = Student(
        matricule="MAT-0001",
        first_name="Jean",
        last_name="Doe",
        gender="M",
        birth_date=date(2012, 5, 14),
        guardian_name="Paul Doe",
        guardian_phone="90000000",
    )
    session.add(s)
    session.commit()
    return s


@pytest.fixture(autouse=True)
def _close_qt_windows():
    """Ferme les fenêtres laissées ouvertes par un test (libère aussi les PDF affichés)."""
    yield
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    app.processEvents()


@pytest.fixture(autouse=True)
def _no_native_file_dialogs(monkeypatch):
    """Les tests ne doivent jamais ouvrir l'explorateur Windows : « Enregistrer sous » accepte le nom proposé."""
    from PySide6.QtWidgets import QFileDialog

    from app.views import ui_helpers

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda _p, _t, path="", _f="": (path, "")))
    monkeypatch.setattr(ui_helpers.ExportDoneDialog, "exec", lambda self: 0)
