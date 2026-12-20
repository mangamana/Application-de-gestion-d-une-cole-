"""Utilisateurs de l'application (administrateur, comptable, directeur, enseignant, secrétaire)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.constants import ROLE_LABELS, ROLES, THEME_LIGHT, THEMES
from app.models.base import Base, TimestampMixin

_ROLES_SQL = ", ".join(f"'{role}'" for role in ROLES)
_THEMES_SQL = ", ".join(f"'{t}'" for t in THEMES)


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"role IN ({_ROLES_SQL})", name="role_valid"),
        CheckConstraint(f"ui_theme IN ({_THEMES_SQL})", name="ui_theme_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Compte d'un enseignant : limite ses accès à ses classes et matières.
    teacher_id: Mapped[int | None] = mapped_column(
        ForeignKey("teachers.id", ondelete="SET NULL"), index=True
    )
    ui_theme: Mapped[str] = mapped_column(String(10), default=THEME_LIGHT, nullable=False)

    teacher = relationship("Teacher", lazy="joined")

    @property
    def role_label(self) -> str:
        return ROLE_LABELS.get(self.role, self.role)

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role})>"
