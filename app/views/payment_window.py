"""Enregistrement d'un paiement (avec signatures) et liste des paiements."""

from __future__ import annotations

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.config import theme
from app.config.constants import ENROLLMENT_ACTIVE, PAYMENT_STATUS_PAID, PAYMENT_STATUS_PARTIAL
from app.exceptions import ValidationError
from app.services.container import Services
from app.services.finance import Balance
from app.services.payment_service import PaymentInput, PaymentResult, PaymentRow
from app.services.permissions import PERM_PAYMENTS_CANCEL, PERM_PAYMENTS_CREATE, CurrentUser
from app.utils.formatters import format_date, format_money
from app.utils.validators import parse_amount
from app.views.receipt_window import ReceiptPreviewDialog
from app.views.student_picker import StudentPickerDialog
from app.views.ui_helpers import (
    banner,
    combo_value,
    confirm,
    date_edit,
    fill_class_combo,
    fill_year_combo,
    from_qdate,
    info,
    make_button,
    muted,
    page_header,
    page_layout,
    ui_guard,
)
from app.widgets.data_table import DATE, MONEY, STATUS, Col, DataTable
from app.widgets.icons import icon
from app.widgets.search_bar import SearchBar
from app.widgets.signature_pad import SignaturePad

STATUS_COLOR = {PAYMENT_STATUS_PAID: "SUCCESS", PAYMENT_STATUS_PARTIAL: "WARNING"}


def status_style(status: str) -> str:
    return f"color: {getattr(theme, STATUS_COLOR.get(status, 'DANGER'))}; font-weight: 700;"


class PaymentDialog(QDialog):
    """Écran d'encaissement : élève → situation → paiement → signatures → reçu."""

    payment_recorded = Signal(object)

    def __init__(self, services: Services, user: CurrentUser, student_id: int | None = None,
                 enrollment_id: int | None = None, parent: QWidget | None = None,
                 show_receipt: bool = True) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._show_receipt = show_receipt
        self._student_id: int | None = None
        self._balance: Balance | None = None
        self.result_data: PaymentResult | None = None
        self.setWindowTitle("Enregistrer un paiement")
        self.resize(1100, 720)

        # ---------------------------------------------------------- élève
        student_box = QGroupBox("Élève")
        self.student_label = QLabel("Aucun élève sélectionné")
        self.student_label.setObjectName("SectionTitle")
        self.student_info = muted()
        self.pick_button = make_button("Rechercher un élève", "primary", "search", self.pick_student)
        self.enrollment_combo = QComboBox()
        self.enrollment_combo.currentIndexChanged.connect(lambda _i: self._load_balance())
        grid = QGridLayout(student_box)
        grid.addWidget(self.student_label, 0, 0)
        grid.addWidget(self.pick_button, 0, 1, Qt.AlignmentFlag.AlignRight)
        grid.addWidget(self.student_info, 1, 0, 1, 2)
        grid.addWidget(QLabel("Inscription :"), 2, 0)
        grid.addWidget(self.enrollment_combo, 3, 0, 1, 2)

        # ---------------------------------------------------------- situation
        situation = QGroupBox("Situation de la scolarité")
        self.due_label = QLabel("—")
        self.paid_label = QLabel("—")
        self.remaining_label = QLabel("—")
        self.status_label = QLabel("—")
        for label in (self.due_label, self.paid_label, self.remaining_label):
            label.setObjectName("BalanceValue")
        sgrid = QGridLayout(situation)
        for col, (title, widget) in enumerate((("Montant de la scolarité", self.due_label),
                                               ("Déjà payé", self.paid_label),
                                               ("Reste à payer", self.remaining_label),
                                               ("Statut", self.status_label))):
            sgrid.addWidget(muted(title), 0, col)
            sgrid.addWidget(widget, 1, col)

        # ---------------------------------------------------------- paiement
        payment_box = QGroupBox("Nouveau paiement")
        self.amount = QLineEdit()
        self.amount.setPlaceholderText("Montant en FCFA")
        self.amount.textChanged.connect(lambda _t: self._check_amount())
        self.pay_all = make_button("Solder", slot=self._fill_remaining, tooltip="Saisir le reste à payer.")
        amount_row = QHBoxLayout()
        amount_row.addWidget(self.amount, 1)
        amount_row.addWidget(self.pay_all)
        self.amount_error = QLabel()
        self.amount_error.setObjectName("ErrorLabel")
        self.amount_error.setWordWrap(True)
        self.method = QComboBox()
        for method in services.app_settings.list_payment_methods():
            self.method.addItem(method.name)
        self.payer_name = QLineEdit()
        self.payer_name.setPlaceholderText("Nom de la personne ayant payé")
        self.payer_phone = QLineEdit()
        self.payer_phone.setPlaceholderText("Téléphone du payeur")
        self.payment_date = date_edit(max_today=True)
        self.reference = QLineEdit()
        self.reference.setPlaceholderText("N° de transaction, de chèque… (facultatif)")
        form = QFormLayout(payment_box)
        form.addRow("Montant * :", amount_row)
        form.addRow("", self.amount_error)
        form.addRow("Mode de paiement * :", self.method)
        form.addRow("Payé par * :", self.payer_name)
        form.addRow("Téléphone :", self.payer_phone)
        form.addRow("Date * :", self.payment_date)
        form.addRow("Référence :", self.reference)

        left = QVBoxLayout()
        left.addWidget(student_box)
        left.addWidget(situation)
        left.addWidget(payment_box, 1)

        # ---------------------------------------------------------- signatures
        self.payer_pad = SignaturePad()
        self.agent_pad = SignaturePad()
        right = QVBoxLayout()
        right.addWidget(self._signature_box("Signature du payeur", self.payer_pad, self.payer_name))
        right.addWidget(self._signature_box(f"Signature de l'agent — {user.full_name}", self.agent_pad))

        columns = QHBoxLayout()
        columns.addLayout(left, 3)
        columns.addLayout(right, 2)

        self.validate_button = make_button("VALIDER LE PAIEMENT", "success", "check", self.submit)
        self.validate_button.setEnabled(False)
        footer = QHBoxLayout()
        footer.addWidget(muted(f"Agent connecté : {user.full_name} ({user.role_label})"), 1)
        footer.addWidget(make_button("Annuler", slot=self.reject))
        footer.addWidget(self.validate_button)

        layout = QVBoxLayout(self)
        layout.addLayout(columns, 1)
        layout.addLayout(footer)

        if enrollment_id is not None:
            row = services.enrollments.get(enrollment_id)
            self.set_student(row.student_id, enrollment_id)
        elif student_id is not None:
            self.set_student(student_id)

    @staticmethod
    def _signature_box(title: str, pad: SignaturePad, name_source: QLineEdit | None = None) -> QGroupBox:
        box = QGroupBox(title)
        layout = QVBoxLayout(box)
        layout.addWidget(pad, 1)
        row = QHBoxLayout()
        if name_source is not None:
            caption = muted()
            name_source.textChanged.connect(lambda text: caption.setText(text))
            row.addWidget(caption, 1)
        else:
            row.addStretch(1)
        row.addWidget(make_button("Effacer", icon_name="cancel", slot=pad.clear))
        layout.addLayout(row)
        return box

    # ------------------------------------------------------------ élève et solde
    def pick_student(self) -> None:
        picker = StudentPickerDialog(self._services, self)
        if picker.exec() == QDialog.DialogCode.Accepted and picker.selected_student_id:
            self.set_student(picker.selected_student_id)

    def set_student(self, student_id: int, enrollment_id: int | None = None) -> None:
        with ui_guard(self, "le chargement de l'élève"):
            student = self._services.students.get_student(student_id)
            self._student_id = student_id
            self.student_label.setText(f"{student.full_name}")
            details = [f"Matricule : {student.matricule}"]
            if student.guardian_name:
                details.append(f"Parent : {student.guardian_name}")
            if student.guardian_phone:
                details.append(f"Tél. parent : {student.guardian_phone}")
            self.student_info.setText("   ·   ".join(details))
            if not self.payer_name.text().strip() and student.guardian_name:
                self.payer_name.setText(student.guardian_name)
            if not self.payer_phone.text().strip() and student.guardian_phone:
                self.payer_phone.setText(student.guardian_phone)

            enrollments = [e for e in self._services.enrollments.list_for_student(student_id)
                           if e.status == ENROLLMENT_ACTIVE]
            active_year = self._services.school.get_active_year()
            self.enrollment_combo.blockSignals(True)
            self.enrollment_combo.clear()
            for e in enrollments:
                self.enrollment_combo.addItem(f"{e.year_label} — {e.class_name}", e.id)
            target = enrollment_id
            if target is None and active_year:
                target = next((e.id for e in enrollments if e.year_id == active_year.id), None)
            index = self.enrollment_combo.findData(target) if target else 0
            self.enrollment_combo.setCurrentIndex(max(index, 0))
            self.enrollment_combo.blockSignals(False)
            if not enrollments:
                self.enrollment_combo.addItem("Aucune inscription active — inscrivez d'abord l'élève", None)
            self._load_balance()

    def _load_balance(self) -> None:
        enrollment_id = combo_value(self.enrollment_combo)
        self._balance = None
        if enrollment_id is None:
            for label in (self.due_label, self.paid_label, self.remaining_label, self.status_label):
                label.setText("—")
            self._check_amount()
            return
        with ui_guard(self, "le calcul du solde"):
            self._balance = self._services.payments.get_balance(enrollment_id)
            b = self._balance
            self.due_label.setText(format_money(b.due) if b.fee_defined else "Non défini")
            self.paid_label.setText(format_money(b.paid))
            self.remaining_label.setText(format_money(b.remaining))
            self.remaining_label.setStyleSheet(f"color: {theme.DANGER if b.remaining else theme.SUCCESS};")
            self.status_label.setText(b.status)
            self.status_label.setStyleSheet(status_style(b.status) + " font-size: 12pt;")
        self._check_amount()

    def _fill_remaining(self) -> None:
        if self._balance and self._balance.remaining > 0:
            self.amount.setText(str(self._balance.remaining))

    def _check_amount(self) -> bool:
        """Contrôle en direct : montant valide et ≤ reste à payer."""
        message = ""
        ok = False
        b = self._balance
        if b is None:
            message = "Sélectionnez un élève ayant une inscription active." if self._student_id else ""
        elif not b.fee_defined:
            message = ("⚠ Aucun prix de scolarité n'est défini pour cette classe et cette année "
                       "(menu « Frais de scolarité »).")
        elif b.remaining <= 0:
            message = "✔ La scolarité est entièrement payée."
        elif self.amount.text().strip():
            try:
                value = parse_amount(self.amount.text(), "Montant")
                if value > b.remaining:
                    message = "⚠ Le montant du paiement ne peut pas être supérieur au reste à payer."
                else:
                    ok = True
            except ValidationError as exc:
                message = f"⚠ {exc}"
        self.amount_error.setText(message)
        self.amount.setProperty("invalid", bool(message) and bool(self.amount.text().strip()))
        self.amount.style().unpolish(self.amount)
        self.amount.style().polish(self.amount)
        self.validate_button.setEnabled(ok)
        self.pay_all.setEnabled(bool(b and b.fee_defined and b.remaining > 0))
        return ok

    # ------------------------------------------------------------ validation
    def submit(self) -> None:
        if not self._check_amount():
            return
        enrollment_id = combo_value(self.enrollment_combo)
        missing = []
        if self.payer_pad.is_empty():
            missing.append("du payeur")
        if self.agent_pad.is_empty():
            missing.append("de l'agent")
        if missing and not confirm(
            self, "Signature manquante",
            f"La signature {' et '.join(missing)} est vide.\nLe reçu sera émis sans cette signature. Continuer ?",
        ):
            return
        amount = parse_amount(self.amount.text(), "Montant")
        if not confirm(
            self, "Confirmer le paiement",
            f"Encaisser {format_money(amount)} ({self.method.currentText()})\n"
            f"pour {self.student_label.text()},\npayé par {self.payer_name.text().strip() or '?'} ?",
        ):
            return

        data = PaymentInput(
            enrollment_id=enrollment_id,
            amount=amount,
            payment_method=self.method.currentText(),
            payer_name=self.payer_name.text(),
            payer_phone=self.payer_phone.text(),
            payment_date=from_qdate(self.payment_date.date()),
            reference=self.reference.text(),
            payer_signature=self.payer_pad.to_png_bytes(),
            agent_signature=self.agent_pad.to_png_bytes(),
        )
        with ui_guard(self, "l'enregistrement du paiement") as guard:
            self.result_data = self._services.payments.record_payment(self._user, data)
        if not guard.ok or self.result_data is None:
            return
        result = self.result_data
        self.payment_recorded.emit(result)
        message = (f"Paiement enregistré — reçu {result.receipt_number}. "
                   f"Nouveau reste à payer : {format_money(result.balance.remaining)} ({result.balance.status}).")
        if result.pdf_error:
            info(self, "Paiement enregistré",
                 f"{message}\n\n⚠ Le PDF n'a pas pu être généré ({result.pdf_error}).\n"
                 "Vous pourrez le régénérer depuis l'écran « Reçus ».")
        elif self._show_receipt:
            with ui_guard(self, "l'affichage du reçu"):
                ReceiptPreviewDialog(self._services, result.receipt_id, self, message=message).exec()
        self.accept()


class CancelPaymentDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, payment: PaymentRow,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._payment = payment
        self.setWindowTitle("Annuler un paiement")
        self.setMinimumWidth(480)

        self.reason = QPlainTextEdit()
        self.reason.setPlaceholderText("Motif de l'annulation (obligatoire)")
        self.reason.setFixedHeight(90)
        buttons = QDialogButtonBox()
        ok = buttons.addButton("Annuler le paiement", QDialogButtonBox.ButtonRole.AcceptRole)
        ok.setObjectName("DangerButton")
        buttons.addButton("Retour", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.submit)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(banner(
            "L'annulation est définitive et journalisée. Le paiement reste visible dans l'historique "
            "et le reçu sera marqué « ANNULÉ ».", "warning"))
        layout.addWidget(QLabel(
            f"<b>{payment.student_name}</b> ({payment.matricule}) — {payment.class_name}<br>"
            f"Paiement du {format_date(payment.payment_date)} : <b>{format_money(payment.amount)}</b> "
            f"({payment.payment_method})<br>Reçu : {payment.receipt_number or '—'}"))
        layout.addWidget(QLabel("Motif :"))
        layout.addWidget(self.reason)
        layout.addWidget(buttons)

    def submit(self) -> None:
        if not confirm(self, "Confirmation", "Confirmez-vous l'annulation de ce paiement ?", danger=True):
            return
        with ui_guard(self, "l'annulation du paiement") as guard:
            self._services.payments.cancel_payment(self._user, self._payment.id, self.reason.toPlainText())
        if guard.ok:
            self.accept()


class PaymentsPage(QWidget):
    COLUMNS = (
        Col("Date", DATE), Col("N° reçu", width=140), Col("Matricule"), Col("Élève", stretch=True),
        Col("Classe"), Col("Montant", MONEY), Col("Mode"), Col("Payeur"), Col("Agent"), Col("Statut", STATUS),
    )

    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._rows: dict[int, PaymentRow] = {}

        self.search = SearchBar("Élève, matricule, payeur, référence, n° de reçu…")
        self.search.search_changed.connect(lambda _q: self.refresh())
        self.year_combo = QComboBox()
        self.class_combo = QComboBox()
        self.method_combo = QComboBox()
        self.use_dates = QCheckBox("Du")
        self.date_from = date_edit()
        self.date_from.setDate(QDate.currentDate().addDays(-30))
        self.date_to = date_edit()
        self.show_cancelled = QCheckBox("Afficher les annulés")
        self.show_cancelled.setChecked(True)
        for combo in (self.year_combo, self.class_combo, self.method_combo):
            combo.currentIndexChanged.connect(lambda _i: self.refresh())
        for check in (self.use_dates, self.show_cancelled):
            check.toggled.connect(lambda _c: self.refresh())
        for edit in (self.date_from, self.date_to):
            edit.dateChanged.connect(lambda _d: self.use_dates.isChecked() and self.refresh())

        filters = QHBoxLayout()
        filters.addWidget(self.search, 2)
        filters.addWidget(self.year_combo)
        filters.addWidget(self.class_combo)
        filters.addWidget(self.method_combo)
        filters.addWidget(self.use_dates)
        filters.addWidget(self.date_from)
        filters.addWidget(QLabel("au"))
        filters.addWidget(self.date_to)
        filters.addWidget(self.show_cancelled)

        self.table = DataTable(self.COLUMNS)
        self.table.row_activated.connect(lambda _id: self.show_receipt())
        self.total_label = QLabel()
        self.total_label.setObjectName("SectionTitle")

        buttons = []
        if user.can(PERM_PAYMENTS_CREATE):
            buttons.append(make_button("Nouveau paiement", "primary", "plus", self.new_payment))
        buttons.append(make_button("Voir le reçu", icon_name="receipt", slot=self.show_receipt))
        if user.can(PERM_PAYMENTS_CANCEL):
            buttons.append(make_button("Annuler le paiement", icon_name="cancel", slot=self.cancel_payment))

        layout = page_layout(self)
        layout.addLayout(page_header("Paiements", "Historique des encaissements de scolarité.", buttons))
        layout.addLayout(filters)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.total_label)

    def _fill_filters(self) -> None:
        fill_year_combo(self.year_combo, self._services.school.list_years(), include_all=True)
        fill_class_combo(self.class_combo, self._services.school.list_classes())
        current = self.method_combo.currentData()
        self.method_combo.blockSignals(True)
        self.method_combo.clear()
        self.method_combo.addItem("Tous les modes", None)
        for method in self._services.app_settings.list_payment_methods(active_only=False):
            self.method_combo.addItem(method.name, method.name)
        index = self.method_combo.findData(current)
        self.method_combo.setCurrentIndex(max(index, 0))
        self.method_combo.blockSignals(False)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des paiements"):
            if self.year_combo.count() == 0:
                self._fill_filters()
            dates = self.use_dates.isChecked()
            rows = self._services.payments.list_payments(
                year_id=combo_value(self.year_combo),
                class_id=combo_value(self.class_combo),
                payment_method=combo_value(self.method_combo),
                date_from=from_qdate(self.date_from.date()) if dates else None,
                date_to=from_qdate(self.date_to.date()) if dates else None,
                include_cancelled=self.show_cancelled.isChecked(),
                query=self.search.query(),
                limit=5000,
            )
            self._rows = {r.id: r for r in rows}
            self.table.set_rows(
                [[r.payment_date, r.receipt_number, r.matricule, r.student_name, r.class_name, r.amount,
                  r.payment_method, r.payer_name, r.recorded_by, "Annulé" if r.is_cancelled else "Valide"]
                 for r in rows],
                [r.id for r in rows],
            )
            valid = [r for r in rows if not r.is_cancelled]
            self.total_label.setText(
                f"{len(valid)} paiement(s) valide(s) — Total encaissé : {format_money(sum(r.amount for r in valid))}"
            )

    def _selected(self) -> PaymentRow | None:
        payment_id = self.table.selected_id()
        if payment_id is None:
            info(self, "Paiements", "Sélectionnez d'abord un paiement dans la liste.")
            return None
        return self._rows.get(payment_id)

    def new_payment(self) -> None:
        dialog = PaymentDialog(self._services, self._user, parent=self)
        dialog.exec()
        self.refresh()

    def show_receipt(self) -> None:
        payment = self._selected()
        if payment is None:
            return
        if payment.receipt_id is None:
            info(self, "Reçu", "Aucun reçu n'est associé à ce paiement.")
            return
        with ui_guard(self, "l'affichage du reçu"):
            ReceiptPreviewDialog(self._services, payment.receipt_id, self).exec()

    def cancel_payment(self) -> None:
        payment = self._selected()
        if payment is None:
            return
        if payment.is_cancelled:
            info(self, "Paiement", "Ce paiement est déjà annulé.")
            return
        if CancelPaymentDialog(self._services, self._user, payment, self).exec() == QDialog.DialogCode.Accepted:
            info(self, "Paiement annulé", "Le paiement a été annulé et l'opération journalisée.")
            self.refresh()
