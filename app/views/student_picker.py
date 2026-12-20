"""Boîte de dialogue « Rechercher un élève »."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QWidget

from app.services.container import Services
from app.views.ui_helpers import info, muted, ui_guard
from app.widgets.data_table import Col, DataTable
from app.widgets.search_bar import SearchBar


class StudentPickerDialog(QDialog):
    def __init__(self, services: Services, parent: QWidget | None = None, title: str = "Rechercher un élève") -> None:
        super().__init__(parent)
        self._services = services
        self.selected_student_id: int | None = None
        self.setWindowTitle(title)
        self.resize(780, 520)

        self.search = SearchBar("Nom, prénom, matricule, téléphone ou parent…")
        self.search.search_changed.connect(lambda _q: self.refresh())
        self.table = DataTable((
            Col("Matricule"), Col("Nom"), Col("Prénom"), Col("Classe (année active)"),
            Col("Parent / Tuteur", stretch=True), Col("Téléphone parent"),
        ))
        self.table.row_activated.connect(lambda _id: self.choose())
        self.count = muted()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Choisir")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.choose)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.search)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.count)
        layout.addWidget(buttons)
        self.search.setFocus()
        self.refresh()

    def refresh(self) -> None:
        with ui_guard(self, "la recherche"):
            rows = self._services.students.search(self.search.query(), limit=300)
            self.table.set_rows(
                [[r.matricule, r.last_name.upper(), r.first_name, r.class_name or "Non inscrit",
                  r.guardian_name, r.guardian_phone] for r in rows],
                [r.id for r in rows],
            )
            self.count.setText(f"{len(rows)} élève(s) — double-cliquez pour choisir")
            self.table.select_first()

    def choose(self) -> None:
        student_id = self.table.selected_id()
        if student_id is None:
            info(self, "Rechercher un élève", "Sélectionnez un élève dans la liste.")
            return
        self.selected_student_id = student_id
        self.accept()
