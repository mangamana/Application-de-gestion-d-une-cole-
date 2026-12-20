"""Module IMPAYÉS : recherche, filtre par classe, tri par reste, export Excel/PDF."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from app.services.container import Services
from app.services.permissions import PERM_EXPORT, PERM_PAYMENTS_CREATE, CurrentUser
from app.utils.formatters import format_money
from app.views.ui_helpers import (
    combo_value,
    confirm,
    fill_class_combo,
    fill_year_combo,
    info,
    make_button,
    open_path,
    page_header,
    page_layout,
    ui_guard,
)
from app.widgets.data_table import MONEY, STATUS, Col, DataTable
from app.widgets.search_bar import SearchBar


class UnpaidPage(QWidget):
    COLUMNS = (
        Col("Matricule"), Col("Élève", stretch=True), Col("Classe"), Col("Montant dû", MONEY),
        Col("Montant payé", MONEY), Col("Reste", MONEY), Col("Statut", STATUS), Col("Parent / Tuteur"),
        Col("Téléphone parent"),
    )
    REMAINING_COLUMN = 5

    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._student_of: dict[int, int] = {}

        self.search = SearchBar("Élève, matricule, parent, téléphone…")
        self.search.search_changed.connect(lambda _q: self.refresh())
        self.year_combo = QComboBox()
        self.class_combo = QComboBox()
        for combo in (self.year_combo, self.class_combo):
            combo.currentIndexChanged.connect(lambda _i: self.refresh())
        filters = QHBoxLayout()
        filters.addWidget(self.search, 2)
        filters.addWidget(QLabel("Année :"))
        filters.addWidget(self.year_combo)
        filters.addWidget(QLabel("Classe :"))
        filters.addWidget(self.class_combo)

        self.table = DataTable(self.COLUMNS)
        self.table.row_activated.connect(lambda _id: self.open_student())
        self.summary = QLabel()
        self.summary.setObjectName("SectionTitle")

        buttons = []
        if user.can(PERM_PAYMENTS_CREATE):
            buttons.append(make_button("Encaisser", "primary", "payment", self.new_payment))
        buttons.append(make_button("Fiche élève", icon_name="eye", slot=self.open_student))
        if user.can(PERM_EXPORT):
            buttons += [make_button("Export Excel", icon_name="download", slot=lambda: self.export("xlsx")),
                        make_button("Export PDF", icon_name="download", slot=lambda: self.export("pdf"))]

        layout = page_layout(self)
        layout.addLayout(page_header("Impayés", "Élèves ayant un reste à payer (inscriptions actives).", buttons))
        layout.addLayout(filters)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.summary)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des impayés"):
            fill_year_combo(self.year_combo, self._services.school.list_years())
            fill_class_combo(self.class_combo, self._services.school.list_classes())
            year_id = combo_value(self.year_combo)
            rows = self._services.reports.unpaid(year_id, class_id=combo_value(self.class_combo),
                                                 query=self.search.query()) if year_id else []
            self._student_of = {r.enrollment_id: r.student_id for r in rows}
            self.table.set_rows(
                [[r.matricule, r.student_name, r.class_name, r.due, r.paid, r.remaining, r.status,
                  r.guardian_name, r.guardian_phone] for r in rows],
                [r.enrollment_id for r in rows],
            )
            self.table.sort_by(self.REMAINING_COLUMN, descending=True)
            self.summary.setText(f"{len(rows)} élève(s) — Total restant dû : "
                                 f"{format_money(sum(r.remaining for r in rows))}")

    def _selected(self) -> int | None:
        enrollment_id = self.table.selected_id()
        if enrollment_id is None:
            info(self, "Impayés", "Sélectionnez d'abord un élève dans la liste.")
        return enrollment_id

    def open_student(self) -> None:
        enrollment_id = self._selected()
        if enrollment_id is not None:
            from app.views.student_details_window import StudentDetailsDialog

            StudentDetailsDialog(self._services, self._user, self._student_of[enrollment_id], self).exec()
            self.refresh()

    def new_payment(self) -> None:
        enrollment_id = self._selected()
        if enrollment_id is not None:
            from app.views.payment_window import PaymentDialog

            PaymentDialog(self._services, self._user, enrollment_id=enrollment_id, parent=self).exec()
            self.refresh()

    def export(self, fmt: str) -> None:
        with ui_guard(self, "l'export des impayés") as guard:
            path = self._services.exports.export_unpaid(
                self._user, combo_value(self.year_combo), fmt, class_id=combo_value(self.class_combo)
            )
        if guard.ok and confirm(self, "Export terminé", f"Fichier créé :\n{path}\n\nL'ouvrir maintenant ?"):
            with ui_guard(self, "l'ouverture du fichier"):
                open_path(path)
