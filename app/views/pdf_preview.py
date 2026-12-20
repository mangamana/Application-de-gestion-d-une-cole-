"""Aperçu d'un PDF avec les actions Télécharger, Ouvrir et Imprimer (fiches, bulletins…)."""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from app.views.printing import HAS_QTPDF, print_pdf
from app.views.ui_helpers import info, make_button, muted, open_path, ui_guard

if HAS_QTPDF:
    from PySide6.QtPdf import QPdfDocument
    from PySide6.QtPdfWidgets import QPdfView


class PdfPreviewDialog(QDialog):
    def __init__(self, path: Path, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pdf_path = Path(path)
        self.setWindowTitle(title)
        self.resize(860, 900)
        layout = QVBoxLayout(self)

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
        actions.addWidget(make_button("Imprimer", "primary", "print", self.print_document))
        actions.addWidget(make_button("Fermer", slot=self.accept))
        layout.addLayout(actions)

    def download(self) -> None:
        target, _ = QFileDialog.getSaveFileName(
            self, "Enregistrer le PDF", str(Path.home() / "Downloads" / self.pdf_path.name), "PDF (*.pdf)"
        )
        if not target:
            return
        with ui_guard(self, "l'enregistrement du PDF") as guard:
            shutil.copyfile(self.pdf_path, target)
        if guard.ok:
            info(self, "PDF enregistré", f"Le fichier a été enregistré dans :\n{target}")

    def open_pdf(self) -> None:
        with ui_guard(self, "l'ouverture du PDF"):
            open_path(self.pdf_path)

    def print_document(self) -> None:
        with ui_guard(self, "l'impression"):
            print_pdf(self, self.pdf_path)

    def done(self, result: int) -> None:  # libère le fichier (Windows le verrouille sinon)
        if self.document is not None:
            self.document.close()
        super().done(result)
