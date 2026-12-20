"""Matériel scolaire : catégories, articles en stock et mouvements (entrées / sorties).

La quantité d'un article est tenue à jour par le service à chaque mouvement,
dans la même transaction : l'historique et le stock restent cohérents.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.constants import (
    EQUIPMENT_CONDITION_LABELS,
    EQUIPMENT_CONDITIONS,
    EQUIPMENT_GOOD,
    MOVEMENT_TYPES,
)
from app.models.base import Base, TimestampMixin, now

_CONDITIONS_SQL = ", ".join(f"'{c}'" for c in EQUIPMENT_CONDITIONS)
_MOVEMENTS_SQL = ", ".join(f"'{m}'" for m in MOVEMENT_TYPES)


class EquipmentCategory(Base):
    __tablename__ = "equipment_categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)


class SchoolEquipment(TimestampMixin, Base):
    __tablename__ = "school_equipment"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="quantity_positive"),
        CheckConstraint(f"condition IN ({_CONDITIONS_SQL})", name="condition_valid"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_empty"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("equipment_categories.id", ondelete="SET NULL"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    condition: Mapped[str] = mapped_column(String(20), default=EQUIPMENT_GOOD, nullable=False)
    location: Mapped[str | None] = mapped_column(String(100))
    responsible: Mapped[str | None] = mapped_column(String(150))
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    category: Mapped["EquipmentCategory | None"] = relationship()
    movements: Mapped[list["EquipmentMovement"]] = relationship(
        back_populates="equipment", order_by="EquipmentMovement.movement_date"
    )

    @property
    def condition_label(self) -> str:
        return EQUIPMENT_CONDITION_LABELS.get(self.condition, self.condition)


class EquipmentMovement(Base):
    __tablename__ = "equipment_movements"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint(f"movement_type IN ({_MOVEMENTS_SQL})", name="movement_type_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    equipment_id: Mapped[int] = mapped_column(
        ForeignKey("school_equipment.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    movement_type: Mapped[str] = mapped_column(String(10), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    movement_date: Mapped[date] = mapped_column(Date, default=date.today, nullable=False, index=True)
    reason: Mapped[str | None] = mapped_column(String(255))
    person: Mapped[str | None] = mapped_column(String(150))
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, nullable=False)

    equipment: Mapped["SchoolEquipment"] = relationship(back_populates="movements")
