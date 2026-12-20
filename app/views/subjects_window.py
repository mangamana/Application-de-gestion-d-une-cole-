"""Matières et attributions (classe × matière × enseignant × coefficient, par année)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.services.container import Services
from app.exceptions import ValidationError
from app.services.permissions import PERM_EXPORT, CurrentUser
from app.services.subject_service import SubjectRow, format_coefficient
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
from app.widgets.data_table import BOOL, INT, Col, DataTable


def _buttons(dialog: QDialog) -> QDialogButtonBox:
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    box.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
    box.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
    box.accepted.connect(dialog.save)
    box.rejected.connect(dialog.reject)
    return box


class SubjectDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, subject: SubjectRow | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user, self._subject = services, user, subject
        self.setWindowTitle("Modifier la matière" if subject else "Nouvelle matière")
        self.code = QLineEdit(subject.code if subject else "")
        self.code.setPlaceholderText("ex. MATH")
        self.name = QLineEdit(subject.name if subject else "")
        self.active = QCheckBox("Matière active")
        self.active.setChecked(subject.is_active if subject else True)
        form = QFormLayout()
        form.addRow("Code * :", self.code)
        form.addRow("Nom * :", self.name)
        if subject:
            form.addRow("", self.active)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(_buttons(self))

    def save(self) -> None:
        with ui_guard(self, "l'enregistrement de la matière") as guard:
            if self._subject:
                self._services.subjects.update_subject(self._user, self._subject.id, self.code.text(),
                                                       self.name.text(), self.active.isChecked())
            else:
                self._services.subjects.create_subject(self._user, self.code.text(), self.name.text())
        if guard.ok:
            self.accept()


class AssignmentDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, year_id: int, class_id: int,
                 assignment_id: int | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self._year_id, self._class_id = year_id, class_id
        self.setWindowTitle("Attribution de cours")
        self.setMinimumWidth(460)
        self.subject = QComboBox()
        for s in services.subjects.list_subjects(include_inactive=False):
            self.subject.addItem(s.name, s.id)
        self.teacher = QLabel(services.school.head_teachers().get(class_id)
                              or "Aucun : choisissez-le dans « Classes & années »")
        self.coefficient = QDoubleSpinBox()
        self.coefficient.setRange(0.5, 20)
        self.coefficient.setSingleStep(0.5)
        self.coefficient.setDecimals(1)
        self.coefficient.setValue(1)
        self.hours = QSpinBox()
        self.hours.setRange(0, 40)
        self.hours.setSpecialValueText("Non précisé")
        form = QFormLayout()
        form.addRow("Matière * :", self.subject)
        form.addRow("Enseignant :", self.teacher)
        form.addRow("Coefficient * :", self.coefficient)
        form.addRow("Heures / semaine :", self.hours)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(_buttons(self))
        if assignment_id:
            a = services.subjects.get_assignment(assignment_id)
            select_combo_value(self.subject, a.subject_id)
            self.subject.setEnabled(False)
            if a.teacher_name:
                self.teacher.setText(a.teacher_name)
            self.coefficient.setValue(a.coefficient)
            self.hours.setValue(a.hours_per_week or 0)

    def save(self) -> None:
        if combo_value(self.subject) is None:
            info(self, "Attribution", "Créez d'abord une matière.")
            return
        with ui_guard(self, "l'enregistrement de l'attribution") as guard:
            self._services.subjects.set_assignment(
                self._user, self._year_id, self._class_id, combo_value(self.subject), None,
                self.coefficient.value(), self.hours.value() or None,
            )
        if guard.ok:
            self.accept()


class SubjectsTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self._rows: dict[int, SubjectRow] = {}
        self.table = DataTable((Col("Code"), Col("Matière", stretch=True), Col("Attributions", INT),
                                Col("Active", BOOL)))
        self.table.row_activated.connect(lambda _id: self.edit())
        buttons = QHBoxLayout()
        buttons.addWidget(make_button("Nouvelle matière", "primary", "plus", self.create))
        buttons.addWidget(make_button("Modifier", icon_name="edit", slot=self.edit))
        buttons.addWidget(make_button("Supprimer", "danger", "trash", self.delete))
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addLayout(buttons)
        layout.addWidget(self.table, 1)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des matières"):
            rows = self._services.subjects.list_subjects()
            self._rows = {r.id: r for r in rows}
            self.table.set_rows([[r.code, r.name, r.assignments, r.is_active] for r in rows], [r.id for r in rows])

    def _selected(self) -> SubjectRow | None:
        row = self._rows.get(self.table.selected_id())
        if row is None:
            info(self, "Matières", "Sélectionnez une matière dans la liste.")
        return row

    def create(self) -> None:
        if SubjectDialog(self._services, self._user, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def edit(self) -> None:
        row = self._selected()
        if row and SubjectDialog(self._services, self._user, row, self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def delete(self) -> None:
        row = self._selected()
        if row and confirm(self, "Supprimer", f"Supprimer la matière « {row.name} » ?", danger=True):
            with ui_guard(self, "la suppression de la matière"):
                self._services.subjects.delete_subject(self._user, row.id)
            self.refresh()


class AssignmentsTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self.year_combo = QComboBox()
        self.class_combo = QComboBox()
        for combo in (self.year_combo, self.class_combo):
            combo.currentIndexChanged.connect(lambda _i: self.refresh())
        self.table = DataTable((Col("Matière", stretch=True), Col("Enseignant"), Col("Coefficient"),
                                Col("Heures / semaine", INT)))
        self.table.row_activated.connect(lambda _id: self.edit())
        self.total = muted()
        self.class_teacher = muted()
        top = QHBoxLayout()
        top.addWidget(QLabel("Année :"))
        top.addWidget(self.year_combo)
        top.addWidget(QLabel("Classe :"))
        top.addWidget(self.class_combo, 1)
        top.addWidget(self.class_teacher)
        actions = QHBoxLayout()
        actions.addWidget(make_button("Ajouter une matière", "primary", "plus", self.create))
        actions.addWidget(make_button("Ajouter toutes les matières", icon_name="list", slot=self.add_all,
                                      tooltip="Ajoute à la classe les matières actives qu'elle n'a pas encore."))
        actions.addWidget(make_button("Modifier", icon_name="edit", slot=self.edit))
        actions.addWidget(make_button("Retirer", "danger", "trash", self.remove))
        actions.addWidget(make_button("Copier l'année précédente", icon_name="refresh", slot=self.copy))
        actions.addStretch(1)
        if user.can(PERM_EXPORT):
            actions.addWidget(export_button(self, self.export, context="l'export des attributions"))
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(actions)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.total)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des attributions"):
            fill_year_combo(self.year_combo, self._services.school.list_years())
            fill_class_combo(self.class_combo, self._services.school.list_classes(include_inactive=False),
                             include_all=False)
            year_id, class_id = combo_value(self.year_combo), combo_value(self.class_combo)
            rows = self._services.subjects.list_assignments(year_id, class_id) if year_id and class_id else []
            self.table.set_rows([[a.subject_name, a.teacher_name or "—", format_coefficient(a.coefficient),
                                  a.hours_per_week] for a in rows], [a.id for a in rows])
            head = self._services.school.head_teachers().get(class_id)
            self.class_teacher.setText(f"Enseignant de la classe : {head or 'aucun'}")
            total = sum(a.coefficient for a in rows)
            self.total.setText(f"{len(rows)} matière(s) — total des coefficients : {format_coefficient(total)}")

    def _context(self) -> tuple[int, int] | None:
        year_id, class_id = combo_value(self.year_combo), combo_value(self.class_combo)
        if not year_id or not class_id:
            info(self, "Attributions", "Choisissez une année et une classe.")
            return None
        return year_id, class_id

    def create(self) -> None:
        context = self._context()
        if context and AssignmentDialog(self._services, self._user, *context, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def add_all(self) -> None:
        context = self._context()
        if context is None:
            return
        with ui_guard(self, "l'ajout des matières") as guard:
            added = self._services.subjects.assign_all_subjects(self._user, *context)
        if guard.ok:
            self.refresh()
            info(self, "Matières", f"{added} matière(s) ajoutée(s) avec le coefficient 1." if added
                 else "Cette classe a déjà toutes les matières.")

    def edit(self) -> None:
        context = self._context()
        assignment_id = self.table.selected_id()
        if context and assignment_id is None:
            info(self, "Attributions", "Sélectionnez une matière dans la liste.")
            return
        if context and AssignmentDialog(self._services, self._user, *context, assignment_id,
                                        self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def remove(self) -> None:
        assignment_id = self.table.selected_id()
        if assignment_id is None:
            info(self, "Attributions", "Sélectionnez une matière dans la liste.")
            return
        if confirm(self, "Retirer", "Retirer cette matière de la classe pour cette année ?", danger=True):
            with ui_guard(self, "le retrait de l'attribution"):
                self._services.subjects.remove_assignment(self._user, assignment_id)
            self.refresh()

    def copy(self) -> None:
        years = self._services.school.list_years()
        target = combo_value(self.year_combo)
        ordered = sorted(years, key=lambda y: y.start_date)
        index = next((i for i, y in enumerate(ordered) if y.id == target), None)
        if not index:
            info(self, "Copie", "Aucune année précédente à recopier.")
            return
        source = ordered[index - 1]
        if not confirm(self, "Copier", f"Recopier les matières, coefficients et enseignants de {source.label} "
                       "vers l'année sélectionnée ?\n(Les attributions déjà présentes ne sont pas modifiées.)"):
            return
        with ui_guard(self, "la copie des attributions") as guard:
            created = self._services.subjects.copy_assignments(self._user, source.id, target)
        if guard.ok:
            info(self, "Copie terminée", f"{created} attribution(s) ajoutée(s).")
            self.refresh()

    def export(self, fmt: str):
        year_id = combo_value(self.year_combo)
        if not year_id:
            raise ValidationError("Choisissez une année scolaire.")
        rows = self._services.subjects.list_assignments(year_id)
        return self._services.exports.export_table(
            self._user, "attributions", f"Matières, coefficients et enseignants — {self.year_combo.currentText()}",
            (("Classe", "text"), ("Matière", "text"), ("Enseignant", "text"), ("Coefficient", "text"),
             ("Heures / semaine", "text")),
            [[a.class_name, a.subject_name, a.teacher_name or "", format_coefficient(a.coefficient),
              a.hours_per_week] for a in rows], fmt)


class SubjectsPage(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.subjects_tab = SubjectsTab(services, user)
        self.assignments_tab = AssignmentsTab(services, user)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.assignments_tab, "Attributions par classe")
        self.tabs.addTab(self.subjects_tab, "Matières")
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        layout = page_layout(self)
        layout.addLayout(page_header("Matières & coefficients",
                                     "Matières enseignées dans chaque classe, avec leur coefficient. L'enseignant est celui de la classe."))
        layout.addWidget(self.tabs, 1)

    def refresh(self) -> None:
        widget = self.tabs.currentWidget()
        if hasattr(widget, "refresh"):
            widget.refresh()

