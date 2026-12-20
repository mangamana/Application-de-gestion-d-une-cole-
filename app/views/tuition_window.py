"""Rubrique « Frais de scolarité » : prix de la scolarité par classe et par année (administrateur)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.config import theme
from app.exceptions import ValidationError
from app.services.container import Services
from app.services.permissions import CurrentUser
from app.services.tuition_service import FeeRow
from app.utils.formatters import format_money
from app.utils.validators import parse_amount
from app.views.ui_helpers import (
    banner,
    combo_value,
    confirm,
    fill_year_combo,
    info,
    make_button,
    muted,
    page_header,
    page_layout,
    ui_guard,
)

INACTIVE_TITLE = "Classes désactivées"


def group_fees(rows: list[FeeRow]) -> list[tuple[str, list[FeeRow]]]:
    """Cadres de la page : un par niveau de plusieurs classes ; les niveaux d'une seule classe qui se
    suivent partagent un cadre (« CP1 à CM2 ») ; les classes désactivées viennent en dernier."""
    levels: dict[str, list[FeeRow]] = {}
    for row in rows:
        if row.is_active:
            levels.setdefault(row.level, []).append(row)
    groups: list[tuple[str, list[FeeRow]]] = []
    singles: list[FeeRow] = []

    def flush() -> None:
        if singles:
            first, last = singles[0].level, singles[-1].level
            groups.append((first if len(singles) == 1 else f"{first} à {last}", list(singles)))
            singles.clear()

    for level, level_rows in levels.items():
        if len(level_rows) == 1:
            singles.append(level_rows[0])
        else:
            flush()
            groups.append((level, level_rows))
    flush()
    inactive = [row for row in rows if not row.is_active]
    if inactive:
        groups.append((INACTIVE_TITLE, inactive))
    return groups


class FeeField(QWidget):
    """Champ de montant d'une classe, avec aperçu formaté et contrôle en direct."""

    def __init__(self, fee: FeeRow, on_change, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.fee = fee
        self.saved_amount = fee.amount
        self.edit = QLineEdit(str(fee.amount) if fee.amount else "")
        self.edit.setPlaceholderText("Montant en FCFA")
        self.edit.setMinimumWidth(150)
        self.edit.setMinimumHeight(34)
        self.preview = muted()
        self.preview.setMinimumWidth(150)
        self.edit.textChanged.connect(lambda _t: (self._update(), on_change()))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.edit)
        layout.addWidget(self.preview)
        self.setMinimumHeight(36)
        self._update()

    def value(self) -> int | None:
        text = self.edit.text().strip()
        return parse_amount(text) if text else None

    def is_valid(self) -> bool:
        try:
            self.value()
            return True
        except ValidationError:
            return False

    def is_modified(self) -> bool:
        try:
            value = self.value()
        except ValidationError:
            return True
        return value is not None and value != self.saved_amount

    def _update(self) -> None:
        text = self.edit.text().strip()
        invalid = False
        if not text:
            self.preview.setText("⚠ Non défini" if self.saved_amount is None else "")
            self.preview.setStyleSheet(f"color: {theme.WARNING};")
        else:
            try:
                self.preview.setText(format_money(parse_amount(text)))
                self.preview.setStyleSheet(f"color: {theme.SUCCESS}; font-weight: 600;")
            except ValidationError:
                invalid = True
                self.preview.setText("⚠ Montant invalide")
                self.preview.setStyleSheet(f"color: {theme.DANGER}; font-weight: 600;")
        self.edit.setProperty("invalid", invalid)
        self.edit.style().unpolish(self.edit)
        self.edit.style().polish(self.edit)


class TuitionPage(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self.fields: dict[int, FeeField] = {}
        self.level_inputs: dict[str, QLineEdit] = {}
        self._loaded_year: int | None = None

        self.year_combo = QComboBox()
        self.year_combo.setMinimumWidth(190)
        self.year_combo.currentIndexChanged.connect(lambda _i: self._year_changed())
        copy_button = make_button("Copier depuis une autre année", icon_name="download", slot=self.copy_from_year)
        self.save_button = make_button("ENREGISTRER LES FRAIS", "success", "check", self.save)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._new_content()

        self.summary = QLabel()
        self.summary.setObjectName("SectionTitle")
        footer = QHBoxLayout()
        footer.addWidget(self.summary, 1)
        footer.addWidget(self.save_button)

        layout = page_layout(self)
        layout.addLayout(page_header(
            "Frais de scolarité",
            "Fixez le prix annuel de la scolarité de chaque classe. Un paiement n'est possible que si le prix est défini.",
            [QLabel("Année scolaire :"), self.year_combo, copy_button],
        ))
        layout.addWidget(banner("Astuce : si le prix est le même partout, saisissez-le dans « Même prix pour "
                                "toutes » puis cliquez sur le bouton à côté : les prix déjà enregistrés ne changent pas. "
                                "Corrigez ensuite les classes dont le prix diffère et enregistrez en bas."))
        self.all_input = self._amount_input()
        all_row = QHBoxLayout()
        all_row.addWidget(QLabel("Même prix pour toutes :"))
        all_row.addWidget(self.all_input)
        all_row.addWidget(make_button("Appliquer aux classes sans prix", icon_name="check", slot=self.apply_to_unpriced))
        all_row.addStretch(1)
        layout.addLayout(all_row)
        layout.addWidget(self.scroll, 1)
        layout.addLayout(footer)

    # ------------------------------------------------------------ chargement
    def refresh(self) -> None:
        with ui_guard(self, "le chargement des frais"):
            fill_year_combo(self.year_combo, self._services.school.list_years())
            if combo_value(self.year_combo) != self._loaded_year or not self.fields:
                self._load()

    def _year_changed(self) -> None:
        if self._loaded_year is not None and self._has_changes() and not confirm(
            self, "Modifications non enregistrées",
            "Des montants ont été modifiés sans être enregistrés.\nChanger d'année et abandonner ces modifications ?",
        ):
            self.year_combo.blockSignals(True)
            self.year_combo.setCurrentIndex(max(self.year_combo.findData(self._loaded_year), 0))
            self.year_combo.blockSignals(False)
            return
        with ui_guard(self, "le chargement des frais"):
            self._load()

    def _new_content(self) -> QWidget:
        content = QWidget()
        content.setObjectName("ContentArea")
        self.groups_layout = QVBoxLayout(content)
        self.groups_layout.setContentsMargins(0, 0, 8, 0)
        self.groups_layout.setSpacing(16)
        return content

    def _load(self) -> None:
        # Le contenu est entièrement construit AVANT d'être placé dans la zone défilante :
        # elle connaît ainsi sa vraie hauteur et fait défiler au lieu d'écraser les champs.
        content = self._new_content()
        self.fields.clear()
        self.level_inputs.clear()
        year_id = combo_value(self.year_combo)
        self._loaded_year = year_id
        if not year_id:
            self.groups_layout.addWidget(banner("Aucune année scolaire : créez-en une dans « Classes & années ».",
                                                "warning"))
            self.scroll.setWidget(content)
            self._update_summary()
            return

        # Classes actives + classes désactivées ayant déjà un prix.
        groups = group_fees(self._services.tuition.list_fees(year_id))
        for title, rows in groups:
            self.groups_layout.addWidget(self._level_box(title, rows))
        if not groups:
            self.groups_layout.addWidget(banner("Aucune classe active : créez les classes dans « Classes & années ».",
                                                "warning"))
        self.groups_layout.addStretch(1)
        self.scroll.setWidget(content)  # l'ancien contenu est supprimé par la zone défilante
        self._update_summary()

    @staticmethod
    def _amount_input() -> QLineEdit:
        edit = QLineEdit()
        edit.setPlaceholderText("ex. 60000")
        edit.setMaximumWidth(180)
        edit.setMinimumHeight(34)
        return edit

    def _level_box(self, title: str, rows: list[FeeRow]) -> QGroupBox:
        box = QGroupBox(title)
        # Hauteur naturelle : la page défile au lieu de comprimer les champs.
        box.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        layout = QVBoxLayout(box)
        layout.setSpacing(10)

        level = rows[0].level
        if len(rows) > 1 and rows[0].is_active and all(row.level == level for row in rows):
            level_input = self._amount_input()
            self.level_inputs[level] = level_input
            apply = make_button("Appliquer à tout le niveau", icon_name="check",
                                slot=lambda lv=level: self.apply_to_level(lv))
            row = QHBoxLayout()
            row.addWidget(QLabel(f"Prix pour tout le niveau {level} :"))
            row.addWidget(level_input)
            row.addWidget(apply)
            row.addStretch(1)
            layout.addLayout(row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        grid.addWidget(muted("Classe"), 0, 0)
        grid.addWidget(muted("Section"), 0, 1)
        grid.addWidget(muted("Prix annuel de la scolarité"), 0, 2)
        for index, fee in enumerate(rows, start=1):
            name = QLabel(f"<b>{fee.class_name}</b>")
            name.setMinimumWidth(160)
            field = FeeField(fee, self._update_summary)
            self.fields[fee.class_id] = field
            grid.addWidget(name, index, 0)
            grid.addWidget(QLabel(fee.series or "—"), index, 1)
            grid.addWidget(field, index, 2)
            grid.setRowMinimumHeight(index, 40)
        grid.setColumnStretch(3, 1)
        layout.addLayout(grid)
        return box

    # ------------------------------------------------------------ actions
    def apply_to_level(self, level: str) -> None:
        self._fill(self.level_inputs[level].text(), level)

    def apply_to_unpriced(self) -> None:
        self._fill(self.all_input.text())

    def _fill(self, text: str, level: str | None = None) -> None:
        """Recopie un montant, sans enregistrer : dans tout un niveau, ou dans les classes sans prix enregistré."""
        try:
            amount = parse_amount(text.strip(), "Prix")
        except ValidationError as exc:
            info(self, "Frais de scolarité", f"⚠ {exc}")
            return
        for field in self.fields.values():
            if field.fee.is_active and (field.fee.level == level if level else field.saved_amount is None):
                field.edit.setText(str(amount))

    def _has_changes(self) -> bool:
        return any(field.is_modified() for field in self.fields.values())

    def _update_summary(self) -> None:
        total = len(self.fields)
        defined = sum(1 for f in self.fields.values() if f.saved_amount is not None or
                      (f.is_valid() and f.value() is not None))
        pending = sum(1 for f in self.fields.values() if f.is_modified())
        text = f"{defined} / {total} classe(s) avec un prix défini"
        if pending:
            text += f"  ·  {pending} modification(s) à enregistrer"
        self.summary.setText(text)
        self.save_button.setEnabled(bool(pending))

    def save(self) -> None:
        invalid = [f.fee.class_name for f in self.fields.values() if not f.is_valid()]
        if invalid:
            info(self, "Frais de scolarité", "⚠ Montant invalide pour : " + ", ".join(invalid))
            return
        amounts = {class_id: field.edit.text() for class_id, field in self.fields.items() if field.is_modified()}
        with ui_guard(self, "l'enregistrement des frais") as guard:
            count = self._services.tuition.set_fees(self._user, self._loaded_year, amounts, "Scolarité annuelle")
        if guard.ok:
            info(self, "Frais de scolarité", f"{count} prix enregistré(s) pour l'année "
                 f"{self.year_combo.currentText().replace('  (active)', '')}.")
            self._load()

    def copy_from_year(self) -> None:
        target = combo_value(self.year_combo)
        years = self._services.school.list_years()
        target_year = next((y for y in years if y.id == target), None)
        others = [y for y in years if y.id != target]
        if target_year is None or not others:
            info(self, "Copier les frais", "Il faut au moins deux années scolaires.")
            return
        earlier = [y for y in others if y.start_date < target_year.start_date]
        source = earlier[-1] if earlier else others[0]
        if not confirm(self, "Copier les frais",
                       f"Copier les prix de {source.label} vers {target_year.label} ?\n"
                       "Les prix déjà définis pour cette année ne seront pas modifiés."):
            return
        with ui_guard(self, "la copie des frais") as guard:
            count = self._services.tuition.copy_fees(self._user, source.id, target)
        if guard.ok:
            info(self, "Copier les frais", f"{count} prix copié(s) depuis {source.label}.")
            self._load()
