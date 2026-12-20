"""Sécurité des mots de passe, formatage et configuration."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from app.config.settings import load_settings
from app.utils.formatters import format_date, format_file_size, format_money
from app.utils.security import hash_password, verify_password


# ----------------------------------------------------------------- mots de passe
def test_hash_is_not_plain_text_and_verifies():
    hashed = hash_password("MonMotDePasse!")
    assert hashed != "MonMotDePasse!"
    assert verify_password("MonMotDePasse!", hashed)


def test_wrong_password_is_rejected():
    assert not verify_password("mauvais", hash_password("correct"))


def test_same_password_gives_different_hashes():
    assert hash_password("abc12345") != hash_password("abc12345")


@pytest.mark.parametrize("password", ["", "x" * 73])
def test_invalid_password_cannot_be_hashed(password):
    with pytest.raises(ValueError):
        hash_password(password)


def test_bcrypt_rounds_from_environment(monkeypatch):
    monkeypatch.setenv("SYSGEST_BCRYPT_ROUNDS", "5")
    assert hash_password("abc12345").startswith("$2b$05$")
    monkeypatch.setenv("SYSGEST_BCRYPT_ROUNDS", "invalide")
    assert hash_password("abc12345").startswith("$2b$12$")


def test_verify_with_corrupted_hash_returns_false():
    assert not verify_password("abc", "pas-un-hash-bcrypt")
    assert not verify_password("abc", "")


# ----------------------------------------------------------------- formatage
def test_format_money():
    assert format_money(150000) == "150 000 FCFA"
    assert format_money(0) == "0 FCFA"
    assert format_money(None) == "0 FCFA"
    assert format_money(-2500) == "-2 500 FCFA"


def test_format_date():
    assert format_date(date(2026, 9, 18)) == "18/09/2026"
    assert format_date(datetime(2026, 9, 18, 14, 30)) == "18/09/2026 14:30"
    assert format_date(None) == ""


def test_format_file_size():
    assert format_file_size(512) == "512 o"
    assert format_file_size(2048) == "2.0 Ko"


# ----------------------------------------------------------------- configuration
def test_settings_default_layout(tmp_path, monkeypatch):
    monkeypatch.delenv("SYSGEST_HOME", raising=False)
    monkeypatch.delenv("SYSGEST_DB_PATH", raising=False)
    settings = load_settings(tmp_path)
    assert settings.db_path == tmp_path / "data" / "school.db"
    assert settings.receipts_dir == tmp_path / "receipts"

    settings.ensure_directories()
    for folder in ("data", "receipts", "exports", "backups", "logs"):
        assert (tmp_path / folder).is_dir()


def test_settings_environment_overrides(tmp_path, monkeypatch):
    custom_db = tmp_path / "ailleurs" / "demo.db"
    monkeypatch.setenv("SYSGEST_HOME", str(tmp_path))
    monkeypatch.setenv("SYSGEST_DB_PATH", str(custom_db))
    settings = load_settings()
    assert settings.base_dir == tmp_path.resolve()
    assert settings.db_path == custom_db.resolve()
    assert str(custom_db.resolve()) in str(settings.database_url.database)


# ----------------------------------------------------------------- exécutable (PyInstaller)
def test_frozen_exe_creates_folders_next_to_exe(tmp_path, monkeypatch):
    import sys

    from app.database.database import Database
    from app.database.init_db import initialize_database

    app_dir = tmp_path / "SYSGEST-SCOL"
    app_dir.mkdir()
    monkeypatch.delenv("SYSGEST_HOME", raising=False)
    monkeypatch.delenv("SYSGEST_DB_PATH", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(app_dir / "SYSGEST-SCOL.exe"))

    settings = load_settings()
    assert settings.base_dir == app_dir.resolve()
    settings.ensure_directories()
    db = Database(settings.database_url)
    try:
        initialize_database(db)
    finally:
        db.dispose()
    for folder in ("data", "receipts", "exports", "backups", "logs"):
        assert (app_dir / folder).is_dir()
    assert (app_dir / "data" / "school.db").is_file()


def test_frozen_exe_in_protected_folder_uses_local_appdata(tmp_path, monkeypatch):
    import sys

    from app.config import settings as settings_module

    monkeypatch.delenv("SYSGEST_HOME", raising=False)
    monkeypatch.delenv("SYSGEST_DB_PATH", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Program Files" / "SYSGEST-SCOL.exe"))
    monkeypatch.setattr(settings_module, "_is_writable", lambda _folder: False)
    assert load_settings().base_dir == (tmp_path / "Local" / "SYSGEST-SCOL").resolve()
