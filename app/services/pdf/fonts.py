"""Polices des PDF : Arial (Windows) si disponible, sinon Helvetica intégrée."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

_CANDIDATES = (
    ("SysgestRegular", "SysgestBold", "arial.ttf", "arialbd.ttf"),
    ("SysgestRegular", "SysgestBold", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
)


def _font_dirs() -> list[Path]:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    return [
        Path(windir) / "Fonts",
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/Library/Fonts"),
    ]


@lru_cache(maxsize=1)
def pdf_fonts() -> tuple[str, str]:
    """Retourne (police normale, police grasse) enregistrées auprès de ReportLab."""
    for regular_name, bold_name, regular_file, bold_file in _CANDIDATES:
        for folder in _font_dirs():
            regular, bold = folder / regular_file, folder / bold_file
            if regular.exists() and bold.exists():
                try:
                    pdfmetrics.registerFont(TTFont(regular_name, str(regular)))
                    pdfmetrics.registerFont(TTFont(bold_name, str(bold)))
                    return regular_name, bold_name
                except Exception:  # police illisible : on essaie la suivante
                    continue
    return "Helvetica", "Helvetica-Bold"
