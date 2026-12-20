"""Emploi du temps imprimable : grille jours × horaires (A4 paysage)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, time
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.config.constants import WEEKDAYS
from app.services.pdf.fonts import pdf_fonts
from app.utils.formatters import format_date

PRIMARY = colors.HexColor("#1E3A8A")
BORDER = colors.HexColor("#CBD5E1")
MUTED = colors.HexColor("#475569")
# Couleurs pastel des matières (lisibles en impression noir et blanc).
SUBJECT_COLORS = ("#DBEAFE", "#DCFCE7", "#FEF3C7", "#FCE7F3", "#E0E7FF", "#CCFBF1", "#FFE4E6", "#ECFCCB",
                  "#F3E8FF", "#FFEDD5", "#E0F2FE", "#F1F5F9")


def room_label(room: str | None) -> str | None:
    """« 2 » → « Salle 2 » ; « Salle 2 », « Labo » restent tels quels."""
    if not room:
        return None
    return f"Salle {room}" if room.strip()[:1].isdigit() else room


def subject_color(name: str) -> str:
    return SUBJECT_COLORS[sum(map(ord, name)) % len(SUBJECT_COLORS)]


def time_bounds(slots: Sequence) -> list[tuple[time, time]]:
    """Intervalles horaires successifs couvrant tous les créneaux (lignes de la grille)."""
    points = sorted({s.start_time for s in slots} | {s.end_time for s in slots})
    return list(zip(points, points[1:]))


def render_timetable(output_path: Path, title: str, subtitle: str, school_name: str, slots: Sequence,
                     show: str = "teacher") -> Path:
    """``show`` : information secondaire de chaque cours (« teacher » ou « class »)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    regular, bold = pdf_fonts()
    page = landscape(A4)
    doc = SimpleDocTemplate(str(output_path), pagesize=page, leftMargin=10 * mm, rightMargin=10 * mm,
                            topMargin=10 * mm, bottomMargin=12 * mm, title=title, author=school_name)
    small = ParagraphStyle("s", fontName=regular, fontSize=8.5, textColor=MUTED)
    title_style = ParagraphStyle("t", fontName=bold, fontSize=15, leading=18, textColor=PRIMARY)
    head = ParagraphStyle("h", fontName=bold, fontSize=9, textColor=colors.white, alignment=1)
    cell = ParagraphStyle("c", fontName=regular, fontSize=7.5, leading=9, alignment=1)
    hour = ParagraphStyle("hr", fontName=bold, fontSize=8, alignment=1)

    story = [Paragraph(school_name.upper(), small), Paragraph(title, title_style), Paragraph(subtitle, small),
             Spacer(1, 4 * mm)]
    days = [d for d in WEEKDAYS if d <= 5 or any(s.weekday == d for s in slots)]
    bounds = time_bounds(slots)
    if not bounds:
        story.append(Paragraph("Aucun cours planifié.", small))
    else:
        data = [[Paragraph("Horaire", head)] + [Paragraph(WEEKDAYS[d], head) for d in days]]
        data += [[Paragraph(f"{a:%H:%M}<br/>{b:%H:%M}", hour)] + [""] * len(days) for a, b in bounds]
        style = [("BACKGROUND", (0, 0), (-1, 0), PRIMARY), ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#F1F5F9"))]
        starts = [a for a, _ in bounds]
        ends = [b for _, b in bounds]
        for s in slots:
            if s.weekday not in days:
                continue
            col = days.index(s.weekday) + 1
            first, last = starts.index(s.start_time) + 1, ends.index(s.end_time) + 1
            other = s.teacher_name if show == "teacher" else s.class_name
            lines = [f"<b>{s.subject_name}</b>"] + [v for v in (other, room_label(s.room)) if v]
            data[first][col] = Paragraph("<br/>".join(lines), cell)
            style.append(("BACKGROUND", (col, first), (col, last), colors.HexColor(subject_color(s.subject_name))))
            if last > first:
                style.append(("SPAN", (col, first), (col, last)))
        width = doc.width
        table = Table(data, colWidths=[20 * mm] + [(width - 20 * mm) / len(days)] * len(days), repeatRows=1)
        table.setStyle(TableStyle(style))
        story.append(table)

    generated = f"Édité le {format_date(datetime.now())} — SYSGEST-SCOL"

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont(regular, 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(document.leftMargin, 7 * mm, generated)
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return output_path
