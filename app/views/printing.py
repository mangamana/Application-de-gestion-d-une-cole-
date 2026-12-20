"""Impression native Windows des PDF (boîte de dialogue d'impression système)."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QPageSize, QPainter
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import QDialog, QWidget

from app.exceptions import BusinessRuleError

logger = logging.getLogger(__name__)

try:
    from PySide6.QtPdf import QPdfDocument

    HAS_QTPDF = True
except ImportError:  # module optionnel
    HAS_QTPDF = False


def print_pdf(parent: QWidget | None, path: Path) -> bool:
    """Ouvre la boîte d'impression Windows et imprime le PDF. Retourne True si imprimé."""
    path = Path(path)
    if not path.exists():
        raise BusinessRuleError(f"Le fichier « {path.name} » est introuvable.")
    if not HAS_QTPDF:
        return _print_with_shell(path)

    document = QPdfDocument(parent)
    document.load(str(path))
    if document.status() != QPdfDocument.Status.Ready or document.pageCount() == 0:
        document.close()
        return _print_with_shell(path)

    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    printer.setDocName(path.stem)
    printer.setFullPage(False)
    dialog = QPrintDialog(printer, parent)
    dialog.setWindowTitle(f"Imprimer {path.name}")
    if dialog.exec() != QDialog.DialogCode.Accepted:
        document.close()
        return False

    painter = QPainter()
    if not painter.begin(printer):
        document.close()
        raise BusinessRuleError("Impossible de démarrer l'impression : vérifiez l'imprimante sélectionnée.")
    try:
        dpi = min(printer.resolution(), 300)
        for page in range(document.pageCount()):
            if page > 0:
                printer.newPage()
            size_pt = document.pagePointSize(page)
            image = document.render(page, QSize(int(size_pt.width() / 72 * dpi), int(size_pt.height() / 72 * dpi)))
            viewport = painter.viewport()
            scaled = QSize(image.width(), image.height()).scaled(viewport.size(), Qt.AspectRatioMode.KeepAspectRatio)
            target = QRect(viewport.x() + (viewport.width() - scaled.width()) // 2, viewport.y(),
                           scaled.width(), scaled.height())
            painter.drawImage(target, image)
    finally:
        painter.end()
        document.close()
    logger.info("Impression envoyée : %s", path)
    return True


def _print_with_shell(path: Path) -> bool:
    """Solution de repli : verbe « print » du lecteur PDF par défaut de Windows."""
    if not sys.platform.startswith("win"):
        raise BusinessRuleError("L'impression directe n'est disponible que sous Windows.")
    try:
        os.startfile(str(path), "print")  # noqa: S606
    except OSError as exc:
        raise BusinessRuleError(
            "Aucun logiciel n'est associé à l'impression des PDF. Ouvrez le PDF et imprimez-le depuis le lecteur."
        ) from exc
    return True
