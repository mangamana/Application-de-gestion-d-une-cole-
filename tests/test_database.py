"""Création automatique de la base, migrations et données de référence."""

from __future__ import annotations

import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.engine import URL

from app.config.constants import (
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    DEFAULT_APP_SETTINGS,
    DEFAULT_PAYMENT_METHODS,
    ROLE_ADMIN,
)
from app.database.database import Database, get_database, set_database
from app.database.init_db import initialize_database
from app.database.migrations import (
    CURRENT_SCHEMA_VERSION,
    SchemaVersionError,
    get_schema_version,
)
from app.models import AppSetting, AuditLog, PaymentMethod, User
from app.utils.security import verify_password

EXPECTED_TABLES = {
    "users",
    "students",
    "classes",
    "school_years",
    "enrollments",
    "tuition_fees",
    "payments",
    "payment_methods",
    "receipts",
    "receipt_sequences",
    "audit_logs",
    "app_settings",
}


def test_database_file_is_created(database, db_path):
    assert db_path.exists()
    assert database.database_path == db_path


def test_all_tables_are_created(database):
    tables = set(inspect(database.engine).get_table_names())
    assert EXPECTED_TABLES <= tables


def test_foreign_keys_are_enabled(database):
    with database.engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


def test_schema_version_is_set(database):
    with database.engine.connect() as conn:
        assert get_schema_version(conn) == CURRENT_SCHEMA_VERSION


def test_default_admin_is_created_with_hashed_password(session):
    admin = session.scalar(select(User).where(User.username == DEFAULT_ADMIN_USERNAME))
    assert admin is not None
    assert admin.role == ROLE_ADMIN
    assert admin.is_active
    assert admin.must_change_password
    assert admin.password_hash != DEFAULT_ADMIN_PASSWORD
    assert admin.password_hash.startswith("$2")
    assert verify_password(DEFAULT_ADMIN_PASSWORD, admin.password_hash)


def test_admin_creation_is_audited(session):
    logs = session.scalars(select(AuditLog)).all()
    assert len(logs) == 1
    assert logs[0].action == "SYSTEM_INIT"


def test_default_payment_methods_are_seeded(session):
    names = session.scalars(select(PaymentMethod.name).order_by(PaymentMethod.sort_order)).all()
    assert tuple(names) == DEFAULT_PAYMENT_METHODS


def test_default_app_settings_are_seeded(session):
    keys = set(session.scalars(select(AppSetting.key)))
    assert keys == set(DEFAULT_APP_SETTINGS)


def test_initialization_is_idempotent(database):
    report = initialize_database(database)
    report_again = initialize_database(database)

    assert not report.fresh_database
    assert not report.admin_created
    assert not report_again.admin_created

    with database.session_scope() as s:
        assert s.scalar(select(func.count(User.id))) == 1
        assert s.scalar(select(func.count(PaymentMethod.id))) == len(DEFAULT_PAYMENT_METHODS)
        assert s.scalar(select(func.count(AppSetting.key))) == len(DEFAULT_APP_SETTINGS)


def test_first_initialization_report(tmp_path):
    db = Database(URL.create("sqlite", database=str(tmp_path / "fresh.db")))
    try:
        report = initialize_database(db)
        assert report.fresh_database
        assert report.admin_created
        assert report.schema_version == CURRENT_SCHEMA_VERSION
    finally:
        db.dispose()


def test_newer_schema_version_is_rejected(database):
    with database.engine.begin() as conn:
        conn.exec_driver_sql(f"PRAGMA user_version = {CURRENT_SCHEMA_VERSION + 1}")
    with pytest.raises(SchemaVersionError):
        initialize_database(database)


def test_session_scope_rolls_back_on_error(database):
    with pytest.raises(RuntimeError):
        with database.session_scope() as s:
            s.add(PaymentMethod(name="Carte bancaire", sort_order=99))
            s.flush()
            raise RuntimeError("échec simulé")

    with database.session_scope() as s:
        found = s.scalar(select(PaymentMethod).where(PaymentMethod.name == "Carte bancaire"))
        assert found is None


def test_data_persists_after_reopening(db_path, database):
    with database.session_scope() as s:
        s.add(PaymentMethod(name="Wave", sort_order=10))
    database.dispose()

    reopened = Database(URL.create("sqlite", database=str(db_path)))
    try:
        initialize_database(reopened)
        with reopened.session_scope() as s:
            assert s.scalar(select(PaymentMethod).where(PaymentMethod.name == "Wave"))
            assert s.execute(text("SELECT 1")).scalar() == 1
    finally:
        reopened.dispose()


def test_global_database_accessor(database):
    set_database(None)
    with pytest.raises(RuntimeError):
        get_database()
    set_database(database)
    assert get_database() is database
    set_database(None)


# ----------------------------------------------------------------- années et classes par défaut
def _fresh(tmp_path, name="ref.db"):
    return Database(URL.create("sqlite", database=str(tmp_path / name)))


def test_default_school_years_from_2025(tmp_path):
    from datetime import date

    from app.models import SchoolYear

    db = _fresh(tmp_path)
    try:
        initialize_database(db, today=date(2026, 9, 30))
        with db.session_scope() as s:
            years = s.scalars(select(SchoolYear).order_by(SchoolYear.start_date)).all()
            assert [y.label for y in years] == ["2025-2026", "2026-2027", "2027-2028"]
            assert [y.label for y in years if y.is_active] == ["2026-2027"]
            assert years[0].start_date == date(2025, 9, 1) and years[0].end_date == date(2026, 7, 31)

        # L'année suivante, la nouvelle année est ajoutée sans changer l'année active.
        initialize_database(db, today=date(2027, 9, 15))
        with db.session_scope() as s:
            labels = s.scalars(select(SchoolYear.label).order_by(SchoolYear.start_date)).all()
            active = s.scalars(select(SchoolYear.label).where(SchoolYear.is_active.is_(True))).all()
        assert labels == ["2025-2026", "2026-2027", "2027-2028", "2028-2029"]
        assert active == ["2026-2027"]
    finally:
        db.dispose()


def test_default_primary_classes(tmp_path):
    from app.models import SchoolClass

    db = _fresh(tmp_path)
    try:
        initialize_database(db)
        initialize_database(db)  # idempotent
        with db.session_scope() as s:
            classes = {c.name: (c.level, c.series) for c in s.scalars(select(SchoolClass))}
        assert classes == {level: (level, None) for level in ("CP1", "CP2", "CE1", "CE2", "CM1", "CM2")}
    finally:
        db.dispose()


def test_default_classes_not_added_when_classes_exist(tmp_path):
    from app.models import SchoolClass

    db = _fresh(tmp_path)
    try:
        initialize_database(db, seed_reference=False)
        with db.session_scope() as s:
            s.add(SchoolClass(name="Seconde S", level="Seconde"))
        initialize_database(db)
        with db.session_scope() as s:
            assert s.scalars(select(SchoolClass.name)).all() == ["Seconde S"]
    finally:
        db.dispose()
