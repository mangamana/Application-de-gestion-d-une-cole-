"""Authentification : connexion, déconnexion, changement de mot de passe."""

from __future__ import annotations

import logging

from sqlalchemy import func, select

from app.config.constants import (
    AUDIT_LOGIN,
    AUDIT_LOGIN_FAILED,
    AUDIT_LOGOUT,
    AUDIT_PASSWORD_CHANGE,
    THEMES,
)
from app.database.database import Database
from app.exceptions import AuthenticationError, NotFoundError, ValidationError
from app.models import User
from app.models.base import now
from app.services.audit_service import log_action
from app.services.permissions import CurrentUser
from app.utils.security import hash_password, verify_password
from app.utils.validators import validate_new_password

logger = logging.getLogger(__name__)

INVALID_CREDENTIALS = "Nom d'utilisateur ou mot de passe incorrect."
ACCOUNT_DISABLED = "Ce compte est désactivé. Contactez l'administrateur."


def to_current_user(user: User) -> CurrentUser:
    return CurrentUser(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        must_change_password=user.must_change_password,
        ui_theme=user.ui_theme,
        teacher_id=user.teacher_id,
    )


class AuthService:
    def __init__(self, database: Database) -> None:
        self._db = database

    def authenticate(self, username: str, password: str) -> CurrentUser:
        login = (username or "").strip().lower()
        if not login or not password:
            raise ValidationError("Saisissez le nom d'utilisateur et le mot de passe.")

        failure: str | None = None
        result: CurrentUser | None = None
        # L'échec est journalisé dans une transaction validée, puis l'erreur est levée.
        with self._db.session_scope() as session:
            user = session.scalar(select(User).where(func.lower(User.username) == login))
            if user is None or not verify_password(password, user.password_hash):
                failure = INVALID_CREDENTIALS
                log_action(session, None, AUDIT_LOGIN_FAILED, f"Tentative avec « {login} ».")
            elif not user.is_active:
                failure = ACCOUNT_DISABLED
                log_action(
                    session, None, AUDIT_LOGIN_FAILED, f"Compte désactivé « {login} ».", "user", user.id
                )
            else:
                user.last_login_at = now()
                result = to_current_user(user)
                log_action(session, result, AUDIT_LOGIN, "Connexion réussie.", "user", user.id)

        if failure:
            logger.info("Échec de connexion pour %s", login)
            raise AuthenticationError(failure)
        logger.info("Connexion de %s", login)
        assert result is not None
        return result

    def logout(self, actor: CurrentUser) -> None:
        with self._db.session_scope() as session:
            log_action(session, actor, AUDIT_LOGOUT, "Déconnexion.", "user", actor.id)

    def change_password(
        self, actor: CurrentUser, current_password: str, new_password: str, confirmation: str
    ) -> CurrentUser:
        validate_new_password(new_password, confirmation)
        if new_password == current_password:
            raise ValidationError("Le nouveau mot de passe doit être différent de l'ancien.")
        with self._db.session_scope() as session:
            user = session.get(User, actor.id)
            if user is None:
                raise NotFoundError("Utilisateur introuvable.")
            if not verify_password(current_password, user.password_hash):
                raise ValidationError("Le mot de passe actuel est incorrect.")
            user.password_hash = hash_password(new_password)
            user.must_change_password = False
            log_action(session, actor, AUDIT_PASSWORD_CHANGE, "Mot de passe modifié.", "user", user.id)
            return to_current_user(user)

    def set_theme(self, actor: CurrentUser, ui_theme: str) -> CurrentUser:
        """Préférence d'apparence de l'utilisateur connecté (clair ou sombre)."""
        if ui_theme not in THEMES:
            raise ValidationError("Thème inconnu.")
        with self._db.session_scope() as session:
            user = session.get(User, actor.id)
            if user is None:
                raise NotFoundError("Utilisateur introuvable.")
            user.ui_theme = ui_theme
            return to_current_user(user)
