"""Absences et retards : appel de classe, saisie individuelle, justification, statistiques et rapport."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QTime, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from app.config.constants import ATTENDANCE_KIND_LABELS, ATTENDANCE_LATE
from app.exceptions import ValidationError
from app.services.attendance_service import AttendanceRow, AttendanceStats
from app.services.container import Services
from app.services.permissions import PERM_ATTENDANCE_EDIT, PERM_EXPORT, CurrentUser
from app.views.student_picker import StudentPickerDialog
from app.views.ui_helpers import (
    combo_value,
    confirm,
    date_edit,
    export_button,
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
from app.widgets.data_table import DATE, STATUS, Col, DataTable
from app.widgets.search_bar import SearchBar
from app.widgets.stat_card import StatCard

REPORT_COLUMNS = (("Date", "date"), ("Type", "text"), ("Heure", "text"), ("Retard (min)", "text"),
                  ("Matricule", "text"), ("Élève", "text"), ("Classe", "text"), ("Motif", "text"),
                  ("Statut", "text"), ("Justification", "text"))


def report_rows(rows: list[AttendanceRow]) -> list[list[object]]:
    return [[r.event_date, r.kind_label, r.event_time.strftime("%H:%M") if r.event_time else "",
             r.minutes_late or "", r.matricule, r.student_name, r.class_name, r.reason or "", r.status_label,
             r.justification or ""] for r in rows]


def stats_summary(stats: AttendanceStats) -> list[tuple[str, str]]:
    return [("Absences", str(stats.absences)), ("dont justifiées", str(stats.justified_absences)),
            ("dont non justifiées", str(stats.unjustified_absences)), ("Retards", str(stats.lates)),
            ("dont justifiés", str(stats.justified_lates)), ("Minutes de retard", str(stats.late_minutes))]


class AttendanceDialog(QDialog):
    """Ajout ou modification d'une absence / d'un retard."""

    def __init__(self, services: Services, user: CurrentUser, row: AttendanceRow | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user, self._row = services, user, row
        self._enrollment_id = row.enrollment_id if row else None
        self.setWindowTitle("Modifier" if row else "Nouvelle absence / nouveau retard")
        self.setMinimumWidth(480)
        self.student = QLabel(f"{row.student_name} — {row.class_name}" if row else "Aucun élève choisi")
        self.student.setObjectName("SectionTitle")
        pick = make_button("Choisir l'élève…", icon_name="search", slot=self.pick)
        pick.setEnabled(row is None)
        self.kind = QComboBox()
        for value, label in ATTENDANCE_KIND_LABELS.items():
            self.kind.addItem(label, value)
        self.when = date_edit(row.event_date if row else None, max_today=True)
        self.time = QTimeEdit(QTime(7, 30))
        self.time.setDisplayFormat("HH:mm")
        self.no_time = QCheckBox("Heure non précisée")
        self.minutes = QSpinBox()
        self.minutes.setRange(0, 600)
        self.minutes.setSuffix(" min")
        self.reason = QLineEdit()
        self.justification = QLineEdit()
        self.justified = QCheckBox("Justifié(e)")
        self.kind.currentIndexChanged.connect(lambda _i: self.minutes.setEnabled(combo_value(self.kind) == ATTENDANCE_LATE))
        if row:
            select_combo_value(self.kind, row.kind)
            if row.event_time:
                self.time.setTime(QTime(row.event_time.hour, row.event_time.minute))
            self.no_time.setChecked(row.event_time is None)
            self.minutes.setValue(row.minutes_late or 0)
            self.reason.setText(row.reason or "")
            self.justification.setText(row.justification or "")
            self.justified.setChecked(row.is_justified)
        else:
            self.no_time.setChecked(True)
        self.minutes.setEnabled(combo_value(self.kind) == ATTENDANCE_LATE)
        student_row = QHBoxLayout()
        student_row.addWidget(self.student, 1)
        student_row.addWidget(pick)
        time_row = QHBoxLayout()
        time_row.addWidget(self.time)
        time_row.addWidget(self.no_time)
        form = QFormLayout()
        form.addRow("Élève * :", student_row)
        form.addRow("Type * :", self.kind)
        form.addRow("Date * :", self.when)
        form.addRow("Heure :", time_row)
        form.addRow("Durée du retard :", self.minutes)
        form.addRow("Motif :", self.reason)
        form.addRow("Justification :", self.justification)
        form.addRow("", self.justified)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def pick(self) -> None:
        picker = StudentPickerDialog(self._services, self)
        if picker.exec() != QDialog.DialogCode.Accepted or picker.selected_student_id is None:
            return
        year = self._services.school.get_active_year()
        enrollment = (self._services.enrollments.get_for_student(picker.selected_student_id, year.id)
                      if year else None)
        if enrollment is None:
            info(self, "Absences", "Cet élève n'est pas inscrit pour l'année active.")
            return
        self._enrollment_id = enrollment.id
        self.student.setText(f"{enrollment.student_name} — {enrollment.class_name}")

    def save(self) -> None:
        if self._enrollment_id is None:
            info(self, "Absences", "Choisissez d'abord l'élève.")
            return
        qt = self.time.time()
        values = dict(kind=combo_value(self.kind), event_date=from_qdate(self.when.date()),
                      event_time=None if self.no_time.isChecked() else f"{qt.hour():02d}:{qt.minute():02d}",
                      minutes_late=self.minutes.value() or None, reason=self.reason.text(),
                      justification=self.justification.text(), is_justified=self.justified.isChecked())
        with ui_guard(self, "l'enregistrement") as guard:
            if self._row:
                self._services.attendance.update(self._user, self._row.id, **values)
            else:
                self._services.attendance.record(self._user, self._enrollment_id, **values)
        if guard.ok:
            self.accept()


class RollCallTab(QWidget):
    """Appel : cocher les absents, indiquer les minutes de retard, enregistrer."""

    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self._lines = []
        self.year = QComboBox()
        self.klass = QComboBox()
        self.when = date_edit(max_today=True)
        self.year.currentIndexChanged.connect(lambda _i: self.refresh())
        self.klass.currentIndexChanged.connect(lambda _i: self.load())
        self.when.dateChanged.connect(lambda _d: self.load())
        self.reason = QLineEdit()
        self.reason.setPlaceholderText("Motif commun (facultatif)")
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Matricule", "Élève", "Absent", "Retard (min)"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.summary = muted()
        top = QHBoxLayout()
        for label, widget in (("Année :", self.year), ("Classe :", self.klass), ("Date :", self.when)):
            top.addWidget(QLabel(label))
            top.addWidget(widget)
        top.addWidget(self.reason, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(self.summary, 1)
        bottom.addWidget(make_button("Enregistrer l'appel", "success", "check", self.save))
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(muted("Cochez les absents, saisissez les minutes de retard, puis enregistrez. "
                               "Décocher un élève retire son absence non justifiée de ce jour."))
        layout.addWidget(self.table, 1)
        layout.addLayout(bottom)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement"):
            fill_year_combo(self.year, self._services.school.list_years())
            classes = self._services.school.list_classes(include_inactive=False)
            visible = self._services.grades.visible_class_ids(self._user, combo_value(self.year)) \
                if combo_value(self.year) else None
            if visible is not None:
                classes = [c for c in classes if c.id in visible]
            fill_class_combo(self.klass, classes, include_all=False)
            self.load()

    def load(self) -> None:
        year_id, class_id = combo_value(self.year), combo_value(self.klass)
        self.table.setRowCount(0)
        if not (year_id and class_id):
            self.summary.setText("Choisissez une classe.")
            return
        with ui_guard(self, "le chargement de la liste d'appel"):
            self._lines = self._services.attendance.roll_call_sheet(self._user, class_id, year_id,
                                                                    from_qdate(self.when.date()))
            self.table.setRowCount(len(self._lines))
            for row, line in enumerate(self._lines):
                for col, text in ((0, line.matricule), (1, line.student_name)):
                    item = QTableWidgetItem(text)
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.table.setItem(row, col, item)
                absent = QCheckBox()
                absent.setChecked(line.absent)
                minutes = QSpinBox()
                minutes.setRange(0, 600)
                minutes.setSpecialValueText("—")
                minutes.setValue(line.minutes_late or 0)
                self.table.setCellWidget(row, 2, absent)
                self.table.setCellWidget(row, 3, minutes)
            already = sum(line.absent for line in self._lines) + sum(bool(line.minutes_late) for line in self._lines)
            self.summary.setText(f"{len(self._lines)} élève(s)" + (f" — {already} déjà noté(s) ce jour" if already else ""))

    def values(self) -> dict[int, tuple[bool, int | None]]:
        return {line.enrollment_id: (self.table.cellWidget(row, 2).isChecked(),
                                     self.table.cellWidget(row, 3).value() or None)
                for row, line in enumerate(self._lines)}

    def save(self) -> None:
        year_id, class_id = combo_value(self.year), combo_value(self.klass)
        if not self._lines:
            info(self, "Appel", "Aucun élève dans cette classe.")
            return
        with ui_guard(self, "l'enregistrement de l'appel") as guard:
            absences, lates = self._services.attendance.save_roll_call(
                self._user, class_id, year_id, from_qdate(self.when.date()), self.values(), self.reason.text())
        if guard.ok:
            info(self, "Appel enregistré", f"{absences} absence(s) et {lates} retard(s) enregistrés.")
            self.load()


class HistoryTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self._rows: dict[int, AttendanceRow] = {}
        self.year = QComboBox()
        self.klass = QComboBox()
        self.kind = QComboBox()
        self.kind.addItem("Absences et retards", None)
        for value, label in ATTENDANCE_KIND_LABELS.items():
            self.kind.addItem(label + "s", value)
        self.status = QComboBox()
        for label, value in (("Tous les statuts", None), ("Justifiés", True), ("Non justifiés", False)):
            self.status.addItem(label, value)
        self.use_dates = QCheckBox("Du")
        self.date_from = date_edit(date(date.today().year, 1, 1))
        self.date_to = date_edit()
        self.search = SearchBar("Élève, matricule ou motif…")
        for combo in (self.year, self.klass, self.kind, self.status):
            combo.currentIndexChanged.connect(lambda _i: self.reload())
        self.use_dates.toggled.connect(lambda _c: self.reload())
        self.date_from.dateChanged.connect(lambda _d: self.reload())
        self.date_to.dateChanged.connect(lambda _d: self.reload())
        self.search.search_changed.connect(lambda _q: self.reload())

        from app.config import theme

        self.cards = {key: StatCard(title, accent=getattr(theme, color)) for key, title, color in (
            ("absences", "Absences", "DANGER"), ("lates", "Retards", "WARNING"),
            ("justified", "Absences justifiées", "SUCCESS"), ("unjustified", "Absences non justifiées", "DANGER"))}
        cards = QGridLayout()
        for i, card in enumerate(self.cards.values()):
            cards.addWidget(card, 0, i)
        self.table = DataTable((Col("Date", DATE), Col("Type", STATUS), Col("Heure"), Col("Retard"),
                                Col("Élève"), Col("Classe"), Col("Motif", stretch=True), Col("Statut", STATUS)))
        self.table.row_activated.connect(lambda _id: self.edit())
        filters = QHBoxLayout()
        for widget in (QLabel("Année :"), self.year, QLabel("Classe :"), self.klass, self.kind, self.status,
                       self.use_dates, self.date_from, QLabel("au"), self.date_to):
            filters.addWidget(widget)
        filters.addStretch(1)
        actions = QHBoxLayout()
        actions.addWidget(self.search, 1)
        if user.can(PERM_ATTENDANCE_EDIT):
            for button in (make_button("Ajouter", "primary", "plus", self.create),
                           make_button("Modifier", icon_name="edit", slot=self.edit),
                           make_button("Justifier", icon_name="check", slot=self.justify),
                           make_button("Supprimer", "danger", "trash", self.delete)):
                actions.addWidget(button)
        if user.can(PERM_EXPORT):
            actions.addWidget(export_button(self, self.export, "Exporter le rapport", "l'export du rapport"))
        layout = QVBoxLayout(self)
        layout.addLayout(filters)
        layout.addLayout(cards)
        layout.addLayout(actions)
        layout.addWidget(self.table, 1)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement"):
            fill_year_combo(self.year, self._services.school.list_years())
            classes = self._services.school.list_classes()
            visible = self._services.grades.visible_class_ids(self._user, combo_value(self.year)) \
                if combo_value(self.year) else None
            if visible is not None:
                classes = [c for c in classes if c.id in visible]
            fill_class_combo(self.klass, classes)
            self.reload()

    def _query(self) -> dict:
        return dict(class_id=combo_value(self.klass), kind=combo_value(self.kind), justified=combo_value(self.status),
                    date_from=from_qdate(self.date_from.date()) if self.use_dates.isChecked() else None,
                    date_to=from_qdate(self.date_to.date()) if self.use_dates.isChecked() else None,
                    query=self.search.query())

    def reload(self) -> None:
        with ui_guard(self, "le chargement des absences"):
            rows = self._services.attendance.list_records(self._user, combo_value(self.year), **self._query())
            self._rows = {r.id: r for r in rows}
            self.table.set_rows([[r.event_date, r.kind_label, r.event_time.strftime("%H:%M") if r.event_time else "",
                                  f"{r.minutes_late} min" if r.minutes_late else "", r.student_name, r.class_name,
                                  r.reason, r.status_label] for r in rows],
                                [r.id for r in rows])
            stats = AttendanceStats.from_rows(rows)
            self.cards["absences"].set_value(str(stats.absences))
            self.cards["lates"].set_value(f"{stats.lates}")
            self.cards["justified"].set_value(str(stats.justified_absences))
            self.cards["unjustified"].set_value(str(stats.unjustified_absences))

    def _selected(self) -> AttendanceRow | None:
        row = self._rows.get(self.table.selected_id())
        if row is None:
            info(self, "Absences", "Sélectionnez une ligne dans la liste.")
        return row

    def create(self) -> None:
        if AttendanceDialog(self._services, self._user, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.reload()

    def edit(self) -> None:
        row = self._selected()
        if row and self._user.can(PERM_ATTENDANCE_EDIT) and AttendanceDialog(
                self._services, self._user, row, self).exec() == QDialog.DialogCode.Accepted:
            self.reload()

    def justify(self) -> None:
        row = self._selected()
        if row is None:
            return
        text, ok = QInputDialog.getText(self, "Justifier", f"Justification pour {row.student_name} "
                                        f"({row.kind_label.lower()} du {row.event_date:%d/%m/%Y}) :",
                                        text=row.justification or "")
        if ok:
            with ui_guard(self, "la justification"):
                self._services.attendance.justify(self._user, row.id, text)
            self.reload()

    def delete(self) -> None:
        row = self._selected()
        if row and confirm(self, "Supprimer", f"Supprimer cette {row.kind_label.lower()} de {row.student_name} ?",
                           danger=True):
            with ui_guard(self, "la suppression"):
                self._services.attendance.delete(self._user, row.id)
            self.reload()

    def export(self, fmt: str):
        rows = [self._rows[i] for i in self.table.row_ids()]
        if not rows:
            raise ValidationError("Aucune ligne à exporter.")
        title = f"Rapport des absences et retards — {self.klass.currentText()} — {self.year.currentText()}"
        return self._services.exports.export_table(
            self._user, "absences_retards", title.replace("  (active)", ""), REPORT_COLUMNS, report_rows(rows), fmt,
            landscape=True, summary=stats_summary(AttendanceStats.from_rows(rows)))


class AttendancePage(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tabs = QTabWidget()
        self.roll_call = RollCallTab(services, user) if user.can(PERM_ATTENDANCE_EDIT) else None
        self.history = HistoryTab(services, user)
        if self.roll_call:
            self.tabs.addTab(self.roll_call, "Appel de la classe")
        self.tabs.addTab(self.history, "Historique && statistiques")
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        layout = page_layout(self)
        layout.addLayout(page_header("Absences & retards", "Appel quotidien, justifications et statistiques."))
        layout.addWidget(self.tabs, 1)

    def refresh(self) -> None:
        widget = self.tabs.currentWidget()
        if hasattr(widget, "refresh"):
            widget.refresh()

