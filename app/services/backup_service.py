"""Sauvegarde et restauration de la base SQLite.

Utilise l'API de sauvegarde en ligne de SQLite : la copie est cohérente même
si l'application est en cours d'utilisation.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.config.constants import (
    AUDIT_BACKUP,
    AUDIT_RESTORE,
    BACKUP_REMINDER_DAYS,
    SETTING_LAST_BACKUP_AT,
    SETTING_LAST_BACKUP_PATH,
)
from app.config.settings import Settings
from app.database.database import Database
from app.database.init_db import initialize_database
from app.database.migrations import CURRENT_SCHEMA_VERSION
from app.exceptions import BusinessRuleError, ValidationError
from app.services.audit_service import log_action
from app.services.permissions import PERM_BACKUP, CurrentUser, require_permission
from app.services.settings_service import _write_setting, read_setting

logger = logging.getLogger(__name__)

REQUIRED_TABLES = {"users", "students", "enrollments", "payments", "receipts"}


@dataclass(frozen=True)
class BackupInfo:
    path: Path
    created_at: datetime
    size_bytes: int


class BackupService:
    def __init__(self, database: Database, settings: Settings) -> None:
        self._db = database
        self._settings = settings

    @property
    def backups_dir(self) -> Path:
        return self._settings.backups_dir

    def _live_path(self) -> Path:
        path = self._db.database_path
        if path is None:
            raise BusinessRuleError("La sauvegarde n'est possible que pour une base SQLite sur disque.")
        return path

    def create_backup(self, actor: CurrentUser | None, label: str = "backup", folder: Path | None = None) -> Path:
        """Copie complète de la base (élèves, notes, photos, signatures, logo…).

        ``folder`` : dossier choisi par l'utilisateur (clé USB…) ; par défaut, ``backups/``.
        """
        if actor is not None:
            require_permission(actor, PERM_BACKUP)
        self._live_path()
        destination = Path(folder) if folder else self.backups_dir
        try:
            destination.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise BusinessRuleError(f"Le dossier « {destination} » n'est pas accessible en écriture.") from exc
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        target = destination / f"{label}_{stamp}.db"
        counter = 1
        while target.exists():
            target = destination / f"{label}_{stamp}_{counter}.db"
            counter += 1

        raw = self._db.engine.raw_connection()
        try:
            destination = sqlite3.connect(target)
            try:
                raw.driver_connection.backup(destination)
            finally:
                destination.close()
        finally:
            raw.close()

        if actor is not None:
            with self._db.session_scope() as session:
                log_action(session, actor, AUDIT_BACKUP, f"Sauvegarde créée : {target}.")
                _write_setting(session, SETTING_LAST_BACKUP_AT, datetime.now().replace(microsecond=0).isoformat())
                _write_setting(session, SETTING_LAST_BACKUP_PATH, str(target))
        logger.info("Sauvegarde créée : %s", target)
        return target

    def last_backup(self) -> tuple[datetime, str] | None:
        """Date et fichier de la dernière sauvegarde faite par un utilisateur (tous dossiers confondus)."""
        with self._db.session_scope() as session:
            when = read_setting(session, SETTING_LAST_BACKUP_AT)
            path = read_setting(session, SETTING_LAST_BACKUP_PATH)
        if not when:
            return None
        try:
            return datetime.fromisoformat(when), path
        except ValueError:
            return None

    def backup_overdue(self, now: datetime | None = None) -> bool:
        """Vrai si aucune sauvegarde depuis plus de ``BACKUP_REMINDER_DAYS`` jours."""
        last = self.last_backup()
        return last is None or ((now or datetime.now()) - last[0]).days >= BACKUP_REMINDER_DAYS

    def list_backups(self) -> list[BackupInfo]:
        if not self.backups_dir.exists():
            return []
        items = [
            BackupInfo(p, datetime.fromtimestamp(p.stat().st_mtime), p.stat().st_size)
            for p in self.backups_dir.glob("*.db")
            if p.is_file()
        ]
        return sorted(items, key=lambda b: b.created_at, reverse=True)

    @staticmethod
    def validate_backup_file(path: Path) -> int:
        """Vérifie qu'il s'agit bien d'une base SYSGEST-SCOL intègre ; retourne sa version."""
        path = Path(path)
        if not path.is_file():
            raise ValidationError("Le fichier de sauvegarde est introuvable.")
        try:
            conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
            try:
                if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValidationError("La sauvegarde est endommagée (contrôle d'intégrité échoué).")
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            finally:
                conn.close()
        except sqlite3.DatabaseError as exc:
            raise ValidationError("Ce fichier n'est pas une base de données SYSGEST-SCOL valide.") from exc
        if not REQUIRED_TABLES <= tables:
            raise ValidationError("Ce fichier n'est pas une sauvegarde SYSGEST-SCOL (tables manquantes).")
        if version > CURRENT_SCHEMA_VERSION:
            raise ValidationError("Cette sauvegarde provient d'une version plus récente de l'application.")
        return version

    def restore_backup(self, actor: CurrentUser, backup_path: Path) -> Path:
        """Restaure une sauvegarde. Une copie de sécurité de la base actuelle est créée avant.

        Retourne le chemin de cette copie de sécurité.
        """
        require_permission(actor, PERM_BACKUP)
        backup_path = Path(backup_path)
        self.validate_backup_file(backup_path)
        live = self._live_path()
        if backup_path.resolve() == live.resolve():
            raise ValidationError("Impossible de restaurer la base sur elle-même.")

        safety = self.create_backup(None, label="avant_restauration")
        self._db.dispose()
        source = sqlite3.connect(f"file:{backup_path.as_posix()}?mode=ro", uri=True)
        try:
            destination = sqlite3.connect(live)
            try:
                source.backup(destination)
            finally:
                destination.close()
        finally:
            source.close()

        # Migrations éventuelles ; la sauvegarde restaurée est conservée telle quelle.
        initialize_database(self._db, seed_reference=False)
        from app.services.settings_service import SettingsService

        SettingsService(self._db, self._settings).sync_logo()  # logo de l'établissement restauré
        with self._db.session_scope() as session:
            log_action(
                session, actor, AUDIT_RESTORE,
                f"Restauration depuis {backup_path.name} (copie de sécurité : {safety.name}).",
            )
        logger.warning("Base restaurée depuis %s", backup_path)
        return safety
