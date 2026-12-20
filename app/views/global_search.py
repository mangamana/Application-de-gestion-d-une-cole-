"""Recherche globale (barre supérieure, Ctrl+K) : résultats groupés, ouverture par double-clic."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

from app.services.container import Services
from app.services.permissions import CurrentUser
from app.services.search_service import (
    KIND_BOOK,
    KIND_CLASS,
    KIND_PAYMENT,
    KIND_RECEIPT,
    KIND_STUDENT,
    KIND_TEACHER,
    MIN_QUERY,
    SearchHit,
)
from app.views.ui_helpers import info, make_button, muted, ui_guard
from app.widgets.data_table import Col, DataTable
from app.widgets.search_bar import SearchBar


class GlobalSearchDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, query: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self._hits: list[SearchHit] = []
        self.setWindowTitle("Recherche globale")
        self.resize(860, 560)
        self.search = SearchBar("Élève, matricule, classe, enseignant, n° de reçu, payeur, montant, livre…")
        self.search.search_changed.connect(lambda _q: self.refresh())
        self.table = DataTable((Col("Type", width=110), Col("Résultat", stretch=True), Col("Détail")))
        self.table.row_activated.connect(lambda _i: self.open_selected())
        self.count = muted()
        bottom = QHBoxLayout()
        bottom.addWidget(self.count, 1)
        bottom.addWidget(make_button("Ouvrir", "primary", "open", self.open_selected))
        bottom.addWidget(make_button("Fermer", slot=self.accept))
        layout = QVBoxLayout(self)
        layout.addWidget(self.search)
        layout.addWidget(self.table, 1)
        layout.addLayout(bottom)
        self.search.setText(query)
        self.search.setFocus()
        self.refresh()

    def refresh(self) -> None:
        query = self.search.query()
        with ui_guard(self, "la recherche"):
            self._hits = self._services.search.search(self._user, query)
            self.table.set_rows([[h.kind, h.label, h.detail] for h in self._hits], list(range(len(self._hits))))
            if len(query) < MIN_QUERY:
                self.count.setText(f"Saisissez au moins {MIN_QUERY} caractères.")
            else:
                self.count.setText(f"{len(self._hits)} résultat(s) — double-cliquez pour ouvrir")
            self.table.select_first()

    def open_selected(self) -> None:
        index = self.table.selected_id()
        if index is None:
            info(self, "Recherche", "Sélectionnez un résultat.")
            return
        hit = self._hits[index]
        with ui_guard(self, "l'ouverture"):
            open_hit(self._services, self._user, hit, self)


def open_hit(services: Services, user: CurrentUser, hit: SearchHit, parent: QWidget) -> None:
    if hit.kind == KIND_STUDENT:
        from app.views.student_details_window import StudentDetailsDialog

        StudentDetailsDialog(services, user, hit.entity_id, parent).exec()
    elif hit.kind == KIND_CLASS:
        from app.views.classes_window import ClassStudentsDialog

        ClassStudentsDialog(services, user, services.school.get_class(hit.entity_id), parent).exec()
    elif hit.kind == KIND_TEACHER:
        from app.views.teachers_window import TeacherDetailsDialog

        TeacherDetailsDialog(services, user, hit.entity_id, parent).exec()
    elif hit.kind in (KIND_RECEIPT, KIND_PAYMENT) and hit.entity_id:
        from app.views.receipt_window import ReceiptPreviewDialog

        ReceiptPreviewDialog(services, hit.entity_id, parent).exec()
    elif hit.kind == KIND_BOOK:
        from app.views.library_window import LoanHistoryDialog

        LoanHistoryDialog(services, user, services.library.get_book(hit.entity_id), parent).exec()
