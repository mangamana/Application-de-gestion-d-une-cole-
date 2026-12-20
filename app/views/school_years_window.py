"""Années scolaires : création, modification, activation."""

from __future__ import annotations

from datetime import date

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from app.models import SchoolYear
from app.services.container import Services
from app.services.permissions import CurrentUser
from app.views.ui_helpers import confirm, date_edit, from_qdate, info, make_button, muted, ui_guard
from app.widgets.data_table import BOOL, DATE, Col, DataTable


class YearDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, year: SchoolYear | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._year = year
        self.setWindowTitle("Modifier l'année scolaire" if year else "Nouvelle année scolaire")
        start_year = date.today().year if date.today().month >= 8 else date.today().year - 1
        self.label = QLineEdit(year.label if year else f"{start_year}-{start_year + 1}")
        self.label.setPlaceholderText("ex. 2026-2027")
        self.start = date_edit(year.start_date if year else date(start_year, 9, 1))
        self.end = date_edit(year.end_date if year else date(start_year + 1, 7, 31))
        self.make_active = QCheckBox("Définir comme année active")
        form = QFormLayout()
        form.addRow("Libellé :", self.label)
        form.addRow("Date de début :", self.start)
        form.addRow("Date de fin :", self.end)
        if year is None:
            form.addRow("", self.make_active)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def save(self) -> None:
        with ui_guard(self, "l'enregistrement de l'année") as guard:
            start, end = from_qdate(self.start.date()), from_qdate(self.end.date())
            if self._year:
                self._services.school.update_year(self._user, self._year.id, self.label.text(), start, end)
            else:
                self._services.school.create_year(self._user, self.label.text(), start, end,
                                                  make_active=self.make_active.isChecked())
        if guard.ok:
            self.accept()


class YearsTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._years: dict[int, SchoolYear] = {}
        self.table = DataTable((Col("Année scolaire"), Col("Début", DATE), Col("Fin", DATE),
                                Col("Active", BOOL, stretch=True)))
        self.table.row_activated.connect(lambda _id: self.edit())
        buttons = QHBoxLayout()
        buttons.addWidget(make_button("Nouvelle année", "primary", "plus", self.create))
        buttons.addWidget(make_button("Modifier", icon_name="edit", slot=self.edit))
        buttons.addWidget(make_button("Définir comme année active", icon_name="check", slot=self.activate))
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addLayout(buttons)
        layout.addWidget(self.table, 1)
        layout.addWidget(muted("Une seule année est active à la fois : c'est l'année utilisée par défaut "
                               "pour les inscriptions, les paiements et le tableau de bord."))

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des années"):
            years = self._services.school.list_years()
            self._years = {y.id: y for y in years}
            self.table.set_rows([[y.label, y.start_date, y.end_date, y.is_active] for y in years],
                                [y.id for y in years])

    def _selected(self) -> SchoolYear | None:
        year = self._years.get(self.table.selected_id())
        if year is None:
            info(self, "Années scolaires", "Sélectionnez une année dans la liste.")
        return year

    def create(self) -> None:
        if YearDialog(self._services, self._user, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def edit(self) -> None:
        year = self._selected()
        if year and YearDialog(self._services, self._user, year, self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def activate(self) -> None:
        year = self._selected()
        if year is None or year.is_active:
            return
        if confirm(self, "Année active", f"Définir {year.label} comme année scolaire active ?"):
            with ui_guard(self, "l'activation de l'année"):
                self._services.school.set_active_year(self._user, year.id)
            self.refresh()
