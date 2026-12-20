"""Paramètres : informations de l'établissement (en-tête des reçus) et modes de paiement."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from app.services.container import Services
from app.services.permissions import CurrentUser
from app.views.ui_helpers import info, make_button, muted, page_header, page_layout, ui_guard
from app.widgets.data_table import BOOL, Col, DataTable


class SettingsPage(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._logo_source: Path | None = None
        self._remove_logo = False

        school = QGroupBox("Établissement (en-tête des reçus et des rapports)")
        self.name = QLineEdit()
        self.address = QLineEdit()
        self.phone = QLineEdit()
        self.email = QLineEdit()
        self.logo = QLabel("Aucun logo")
        self.logo.setFixedSize(110, 110)
        self.logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.logo.setObjectName("ImageFrame")
        logo_buttons = QVBoxLayout()
        logo_buttons.addWidget(make_button("Choisir un logo…", icon_name="upload", slot=self.choose_logo))
        logo_buttons.addWidget(make_button("Retirer le logo", icon_name="cancel", slot=self.remove_logo))
        logo_buttons.addStretch(1)
        logo_row = QHBoxLayout()
        logo_row.addWidget(self.logo)
        logo_row.addLayout(logo_buttons)
        logo_row.addStretch(1)
        form = QFormLayout(school)
        form.addRow("Nom du lycée * :", self.name)
        form.addRow("Adresse :", self.address)
        form.addRow("Téléphone :", self.phone)
        form.addRow("E-mail :", self.email)
        form.addRow("Logo :", logo_row)
        form.addRow("", make_button("Enregistrer", "primary", "check", self.save_school))

        methods = QGroupBox("Modes de paiement")
        self.methods_table = DataTable((Col("Mode", stretch=True), Col("Actif", BOOL)))
        methods_buttons = QHBoxLayout()
        methods_buttons.addWidget(make_button("Ajouter un mode", icon_name="plus", slot=self.add_method))
        methods_buttons.addWidget(make_button("Activer / Désactiver", icon_name="cancel", slot=self.toggle_method))
        methods_buttons.addStretch(1)
        ml = QVBoxLayout(methods)
        ml.addWidget(self.methods_table)
        ml.addLayout(methods_buttons)

        columns = QHBoxLayout()
        columns.addWidget(school, 3)
        columns.addWidget(methods, 2)
        layout = page_layout(self)
        layout.addLayout(page_header("Paramètres", "Informations de l'établissement et configuration."))
        layout.addLayout(columns)
        layout.addWidget(muted(f"Dossier des données : {services.settings.base_dir}"))
        layout.addStretch(1)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des paramètres"):
            school = self._services.app_settings.school_info()
            self.name.setText(school.name)
            self.address.setText(school.address)
            self.phone.setText(school.phone)
            self.email.setText(school.email)
            self._logo_source, self._remove_logo = None, False
            self._show_logo(school.logo_path)
            methods = self._services.app_settings.list_payment_methods(active_only=False)
            self._methods = {m.id: m for m in methods}
            self.methods_table.set_rows([[m.name, m.is_active] for m in methods], [m.id for m in methods])

    def _show_logo(self, path: Path | None) -> None:
        if path and path.exists():
            pix = QPixmap(str(path)).scaled(100, 100, Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation)
            self.logo.setPixmap(pix)
        else:
            self.logo.setPixmap(QPixmap())
            self.logo.setText("Aucun logo")

    def choose_logo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choisir le logo", str(Path.home()), "Images (*.png *.jpg *.jpeg)")
        if path:
            self._logo_source, self._remove_logo = Path(path), False
            self._show_logo(Path(path))

    def remove_logo(self) -> None:
        self._logo_source, self._remove_logo = None, True
        self._show_logo(None)

    def save_school(self) -> None:
        with ui_guard(self, "l'enregistrement des paramètres") as guard:
            self._services.app_settings.update_school_info(
                self._user, self.name.text(), self.address.text(), self.phone.text(), self.email.text(),
                logo_source=self._logo_source, remove_logo=self._remove_logo,
            )
        if guard.ok:
            info(self, "Paramètres", "Les informations de l'établissement ont été enregistrées.\n"
                 "Elles apparaîtront sur les prochains reçus.")
            self.refresh()

    def add_method(self) -> None:
        name, ok = QInputDialog.getText(self, "Nouveau mode de paiement", "Nom du mode (ex. Wave, Carte bancaire) :")
        if ok and name.strip():
            with ui_guard(self, "l'ajout du mode de paiement"):
                self._services.app_settings.add_payment_method(self._user, name)
            self.refresh()

    def toggle_method(self) -> None:
        method = self._methods.get(self.methods_table.selected_id())
        if method is None:
            info(self, "Modes de paiement", "Sélectionnez un mode dans la liste.")
            return
        with ui_guard(self, "la modification du mode de paiement"):
            self._services.app_settings.set_payment_method_active(self._user, method.id, not method.is_active)
        self.refresh()
