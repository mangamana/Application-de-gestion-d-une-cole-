"""Écran de connexion et changement de mot de passe."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.config.constants import APP_FULL_NAME, APP_NAME, MIN_PASSWORD_LENGTH
from app.exceptions import AppError
from app.services.container import Services
from app.services.permissions import CurrentUser
from app.views.ui_helpers import banner, ui_guard


class LoginDialog(QDialog):
    def __init__(self, services: Services, school_name: str = "", first_run: bool = False,
                 demo: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self.current_user: CurrentUser | None = None
        self.setWindowTitle(f"{APP_NAME} — Connexion")
        self.setObjectName("LoginBackground")
        self.setMinimumSize(520, 560)

        card = QFrame()
        card.setObjectName("LoginCard")
        card.setFixedWidth(400)

        title = QLabel(APP_NAME)
        title.setObjectName("LoginTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle = QLabel(APP_FULL_NAME + (f"\n{school_name}" if school_name else ""))
        subtitle.setObjectName("PageSubtitle")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.username = QLineEdit()
        self.username.setPlaceholderText("Nom d'utilisateur")
        self.password = QLineEdit()
        self.password.setPlaceholderText("Mot de passe")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.error = QLabel()
        self.error.setObjectName("ErrorLabel")
        self.error.setWordWrap(True)
        self.error.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.login_button = QPushButton("SE CONNECTER")
        self.login_button.setObjectName("LoginButton")
        self.login_button.setDefault(True)
        self.login_button.clicked.connect(self.submit)
        self.password.returnPressed.connect(self.submit)
        self.username.returnPressed.connect(self.password.setFocus)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(32, 30, 32, 30)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(12)
        notice = None
        if demo:
            notice = banner("MODE DÉMONSTRATION — données fictives\n"
                            "admin / admin123  ·  caisse / caisse123\n"
                            "directeur / directeur123", "warning")
        elif first_run:
            notice = banner("Première utilisation :\n"
                            "connectez-vous avec admin / admin123,\n"
                            "puis choisissez un nouveau mot de passe.")
        if notice is not None:
            # Lignes courtes explicites : évite la troncature du retour à la ligne automatique.
            notice.setWordWrap(False)
            notice.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(notice)
        layout.addWidget(QLabel("Nom utilisateur"))
        layout.addWidget(self.username)
        layout.addWidget(QLabel("Mot de passe"))
        layout.addWidget(self.password)
        layout.addWidget(self.error)
        layout.addWidget(self.login_button)

        outer = QVBoxLayout(self)
        outer.addStretch(1)
        outer.addWidget(card, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch(1)
        self.username.setFocus()

    def submit(self) -> None:
        self.error.clear()
        try:
            self.current_user = self._services.auth.authenticate(self.username.text(), self.password.text())
        except AppError as exc:
            self.error.setText(f"⚠ {exc}")
            self.password.clear()
            self.password.setFocus()
            return
        except Exception:
            with ui_guard(self, "la connexion"):
                raise
            return
        self.accept()


class ChangePasswordDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, forced: bool = False,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self.updated_user: CurrentUser | None = None
        self.setWindowTitle("Changer le mot de passe")
        self.setMinimumWidth(420)

        self.current = QLineEdit()
        self.new = QLineEdit()
        self.confirm = QLineEdit()
        for field in (self.current, self.new, self.confirm):
            field.setEchoMode(QLineEdit.EchoMode.Password)

        form = QFormLayout()
        form.addRow("Mot de passe actuel :", self.current)
        form.addRow("Nouveau mot de passe :", self.new)
        form.addRow("Confirmation :", self.confirm)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Enregistrer")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Déconnexion" if forced else "Annuler")
        buttons.accepted.connect(self.submit)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        if forced:
            layout.addWidget(banner("Pour votre sécurité, vous devez choisir un nouveau mot de passe "
                                    "avant d'utiliser l'application.", "warning"))
        layout.addWidget(QLabel(f"Utilisateur : <b>{user.full_name}</b> ({user.username})"))
        layout.addLayout(form)
        layout.addWidget(QLabel(f"<i>Au moins {MIN_PASSWORD_LENGTH} caractères.</i>"))
        layout.addWidget(buttons)

    def submit(self) -> None:
        with ui_guard(self, "le changement de mot de passe") as guard:
            self.updated_user = self._services.auth.change_password(
                self._user, self.current.text(), self.new.text(), self.confirm.text()
            )
        if guard.ok:
            self.accept()
