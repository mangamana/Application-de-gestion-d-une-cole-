"""Emplois du temps : grille hebdomadaire par classe ou par enseignant, saisie avec contrôle des conflits."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import time

from PySide6.QtCore import QTime, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from app.config.constants import WEEKDAYS
from app.exceptions import ValidationError
from app.services.container import Services
from app.services.pdf.timetable_pdf import room_label, subject_color, time_bounds
from app.services.permissions import PERM_EXPORT, PERM_TIMETABLE_EDIT, CurrentUser
from app.services.timetable_service import SlotRow, hhmm
from app.views.ui_helpers import (
    combo_value,
    confirm,
    export_button,
    fill_class_combo,
    fill_year_combo,
    info,
    make_button,
    muted,
    page_header,
    page_layout,
    select_combo_value,
    ui_guard,
)

SLOT_ROLE = Qt.ItemDataRole.UserRole + 10
MODE_CLASS, MODE_TEACHER = "class", "teacher"


class TimetableGrid(QTableWidget):
    """Grille en lecture seule : colonnes = jours, lignes = intervalles horaires."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setWordWrap(True)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.verticalHeader().setDefaultSectionSize(76)
        self.slots: list[SlotRow] = []

    def show_slots(self, slots: Sequence[SlotRow], show: str = "teacher") -> None:
        self.clear()
        self.clearSpans()
        self.slots = list(slots)
        days = [d for d in WEEKDAYS if d <= 5 or any(s.weekday == d for s in slots)]
        bounds = time_bounds(slots)
        self.setColumnCount(len(days))
        self.setRowCount(len(bounds))
        self.setHorizontalHeaderLabels([WEEKDAYS[d] for d in days])
        self.setVerticalHeaderLabels([f"{hhmm(a)}\n{hhmm(b)}" for a, b in bounds])
        self.verticalHeader().setVisible(bool(bounds))
        starts = [a for a, _ in bounds]
        ends = [b for _, b in bounds]
        for s in slots:
            if s.weekday not in days:
                continue
            col, first, last = days.index(s.weekday), starts.index(s.start_time), ends.index(s.end_time)
            other = s.teacher_name if show == "teacher" else s.class_name
            text = "\n".join(v for v in (s.subject_name, other, room_label(s.room)) if v)
            item = QTableWidgetItem(text)
            item.setData(SLOT_ROLE, s.id)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setToolTip(f"{s.weekday_label} {s.hours}\n{text}")
            item.setBackground(QBrush(QColor(subject_color(s.subject_name))))
            item.setForeground(QBrush(QColor("#0F172A")))  # pastel : texte toujours sombre
            self.setItem(first, col, item)
            if last > first:
                self.setSpan(first, col, last - first + 1, 1)

    def selected_slot_id(self) -> int | None:
        item = self.currentItem()
        return item.data(SLOT_ROLE) if item is not None else None


class SlotDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, year_id: int, class_id: int | None = None,
                 teacher_id: int | None = None, slot: SlotRow | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user, self._year_id = services, user, year_id
        self._slot = slot
        self.setWindowTitle("Modifier le cours" if slot else "Nouveau cours")
        self.setMinimumWidth(460)
        self.klass = QComboBox()
        fill_class_combo(self.klass, services.school.list_classes(include_inactive=False), include_all=False,
                         select_id=slot.class_id if slot else class_id)
        self.subject = QComboBox()
        self.teacher = QComboBox()
        self.teacher.addItem("— Aucun —", None)
        for t in services.teachers.list_teachers():
            self.teacher.addItem(t.full_name, t.id)
        self.day = QComboBox()
        for number, label in WEEKDAYS.items():
            self.day.addItem(label, number)
        self.start = QTimeEdit(QTime(8, 0))
        self.end = QTimeEdit(QTime(10, 0))
        for edit in (self.start, self.end):
            edit.setDisplayFormat("HH:mm")
        self.room = QLineEdit()
        self.room.setCompleter(QCompleter(services.timetable.rooms(year_id)))
        self.room.setPlaceholderText("ex. Salle 2")
        self.klass.currentIndexChanged.connect(lambda _i: self._fill_subjects())
        self.subject.currentIndexChanged.connect(lambda _i: self._default_teacher())
        self._fill_subjects()
        if slot:
            select_combo_value(self.subject, slot.subject_id)
            select_combo_value(self.teacher, slot.teacher_id)
            select_combo_value(self.day, slot.weekday)
            self.start.setTime(QTime(slot.start_time.hour, slot.start_time.minute))
            self.end.setTime(QTime(slot.end_time.hour, slot.end_time.minute))
            self.room.setText(slot.room or "")
        elif teacher_id:
            select_combo_value(self.teacher, teacher_id)
        form = QFormLayout()
        form.addRow("Classe * :", self.klass)
        form.addRow("Matière * :", self.subject)
        form.addRow("Enseignant :", self.teacher)
        form.addRow("Jour * :", self.day)
        form.addRow("Début * :", self.start)
        form.addRow("Fin * :", self.end)
        form.addRow("Salle :", self.room)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(muted("Les conflits (classe, enseignant ou salle déjà occupés) sont refusés."))
        layout.addWidget(buttons)

    def _fill_subjects(self) -> None:
        current = combo_value(self.subject)
        class_id = combo_value(self.klass)
        assigned = self._services.subjects.list_assignments(self._year_id, class_id) if class_id else []
        subjects = ([(a.subject_id, a.subject_name) for a in assigned] or
                    [(s.id, s.name) for s in self._services.subjects.list_subjects(include_inactive=False)])
        self.subject.blockSignals(True)
        self.subject.clear()
        for subject_id, name in subjects:
            self.subject.addItem(name, subject_id)
        select_combo_value(self.subject, current)
        self.subject.blockSignals(False)
        self._default_teacher()

    def _default_teacher(self) -> None:
        class_id, subject_id = combo_value(self.klass), combo_value(self.subject)
        if class_id and subject_id and self._slot is None:
            teacher_id = self._services.timetable.default_teacher(self._year_id, class_id, subject_id)
            if teacher_id:
                select_combo_value(self.teacher, teacher_id)

    def save(self) -> None:
        if combo_value(self.klass) is None or combo_value(self.subject) is None:
            info(self, "Emploi du temps", "Choisissez une classe et une matière.")
            return
        start, end = self.start.time(), self.end.time()
        with ui_guard(self, "l'enregistrement du cours") as guard:
            self._services.timetable.save_slot(
                self._user, self._year_id, combo_value(self.klass), combo_value(self.subject),
                combo_value(self.teacher), combo_value(self.day), time(start.hour(), start.minute()),
                time(end.hour(), end.minute()), self.room.text(), self._slot.id if self._slot else None)
        if guard.ok:
            self.accept()


class TimetablePage(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self.mode = QComboBox()
        self.mode.addItem("Par classe", MODE_CLASS)
        self.mode.addItem("Par enseignant", MODE_TEACHER)
        self.year = QComboBox()
        self.target = QComboBox()
        self.target.setMinimumWidth(220)
        self.mode.currentIndexChanged.connect(lambda _i: self.refresh())
        self.year.currentIndexChanged.connect(lambda _i: self.reload())
        self.target.currentIndexChanged.connect(lambda _i: self.reload())
        self.grid = TimetableGrid()
        self.grid.cellDoubleClicked.connect(lambda _r, _c: self.edit() if user.can(PERM_TIMETABLE_EDIT) else None)
        self.hours = muted()

        buttons = []
        if user.can(PERM_TIMETABLE_EDIT):
            buttons += [make_button("Ajouter un cours", "primary", "plus", self.create),
                        make_button("Modifier", icon_name="edit", slot=self.edit),
                        make_button("Supprimer", "danger", "trash", self.delete)]
        if user.can(PERM_EXPORT):
            buttons.append(export_button(self, self.export, context="l'export de l'emploi du temps",
                                         formats=("pdf", "xlsx", "csv")))
        top = QHBoxLayout()
        for label, combo in (("Affichage :", self.mode), ("Année :", self.year), ("", self.target)):
            if label:
                top.addWidget(QLabel(label))
            top.addWidget(combo)
        top.addStretch(1)
        layout = page_layout(self)
        layout.addLayout(page_header("Emplois du temps", "Double-cliquez sur un cours pour le modifier.", buttons))
        layout.addLayout(top)
        layout.addWidget(self.grid, 1)
        layout.addWidget(self.hours)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement"):
            fill_year_combo(self.year, self._services.school.list_years())
            current = combo_value(self.target)
            self.target.blockSignals(True)
            self.target.clear()
            if combo_value(self.mode) == MODE_CLASS:
                for c in self._services.school.list_classes(include_inactive=False):
                    self.target.addItem(c.name, c.id)
            else:
                for t in self._services.teachers.list_teachers():
                    self.target.addItem(t.full_name, t.id)
                if self._user.teacher_id:
                    select_combo_value(self.target, self._user.teacher_id)
            select_combo_value(self.target, current)
            self.target.blockSignals(False)
            self.reload()

    def _slots(self) -> list[SlotRow]:
        year_id, target = combo_value(self.year), combo_value(self.target)
        if not year_id or not target:
            return []
        if combo_value(self.mode) == MODE_CLASS:
            return self._services.timetable.list_slots(year_id, class_id=target)
        return self._services.timetable.list_slots(year_id, teacher_id=target)

    def reload(self) -> None:
        with ui_guard(self, "le chargement de l'emploi du temps"):
            slots = self._slots()
            by_class = combo_value(self.mode) == MODE_CLASS
            self.grid.show_slots(slots, show="teacher" if by_class else "class")
            total = sum(s.duration_minutes for s in slots) / 60
            self.hours.setText(f"{len(slots)} cours — {total:g} h par semaine" if slots else
                               "Aucun cours planifié pour cette sélection.")

    def create(self) -> None:
        year_id = combo_value(self.year)
        if not year_id:
            info(self, "Emploi du temps", "Aucune année scolaire.")
            return
        by_class = combo_value(self.mode) == MODE_CLASS
        dialog = SlotDialog(self._services, self._user, year_id,
                            class_id=combo_value(self.target) if by_class else None,
                            teacher_id=None if by_class else combo_value(self.target), parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.reload()

    def _selected(self) -> SlotRow | None:
        slot_id = self.grid.selected_slot_id()
        slot = next((s for s in self.grid.slots if s.id == slot_id), None)
        if slot is None:
            info(self, "Emploi du temps", "Sélectionnez un cours dans la grille.")
        return slot

    def edit(self) -> None:
        slot = self._selected()
        if slot and SlotDialog(self._services, self._user, slot.year_id, slot=slot,
                               parent=self).exec() == QDialog.DialogCode.Accepted:
            self.reload()

    def delete(self) -> None:
        slot = self._selected()
        if slot and confirm(self, "Supprimer le cours",
                            f"Supprimer {slot.subject_name} ({slot.class_name}) le {slot.weekday_label.lower()} "
                            f"{slot.hours} ?", danger=True):
            with ui_guard(self, "la suppression du cours"):
                self._services.timetable.delete_slot(self._user, slot.id)
            self.reload()

    def export(self, fmt: str):
        slots = self._slots()
        if not slots:
            raise ValidationError("Aucun cours à exporter.")
        by_class = combo_value(self.mode) == MODE_CLASS
        who = self.target.currentText()
        return self._services.exports.export_timetable(
            self._user, slots, f"Emploi du temps — {'classe ' if by_class else ''}{who}",
            f"Année scolaire {self.year.currentText().replace('  (active)', '')}", who, fmt,
            show="teacher" if by_class else "class")

