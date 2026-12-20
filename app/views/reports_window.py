"""Rapports financiers filtrés : année, classe, élève, période, statut, mode de paiement."""

from __future__ import annotations

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QTabWidget,
    QWidget,
)

from app.config import theme
from app.config.constants import PAYMENT_STATUSES
from app.services.container import Services
from app.services.permissions import PERM_EXPORT, CurrentUser
from app.services.report_service import ReportFilters, ReportResult
from app.utils.formatters import format_money, format_number
from app.views.student_picker import StudentPickerDialog
from app.views.ui_helpers import (
    combo_value,
    date_edit,
    export_button,
    fill_class_combo,
    fill_year_combo,
    from_qdate,
    info,
    make_button,
    page_header,
    page_layout,
    ui_guard,
)
from app.widgets.data_table import DATE, INT, MONEY, STATUS, Col, DataTable
from app.widgets.stat_card import StatCard


class ReportsPage(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self.report: ReportResult | None = None

        filters = QGroupBox("Filtres")
        self.year_combo = QComboBox()
        self.class_combo = QComboBox()
        self.status_combo = QComboBox()
        self.status_combo.addItem("Tous les statuts", None)
        for status in PAYMENT_STATUSES:
            self.status_combo.addItem(status, status)
        self.method_combo = QComboBox()
        self.use_from = QCheckBox("Date début")
        self.use_to = QCheckBox("Date fin")
        self.date_from = date_edit()
        self.date_from.setDate(QDate(QDate.currentDate().year(), 1, 1))
        self.date_to = date_edit()
        self.student_id: int | None = None
        self.student_label = QLabel("Tous les élèves")
        student_row = QHBoxLayout()
        student_row.addWidget(self.student_label, 1)
        student_row.addWidget(make_button("Choisir…", icon_name="search", slot=self.pick_student))
        student_row.addWidget(make_button("Tous", slot=self.clear_student))
        grid = QGridLayout(filters)
        grid.addWidget(QLabel("Année scolaire"), 0, 0)
        grid.addWidget(self.year_combo, 1, 0)
        grid.addWidget(QLabel("Classe"), 0, 1)
        grid.addWidget(self.class_combo, 1, 1)
        grid.addWidget(QLabel("Statut"), 0, 2)
        grid.addWidget(self.status_combo, 1, 2)
        grid.addWidget(QLabel("Mode de paiement"), 0, 3)
        grid.addWidget(self.method_combo, 1, 3)
        grid.addWidget(self.use_from, 0, 4)
        grid.addWidget(self.date_from, 1, 4)
        grid.addWidget(self.use_to, 0, 5)
        grid.addWidget(self.date_to, 1, 5)
        grid.addWidget(QLabel("Élève"), 2, 0)
        grid.addLayout(student_row, 3, 0, 1, 3)
        grid.addWidget(make_button("Afficher le rapport", "primary", "reports", self.generate,
                                   tooltip="Calcule le rapport à l'écran avec les filtres choisis."), 3, 6)

        self.cards = {
            "due": StatCard("Frais attendus", accent=theme.PRIMARY_LIGHT),
            "collected": StatCard("Total encaissé", accent=theme.SUCCESS),
            "remaining": StatCard("Total restant", accent=theme.DANGER),
            "payers": StatCard("Nombre de payeurs", accent=theme.PRIMARY_LIGHT),
            "payments": StatCard("Nombre de paiements", accent=theme.INFO),
            "statuses": StatCard("Payé / Partiel / Non payé", accent=theme.WARNING),
        }
        cards = QHBoxLayout()
        for card in self.cards.values():
            cards.addWidget(card)

        self.method_table = DataTable((Col("Mode de paiement", stretch=True), Col("Nombre", INT), Col("Montant", MONEY)))
        self.class_table = DataTable((Col("Classe", stretch=True), Col("Nombre", INT), Col("Montant", MONEY)))
        self.month_table = DataTable((Col("Mois", stretch=True), Col("Nombre", INT), Col("Montant", MONEY)))
        self.unpaid_table = DataTable((
            Col("Matricule"), Col("Élève", stretch=True), Col("Classe"), Col("Dû", MONEY), Col("Payé", MONEY),
            Col("Reste", MONEY), Col("Statut", STATUS), Col("Téléphone parent"),
        ))
        self.payments_table = DataTable((
            Col("Date", DATE), Col("N° reçu"), Col("Élève", stretch=True), Col("Classe"), Col("Montant", MONEY),
            Col("Mode"), Col("Payeur"),
        ))
        self.tabs = QTabWidget()
        self.tabs.addTab(self.method_table, "Répartition par mode")
        self.tabs.addTab(self.class_table, "Par classe")
        self.tabs.addTab(self.month_table, "Par mois")
        self.tabs.addTab(self.unpaid_table, "Liste des impayés")
        self.students_table = DataTable((
            Col("Matricule"), Col("Élève", stretch=True), Col("Classe"), Col("Dû", MONEY), Col("Payé", MONEY),
            Col("Reste", MONEY), Col("Statut", STATUS),
        ))
        self.tabs.addTab(self.payments_table, "Paiements")
        self.tabs.addTab(self.students_table, "Par élève")

        buttons = []
        if user.can(PERM_EXPORT):
            buttons = [export_button(self, self.export, "Enregistrer le rapport (Excel, CSV, PDF)",
                                     "l'enregistrement du rapport")]
        layout = page_layout(self)
        layout.addLayout(page_header("Rapports financiers", "Choisissez les filtres, affichez le rapport, puis "
                                     "enregistrez-le où vous voulez.", buttons))
        layout.addWidget(filters)
        layout.addLayout(cards)
        layout.addWidget(self.tabs, 1)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des filtres"):
            fill_year_combo(self.year_combo, self._services.school.list_years())
            fill_class_combo(self.class_combo, self._services.school.list_classes())
            current = self.method_combo.currentData()
            self.method_combo.clear()
            self.method_combo.addItem("Tous les modes", None)
            for method in self._services.app_settings.list_payment_methods(active_only=False):
                self.method_combo.addItem(method.name, method.name)
            self.method_combo.setCurrentIndex(max(self.method_combo.findData(current), 0))
        if self.report is None and combo_value(self.year_combo):
            self.generate()

    def filters(self) -> ReportFilters | None:
        year_id = combo_value(self.year_combo)
        if not year_id:
            return None
        return ReportFilters(
            year_id=year_id,
            class_id=combo_value(self.class_combo),
            date_from=from_qdate(self.date_from.date()) if self.use_from.isChecked() else None,
            date_to=from_qdate(self.date_to.date()) if self.use_to.isChecked() else None,
            status=combo_value(self.status_combo),
            payment_method=combo_value(self.method_combo),
            student_id=self.student_id,
        )

    def pick_student(self) -> None:
        picker = StudentPickerDialog(self._services, self)
        if picker.exec() == QDialog.DialogCode.Accepted and picker.selected_student_id:
            self.student_id = picker.selected_student_id
            self.student_label.setText(self._services.students.get_student(self.student_id).full_name)
            self.generate()

    def clear_student(self) -> None:
        self.student_id = None
        self.student_label.setText("Tous les élèves")
        self.generate()

    def generate(self) -> None:
        filters = self.filters()
        if filters is None:
            info(self, "Rapports", "Aucune année scolaire n'est disponible.")
            return
        with ui_guard(self, "la génération du rapport"):
            r = self._services.reports.build_report(filters)
            self.report = r
            self.cards["due"].set_value(format_money(r.total_due))
            self.cards["collected"].set_value(format_money(r.total_collected))
            self.cards["remaining"].set_value(format_money(r.total_remaining))
            self.cards["payers"].set_value(format_number(r.payers_count))
            self.cards["payments"].set_value(format_number(r.payments_count))
            counts = r.status_counts
            self.cards["statuses"].set_value(" / ".join(str(counts[s]) for s in reversed(PAYMENT_STATUSES)))
            self.method_table.set_rows([list(x) for x in r.by_method])
            self.class_table.set_rows([list(x) for x in r.by_class])
            self.month_table.set_rows([list(x) for x in r.by_month])
            self.unpaid_table.set_rows([[b.matricule, b.student_name, b.class_name, b.due, b.paid, b.remaining,
                                         b.status, b.guardian_phone] for b in r.unpaid])
            self.payments_table.set_rows([[p.payment_date, p.receipt_number, p.student_name, p.class_name,
                                           p.amount, p.payment_method, p.payer_name] for p in r.payments])
            self.students_table.set_rows([[b.matricule, b.student_name, b.class_name, b.due, b.paid, b.remaining,
                                           b.status] for b in r.by_student])

    def export(self, fmt: str):
        if self.report is None:
            self.generate()
        if self.report is None:
            from app.exceptions import ValidationError

            raise ValidationError("Générez d'abord le rapport.")
        return self._services.exports.export_report(self._user, self.report, fmt)
