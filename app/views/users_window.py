"""Gestion des utilisateurs (administrateur)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from app.config.constants import MIN_PASSWORD_LENGTH, ROLE_LABELS, ROLE_TEACHER
from app.services.container import Services
from app.services.permissions import PERMISSION_LABELS, ROLE_PERMISSIONS, CurrentUser
from app.services.user_service import UserRow
from app.views.ui_helpers import (
    combo_value,
    confirm,
    info,
    make_button,
    muted,
    page_header,
    page_layout,
    select_combo_value,
    ui_guard,
)
from app.widgets.data_table import BOOL, DATE, Col, DataTable


class UserDialog(QDialog):
    def __init__(self, services: Services, actor: CurrentUser, user: UserRow | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._actor = actor
        self._user = user
        self.setWindowTitle("Modifier l'utilisateur" if user else "Nouvel utilisateur")
        self.setMinimumWidth(420)
        self.username = QLineEdit(user.username if user else "")
        self.username.setEnabled(user is None)
        self.full_name = QLineEdit(user.full_name if user else "")
        self.role = QComboBox()
        for role, label in ROLE_LABELS.items():
            self.role.addItem(label, role)
        if user:
            select_combo_value(self.role, user.role)
        self.active = QCheckBox("Compte actif")
        self.active.setChecked(user.is_active if user else True)
        # Compte Enseignant : fiche enseignant reliée (limite la saisie à ses classes et matières).
        self.teacher = QComboBox()
        self.teacher.addItem("— Aucune fiche —", None)
        for teacher in services.teachers.list_teachers():
            self.teacher.addItem(f"{teacher.full_name} ({teacher.matricule})", teacher.id)
        if user:
            select_combo_value(self.teacher, user.teacher_id)
        self.teacher_label = QLabel("Fiche enseignant :")
        self.rights = muted()
        self.rights.setWordWrap(True)
        self.role.currentIndexChanged.connect(lambda _i: self._role_changed())
        self.password = QLineEdit()
        self.confirmation = QLineEdit()
        for field in (self.password, self.confirmation):
            field.setEchoMode(QLineEdit.EchoMode.Password)

        form = QFormLayout()
        form.addRow("Nom d'utilisateur :", self.username)
        form.addRow("Nom complet :", self.full_name)
        form.addRow("Rôle :", self.role)
        form.addRow(self.teacher_label, self.teacher)
        if user:
            form.addRow("", self.active)
        else:
            form.addRow("Mot de passe provisoire :", self.password)
            form.addRow("Confirmation :", self.confirmation)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.rights)
        self._role_changed()
        if not user:
            layout.addWidget(muted(f"Au moins {MIN_PASSWORD_LENGTH} caractères. L'utilisateur devra le changer "
                                   "à sa première connexion."))
        layout.addWidget(buttons)

    def _role_changed(self) -> None:
        is_teacher = self.role.currentData() == ROLE_TEACHER
        self.teacher.setVisible(is_teacher)
        self.teacher_label.setVisible(is_teacher)
        rights = sorted(PERMISSION_LABELS[p] for p in ROLE_PERMISSIONS.get(self.role.currentData(), ()))
        self.rights.setText("Ce rôle permet de : " + ", ".join(rights) + ".")

    def save(self) -> None:
        teacher_id = combo_value(self.teacher) if self.role.currentData() == ROLE_TEACHER else None
        with ui_guard(self, "l'enregistrement de l'utilisateur") as guard:
            if self._user:
                self._services.users.update_user(self._actor, self._user.id, self.full_name.text(),
                                                 self.role.currentData(), self.active.isChecked())
                if self.role.currentData() == ROLE_TEACHER:
                    self._services.users.set_teacher_link(self._actor, self._user.id, teacher_id)
            else:
                self._services.users.create_user(self._actor, self.username.text(), self.full_name.text(),
                                                 self.role.currentData(), self.password.text(),
                                                 self.confirmation.text(), teacher_id=teacher_id)
        if guard.ok:
            self.accept()


class ResetPasswordDialog(QDialog):
    def __init__(self, services: Services, actor: CurrentUser, user: UserRow, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._actor = actor
        self._user = user
        self.setWindowTitle("Réinitialiser le mot de passe")
        self.password = QLineEdit()
        self.confirmation = QLineEdit()
        for field in (self.password, self.confirmation):
            field.setEchoMode(QLineEdit.EchoMode.Password)
        form = QFormLayout()
        form.addRow("Utilisateur :", QLabel(f"<b>{user.full_name}</b> ({user.username})"))
        form.addRow("Nouveau mot de passe :", self.password)
        form.addRow("Confirmation :", self.confirmation)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Réinitialiser")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(muted("L'utilisateur devra choisir un nouveau mot de passe à sa prochaine connexion."))
        layout.addWidget(buttons)

    def save(self) -> None:
        with ui_guard(self, "la réinitialisation") as guard:
            self._services.users.reset_password(self._actor, self._user.id, self.password.text(),
                                                self.confirmation.text())
        if guard.ok:
            self.accept()


class UsersPage(QWidget):
    COLUMNS = (Col("Utilisateur"), Col("Nom complet", stretch=True), Col("Rôle"), Col("Fiche enseignant"),
               Col("Actif", BOOL), Col("Doit changer son mot de passe", BOOL), Col("Dernière connexion", DATE))

    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._rows: dict[int, UserRow] = {}
        self.table = DataTable(self.COLUMNS)
        self.table.row_activated.connect(lambda _id: self.edit())
        buttons = [
            make_button("Nouvel utilisateur", "primary", "plus", self.create),
            make_button("Modifier", icon_name="edit", slot=self.edit),
            make_button("Réinitialiser le mot de passe", icon_name="key", slot=self.reset),
            make_button("Activer / Désactiver", icon_name="cancel", slot=self.toggle),
        ]
        layout = page_layout(self)
        layout.addLayout(page_header(
            "Utilisateurs", "Administrateur, Comptable, Directeur, Enseignant, Secrétaire.", buttons))
        layout.addWidget(self.table, 1)
        summary = muted("Administrateur : tout.   Comptable : paiements, reçus, impayés, rapports financiers.   "
                        "Directeur : tableau de bord, rapports, consultation, bulletins.   "
                        "Enseignant : notes, absences, emploi du temps (ses classes seulement, après liaison "
                        "à sa fiche).   Secrétaire : élèves, inscriptions, classes, enseignants, emplois du temps, "
                        "absences, bibliothèque, matériel.")
        summary.setWordWrap(True)
        layout.addWidget(summary)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des utilisateurs"):
            rows = self._services.users.list_users(self._user)
            self._rows = {r.id: r for r in rows}
            self.table.set_rows([[r.username, r.full_name, r.role_label, r.teacher_name or "", r.is_active,
                                  r.must_change_password, r.last_login_at] for r in rows], [r.id for r in rows])

    def _selected(self) -> UserRow | None:
        row = self._rows.get(self.table.selected_id())
        if row is None:
            info(self, "Utilisateurs", "Sélectionnez un utilisateur dans la liste.")
        return row

    def create(self) -> None:
        if UserDialog(self._services, self._user, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def edit(self) -> None:
        row = self._selected()
        if row and UserDialog(self._services, self._user, row, self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def reset(self) -> None:
        row = self._selected()
        if row and ResetPasswordDialog(self._services, self._user, row, self).exec() == QDialog.DialogCode.Accepted:
            info(self, "Mot de passe", "Le mot de passe a été réinitialisé.")
            self.refresh()

    def toggle(self) -> None:
        row = self._selected()
        if row is None:
            return
        action = "désactiver" if row.is_active else "réactiver"
        if confirm(self, "Confirmation", f"Voulez-vous {action} le compte « {row.username} » ?", danger=row.is_active):
            with ui_guard(self, f"l'action « {action} »"):
                self._services.users.update_user(self._user, row.id, row.full_name, row.role, not row.is_active)
            self.refresh()
