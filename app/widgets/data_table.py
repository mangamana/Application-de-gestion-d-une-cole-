"""Tableau triable générique : colonnes typées (texte, montant, date, statut…)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeyEvent
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView, QWidget

from app.config import theme
from app.config.constants import PAYMENT_STATUS_PAID, PAYMENT_STATUS_PARTIAL, PAYMENT_STATUS_UNPAID
from app.utils.formatters import format_date, format_money, format_number

SORT_ROLE = Qt.ItemDataRole.UserRole + 1

TEXT, MONEY, INT, DATE, STATUS, BOOL = "text", "money", "int", "date", "status", "bool"

# Texte affiché → nom du jeton de couleur (lu dans le thème actif à l'affichage).
STATUS_COLORS = {
    PAYMENT_STATUS_PAID: "SUCCESS",
    PAYMENT_STATUS_PARTIAL: "WARNING",
    PAYMENT_STATUS_UNPAID: "DANGER",
    "Annulé": "DANGER",
    "Valide": "SUCCESS",
    "Actif": "SUCCESS",
    "Inactif": "TEXT_MUTED",
    "Inscrit": "SUCCESS",
    "Abandon": "DANGER",
    "Transféré": "WARNING",
    "Oui": "SUCCESS",
    "Non": "TEXT_MUTED",
    "Justifiée": "SUCCESS",
    "Non justifiée": "DANGER",
    "Absence": "DANGER",
    "Retard": "WARNING",
    "Disponible": "SUCCESS",
    "Indisponible": "DANGER",
    "Emprunté": "WARNING",
    "En retard": "DANGER",
    "Rendu": "SUCCESS",
    "Neuf": "SUCCESS",
    "Bon état": "SUCCESS",
    "Endommagé": "WARNING",
    "Hors service": "DANGER",
    "Entrée": "SUCCESS",
    "Sortie": "WARNING",
}


def status_color(text: str) -> str | None:
    token = STATUS_COLORS.get(text)
    return getattr(theme, token) if token else None


@dataclass(frozen=True)
class Col:
    title: str
    kind: str = TEXT
    width: int | None = None
    stretch: bool = False


def display_value(value: object, kind: str) -> str:
    if value is None:
        return ""
    if kind == MONEY:
        return format_money(int(value))
    if kind == INT:
        return format_number(int(value))
    if kind == DATE and isinstance(value, (date, datetime)):
        return format_date(value)
    if kind == BOOL:
        return "Oui" if value else "Non"
    return str(value)


def sort_value(value: object, kind: str) -> object:
    if kind in (MONEY, INT):
        return int(value or 0)
    if kind == BOOL:
        return int(bool(value))
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return "" if value is None else str(value).lower()


class TableModel(QAbstractTableModel):
    def __init__(self, columns: Sequence[Col], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._columns = list(columns)
        self._rows: list[Sequence[object]] = []
        self._ids: list[object] = []
        self._bold = QFont()
        self._bold.setBold(True)

    def set_rows(self, rows: Sequence[Sequence[object]], ids: Sequence[object] | None = None) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self._ids = list(ids) if ids is not None else list(range(len(self._rows)))
        self.endResetModel()

    def row_id(self, row: int) -> object:
        return self._ids[row]

    def row_values(self, row: int) -> Sequence[object]:
        return self._rows[row]

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._columns)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if orientation == Qt.Orientation.Horizontal:
            column = self._columns[section]
            if role == Qt.ItemDataRole.DisplayRole:
                return column.title
            if role == Qt.ItemDataRole.TextAlignmentRole and column.kind in (MONEY, INT):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        value = self._rows[index.row()][index.column()]
        kind = self._columns[index.column()].kind
        if role == Qt.ItemDataRole.DisplayRole:
            return display_value(value, kind)
        if role == SORT_ROLE:
            return sort_value(value, kind)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if kind in (MONEY, INT):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ForegroundRole and kind in (STATUS, BOOL):
            color = status_color(display_value(value, kind))
            return QColor(color) if color else None
        if role == Qt.ItemDataRole.FontRole and kind == STATUS:
            return self._bold
        if role == Qt.ItemDataRole.ToolTipRole and kind == TEXT and value and len(str(value)) > 35:
            return str(value)
        return None


class DataTable(QTableView):
    """Tableau en lecture seule. ``row_activated`` émet l'identifiant de la ligne."""

    row_activated = Signal(object)

    def __init__(self, columns: Sequence[Col], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.columns = list(columns)
        self._model = TableModel(columns, self)
        self._proxy = QSortFilterProxyModel(self)
        self._proxy.setSourceModel(self._model)
        self._proxy.setSortRole(SORT_ROLE)
        self.setModel(self._proxy)

        self.setSortingEnabled(True)
        # Pas de tri initial : on conserve l'ordre fourni par les services.
        self.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(32)

        header = self.horizontalHeader()
        header.setHighlightSections(False)
        header.setStretchLastSection(True)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for i, column in enumerate(self.columns):
            if column.stretch:
                header.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch)
        self.doubleClicked.connect(self._emit_activated)

    def set_rows(self, rows: Sequence[Sequence[object]], ids: Sequence[object] | None = None) -> None:
        previous = self.selected_id()
        self._model.set_rows(rows, ids)
        if len(rows) <= 3000:
            self.resizeColumnsToContents()
        for i, column in enumerate(self.columns):
            if column.width:
                self.setColumnWidth(i, column.width)
            elif not column.stretch:
                self.setColumnWidth(i, min(self.columnWidth(i) + 16, 320))
        if previous is not None:
            self.select_id(previous)

    def row_count(self) -> int:
        return self._model.rowCount()

    def row_ids(self) -> list[object]:
        """Identifiants dans l'ordre affiché (tri de l'utilisateur compris)."""
        return [self._model.row_id(self._proxy.mapToSource(self._proxy.index(r, 0)).row())
                for r in range(self._proxy.rowCount())]

    def _source_row(self, proxy_index: QModelIndex) -> int | None:
        if not proxy_index.isValid():
            return None
        return self._proxy.mapToSource(proxy_index).row()

    def selected_id(self) -> object | None:
        rows = self.selectionModel().selectedRows() if self.selectionModel() else []
        if not rows:
            return None
        source = self._source_row(rows[0])
        return None if source is None else self._model.row_id(source)

    def selected_values(self) -> Sequence[object] | None:
        rows = self.selectionModel().selectedRows()
        if not rows:
            return None
        source = self._source_row(rows[0])
        return None if source is None else self._model.row_values(source)

    def select_id(self, row_id: object) -> bool:
        for row in range(self._model.rowCount()):
            if self._model.row_id(row) == row_id:
                proxy = self._proxy.mapFromSource(self._model.index(row, 0))
                self.selectRow(proxy.row())
                self.scrollTo(proxy)
                return True
        return False

    def select_first(self) -> None:
        if self._proxy.rowCount():
            self.selectRow(0)

    def sort_by(self, column: int, descending: bool = False) -> None:
        order = Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
        self.sortByColumn(column, order)

    def _emit_activated(self, index: QModelIndex) -> None:
        source = self._source_row(index)
        if source is not None:
            self.row_activated.emit(self._model.row_id(source))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentIndex().isValid():
            self._emit_activated(self.currentIndex())
            return
        super().keyPressEvent(event)
