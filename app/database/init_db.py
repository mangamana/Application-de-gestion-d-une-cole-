"""Création automatique de la base et des données de référence minimales.

``initialize_database`` est idempotente : elle peut être appelée à chaque
démarrage sans dupliquer les données.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.config.constants import (
    AUDIT_MIGRATION,
    AUDIT_SYSTEM_INIT,
    DEFAULT_ADMIN_FULL_NAME,
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    DEFAULT_APP_SETTINGS,
    DEFAULT_CLASSES,
    DEFAULT_PAYMENT_METHODS,
    DEFAULT_SUBJECTS,
    FIRST_SCHOOL_YEAR,
    ROLE_ADMIN,
)
from app.database.database import Database
from app.database.migrations import (
    CURRENT_SCHEMA_VERSION,
    SchemaVersionError,
    needs_migration,
    read_schema_version,
    run_migrations,
)
from app.models import AppSetting, AuditLog, Base, PaymentMethod, SchoolClass, SchoolYear, Subject, Term, User
from app.models.term import default_terms
from app.utils.security import hash_password

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InitReport:
    fresh_database: bool
    schema_version: int
    admin_created: bool
    migrated_from: int | None = None
    migration_backup: Path | None = None


def _seed_admin(session: Session) -> bool:
    has_user = session.scalar(select(User.id).limit(1)) is not None
    if has_user:
        return False
    admin = User(
        username=DEFAULT_ADMIN_USERNAME,
        password_hash=hash_password(DEFAULT_ADMIN_PASSWORD),
        full_name=DEFAULT_ADMIN_FULL_NAME,
        role=ROLE_ADMIN,
        is_active=True,
        must_change_password=True,
    )
    session.add(admin)
    session.flush()
    session.add(
        AuditLog(
            user_id=None,
            username="system",
            action=AUDIT_SYSTEM_INIT,
            entity_type="user",
            entity_id=admin.id,
            description="Création du compte administrateur initial.",
        )
    )
    logger.warning(
        "Compte administrateur initial créé (%s). Changez le mot de passe.",
        DEFAULT_ADMIN_USERNAME,
    )
    return True


def _seed_payment_methods(session: Session) -> None:
    existing = set(session.scalars(select(PaymentMethod.name)))
    for order, name in enumerate(DEFAULT_PAYMENT_METHODS, start=1):
        if name not in existing:
            session.add(PaymentMethod(name=name, sort_order=order, is_active=True))


def _seed_app_settings(session: Session) -> None:
    existing = set(session.scalars(select(AppSetting.key)))
    for key, value in DEFAULT_APP_SETTINGS.items():
        if key not in existing:
            session.add(AppSetting(key=key, value=value))


def current_school_year_start(today: date | None = None) -> int:
    """Année de début de l'année scolaire en cours (rentrée en septembre ; dès août on bascule)."""
    today = today or date.today()
    return today.year if today.month >= 8 else today.year - 1


def _seed_school_years(session: Session, today: date | None = None) -> None:
    """Crée les années de 2025-2026 jusqu'à l'année suivant l'année en cours (sans rien modifier).

    Si aucune année n'est active, l'année en cours devient active.
    """
    current_start = current_school_year_start(today)
    existing = {year.label: year for year in session.scalars(select(SchoolYear))}
    for start in range(FIRST_SCHOOL_YEAR, current_start + 2):
        label = f"{start}-{start + 1}"
        if label not in existing:
            year = SchoolYear(label=label, start_date=date(start, 9, 1), end_date=date(start + 1, 7, 31),
                              is_active=False)
            session.add(year)
            existing[label] = year
    session.flush()
    if not any(year.is_active for year in existing.values()):
        current = existing.get(f"{current_start}-{current_start + 1}")
        if current is not None:
            current.is_active = True


def _seed_classes(session: Session) -> None:
    """Classes du primaire (CP1 à CM2), seulement si aucune classe n'existe."""
    if session.scalar(select(SchoolClass.id).limit(1)) is not None:
        return
    for name, level in DEFAULT_CLASSES:
        session.add(SchoolClass(name=name, level=level, is_active=True))


def _seed_terms(session: Session) -> None:
    """Trois trimestres pour chaque année scolaire qui n'en a pas encore."""
    with_terms = set(session.scalars(select(Term.school_year_id).distinct()))
    for year in session.scalars(select(SchoolYear)):
        if year.id not in with_terms:
            session.add_all(default_terms(year))


def _seed_subjects(session: Session) -> None:
    """Matières usuelles du primaire, seulement si aucune matière n'existe."""
    if session.scalar(select(Subject.id).limit(1)) is not None:
        return
    for code, name in DEFAULT_SUBJECTS:
        session.add(Subject(code=code, name=name, is_active=True))


def backup_before_migration(database: Database, backup_dir: Path, version: int) -> Path:
    """Copie intégrale de la base avant migration (API de sauvegarde SQLite)."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    base = f"avant_migration_v{version}_vers_v{CURRENT_SCHEMA_VERSION}_{stamp}"
    target = backup_dir / f"{base}.db"
    counter = 1
    while target.exists():
        target = backup_dir / f"{base}_{counter}.db"
        counter += 1
    raw = database.engine.raw_connection()
    try:
        destination = sqlite3.connect(target)
        try:
            raw.driver_connection.backup(destination)
        finally:
            destination.close()
    finally:
        raw.close()
    logger.warning("Sauvegarde avant migration : %s", target)
    return target


def initialize_database(
    database: Database, seed_reference: bool = True, today: date | None = None,
    backup_dir: Path | None = None,
) -> InitReport:
    """Crée les tables manquantes, applique les migrations et les données de base.

    ``seed_reference`` : crée aussi les années scolaires (avec leurs trimestres),
    les classes et les matières par défaut.
    ``backup_dir`` : si une migration est nécessaire, la base y est d'abord copiée.
    """
    existing_tables = set(inspect(database.engine).get_table_names())
    fresh = "users" not in existing_tables
    previous = read_schema_version(database.engine)
    # Contrôle avant toute écriture : une base plus récente ne doit pas être modifiée.
    if previous > CURRENT_SCHEMA_VERSION:
        raise SchemaVersionError(
            f"La base de données est en version {previous}, "
            f"mais cette application ne gère que la version {CURRENT_SCHEMA_VERSION}. "
            "Mettez à jour SYSGEST-SCOL."
        )
    migrating = needs_migration(previous, fresh)
    migration_backup = None
    if migrating and backup_dir is not None:
        migration_backup = backup_before_migration(database, backup_dir, previous)

    Base.metadata.create_all(database.engine)
    version = run_migrations(database.engine, fresh_database=fresh)

    with database.session_scope() as session:
        admin_created = _seed_admin(session)
        _seed_payment_methods(session)
        _seed_app_settings(session)
        if seed_reference:
            _seed_school_years(session, today)
            session.flush()
            _seed_terms(session)
            _seed_classes(session)
            _seed_subjects(session)
        if migrating:
            detail = f" Copie de sécurité : {migration_backup.name}." if migration_backup else ""
            session.add(AuditLog(
                user_id=None, username="system", action=AUDIT_MIGRATION,
                description=f"Base mise à jour de la version {previous} à la version {version}.{detail}",
            ))

    logger.info(
        "Base de données prête (%s, schéma v%s)",
        "nouvelle" if fresh else "existante",
        version,
    )
    return InitReport(
        fresh_database=fresh, schema_version=version, admin_created=admin_created,
        migrated_from=previous if migrating else None, migration_backup=migration_backup,
    )
