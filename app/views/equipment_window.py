"""Matériel scolaire : inventaire, état, emplacement, entrées / sorties et historique des mouvements."""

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

from app.config.constants import EQUIPMENT_CONDITION_LABELS, EQUIPMENT_CONDITIONS, MOVEMENT_IN, MOVEMENT_TYPE_LABELS
from app.exceptions import ValidationError
from app.services.container import Services
from app.services.equipment_service import EquipmentData, EquipmentRow
from app.services.permissions import PERM_EQUIPMENT_MANAGE, PERM_EXPORT, CurrentUser
from app.views.categories_dialog import CategoriesDialog
from app.views.ui_helpers import (
    combo_value,
    confirm,
    date_edit,
    export_button,
    from_qdate,
    info,
    make_button,
    page_header,
    page_layout,
    select_combo_value,
    ui_guard,
)
from app.widgets.data_table import DATE, INT, STATUS, Col, DataTable
from app.widgets.search_bar import SearchBar
from app.widgets.stat_card import StatCard


def _buttons(dialog: QDialog, text: str = "Enregistrer") -> QDialogButtonBox:
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    box.button(QDialogButtonBox.StandardButton.Save).setText(text)
    box.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
    box.accepted.connect(dialog.save)
    box.rejected.connect(dialog.reject)
    return box


class EquipmentDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, item: EquipmentRow | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user, self._item = services, user, item
        self.setWindowTitle("Modifier le matériel" if item else "Nouveau matériel")
        self.setMinimumWidth(460)
        self.code = QLineEdit(item.code if item else services.equipment.suggest_code())
        self.name = QLineEdit(item.name if item else "")
        self.category = QComboBox()
        self.category.addItem("— Sans catégorie —", None)
        for category_id, name in services.equipment.list_categories():
            self.category.addItem(name, category_id)
        self.condition = QComboBox()
        for value in EQUIPMENT_CONDITIONS:
            self.condition.addItem(EQUIPMENT_CONDITION_LABELS[value], value)
        self.location = QLineEdit(item.location or "" if item else "")
        self.location.setPlaceholderText("ex. Magasin, Salle 4")
        self.responsible = QLineEdit(item.responsible or "" if item else "")
        self.notes = QLineEdit(item.notes or "" if item else "")
        self.quantity = QSpinBox()
        self.quantity.setRange(0, 1_000_000)
        form = QFormLayout()
        form.addRow("Code * :", self.code)
        form.addRow("Désignation * :", self.name)
        form.addRow("Catégorie :", self.category)
        form.addRow("État :", self.condition)
        form.addRow("Emplacement :", self.location)
        form.addRow("Responsable :", self.responsible)
        form.addRow("Remarques :", self.notes)
        if item:
            select_combo_value(self.category, item.category_id)
            select_combo_value(self.condition, item.condition)
            form.addRow("Quantité :", QLabel(f"{item.quantity} (modifiée par les entrées / sorties)"))
        else:
            select_combo_value(self.condition, "new")
            form.addRow("Quantité initiale :", self.quantity)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(_buttons(self))

    def save(self) -> None:
        data = EquipmentData(self.code.text(), self.name.text(), combo_value(self.category),
                             combo_value(self.condition), self.location.text(), self.responsible.text(),
                             self.notes.text())
        with ui_guard(self, "l'enregistrement du matériel") as guard:
            self._services.equipment.save_item(self._user, data, self._item.id if self._item else None,
                                               self.quantity.value())
        if guard.ok:
            self.accept()


class MovementDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, item: EquipmentRow, movement_type: str,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user, self._item, self._type = services, user, item, movement_type
        label = MOVEMENT_TYPE_LABELS[movement_type]
        self.setWindowTitle(f"{label} — {item.name}")
        self.setMinimumWidth(420)
        self.quantity = QSpinBox()
        self.quantity.setRange(1, 1_000_000)
        self.when = date_edit(max_today=True)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText("ex. Achat, don, prêt à la classe, réforme…")
        self.person = QLineEdit()
        self.person.setPlaceholderText("Fournisseur ou bénéficiaire")
        form = QFormLayout()
        form.addRow("Stock actuel :", QLabel(str(item.quantity)))
        form.addRow("Quantité * :", self.quantity)
        form.addRow("Date :", self.when)
        form.addRow("Motif :", self.reason)
        form.addRow("Personne :", self.person)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(_buttons(self, f"Enregistrer l'{label.lower()}"))

    def save(self) -> None:
        with ui_guard(self, "l'enregistrement du mouvement") as guard:
            self._services.equipment.record_movement(self._user, self._item.id, self._type, self.quantity.value(),
                                                     from_qdate(self.when.date()), self.reason.text(),
                                                     self.person.text())
        if guard.ok:
            self.accept()


class InventoryTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, on_change, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user, self._on_change = services, user, on_change
        self._rows: dict[int, EquipmentRow] = {}
        self.search = SearchBar("Désignation, code, emplacement ou responsable…")
        self.search.search_changed.connect(lambda _q: self.refresh())
        self.category = QComboBox()
        self.condition = QComboBox()
        self.condition.addItem("Tous les états", None)
        for value in EQUIPMENT_CONDITIONS:
            self.condition.addItem(EQUIPMENT_CONDITION_LABELS[value], value)
        self.show_inactive = QCheckBox("Matériel archivé")
        for combo in (self.category, self.condition):
            combo.currentIndexChanged.connect(lambda _i: self.refresh())
        self.show_inactive.toggled.connect(lambda _c: self.refresh())
        self.table = DataTable((Col("Code"), Col("Désignation", stretch=True), Col("Catégorie"), Col("Quantité", INT),
                                Col("État", STATUS), Col("Emplacement"), Col("Responsable")))
        self.table.row_activated.connect(lambda _id: self.edit())
        filters = QHBoxLayout()
        for widget in (self.search, self.category, self.condition, self.show_inactive):
            filters.addWidget(widget, 1 if widget is self.search else 0)
        actions = QHBoxLayout()
        if user.can(PERM_EQUIPMENT_MANAGE):
            for button in (make_button("Nouveau matériel", "primary", "plus", self.create),
                           make_button("Modifier", icon_name="edit", slot=self.edit),
                           make_button("Entrée", "success", "plus", lambda: self.move(MOVEMENT_IN)),
                           make_button("Sortie", icon_name="upload", slot=lambda: self.move("out")),
                           make_button("Archiver / Réactiver", icon_name="cancel", slot=self.toggle),
                           make_button("Supprimer", "danger", "trash", self.delete),
                           make_button("Catégories…", icon_name="list", slot=self.categories)):
                actions.addWidget(button)
        actions.addStretch(1)
        if user.can(PERM_EXPORT):
            actions.addWidget(export_button(self, self.export, context="l'export de l'inventaire"))
        layout = QVBoxLayout(self)
        layout.addLayout(filters)
        layout.addLayout(actions)
        layout.addWidget(self.table, 1)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement de l'inventaire"):
            current = combo_value(self.category)
            self.category.blockSignals(True)
            self.category.clear()
            self.category.addItem("Toutes les catégories", None)
            for category_id, name in self._services.equipment.list_categories():
                self.category.addItem(name, category_id)
            select_combo_value(self.category, current)
            self.category.blockSignals(False)
            rows = self._services.equipment.list_items(self.search.query(), combo_value(self.category),
                                                       combo_value(self.condition), self.show_inactive.isChecked())
            self._rows = {r.id: r for r in rows}
            self.table.set_rows([[r.code, r.name, r.category, r.quantity, r.condition_label, r.location,
                                  r.responsible] for r in rows], [r.id for r in rows])

    def _selected(self) -> EquipmentRow | None:
        row = self._rows.get(self.table.selected_id())
        if row is None:
            info(self, "Matériel", "Sélectionnez un article dans la liste.")
        return row

    def _changed(self) -> None:
        self.refresh()
        self._on_change()

    def create(self) -> None:
        if EquipmentDialog(self._services, self._user, parent=self).exec() == QDialog.DialogCode.Accepted:
            self._changed()

    def edit(self) -> None:
        item = self._selected()
        if item and self._user.can(PERM_EQUIPMENT_MANAGE) and EquipmentDialog(
                self._services, self._user, item, self).exec() == QDialog.DialogCode.Accepted:
            self._changed()

    def move(self, movement_type: str) -> None:
        item = self._selected()
        if item and MovementDialog(self._services, self._user, item, movement_type,
                                   self).exec() == QDialog.DialogCode.Accepted:
            self._changed()

    def toggle(self) -> None:
        item = self._selected()
        if item is None:
            return
        if item.is_active:
            question = (f"Archiver « {item.name} » ?\n\nIl n'apparaîtra plus dans l'inventaire (cochez « Matériel "
                        "archivé » pour le revoir). Son historique est conservé.")
        else:
            question = f"Remettre « {item.name} » dans l'inventaire ?"
        if not confirm(self, "Inventaire", question, danger=item.is_active):
            return
        with ui_guard(self, "la modification"):
            self._services.equipment.set_item_active(self._user, item.id, not item.is_active)
        self._changed()

    def delete(self) -> None:
        item = self._selected()
        if item and confirm(self, "Supprimer", f"Supprimer « {item.name} » ?", danger=True):
            with ui_guard(self, "la suppression"):
                self._services.equipment.delete_item(self._user, item.id)
            self._changed()

    def categories(self) -> None:
        eq = self._services.equipment
        CategoriesDialog("Catégories de matériel", eq.list_categories,
                         lambda name, cid: eq.save_category(self._user, name, cid),
                         lambda cid: eq.delete_category(self._user, cid), self).exec()
        self._changed()

    def export(self, fmt: str):
        rows = [self._rows[i] for i in self.table.row_ids()]
        return self._services.exports.export_table(
            self._user, "materiel", "Inventaire du matériel scolaire",
            (("Code", "text"), ("Désignation", "text"), ("Catégorie", "text"), ("Quantité", "text"),
             ("État", "text"), ("Emplacement", "text"), ("Responsable", "text"), ("Remarques", "text")),
            [[r.code, r.name, r.category, r.quantity, r.condition_label, r.location, r.responsible, r.notes]
             for r in rows], fmt, landscape=True)


class MovementsTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self.kind = QComboBox()
        self.kind.addItem("Entrées et sorties", None)
        for value, label in MOVEMENT_TYPE_LABELS.items():
            self.kind.addItem(label + "s", value)
        self.kind.currentIndexChanged.connect(lambda _i: self.refresh())
        self.table = DataTable((Col("Date", DATE), Col("Type", STATUS), Col("Matériel", stretch=True),
                                Col("Quantité", INT), Col("Motif"), Col("Personne"), Col("Enregistré par")))
        top = QHBoxLayout()
        top.addWidget(self.kind)
        top.addStretch(1)
        if user.can(PERM_EXPORT):
            top.addWidget(export_button(self, self.export, context="l'export des mouvements"))
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.table, 1)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des mouvements"):
            self._rows = self._services.equipment.list_movements(self._user, movement_type=combo_value(self.kind))
            self.table.set_rows([[m.movement_date, m.type_label, f"{m.equipment_name} ({m.equipment_code})",
                                  m.quantity, m.reason, m.person, m.recorded_by] for m in self._rows],
                                [m.id for m in self._rows])

    def export(self, fmt: str):
        if not self._rows:
            raise ValidationError("Aucun mouvement à exporter.")
        return self._services.exports.export_table(
            self._user, "mouvements_materiel", "Mouvements de matériel",
            (("Date", "date"), ("Type", "text"), ("Code", "text"), ("Matériel", "text"), ("Quantité", "text"),
             ("Motif", "text"), ("Personne", "text"), ("Enregistré par", "text")),
            [[m.movement_date, m.type_label, m.equipment_code, m.equipment_name, m.quantity, m.reason, m.person,
              m.recorded_by] for m in self._rows], fmt)


class EquipmentPage(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self.cards = {key: StatCard(title) for key, title in (
            ("items", "Articles"), ("quantity", "Quantité totale"), ("damaged", "Endommagés"),
            ("out_of_service", "Hors service"))}
        cards = QHBoxLayout()
        for card in self.cards.values():
            cards.addWidget(card)
        self.inventory = InventoryTab(services, user, self.update_stats)
        self.movements = MovementsTab(services, user)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.inventory, "Inventaire")
        self.tabs.addTab(self.movements, "Historique des mouvements")
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        layout = page_layout(self)
        layout.addLayout(page_header("Matériel scolaire", "Quantités, état, emplacement, entrées et sorties."))
        layout.addLayout(cards)
        layout.addWidget(self.tabs, 1)

    def update_stats(self) -> None:
        stats = self._services.equipment.stats()
        for key, card in self.cards.items():
            card.set_value(str(stats[key]))

    def refresh(self) -> None:
        self.update_stats()
        self.tabs.currentWidget().refresh()
