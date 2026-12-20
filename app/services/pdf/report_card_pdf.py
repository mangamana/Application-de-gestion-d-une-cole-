"""Bulletin de notes trimestriel (A4 portrait). Plusieurs bulletins peuvent former un seul PDF."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.config.constants import GRADE_SCALE
from app.services.pdf.fonts import pdf_fonts
from app.services.pdf.student_pdf import SchoolHeader
from app.utils.formatters import format_date

PRIMARY = colors.HexColor("#1E3A8A")
LIGHT = colors.HexColor("#EFF6FF")
ZEBRA = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#CBD5E1")
MUTED = colors.HexColor("#475569")


@dataclass(frozen=True)
class CardSubjectLine:
    subject: str
    teacher: str | None
    coefficient: float
    average: float | None
    points: float | None
    class_average: float | None
    minimum: float | None
    maximum: float | None
    rank: str
    appreciation: str


@dataclass(frozen=True)
class ReportCardData:
    school: SchoolHeader
    year_label: str
    term_label: str
    class_name: str
    class_size: int
    head_teacher: str | None
    student_name: str
    matricule: str
    birth_date: date | None
    lines: Sequence[CardSubjectLine]
    total_coefficients: float
    total_points: float
    average: float | None
    rank: str
    class_average: float | None
    best_average: float | None
    worst_average: float | None
    previous_terms: Sequence[tuple[str, float | None]]
    annual_average: float | None
    appreciation: str
    decision: str | None


def _num(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}".replace(".", ",")


def _coef(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def _esc(value: object) -> str:
    text = "" if value is None else str(value)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_report_cards(cards: Sequence[ReportCardData], output_path: Path) -> Path:
    """Écrit un ou plusieurs bulletins (un par page) dans ``output_path``."""
    if not cards:
        raise ValueError("Aucun bulletin à produire.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    regular, bold = pdf_fonts()
    first = cards[0]
    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=10 * mm,
        bottomMargin=14 * mm, title=f"Bulletins {first.class_name} {first.term_label} {first.year_label}",
        author=first.school.name,
    )
    styles = {
        "small": ParagraphStyle("s", fontName=regular, fontSize=8, leading=10, textColor=MUTED),
        "school": ParagraphStyle("sc", fontName=bold, fontSize=13, leading=16, textColor=PRIMARY),
        "title": ParagraphStyle("t", fontName=bold, fontSize=14, leading=17, alignment=1),
        "sub": ParagraphStyle("st", fontName=regular, fontSize=9.5, leading=12, alignment=1, textColor=MUTED),
        "cell": ParagraphStyle("c", fontName=regular, fontSize=8, leading=9.5),
        "cell_b": ParagraphStyle("cb", fontName=bold, fontSize=8, leading=9.5),
        "cell_r": ParagraphStyle("cr", fontName=regular, fontSize=8, leading=9.5, alignment=2),
        "cell_rb": ParagraphStyle("crb", fontName=bold, fontSize=8, leading=9.5, alignment=2),
        "head": ParagraphStyle("h", fontName=bold, fontSize=7.5, leading=9, textColor=colors.white, alignment=1),
        "label": ParagraphStyle("l", fontName=regular, fontSize=9, leading=11, textColor=MUTED),
        "value": ParagraphStyle("v", fontName=bold, fontSize=9.5, leading=12),
        "big": ParagraphStyle("b", fontName=bold, fontSize=13, leading=16, textColor=PRIMARY),
    }
    story: list = []
    for index, card in enumerate(cards):
        if index:
            story.append(PageBreak())
        story += _card_story(card, doc.width, styles)

    generated = f"Édité le {format_date(datetime.now())} — SYSGEST-SCOL"

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont(regular, 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(document.leftMargin, 8 * mm, generated)
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return output_path


def _card_story(card: ReportCardData, width: float, st: dict[str, ParagraphStyle]) -> list:
    story: list = []
    school = card.school
    lines = [Paragraph(_esc(school.name.upper()), st["school"])]
    for text in (school.address, " · ".join(v for v in (school.phone, school.email) if v)):
        if text:
            lines.append(Paragraph(_esc(text), st["small"]))
    logo = None
    if school.logo_path and school.logo_path.exists():
        try:
            logo = Image(str(school.logo_path), width=18 * mm, height=18 * mm, kind="proportional")
        except Exception:
            logo = None
    year_box = [Paragraph(f"Année scolaire<br/><b>{_esc(card.year_label)}</b>", st["sub"])]
    if logo is not None:
        header = Table([[logo, lines, year_box]], colWidths=[22 * mm, width - 62 * mm, 40 * mm])
    else:
        header = Table([[lines, year_box]], colWidths=[width - 40 * mm, 40 * mm])
    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, 0), 1.5, PRIMARY),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story += [header, Spacer(1, 3 * mm),
              Paragraph(f"BULLETIN DE NOTES — {_esc(card.term_label.upper())}", st["title"]), Spacer(1, 2 * mm)]

    def pair(label: str, value: object) -> list:
        return [Paragraph(label, st["label"]), Paragraph(_esc(value) or "—", st["value"])]

    identity = Table([
        pair("Élève", card.student_name) + pair("Classe", card.class_name),
        pair("Matricule", card.matricule) + pair("Effectif", card.class_size),
        pair("Né(e) le", format_date(card.birth_date) if card.birth_date else "—")
        + pair("Enseignant titulaire", card.head_teacher or "—"),
    ], colWidths=[24 * mm, width / 2 - 24 * mm, 36 * mm, width / 2 - 36 * mm])
    identity.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER), ("BACKGROUND", (0, 0), (-1, -1), LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    story += [identity, Spacer(1, 3 * mm)]

    headers = ["Matière / Enseignant", "Coef.", f"Moy. /{GRADE_SCALE}", "Moy. × coef.", "Moy. classe", "Min", "Max",
               "Rang", "Appréciation"]
    body = [[Paragraph(h, st["head"]) for h in headers]]
    for line in card.lines:
        subject = f"<b>{_esc(line.subject)}</b>" + (f"<br/><font size=6.5>{_esc(line.teacher)}</font>"
                                                     if line.teacher else "")
        body.append([
            Paragraph(subject, st["cell"]), Paragraph(_coef(line.coefficient), st["cell_r"]),
            Paragraph(_num(line.average), st["cell_rb"]), Paragraph(_num(line.points), st["cell_r"]),
            Paragraph(_num(line.class_average), st["cell_r"]), Paragraph(_num(line.minimum), st["cell_r"]),
            Paragraph(_num(line.maximum), st["cell_r"]), Paragraph(line.rank, st["cell_r"]),
            Paragraph(_esc(line.appreciation), st["cell"]),
        ])
    body.append([Paragraph("<b>TOTAUX</b>", st["cell"]), Paragraph(_coef(card.total_coefficients), st["cell_rb"]),
                 "", Paragraph(_num(card.total_points), st["cell_rb"]), "", "", "", "", ""])
    ratios = (31, 8, 10, 11, 10, 10, 10, 8, 33)
    table = Table(body, repeatRows=1, colWidths=[r * width / sum(ratios) for r in ratios])
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), PRIMARY), ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BACKGROUND", (0, -1), (-1, -1), LIGHT),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]
    style += [("BACKGROUND", (0, r), (-1, r), ZEBRA) for r in range(2, len(body) - 1, 2)]
    table.setStyle(TableStyle(style))
    story += [table, Spacer(1, 3 * mm)]

    results = [
        [Paragraph("Moyenne générale", st["label"]), Paragraph(f"{_num(card.average)} / {GRADE_SCALE}", st["big"]),
         Paragraph("Rang", st["label"]), Paragraph(f"{_esc(card.rank)} sur {card.class_size}", st["big"])],
        [Paragraph("Moyenne de la classe", st["label"]), Paragraph(_num(card.class_average), st["value"]),
         Paragraph("Plus forte / plus faible", st["label"]),
         Paragraph(f"{_num(card.best_average)} / {_num(card.worst_average)}", st["value"])],
    ]
    if card.previous_terms:
        history = " · ".join(f"{_esc(label)} : {_num(avg)}" for label, avg in card.previous_terms)
        annual = f" · <b>Moyenne annuelle : {_num(card.annual_average)}</b>" if card.annual_average is not None else ""
        results.append([Paragraph("Rappel", st["label"]), Paragraph(history + annual, st["cell"]), "", ""])
    summary = Table(results, colWidths=[38 * mm, width / 2 - 38 * mm, 42 * mm, width / 2 - 42 * mm])
    summary_style = [("BOX", (0, 0), (-1, -1), 0.6, BORDER), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                     ("INNERGRID", (0, 0), (-1, -1), 0.3, BORDER)]
    if card.previous_terms:
        summary_style.append(("SPAN", (1, 2), (3, 2)))
    summary.setStyle(TableStyle(summary_style))
    story += [summary, Spacer(1, 3 * mm)]

    council = Table([
        [Paragraph("Appréciation du conseil de classe", st["label"]), Paragraph(_esc(card.appreciation), st["value"])],
        [Paragraph("Décision", st["label"]), Paragraph(_esc(card.decision) or "—", st["value"])],
    ], colWidths=[52 * mm, width - 52 * mm])
    council.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, BORDER), ("INNERGRID", (0, 0), (-1, -1), 0.3, BORDER),
                                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    signatures = Table([[Paragraph(t, st["label"]) for t in
                         ("L'Enseignant titulaire", "Le Chef d'établissement", "Le Parent / Tuteur")],
                        ["", "", ""]], colWidths=[width / 3] * 3, rowHeights=[None, 18 * mm])
    signatures.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, BORDER), ("INNERGRID", (0, 0), (-1, -1), 0.3, BORDER),
                                    ("ALIGN", (0, 0), (-1, 0), "CENTER")]))
    story.append(KeepTogether([council, Spacer(1, 3 * mm), signatures]))
    return story
