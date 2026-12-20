"""Matériel scolaire : catégories, articles (état, emplacement, responsable), entrées / sorties.

Chaque mouvement met à jour la quantité de l'article dans la même transaction ;
une sortie ne peut jamais rendre le stock négatif.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import aliased

from app.config.constants import (
    AUDIT_EQUIPMENT_DELETE,
    AUDIT_EQUIPMENT_MOVEMENT,
    AUDIT_EQUIPMENT_UPDATE,
    EQUIPMENT_CONDITION_LABELS,
    EQUIPMENT_CONDITIONS,
    EQUIPMENT_GOOD,
    MOVEMENT_IN,
    MOVEMENT_OUT,
    MOVEMENT_TYPE_LABELS,
    MOVEMENT_TYPES,
)
from app.database.database import Database
from app.exceptions import BusinessRuleError, NotFoundError, ValidationError
from app.models import EquipmentCategory, EquipmentMovement, SchoolEquipment, User
from app.services.audit_service import log_action
from app.services.permissions import PERM_EQUIPMENT_MANAGE, PERM_EQUIPMENT_VIEW, CurrentUser, require_permission
from app.utils.validators import optional_text, parse_date, require_text

EQUIPMENT_CODE_PREFIX = "MAT"


@dataclass(frozen=True)
class EquipmentData:
    code: str
    name: str
    category_id: int | None = None
    condition: str = EQUIPMENT_GOOD
    location: str | None = None
    responsible: str | None = None
    notes: str | None = None


@dataclass(frozen=True)
class EquipmentRow:
    id: int
    code: str
    name: str
    category_id: int | None
    category: str | None
    quantity: int
    condition: str
    location: str | None
    responsible: str | None
    notes: str | None
    is_active: bool

    @property
    def condition_label(self) -> str:
        return EQUIPMENT_CONDITION_LABELS.get(self.condition, self.condition)


@dataclass(frozen=True)
class MovementRow:
    id: int
    equipment_id: int
    equipment_code: str
    equipment_name: str
    movement_type: str
    quantity: int
    movement_date: date
    reason: str | None
    person: str | None
    recorded_by: str | None

    @property
    def type_label(self) -> str:
        return MOVEMENT_TYPE_LABELS.get(self.movement_type, self.movement_type)


def validate_equipment(data: EquipmentData) -> EquipmentData:
    if data.condition not in EQUIPMENT_CONDITIONS:
        raise ValidationError("État du matériel invalide.")
    return replace(data, code=require_text(data.code, "Code", 30).upper(), name=require_text(data.name, "Désignation", 150),
                   location=optional_text(data.location, "Emplacement", 100),
                   responsible=optional_text(data.responsible, "Responsable", 150),
                   notes=optional_text(data.notes, "Remarques", 1000))


class EquipmentService:
    def __init__(self, database: Database) -> None:
        self._db = database

    # ------------------------------------------------------------ catégories
    def list_categories(self) -> list[tuple[int, str]]:
        with self._db.session_scope() as session:
            return [(c.id, c.name) for c in session.scalars(select(EquipmentCategory).order_by(EquipmentCategory.name))]

    def save_category(self, actor: CurrentUser, name: str, category_id: int | None = None) -> int:
        require_permission(actor, PERM_EQUIPMENT_MANAGE)
        clean = require_text(name, "Catégorie", 100)
        with self._db.session_scope() as session:
            if session.scalar(select(EquipmentCategory.id).where(
                    func.lower(EquipmentCategory.name) == clean.lower(), EquipmentCategory.id != (category_id or 0))):
                raise ValidationError(f"La catégorie « {clean} » existe déjà.")
            category = session.get(EquipmentCategory, category_id) if category_id else EquipmentCategory()
            if category is None:
                raise NotFoundError("Catégorie introuvable.")
            category.name = clean
            session.add(category)
            session.flush()
            log_action(session, actor, AUDIT_EQUIPMENT_UPDATE, f"Catégorie de matériel « {clean} ».")
            return category.id

    def delete_category(self, actor: CurrentUser, category_id: int) -> None:
        require_permission(actor, PERM_EQUIPMENT_MANAGE)
        with self._db.session_scope() as session:
            category = session.get(EquipmentCategory, category_id)
            if category is None:
                raise NotFoundError("Catégorie introuvable.")
            name = category.name
            session.delete(category)
            log_action(session, actor, AUDIT_EQUIPMENT_DELETE, f"Catégorie de matériel « {name} » supprimée.")

    # ------------------------------------------------------------ articles
    def list_items(self, query: str = "", category_id: int | None = None, condition: str | None = None,
                   include_inactive: bool = False) -> list[EquipmentRow]:
        stmt = (select(SchoolEquipment, EquipmentCategory.name)
                .outerjoin(EquipmentCategory, EquipmentCategory.id == SchoolEquipment.category_id)
                .order_by(SchoolEquipment.name))
        if not include_inactive:
            stmt = stmt.where(SchoolEquipment.is_active.is_(True))
        if category_id:
            stmt = stmt.where(SchoolEquipment.category_id == category_id)
        if condition:
            stmt = stmt.where(SchoolEquipment.condition == condition)
        for term in query.split():
            like = f"%{term}%"
            stmt = stmt.where(or_(SchoolEquipment.name.ilike(like), SchoolEquipment.code.ilike(like),
                                  SchoolEquipment.location.ilike(like), SchoolEquipment.responsible.ilike(like)))
        with self._db.session_scope() as session:
            return [EquipmentRow(e.id, e.code, e.name, e.category_id, category, e.quantity, e.condition, e.location,
                                 e.responsible, e.notes, e.is_active) for e, category in session.execute(stmt)]

    def get_item(self, item_id: int) -> EquipmentRow:
        row = next((r for r in self.list_items(include_inactive=True) if r.id == item_id), None)
        if row is None:
            raise NotFoundError("Matériel introuvable.")
        return row

    def suggest_code(self) -> str:
        prefix = f"{EQUIPMENT_CODE_PREFIX}-"
        with self._db.session_scope() as session:
            codes = session.scalars(select(SchoolEquipment.code).where(SchoolEquipment.code.like(f"{prefix}%"))).all()
        numbers = [int(c[len(prefix):]) for c in codes if c[len(prefix):].isdigit()]
        return f"{prefix}{(max(numbers) + 1 if numbers else 1):04d}"

    def save_item(self, actor: CurrentUser, data: EquipmentData, item_id: int | None = None,
                  initial_quantity: int = 0) -> int:
        """Crée ou modifie un article. À la création, ``initial_quantity`` est enregistrée comme une entrée."""
        require_permission(actor, PERM_EQUIPMENT_MANAGE)
        clean = validate_equipment(data)
        if initial_quantity < 0:
            raise ValidationError("La quantité initiale ne peut pas être négative.")
        with self._db.session_scope() as session:
            if session.scalar(select(SchoolEquipment.id).where(
                    func.upper(SchoolEquipment.code) == clean.code, SchoolEquipment.id != (item_id or 0))):
                raise ValidationError(f"Le code « {clean.code} » est déjà utilisé.")
            if clean.category_id and session.get(EquipmentCategory, clean.category_id) is None:
                raise NotFoundError("Catégorie introuvable.")
            item = session.get(SchoolEquipment, item_id) if item_id else SchoolEquipment(is_active=True, quantity=0)
            if item is None:
                raise NotFoundError("Matériel introuvable.")
            for key in ("code", "name", "category_id", "condition", "location", "responsible", "notes"):
                setattr(item, key, getattr(clean, key))
            session.add(item)
            session.flush()
            if item_id is None and initial_quantity:
                item.quantity = initial_quantity
                session.add(EquipmentMovement(equipment_id=item.id, movement_type=MOVEMENT_IN,
                                              quantity=initial_quantity, reason="Stock initial",
                                              recorded_by=actor.id))
            log_action(session, actor, AUDIT_EQUIPMENT_UPDATE, f"Matériel {clean.code} « {clean.name} » "
                       f"({EQUIPMENT_CONDITION_LABELS[clean.condition]}).", "equipment", item.id)
            return item.id

    def set_item_active(self, actor: CurrentUser, item_id: int, active: bool) -> None:
        require_permission(actor, PERM_EQUIPMENT_MANAGE)
        with self._db.session_scope() as session:
            item = session.get(SchoolEquipment, item_id)
            if item is None:
                raise NotFoundError("Matériel introuvable.")
            item.is_active = active
            log_action(session, actor, AUDIT_EQUIPMENT_UPDATE,
                       f"Matériel {item.code} {'réactivé' if active else 'archivé'}.", "equipment", item.id)

    def delete_item(self, actor: CurrentUser, item_id: int) -> None:
        require_permission(actor, PERM_EQUIPMENT_MANAGE)
        with self._db.session_scope() as session:
            item = session.get(SchoolEquipment, item_id)
            if item is None:
                raise NotFoundError("Matériel introuvable.")
            moves = session.scalar(select(func.count(EquipmentMovement.id)).where(
                EquipmentMovement.equipment_id == item_id))
            if moves:
                raise BusinessRuleError(f"« {item.name} » a {moves} mouvement(s) enregistrés : archivez-le plutôt.")
            description = f"Matériel {item.code} « {item.name} » supprimé."
            session.delete(item)
            log_action(session, actor, AUDIT_EQUIPMENT_DELETE, description, "equipment", item_id)

    # ------------------------------------------------------------ mouvements
    def record_movement(self, actor: CurrentUser, item_id: int, movement_type: str, quantity: int,
                        movement_date: object = None, reason: str | None = None, person: str | None = None) -> int:
        require_permission(actor, PERM_EQUIPMENT_MANAGE)
        if movement_type not in MOVEMENT_TYPES:
            raise ValidationError("Type de mouvement invalide : entrée ou sortie.")
        try:
            amount = int(quantity)
        except (TypeError, ValueError):
            raise ValidationError("La quantité doit être un nombre entier.") from None
        if amount <= 0:
            raise ValidationError("La quantité doit être strictement positive.")
        when = parse_date(movement_date or date.today(), "Date du mouvement", required=True)
        if when > date.today():
            raise ValidationError("La date du mouvement ne peut pas être dans le futur.")
        with self._db.session_scope() as session:
            item = session.get(SchoolEquipment, item_id)
            if item is None:
                raise NotFoundError("Matériel introuvable.")
            if movement_type == MOVEMENT_OUT and amount > item.quantity:
                raise BusinessRuleError(f"Stock insuffisant : {item.quantity} « {item.name} » disponible(s), "
                                        f"sortie demandée : {amount}.")
            item.quantity += amount if movement_type == MOVEMENT_IN else -amount
            movement = EquipmentMovement(equipment_id=item.id, movement_type=movement_type, quantity=amount,
                                         movement_date=when, reason=optional_text(reason, "Motif", 255),
                                         person=optional_text(person, "Personne", 150), recorded_by=actor.id)
            session.add(movement)
            session.flush()
            log_action(session, actor, AUDIT_EQUIPMENT_MOVEMENT,
                       f"{MOVEMENT_TYPE_LABELS[movement_type]} de {amount} « {item.name} » (stock : {item.quantity}).",
                       "equipment", item.id)
            return movement.id

    def list_movements(self, actor: CurrentUser | None = None, item_id: int | None = None,
                       movement_type: str | None = None, date_from: date | None = None,
                       date_to: date | None = None) -> list[MovementRow]:
        if actor is not None:
            require_permission(actor, PERM_EQUIPMENT_VIEW)
        recorder = aliased(User)
        stmt = (select(EquipmentMovement, SchoolEquipment.code, SchoolEquipment.name, recorder.full_name)
                .join(SchoolEquipment, SchoolEquipment.id == EquipmentMovement.equipment_id)
                .outerjoin(recorder, recorder.id == EquipmentMovement.recorded_by)
                .order_by(EquipmentMovement.movement_date.desc(), EquipmentMovement.id.desc()))
        if item_id:
            stmt = stmt.where(EquipmentMovement.equipment_id == item_id)
        if movement_type:
            stmt = stmt.where(EquipmentMovement.movement_type == movement_type)
        if date_from:
            stmt = stmt.where(EquipmentMovement.movement_date >= date_from)
        if date_to:
            stmt = stmt.where(EquipmentMovement.movement_date <= date_to)
        with self._db.session_scope() as session:
            return [MovementRow(m.id, m.equipment_id, code, name, m.movement_type, m.quantity, m.movement_date,
                                m.reason, m.person, by) for m, code, name, by in session.execute(stmt)]

    def stats(self) -> dict[str, int]:
        """Articles, quantité totale et quantités par état (matériel actif)."""
        items = self.list_items()
        result = {"items": len(items), "quantity": sum(i.quantity for i in items)}
        for condition in EQUIPMENT_CONDITIONS:
            result[condition] = sum(i.quantity for i in items if i.condition == condition)
        return result
