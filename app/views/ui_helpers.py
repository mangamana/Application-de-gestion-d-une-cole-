"""Outils communs aux écrans : gestion des erreurs, boutons, listes déroulantes, dates."""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.config import theme
from app.exceptions import AppError
from app.models import SchoolClass, SchoolYear
from app.widgets.icons import icon

logger = logging.getLogger(__name__)

NO_DATE = QDate(1900, 1, 1)


# ---------------------------------------------------------------- erreurs
@dataclass
class GuardResult:
    ok: bool = False


@contextmanager
def ui_guard(parent: QWidget | None, context: str = "l'opération") -> Iterator[GuardResult]:
    """Affiche les erreurs métier en avertissement et les erreurs imprévues en erreur.

    L'application ne plante jamais : le détail technique est écrit dans logs/.
    """
    result = GuardResult()
    try:
        yield result
        result.ok = True
    except AppError as exc:
        QMessageBox.warning(parent, "Attention", f"⚠ {exc}")
    except Exception as exc:
        logger.exception("Erreur pendant %s", context)
        QMessageBox.critical(
            parent,
            "Erreur",
            f"Une erreur inattendue s'est produite pendant {context}.\n\n"
            f"Détail : {exc}\n\nLe détail technique a été enregistré dans le dossier logs/.",
        )


def confirm(parent: QWidget | None, title: str, text: str, danger: bool = False) -> bool:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning if danger else QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setText(text)
    yes = box.addButton("Confirmer", QMessageBox.ButtonRole.YesRole)
    box.addButton("Annuler", QMessageBox.ButtonRole.NoRole)
    if not danger:
        box.setDefaultButton(yes)
    box.exec()
    return box.clickedButton() is yes


def info(parent: QWidget | None, title: str, text: str) -> None:
    QMessageBox.information(parent, title, text)


# ---------------------------------------------------------------- construction d'écrans
def make_button(text: str, kind: str = "default", icon_name: str | None = None,
                slot: Callable[[], None] | None = None, tooltip: str | None = None) -> QPushButton:
    button = QPushButton(text.replace("&", "&&"))  # « & » affiché tel quel, pas un raccourci
    names = {"primary": "PrimaryButton", "danger": "DangerButton", "success": "SuccessButton"}
    if kind in names:
        button.setObjectName(names[kind])
    if icon_name:
        color = theme.ON_PRIMARY if kind in names else theme.TEXT
        button.setIcon(icon(icon_name, color))
    if slot is not None:
        button.clicked.connect(lambda _checked=False: slot())
    if tooltip:
        button.setToolTip(tooltip)
    return button


def page_header(title: str, subtitle: str = "", buttons: Iterable[QWidget] = ()) -> QHBoxLayout | QVBoxLayout:
    heading = QLabel(title)
    heading.setObjectName("PageTitle")
    texts = QVBoxLayout()
    texts.setSpacing(2)
    texts.addWidget(heading)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("PageSubtitle")
        texts.addWidget(sub)
    buttons = list(buttons)
    layout = QHBoxLayout()
    layout.addLayout(texts, 1)
    if len(buttons) <= 5:
        for button in buttons:
            layout.addWidget(button)
        return layout
    # Beaucoup d'actions : elles passent sous le titre, qui reste lisible en entier.
    column = QVBoxLayout()
    column.setSpacing(10)
    column.addLayout(layout)
    row = QHBoxLayout()
    for button in buttons:
        row.addWidget(button)
    row.addStretch(1)
    column.addLayout(row)
    return column


def page_layout(widget: QWidget) -> QVBoxLayout:
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(26, 20, 26, 20)
    layout.setSpacing(14)
    return layout


def muted(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName("MutedLabel")
    return label


def banner(text: str = "", kind: str = "info") -> QLabel:
    label = QLabel(text)
    label.setObjectName("WarningBanner" if kind == "warning" else "InfoBanner")
    label.setWordWrap(True)
    return label


# ---------------------------------------------------------------- listes déroulantes
def fill_year_combo(combo: QComboBox, years: Iterable[SchoolYear], include_all: bool = False,
                    select_id: int | None = None, all_label: str = "Toutes les années",
                    default_all: bool = False) -> None:
    current = select_id if select_id is not None else combo_value(combo)
    # Conserver « Toutes les années » si l'utilisateur l'avait choisie
    # (ou la choisir au premier remplissage si default_all).
    keep_all = include_all and select_id is None and current is None and (combo.count() > 0 or default_all)
    combo.blockSignals(True)
    combo.clear()
    if include_all:
        combo.addItem(all_label, None)
    if keep_all:
        for year in years:
            combo.addItem(f"{year.label}{'  (active)' if year.is_active else ''}", year.id)
        combo.setCurrentIndex(0)
        combo.blockSignals(False)
        fit_combo(combo)
        return
    active_index = -1
    for year in years:
        combo.addItem(f"{year.label}{'  (active)' if year.is_active else ''}", year.id)
        if year.is_active:
            active_index = combo.count() - 1
    index = combo.findData(current) if current is not None else -1
    if index < 0:  # par défaut : l'année active
        index = active_index
    combo.setCurrentIndex(index if index >= 0 else 0)
    combo.blockSignals(False)
    fit_combo(combo)


def fill_class_combo(combo: QComboBox, classes: Iterable[SchoolClass], include_all: bool = True,
                     all_label: str = "Toutes les classes", select_id: int | None = None) -> None:
    current = select_id if select_id is not None else combo_value(combo)
    combo.blockSignals(True)
    combo.clear()
    if include_all:
        combo.addItem(all_label, None)
    for klass in classes:
        combo.addItem(klass.name + ("" if klass.is_active else " (désactivée)"), klass.id)
    index = combo.findData(current) if current is not None else -1
    combo.setCurrentIndex(index if index >= 0 else 0)
    combo.blockSignals(False)
    fit_combo(combo)


def fit_combo(combo: QComboBox, minimum: int = 110) -> None:
    """Largeur suffisante pour lire l'élément le plus long (« 2026-2027 (active) », « Grande section B »…)."""
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
    widest = max((combo.fontMetrics().horizontalAdvance(combo.itemText(i)) for i in range(combo.count())), default=0)
    combo.setMinimumWidth(max(minimum, min(widest + 56, 360)))


def combo_value(combo: QComboBox) -> object | None:
    return combo.currentData() if combo.count() else None


def select_combo_value(combo: QComboBox, value: object) -> None:
    index = combo.findData(value)
    if index >= 0:
        combo.setCurrentIndex(index)


# ---------------------------------------------------------------- dates
def to_qdate(value: date | None) -> QDate:
    return QDate(value.year, value.month, value.day) if value else NO_DATE


def from_qdate(value: QDate) -> date | None:
    if not value.isValid() or value == NO_DATE:
        return None
    return date(value.year(), value.month(), value.day())


def date_edit(value: date | None = None, optional: bool = False, max_today: bool = False) -> QDateEdit:
    """Champ date JJ/MM/AAAA avec calendrier ; ``optional`` permet une date vide."""
    edit = QDateEdit()
    edit.setCalendarPopup(True)
    edit.setDisplayFormat("dd/MM/yyyy")
    if optional:
        edit.setMinimumDate(NO_DATE)
        edit.setSpecialValueText("Non renseignée")
    else:
        edit.setMinimumDate(QDate(1940, 1, 1))
    if max_today:
        edit.setMaximumDate(QDate.currentDate())
    edit.setDate(to_qdate(value) if (value or optional) else QDate.currentDate())
    return edit


# ---------------------------------------------------------------- fichiers
def open_path(path: Path) -> None:
    """Ouvre un fichier ou dossier avec l'application Windows par défaut."""
    if sys.platform.startswith("win"):
        os.startfile(str(path))  # noqa: S606 - chemin produit par l'application
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


# ---------------------------------------------------------------- exports
EXPORT_FORMATS = (("Excel (.xlsx)", "xlsx"), ("CSV (.csv)", "csv"), ("PDF (.pdf)", "pdf"))


def export_button(parent: QWidget, export: Callable[[str], Path], text: str = "Exporter",
                  context: str = "l'export", formats: Iterable[str] = ("xlsx", "csv", "pdf")) -> QPushButton:
    """Bouton « Exporter » avec un menu Excel / CSV / PDF.

    ``export(fmt)`` crée le fichier et retourne son chemin ; l'utilisateur peut ensuite l'ouvrir.
    """
    button = make_button(text, icon_name="download")
    menu = QMenu(button)
    wanted = set(formats)

    def run(fmt: str) -> None:
        with ui_guard(parent, context) as guard:
            path = export(fmt)
        if guard.ok and path:
            deliver_export(parent, path)

    for label, fmt in EXPORT_FORMATS:
        if fmt in wanted:
            menu.addAction(label, lambda f=fmt: run(f))
    button.setMenu(menu)
    return button


def offer_open(parent: QWidget | None, path: Path, title: str = "Export terminé") -> None:
    if confirm(parent, title, f"Fichier créé :\n{path}\n\nL'ouvrir maintenant ?"):
        with ui_guard(parent, "l'ouverture du fichier"):
            open_path(path)


def show_refreshed(widget: QWidget, what: str = "Page actualisée") -> None:
    """Confirme visiblement l'actualisation (barre d'état de la fenêtre principale)."""
    from datetime import datetime

    from PySide6.QtWidgets import QMainWindow

    window = widget.window()
    if isinstance(window, QMainWindow):
        window.statusBar().showMessage(f"✓ {what} à {datetime.now():%H:%M:%S}", 5000)


# ---------------------------------------------------------------- remise d'un fichier exporté
def deliver_export(parent: QWidget | None, path: Path) -> Path | None:
    """Laisse l'utilisateur choisir où enregistrer le fichier (explorateur Windows), puis l'ouvrir.

    Le fichier vient d'être créé dans ``exports/`` sous un nom unique (date et heure) :
    « Annuler » le supprime, un autre emplacement le déplace.
    """
    import shutil

    from PySide6.QtWidgets import QFileDialog

    path = Path(path)
    suffix = path.suffix.lower()
    kinds = {".xlsx": "Excel (*.xlsx)", ".csv": "CSV (*.csv)", ".pdf": "PDF (*.pdf)"}
    target, _ = QFileDialog.getSaveFileName(parent, "Enregistrer le fichier", str(path), kinds.get(suffix, "*.*"))
    if not target:
        path.unlink(missing_ok=True)
        return None
    destination = Path(target)
    if destination.suffix.lower() != suffix:
        destination = destination.with_suffix(suffix)
    with ui_guard(parent, "l'enregistrement du fichier") as guard:
        if destination.resolve() != path.resolve():
            shutil.move(str(path), str(destination))
    if not guard.ok:
        return None
    ExportDoneDialog(destination, parent).exec()
    return destination


def show_in_folder(path: Path) -> None:
    """Ouvre l'explorateur Windows sur le dossier, fichier sélectionné."""
    import subprocess

    path = Path(path)
    if sys.platform.startswith("win"):
        subprocess.Popen(["explorer", "/select,", str(path)])  # noqa: S603, S607 - chemin produit par l'application
    else:
        open_path(path.parent)


class ExportDoneDialog(QDialog):
    def __init__(self, path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.path = Path(path)
        self.setWindowTitle("Fichier enregistré")
        self.setMinimumWidth(520)
        text = QLabel(f"<b>Le fichier a été enregistré :</b><br>{self.path}")
        text.setWordWrap(True)
        buttons = QHBoxLayout()
        buttons.addWidget(make_button("Ouvrir le fichier", "primary", "open", self.open_file))
        buttons.addWidget(make_button("Afficher dans le dossier", icon_name="folder", slot=self.show_folder))
        buttons.addStretch(1)
        buttons.addWidget(make_button("Fermer", slot=self.accept))
        layout = QVBoxLayout(self)
        layout.addWidget(text)
        layout.addLayout(buttons)

    def open_file(self) -> None:
        with ui_guard(self, "l'ouverture du fichier"):
            open_path(self.path)
        self.accept()

    def show_folder(self) -> None:
        with ui_guard(self, "l'ouverture du dossier"):
            show_in_folder(self.path)
        self.accept()

