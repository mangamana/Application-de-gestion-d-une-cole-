"""Gestion des comptes utilisateurs (réservée à l'administrateur)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config.constants import (
    AUDIT_PASSWORD_RESET,
    AUDIT_USER_CREATE,
    AUDIT_USER_UPDATE,
    ROLE_ADMIN,
    ROLE_LABELS,
    ROLE_TEACHER,
    ROLES,
)
from app.database.database import Database
from app.exceptions import BusinessRuleError, NotFoundError, ValidationError
from app.models import Teacher, User
from app.services.audit_service import log_action
from app.services.permissions import PERM_USERS_MANAGE, CurrentUser, require_permission
from app.utils.security import hash_password
from app.utils.validators import require_text, validate_new_password, validate_username


@dataclass(frozen=True)
class UserRow:
    id: int
    username: str
    full_name: str
    role: str
    role_label: str
    is_active: bool
    must_change_password: bool
    last_login_at: datetime | None
    created_at: datetime
    teacher_id: int | None = None
    teacher_name: str | None = None


def _row(user: User) -> UserRow:
    return UserRow(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        role_label=ROLE_LABELS.get(user.role, user.role),
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        teacher_id=user.teacher_id,
        teacher_name=user.teacher.full_name if user.teacher_id and user.teacher else None,
    )


def _validate_role(role: str) -> str:
    if role not in ROLES:
        raise ValidationError("Rôle invalide.")
    return role


class UserService:
    def __init__(self, database: Database) -> None:
        self._db = database

    def list_users(self, actor: CurrentUser) -> list[UserRow]:
        require_permission(actor, PERM_USERS_MANAGE)
        with self._db.session_scope() as session:
            users = session.scalars(select(User).order_by(User.username)).all()
            return [_row(u) for u in users]

    def create_user(
        self, actor: CurrentUser, username: str, full_name: str, role: str, password: str,
        confirmation: str | None = None, teacher_id: int | None = None,
    ) -> UserRow:
        require_permission(actor, PERM_USERS_MANAGE)
        login = validate_username(username)
        name = require_text(full_name, "Nom complet", 150)
        _validate_role(role)
        validate_new_password(password, confirmation)
        with self._db.session_scope() as session:
            exists = session.scalar(select(User.id).where(func.lower(User.username) == login))
            if exists:
                raise ValidationError(f"Le nom d'utilisateur « {login} » existe déjà.")
            user = User(
                username=login,
                full_name=name,
                role=role,
                password_hash=hash_password(password),
                is_active=True,
                must_change_password=True,
                teacher_id=self._check_teacher_link(session, role, teacher_id),
            )
            session.add(user)
            session.flush()
            log_action(
                session, actor, AUDIT_USER_CREATE,
                f"Création de l'utilisateur {login} ({ROLE_LABELS[role]}).", "user", user.id,
            )
            return _row(user)

    def update_user(
        self, actor: CurrentUser, user_id: int, full_name: str, role: str, is_active: bool
    ) -> UserRow:
        require_permission(actor, PERM_USERS_MANAGE)
        name = require_text(full_name, "Nom complet", 150)
        _validate_role(role)
        with self._db.session_scope() as session:
            user = self._get(session, user_id)
            if user.id == actor.id and not is_active:
                raise BusinessRuleError("Vous ne pouvez pas désactiver votre propre compte.")
            if user.id == actor.id and role != ROLE_ADMIN:
                raise BusinessRuleError("Vous ne pouvez pas retirer votre propre rôle d'administrateur.")
            loses_admin = user.role == ROLE_ADMIN and user.is_active and (
                role != ROLE_ADMIN or not is_active
            )
            if loses_admin and self._other_active_admins(session, user.id) == 0:
                raise BusinessRuleError("Il doit rester au moins un administrateur actif.")

            changes = []
            if user.full_name != name:
                changes.append(f"nom : {user.full_name} → {name}")
            if user.role != role:
                changes.append(f"rôle : {ROLE_LABELS[user.role]} → {ROLE_LABELS[role]}")
            if user.is_active != is_active:
                changes.append("activé" if is_active else "désactivé")
            user.full_name, user.role, user.is_active = name, role, is_active
            if role != ROLE_TEACHER:
                user.teacher_id = None  # seul un enseignant est relié à une fiche
            log_action(
                session, actor, AUDIT_USER_UPDATE,
                f"{user.username} : {', '.join(changes) or 'aucun changement'}.", "user", user.id,
            )
            return _row(user)

    def set_teacher_link(self, actor: CurrentUser, user_id: int, teacher_id: int | None) -> UserRow:
        """Relie un compte Enseignant à sa fiche : il ne saisit que pour ses classes et matières."""
        require_permission(actor, PERM_USERS_MANAGE)
        with self._db.session_scope() as session:
            user = self._get(session, user_id)
            user.teacher_id = self._check_teacher_link(session, user.role, teacher_id, exclude_user_id=user.id)
            label = user.teacher.full_name if user.teacher_id and user.teacher else "aucune fiche"
            log_action(session, actor, AUDIT_USER_UPDATE, f"{user.username} : fiche enseignant → {label}.",
                       "user", user.id)
            return _row(user)

    @staticmethod
    def _check_teacher_link(session: Session, role: str, teacher_id: int | None,
                            exclude_user_id: int | None = None) -> int | None:
        if not teacher_id:
            return None
        if role != ROLE_TEACHER:
            raise ValidationError("Seul un compte Enseignant peut être relié à une fiche enseignant.")
        if session.get(Teacher, teacher_id) is None:
            raise NotFoundError("Enseignant introuvable.")
        other = session.scalar(select(User.username).where(User.teacher_id == teacher_id,
                                                           User.id != (exclude_user_id or 0)))
        if other:
            raise ValidationError(f"Cette fiche enseignant est déjà reliée au compte « {other} ».")
        return teacher_id

    def reset_password(
        self, actor: CurrentUser, user_id: int, new_password: str, confirmation: str | None = None
    ) -> None:
        require_permission(actor, PERM_USERS_MANAGE)
        validate_new_password(new_password, confirmation)
        with self._db.session_scope() as session:
            user = self._get(session, user_id)
            user.password_hash = hash_password(new_password)
            user.must_change_password = True
            log_action(
                session, actor, AUDIT_PASSWORD_RESET,
                f"Réinitialisation du mot de passe de {user.username}.", "user", user.id,
            )

    @staticmethod
    def _get(session: Session, user_id: int) -> User:
        user = session.get(User, user_id)
        if user is None:
            raise NotFoundError("Utilisateur introuvable.")
        return user

    @staticmethod
    def _other_active_admins(session: Session, user_id: int) -> int:
        return int(
            session.scalar(
                select(func.count(User.id)).where(
                    User.role == ROLE_ADMIN, User.is_active.is_(True), User.id != user_id
                )
            )
            or 0
        )
