"""Fiche élève : identité, photo, inscription, situation financière, paiements, reçus et historiques."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.config import theme
from app.config.constants import ENROLLMENT_ACTIVE, GRADE_SCALE
from app.services.container import Services
from app.services.permissions import (
    PERM_ATTENDANCE_VIEW,
    PERM_AUDIT_VIEW,
    PERM_ENROLLMENTS_EDIT,
    PERM_GRADES_VIEW,
    PERM_PAYMENTS_CANCEL,
    PERM_PAYMENTS_CREATE,
    PERM_STUDENTS_EDIT,
    CurrentUser,
)
from app.utils.formatters import format_date, format_money
from app.views.enrollment_window import EnrollDialog, EnrollmentEditDialog
from app.views.payment_window import CancelPaymentDialog, PaymentDialog, status_style
from app.views.pdf_preview import PdfPreviewDialog
from app.views.printing import print_pdf
from app.views.receipt_window import ReceiptPreviewDialog
from app.views.ui_helpers import combo_value, info, make_button, muted, ui_guard
from app.widgets.data_table import DATE, MONEY, STATUS, Col, DataTable
from app.widgets.student_form import PhotoBox, StudentFormDialog


def _value_label() -> QLabel:
    label = QLabel("—")
    label.setWordWrap(True)
    return label


class StudentDetailsDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, student_id: int,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._student_id = student_id
        self._payments = {}
        self.setWindowTitle("Fiche élève")
        self.resize(1080, 780)

        # ---------------------------------------------------------- en-tête
        self.title = QLabel()
        self.title.setObjectName("PageTitle")
        self.subtitle = muted()
        header_buttons = QHBoxLayout()
        header_buttons.addWidget(make_button("Fiche PDF", icon_name="print", slot=self.show_sheet,
                                             tooltip="Aperçu, impression et enregistrement de la fiche élève."))
        if user.can(PERM_STUDENTS_EDIT):
            header_buttons.addWidget(make_button("Modifier", icon_name="edit", slot=self.edit_student))
        if user.can(PERM_ENROLLMENTS_EDIT):
            header_buttons.addWidget(make_button("Inscrire", icon_name="enroll", slot=self.enroll))
        if user.can(PERM_PAYMENTS_CREATE):
            self.pay_button = make_button("Enregistrer un paiement", "success", "payment", self.new_payment)
            header_buttons.addWidget(self.pay_button)
        self.photo = PhotoBox(84, 105)
        header = QHBoxLayout()
        header.addWidget(self.photo)
        header.addSpacing(8)
        titles = QVBoxLayout()
        titles.addStretch(1)
        titles.addWidget(self.title)
        titles.addWidget(self.subtitle)
        titles.addStretch(1)
        header.addLayout(titles, 1)
        header.addLayout(header_buttons)

        # ---------------------------------------------------------- informations personnelles
        personal = QGroupBox("Informations personnelles")
        self.fields: dict[str, QLabel] = {}
        grid = QGridLayout(personal)
        entries = [("matricule", "Matricule"), ("last_name", "Nom"), ("first_name", "Prénom"),
                   ("gender", "Sexe"), ("birth", "Date de naissance"), ("birth_place", "Lieu de naissance"),
                   ("phone", "Téléphone"), ("address", "Adresse"), ("guardian", "Parent / Tuteur"),
                   ("guardian_phone", "Téléphone parent"), ("guardian_address", "Adresse parent")]
        for i, (key, title) in enumerate(entries):
            self.fields[key] = _value_label()
            grid.addWidget(muted(title), (i // 2), (i % 2) * 2)
            grid.addWidget(self.fields[key], (i // 2), (i % 2) * 2 + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        # ---------------------------------------------------------- inscription
        enrollment_box = QGroupBox("Inscription")
        self.enrollment_combo = QComboBox()
        self.enrollment_combo.currentIndexChanged.connect(lambda _i: self._load_enrollment())
        self.class_label = _value_label()
        self.year_label = _value_label()
        self.enroll_status = _value_label()
        form = QFormLayout(enrollment_box)
        form.addRow("Année scolaire :", self.enrollment_combo)
        form.addRow("Classe :", self.class_label)
        form.addRow("Statut :", self.enroll_status)
        if user.can(PERM_ENROLLMENTS_EDIT):
            form.addRow("", make_button("Modifier l'inscription", icon_name="edit", slot=self.edit_enrollment))

        # ---------------------------------------------------------- situation financière
        finance = QGroupBox("Situation financière")
        self.due = QLabel("—")
        self.paid = QLabel("—")
        self.remaining = QLabel("—")
        self.status = QLabel("—")
        for label in (self.due, self.paid, self.remaining):
            label.setObjectName("BalanceValue")
        fgrid = QGridLayout(finance)
        for col, (title, widget) in enumerate((("Montant dû", self.due), ("Montant payé", self.paid),
                                               ("Reste", self.remaining), ("Statut", self.status))):
            fgrid.addWidget(muted(title), 0, col)
            fgrid.addWidget(widget, 1, col)

        middle = QHBoxLayout()
        middle.addWidget(enrollment_box, 2)
        middle.addWidget(finance, 3)

        # ---------------------------------------------------------- historiques
        self.payments_table = DataTable((
            Col("Date", DATE), Col("N° reçu", width=140), Col("Montant", MONEY), Col("Mode"),
            Col("Payeur", stretch=True), Col("Agent"), Col("Statut", STATUS),
        ))
        self.payments_table.row_activated.connect(lambda _id: self.show_receipt())
        payment_actions = QHBoxLayout()
        payment_actions.addStretch(1)
        payment_actions.addWidget(make_button("Voir le reçu", icon_name="receipt", slot=self.show_receipt))
        payment_actions.addWidget(make_button("Imprimer le reçu", icon_name="print", slot=self.print_receipt))
        if user.can(PERM_PAYMENTS_CANCEL):
            payment_actions.addWidget(make_button("Annuler le paiement", icon_name="cancel", slot=self.cancel_payment))
        payments_tab = QWidget()
        pl = QVBoxLayout(payments_tab)
        pl.addWidget(self.payments_table)
        pl.addLayout(payment_actions)

        self.receipts_table = DataTable((
            Col("N° reçu", width=150), Col("Émis le", DATE), Col("Année"), Col("Montant", MONEY),
            Col("Payeur", stretch=True), Col("Statut", STATUS),
        ))
        self.receipts_table.row_activated.connect(self._open_receipt)

        self.enrollments_table = DataTable((
            Col("Année"), Col("Classe"), Col("Date d'inscription", DATE), Col("Statut", STATUS),
            Col("Montant dû", MONEY), Col("Payé", MONEY), Col("Reste", MONEY), Col("Situation", STATUS, stretch=True),
        ))

        self.tabs = QTabWidget()
        self.tabs.addTab(payments_tab, "Historique des paiements")
        self.tabs.addTab(self.receipts_table, "Reçus")
        self.tabs.addTab(self.enrollments_table, "Parcours scolaire")
        self.results_table: DataTable | None = None
        if user.can(PERM_GRADES_VIEW):
            self.results_table = DataTable((Col("Trimestre"), Col(f"Moyenne /{GRADE_SCALE}"), Col("Rang"),
                                            Col("Décision"), Col("Bulletin archivé", stretch=True)))
            self.results_table.row_activated.connect(lambda _id: self.open_report_card())
            results_tab = QWidget()
            rl = QVBoxLayout(results_tab)
            rl.addWidget(muted("Résultats de l'inscription sélectionnée ci-dessus. Double-cliquez pour ouvrir "
                               "le bulletin archivé."))
            rl.addWidget(self.results_table)
            self.tabs.addTab(results_tab, "Résultats scolaires")
        self.attendance_table: DataTable | None = None
        if user.can(PERM_ATTENDANCE_VIEW):
            self.attendance_table = DataTable((Col("Date", DATE), Col("Type", STATUS), Col("Retard"),
                                               Col("Motif", stretch=True), Col("Statut", STATUS)))
            self.attendance_stats = muted()
            attendance_tab = QWidget()
            al = QVBoxLayout(attendance_tab)
            al.addWidget(self.attendance_stats)
            al.addWidget(self.attendance_table)
            self.tabs.addTab(attendance_tab, "Absences && retards")
        self.audit_table: DataTable | None = None
        if user.can(PERM_AUDIT_VIEW):
            self.audit_table = DataTable((
                Col("Date", DATE, width=150), Col("Utilisateur"), Col("Action"), Col("Détail", stretch=True),
            ))
            self.tabs.addTab(self.audit_table, "Historique des modifications")

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_row.addWidget(make_button("Fermer", slot=self.accept))

        layout = QVBoxLayout(self)
        layout.addLayout(header)
        layout.addWidget(personal)
        layout.addLayout(middle)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(close_row)
        self.reload()

    # ------------------------------------------------------------ chargement
    def reload(self) -> None:
        with ui_guard(self, "le chargement de la fiche élève"):
            s = self._services.students.get_student(self._student_id)
            self.title.setText(s.full_name)
            self.subtitle.setText(f"Matricule {s.matricule}" + ("" if s.is_active else "  ·  ÉLÈVE DÉSACTIVÉ"))
            self.photo.set_photo(self._services.students.get_photo(self._student_id))
            values = {
                "matricule": s.matricule, "last_name": s.last_name.upper(), "first_name": s.first_name,
                "gender": s.gender_label, "birth": format_date(s.birth_date), "birth_place": s.birth_place,
                "phone": s.phone, "address": s.address, "guardian": s.guardian_name,
                "guardian_phone": s.guardian_phone, "guardian_address": s.guardian_address,
            }
            for key, value in values.items():
                self.fields[key].setText(value or "—")

            enrollments = self._services.enrollments.list_for_student(self._student_id)
            current = combo_value(self.enrollment_combo)
            active_year = self._services.school.get_active_year()
            self.enrollment_combo.blockSignals(True)
            self.enrollment_combo.clear()
            for e in enrollments:
                self.enrollment_combo.addItem(f"{e.year_label} — {e.class_name}", e.id)
            target = current or next((e.id for e in enrollments if active_year and e.year_id == active_year.id), None)
            index = self.enrollment_combo.findData(target) if target else 0
            self.enrollment_combo.setCurrentIndex(max(index, 0))
            self.enrollment_combo.blockSignals(False)
            if not enrollments:
                self.enrollment_combo.addItem("Aucune inscription", None)
            self._enrollments = {e.id: e for e in enrollments}
            history = self._services.enrollments.history_for_student(self._student_id)
            self.enrollments_table.set_rows(
                [[e.year_label, e.class_name, e.enrollment_date, e.status_label,
                  b.due if b.fee_defined else None, b.paid, b.remaining, b.status] for e, b in history],
                [e.id for e, _ in history],
            )
            if self.attendance_table is not None:
                from app.services.attendance_service import AttendanceStats

                records = self._services.attendance.list_records(self._user, student_id=self._student_id)
                stats = AttendanceStats.from_rows(records)
                self.attendance_table.set_rows(
                    [[r.event_date, r.kind_label, f"{r.minutes_late} min" if r.minutes_late else "", r.reason,
                      r.status_label] for r in records], [r.id for r in records])
                self.attendance_stats.setText(
                    f"{stats.absences} absence(s) dont {stats.justified_absences} justifiée(s) et "
                    f"{stats.unjustified_absences} non justifiée(s) — {stats.lates} retard(s) "
                    f"({stats.late_minutes} min) — toutes années confondues")
            if self.audit_table is not None:
                logs = self._services.audit.list_for_student(self._user, self._student_id)
                self.audit_table.set_rows(
                    [[log.created_at, log.username, log.action_label, log.description] for log in logs],
                    [log.id for log in logs],
                )

            receipts = self._services.receipts.list_receipts(student_id=self._student_id)
            self.receipts_table.set_rows(
                [[r.receipt_number, r.issued_at, r.year_label, r.amount, r.payer_name,
                  "Annulé" if r.is_cancelled else "Valide"] for r in receipts],
                [r.id for r in receipts],
            )
            self._load_enrollment()

    def _load_enrollment(self) -> None:
        enrollment_id = combo_value(self.enrollment_combo)
        e = getattr(self, "_enrollments", {}).get(enrollment_id)
        if e is None:
            for label in (self.class_label, self.enroll_status, self.due, self.paid, self.remaining, self.status):
                label.setText("—")
            self.payments_table.set_rows([])
            if self.results_table is not None:
                self.results_table.set_rows([])
            if hasattr(self, "pay_button"):
                self.pay_button.setEnabled(False)
            return
        self.class_label.setText(e.class_name)
        self.enroll_status.setText(e.status_label)
        balance = self._services.payments.get_balance(e.id)
        self.due.setText(format_money(balance.due) if balance.fee_defined else "Non défini")
        self.paid.setText(format_money(balance.paid))
        self.remaining.setText(format_money(balance.remaining))
        self.remaining.setStyleSheet(f"color: {theme.DANGER if balance.remaining else theme.SUCCESS};")
        self.status.setText(balance.status)
        self.status.setStyleSheet(status_style(balance.status) + " font-size: 13pt;")
        if hasattr(self, "pay_button"):
            self.pay_button.setEnabled(e.status == ENROLLMENT_ACTIVE and balance.fee_defined and balance.remaining > 0)

        self._load_results(e.id)
        payments = self._services.payments.list_payments(enrollment_id=e.id)
        self._payments = {p.id: p for p in payments}
        self.payments_table.set_rows(
            [[p.payment_date, p.receipt_number, p.amount, p.payment_method, p.payer_name, p.recorded_by,
              "Annulé" if p.is_cancelled else "Valide"] for p in payments],
            [p.id for p in payments],
        )

    def _load_results(self, enrollment_id: int) -> None:
        if self.results_table is None:
            return
        from app.services.grade_service import format_average

        archived = {c.term_label: c for c in self._services.report_cards.list_archive(enrollment_id)}
        rows, ids = [], []
        for term, average, rank, ranked in self._services.grades.student_term_summary(self._user, enrollment_id):
            card = archived.get(term.label)
            rows.append([term.label, format_average(average), f"{rank} sur {ranked}" if average is not None else "—",
                         card.decision if card else "",
                         card.pdf_path.name if card and card.pdf_path and card.pdf_path.exists() else ""])
            ids.append(term.label)
        self._archived_cards = archived
        self.results_table.set_rows(rows, ids)

    def open_report_card(self) -> None:
        card = getattr(self, "_archived_cards", {}).get(self.results_table.selected_id())
        if card is None or card.pdf_path is None or not card.pdf_path.exists():
            info(self, "Bulletin", "Aucun bulletin archivé pour ce trimestre (menu « Notes & bulletins »).")
            return
        PdfPreviewDialog(card.pdf_path, f"Bulletin — {card.term_label}", self).exec()

    # ------------------------------------------------------------ actions
    def show_sheet(self) -> None:
        with ui_guard(self, "la création de la fiche élève") as guard:
            path = self._services.student_sheets.generate(self._user, self._student_id)
        if guard.ok:
            PdfPreviewDialog(path, f"Fiche élève — {self.title.text()}", self).exec()

    def edit_student(self) -> None:
        if StudentFormDialog(self._services, self._user, self._student_id, self).exec() == QDialog.DialogCode.Accepted:
            self.reload()

    def enroll(self) -> None:
        if EnrollDialog(self._services, self._user, self._student_id, self).exec() == QDialog.DialogCode.Accepted:
            self.enrollment_combo.clear()
            self.reload()

    def edit_enrollment(self) -> None:
        enrollment_id = combo_value(self.enrollment_combo)
        if enrollment_id is None:
            info(self, "Inscription", "Cet élève n'a aucune inscription.")
            return
        if EnrollmentEditDialog(self._services, self._user, enrollment_id, self).exec() == QDialog.DialogCode.Accepted:
            self.reload()

    def new_payment(self) -> None:
        enrollment_id = combo_value(self.enrollment_combo)
        dialog = PaymentDialog(self._services, self._user, student_id=self._student_id,
                               enrollment_id=enrollment_id, parent=self)
        dialog.exec()
        self.reload()

    def _selected_payment(self):
        payment_id = self.payments_table.selected_id()
        if payment_id is None:
            info(self, "Paiements", "Sélectionnez un paiement dans l'historique.")
            return None
        return self._payments.get(payment_id)

    def show_receipt(self) -> None:
        payment = self._selected_payment()
        if payment and payment.receipt_id:
            self._open_receipt(payment.receipt_id)

    def _open_receipt(self, receipt_id: int) -> None:
        with ui_guard(self, "l'affichage du reçu"):
            ReceiptPreviewDialog(self._services, receipt_id, self).exec()

    def print_receipt(self) -> None:
        payment = self._selected_payment()
        if payment and payment.receipt_id:
            with ui_guard(self, "l'impression"):
                print_pdf(self, self._services.receipts.ensure_pdf(payment.receipt_id))

    def cancel_payment(self) -> None:
        payment = self._selected_payment()
        if payment is None:
            return
        if payment.is_cancelled:
            info(self, "Paiement", "Ce paiement est déjà annulé.")
            return
        if CancelPaymentDialog(self._services, self._user, payment, self).exec() == QDialog.DialogCode.Accepted:
            self.reload()
