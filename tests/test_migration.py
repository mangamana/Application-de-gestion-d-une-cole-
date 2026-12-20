"""Migration d'une base v1 (schéma figé dans fixtures/schema_v1.sql) vers le schéma actuel."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import inspect
from sqlalchemy.engine import URL

from app.database import migrations
from app.database.database import Database
from app.database.init_db import initialize_database
from app.database.migrations import CURRENT_SCHEMA_VERSION, SchemaVersionError

SCHEMA_V1 = Path(__file__).parent / "fixtures" / "schema_v1.sql"
NOW = "2026-09-15 10:00:00"


def make_v1_database(path: Path, version: int = 1) -> Path:
    """Base v1 avec des données liées entre elles (paiement, reçu, journal d'audit)."""
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA_V1.read_text(encoding="utf-8"))
    conn.executescript(f"""
        INSERT INTO users (id, username, password_hash, full_name, role, is_active, must_change_password,
                           created_at, updated_at)
        VALUES (1, 'admin', 'x', 'Administrateur', 'admin', 1, 0, '{NOW}', '{NOW}'),
               (2, 'caisse', 'x', 'Caissier', 'cashier', 1, 0, '{NOW}', '{NOW}');
        INSERT INTO school_years (id, label, start_date, end_date, is_active, created_at, updated_at)
        VALUES (1, '2026-2027', '2026-09-01', '2027-07-31', 1, '{NOW}', '{NOW}');
        INSERT INTO classes (id, name, level, series, capacity, is_active, created_at, updated_at)
        VALUES (1, 'Seconde C', 'Seconde', 'C', 40, 1, '{NOW}', '{NOW}');
        INSERT INTO students (id, matricule, first_name, last_name, gender, is_active, guardian_name,
                              created_at, updated_at)
        VALUES (1, 'ELV-2026-0001', 'Afi', 'Mensah', 'F', 1, 'Kodjo Mensah', '{NOW}', '{NOW}');
        INSERT INTO enrollments (id, student_id, class_id, school_year_id, enrollment_date, status,
                                 created_at, updated_at)
        VALUES (1, 1, 1, 1, '2026-09-10', 'active', '{NOW}', '{NOW}');
        INSERT INTO tuition_fees (id, class_id, school_year_id, amount, created_at, updated_at)
        VALUES (1, 1, 1, 150000, '{NOW}', '{NOW}');
        INSERT INTO payments (id, enrollment_id, amount, payment_method, payer_name, payment_date,
                              recorded_by, created_at, is_cancelled)
        VALUES (1, 1, 50000, 'Espèces', 'Kodjo Mensah', '2026-09-12', 2, '{NOW}', 0);
        INSERT INTO receipts (id, payment_id, receipt_number, issued_at, issued_by)
        VALUES (1, 1, 'REC-2026-000001', '{NOW}', 2);
        INSERT INTO audit_logs (user_id, username, action, description, created_at)
        VALUES (2, 'caisse', 'PAYMENT_CREATE', 'Paiement', '{NOW}'),
               (1, 'admin', 'LOGIN', 'Connexion', '{NOW}');
        PRAGMA user_version = {version};
    """)
    conn.commit()
    conn.close()
    return path


def open_db(path: Path) -> Database:
    return Database(URL.create("sqlite", database=str(path)))


def counts(path: Path) -> dict[str, int]:
    conn = sqlite3.connect(path)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {t: conn.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}
    finally:
        conn.close()


@pytest.fixture
def v1_path(tmp_path):
    return make_v1_database(tmp_path / "v1.db")


def test_v1_database_is_migrated_without_data_loss(v1_path, tmp_path):
    before = counts(v1_path)
    db = open_db(v1_path)
    try:
        report = initialize_database(db, seed_reference=False, backup_dir=tmp_path / "backups")
    finally:
        db.dispose()
    assert report.migrated_from == 1 and report.schema_version == CURRENT_SCHEMA_VERSION
    after = counts(v1_path)
    business = {"users", "school_years", "classes", "students", "enrollments", "tuition_fees",
                "payments", "receipts"}
    for table, rows in before.items():
        if table in business:
            assert after[table] == rows, table
        else:  # données de référence ajoutées, trace de migration dans le journal
            assert after[table] >= rows, table
    assert after["audit_logs"] == before["audit_logs"] + 1
    conn = sqlite3.connect(v1_path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        # Les liens vers les utilisateurs survivent à la reconstruction de la table users.
        assert conn.execute("SELECT count(*) FROM audit_logs WHERE user_id IS NOT NULL").fetchone()[0] == 2
        assert conn.execute("SELECT recorded_by FROM payments").fetchone()[0] == 2
        assert conn.execute("SELECT username, role, ui_theme, teacher_id FROM users ORDER BY id").fetchall() == [
            ("admin", "admin", "light", None), ("caisse", "cashier", "light", None)]
        assert conn.execute("SELECT action FROM audit_logs ORDER BY id DESC").fetchone()[0] == "MIGRATION"
    finally:
        conn.close()


def test_migrated_schema_matches_a_fresh_database(v1_path, tmp_path):
    db = open_db(v1_path)
    fresh = open_db(tmp_path / "fresh.db")
    try:
        initialize_database(db, seed_reference=False)
        initialize_database(fresh, seed_reference=False)
        migrated_inspector, fresh_inspector = inspect(db.engine), inspect(fresh.engine)
        assert set(migrated_inspector.get_table_names()) == set(fresh_inspector.get_table_names())
        for table in fresh_inspector.get_table_names():
            def shape(inspector):
                return {c["name"]: (str(c["type"]), c["nullable"]) for c in inspector.get_columns(table)}
            assert shape(migrated_inspector) == shape(fresh_inspector), table
            fks = {(tuple(f["constrained_columns"]), f["referred_table"])
                   for f in fresh_inspector.get_foreign_keys(table)}
            assert fks == {(tuple(f["constrained_columns"]), f["referred_table"])
                           for f in migrated_inspector.get_foreign_keys(table)}, table
    finally:
        db.dispose()
        fresh.dispose()


def test_migrated_users_table_accepts_new_roles_and_still_checks(v1_path):
    db = open_db(v1_path)
    try:
        initialize_database(db, seed_reference=False)
    finally:
        db.dispose()
    conn = sqlite3.connect(v1_path)
    try:
        insert = ("INSERT INTO users (username, password_hash, full_name, role, is_active, must_change_password,"
                  " ui_theme, created_at, updated_at) VALUES (?, 'x', 'X', ?, 1, 0, ?, ?, ?)")
        conn.execute(insert, ("prof", "teacher", "dark", NOW, NOW))
        conn.execute(insert, ("secretaire", "secretary", "light", NOW, NOW))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert, ("pirate", "superuser", "light", NOW, NOW))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert, ("couleur", "teacher", "violet", NOW, NOW))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert, ("prof", "teacher", "light", NOW, NOW))  # nom d'utilisateur unique
    finally:
        conn.close()


def test_backup_is_made_before_migration(v1_path, tmp_path):
    db = open_db(v1_path)
    try:
        report = initialize_database(db, seed_reference=False, backup_dir=tmp_path / "backups")
    finally:
        db.dispose()
    assert report.migration_backup is not None and report.migration_backup.parent == tmp_path / "backups"
    conn = sqlite3.connect(report.migration_backup)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        assert "ui_theme" not in [r[1] for r in conn.execute("PRAGMA table_info(users)")]
        assert conn.execute("SELECT count(*) FROM payments").fetchone()[0] == 1
    finally:
        conn.close()


def test_failed_migration_leaves_the_database_unchanged(v1_path, monkeypatch):
    def broken(conn):
        conn.execute("ALTER TABLE students ADD COLUMN guardian_address VARCHAR(255)")
        raise RuntimeError("panne simulée")

    monkeypatch.setitem(migrations.MIGRATIONS, 2, broken)
    db = open_db(v1_path)
    try:
        with pytest.raises(RuntimeError, match="panne simulée"):
            initialize_database(db, seed_reference=False)
    finally:
        db.dispose()
    conn = sqlite3.connect(v1_path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        assert "guardian_address" not in [r[1] for r in conn.execute("PRAGMA table_info(students)")]
    finally:
        conn.close()
    monkeypatch.undo()
    # La migration peut ensuite être rejouée normalement.
    db = open_db(v1_path)
    try:
        assert initialize_database(db, seed_reference=False).migrated_from == 1
        with db.engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    finally:
        db.dispose()


def test_newer_database_is_refused_before_any_change(tmp_path):
    path = make_v1_database(tmp_path / "future.db", version=CURRENT_SCHEMA_VERSION + 1)
    before = counts(path)
    db = open_db(path)
    try:
        with pytest.raises(SchemaVersionError):
            initialize_database(db, backup_dir=tmp_path / "backups")
    finally:
        db.dispose()
    assert counts(path) == before  # aucune table ajoutée, aucune donnée de référence
    assert not (tmp_path / "backups").exists()


def test_unversioned_existing_database_is_migrated(tmp_path):
    path = make_v1_database(tmp_path / "v0.db", version=0)
    db = open_db(path)
    try:
        report = initialize_database(db, seed_reference=False)
        assert report.migrated_from == 0 and report.schema_version == CURRENT_SCHEMA_VERSION
        assert "photo" in {c["name"] for c in inspect(db.engine).get_columns("students")}
    finally:
        db.dispose()


def test_migration_seeds_terms_and_subjects_for_existing_years(v1_path):
    db = open_db(v1_path)
    try:
        initialize_database(db)  # au démarrage de l'application : données de référence
    finally:
        db.dispose()
    conn = sqlite3.connect(v1_path)
    try:
        assert conn.execute("SELECT number, label FROM terms WHERE school_year_id = 1 ORDER BY number").fetchall() == [
            (1, "Trimestre 1"), (2, "Trimestre 2"), (3, "Trimestre 3")]
        assert conn.execute("SELECT count(*) FROM subjects").fetchone()[0] > 0
        # Les classes existantes ne sont pas remplacées par les classes par défaut.
        assert conn.execute("SELECT name FROM classes").fetchall() == [("Seconde C",)]
    finally:
        conn.close()


def test_v2_report_cards_keep_their_scale(tmp_path):
    """Base 1.0/1.1 : une moyenne archivée de 18 reste « 18 sur 20 » ; une copie est faite avant."""
    path = tmp_path / "v2.db"
    db = Database(URL.create("sqlite", database=str(path)))
    initialize_database(db)
    db.dispose()
    conn = sqlite3.connect(path)  # sans clés étrangères : seul le bulletin nous intéresse
    conn.execute("ALTER TABLE report_cards DROP COLUMN average_on")
    conn.execute("INSERT INTO students (id, matricule, last_name, first_name, is_active, created_at, updated_at) "
                 f"VALUES (1, 'E1', 'DOE', 'Jean', 1, '{NOW}', '{NOW}')")
    conn.execute("INSERT INTO enrollments (id, student_id, class_id, school_year_id, enrollment_date, status, "
                 f"created_at, updated_at) VALUES (1, 1, 1, 1, '2026-09-15', 'active', '{NOW}', '{NOW}')")
    conn.execute("INSERT INTO report_cards (id, enrollment_id, term_id, average, generated_at) "
                 f"VALUES (1, 1, 1, 18.0, '{NOW}')")
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    conn.close()

    db = Database(URL.create("sqlite", database=str(path)))
    try:
        report = initialize_database(db)
        assert report.migrated_from == 2 and report.schema_version == CURRENT_SCHEMA_VERSION
    finally:
        db.dispose()
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT average, average_on FROM report_cards").fetchall() == [(18.0, 20.0)]
    conn.close()
