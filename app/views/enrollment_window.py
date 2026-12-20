"""Inscriptions : nouvelle inscription, modification, réinscription groupée, suivi de scolarité."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.config.constants import ENROLLMENT_STATUS_LABELS, PAYMENT_STATUSES
from app.services.container import Services
from app.services.permissions import PERM_ENROLLMENTS_EDIT, PERM_PAYMENTS_CREATE, CurrentUser
from app.utils.formatters import format_money
from app.views.student_picker import StudentPickerDialog
from app.views.ui_helpers import (
    combo_value,
    date_edit,
    fill_class_combo,
    fill_year_combo,
    from_qdate,
    info,
    make_button,
    muted,
    page_header,
    page_layout,
    select_combo_value,
    ui_guard,
)
from app.widgets.data_table import MONEY, STATUS, Col, DataTable
from app.widgets.search_bar import SearchBar


class EnrollDialog(QDialog):
    """« Inscrire un élève pour une année scolaire »."""

    def __init__(self, services: Services, user: CurrentUser, student_id: int | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._student_id = student_id
        self.enrollment_id: int | None = None
        self.setWindowTitle("Inscription")
        self.setMinimumWidth(480)

        self.student_label = QLabel("Aucun élève sélectionné")
        self.student_label.setObjectName("SectionTitle")
        pick = make_button("Rechercher un élève", icon_name="search", slot=self.pick_student)
        student_row = QHBoxLayout()
        student_row.addWidget(self.student_label, 1)
        student_row.addWidget(pick)

        self.year_combo = QComboBox()
        fill_year_combo(self.year_combo, services.school.list_years())
        self.class_combo = QComboBox()
        fill_class_combo(self.class_combo, services.school.list_classes(include_inactive=False),
                         include_all=False)
        self.year_combo.setPlaceholderText("Aucune année scolaire — voir « Classes & années »")
        self.class_combo.setPlaceholderText("Aucune classe active — voir « Classes & années »")
        self.fee_label = muted()
        self.date = date_edit()
        for combo in (self.year_combo, self.class_combo):
            combo.currentIndexChanged.connect(lambda _i: self._update_fee())

        form = QFormLayout()
        form.addRow("Élève :", student_row)
        form.addRow("Année :", self.year_combo)
        form.addRow("Classe :", self.class_combo)
        form.addRow("Scolarité :", self.fee_label)
        form.addRow("Date d'inscription :", self.date)

        buttons = QDialogButtonBox()
        buttons.addButton("ENREGISTRER L'INSCRIPTION", QDialogButtonBox.ButtonRole.AcceptRole).setObjectName("PrimaryButton")
        buttons.addButton("Annuler", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)
        if student_id:
            self._set_student(student_id)
        self._update_fee()

    def pick_student(self) -> None:
        picker = StudentPickerDialog(self._services, self)
        if picker.exec() == QDialog.DialogCode.Accepted and picker.selected_student_id:
            self._set_student(picker.selected_student_id)

    def _set_student(self, student_id: int) -> None:
        student = self._services.students.get_student(student_id)
        self._student_id = student_id
        self.student_label.setText(f"{student.full_name} ({student.matricule})")

    def _update_fee(self) -> None:
        year_id, class_id = combo_value(self.year_combo), combo_value(self.class_combo)
        if not year_id or not class_id:
            self.fee_label.setText("—")
            return
        fee = self._services.tuition.get_fee(class_id, year_id)
        self.fee_label.setText(format_money(fee) if fee else "⚠ Prix non défini (menu « Frais de scolarité »)")

    def save(self) -> None:
        if not self._student_id:
            info(self, "Inscription", "Choisissez d'abord un élève.")
            return
        with ui_guard(self, "l'inscription") as guard:
            enrollment = self._services.enrollments.enroll(
                self._user, self._student_id, combo_value(self.class_combo), combo_value(self.year_combo),
                from_qdate(self.date.date()),
            )
            self.enrollment_id = enrollment.id
        if guard.ok:
            self.accept()


class EnrollmentEditDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, enrollment_id: int,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._enrollment = services.enrollments.get(enrollment_id)
        self.setWindowTitle("Modifier l'inscription")
        self.setMinimumWidth(420)

        e = self._enrollment
        self.class_combo = QComboBox()
        fill_class_combo(self.class_combo, services.school.list_classes(), include_all=False, select_id=e.class_id)
        self.status_combo = QComboBox()
        for status, label in ENROLLMENT_STATUS_LABELS.items():
            self.status_combo.addItem(label, status)
        select_combo_value(self.status_combo, e.status)

        form = QFormLayout()
        form.addRow("Élève :", QLabel(f"<b>{e.student_name}</b> ({e.matricule})"))
        form.addRow("Année :", QLabel(e.year_label))
        form.addRow("Classe :", self.class_combo)
        form.addRow("Statut :", self.status_combo)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(muted("Changer de classe recalcule le montant dû selon les frais de la nouvelle classe."))
        layout.addWidget(buttons)

    def save(self) -> None:
        with ui_guard(self, "la modification de l'inscription") as guard:
            self._services.enrollments.update_enrollment(
                self._user, self._enrollment.id, combo_value(self.class_combo), combo_value(self.status_combo)
            )
        if guard.ok:
            self.accept()


class BulkReenrollDialog(QDialog):
    """Réinscription groupée : tous les élèves d'une classe vers une nouvelle année."""

    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self.setWindowTitle("Réinscription groupée")
        self.resize(620, 620)
        years = services.school.list_years()
        classes = services.school.list_classes()

        self.from_year = QComboBox()
        self.from_class = QComboBox()
        self.to_year = QComboBox()
        self.to_class = QComboBox()
        active = next((y for y in years if y.is_active), None)
        before = [y for y in years if active and y.start_date < active.start_date]
        # Par défaut : de l'année précédant l'année active vers l'année active.
        fill_year_combo(self.from_year, years, select_id=before[-1].id if before else None)
        fill_class_combo(self.from_class, classes, include_all=False)
        fill_year_combo(self.to_year, years)
        fill_class_combo(self.to_class, [c for c in classes if c.is_active], include_all=False)
        for combo in (self.from_year, self.from_class, self.to_year):
            combo.currentIndexChanged.connect(lambda _i: self.load())

        self.list = QListWidget()
        self.count = muted()
        form = QFormLayout()
        form.addRow("Depuis l'année :", self.from_year)
        form.addRow("Classe d'origine :", self.from_class)
        form.addRow("Vers l'année :", self.to_year)
        form.addRow("Nouvelle classe :", self.to_class)

        select_row = QHBoxLayout()
        select_row.addWidget(make_button("Tout cocher", slot=lambda: self._check_all(True)))
        select_row.addWidget(make_button("Tout décocher", slot=lambda: self._check_all(False)))
        select_row.addStretch(1)
        select_row.addWidget(self.count)

        buttons = QDialogButtonBox()
        buttons.addButton("Réinscrire les élèves cochés", QDialogButtonBox.ButtonRole.AcceptRole).setObjectName("PrimaryButton")
        buttons.addButton("Fermer", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(QLabel("Élèves non encore inscrits pour l'année cible :"))
        layout.addWidget(self.list, 1)
        layout.addLayout(select_row)
        layout.addWidget(buttons)
        self.load()

    def load(self) -> None:
        self.list.clear()
        from_year, from_class, to_year = (combo_value(self.from_year), combo_value(self.from_class),
                                          combo_value(self.to_year))
        if not (from_year and from_class and to_year) or from_year == to_year:
            self.count.setText("Choisissez deux années différentes.")
            return
        for row in self._services.enrollments.reenrollment_candidates(from_year, from_class, to_year):
            item = QListWidgetItem(f"{row.student_name}  ({row.matricule})")
            item.setData(Qt.ItemDataRole.UserRole, row.student_id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.list.addItem(item)
        self.count.setText(f"{self.list.count()} élève(s)")

    def _check_all(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def save(self) -> None:
        ids = [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())
               if self.list.item(i).checkState() == Qt.CheckState.Checked]
        if not ids:
            info(self, "Réinscription", "Aucun élève coché.")
            return
        with ui_guard(self, "la réinscription groupée") as guard:
            count, errors = self._services.enrollments.bulk_enroll(
                self._user, ids, combo_value(self.to_class), combo_value(self.to_year)
            )
        if guard.ok:
            text = f"{count} élève(s) réinscrit(s)."
            if errors:
                text += "\n\nNon réinscrits :\n• " + "\n• ".join(errors[:15])
                if len(errors) > 15:
                    text += f"\n… et {len(errors) - 15} autre(s)."
            info(self, "Réinscription terminée", text)
            self.load()


class EnrollmentsPage(QWidget):
    """Suivi par inscription : montant dû, payé, reste, statut (mis à jour après chaque paiement)."""

    COLUMNS = (
        Col("Matricule"), Col("Élève", stretch=True), Col("Classe"), Col("Montant dû", MONEY),
        Col("Montant payé", MONEY), Col("Reste à payer", MONEY), Col("Statut", STATUS),
    )

    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._student_of: dict[int, int] = {}

        self.search = SearchBar("Élève, matricule, parent…")
        self.search.search_changed.connect(lambda _q: self.refresh())
        self.year_combo = QComboBox()
        self.class_combo = QComboBox()
        self.status_combo = QComboBox()
        self.status_combo.addItem("Tous les statuts", None)
        for status in PAYMENT_STATUSES:
            self.status_combo.addItem(status, status)
        for combo in (self.year_combo, self.class_combo, self.status_combo):
            combo.currentIndexChanged.connect(lambda _i: self.refresh())

        filters = QHBoxLayout()
        filters.addWidget(self.search, 2)
        filters.addWidget(QLabel("Année :"))
        filters.addWidget(self.year_combo)
        filters.addWidget(self.class_combo)
        filters.addWidget(self.status_combo)

        self.table = DataTable(self.COLUMNS)
        self.table.row_activated.connect(lambda _id: self.open_student())
        self.summary = QLabel()
        self.summary.setObjectName("SectionTitle")

        buttons = []
        if user.can(PERM_ENROLLMENTS_EDIT):
            buttons += [
                make_button("Nouvelle inscription", "primary", "plus", self.new_enrollment),
                make_button("Modifier", icon_name="edit", slot=self.edit_enrollment),
                make_button("Réinscription groupée", icon_name="enroll", slot=self.bulk),
            ]
        buttons.append(make_button("Fiche élève", icon_name="eye", slot=self.open_student))
        if user.can(PERM_PAYMENTS_CREATE):
            buttons.append(make_button("Paiement", icon_name="payment", slot=self.new_payment))

        layout = page_layout(self)
        layout.addLayout(page_header("Inscriptions et scolarité",
                                     "Situation financière de chaque inscription de l'année.", buttons))
        layout.addLayout(filters)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.summary)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des inscriptions"):
            fill_year_combo(self.year_combo, self._services.school.list_years())
            fill_class_combo(self.class_combo, self._services.school.list_classes())
            year_id = combo_value(self.year_combo)
            if not year_id:
                self.table.set_rows([])
                self.summary.setText("Aucune année scolaire : créez-en une dans « Classes & années ».")
                return
            rows = self._services.reports.balances(
                year_id, class_id=combo_value(self.class_combo), status=combo_value(self.status_combo),
                query=self.search.query(),
            )
            self._student_of = {r.enrollment_id: r.student_id for r in rows}
            self.table.set_rows(
                [[r.matricule, r.student_name, r.class_name, r.due if r.fee_defined else None, r.paid,
                  r.remaining, r.status] for r in rows],
                [r.enrollment_id for r in rows],
            )
            self.summary.setText(
                f"{len(rows)} inscription(s) — Dû : {format_money(sum(r.due for r in rows))} · "
                f"Payé : {format_money(sum(r.paid for r in rows))} · "
                f"Reste : {format_money(sum(r.remaining for r in rows))}"
            )

    def _selected(self) -> int | None:
        enrollment_id = self.table.selected_id()
        if enrollment_id is None:
            info(self, "Inscriptions", "Sélectionnez d'abord une inscription dans la liste.")
        return enrollment_id

    def new_enrollment(self) -> None:
        if EnrollDialog(self._services, self._user, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def edit_enrollment(self) -> None:
        enrollment_id = self._selected()
        if enrollment_id is not None:
            dialog = EnrollmentEditDialog(self._services, self._user, enrollment_id, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.refresh()

    def bulk(self) -> None:
        if len(self._services.school.list_years()) < 2:
            info(self, "Réinscription groupée", "Créez d'abord la nouvelle année scolaire.")
            return
        BulkReenrollDialog(self._services, self._user, self).exec()
        self.refresh()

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
