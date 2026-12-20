"""Migrations de schéma basées sur ``PRAGMA user_version``.

* Une base neuve est créée par ``Base.metadata.create_all`` puis marquée
  directement à la version courante.
* Une base existante : ``create_all`` ajoute d'abord les tables nouvelles, puis
  chaque étape de ``MIGRATIONS`` modifie les tables existantes (colonnes,
  contraintes). Toutes les étapes s'exécutent dans **une seule transaction**,
  clés étrangères suspendues (indispensable pour reconstruire une table) ;
  l'intégrité référentielle est vérifiée avant la validation.
* Pour faire évoluer le schéma : incrémenter ``CURRENT_SCHEMA_VERSION`` et
  ajouter ``{n: _migrate_to_n}``. Chaque fonction reçoit une connexion sqlite3.
* Aucune donnée n'est jamais supprimée.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable

from sqlalchemy import Engine, Table
from sqlalchemy.dialects import sqlite
from sqlalchemy.schema import CreateIndex, CreateTable

logger = logging.getLogger(__name__)

CURRENT_SCHEMA_VERSION = 3


class SchemaVersionError(RuntimeError):
    """La base provient d'une version plus récente de l'application."""


class MigrationError(RuntimeError):
    """Une migration a échoué : la base est restée dans son état précédent."""


def get_schema_version(connection) -> int:
    """Accepte une connexion SQLAlchemy ou sqlite3."""
    if isinstance(connection, sqlite3.Connection):
        return int(connection.execute("PRAGMA user_version").fetchone()[0] or 0)
    return int(connection.exec_driver_sql("PRAGMA user_version").scalar() or 0)


def read_schema_version(engine: Engine) -> int:
    with engine.connect() as connection:
        return get_schema_version(connection)


# ---------------------------------------------------------------------------- outils
def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]


def _add_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    if column not in _columns(conn, table):
        conn.execute(f'ALTER TABLE "{table}" ADD COLUMN {column} {ddl}')


def _create_index(conn: sqlite3.Connection, table: Table, column: str) -> None:
    for index in table.indexes:
        if [c.name for c in index.columns] == [column]:
            ddl = str(CreateIndex(index).compile(dialect=sqlite.dialect()))
            conn.execute(ddl.replace("CREATE INDEX", "CREATE INDEX IF NOT EXISTS", 1))


def _rebuild_table(conn: sqlite3.Connection, table: Table, defaults: dict[str, str]) -> None:
    """Reconstruit ``table`` d'après le modèle actuel en conservant toutes les lignes.

    Procédure officielle SQLite (créer, copier, supprimer, renommer) : seule façon
    de modifier une contrainte CHECK. ``defaults`` : valeur SQL des nouvelles colonnes.
    """
    name = table.name
    temporary = f"{name}__new"
    ddl = str(CreateTable(table).compile(dialect=sqlite.dialect())).strip()
    prefix = f"CREATE TABLE {name} "
    if not ddl.startswith(prefix):
        raise MigrationError(f"DDL inattendu pour la table {name}.")
    conn.execute(f'CREATE TABLE "{temporary}" ' + ddl[len(prefix):])

    old_columns = set(_columns(conn, name))
    targets, sources = [], []
    for column in table.columns:
        if column.name in old_columns:
            targets.append(column.name)
            sources.append(f'"{column.name}"')
        elif column.name in defaults:
            targets.append(column.name)
            sources.append(defaults[column.name])
    conn.execute(
        f'INSERT INTO "{temporary}" ({", ".join(targets)}) SELECT {", ".join(sources)} FROM "{name}"'
    )
    before = conn.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
    after = conn.execute(f'SELECT count(*) FROM "{temporary}"').fetchone()[0]
    if before != after:
        raise MigrationError(f"Copie incomplète de la table {name} ({after}/{before} lignes).")
    conn.execute(f'DROP TABLE "{name}"')
    conn.execute(f'ALTER TABLE "{temporary}" RENAME TO "{name}"')
    for index in table.indexes:
        conn.execute(str(CreateIndex(index).compile(dialect=sqlite.dialect())))


# ---------------------------------------------------------------------------- étapes
def _migrate_to_2(conn: sqlite3.Connection) -> None:
    """Modules pédagogiques et logistiques.

    * élèves : adresse du parent et photo ;
    * classes : enseignant titulaire ;
    * utilisateurs : rôles Enseignant et Secrétaire, lien enseignant, thème clair/sombre.
    (Les tables nouvelles — enseignants, notes, bibliothèque… — sont créées par create_all.)
    """
    from app.models import SchoolClass, User

    _add_column(conn, "students", "guardian_address", "VARCHAR(255)")
    _add_column(conn, "students", "photo", "BLOB")
    _add_column(conn, "classes", "head_teacher_id",
                "INTEGER REFERENCES teachers (id) ON DELETE SET NULL")
    _create_index(conn, SchoolClass.__table__, "head_teacher_id")
    _rebuild_table(conn, User.__table__, {"teacher_id": "NULL", "ui_theme": "'light'"})


def _migrate_to_3(conn: sqlite3.Connection) -> None:
    """Moyennes sur 10 : les bulletins déjà archivés gardent leur moyenne, marquée « sur 20 »."""
    _add_column(conn, "report_cards", "average_on", "FLOAT NOT NULL DEFAULT 20")


MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]] = {
    2: _migrate_to_2,
    3: _migrate_to_3,
}


# ---------------------------------------------------------------------------- exécution
def needs_migration(version: int, fresh_database: bool) -> bool:
    return not fresh_database and version < CURRENT_SCHEMA_VERSION


def run_migrations(engine: Engine, fresh_database: bool) -> int:
    """Met le schéma à jour et retourne la version finale."""
    raw = engine.raw_connection()
    try:
        conn: sqlite3.Connection = raw.driver_connection
        version = get_schema_version(conn)
        if version > CURRENT_SCHEMA_VERSION:
            raise SchemaVersionError(
                f"La base de données est en version {version}, "
                f"mais cette application ne gère que la version {CURRENT_SCHEMA_VERSION}. "
                "Mettez à jour SYSGEST-SCOL."
            )
        if fresh_database:
            conn.execute(f"PRAGMA user_version = {CURRENT_SCHEMA_VERSION}")
            conn.commit()
            return CURRENT_SCHEMA_VERSION
        if version >= CURRENT_SCHEMA_VERSION:
            return version
        # Version 0 sur une base existante = schéma initial créé avant le versionnage.
        start = max(version, 1)

        isolation = conn.isolation_level
        conn.commit()
        conn.isolation_level = None  # transaction pilotée explicitement
        try:
            conn.execute("PRAGMA foreign_keys = OFF")  # sans effet dans une transaction : avant BEGIN
            conn.execute("BEGIN IMMEDIATE")
            try:
                for target in range(start + 1, CURRENT_SCHEMA_VERSION + 1):
                    logger.info("Migration du schéma vers la version %s", target)
                    MIGRATIONS[target](conn)
                problems = conn.execute("PRAGMA foreign_key_check").fetchall()
                if problems:
                    raise MigrationError(f"Références invalides après migration : {problems[:5]}")
                conn.execute(f"PRAGMA user_version = {CURRENT_SCHEMA_VERSION}")
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                logger.exception("Migration annulée : la base est inchangée")
                raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.isolation_level = isolation
        logger.info("Schéma migré de la version %s à la version %s", version, CURRENT_SCHEMA_VERSION)
        return CURRENT_SCHEMA_VERSION
    finally:
        raw.close()
