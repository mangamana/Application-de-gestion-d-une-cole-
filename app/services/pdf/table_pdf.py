"""PDF tabulaire générique (impayés, rapports, exports)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from app.services.pdf.fonts import pdf_fonts
from app.utils.formatters import format_date

PRIMARY = colors.HexColor("#1E3A8A")
ZEBRA = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#CBD5E1")


@dataclass
class PdfTable:
    title: str | None
    headers: Sequence[str]
    rows: Sequence[Sequence[object]]
    align_right: set[int] = field(default_factory=set)
    total_row: Sequence[object] | None = None


def render_tables_pdf(
    output_path: Path,
    title: str,
    subtitle: str,
    tables: Sequence[PdfTable],
    summary: Sequence[tuple[str, str]] = (),
    school_name: str = "",
    use_landscape: bool = False,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    regular, bold = pdf_fonts()
    pagesize = landscape(A4) if use_landscape else A4
    doc = SimpleDocTemplate(
        str(output_path), pagesize=pagesize, leftMargin=14 * mm, rightMargin=14 * mm,
        topMargin=14 * mm, bottomMargin=16 * mm, title=title, author=school_name,
    )
    title_style = ParagraphStyle("t", fontName=bold, fontSize=15, textColor=PRIMARY, spaceAfter=2)
    sub_style = ParagraphStyle("s", fontName=regular, fontSize=9.5, textColor=colors.HexColor("#475569"))
    h2 = ParagraphStyle("h2", fontName=bold, fontSize=11, textColor=PRIMARY, spaceBefore=8, spaceAfter=4)
    cell = ParagraphStyle("c", fontName=regular, fontSize=8.5, leading=10)
    head = ParagraphStyle("h", fontName=bold, fontSize=8.5, leading=10, textColor=colors.white)

    story: list = []
    if school_name:
        story.append(Paragraph(school_name.upper(), sub_style))
    story.append(Paragraph(title, title_style))
    story.append(Paragraph(subtitle, sub_style))
    story.append(Spacer(1, 5 * mm))

    if summary:
        data = [[Paragraph(k, cell), Paragraph(f"<b>{v}</b>", cell)] for k, v in summary]
        t = LongTable(data, colWidths=[70 * mm, 60 * mm], hAlign="LEFT")
        t.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
            ("BACKGROUND", (0, 0), (0, -1), ZEBRA),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        story += [t, Spacer(1, 4 * mm)]

    for table in tables:
        if table.title:
            story.append(Paragraph(table.title, h2))
        if not table.rows:
            story.append(Paragraph("Aucune donnée.", cell))
            continue
        body = [[Paragraph(str(h), head) for h in table.headers]]
        for row in table.rows:
            body.append([_cell(v, cell, i in table.align_right) for i, v in enumerate(row)])
        if table.total_row:
            body.append([_cell(v, cell, i in table.align_right, bold_font=True) for i, v in enumerate(table.total_row)])
        t = LongTable(body, repeatRows=1, hAlign="LEFT", colWidths=_col_widths(doc.width, table.headers))
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), PRIMARY),
            ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]
        for r in range(2, len(body), 2):
            style.append(("BACKGROUND", (0, r), (-1, r), ZEBRA))
        if table.total_row:
            style.append(("BACKGROUND", (0, len(body) - 1), (-1, len(body) - 1), colors.HexColor("#DBEAFE")))
        t.setStyle(TableStyle(style))
        story.append(t)

    generated = f"Généré le {format_date(datetime.now())} par SYSGEST-SCOL"

    def _footer(canvas, document):
        canvas.saveState()
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(document.leftMargin, 9 * mm, generated)
        canvas.drawRightString(pagesize[0] - document.rightMargin, 9 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return output_path


def _cell(value: object, style: ParagraphStyle, right: bool, bold_font: bool = False) -> Paragraph:
    text = "" if value is None else str(value)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if bold_font:
        text = f"<b>{text}</b>"
    if right:
        return Paragraph(text, ParagraphStyle("r", parent=style, alignment=2))
    return Paragraph(text, style)


def _col_widths(total: float, headers: Sequence[str]) -> list[float]:
    weights = [max(len(str(h)), 6) for h in headers]
    scale = total / sum(weights)
    return [w * scale for w in weights]
