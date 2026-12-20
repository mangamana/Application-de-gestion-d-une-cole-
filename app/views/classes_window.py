"""Classes, et page « Classes & années » regroupant classes et années scolaires."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.config.constants import CLASS_SECTIONS
from app.models import SchoolClass
from app.services.container import Services
from app.services.permissions import PERM_EXPORT, CurrentUser
from app.views.school_years_window import YearsTab
from app.views.ui_helpers import (
    combo_value,
    confirm,
    export_button,
    fill_year_combo,
    info,
    make_button,
    muted,
    page_header,
    page_layout,
    select_combo_value,
    show_refreshed,
    ui_guard,
)
from app.widgets.data_table import BOOL, DATE, INT, Col, DataTable


class ClassDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, klass: SchoolClass | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._class = klass
        self.setWindowTitle("Modifier la classe" if klass else "Nouvelle classe")
        self.level = QComboBox()
        self.level.setEditable(True)  # toute autre classe de l'école peut être ajoutée
        self.level.addItems(services.school.list_levels())
        self.series = QComboBox()
        self.series.setEditable(True)
        self.series.addItems(("",) + CLASS_SECTIONS)
        self.name = QLineEdit()
        self.name.setPlaceholderText("ex. CP1, CE2 A, Grande section")
        if klass:
            self.level.setCurrentText(klass.level)
            self.series.setCurrentText(klass.series or "")
            self.name.setText(klass.name)
        else:
            # Nom proposé automatiquement : « Niveau Section » (modifiable).
            self._auto_name = ""
            self._suggest_name()
            self.level.currentTextChanged.connect(lambda _t: self._suggest_name())
            self.series.currentTextChanged.connect(lambda _t: self._suggest_name())
        self.capacity = QSpinBox()
        self.capacity.setRange(0, 500)
        self.capacity.setSpecialValueText("Illimitée")
        self.capacity.setValue(klass.capacity or 0 if klass else 0)
        self.active = QCheckBox("Classe active")
        self.active.setChecked(klass.is_active if klass else True)
        self.head_teacher = QComboBox()
        self.head_teacher.addItem("— Aucun —", None)
        for teacher in services.teachers.list_teachers():
            self.head_teacher.addItem(teacher.full_name, teacher.id)
        if klass:
            if klass.head_teacher_id and self.head_teacher.findData(klass.head_teacher_id) < 0:
                current = services.teachers.get(klass.head_teacher_id)  # désactivé : ne pas le perdre
                self.head_teacher.addItem(f"{current.full_name} (désactivé)", current.id)
            select_combo_value(self.head_teacher, klass.head_teacher_id)
        form = QFormLayout()
        form.addRow("Niveau * :", self.level)
        form.addRow("", muted("Choisissez un niveau ou tapez-en un autre (ex. Grande section, 6ème)."))
        form.addRow("Section :", self.series)
        form.addRow("", muted("Facultatif : A, B… si le niveau a plusieurs classes."))
        form.addRow("Nom * :", self.name)
        form.addRow("Capacité :", self.capacity)
        form.addRow("Enseignant :", self.head_teacher)
        form.addRow("", muted("Un seul par classe : il a toutes les matières."))
        if klass:
            form.addRow("", self.active)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _suggest_name(self) -> None:
        suggestion = f"{self.level.currentText().strip()} {self.series.currentText().strip()}".strip()
        if not self.name.text().strip() or self.name.text() == self._auto_name:
            self.name.setText(suggestion)
        self._auto_name = suggestion

    def save(self) -> None:
        capacity = self.capacity.value() or None
        series = self.series.currentText()
        with ui_guard(self, "l'enregistrement de la classe") as guard:
            if self._class:
                self._services.school.update_class(self._user, self._class.id, self.name.text(),
                                                   self.level.currentText(), series, capacity,
                                                   self.active.isChecked(), combo_value(self.head_teacher))
            else:
                self._services.school.create_class(self._user, self.name.text(), self.level.currentText(),
                                                   series, capacity, combo_value(self.head_teacher))
        if guard.ok:
            self.accept()


class ClassStudentsDialog(QDialog):
    """Élèves inscrits dans une classe pour une année, avec export de la liste."""

    def __init__(self, services: Services, user: CurrentUser, klass: SchoolClass,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user, self._class = services, user, klass
        self.setWindowTitle(f"Élèves de la classe {klass.name}")
        self.resize(900, 620)
        self.year_combo = QComboBox()
        self.year_combo.currentIndexChanged.connect(lambda _i: self.reload())
        self.table = DataTable((Col("Matricule"), Col("Nom"), Col("Prénom"), Col("Sexe"),
                                Col("Date de naissance", DATE), Col("Parent / Tuteur", stretch=True),
                                Col("Tél. parent")))
        self.count = muted()
        head = services.school.head_teachers().get(klass.id)
        top = QHBoxLayout()
        top.addWidget(QLabel("Année :"))
        top.addWidget(self.year_combo)
        top.addWidget(muted(f"Enseignant : {head or '—'}"), 1)
        if user.can(PERM_EXPORT):
            top.addWidget(export_button(self, self.export, "Exporter la liste", "l'export de la classe"))
        top.addWidget(make_button("Fermer", slot=self.accept))
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.count)
        fill_year_combo(self.year_combo, services.school.list_years())
        self.reload()

    def reload(self) -> None:
        with ui_guard(self, "le chargement des élèves"):
            year_id = combo_value(self.year_combo)
            rows = self._services.students.search(year_id=year_id, class_id=self._class.id,
                                                  enrolled_only=True) if year_id else []
            self._ids = [r.id for r in rows]
            self.table.set_rows([[r.matricule, r.last_name.upper(), r.first_name, r.gender_label, r.birth_date,
                                  r.guardian_name, r.guardian_phone] for r in rows], self._ids)
            self.count.setText(f"{len(rows)} élève(s)")

    def export(self, fmt: str):
        title = f"Élèves de la classe {self._class.name} — {self.year_combo.currentText()}"
        return self._services.exports.export_student_list(self._user, self.table.row_ids(), fmt, title)


class ClassesTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._classes: dict[int, SchoolClass] = {}
        self.table = DataTable((Col("Classe"), Col("Niveau"), Col("Section"), Col("Capacité", INT),
                                Col("Enseignant"), Col("Active", BOOL, stretch=True)))
        self.table.row_activated.connect(lambda _id: self.edit())
        buttons = QHBoxLayout()
        buttons.addWidget(make_button("Nouvelle classe", "primary", "plus", self.create))
        buttons.addWidget(make_button("Modifier", icon_name="edit", slot=self.edit))
        buttons.addWidget(make_button("Élèves de la classe", icon_name="students", slot=self.show_students))
        buttons.addWidget(make_button("Supprimer", "danger", "trash", self.delete))
        buttons.addStretch(1)
        self.primary_button = make_button("Passer au primaire", icon_name="school", slot=self.switch_to_primary,
                                          tooltip="Crée les classes CP1 à CM2 manquantes et retire des listes "
                                                  "les anciennes classes de lycée.")
        buttons.addWidget(self.primary_button)
        layout = QVBoxLayout(self)
        layout.addLayout(buttons)
        layout.addWidget(self.table, 1)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des classes"):
            classes = self._services.school.list_classes()
            heads = self._services.school.head_teachers()
            self._classes = {c.id: c for c in classes}
            self.primary_button.setVisible(self._services.school.primary_plan().needed)
            self.table.set_rows([[c.name, c.level, c.series, c.capacity, heads.get(c.id, ""), c.is_active]
                                 for c in classes], [c.id for c in classes])

    def create(self) -> None:
        if ClassDialog(self._services, self._user, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def switch_to_primary(self) -> None:
        with ui_guard(self, "la vérification des classes") as guard:
            plan = self._services.school.primary_plan()
        if not guard.ok:
            return
        kept = ("\n\nGardées pour l'instant, car des élèves y sont inscrits cette année :\n"
                + ", ".join(plan.occupied)
                + "\nChangez ces élèves de classe dans « Inscriptions », puis cliquez à nouveau sur ce bouton."
                ) if plan.occupied else ""
        if not (plan.create or plan.retire):
            info(self, "Passer au primaire", "Les classes du primaire sont déjà en place." + kept)
            return
        lines = []
        if plan.create:
            lines.append("Classes à créer : " + ", ".join(plan.create))
        if plan.retire:
            lines.append("Anciennes classes à retirer des listes : " + ", ".join(plan.retire))
        if not confirm(self, "Passer au primaire",
                       "\n\n".join(lines) + kept + "\n\nLes matières du primaire seront aussi ajoutées. "
                       "Rien n'est supprimé : l'historique est conservé et une classe retirée peut être réactivée."):
            return
        with ui_guard(self, "le passage au primaire") as guard:
            self._services.school.apply_primary(self._user)
        if guard.ok:
            self.refresh()
            show_refreshed(self, "Classes du primaire en place")

    def _selected(self) -> SchoolClass | None:
        klass = self._classes.get(self.table.selected_id())
        if klass is None:
            info(self, "Classes", "Sélectionnez une classe dans la liste.")
        return klass

    def edit(self) -> None:
        klass = self._selected()
        if klass and ClassDialog(self._services, self._user, klass, self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def show_students(self) -> None:
        klass = self._selected()
        if klass:
            ClassStudentsDialog(self._services, self._user, klass, self).exec()

    def delete(self) -> None:
        klass = self._selected()
        if klass is None:
            return
        with ui_guard(self, "la vérification de la classe") as guard:
            reasons = self._services.school.class_deletion_blockers(klass.id)
        if not guard.ok:
            return
        if reasons:
            info(self, "Suppression impossible", f"La classe {klass.name} a " + ", ".join(reasons)
                 + ".\n\nDécochez « Classe active » (bouton Modifier) pour la retirer des listes.")
            return
        if confirm(self, "Supprimer", f"Supprimer définitivement la classe {klass.name} ?", danger=True):
            with ui_guard(self, "la suppression de la classe"):
                self._services.school.delete_class(self._user, klass.id)
            self.refresh()


class SchoolSetupPage(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.classes_tab = ClassesTab(services, user)
        self.years_tab = YearsTab(services, user)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.years_tab, "Années scolaires")
        self.tabs.addTab(self.classes_tab, "Classes")
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        layout = page_layout(self)
        layout.addLayout(page_header(
            "Classes & années", "Années scolaires et classes. Les prix se fixent dans « Frais de scolarité ».",
            [make_button("Actualiser", icon_name="refresh", slot=self.refresh_page,
                         tooltip="Recharge les années et les classes (F5).")]))
        layout.addWidget(self.tabs, 1)

    def refresh(self) -> None:
        widget = self.tabs.currentWidget()
        if hasattr(widget, "refresh"):
            widget.refresh()

    def refresh_page(self) -> None:
        self.refresh()
        show_refreshed(self, "Années et classes actualisées")
