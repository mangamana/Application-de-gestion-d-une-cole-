"""Phase 12 : matrice des 5 rôles, menu adapté, liaison compte enseignant ↔ fiche."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from app.config.constants import ROLE_ADMIN, ROLE_CASHIER, ROLE_DIRECTOR, ROLE_SECRETARY, ROLE_TEACHER
from app.services.permissions import ALL_PERMISSIONS, ROLE_PERMISSIONS, CurrentUser
from app.services.teacher_service import TeacherData
from app.views.main_window import NAVIGATION, MainWindow


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def menu(services, role, admin, username):
    services.users.create_user(admin, username, username.title(), role, "motdepasse1")
    user = services.auth.authenticate(username, "motdepasse1")
    window = MainWindow(services, user)
    keys = {e.key for e in window.entries}
    window.close()
    return keys


EXPECTED = {
    ROLE_CASHIER: ({"payments", "receipts", "unpaid", "reports", "dashboard"},
                   {"grades", "users", "system", "library", "teachers", "fees"}),
    ROLE_DIRECTOR: ({"dashboard", "reports", "grades", "attendance", "timetable", "teachers", "library"},
                    {"users", "fees", "subjects", "settings"}),
    ROLE_TEACHER: ({"grades", "attendance", "timetable", "students"},
                   {"payments", "reports", "dashboard", "users", "teachers", "library", "fees"}),
    ROLE_SECRETARY: ({"students", "enrollments", "school", "teachers", "subjects", "timetable", "attendance",
                      "library", "equipment"},
                     {"payments", "receipts", "reports", "fees", "users", "system"}),
}


@pytest.mark.parametrize("role", list(EXPECTED))
def test_menu_matches_role(qapp, services, admin, role):
    keys = menu(services, role, admin, f"u{role}")
    visible, hidden = EXPECTED[role]
    assert visible <= keys, visible - keys
    assert not hidden & keys, hidden & keys


def test_admin_has_everything(qapp, services, admin):
    assert ROLE_PERMISSIONS[ROLE_ADMIN] == ALL_PERMISSIONS
    window = MainWindow(services, admin)
    assert [e.key for e in window.entries] == [e.key for e in NAVIGATION]
    window.close()


def test_every_role_has_a_label_and_permissions():
    for role, perms in ROLE_PERMISSIONS.items():
        assert perms <= ALL_PERMISSIONS
        assert CurrentUser(1, "x", "X", role).role_label


def test_user_dialog_links_teacher(qapp, services, admin, monkeypatch):
    from app.views.users_window import UserDialog

    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: pytest.fail(a[2]))
    teacher = services.teachers.create(admin, TeacherData("ENS-1", "Agbeko", "Komla"))
    dialog = UserDialog(services, admin)
    dialog.username.setText("komla")
    dialog.full_name.setText("Komla Agbeko")
    dialog.role.setCurrentIndex(dialog.role.findData(ROLE_TEACHER))
    assert not dialog.teacher.isHidden() and "saisir des notes" in dialog.rights.text()
    dialog.teacher.setCurrentIndex(dialog.teacher.findData(teacher.id))
    dialog.password.setText("motdepasse1")
    dialog.confirmation.setText("motdepasse1")
    dialog.save()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert services.auth.authenticate("komla", "motdepasse1").teacher_id == teacher.id
    dialog.role.setCurrentIndex(dialog.role.findData(ROLE_CASHIER))
    assert dialog.teacher.isHidden()
