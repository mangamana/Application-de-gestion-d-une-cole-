"""Enseignants : liste, recherche, fiche (matières, classes, historique), ajout, modification, suppression."""

from __future__ import annotations

from PySide6.QtCore import Qt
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
    QListWidget,
    QListWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.services.container import Services
from app.services.permissions import PERM_AUDIT_VIEW, PERM_EXPORT, PERM_TEACHERS_MANAGE, CurrentUser
from app.services.subject_service import format_coefficient
from app.services.teacher_service import TeacherData
from app.views.ui_helpers import (
    combo_value,
    confirm,
    export_button,
    info,
    make_button,
    muted,
    page_header,
    page_layout,
    select_combo_value,
    ui_guard,
)
from app.widgets.data_table import BOOL, DATE, Col, DataTable
from app.widgets.search_bar import SearchBar

TEACHER_COLUMNS = (
    ("Matricule", "text"), ("Nom", "text"), ("Prénom", "text"), ("Sexe", "text"), ("Téléphone", "text"),
    ("E-mail", "text"), ("Adresse", "text"), ("Matières", "text"), ("Classes (année active)", "text"),
    ("Statut", "text"),
)


class TeacherDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, teacher_id: int | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._teacher_id = teacher_id
        self.saved_id: int | None = None
        self.setWindowTitle("Modifier l'enseignant" if teacher_id else "Nouvel enseignant")
        self.setMinimumWidth(620)

        self.matricule = QLineEdit()
        self.last_name = QLineEdit()
        self.first_name = QLineEdit()
        self.gender = QComboBox()
        for label, value in (("— Non renseigné —", None), ("Masculin", "M"), ("Féminin", "F")):
            self.gender.addItem(label, value)
        self.phone = QLineEdit()
        self.email = QLineEdit()
        self.address = QLineEdit()
        self.subjects = QListWidget()
        self.subjects.setMinimumHeight(180)
        for subject in services.subjects.list_subjects(include_inactive=False):
            item = QListWidgetItem(subject.name)
            item.setData(Qt.ItemDataRole.UserRole, subject.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.subjects.addItem(item)

        identity = QGroupBox("Identité et coordonnées")
        form = QFormLayout(identity)
        form.addRow("Matricule * :", self.matricule)
        form.addRow("Nom * :", self.last_name)
        form.addRow("Prénom(s) * :", self.first_name)
        form.addRow("Sexe :", self.gender)
        form.addRow("Téléphone :", self.phone)
        form.addRow("E-mail :", self.email)
        form.addRow("Adresse :", self.address)
        subjects_box = QGroupBox("Matières enseignées")
        sl = QVBoxLayout(subjects_box)
        sl.addWidget(self.subjects)
        sl.addWidget(muted("Les classes se définissent dans « Matières & coefficients »."))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(identity, 3)
        row.addWidget(subjects_box, 2)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(muted("* champs obligatoires"))
        layout.addWidget(buttons)

        if teacher_id:
            t = services.teachers.get(teacher_id)
            self.matricule.setText(t.matricule)
            self.last_name.setText(t.last_name)
            self.first_name.setText(t.first_name)
            select_combo_value(self.gender, t.gender)
            self.phone.setText(t.phone or "")
            self.email.setText(t.email or "")
            self.address.setText(t.address or "")
            for i in range(self.subjects.count()):
                item = self.subjects.item(i)
                if item.data(Qt.ItemDataRole.UserRole) in t.subject_ids:
                    item.setCheckState(Qt.CheckState.Checked)
        else:
            self.matricule.setText(services.teachers.suggest_matricule())

    def checked_subjects(self) -> tuple[int, ...]:
        return tuple(self.subjects.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.subjects.count())
                     if self.subjects.item(i).checkState() == Qt.CheckState.Checked)

    def data(self) -> TeacherData:
        return TeacherData(
            matricule=self.matricule.text(), last_name=self.last_name.text(), first_name=self.first_name.text(),
            gender=combo_value(self.gender), phone=self.phone.text(), email=self.email.text(),
            address=self.address.text(), subject_ids=self.checked_subjects(),
        )

    def save(self) -> None:
        with ui_guard(self, "l'enregistrement de l'enseignant") as guard:
            if self._teacher_id:
                row = self._services.teachers.update(self._user, self._teacher_id, self.data())
            else:
                row = self._services.teachers.create(self._user, self.data())
            self.saved_id = row.id
        if guard.ok:
            self.accept()


class TeacherDetailsDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, teacher_id: int,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._teacher_id = teacher_id
        self.setWindowTitle("Fiche enseignant")
        self.resize(980, 680)
        self.title = QLabel()
        self.title.setObjectName("PageTitle")
        self.subtitle = muted()
        self.fields: dict[str, QLabel] = {}
        box = QGroupBox("Informations")
        grid = QGridLayout(box)
        for i, (key, label) in enumerate((("phone", "Téléphone"), ("email", "E-mail"), ("address", "Adresse"),
                                          ("gender", "Sexe"), ("subjects", "Matières"), ("classes", "Classes"))):
            self.fields[key] = QLabel("—")
            self.fields[key].setWordWrap(True)
            grid.addWidget(muted(label), i // 2, (i % 2) * 2)
            grid.addWidget(self.fields[key], i // 2, (i % 2) * 2 + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        self.assignments = DataTable((Col("Année"), Col("Classe"), Col("Matière", stretch=True),
                                      Col("Coefficient"), Col("Heures / semaine")))
        self.tabs = QTabWidget()
        self.tabs.addTab(self.assignments, "Classes et matières (historique)")
        self.audit: DataTable | None = None
        if user.can(PERM_AUDIT_VIEW):
            self.audit = DataTable((Col("Date", DATE, width=150), Col("Utilisateur"), Col("Action"),
                                    Col("Détail", stretch=True)))
            self.tabs.addTab(self.audit, "Historique des modifications")
        self.extra_tabs()

        close = QHBoxLayout()
        close.addStretch(1)
        close.addWidget(make_button("Fermer", slot=self.accept))
        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addWidget(self.subtitle)
        layout.addWidget(box)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(close)
        self.reload()

    def extra_tabs(self) -> None:
        """Emploi du temps de l'enseignant (ajouté si le module est disponible)."""
        from app.services.permissions import PERM_TIMETABLE_VIEW

        if not self._user.can(PERM_TIMETABLE_VIEW) or not hasattr(self._services, "timetable"):
            return
        from app.views.timetable_window import TimetableGrid

        self.timetable = TimetableGrid()
        self.tabs.addTab(self.timetable, "Emploi du temps (année active)")

    def reload(self) -> None:
        with ui_guard(self, "le chargement de la fiche enseignant"):
            t = self._services.teachers.get(self._teacher_id)
            self.title.setText(t.full_name)
            self.subtitle.setText(f"Matricule {t.matricule}" + ("" if t.is_active else "  ·  DÉSACTIVÉ"))
            for key, value in (("phone", t.phone), ("email", t.email), ("address", t.address),
                               ("gender", t.gender_label), ("subjects", t.subjects), ("classes", t.classes)):
                self.fields[key].setText(value or "—")
            rows = self._services.teachers.assignments(self._teacher_id)
            self.assignments.set_rows([[a.year_label, a.class_name, a.subject_name,
                                        format_coefficient(a.coefficient), a.hours_per_week] for a in rows],
                                      [a.id for a in rows])
            if self.audit is not None:
                logs = self._services.audit.list_for_entity(self._user, "teacher", self._teacher_id)
                self.audit.set_rows([[g.created_at, g.username, g.action_label, g.description] for g in logs])
            if hasattr(self, "timetable"):
                year = self._services.school.get_active_year()
                slots = self._services.timetable.list_slots(year.id, teacher_id=self._teacher_id) if year else []
                self.timetable.show_slots(slots, show="class")


class TeachersPage(QWidget):
    COLUMNS = (Col("Matricule"), Col("Nom"), Col("Prénom"), Col("Téléphone"), Col("E-mail"),
               Col("Matières", stretch=True), Col("Classes (année active)"), Col("Actif", BOOL))

    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._rows = {}
        self.search = SearchBar("Rechercher par nom, matricule, téléphone, e-mail ou matière…")
        self.search.search_changed.connect(lambda _q: self.refresh())
        self.show_inactive = QCheckBox("Afficher les enseignants désactivés")
        self.show_inactive.toggled.connect(lambda _c: self.refresh())
        self.table = DataTable(self.COLUMNS)
        self.table.row_activated.connect(lambda _id: self.open_details())
        self.count = muted()

        buttons = []
        if user.can(PERM_TEACHERS_MANAGE):
            buttons += [make_button("Nouvel enseignant", "primary", "plus", self.create),
                        make_button("Modifier", icon_name="edit", slot=self.edit)]
        buttons.append(make_button("Fiche", icon_name="eye", slot=self.open_details))
        if user.can(PERM_TEACHERS_MANAGE):
            buttons += [make_button("Désactiver / Réactiver", icon_name="cancel", slot=self.toggle_active),
                        make_button("Supprimer", "danger", "trash", self.delete)]
        if user.can(PERM_EXPORT):
            buttons.append(export_button(self, self.export, context="l'export des enseignants"))

        filters = QHBoxLayout()
        filters.addWidget(self.search, 1)
        filters.addWidget(self.show_inactive)
        layout = page_layout(self)
        layout.addLayout(page_header("Enseignants", "Double-cliquez sur un enseignant pour ouvrir sa fiche.", buttons))
        layout.addLayout(filters)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.count)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des enseignants"):
            rows = self._services.teachers.list_teachers(self.search.query(), self.show_inactive.isChecked())
            self._rows = {r.id: r for r in rows}
            self.table.set_rows([[r.matricule, r.last_name.upper(), r.first_name, r.phone, r.email, r.subjects,
                                  r.classes, r.is_active] for r in rows], [r.id for r in rows])
            self.count.setText(f"{len(rows)} enseignant(s)")

    def _selected(self) -> int | None:
        teacher_id = self.table.selected_id()
        if teacher_id is None:
            info(self, "Enseignants", "Sélectionnez d'abord un enseignant dans la liste.")
        return teacher_id

    def create(self) -> None:
        dialog = TeacherDialog(self._services, self._user, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.table.select_id(dialog.saved_id)

    def edit(self) -> None:
        teacher_id = self._selected()
        if teacher_id and TeacherDialog(self._services, self._user, teacher_id, self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def open_details(self) -> None:
        teacher_id = self._selected()
        if teacher_id:
            TeacherDetailsDialog(self._services, self._user, teacher_id, self).exec()

    def toggle_active(self) -> None:
        teacher_id = self._selected()
        if teacher_id is None:
            return
        row = self._rows[teacher_id]
        action = "désactiver" if row.is_active else "réactiver"
        if confirm(self, "Confirmation", f"Voulez-vous {action} {row.full_name} ?", danger=row.is_active):
            with ui_guard(self, f"l'action « {action} »"):
                self._services.teachers.set_active(self._user, teacher_id, not row.is_active)
            self.refresh()

    def delete(self) -> None:
        teacher_id = self._selected()
        if teacher_id is None:
            return
        row = self._rows[teacher_id]
        with ui_guard(self, "la vérification") as guard:
            reasons = self._services.teachers.deletion_blockers(teacher_id)
        if not guard.ok:
            return
        if reasons:
            info(self, "Suppression impossible", f"{row.full_name} : " + " ; ".join(reasons)
                 + ".\n\nUtilisez « Désactiver / Réactiver » pour conserver son historique.")
            return
        if confirm(self, "Supprimer définitivement", f"Supprimer définitivement {row.full_name} ?\n\n"
                   "Cette action est irréversible.", danger=True):
            with ui_guard(self, "la suppression"):
                self._services.teachers.delete(self._user, teacher_id)
            self.refresh()

    def export(self, fmt: str):
        rows = [self._rows[i] for i in self.table.row_ids()]
        data = [[r.matricule, r.last_name.upper(), r.first_name, r.gender_label, r.phone, r.email, r.address,
                 r.subjects, r.classes, "Actif" if r.is_active else "Désactivé"] for r in rows]
        return self._services.exports.export_table(self._user, "enseignants", "Liste des enseignants",
                                                   TEACHER_COLUMNS, data, fmt, landscape=True)
