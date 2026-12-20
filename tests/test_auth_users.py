"""Authentification, permissions et gestion des utilisateurs."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.config.constants import ROLE_ADMIN, ROLE_CASHIER, ROLE_DIRECTOR
from app.exceptions import AuthenticationError, BusinessRuleError, PermissionDeniedError, ValidationError
from app.models import AuditLog, User
from app.services.permissions import (
    PERM_PAYMENTS_CANCEL,
    PERM_PAYMENTS_CREATE,
    PERM_REPORTS_VIEW,
    PERM_USERS_MANAGE,
    has_permission,
)


# ----------------------------------------------------------------- connexion
def test_correct_password(services):
    user = services.auth.authenticate("admin", "admin123")
    assert user.username == "admin"
    assert user.role == ROLE_ADMIN
    assert user.must_change_password


def test_username_is_case_insensitive(services):
    assert services.auth.authenticate("  ADMIN ", "admin123").username == "admin"


def test_wrong_password(services, database):
    with pytest.raises(AuthenticationError, match="incorrect"):
        services.auth.authenticate("admin", "mauvais")
    with database.session_scope() as s:
        actions = s.scalars(select(AuditLog.action)).all()
    assert "LOGIN_FAILED" in actions


def test_unknown_user(services):
    with pytest.raises(AuthenticationError):
        services.auth.authenticate("inconnu", "whatever1")


def test_empty_credentials(services):
    with pytest.raises(ValidationError):
        services.auth.authenticate("", "")


def test_disabled_account(services, admin, cashier_user):
    services.users.update_user(admin, cashier_user.id, "Caissier", ROLE_CASHIER, is_active=False)
    with pytest.raises(AuthenticationError, match="désactivé"):
        services.auth.authenticate("caissier", "motdepasse1")


def test_login_is_audited_and_updates_last_login(services, database):
    services.auth.authenticate("admin", "admin123")
    with database.session_scope() as s:
        assert s.scalar(select(User.last_login_at).where(User.username == "admin")) is not None
        assert "LOGIN" in s.scalars(select(AuditLog.action)).all()


def test_change_password(services, admin):
    updated = services.auth.change_password(admin, "admin123", "NouveauPass1", "NouveauPass1")
    assert not updated.must_change_password
    assert services.auth.authenticate("admin", "NouveauPass1")
    with pytest.raises(AuthenticationError):
        services.auth.authenticate("admin", "admin123")


@pytest.mark.parametrize(
    "current,new,confirm,message",
    [
        ("faux", "NouveauPass1", "NouveauPass1", "actuel"),
        ("admin123", "court", "court", "au moins"),
        ("admin123", "NouveauPass1", "Different1", "correspondent"),
        ("admin123", "admin123", "admin123", "différent"),
    ],
)
def test_change_password_rules(services, admin, current, new, confirm, message):
    with pytest.raises(ValidationError, match=message):
        services.auth.change_password(admin, current, new, confirm)


# ----------------------------------------------------------------- permissions
def test_role_permissions(admin, cashier_user, director_user):
    assert has_permission(admin, PERM_USERS_MANAGE)
    assert has_permission(cashier_user, PERM_PAYMENTS_CREATE)
    assert not has_permission(cashier_user, PERM_PAYMENTS_CANCEL)
    assert not has_permission(cashier_user, PERM_USERS_MANAGE)
    assert has_permission(director_user, PERM_REPORTS_VIEW)
    assert not has_permission(director_user, PERM_PAYMENTS_CREATE)
    assert not has_permission(None, PERM_REPORTS_VIEW)


def test_cashier_cannot_manage_users(services, cashier_user):
    with pytest.raises(PermissionDeniedError):
        services.users.list_users(cashier_user)
    with pytest.raises(PermissionDeniedError):
        services.users.create_user(cashier_user, "pirate", "Pirate", ROLE_ADMIN, "motdepasse1")


def test_director_cannot_create_class(services, director_user):
    with pytest.raises(PermissionDeniedError):
        services.school.create_class(director_user, "6e A", "6e")


# ----------------------------------------------------------------- utilisateurs
def test_create_user_requires_password_change(services, admin):
    row = services.users.create_user(admin, "Kossi.A", "Kossi Amah", ROLE_DIRECTOR, "motdepasse1")
    assert row.username == "kossi.a"
    assert row.must_change_password
    assert services.auth.authenticate("kossi.a", "motdepasse1").role == ROLE_DIRECTOR


def test_duplicate_username(services, admin, cashier_user):
    with pytest.raises(ValidationError, match="existe déjà"):
        services.users.create_user(admin, "CAISSIER", "Autre", ROLE_CASHIER, "motdepasse1")


@pytest.mark.parametrize("username", ["ab", "avec espace", "é-accent"])
def test_invalid_username(services, admin, username):
    with pytest.raises(ValidationError):
        services.users.create_user(admin, username, "X", ROLE_CASHIER, "motdepasse1")


def test_update_role_and_reset_password(services, admin, cashier_user):
    row = services.users.update_user(admin, cashier_user.id, "Nouveau Nom", ROLE_DIRECTOR, True)
    assert row.role == ROLE_DIRECTOR and row.full_name == "Nouveau Nom"
    services.users.reset_password(admin, cashier_user.id, "Temporaire9")
    user = services.auth.authenticate("caissier", "Temporaire9")
    assert user.must_change_password


def test_cannot_deactivate_self_or_last_admin(services, admin):
    with pytest.raises(BusinessRuleError):
        services.users.update_user(admin, admin.id, "Administrateur", ROLE_ADMIN, is_active=False)
    with pytest.raises(BusinessRuleError):
        services.users.update_user(admin, admin.id, "Administrateur", ROLE_CASHIER, is_active=True)


def test_last_admin_protection(services, admin):
    other = services.users.create_user(admin, "admin2", "Admin 2", ROLE_ADMIN, "motdepasse1")
    # Avec deux administrateurs, l'autre peut être rétrogradé…
    services.users.update_user(admin, other.id, "Admin 2", ROLE_CASHIER, True)
    rows = {u.username: u for u in services.users.list_users(admin)}
    assert rows["admin2"].role == ROLE_CASHIER
