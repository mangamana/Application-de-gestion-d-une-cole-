"""Bulletins : génération PDF (individuelle et par classe), archivage et récapitulatif de classe."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from app.config.constants import AUDIT_REPORT_CARD, GRADE_MAX_SCORE, GRADE_SCALE
from app.config.settings import Settings
from app.database.database import Database
from app.exceptions import BusinessRuleError, ValidationError
from app.models import ReportCard, Term
from app.services.audit_service import log_action
from app.services.grade_service import ClassResults, GradeService, StudentResult, auto_appreciation, format_average
from app.services.pdf.report_card_pdf import CardSubjectLine, ReportCardData, render_report_cards
from app.services.pdf.student_pdf import SchoolHeader
from app.services.permissions import PERM_EXPORT, PERM_REPORT_CARDS, CurrentUser, require_permission
from app.services.settings_service import SettingsService
from app.utils.formatters import safe_filename

logger = logging.getLogger(__name__)

ARCHIVE_FOLDER = "bulletins"


def _safe(text: str) -> str:
    return safe_filename(text, "x")


@dataclass(frozen=True)
class GenerationResult:
    class_pdf: Path
    student_pdfs: dict[int, Path]
    count: int


@dataclass(frozen=True)
class ArchivedCard:
    id: int
    enrollment_id: int
    term_label: str
    average: float | None
    average_on: float
    rank: int | None
    class_size: int | None
    decision: str | None
    pdf_path: Path | None
    generated_at: datetime


class ReportCardService:
    def __init__(self, database: Database, settings: Settings, app_settings: SettingsService,
                 grades: GradeService) -> None:
        self._db = database
        self._settings = settings
        self._app_settings = app_settings
        self._grades = grades

    @property
    def archive_dir(self) -> Path:
        return self._settings.exports_dir / ARCHIVE_FOLDER

    # ------------------------------------------------------------ construction
    def build_cards(self, actor: CurrentUser, class_id: int, year_id: int, term_id: int,
                    enrollment_ids: list[int] | None = None) -> tuple[ClassResults, list[tuple[StudentResult,
                                                                                            ReportCardData]]]:
        results = self._grades.class_results(actor, class_id, year_id, term_id)
        if not results.subjects:
            raise BusinessRuleError(f"Aucune matière n'est attribuée à la classe {results.class_name} "
                                    "(menu « Matières & coefficients »).")
        students = [s for s in results.students if enrollment_ids is None or s.enrollment_id in enrollment_ids]
        if not students:
            raise BusinessRuleError("Aucun élève à traiter.")
        info = self._app_settings.school_info()
        school = SchoolHeader(info.name, info.address, info.phone, info.email, info.logo_path)

        # Moyennes des trimestres précédents (rappel) et moyenne annuelle au dernier trimestre.
        terms = self._grades.list_terms(year_id)
        previous = [t for t in terms if t.number < results.term_number]
        history: dict[int, list[tuple[str, float | None]]] = {s.enrollment_id: [] for s in students}
        for term in previous:
            past = self._grades.class_results(actor, class_id, year_id, term.id)
            averages = {s.enrollment_id: s.average for s in past.students}
            for s in students:
                history[s.enrollment_id].append((term.label, averages.get(s.enrollment_id)))
        is_last = bool(terms) and results.term_number == max(t.number for t in terms)

        cards = []
        for s in students:
            lines = []
            for subject in results.subjects:
                average = s.subject_averages.get(subject.class_subject_id)
                stats = results.subject_stats[subject.class_subject_id]
                rank = s.subject_ranks.get(subject.class_subject_id)
                lines.append(CardSubjectLine(
                    subject=subject.subject_name,
                    # Déjà écrit en tête du bulletin : répété seulement s'il est différent.
                    teacher=None if subject.teacher_name == results.head_teacher else subject.teacher_name,
                    coefficient=subject.coefficient,
                    average=average, points=round(average * subject.coefficient, 2) if average is not None else None,
                    class_average=stats[0], minimum=stats[1], maximum=stats[2],
                    rank=(f"{rank[0]}{'er' if rank[0] == 1 else 'e'}" if rank else "—"),
                    appreciation=s.subject_appreciations.get(subject.class_subject_id) or auto_appreciation(average),
                ))
            past = history[s.enrollment_id]
            annual = (self._grades.annual_average([avg for _, avg in past] + [s.average])
                      if is_last and past else None)
            cards.append((s, ReportCardData(
                school=school, year_label=results.year_label, term_label=results.term_label,
                class_name=results.class_name, class_size=len(results.students), head_teacher=results.head_teacher,
                student_name=s.student_name, matricule=s.matricule, birth_date=s.birth_date, lines=lines,
                total_coefficients=s.total_coefficients, total_points=s.total_points, average=s.average,
                rank=s.rank_label, class_average=results.class_average, best_average=results.best_average,
                worst_average=results.worst_average, previous_terms=past, annual_average=annual,
                appreciation=s.appreciation or auto_appreciation(s.average), decision=s.decision,
            )))
        return results, cards

    # ------------------------------------------------------------ génération et archivage
    def generate(self, actor: CurrentUser, class_id: int, year_id: int, term_id: int,
                 enrollment_ids: list[int] | None = None) -> GenerationResult:
        """Génère les bulletins (un PDF par élève + un PDF de classe pour l'impression) et les archive."""
        require_permission(actor, PERM_REPORT_CARDS)
        results, cards = self.build_cards(actor, class_id, year_id, term_id, enrollment_ids)
        folder = (self.archive_dir / _safe(results.year_label) / _safe(results.term_label)
                  / _safe(results.class_name))
        student_pdfs: dict[int, Path] = {}
        try:
            for student, data in cards:
                path = folder / f"bulletin_{_safe(student.matricule)}.pdf"
                render_report_cards([data], path)
                student_pdfs[student.enrollment_id] = path
            suffix = "" if enrollment_ids is None else f"_{datetime.now():%H-%M-%S}"
            class_pdf = folder / f"bulletins_{_safe(results.class_name)}_{_safe(results.term_label)}{suffix}.pdf"
            render_report_cards([data for _, data in cards], class_pdf)
        except PermissionError as exc:
            raise BusinessRuleError("Impossible d'écrire un bulletin : fermez les PDF ouverts puis réessayez.") from exc

        with self._db.session_scope() as session:
            existing = {c.enrollment_id: c for c in session.scalars(select(ReportCard).where(
                ReportCard.term_id == term_id, ReportCard.enrollment_id.in_(list(student_pdfs))))}
            for student, _ in cards:
                card = existing.get(student.enrollment_id)
                if card is None:
                    card = ReportCard(enrollment_id=student.enrollment_id, term_id=term_id)
                    session.add(card)
                card.average = student.average
                card.average_on = GRADE_MAX_SCORE
                card.rank = student.rank
                card.class_size = len(results.students)
                card.pdf_path = student_pdfs[student.enrollment_id].relative_to(self._settings.exports_dir).as_posix()
                card.generated_at = datetime.now().replace(microsecond=0)
                card.generated_by = actor.id
            log_action(session, actor, AUDIT_REPORT_CARD,
                       f"{len(cards)} bulletin(s) — {results.class_name}, {results.term_label} {results.year_label}.",
                       "term", term_id)
        logger.info("Bulletins générés : %s", class_pdf)
        return GenerationResult(class_pdf, student_pdfs, len(cards))

    def list_archive(self, enrollment_id: int) -> list[ArchivedCard]:
        with self._db.session_scope() as session:
            rows = session.execute(
                select(ReportCard, Term.label).join(Term, Term.id == ReportCard.term_id)
                .where(ReportCard.enrollment_id == enrollment_id).order_by(Term.number))
            return [ArchivedCard(c.id, c.enrollment_id, label, c.average, c.average_on, c.rank, c.class_size,
                                 c.decision, (self._settings.exports_dir / c.pdf_path) if c.pdf_path else None, c.generated_at)
                    for c, label in rows]

    # ------------------------------------------------------------ récapitulatif
    def export_recap(self, actor: CurrentUser, exports, class_id: int, year_id: int, term_id: int,
                     fmt: str = "xlsx") -> Path:
        """Tableau de classe : une ligne par élève, une colonne par matière."""
        require_permission(actor, PERM_EXPORT)
        results = self._grades.class_results(actor, class_id, year_id, term_id)
        if not results.students:
            raise ValidationError("Aucun élève dans cette classe.")
        columns = [("Rang", "text"), ("Matricule", "text"), ("Élève", "text")]
        columns += [(f"{s.subject_name} ({s.coefficient:g})", "text") for s in results.subjects]
        columns += [(f"Moyenne /{GRADE_SCALE}", "text"), ("Appréciation", "text"), ("Décision", "text")]
        rows = [[s.rank_label, s.matricule, s.student_name]
                + [format_average(s.subject_averages.get(sub.class_subject_id)) for sub in results.subjects]
                + [format_average(s.average), s.appreciation or auto_appreciation(s.average), s.decision or ""]
                for s in results.students]
        summary = [("Moyenne de la classe", format_average(results.class_average)),
                   ("Plus forte moyenne", format_average(results.best_average)),
                   ("Plus faible moyenne", format_average(results.worst_average)),
                   ("Élèves classés", str(results.ranked_count))]
        title = f"Résultats {results.class_name} — {results.term_label} {results.year_label}"
        return exports.export_table(actor, f"resultats_{_safe(results.class_name)}_{_safe(results.term_label)}",
                                    title, columns, rows, fmt, landscape=True, summary=summary)
