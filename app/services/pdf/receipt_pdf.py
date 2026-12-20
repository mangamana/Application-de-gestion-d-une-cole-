"""Mise en page A4 du reçu de paiement de scolarité (ReportLab)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from app.config.constants import CURRENCY
from app.services.pdf.fonts import pdf_fonts
from app.utils.formatters import amount_to_words_fr, format_date, format_money

PRIMARY = colors.HexColor("#1E3A8A")
LIGHT = colors.HexColor("#EFF6FF")
BORDER = colors.HexColor("#CBD5E1")
MUTED = colors.HexColor("#475569")
DANGER = colors.HexColor("#DC2626")


@dataclass(frozen=True)
class ReceiptData:
    receipt_number: str
    issued_at: datetime
    school_name: str
    school_address: str
    school_phone: str
    school_email: str
    logo_path: Path | None
    student_name: str
    matricule: str
    class_name: str
    year_label: str
    total_due: int
    amount: int
    total_paid: int
    remaining: int
    payment_method: str
    reference: str | None
    payment_date: date
    payer_name: str
    payer_phone: str | None
    agent_name: str
    payer_signature: bytes | None
    agent_signature: bytes | None
    is_cancelled: bool = False
    cancel_reason: str | None = None


def _money(value: int) -> str:
    return format_money(value, CURRENCY, sep=" ")


def render_receipt_pdf(data: ReceiptData, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    regular, bold = pdf_fonts()
    width, height = A4
    margin = 18 * mm
    c = Canvas(str(output_path), pagesize=A4)
    c.setTitle(f"Reçu {data.receipt_number}")
    c.setAuthor(data.school_name)

    # ---------------------------------------------------------------- en-tête
    top = height - margin
    text_x = margin
    if data.logo_path and data.logo_path.exists():
        try:
            logo = ImageReader(str(data.logo_path))
            c.drawImage(logo, margin, top - 24 * mm, 24 * mm, 24 * mm,
                        preserveAspectRatio=True, mask="auto")
            text_x = margin + 28 * mm
        except Exception:
            text_x = margin
    c.setFillColor(PRIMARY)
    c.setFont(bold, 16)
    c.drawString(text_x, top - 7 * mm, data.school_name.upper())
    c.setFillColor(MUTED)
    c.setFont(regular, 9.5)
    line_y = top - 13 * mm
    for line in (data.school_address, " · ".join(v for v in (data.school_phone, data.school_email) if v)):
        if line:
            c.drawString(text_x, line_y, line)
            line_y -= 5 * mm

    header_bottom = top - 28 * mm
    c.setStrokeColor(PRIMARY)
    c.setLineWidth(1.5)
    c.line(margin, header_bottom, width - margin, header_bottom)

    # ---------------------------------------------------------------- titre + numéro
    y = header_bottom - 12 * mm
    c.setFillColor(colors.black)
    c.setFont(bold, 15)
    c.drawCentredString(width / 2, y, "REÇU DE PAIEMENT DE SCOLARITÉ")

    y -= 12 * mm
    box_w, box_h = 80 * mm, 11 * mm
    c.setFillColor(LIGHT)
    c.setStrokeColor(PRIMARY)
    c.setLineWidth(1)
    c.roundRect(width / 2 - box_w / 2, y - 3 * mm, box_w, box_h, 2 * mm, stroke=1, fill=1)
    c.setFillColor(PRIMARY)
    c.setFont(bold, 13)
    c.drawCentredString(width / 2, y + 0.8 * mm, f"N° {data.receipt_number}")
    c.setFillColor(MUTED)
    c.setFont(regular, 9)
    c.drawCentredString(width / 2, y - 8 * mm, f"Émis le {format_date(data.issued_at)}")

    # ---------------------------------------------------------------- sections
    y -= 16 * mm
    y = _section(c, "ÉLÈVE", [
        ("Élève", data.student_name),
        ("Matricule", data.matricule),
        ("Classe", data.class_name),
        ("Année scolaire", data.year_label),
    ], margin, y, width - 2 * margin, regular, bold)

    y -= 5 * mm
    y = _section(c, "PAIEMENT", [
        ("Montant total de la scolarité", _money(data.total_due)),
        ("Montant versé", _money(data.amount)),
        ("Total déjà payé", _money(data.total_paid)),
        ("Reste à payer", _money(data.remaining)),
        ("Mode de paiement", data.payment_method + (f" — Réf. {data.reference}" if data.reference else "")),
        ("Date du paiement", format_date(data.payment_date)),
    ], margin, y, width - 2 * margin, regular, bold, highlight_row=1)

    y -= 5 * mm
    y = _section(c, "PERSONNE AYANT PAYÉ", [
        ("Nom", data.payer_name),
        ("Téléphone", data.payer_phone or "—"),
    ], margin, y, width - 2 * margin, regular, bold)

    y -= 7 * mm
    c.setFillColor(colors.black)
    c.setFont(regular, 9.5)
    words = amount_to_words_fr(data.amount)
    c.drawString(margin, y, "Arrêté le présent reçu à la somme de :")
    y -= 5 * mm
    c.setFont(bold, 9.5)
    c.drawString(margin, y, _fit(c, f"{words.capitalize()} francs CFA ({_money(data.amount)}).",
                                 width - 2 * margin))

    # ---------------------------------------------------------------- signatures
    y -= 10 * mm
    sig_w = (width - 2 * margin - 10 * mm) / 2
    sig_h = 32 * mm
    _signature_box(c, "Signature du payeur", data.payer_name, data.payer_signature,
                   margin, y, sig_w, sig_h, regular, bold)
    _signature_box(c, "Signature de l'agent", data.agent_name, data.agent_signature,
                   margin + sig_w + 10 * mm, y, sig_w, sig_h, regular, bold)

    # ---------------------------------------------------------------- annulation
    if data.is_cancelled:
        c.saveState()
        c.setFillColor(DANGER)
        c.setFillAlpha(0.18)
        c.setFont(bold, 90)
        c.translate(width / 2, height / 2)
        c.rotate(35)
        c.drawCentredString(0, 0, "ANNULÉ")
        c.restoreState()
        c.setFillColor(DANGER)
        c.setFont(bold, 10)
        c.drawString(margin, margin + 12 * mm, f"PAIEMENT ANNULÉ — Motif : {data.cancel_reason or ''}")

    # ---------------------------------------------------------------- pied de page
    c.setStrokeColor(BORDER)
    c.setLineWidth(0.5)
    c.line(margin, margin + 6 * mm, width - margin, margin + 6 * mm)
    c.setFillColor(MUTED)
    c.setFont(regular, 8)
    c.drawString(margin, margin + 1.5 * mm, f"Reçu {data.receipt_number} — document généré par SYSGEST-SCOL")
    c.drawRightString(width - margin, margin + 1.5 * mm, "Conservez ce reçu, il fait foi de paiement.")

    c.showPage()
    c.save()
    return output_path


def _section(c: Canvas, title: str, rows: list[tuple[str, str]], x: float, y: float, w: float,
             regular: str, bold: str, highlight_row: int | None = None) -> float:
    row_h = 7.5 * mm
    c.setFillColor(PRIMARY)
    c.setFont(bold, 10)
    c.drawString(x, y, title)
    y -= 2.5 * mm
    label_w = w * 0.42
    for index, (label, value) in enumerate(rows):
        top = y - index * row_h
        if index == highlight_row:
            c.setFillColor(LIGHT)
            c.rect(x, top - row_h, w, row_h, stroke=0, fill=1)
        c.setStrokeColor(BORDER)
        c.setLineWidth(0.6)
        c.rect(x, top - row_h, w, row_h, stroke=1, fill=0)
        c.line(x + label_w, top - row_h, x + label_w, top)
        c.setFillColor(MUTED)
        c.setFont(regular, 9.5)
        c.drawString(x + 3 * mm, top - row_h + 2.5 * mm, label)
        c.setFillColor(colors.black)
        c.setFont(bold if index == highlight_row else regular, 10)
        c.drawString(x + label_w + 3 * mm, top - row_h + 2.5 * mm, _fit(c, value, w - label_w - 6 * mm))
    return y - len(rows) * row_h


def _fit(c: Canvas, text: str, max_width: float) -> str:
    font, size = c._fontname, c._fontsize
    if c.stringWidth(text, font, size) <= max_width:
        return text
    while text and c.stringWidth(text + "…", font, size) > max_width:
        text = text[:-1]
    return text + "…"


def _signature_box(c: Canvas, title: str, name: str, png: bytes | None, x: float, y: float,
                   w: float, h: float, regular: str, bold: str) -> None:
    c.setFillColor(colors.black)
    c.setFont(bold, 9.5)
    c.drawString(x, y, title)
    box_top = y - 2.5 * mm
    c.setStrokeColor(BORDER)
    c.setLineWidth(0.8)
    c.roundRect(x, box_top - h, w, h, 2 * mm, stroke=1, fill=0)
    if png:
        try:
            image = ImageReader(BytesIO(png))
            c.drawImage(image, x + 2 * mm, box_top - h + 2 * mm, w - 4 * mm, h - 4 * mm,
                        preserveAspectRatio=True, anchor="c", mask="auto")
        except Exception:
            png = None
    if not png:
        c.setFillColor(MUTED)
        c.setFont(regular, 8.5)
        c.drawCentredString(x + w / 2, box_top - h / 2, "(non signé)")
    c.setFillColor(colors.black)
    c.setFont(regular, 9)
    c.drawString(x, box_top - h - 5 * mm, name)
