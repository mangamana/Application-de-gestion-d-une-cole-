"""Thème clair / sombre (préférence par utilisateur) et rôles ajoutés."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from app.config import theme
from app.config.constants import ROLE_LABELS, ROLE_SECRETARY, ROLE_TEACHER, THEME_DARK, THEME_LIGHT
from app.exceptions import ValidationError
from app.services.permissions import (
    PERM_DASHBOARD,
    PERM_ENROLLMENTS_EDIT,
    PERM_PAYMENTS_CREATE,
    PERM_PAYMENTS_VIEW,
    PERM_REPORTS_VIEW,
    PERM_STUDENTS_EDIT,
    PERM_STUDENTS_VIEW,
    PERM_USERS_MANAGE,
    CurrentUser,
    has_permission,
)
from app.views.main_window import MainWindow
from app.widgets.data_table import status_color


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def light_theme_after_test():
    yield
    theme.apply(THEME_LIGHT)


def test_palettes_define_the_same_tokens_and_differ():
    light, dark = theme.build_stylesheet(theme.LIGHT), theme.build_stylesheet(theme.DARK)
    assert light != dark
    assert f"background-color: {theme.LIGHT.SURFACE}" not in dark  # aucun fond blanc en mode sombre
    for sheet in (light, dark):
        assert "{" in sheet and "{{" not in sheet  # gabarit entièrement résolu


def test_apply_switches_tokens_and_stylesheet():
    theme.apply(THEME_DARK)
    assert theme.is_dark() and theme.SURFACE == theme.DARK.SURFACE
    assert theme.STYLESHEET == theme.build_stylesheet(theme.DARK)
    assert status_color("PAYÉE") == theme.DARK.SUCCESS  # couleur lue à l'affichage
    theme.apply(THEME_LIGHT)
    assert not theme.is_dark() and status_color("PAYÉE") == theme.LIGHT.SUCCESS
    theme.apply("inconnu")
    assert theme.MODE == THEME_LIGHT


def test_arrow_icon_exists_for_each_palette(app_settings):
    for palette in theme.PALETTES.values():
        assert (app_settings.resources_dir / "icons" / palette.ARROW_ICON).is_file()


def test_theme_preference_is_saved_per_user(services, admin, cashier_user):
    assert admin.ui_theme == THEME_LIGHT
    updated = services.auth.set_theme(admin, THEME_DARK)
    assert updated.ui_theme == THEME_DARK
    assert services.auth.authenticate("admin", "admin123").ui_theme == THEME_DARK
    assert services.auth.authenticate("caissier", "motdepasse1").ui_theme == THEME_LIGHT
    with pytest.raises(ValidationError):
        services.auth.set_theme(admin, "violet")


def test_theme_toggle_rebuilds_the_window_without_logout(qapp, services, admin):
    window = MainWindow(services, admin)
    window.navigate("students")
    window.toggle_theme()
    assert window.reload_requested and not window.logout_requested
    assert window.user.ui_theme == THEME_DARK
    actions = [r.action for r in services.audit.list_logs(admin)]
    assert "LOGOUT" not in actions  # changer de thème n'est pas une déconnexion
    theme.apply_to_application(qapp, window.user.ui_theme)
    rebuilt = MainWindow(services, window.user, start_key=window.current_key)
    assert rebuilt.current_key == "students" and rebuilt.theme_button.text() == "Mode clair"
    rebuilt.close()


def test_every_page_builds_in_dark_mode(qapp, services, admin):
    theme.apply_to_application(qapp, THEME_DARK)
    try:
        window = MainWindow(services, admin)
        for entry in window.entries:
            window.navigate(entry.key)
        window.close()
    finally:
        theme.apply_to_application(qapp, THEME_LIGHT)


# ----------------------------------------------------------------- rôles
def _user(services, admin, username, role) -> CurrentUser:
    row = services.users.create_user(admin, username, username.title(), role, "motdepasse1")
    assert row.role_label == ROLE_LABELS[role]
    return services.auth.authenticate(username, "motdepasse1")


def test_accountant_label_and_reports(cashier_user):
    assert ROLE_LABELS[cashier_user.role] == "Comptable"
    assert has_permission(cashier_user, PERM_REPORTS_VIEW)
    assert has_permission(cashier_user, PERM_PAYMENTS_CREATE)


def test_secretary_manages_students_but_not_money(services, admin):
    secretary = _user(services, admin, "secretaire", ROLE_SECRETARY)
    assert has_permission(secretary, PERM_STUDENTS_EDIT) and has_permission(secretary, PERM_ENROLLMENTS_EDIT)
    for denied in (PERM_PAYMENTS_VIEW, PERM_PAYMENTS_CREATE, PERM_REPORTS_VIEW, PERM_USERS_MANAGE, PERM_DASHBOARD):
        assert not has_permission(secretary, denied)


def test_teacher_only_consults_students_for_now(qapp, services, admin):
    teacher = _user(services, admin, "prof", ROLE_TEACHER)
    assert has_permission(teacher, PERM_STUDENTS_VIEW)
    assert not has_permission(teacher, PERM_STUDENTS_EDIT) and not has_permission(teacher, PERM_PAYMENTS_VIEW)
    window = MainWindow(services, teacher)
    keys = {e.key for e in window.entries}
    assert keys and not {"payments", "receipts", "reports", "users", "dashboard"} & keys
    window.close()
