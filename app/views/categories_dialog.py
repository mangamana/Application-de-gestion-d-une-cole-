"""Gestion simple d'une liste de catégories (bibliothèque, matériel)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QDialog, QHBoxLayout, QInputDialog, QVBoxLayout, QWidget

from app.views.ui_helpers import confirm, info, make_button, ui_guard
from app.widgets.data_table import Col, DataTable


class CategoriesDialog(QDialog):
    def __init__(self, title: str, list_categories: Callable[[], list[tuple[int, str]]],
                 save: Callable[[str, int | None], int], delete: Callable[[int], None],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._list, self._save, self._delete = list_categories, save, delete
        self.setWindowTitle(title)
        self.resize(420, 460)
        self.table = DataTable((Col("Catégorie", stretch=True),))
        self.table.row_activated.connect(lambda _id: self.rename())
        buttons = QHBoxLayout()
        buttons.addWidget(make_button("Ajouter", "primary", "plus", self.add))
        buttons.addWidget(make_button("Renommer", icon_name="edit", slot=self.rename))
        buttons.addWidget(make_button("Supprimer", "danger", "trash", self.remove))
        buttons.addStretch(1)
        buttons.addWidget(make_button("Fermer", slot=self.accept))
        layout = QVBoxLayout(self)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)
        self.reload()

    def reload(self) -> None:
        self._rows = dict(self._list())
        self.table.set_rows([[name] for name in self._rows.values()], list(self._rows))

    def add(self) -> None:
        name, ok = QInputDialog.getText(self, "Nouvelle catégorie", "Nom de la catégorie :")
        if ok:
            with ui_guard(self, "l'enregistrement"):
                self._save(name, None)
            self.reload()

    def rename(self) -> None:
        category_id = self.table.selected_id()
        if category_id is None:
            info(self, "Catégories", "Sélectionnez une catégorie.")
            return
        name, ok = QInputDialog.getText(self, "Renommer", "Nouveau nom :", text=self._rows[category_id])
        if ok:
            with ui_guard(self, "l'enregistrement"):
                self._save(name, category_id)
            self.reload()

    def remove(self) -> None:
        category_id = self.table.selected_id()
        if category_id is None:
            info(self, "Catégories", "Sélectionnez une catégorie.")
            return
        if confirm(self, "Supprimer", f"Supprimer la catégorie « {self._rows[category_id]} » ?\n"
                   "Les éléments qu'elle contient sont conservés, sans catégorie.", danger=True):
            with ui_guard(self, "la suppression"):
                self._delete(category_id)
            self.reload()
