"""Fiche élève imprimable (A4) : établissement, photo, identité, parent, scolarité et paiements."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.pdf.fonts import pdf_fonts
from app.utils.formatters import format_date, format_money

PRIMARY = colors.HexColor("#1E3A8A")
LIGHT = colors.HexColor("#EFF6FF")
ZEBRA = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#CBD5E1")
MUTED = colors.HexColor("#475569")


@dataclass(frozen=True)
class SchoolHeader:
    name: str
    address: str
    phone: str
    email: str
    logo_path: Path | None


@dataclass(frozen=True)
class SheetEnrollment:
    year_label: str
    class_name: str
    enrollment_date: date
    status_label: str
    due: int | None
    paid: int
    remaining: int
    payment_status: str


@dataclass(frozen=True)
class SheetPayment:
    payment_date: date
    receipt_number: str | None
    year_label: str
    amount: int
    method: str
    payer: str
    cancelled: bool


@dataclass(frozen=True)
class StudentSheet:
    school: SchoolHeader
    matricule: str
    last_name: str
    first_name: str
    gender: str
    birth_date: date | None
    birth_place: str | None
    phone: str | None
    address: str | None
    guardian_name: str | None
    guardian_phone: str | None
    guardian_address: str | None
    is_active: bool
    photo: bytes | None
    enrollments: Sequence[SheetEnrollment]
    payments: Sequence[SheetPayment]
    generated_by: str


def _esc(value: object) -> str:
    text = "—" if value in (None, "") else str(value)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_student_sheet(sheet: StudentSheet, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    regular, bold = pdf_fonts()
    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
        topMargin=14 * mm, bottomMargin=16 * mm,
        title=f"Fiche élève {sheet.matricule}", author=sheet.school.name,
    )
    text = ParagraphStyle("t", fontName=regular, fontSize=9.5, leading=12)
    small = ParagraphStyle("s", parent=text, fontSize=8.5, leading=10.5, textColor=MUTED)
    label = ParagraphStyle("l", parent=text, textColor=MUTED)
    value = ParagraphStyle("v", parent=text, fontName=bold)
    school_style = ParagraphStyle("sc", fontName=bold, fontSize=14, leading=17, textColor=PRIMARY)
    title_style = ParagraphStyle("ti", fontName=bold, fontSize=15, leading=19, alignment=1, spaceBefore=6)
    h2 = ParagraphStyle("h2", fontName=bold, fontSize=11, textColor=PRIMARY, spaceBefore=8, spaceAfter=4)
    head = ParagraphStyle("h", fontName=bold, fontSize=8.5, leading=10, textColor=colors.white)
    cell = ParagraphStyle("c", fontName=regular, fontSize=8.5, leading=10)
    cell_right = ParagraphStyle("cr", parent=cell, alignment=2)

    story: list = []

    # ---------------------------------------------------------------- en-tête de l'établissement
    school = sheet.school
    lines = [Paragraph(_esc(school.name.upper()), school_style)]
    for line in (school.address, " · ".join(v for v in (school.phone, school.email) if v)):
        if line:
            lines.append(Paragraph(_esc(line), small))
    logo = None
    if school.logo_path and school.logo_path.exists():
        try:
            logo = Image(str(school.logo_path), width=22 * mm, height=22 * mm, kind="proportional")
        except Exception:
            logo = None
    if logo is not None:
        header = Table([[logo, lines]], colWidths=[26 * mm, doc.width - 26 * mm])
    else:
        header = Table([[lines]], colWidths=[doc.width])
    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, 0), 1.5, PRIMARY),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    story += [header, Paragraph("FICHE DE L'ÉLÈVE", title_style)]
    status = "" if sheet.is_active else " — ÉLÈVE DÉSACTIVÉ"
    story += [Paragraph(f"Matricule {_esc(sheet.matricule)}{status}", ParagraphStyle(
        "m", parent=small, alignment=1)), Spacer(1, 5 * mm)]

    # ---------------------------------------------------------------- identité + photo
    def pairs(items: Sequence[tuple[str, object]]) -> Table:
        rows = [[Paragraph(_esc(k), label), Paragraph(_esc(v), value)] for k, v in items]
        table = Table(rows, colWidths=[38 * mm, None])
        table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.3, BORDER),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        return table

    identity = pairs([
        ("Nom", sheet.last_name.upper()), ("Prénom(s)", sheet.first_name), ("Sexe", sheet.gender),
        ("Date de naissance", format_date(sheet.birth_date) if sheet.birth_date else None),
        ("Lieu de naissance", sheet.birth_place), ("Téléphone", sheet.phone), ("Adresse", sheet.address),
    ])
    photo_cell: object = Paragraph("Aucune photo", ParagraphStyle("np", parent=small, alignment=1))
    if sheet.photo:
        try:
            photo_cell = Image(BytesIO(sheet.photo), width=32 * mm, height=40 * mm, kind="proportional")
        except Exception:
            pass
    block = Table([[photo_cell, identity]], colWidths=[38 * mm, doc.width - 38 * mm])
    block.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (0, 0), 0.5, BORDER),
        ("ALIGN", (0, 0), (0, 0), "CENTER"),
        ("LEFTPADDING", (1, 0), (1, 0), 10),
    ]))
    story += [Paragraph("Identité", h2), block]

    story += [Paragraph("Parent / Tuteur", h2), pairs([
        ("Nom", sheet.guardian_name), ("Téléphone", sheet.guardian_phone), ("Adresse", sheet.guardian_address),
    ])]

    # ---------------------------------------------------------------- tableaux
    def grid(headers: Sequence[str], rows: Sequence[Sequence[str]], widths: Sequence[float],
             right: set[int]) -> Table | Paragraph:
        if not rows:
            return Paragraph("Aucune donnée.", text)
        body = [[Paragraph(h, head) for h in headers]]
        body += [[Paragraph(_esc(v), cell_right if i in right else cell) for i, v in enumerate(row)] for row in rows]
        total = sum(widths)
        table = Table(body, repeatRows=1, colWidths=[w * doc.width / total for w in widths])
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), PRIMARY),
            ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]
        style += [("BACKGROUND", (0, r), (-1, r), ZEBRA) for r in range(2, len(body), 2)]
        table.setStyle(TableStyle(style))
        return table

    def money(amount: int | None) -> str:
        return "Non défini" if amount is None else format_money(amount, sep=" ")

    story += [Paragraph("Parcours scolaire et situation financière", h2), grid(
        ("Année", "Classe", "Inscrit le", "Statut", "Montant dû", "Payé", "Reste", "Situation"),
        [(e.year_label, e.class_name, format_date(e.enrollment_date), e.status_label, money(e.due),
          money(e.paid), money(e.remaining), e.payment_status) for e in sheet.enrollments],
        (10, 11, 9, 8, 11, 11, 11, 10), {4, 5, 6},
    )]
    story += [Paragraph("Paiements", h2), grid(
        ("Date", "N° reçu", "Année", "Montant", "Mode", "Payeur", "Statut"),
        [(format_date(p.payment_date), p.receipt_number, p.year_label, money(p.amount), p.method, p.payer,
          "Annulé" if p.cancelled else "Valide") for p in sheet.payments],
        (9, 14, 9, 11, 9, 18, 7), {3},
    )]

    generated = f"Fiche éditée le {format_date(datetime.now())} par {sheet.generated_by} — SYSGEST-SCOL"

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(document.leftMargin, 9 * mm, generated)
        canvas.drawRightString(A4[0] - document.rightMargin, 9 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return output_path
