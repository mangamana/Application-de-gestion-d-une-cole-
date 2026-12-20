"""Frais de scolarité par classe et par année."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config.constants import AUDIT_FEE_UPDATE
from app.database.database import Database
from app.exceptions import NotFoundError, ValidationError
from app.models import SchoolClass, SchoolYear, TuitionFee
from app.services.audit_service import log_action
from app.services.permissions import PERM_FEES_MANAGE, CurrentUser, require_permission
from app.services.school_service import class_sort_key
from app.utils.formatters import format_money
from app.utils.validators import optional_text, parse_amount


@dataclass(frozen=True)
class FeeRow:
    class_id: int
    class_name: str
    level: str
    series: str | None
    fee_id: int | None
    amount: int | None
    description: str | None
    is_active: bool = True


def get_fee_amount(session: Session, class_id: int, year_id: int) -> int | None:
    return session.scalar(
        select(TuitionFee.amount).where(
            TuitionFee.class_id == class_id, TuitionFee.school_year_id == year_id
        )
    )


class TuitionService:
    def __init__(self, database: Database) -> None:
        self._db = database

    def list_fees(self, year_id: int) -> list[FeeRow]:
        with self._db.session_scope() as session:
            fees = {
                fee.class_id: fee
                for fee in session.scalars(select(TuitionFee).where(TuitionFee.school_year_id == year_id))
            }
            classes = [
                c for c in session.scalars(select(SchoolClass)).all() if c.is_active or c.id in fees
            ]
            rows = []
            for klass in sorted(classes, key=class_sort_key):
                fee = fees.get(klass.id)
                rows.append(
                    FeeRow(
                        class_id=klass.id,
                        class_name=klass.name,
                        level=klass.level,
                        series=klass.series,
                        fee_id=fee.id if fee else None,
                        amount=fee.amount if fee else None,
                        description=fee.description if fee else None,
                        is_active=klass.is_active,
                    )
                )
            return rows

    def get_fee(self, class_id: int, year_id: int) -> int | None:
        with self._db.session_scope() as session:
            return get_fee_amount(session, class_id, year_id)

    def set_fee(
        self, actor: CurrentUser, class_id: int, year_id: int, amount: object,
        description: str | None = None,
    ) -> TuitionFee:
        require_permission(actor, PERM_FEES_MANAGE)
        value = parse_amount(amount, "Montant de la scolarité")
        with self._db.session_scope() as session:
            klass = session.get(SchoolClass, class_id)
            year = session.get(SchoolYear, year_id)
            if klass is None or year is None:
                raise NotFoundError("Classe ou année scolaire introuvable.")
            fee = session.scalar(
                select(TuitionFee).where(
                    TuitionFee.class_id == class_id, TuitionFee.school_year_id == year_id
                )
            )
            old = fee.amount if fee else None
            if fee is None:
                fee = TuitionFee(class_id=class_id, school_year_id=year_id, amount=value)
                session.add(fee)
            fee.amount = value
            fee.description = optional_text(description, "Description", 255)
            session.flush()
            change = f"{format_money(old, sep=' ')} → " if old is not None else ""
            log_action(
                session, actor, AUDIT_FEE_UPDATE,
                f"{klass.name} {year.label} : {change}{format_money(value, sep=' ')}.",
                "tuition_fee", fee.id,
            )
            return fee

    def set_fees(
        self, actor: CurrentUser, year_id: int, amounts: dict[int, object], description: str | None = None
    ) -> int:
        """Fixe les montants de plusieurs classes en une seule transaction.

        ``amounts`` : {class_id: montant}. Une valeur vide est ignorée (montant inchangé).
        Tous les montants sont validés avant toute écriture. Retourne le nombre de classes modifiées.
        """
        require_permission(actor, PERM_FEES_MANAGE)
        with self._db.session_scope() as session:
            year = session.get(SchoolYear, year_id)
            if year is None:
                raise NotFoundError("Année scolaire introuvable.")
            classes = {c.id: c for c in session.scalars(select(SchoolClass).where(SchoolClass.id.in_(amounts)))}
            parsed: dict[int, int] = {}
            for class_id, value in amounts.items():
                if value is None or not str(value).strip():
                    continue
                klass = classes.get(class_id)
                if klass is None:
                    raise NotFoundError("Classe introuvable.")
                try:
                    parsed[class_id] = parse_amount(value, "Montant de la scolarité")
                except ValidationError as exc:
                    raise ValidationError(f"{klass.name} : {exc}") from None

            existing = {
                fee.class_id: fee
                for fee in session.scalars(select(TuitionFee).where(TuitionFee.school_year_id == year_id))
            }
            changed = 0
            for class_id, amount in parsed.items():
                fee = existing.get(class_id)
                if fee is not None and fee.amount == amount:
                    continue
                old = fee.amount if fee else None
                if fee is None:
                    fee = TuitionFee(class_id=class_id, school_year_id=year_id, amount=amount,
                                     description=optional_text(description, "Description", 255))
                    session.add(fee)
                fee.amount = amount
                session.flush()
                change = f"{format_money(old, sep=' ')} → " if old is not None else ""
                log_action(
                    session, actor, AUDIT_FEE_UPDATE,
                    f"{classes[class_id].name} {year.label} : {change}{format_money(amount, sep=' ')}.",
                    "tuition_fee", fee.id,
                )
                changed += 1
            return changed

    def copy_fees(self, actor: CurrentUser, from_year_id: int, to_year_id: int) -> int:
        """Recopie les frais d'une année vers une autre sans écraser l'existant."""
        require_permission(actor, PERM_FEES_MANAGE)
        if from_year_id == to_year_id:
            return 0
        with self._db.session_scope() as session:
            source = session.scalars(
                select(TuitionFee).where(TuitionFee.school_year_id == from_year_id)
            ).all()
            existing = set(
                session.scalars(
                    select(TuitionFee.class_id).where(TuitionFee.school_year_id == to_year_id)
                )
            )
            copied = 0
            for fee in source:
                if fee.class_id in existing:
                    continue
                session.add(
                    TuitionFee(
                        class_id=fee.class_id,
                        school_year_id=to_year_id,
                        amount=fee.amount,
                        description=fee.description,
                    )
                )
                copied += 1
            if copied:
                log_action(session, actor, AUDIT_FEE_UPDATE, f"{copied} frais recopiés.")
            return copied
