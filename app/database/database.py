"""Moteur SQLAlchemy, sessions et accès global à la base de données."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger(__name__)


def _configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    # SQLite n'applique les clés étrangères que si on le demande explicitement.
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.execute("PRAGMA busy_timeout = 5000")
    cursor.close()


class Database:
    """Encapsule le moteur et la fabrique de sessions."""

    def __init__(self, url: str | URL, echo: bool = False) -> None:
        self.url = make_url(url)
        is_sqlite = self.url.get_backend_name() == "sqlite"

        connect_args = {"check_same_thread": False} if is_sqlite else {}
        self.engine: Engine = create_engine(self.url, echo=echo, connect_args=connect_args)
        if is_sqlite:
            event.listen(self.engine, "connect", _configure_sqlite_connection)

        self._session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)

    @property
    def database_path(self) -> Path | None:
        if self.url.get_backend_name() != "sqlite" or not self.url.database:
            return None
        if self.url.database == ":memory:":
            return None
        return Path(self.url.database)

    def new_session(self) -> Session:
        return self._session_factory()

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        """Transaction : commit si tout se passe bien, rollback sinon."""
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception as exc:
            session.rollback()
            from app.exceptions import AppError

            if isinstance(exc, AppError):  # refus prévu (saisie, règle métier) : une ligne suffit
                logger.info("Opération refusée : %s", exc)
            else:
                logger.exception("Transaction annulée (rollback)")
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        self.engine.dispose()


_database: Database | None = None


def set_database(database: Database | None) -> None:
    global _database
    if _database is not None and _database is not database:
        _database.dispose()
    _database = database


def get_database() -> Database:
    if _database is None:
        raise RuntimeError("La base de données n'a pas été initialisée.")
    return _database
