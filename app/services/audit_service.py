"""Journal d'audit : qui a fait quoi, et quand."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.config.constants import AUDIT_ACTION_LABELS
from app.database.database import Database
from app.models import AuditLog, Enrollment, Payment, Receipt
from app.services.permissions import PERM_AUDIT_VIEW, CurrentUser, require_permission


@dataclass(frozen=True)
class AuditRow:
    id: int
    created_at: datetime
    username: str
    action: str
    action_label: str
    entity_type: str | None
    entity_id: int | None
    description: str


def _audit_row(log: AuditLog) -> AuditRow:
    return AuditRow(
        id=log.id,
        created_at=log.created_at,
        username=log.username or "",
        action=log.action,
        action_label=AUDIT_ACTION_LABELS.get(log.action, log.action),
        entity_type=log.entity_type,
        entity_id=log.entity_id,
        description=log.description or "",
    )


def log_action(
    session: Session,
    actor: CurrentUser | None,
    action: str,
    description: str | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
) -> None:
    """Ajoute une ligne d'audit dans la transaction en cours."""
    session.add(
        AuditLog(
            user_id=actor.id if actor else None,
            username=actor.username if actor else "system",
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            description=description,
        )
    )


class AuditService:
    def __init__(self, database: Database) -> None:
        self._db = database

    def record(
        self,
        actor: CurrentUser | None,
        action: str,
        description: str | None = None,
        entity_type: str | None = None,
        entity_id: int | None = None,
    ) -> None:
        with self._db.session_scope() as session:
            log_action(session, actor, action, description, entity_type, entity_id)

    def list_logs(
        self,
        actor: CurrentUser,
        *,
        action: str | None = None,
        query: str = "",
        date_from: date | None = None,
        date_to: date | None = None,
        limit: int = 2000,
    ) -> list[AuditRow]:
        require_permission(actor, PERM_AUDIT_VIEW)
        stmt = select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        if action:
            stmt = stmt.where(AuditLog.action == action)
        if date_from:
            stmt = stmt.where(AuditLog.created_at >= datetime.combine(date_from, time.min))
        if date_to:
            stmt = stmt.where(AuditLog.created_at <= datetime.combine(date_to, time.max))
        text = query.strip()
        if text:
            like = f"%{text}%"
            stmt = stmt.where(
                or_(AuditLog.username.ilike(like), AuditLog.description.ilike(like))
            )
        with self._db.session_scope() as session:
            logs = session.scalars(stmt.limit(limit)).all()
            return [_audit_row(log) for log in logs]

    def list_for_entity(self, actor: CurrentUser, entity_type: str, entity_id: int,
                        limit: int = 500) -> list[AuditRow]:
        require_permission(actor, PERM_AUDIT_VIEW)
        stmt = (select(AuditLog).where(AuditLog.entity_type == entity_type, AuditLog.entity_id == entity_id)
                .order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit))
        with self._db.session_scope() as session:
            return [_audit_row(log) for log in session.scalars(stmt)]

    def list_for_student(self, actor: CurrentUser, student_id: int, limit: int = 500) -> list[AuditRow]:
        """Actions concernant un élève : fiche, photo, inscriptions, paiements et reçus."""
        require_permission(actor, PERM_AUDIT_VIEW)
        with self._db.session_scope() as session:
            enrollment_ids = select(Enrollment.id).where(Enrollment.student_id == student_id)
            payment_ids = select(Payment.id).where(Payment.enrollment_id.in_(enrollment_ids))
            receipt_ids = select(Receipt.id).where(Receipt.payment_id.in_(payment_ids))
            stmt = (
                select(AuditLog)
                .where(or_(
                    and_(AuditLog.entity_type == "student", AuditLog.entity_id == student_id),
                    and_(AuditLog.entity_type == "enrollment", AuditLog.entity_id.in_(enrollment_ids)),
                    and_(AuditLog.entity_type == "payment", AuditLog.entity_id.in_(payment_ids)),
                    and_(AuditLog.entity_type == "receipt", AuditLog.entity_id.in_(receipt_ids)),
                ))
                .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                .limit(limit)
            )
            return [_audit_row(log) for log in session.scalars(stmt)]

