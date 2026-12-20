"""Exports Excel / CSV / PDF (élèves, paiements, impayés, historique, rapports)."""

from __future__ import annotations

import csv
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select

from app.config.constants import AUDIT_EXPORT, GENDER_LABELS, PAYMENT_STATUSES
from app.config.settings import Settings
from app.database.database import Database
from app.exceptions import BusinessRuleError, NotFoundError, ValidationError
from app.models import Enrollment, SchoolClass, SchoolYear, Student
from app.services.audit_service import log_action
from app.services.payment_service import PaymentService
from app.services.pdf.table_pdf import PdfTable, render_tables_pdf
from app.services.pdf.timetable_pdf import render_timetable
from app.services.permissions import PERM_EXPORT, CurrentUser, require_permission
from app.services.report_service import ReportResult, ReportService
from app.services.school_service import SchoolService
from app.services.settings_service import SettingsService
from app.utils.formatters import format_date, format_money, safe_filename

logger = logging.getLogger(__name__)

FORMATS = ("xlsx", "csv", "pdf")
MONEY = "money"
DATE = "date"


@dataclass(frozen=True)
class Column:
    title: str
    kind: str = "text"


@dataclass
class Sheet:
    name: str
    columns: Sequence[Column]
    rows: list[list[object]]


def _slug(label: str) -> str:
    return label.replace("-", "_").replace(" ", "_")


def _pdf_value(value: object, kind: str) -> str:
    if value is None:
        return ""
    if kind == MONEY:
        return format_money(int(value), sep=" ")
    if kind == DATE and isinstance(value, (date, datetime)):
        return format_date(value)
    return str(value)


def write_xlsx(path: Path, sheets: Sequence[Sheet], title: str | None = None,
               summary: Sequence[tuple[str, str]] = ()) -> Path:
    wb = Workbook()
    wb.remove(wb.active)
    for sheet in sheets:
        ws = wb.create_sheet(sheet.name[:31])
        start = 1
        if title:
            ws.cell(row=1, column=1, value=title).font = Font(bold=True, size=13, color="1E3A8A")
            start = 3
        for label, value in summary:  # résumé (totaux, statistiques) au-dessus du tableau
            ws.cell(row=start, column=1, value=label).font = Font(bold=True)
            ws.cell(row=start, column=2, value=value)
            start += 1
        if summary:
            start += 1
        for col, column in enumerate(sheet.columns, start=1):
            cell = ws.cell(row=start, column=col, value=column.title)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1E3A8A")
            cell.alignment = Alignment(vertical="center")
        for r, row in enumerate(sheet.rows, start=start + 1):
            for c, (value, column) in enumerate(zip(row, sheet.columns), start=1):
                if isinstance(value, datetime):
                    value = value.replace(microsecond=0)
                cell = ws.cell(row=r, column=c, value=value)
                if column.kind == MONEY:
                    cell.number_format = "#,##0"
                elif column.kind == DATE:
                    cell.number_format = "DD/MM/YYYY HH:MM" if isinstance(value, datetime) else "DD/MM/YYYY"
        ws.freeze_panes = ws.cell(row=start + 1, column=1)
        for c, column in enumerate(sheet.columns, start=1):
            values = [column.title] + [str(row[c - 1]) for row in sheet.rows[:300] if row[c - 1] is not None]
            ws.column_dimensions[get_column_letter(c)].width = min(max(len(v) for v in values) + 3, 45)
    wb.save(path)
    return path


def write_csv(path: Path, sheet: Sheet) -> Path:
    # Point-virgule + UTF-8 BOM : ouverture directe dans Excel en français.
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow([c.title for c in sheet.columns])
        for row in sheet.rows:
            writer.writerow([
                format_date(v) if isinstance(v, (date, datetime)) else ("" if v is None else v)
                for v in row
            ])
    return path


class ExportService:
    def __init__(
        self, database: Database, settings: Settings, school: SchoolService,
        payments: PaymentService, reports: ReportService, app_settings: SettingsService,
    ) -> None:
        self._db = database
        self._settings = settings
        self._school = school
        self._payments = payments
        self._reports = reports
        self._app_settings = app_settings

    # ------------------------------------------------------------ exports métier
    def export_students(self, actor: CurrentUser, year_id: int, fmt: str = "xlsx",
                        output: Path | None = None) -> Path:
        year = self._year_label(year_id)
        rows = self._reports.balances(year_id)
        sheet = Sheet("Eleves", [
            Column("Matricule"), Column("Nom"), Column("Prénom"), Column("Sexe"),
            Column("Date de naissance", DATE), Column("Lieu de naissance"), Column("Téléphone"),
            Column("Adresse"), Column("Parent / Tuteur"), Column("Téléphone parent"), Column("Adresse parent"),
            Column("Classe"), Column("Montant dû", MONEY), Column("Payé", MONEY), Column("Reste", MONEY),
            Column("Statut"),
        ], [[
            r.matricule, r.last_name, r.first_name, GENDER_LABELS.get(r.gender or "", ""), r.birth_date,
            r.birth_place, r.phone, r.address, r.guardian_name, r.guardian_phone, r.guardian_address,
            r.class_name, r.due, r.paid, r.remaining, r.status,
        ] for r in rows])
        return self._write(actor, f"eleves_{_slug(year)}", fmt, sheet, f"Liste des élèves — {year}", output,
                           landscape=True)

    def export_student_list(self, actor: CurrentUser, student_ids: Sequence[int], fmt: str = "xlsx",
                            title: str = "Liste des élèves", output: Path | None = None) -> Path:
        """Exporte les élèves affichés (dans l'ordre de l'écran), qu'ils soient inscrits ou non."""
        if not student_ids:
            raise ValidationError("Aucun élève à exporter.")
        with self._db.session_scope() as session:
            year_id = session.scalar(select(SchoolYear.id).where(SchoolYear.is_active.is_(True)))
            students = {s.id: s for s in session.scalars(select(Student).where(Student.id.in_(student_ids)))}
            classes = dict(session.execute(
                select(Enrollment.student_id, SchoolClass.name)
                .join(SchoolClass, SchoolClass.id == Enrollment.class_id)
                .where(Enrollment.school_year_id == year_id, Enrollment.student_id.in_(student_ids))
            ).all()) if year_id else {}
            rows = [[
                s.matricule, s.last_name.upper(), s.first_name, GENDER_LABELS.get(s.gender or "", ""),
                s.birth_date, s.birth_place, s.phone, s.address, s.guardian_name, s.guardian_phone,
                s.guardian_address, classes.get(s.id, "Non inscrit"), "Actif" if s.is_active else "Désactivé",
            ] for s in (students[i] for i in student_ids if i in students)]
        sheet = Sheet("Eleves", [
            Column("Matricule"), Column("Nom"), Column("Prénom"), Column("Sexe"),
            Column("Date de naissance", DATE), Column("Lieu de naissance"), Column("Téléphone"),
            Column("Adresse"), Column("Parent / Tuteur"), Column("Téléphone parent"), Column("Adresse parent"),
            Column("Classe (année active)"), Column("Statut"),
        ], rows)
        return self._write(actor, "eleves", fmt, sheet, title, output, landscape=True)

    def export_table(self, actor: CurrentUser, basename: str, title: str,
                     columns: Sequence[tuple[str, str]], rows: list[list[object]], fmt: str = "xlsx",
                     output: Path | None = None, landscape: bool = False, subfolder: str | None = None,
                     summary: Sequence[tuple[str, str]] = ()) -> Path:
        """Export générique d'un tableau : ``columns`` = [(titre, "text" | "money" | "date")]."""
        sheet = Sheet(_slug(title)[:31] or "Export", [Column(t, k) for t, k in columns], rows)
        if output is None and subfolder:
            output = self._settings.exports_dir / subfolder / f"{basename}_{datetime.now():%Y-%m-%d_%H-%M-%S}.{fmt}"
        return self._write(actor, basename, fmt, sheet, title, output, landscape=landscape, summary=summary)

    def export_timetable(self, actor: CurrentUser, slots: Sequence, title: str, subtitle: str, name: str,
                         fmt: str = "pdf", show: str = "teacher") -> Path:
        """Emploi du temps : grille PDF (jours × horaires) ou liste Excel / CSV."""
        if not slots:
            raise ValidationError("Aucun cours à exporter.")
        if fmt != "pdf":
            rows = [[s.weekday_label, s.hours, s.subject_name, s.class_name, s.teacher_name or "", s.room or ""]
                    for s in slots]
            return self.export_table(actor, f"edt_{safe_filename(name)}", title,
                                     (("Jour", "text"), ("Horaire", "text"), ("Matière", "text"), ("Classe", "text"),
                                      ("Enseignant", "text"), ("Salle", "text")), rows, fmt,
                                     subfolder="emplois_du_temps")
        require_permission(actor, PERM_EXPORT)
        path = (self._settings.exports_dir / "emplois_du_temps"
                / f"edt_{safe_filename(name)}_{datetime.now():%Y-%m-%d_%H-%M-%S}.pdf")
        try:
            render_timetable(path, title, subtitle, self._school_name(), slots, show=show)
        except PermissionError as exc:
            raise BusinessRuleError(f"Impossible d'écrire « {path.name} » : fermez le fichier s'il est ouvert.") from exc
        self._audit(actor, f"{title} (PDF) → {path.name}")
        return path

    def export_enrollments(self, actor: CurrentUser, year_id: int, fmt: str = "xlsx",
                           output: Path | None = None) -> Path:
        """Toutes les inscriptions de l'année (y compris abandons et transferts)."""
        from app.config.constants import ENROLLMENT_STATUS_LABELS

        year = self._year_label(year_id)
        with self._db.session_scope() as session:
            rows = session.execute(
                select(Student.matricule, Student.last_name, Student.first_name, SchoolClass.name,
                       Enrollment.enrollment_date, Enrollment.status)
                .join(Student, Student.id == Enrollment.student_id)
                .join(SchoolClass, SchoolClass.id == Enrollment.class_id)
                .where(Enrollment.school_year_id == year_id)
                .order_by(SchoolClass.name, Student.last_name, Student.first_name)).all()
        sheet = Sheet("Inscriptions", [Column("Matricule"), Column("Nom"), Column("Prénom"), Column("Classe"),
                                       Column("Date d'inscription", DATE), Column("Statut")],
                      [[m, last.upper(), first, klass, when, ENROLLMENT_STATUS_LABELS.get(status, status)]
                       for m, last, first, klass, when, status in rows])
        return self._write(actor, f"inscriptions_{_slug(year)}", fmt, sheet, f"Inscriptions — {year}", output)

    def export_payments(self, actor: CurrentUser, year_id: int, fmt: str = "xlsx",
                        output: Path | None = None) -> Path:
        year = self._year_label(year_id)
        rows = self._payments.list_payments(year_id=year_id, include_cancelled=False)
        rows.sort(key=lambda p: (p.payment_date, p.id))
        sheet = Sheet("Paiements", [
            Column("Date", DATE), Column("N° reçu"), Column("Matricule"), Column("Élève"), Column("Classe"),
            Column("Montant", MONEY), Column("Mode"), Column("Payeur"), Column("Téléphone payeur"),
            Column("Référence"), Column("Agent"),
        ], [[
            p.payment_date, p.receipt_number, p.matricule, p.student_name, p.class_name, p.amount,
            p.payment_method, p.payer_name, p.payer_phone, p.reference, p.recorded_by,
        ] for p in rows])
        total = sum(p.amount for p in rows)
        return self._write(actor, f"paiements_{_slug(year)}", fmt, sheet, f"Paiements — {year}", output,
                           landscape=True, summary=[("Nombre de paiements", str(len(rows))),
                                                    ("Total encaissé", format_money(total, sep=" "))])

    def export_unpaid(self, actor: CurrentUser, year_id: int, fmt: str = "xlsx",
                      class_id: int | None = None, output: Path | None = None) -> Path:
        year = self._year_label(year_id)
        rows = self._reports.unpaid(year_id, class_id=class_id)
        sheet = Sheet("Impayes", [
            Column("Matricule"), Column("Élève"), Column("Classe"), Column("Montant dû", MONEY),
            Column("Payé", MONEY), Column("Reste", MONEY), Column("Statut"), Column("Parent / Tuteur"),
            Column("Téléphone parent"),
        ], [[
            r.matricule, r.student_name, r.class_name, r.due, r.paid, r.remaining, r.status,
            r.guardian_name, r.guardian_phone,
        ] for r in rows])
        summary = [("Élèves concernés", str(len(rows))),
                   ("Total restant dû", format_money(sum(r.remaining for r in rows), sep=" "))]
        return self._write(actor, f"impayes_{_slug(year)}", fmt, sheet, f"Impayés — {year}", output,
                           landscape=True, summary=summary)

    def export_history(self, actor: CurrentUser, year_id: int, fmt: str = "xlsx",
                       output: Path | None = None) -> Path:
        year = self._year_label(year_id)
        rows = self._payments.list_payments(year_id=year_id, include_cancelled=True)
        rows.sort(key=lambda p: (p.payment_date, p.id))
        sheet = Sheet("Historique", [
            Column("Date paiement", DATE), Column("Saisi le", DATE), Column("N° reçu"), Column("Élève"),
            Column("Classe"), Column("Montant", MONEY), Column("Mode"), Column("Payeur"), Column("Agent"),
            Column("Statut"), Column("Annulé le", DATE), Column("Annulé par"), Column("Motif d'annulation"),
        ], [[
            p.payment_date, p.created_at, p.receipt_number, p.student_name, p.class_name, p.amount,
            p.payment_method, p.payer_name, p.recorded_by, "Annulé" if p.is_cancelled else "Valide",
            p.cancelled_at, p.cancelled_by, p.cancel_reason,
        ] for p in rows])
        return self._write(actor, f"historique_{_slug(year)}", fmt, sheet,
                           f"Historique des paiements — {year}", output, landscape=True)

    def export_report(self, actor: CurrentUser, report: ReportResult, fmt: str = "xlsx",
                      output: Path | None = None) -> Path:
        require_permission(actor, PERM_EXPORT)
        if fmt not in FORMATS:
            raise ValidationError("Format d'export inconnu.")
        name = f"rapport_{_slug(report.year_label)}"
        if report.class_name:
            name += f"_{safe_filename(report.class_name)}"
        if report.student_name:
            name += f"_{safe_filename(report.student_name)}"
        path = output or self._settings.exports_dir / f"{name}_{datetime.now():%Y-%m-%d_%H-%M-%S}.{fmt}"
        summary = self._report_summary(report)
        by_student = Sheet("Par eleve", [Column("Matricule"), Column("Élève"), Column("Classe"), Column("Dû", MONEY),
                                         Column("Payé", MONEY), Column("Reste", MONEY), Column("Statut")],
                           [[b.matricule, b.student_name, b.class_name, b.due, b.paid, b.remaining, b.status]
                            for b in report.by_student])
        sheets = [
            Sheet("Synthese", [Column("Indicateur"), Column("Valeur")], [list(s) for s in summary]),
            Sheet("Par mode", [Column("Mode"), Column("Nombre"), Column("Montant", MONEY)],
                  [list(r) for r in report.by_method]),
            Sheet("Par classe", [Column("Classe"), Column("Nombre"), Column("Montant", MONEY)],
                  [list(r) for r in report.by_class]),
            Sheet("Par mois", [Column("Mois"), Column("Nombre"), Column("Montant", MONEY)],
                  [list(r) for r in report.by_month]),
            Sheet("Impayes", [Column("Matricule"), Column("Élève"), Column("Classe"), Column("Dû", MONEY),
                              Column("Payé", MONEY), Column("Reste", MONEY), Column("Téléphone parent")],
                  [[b.matricule, b.student_name, b.class_name, b.due, b.paid, b.remaining, b.guardian_phone]
                   for b in report.unpaid]),
            by_student,
        ]
        try:
            self._settings.exports_dir.mkdir(parents=True, exist_ok=True)
            if fmt == "xlsx":
                write_xlsx(path, sheets)
            elif fmt == "csv":  # un seul tableau en CSV : la situation par élève
                write_csv(path, by_student)
            else:
                tables = [
                    PdfTable({"Impayes": "Liste des impayés", "Par eleve": "Situation par élève"}.get(s.name, s.name),
                             [c.title for c in s.columns],
                             [[_pdf_value(v, c.kind) for v, c in zip(row, s.columns)] for row in s.rows],
                             align_right={i for i, c in enumerate(s.columns) if c.kind == MONEY or c.title == "Nombre"})
                    for s in sheets[1:]
                ]
                render_tables_pdf(path, "Rapport de scolarité", self._report_subtitle(report), tables,
                                  summary=summary, school_name=self._school_name())
        except PermissionError as exc:
            raise BusinessRuleError(f"Impossible d'écrire « {path.name} » : fermez le fichier s'il est ouvert.") from exc
        self._audit(actor, f"Rapport {report.year_label} ({fmt.upper()}) → {path.name}")
        return path

    # ------------------------------------------------------------ outils
    @staticmethod
    def _report_summary(report: ReportResult) -> list[tuple[str, str]]:
        m = lambda v: format_money(v, sep=" ")  # noqa: E731
        lines = [
            ("Total des frais attendus", m(report.total_due)),
            ("Total encaissé (période)", m(report.total_collected)),
            ("Nombre de paiements", str(report.payments_count)),
            ("Nombre de payeurs", str(report.payers_count)),
            ("Total payé (cumul)", m(report.total_paid)),
            ("Total restant", m(report.total_remaining)),
        ]
        lines += [(f"Élèves — {s}", str(report.status_counts.get(s, 0))) for s in PAYMENT_STATUSES]
        return lines

    @staticmethod
    def _report_subtitle(report: ReportResult) -> str:
        f = report.filters
        parts = [f"Année {report.year_label}", f"Classe : {report.class_name or 'toutes'}"]
        if report.student_name:
            parts.append(f"Élève : {report.student_name}")
        if f.date_from or f.date_to:
            parts.append(f"Période : {format_date(f.date_from) or '…'} → {format_date(f.date_to) or '…'}")
        if f.status:
            parts.append(f"Statut : {f.status}")
        if f.payment_method:
            parts.append(f"Mode : {f.payment_method}")
        return " · ".join(parts)

    def _year_label(self, year_id: int) -> str:
        if not year_id:
            raise ValidationError("Sélectionnez une année scolaire.")
        try:
            return self._school.get_year(year_id).label
        except NotFoundError:
            raise ValidationError("Année scolaire introuvable.") from None

    def _school_name(self) -> str:
        return self._app_settings.school_info().name

    def _write(self, actor: CurrentUser, basename: str, fmt: str, sheet: Sheet, title: str,
               output: Path | None, landscape: bool = False,
               summary: Sequence[tuple[str, str]] = ()) -> Path:
        require_permission(actor, PERM_EXPORT)
        if fmt not in FORMATS:
            raise ValidationError("Format d'export inconnu.")
        # Date et heure dans le nom : un nouvel export n'écrase jamais le précédent.
        path = output or self._settings.exports_dir / f"{basename}_{datetime.now():%Y-%m-%d_%H-%M-%S}.{fmt}"
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if fmt == "xlsx":
                write_xlsx(path, [sheet], title=title, summary=summary)
            elif fmt == "csv":
                write_csv(path, sheet)
            else:
                table = PdfTable(
                    None, [c.title for c in sheet.columns],
                    [[_pdf_value(v, c.kind) for v, c in zip(row, sheet.columns)] for row in sheet.rows],
                    align_right={i for i, c in enumerate(sheet.columns) if c.kind == MONEY},
                )
                render_tables_pdf(path, title, f"{len(sheet.rows)} lignes", [table], summary=summary,
                                  school_name=self._school_name(), use_landscape=landscape)
        except PermissionError as exc:
            raise BusinessRuleError(
                f"Impossible d'écrire « {path.name} » : fermez le fichier s'il est ouvert dans Excel."
            ) from exc
        self._audit(actor, f"{title} ({fmt.upper()}, {len(sheet.rows)} lignes) → {path.name}")
        logger.info("Export : %s", path)
        return path

    def _audit(self, actor: CurrentUser, description: str) -> None:
        with self._db.session_scope() as session:
            log_action(session, actor, AUDIT_EXPORT, description)
