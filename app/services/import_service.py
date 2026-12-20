"""Import des élèves depuis Excel (.xlsx) ou CSV.

Processus : lecture → validation → détection des doublons → prévisualisation → import.
Les élèves déjà présents (même matricule) ne sont JAMAIS modifiés : ils sont ignorés.
Les doublons probables (même nom, prénom et date de naissance qu'un élève existant ou qu'une
autre ligne du fichier) ne sont importés que sur demande explicite.
L'import est atomique : en cas d'erreur inattendue, rien n'est enregistré.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import func, select

from app.config.constants import AUDIT_IMPORT
from app.database.database import Database
from app.exceptions import AppError, ValidationError
from app.models import SchoolClass, SchoolYear, Student
from app.services.audit_service import log_action
from app.services.enrollment_service import enroll_student
from app.services.permissions import PERM_IMPORT, CurrentUser, require_permission
from app.services.student_service import DuplicateIndex, StudentData, _apply, validate_student_data

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".xlsx", ".xlsm", ".csv"}

# Champ interne → en-têtes acceptés (normalisés : minuscules, sans accents, « _ »).
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "matricule": ("matricule", "mat", "numero_matricule", "n_matricule", "id_eleve"),
    "last_name": ("nom", "nom_eleve", "nom_de_famille", "last_name"),
    "first_name": ("prenom", "prenoms", "first_name"),
    "gender": ("sexe", "genre", "gender"),
    "birth_date": ("date_naissance", "date_de_naissance", "ne_le", "naissance", "birth_date"),
    "birth_place": ("lieu_naissance", "lieu_de_naissance", "birth_place"),
    "phone": ("telephone", "tel", "phone", "contact", "telephone_eleve"),
    "address": ("adresse", "address", "quartier"),
    "guardian_name": ("parent", "tuteur", "nom_parent", "parent_tuteur", "nom_du_parent", "guardian_name"),
    "guardian_phone": ("telephone_parent", "tel_parent", "contact_parent", "telephone_tuteur", "guardian_phone"),
    "guardian_address": ("adresse_parent", "adresse_tuteur", "adresse_du_parent", "guardian_address"),
    "class_name": ("classe", "class", "class_name"),
}
REQUIRED_FIELDS = ("matricule", "last_name", "first_name")
FIELD_LABELS = {
    "matricule": "matricule", "last_name": "nom", "first_name": "prenom", "gender": "sexe",
    "birth_date": "date_naissance", "birth_place": "lieu_naissance", "phone": "telephone",
    "address": "adresse", "guardian_name": "parent", "guardian_phone": "telephone_parent",
    "guardian_address": "adresse_parent", "class_name": "classe",
}
TEMPLATE_HEADERS = ("matricule", "nom", "prenom", "sexe", "date_naissance", "lieu_naissance",
                    "telephone", "adresse", "parent", "telephone_parent", "adresse_parent", "classe")

STATUS_NEW = "new"
STATUS_EXISTING = "existing"
STATUS_ERROR = "error"
STATUS_DUPLICATE = "duplicate"


def normalize_header(header: object) -> str:
    text = unicodedata.normalize("NFKD", str(header)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


@dataclass
class ImportRow:
    line: int
    raw: dict[str, object]
    status: str
    errors: list[str] = field(default_factory=list)
    data: StudentData | None = None
    class_name: str | None = None
    class_id: int | None = None
    similar_to: list[str] = field(default_factory=list)

    @property
    def display_name(self) -> str:
        last = self.raw.get("last_name") or ""
        first = self.raw.get("first_name") or ""
        return f"{str(last).upper()} {first}".strip()


@dataclass
class ImportPreview:
    file_path: Path
    rows: list[ImportRow]
    recognized_columns: dict[str, str]
    ignored_columns: list[str]

    @property
    def total(self) -> int:
        return len(self.rows)

    @property
    def new_rows(self) -> list[ImportRow]:
        return [r for r in self.rows if r.status == STATUS_NEW]

    @property
    def existing_rows(self) -> list[ImportRow]:
        return [r for r in self.rows if r.status == STATUS_EXISTING]

    @property
    def error_rows(self) -> list[ImportRow]:
        return [r for r in self.rows if r.status == STATUS_ERROR]

    @property
    def duplicate_rows(self) -> list[ImportRow]:
        return [r for r in self.rows if r.status == STATUS_DUPLICATE]

    def summary(self) -> str:
        return (
            f"{self.total} lignes trouvées : {len(self.new_rows)} nouvelles, "
            f"{len(self.duplicate_rows)} doublons probables, "
            f"{len(self.existing_rows)} déjà existantes, {len(self.error_rows)} erreurs."
        )


@dataclass
class ImportResult:
    created: int
    enrolled: int
    skipped_existing: int
    skipped_errors: int
    warnings: list[str] = field(default_factory=list)
    skipped_duplicates: int = 0


def _cell(value: object) -> object:
    """Normalise une cellule pandas : NaN → None, 1234.0 → '1234'."""
    import pandas as pd

    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, str):
        return value.strip() or None
    return value


class ImportService:
    def __init__(self, database: Database) -> None:
        self._db = database

    # ------------------------------------------------------------ lecture
    def read_file(self, path: Path):
        import pandas as pd  # chargé à la demande (démarrage plus rapide)

        path = Path(path)
        if not path.exists():
            raise ValidationError(f"Le fichier « {path} » est introuvable.")
        suffix = path.suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            raise ValidationError("Format non pris en charge : utilisez un fichier .xlsx ou .csv.")
        try:
            if suffix == ".csv":
                raw = path.read_bytes()
                try:
                    text, encoding = raw.decode("utf-8-sig"), "utf-8-sig"
                except UnicodeDecodeError:
                    text, encoding = raw.decode("cp1252", errors="replace"), "cp1252"
                first_line = next((line for line in text.splitlines() if line.strip()), "")
                if not first_line:
                    raise ValidationError("Le fichier est vide.")
                # Séparateur le plus fréquent dans l'en-tête (Excel FR utilise « ; »).
                delimiter = max((";", ",", "\t"), key=first_line.count)
                frame = pd.read_csv(path, sep=delimiter, dtype=str, encoding=encoding,
                                    skip_blank_lines=True, encoding_errors="replace")
            else:
                frame = pd.read_excel(path, dtype=object, engine="openpyxl")
        except pd.errors.EmptyDataError as exc:
            raise ValidationError("Le fichier est vide.") from exc
        except AppError:
            raise
        except Exception as exc:
            logger.exception("Lecture impossible : %s", path)
            raise ValidationError(f"Impossible de lire le fichier : {exc}") from exc
        return frame.dropna(how="all")

    # ------------------------------------------------------------ prévisualisation
    def preview(self, path: Path) -> ImportPreview:
        frame = self.read_file(path)
        if frame.empty:
            raise ValidationError("Le fichier est vide : aucune ligne d'élève trouvée.")

        mapping: dict[str, str] = {}
        ignored: list[str] = []
        for column in frame.columns:
            normalized = normalize_header(column)
            target = next((f for f, aliases in COLUMN_ALIASES.items() if normalized in aliases), None)
            if target and target not in mapping:
                mapping[target] = str(column)
            else:
                ignored.append(str(column))
        missing = [FIELD_LABELS[f] for f in REQUIRED_FIELDS if f not in mapping]
        if missing:
            raise ValidationError(
                "Colonnes obligatoires manquantes : " + ", ".join(missing)
                + ". Colonnes attendues : " + ", ".join(TEMPLATE_HEADERS) + "."
            )

        with self._db.session_scope() as session:
            existing = {m.upper() for m in session.scalars(select(Student.matricule))}
            classes = {c.name.lower(): (c.id, c.name, c.is_active) for c in session.scalars(select(SchoolClass))}
            known = DuplicateIndex.from_database(session)
        in_file = DuplicateIndex()

        rows: list[ImportRow] = []
        seen: dict[str, int] = {}
        # Numéro de l'élève dans le fichier : le premier élève porte le n° 1 (l'en-tête n'est pas compté).
        for line, (_index, record) in enumerate(frame.iterrows(), start=1):
            raw = {f: _cell(record[col]) for f, col in mapping.items()}
            row = ImportRow(line=line, raw=raw, status=STATUS_NEW)
            try:
                row.data = validate_student_data(
                    StudentData(**{k: v for k, v in raw.items() if k != "class_name"})
                )
            except ValidationError as exc:
                row.errors.append(str(exc))

            class_value = raw.get("class_name")
            if class_value:
                found = classes.get(str(class_value).strip().lower())
                if found is None:
                    row.errors.append(f"Classe « {class_value} » inconnue.")
                elif not found[2]:
                    row.errors.append(f"La classe « {found[1]} » est désactivée.")
                else:
                    row.class_id, row.class_name = found[0], found[1]

            if row.data is not None:
                key = row.data.matricule.upper()
                if key in seen:
                    row.errors.append(f"Matricule en double dans le fichier (déjà utilisé par l'élève n° {seen[key]}).")
                else:
                    seen[key] = line
                if not row.errors and key in existing:
                    row.status = STATUS_EXISTING
                elif not row.errors:
                    d = row.data
                    row.similar_to = [c.describe() for c in known.match(d.last_name, d.first_name, d.birth_date)]
                    row.similar_to += in_file.match(d.last_name, d.first_name, d.birth_date)
                    if row.similar_to:
                        row.status = STATUS_DUPLICATE
                    in_file.add(d.last_name, d.first_name, d.birth_date, f"élève n° {line} du fichier")
            if row.errors:
                row.status = STATUS_ERROR
            rows.append(row)

        return ImportPreview(file_path=Path(path), rows=rows, recognized_columns=mapping, ignored_columns=ignored)

    # ------------------------------------------------------------ import
    def execute(self, actor: CurrentUser, preview: ImportPreview, year_id: int | None = None,
                include_duplicates: bool = False) -> ImportResult:
        """``include_duplicates`` : importer aussi les doublons probables (après vérification)."""
        require_permission(actor, PERM_IMPORT)
        to_import = [r for r in preview.rows
                     if r.status == STATUS_NEW or (include_duplicates and r.status == STATUS_DUPLICATE)]
        if not to_import:
            raise ValidationError("Aucune nouvelle ligne valide à importer.")
        result = ImportResult(0, 0, len(preview.existing_rows), len(preview.error_rows),
                              skipped_duplicates=0 if include_duplicates else len(preview.duplicate_rows))
        with self._db.session_scope() as session:
            year = session.get(SchoolYear, year_id) if year_id else None
            for row in to_import:
                assert row.data is not None
                # Revérification : un élève a pu être créé depuis la prévisualisation.
                duplicate = session.scalar(
                    select(Student.id).where(func.upper(Student.matricule) == row.data.matricule.upper())
                )
                if duplicate:
                    result.skipped_existing += 1
                    continue
                student = Student(is_active=True)
                _apply(student, row.data)
                session.add(student)
                session.flush()
                result.created += 1
                if year is not None and row.class_id:
                    try:
                        # enroll_student vérifie tout avant d'écrire : un refus ne laisse aucune trace.
                        enroll_student(session, actor, student.id, row.class_id, year.id)
                        result.enrolled += 1
                    except AppError as exc:
                        result.warnings.append(f"Élève n° {row.line} : créé mais non inscrit — {exc}")
            log_action(
                session, actor, AUDIT_IMPORT,
                f"Import de « {preview.file_path.name} » : {result.created} créés, {result.enrolled} inscrits, "
                f"{result.skipped_existing} existants ignorés, {result.skipped_duplicates} doublons probables "
                f"ignorés, {result.skipped_errors} lignes en erreur.",
            )
        return result

    # ------------------------------------------------------------ modèle
    @staticmethod
    def write_template(path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        wb = Workbook()
        ws = wb.active
        ws.title = "Eleves"
        ws.append(TEMPLATE_HEADERS)
        ws.append(("ELV-2026-0001", "DOE", "Jean", "M", "14/05/2018", "Lomé", "90000000",
                   "Bè, Lomé", "Paul DOE", "91000000", "Bè, Lomé", "CP2"))
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1E3A8A")
        for column in ws.columns:
            ws.column_dimensions[column[0].column_letter].width = 18
        wb.save(path)
        return path
