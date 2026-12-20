"""Liste des élèves : recherche en temps réel, filtres, ajout, modification, désactivation,
suppression (sans historique) et export de la liste affichée."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QMenu, QWidget

from app.services.container import Services
from app.services.permissions import (
    PERM_ENROLLMENTS_EDIT,
    PERM_EXPORT,
    PERM_PAYMENTS_CREATE,
    PERM_STUDENTS_DEACTIVATE,
    PERM_STUDENTS_DELETE,
    PERM_STUDENTS_EDIT,
    CurrentUser,
)
from app.views.enrollment_window import EnrollDialog
from app.views.payment_window import PaymentDialog
from app.views.student_details_window import StudentDetailsDialog
from app.views.ui_helpers import (
    combo_value,
    confirm,
    fill_class_combo,
    fill_year_combo,
    info,
    deliver_export,
    make_button,
    muted,
    page_header,
    page_layout,
    ui_guard,
)
from app.widgets.data_table import BOOL, DATE, Col, DataTable
from app.widgets.search_bar import SearchBar
from app.widgets.student_form import StudentFormDialog


class StudentsPage(QWidget):
    COLUMNS = (
        Col("Matricule"), Col("Nom"), Col("Prénom"), Col("Sexe"), Col("Date de naissance", DATE),
        Col("Classe"), Col("Téléphone"), Col("Parent / Tuteur", stretch=True), Col("Tél. parent"),
        Col("Actif", BOOL),
    )

    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._active = {}
        self._names: dict[int, str] = {}
        self._row_ids: list[int] = []

        self.search = SearchBar("Rechercher par nom, prénom, matricule, téléphone ou parent…")
        self.search.search_changed.connect(lambda _q: self.refresh())
        self.year_combo = QComboBox()
        self.class_combo = QComboBox()
        self.show_inactive = QCheckBox("Afficher les élèves désactivés")
        for combo in (self.year_combo, self.class_combo):
            combo.currentIndexChanged.connect(lambda _i: self.refresh())
        self.show_inactive.toggled.connect(lambda _c: self.refresh())

        filters = QHBoxLayout()
        filters.addWidget(self.search, 3)
        filters.addWidget(QLabel("Année :"))
        filters.addWidget(self.year_combo)
        filters.addWidget(QLabel("Classe :"))
        filters.addWidget(self.class_combo)
        filters.addWidget(self.show_inactive)

        self.table = DataTable(self.COLUMNS)
        self.table.row_activated.connect(lambda _id: self.open_details())
        self.count = muted()

        buttons = []
        if user.can(PERM_STUDENTS_EDIT):
            buttons += [make_button("Nouvel élève", "primary", "plus", self.new_student),
                        make_button("Modifier", icon_name="edit", slot=self.edit_student)]
        buttons.append(make_button("Fiche élève", icon_name="eye", slot=self.open_details))
        if user.can(PERM_ENROLLMENTS_EDIT):
            buttons.append(make_button("Inscrire", icon_name="enroll", slot=self.enroll))
        if user.can(PERM_PAYMENTS_CREATE):
            buttons.append(make_button("Paiement", icon_name="payment", slot=self.new_payment))
        if user.can(PERM_STUDENTS_DEACTIVATE):
            buttons.append(make_button("Désactiver / Réactiver", icon_name="cancel", slot=self.toggle_active))
        if user.can(PERM_STUDENTS_DELETE):
            buttons.append(make_button("Supprimer", "danger", "cancel", self.delete_student,
                                       tooltip="Suppression définitive, possible seulement sans historique."))
        if user.can(PERM_EXPORT):
            self.export_button = make_button("Exporter", icon_name="download",
                                             tooltip="Exporte la liste affichée (filtres appliqués).")
            menu = QMenu(self.export_button)
            for label, fmt in (("Excel (.xlsx)", "xlsx"), ("CSV (.csv)", "csv"), ("PDF (.pdf)", "pdf")):
                menu.addAction(label, lambda f=fmt: self.export_list(f))
            self.export_button.setMenu(menu)
            buttons.append(self.export_button)

        layout = page_layout(self)
        layout.addLayout(page_header("Élèves", "Double-cliquez sur un élève pour ouvrir sa fiche.", buttons))
        layout.addLayout(filters)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.count)

    def refresh(self) -> None:
        with ui_guard(self, "la recherche des élèves"):
            fill_year_combo(self.year_combo, self._services.school.list_years(), include_all=True,
                            all_label="Toutes (classe de l'année active)", default_all=True)
            fill_class_combo(self.class_combo, self._services.school.list_classes())
            year_id = combo_value(self.year_combo)
            rows = self._services.students.search(
                self.search.query(),
                year_id=year_id,
                class_id=combo_value(self.class_combo),
                enrolled_only=year_id is not None,
                include_inactive=self.show_inactive.isChecked(),
            )
            self._active = {r.id: r.is_active for r in rows}
            self._names = {r.id: r.full_name for r in rows}
            self._row_ids = [r.id for r in rows]
            self.table.set_rows(
                [[r.matricule, r.last_name.upper(), r.first_name, r.gender_label, r.birth_date,
                  r.class_name or "Non inscrit", r.phone, r.guardian_name, r.guardian_phone, r.is_active]
                 for r in rows],
                [r.id for r in rows],
            )
            self.count.setText(f"{len(rows)} élève(s)")

    def _selected(self) -> int | None:
        student_id = self.table.selected_id()
        if student_id is None:
            info(self, "Élèves", "Sélectionnez d'abord un élève dans la liste.")
        return student_id

    def new_student(self) -> None:
        dialog = StudentFormDialog(self._services, self._user, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            # Réinitialiser les filtres : un élève non inscrit serait sinon masqué.
            for widget in (self.search, self.year_combo, self.class_combo):
                widget.blockSignals(True)
            self.search.clear()
            self.year_combo.setCurrentIndex(0)
            self.class_combo.setCurrentIndex(0)
            for widget in (self.search, self.year_combo, self.class_combo):
                widget.blockSignals(False)
            self.refresh()
            if dialog.saved_student_id:
                self.table.select_id(dialog.saved_student_id)

    def edit_student(self) -> None:
        student_id = self._selected()
        if student_id is not None and StudentFormDialog(
            self._services, self._user, student_id, self
        ).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def open_details(self) -> None:
        student_id = self._selected()
        if student_id is not None:
            StudentDetailsDialog(self._services, self._user, student_id, self).exec()
            self.refresh()

    def enroll(self) -> None:
        student_id = self._selected()
        if student_id is not None and EnrollDialog(
            self._services, self._user, student_id, self
        ).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def new_payment(self) -> None:
        student_id = self._selected()
        if student_id is not None:
            PaymentDialog(self._services, self._user, student_id=student_id, parent=self).exec()
            self.refresh()

    def delete_student(self) -> None:
        student_id = self._selected()
        if student_id is None:
            return
        name = self._names.get(student_id, "cet élève")
        with ui_guard(self, "la vérification de l'élève") as guard:
            reasons = self._services.students.deletion_blockers(student_id)
        if not guard.ok:
            return
        if reasons:
            info(self, "Suppression impossible",
                 f"{name} a " + " et ".join(reasons) + ".\n\nSon historique doit être conservé : "
                 "utilisez « Désactiver / Réactiver » pour le retirer des listes.")
            return
        if not confirm(self, "Supprimer définitivement",
                       f"Supprimer définitivement {name} ?\n\nCette action est irréversible.", danger=True):
            return
        with ui_guard(self, "la suppression de l'élève"):
            self._services.students.delete_student(self._user, student_id)
        self.refresh()

    def export_list(self, fmt: str) -> None:
        if not self._row_ids:
            info(self, "Export", "Aucun élève affiché : modifiez la recherche ou les filtres.")
            return
        filters = [text for text in (self.year_combo.currentText(), self.class_combo.currentText()) if text]
        title = "Liste des élèves" + (f" — {' · '.join(filters)}" if filters else "")
        with ui_guard(self, "l'export de la liste") as guard:
            path = self._services.exports.export_student_list(self._user, self._row_ids, fmt, title)
        if guard.ok:
            deliver_export(self, path)

    def toggle_active(self) -> None:
        student_id = self._selected()
        if student_id is None:
            return
        active = self._active.get(student_id, True)
        action = "désactiver" if active else "réactiver"
        if not confirm(self, "Confirmation", f"Voulez-vous {action} cet élève ?\n"
                       "Ses inscriptions et paiements sont conservés.", danger=active):
            return
        with ui_guard(self, f"l'action « {action} »"):
            self._services.students.set_active(self._user, student_id, not active)
        self.refresh()
