"""Informations sur l'état de la base (utilisées par l'écran d'accueil)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select

from app.database.database import Database
from app.database.migrations import get_schema_version
from app.models import (
    Enrollment,
    Payment,
    Receipt,
    SchoolClass,
    SchoolYear,
    Student,
    User,
)


@dataclass(frozen=True)
class DatabaseOverview:
    db_path: Path | None
    size_bytes: int
    schema_version: int
    active_school_year: str | None
    students: int
    classes: int
    school_years: int
    enrollments: int
    payments: int
    receipts: int
    users: int


def get_database_overview(database: Database) -> DatabaseOverview:
    """Compte les enregistrements réels de chaque table principale."""
    with database.session_scope() as session:
        def count(stmt) -> int:
            return int(session.scalar(stmt) or 0)

        overview_counts = {
            "students": count(
                select(func.count(Student.id)).where(Student.is_active.is_(True))
            ),
            "classes": count(
                select(func.count(SchoolClass.id)).where(SchoolClass.is_active.is_(True))
            ),
            "school_years": count(select(func.count(SchoolYear.id))),
            "enrollments": count(select(func.count(Enrollment.id))),
            "payments": count(
                select(func.count(Payment.id)).where(Payment.is_cancelled.is_(False))
            ),
            "receipts": count(select(func.count(Receipt.id))),
            "users": count(select(func.count(User.id)).where(User.is_active.is_(True))),
        }
        active_year = session.scalar(
            select(SchoolYear.label).where(SchoolYear.is_active.is_(True))
        )
        schema_version = get_schema_version(session.connection())

    db_path = database.database_path
    size = db_path.stat().st_size if db_path and db_path.exists() else 0

    return DatabaseOverview(
        db_path=db_path,
        size_bytes=size,
        schema_version=schema_version,
        active_school_year=active_year,
        **overview_counts,
    )
