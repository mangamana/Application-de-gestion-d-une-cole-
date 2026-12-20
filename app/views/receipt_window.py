"""Reçus : aperçu PDF (télécharger / ouvrir / imprimer) et liste des reçus."""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from app.services.container import Services
from app.services.permissions import CurrentUser
from app.views.printing import HAS_QTPDF, print_pdf
from app.views.ui_helpers import (
    combo_value,
    date_edit,
    fill_year_combo,
    from_qdate,
    info,
    make_button,
    muted,
    open_path,
    page_header,
    page_layout,
    show_refreshed,
    ui_guard,
)
from app.widgets.data_table import DATE, MONEY, STATUS, Col, DataTable
from app.widgets.search_bar import SearchBar

if HAS_QTPDF:
    from PySide6.QtPdf import QPdfDocument
    from PySide6.QtPdfWidgets import QPdfView


class ReceiptPreviewDialog(QDialog):
    """Aperçu du reçu avec les actions Télécharger, Ouvrir et Imprimer."""

    def __init__(self, services: Services, receipt_id: int, parent: QWidget | None = None,
                 message: str | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self.receipt_id = receipt_id
        self.pdf_path: Path = services.receipts.ensure_pdf(receipt_id)
        self.setWindowTitle(f"Reçu {self.pdf_path.stem}")
        self.resize(860, 900)

        layout = QVBoxLayout(self)
        if message:
            note = QLabel(message)
            note.setObjectName("InfoBanner")
            note.setWordWrap(True)
            layout.addWidget(note)

        self.document = None
        if HAS_QTPDF:
            self.document = QPdfDocument(self)
            self.document.load(str(self.pdf_path))
            self.view = QPdfView(self)
            self.view.setDocument(self.document)
            self.view.setPageMode(QPdfView.PageMode.MultiPage)
            self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            layout.addWidget(self.view, 1)
        else:
            fallback = muted(f"Aperçu indisponible. Fichier : {self.pdf_path}")
            fallback.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(fallback, 1)

        actions = QHBoxLayout()
        actions.addWidget(muted(str(self.pdf_path)), 1)
        actions.addWidget(make_button("Télécharger PDF", icon_name="download", slot=self.download))
        actions.addWidget(make_button("Ouvrir le PDF", icon_name="open", slot=self.open_pdf))
        actions.addWidget(make_button("Imprimer", "primary", "print", self.print_receipt))
        actions.addWidget(make_button("Fermer", slot=self.accept))
        layout.addLayout(actions)

    def download(self) -> None:
        target, _ = QFileDialog.getSaveFileName(
            self, "Enregistrer le reçu", str(Path.home() / "Downloads" / self.pdf_path.name), "PDF (*.pdf)"
        )
        if not target:
            return
        with ui_guard(self, "l'enregistrement du reçu") as guard:
            shutil.copyfile(self.pdf_path, target)
        if guard.ok:
            info(self, "Reçu enregistré", f"Le reçu a été enregistré dans :\n{target}")

    def open_pdf(self) -> None:
        with ui_guard(self, "l'ouverture du PDF"):
            open_path(self.pdf_path)

    def print_receipt(self) -> None:
        with ui_guard(self, "l'impression"):
            print_pdf(self, self.pdf_path)

    def done(self, result: int) -> None:
        if self.document is not None:
            self.document.close()
        super().done(result)


class ReceiptsPage(QWidget):
    COLUMNS = (
        Col("N° reçu", width=150), Col("Émis le", DATE), Col("Matricule"), Col("Élève", stretch=True),
        Col("Classe"), Col("Montant", MONEY), Col("Payeur"), Col("Agent"), Col("Statut", STATUS),
    )

    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user

        self.search = SearchBar("N° de reçu, élève, matricule, payeur…")
        self.search.search_changed.connect(lambda _q: self.refresh())
        self.year_combo = QComboBox()
        self.year_combo.currentIndexChanged.connect(lambda _i: self.refresh())
        self.use_dates = QCheckBox("Période du")
        self.date_from = date_edit()
        self.date_to = date_edit()
        for widget in (self.use_dates,):
            widget.toggled.connect(lambda _c: self.refresh())
        self.date_from.dateChanged.connect(lambda _d: self.use_dates.isChecked() and self.refresh())
        self.date_to.dateChanged.connect(lambda _d: self.use_dates.isChecked() and self.refresh())

        filters = QHBoxLayout()
        filters.addWidget(self.search, 2)
        filters.addWidget(QLabel("Année :"))
        filters.addWidget(self.year_combo)
        filters.addWidget(self.use_dates)
        filters.addWidget(self.date_from)
        filters.addWidget(QLabel("au"))
        filters.addWidget(self.date_to)

        self.table = DataTable(self.COLUMNS)
        self.table.row_activated.connect(lambda _id: self.preview())
        self.count_label = muted()

        buttons = [
            make_button("Aperçu", "primary", "eye", self.preview),
            make_button("Ouvrir le PDF", icon_name="open", slot=self.open_pdf),
            make_button("Imprimer", icon_name="print", slot=self.print_receipt),
            make_button("Actualiser la page", icon_name="refresh", slot=self.refresh_page,
                        tooltip="Recharge la liste des reçus (nouveaux paiements, annulations…)."),
        ]
        layout = page_layout(self)
        layout.addLayout(page_header("Reçus", "Tous les reçus émis, avec leur PDF.", buttons))
        layout.addLayout(filters)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.count_label)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des reçus"):
            fill_year_combo(self.year_combo, self._services.school.list_years(), include_all=True)
            rows = self._services.receipts.list_receipts(
                self.search.query(),
                year_id=combo_value(self.year_combo),
                date_from=from_qdate(self.date_from.date()) if self.use_dates.isChecked() else None,
                date_to=from_qdate(self.date_to.date()) if self.use_dates.isChecked() else None,
            )
            self.table.set_rows(
                [[r.receipt_number, r.issued_at, r.matricule, r.student_name, r.class_name, r.amount,
                  r.payer_name, r.issued_by, "Annulé" if r.is_cancelled else "Valide"] for r in rows],
                [r.id for r in rows],
            )
            self.count_label.setText(f"{len(rows)} reçu(s)")

    def _selected(self) -> int | None:
        receipt_id = self.table.selected_id()
        if receipt_id is None:
            info(self, "Reçus", "Sélectionnez d'abord un reçu dans la liste.")
        return receipt_id

    def preview(self) -> None:
        receipt_id = self._selected()
        if receipt_id is not None:
            with ui_guard(self, "l'aperçu du reçu"):
                ReceiptPreviewDialog(self._services, receipt_id, self).exec()

    def open_pdf(self) -> None:
        receipt_id = self._selected()
        if receipt_id is not None:
            with ui_guard(self, "l'ouverture du PDF"):
                open_path(self._services.receipts.ensure_pdf(receipt_id))

    def print_receipt(self) -> None:
        receipt_id = self._selected()
        if receipt_id is not None:
            with ui_guard(self, "l'impression"):
                print_pdf(self, self._services.receipts.ensure_pdf(receipt_id))

    def refresh_page(self) -> None:
        self.refresh()
        show_refreshed(self, "Liste des reçus actualisée")
