"""Notes, moyennes, rangs, appréciations et décisions.

Règles de calcul :

* une évaluation regroupe les notes d'une matière (attribution), d'un trimestre, d'un type,
  d'un intitulé, d'une date et d'un barème ; chaque note est ramenée sur 10 ;
* moyenne d'une matière = moyenne des notes ramenées sur 10 ;
* moyenne générale = Σ (moyenne × coefficient) / Σ coefficients, sur les matières notées ;
* rang : classement par moyenne générale décroissante, ex æquo au même rang ;
* toutes les moyennes sont arrondies au centième.

Un enseignant ne saisit que pour ses propres attributions ; un trimestre clôturé est figé.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.config.constants import (
    AUDIT_APPRECIATION_UPDATE,
    AUDIT_GRADE_DELETE,
    AUDIT_GRADE_UPDATE,
    AUDIT_TERM_UPDATE,
    ENROLLMENT_ACTIVE,
    EVALUATION_TYPE_LABELS,
    EVALUATION_TYPES,
    GRADE_MAX_SCORE,
)
from app.database.database import Database
from app.exceptions import BusinessRuleError, NotFoundError, PermissionDeniedError, ValidationError
from app.models import (
    ClassSubject,
    Enrollment,
    Grade,
    ReportCard,
    SchoolClass,
    SchoolYear,
    Student,
    Subject,
    SubjectAppreciation,
    Term,
)
from app.services.audit_service import log_action
from app.services.class_teacher import is_open_year
from app.services.permissions import (
    PERM_GRADES_EDIT,
    PERM_GRADES_VIEW,
    PERM_REPORT_CARDS,
    CurrentUser,
    is_restricted_teacher,
    require_permission,
)
from app.utils.validators import optional_text, parse_date, require_text

APPRECIATION_SCALE: tuple[tuple[float, str], ...] = (
    (8, "Excellent travail"), (7, "Très bon travail"), (6, "Bon travail"), (5, "Travail assez bien"),
    (4, "Travail insuffisant"), (0, "Travail très insuffisant"),
)


def auto_appreciation(average: float | None) -> str:
    if average is None:
        return ""
    return next(text for threshold, text in APPRECIATION_SCALE if average >= threshold)


def format_average(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}".replace(".", ",")


def format_rank(rank: int | None, tied: bool = False) -> str:
    if rank is None:
        return "—"
    suffix = "er" if rank == 1 else "e"
    return f"{rank}{suffix}{' ex' if tied else ''}"


def parse_score(value: object, max_score: float) -> float | None:
    """Note saisie (« 12,5 ») → nombre ; vide → None (pas de note)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        number = float(str(value).replace(",", ".").strip())
    except ValueError:
        raise ValidationError(f"« {value} » n'est pas une note valide.") from None
    if not 0 <= number <= max_score:
        raise ValidationError(f"La note {format_average(number)} doit être comprise entre 0 et {max_score:g}.")
    return round(number, 2)


def rank_values(values: dict[int, float | None]) -> dict[int, tuple[int, bool]]:
    """Rang (avec ex æquo) de chaque clé ayant une valeur."""
    scored = sorted(((v, k) for k, v in values.items() if v is not None), key=lambda item: -item[0])
    counts: dict[float, int] = defaultdict(int)
    for v, _ in scored:
        counts[v] += 1
    ranks: dict[int, tuple[int, bool]] = {}
    position = 0
    previous = None
    current_rank = 0
    for v, k in scored:
        position += 1
        if v != previous:
            current_rank, previous = position, v
        ranks[k] = (current_rank, counts[v] > 1)
    return ranks


# ---------------------------------------------------------------------------- structures
@dataclass(frozen=True)
class TermRow:
    id: int
    number: int
    label: str
    start_date: date | None
    end_date: date | None
    is_closed: bool


@dataclass(frozen=True)
class AssignmentChoice:
    id: int
    class_id: int
    class_name: str
    subject_name: str
    coefficient: float
    teacher_name: str | None

    @property
    def label(self) -> str:
        return f"{self.subject_name} (coef. {self.coefficient:g})"


@dataclass(frozen=True)
class EvaluationKey:
    evaluation_type: str
    label: str
    grade_date: date
    max_score: float


@dataclass(frozen=True)
class EvaluationRow:
    key: EvaluationKey
    count: int
    average: float | None

    @property
    def type_label(self) -> str:
        return EVALUATION_TYPE_LABELS.get(self.key.evaluation_type, self.key.evaluation_type)


@dataclass(frozen=True)
class GradeLine:
    enrollment_id: int
    matricule: str
    student_name: str
    score: float | None


@dataclass(frozen=True)
class SubjectColumn:
    class_subject_id: int
    subject_name: str
    coefficient: float
    teacher_name: str | None


@dataclass
class StudentResult:
    enrollment_id: int
    student_id: int
    matricule: str
    student_name: str
    birth_date: date | None
    subject_averages: dict[int, float | None] = field(default_factory=dict)
    subject_ranks: dict[int, tuple[int, bool]] = field(default_factory=dict)
    subject_appreciations: dict[int, str] = field(default_factory=dict)
    total_points: float = 0.0
    total_coefficients: float = 0.0
    average: float | None = None
    rank: int | None = None
    tied: bool = False
    appreciation: str | None = None
    decision: str | None = None

    @property
    def rank_label(self) -> str:
        return format_rank(self.rank, self.tied)


@dataclass
class ClassResults:
    year_id: int
    year_label: str
    class_id: int
    class_name: str
    term_id: int
    term_number: int
    term_label: str
    term_closed: bool
    head_teacher: str | None
    subjects: list[SubjectColumn]
    students: list[StudentResult]
    subject_stats: dict[int, tuple[float | None, float | None, float | None]]

    @property
    def averages(self) -> list[float]:
        return [s.average for s in self.students if s.average is not None]

    @property
    def class_average(self) -> float | None:
        values = self.averages
        return round(sum(values) / len(values), 2) if values else None

    @property
    def best_average(self) -> float | None:
        return max(self.averages, default=None)

    @property
    def worst_average(self) -> float | None:
        return min(self.averages, default=None)

    @property
    def ranked_count(self) -> int:
        return len(self.averages)

    def student(self, enrollment_id: int) -> StudentResult:
        return next(s for s in self.students if s.enrollment_id == enrollment_id)


# ---------------------------------------------------------------------------- service
class GradeService:
    def __init__(self, database: Database) -> None:
        self._db = database

    # ------------------------------------------------------------ trimestres
    def list_terms(self, year_id: int) -> list[TermRow]:
        with self._db.session_scope() as session:
            terms = session.scalars(select(Term).where(Term.school_year_id == year_id).order_by(Term.number))
            return [TermRow(t.id, t.number, t.label, t.start_date, t.end_date, t.is_closed) for t in terms]

    def set_term_closed(self, actor: CurrentUser, term_id: int, closed: bool) -> None:
        require_permission(actor, PERM_REPORT_CARDS)
        with self._db.session_scope() as session:
            term = self._get(session, Term, term_id, "Trimestre introuvable.")
            term.is_closed = closed
            log_action(session, actor, AUDIT_TERM_UPDATE,
                       f"{term.label} {term.school_year.label} : {'clôturé' if closed else 'rouvert'}.", "term", term.id)

    # ------------------------------------------------------------ attributions accessibles
    def assignment_choices(self, actor: CurrentUser, year_id: int, class_id: int | None = None,
                           editable_only: bool = False) -> list[AssignmentChoice]:
        """Matières de la classe ; un enseignant ne voit en saisie que les siennes."""
        require_permission(actor, PERM_GRADES_VIEW)
        stmt = (select(ClassSubject).join(SchoolClass).join(Subject)
                .where(ClassSubject.school_year_id == year_id).order_by(SchoolClass.name, Subject.name))
        if class_id:
            stmt = stmt.where(ClassSubject.class_id == class_id)
        if editable_only and is_restricted_teacher(actor):
            stmt = stmt.where(ClassSubject.teacher_id == (actor.teacher_id or -1))
        with self._db.session_scope() as session:
            return [AssignmentChoice(a.id, a.class_id, a.school_class.name, a.subject.name, a.coefficient,
                                     a.teacher.full_name if a.teacher else None) for a in session.scalars(stmt)]

    def visible_class_ids(self, actor: CurrentUser, year_id: int) -> set[int] | None:
        """Classes visibles par un enseignant (ses cours et ses classes principales) ; None = toutes."""
        if not is_restricted_teacher(actor):
            return None
        with self._db.session_scope() as session:
            taught = set(session.scalars(select(ClassSubject.class_id).where(
                ClassSubject.school_year_id == year_id, ClassSubject.teacher_id == (actor.teacher_id or -1))))
            headed = set(session.scalars(select(SchoolClass.id).where(
                SchoolClass.head_teacher_id == (actor.teacher_id or -1))))
            return taught | headed

    # ------------------------------------------------------------ évaluations
    def list_evaluations(self, class_subject_id: int, term_id: int) -> list[EvaluationRow]:
        stmt = (
            select(Grade.evaluation_type, func.coalesce(Grade.label, ""), Grade.grade_date, Grade.max_score,
                   func.count(Grade.id), func.avg(Grade.score * GRADE_MAX_SCORE / Grade.max_score))
            .where(Grade.class_subject_id == class_subject_id, Grade.term_id == term_id)
            .group_by(Grade.evaluation_type, func.coalesce(Grade.label, ""), Grade.grade_date, Grade.max_score)
            .order_by(Grade.grade_date, func.coalesce(Grade.label, ""))
        )
        with self._db.session_scope() as session:
            return [EvaluationRow(EvaluationKey(t, label, d, m), int(n), round(avg, 2) if avg is not None else None)
                    for t, label, d, m, n, avg in session.execute(stmt)]

    def grade_sheet(self, class_subject_id: int, term_id: int,
                    key: EvaluationKey | None = None) -> list[GradeLine]:
        """Élèves de la classe (inscriptions actives ou déjà notées) avec leur note pour l'évaluation."""
        with self._db.session_scope() as session:
            assignment = self._get(session, ClassSubject, class_subject_id, "Matière introuvable.")
            scores: dict[int, float] = {}
            if key is not None:
                scores = dict(session.execute(
                    select(Grade.enrollment_id, Grade.score).where(*self._key_filter(class_subject_id, term_id, key))
                ).all())
            enrollments = self._class_enrollments(session, assignment.class_id, assignment.school_year_id, scores)
            return [GradeLine(e.id, e.student.matricule, e.student.full_name, scores.get(e.id)) for e in enrollments]

    def save_evaluation(
        self, actor: CurrentUser, class_subject_id: int, term_id: int, evaluation_type: str, label: str,
        grade_date: object, max_score: object, scores: dict[int, object], original: EvaluationKey | None = None,
    ) -> int:
        """Enregistre (ou modifie) une évaluation. Une note vide supprime la note de l'élève.

        Retourne le nombre de notes enregistrées.
        """
        require_permission(actor, PERM_GRADES_EDIT)
        if evaluation_type not in EVALUATION_TYPES:
            raise ValidationError("Type d'évaluation inconnu.")
        clean_label = require_text(label, "Intitulé de l'évaluation", 100)
        when = parse_date(grade_date, "Date de l'évaluation", required=True)
        try:
            maximum = float(str(max_score).replace(",", "."))
        except ValueError:
            raise ValidationError("Barème invalide.") from None
        if not 0 < maximum <= 100:
            raise ValidationError("Le barème doit être compris entre 1 et 100.")
        parsed = {eid: parse_score(value, maximum) for eid, value in scores.items()}
        key = EvaluationKey(evaluation_type, clean_label, when, maximum)
        with self._db.session_scope() as session:
            assignment, term = self._editable(session, actor, class_subject_id, term_id)
            allowed = {e.id for e in self._class_enrollments(session, assignment.class_id, assignment.school_year_id)}
            unknown = set(parsed) - allowed
            if unknown:
                raise BusinessRuleError("Certains élèves n'appartiennent pas à cette classe.")
            if original is not None and original != key:
                if self._exists(session, class_subject_id, term_id, key):
                    raise ValidationError("Une autre évaluation porte déjà cet intitulé, cette date et ce barème.")
            elif original is None and self._exists(session, class_subject_id, term_id, key):
                raise ValidationError("Cette évaluation existe déjà : modifiez-la plutôt.")
            if original is not None:
                session.execute(delete(Grade).where(*self._key_filter(class_subject_id, term_id, original)))
            saved = 0
            for enrollment_id, score in parsed.items():
                if score is None:
                    continue
                session.add(Grade(enrollment_id=enrollment_id, class_subject_id=class_subject_id, term_id=term_id,
                                  evaluation_type=evaluation_type, label=clean_label, score=score,
                                  max_score=maximum, grade_date=when, recorded_by=actor.id))
                saved += 1
            log_action(session, actor, AUDIT_GRADE_UPDATE,
                       f"{assignment.school_class.name} — {assignment.subject.name} — {term.label} : "
                       f"« {clean_label} » ({saved} note(s) sur {maximum:g}).", "class_subject", assignment.id)
            return saved

    def delete_evaluation(self, actor: CurrentUser, class_subject_id: int, term_id: int, key: EvaluationKey) -> int:
        require_permission(actor, PERM_GRADES_EDIT)
        with self._db.session_scope() as session:
            assignment, term = self._editable(session, actor, class_subject_id, term_id)
            result = session.execute(delete(Grade).where(*self._key_filter(class_subject_id, term_id, key)))
            log_action(session, actor, AUDIT_GRADE_DELETE,
                       f"{assignment.school_class.name} — {assignment.subject.name} — {term.label} : "
                       f"« {key.label} » supprimée ({result.rowcount} note(s)).", "class_subject", assignment.id)
            return int(result.rowcount or 0)

    # ------------------------------------------------------------ appréciations
    def subject_appreciations(self, class_subject_id: int, term_id: int) -> dict[int, str]:
        with self._db.session_scope() as session:
            return dict(session.execute(select(SubjectAppreciation.enrollment_id, SubjectAppreciation.comment).where(
                SubjectAppreciation.class_subject_id == class_subject_id, SubjectAppreciation.term_id == term_id)).all())

    def save_subject_appreciations(self, actor: CurrentUser, class_subject_id: int, term_id: int,
                                   comments: dict[int, str | None]) -> None:
        require_permission(actor, PERM_GRADES_EDIT)
        with self._db.session_scope() as session:
            assignment, term = self._editable(session, actor, class_subject_id, term_id)
            existing = {a.enrollment_id: a for a in session.scalars(select(SubjectAppreciation).where(
                SubjectAppreciation.class_subject_id == class_subject_id, SubjectAppreciation.term_id == term_id))}
            for enrollment_id, comment in comments.items():
                text = optional_text(comment, "Appréciation", 500)
                current = existing.get(enrollment_id)
                if text is None and current is not None:
                    session.delete(current)
                elif text is not None and current is None:
                    session.add(SubjectAppreciation(enrollment_id=enrollment_id, class_subject_id=class_subject_id,
                                                    term_id=term_id, comment=text))
                elif text is not None:
                    current.comment = text
            log_action(session, actor, AUDIT_APPRECIATION_UPDATE,
                       f"{assignment.school_class.name} — {assignment.subject.name} — {term.label}.",
                       "class_subject", assignment.id)

    def save_general_comment(self, actor: CurrentUser, enrollment_id: int, term_id: int,
                             appreciation: str | None, decision: str | None) -> None:
        """Appréciation générale et décision du conseil de classe (figées dans le bulletin)."""
        require_permission(actor, PERM_REPORT_CARDS)
        with self._db.session_scope() as session:
            enrollment = self._get(session, Enrollment, enrollment_id, "Inscription introuvable.")
            term = self._get(session, Term, term_id, "Trimestre introuvable.")
            card = session.scalar(select(ReportCard).where(ReportCard.enrollment_id == enrollment_id,
                                                           ReportCard.term_id == term_id))
            if card is None:
                card = ReportCard(enrollment_id=enrollment_id, term_id=term_id, generated_by=actor.id)
                session.add(card)
            card.appreciation = optional_text(appreciation, "Appréciation générale", 500)
            card.decision = optional_text(decision, "Décision", 100)
            log_action(session, actor, AUDIT_APPRECIATION_UPDATE,
                       f"{enrollment.student.full_name} — {term.label} : appréciation générale / décision.",
                       "enrollment", enrollment.id)

    # ------------------------------------------------------------ résultats
    def class_results(self, actor: CurrentUser | None, class_id: int, year_id: int, term_id: int) -> ClassResults:
        if actor is not None:
            require_permission(actor, PERM_GRADES_VIEW)
        with self._db.session_scope() as session:
            klass = self._get(session, SchoolClass, class_id, "Classe introuvable.")
            year = self._get(session, SchoolYear, year_id, "Année scolaire introuvable.")
            term = self._get(session, Term, term_id, "Trimestre introuvable.")
            if term.school_year_id != year_id:
                raise ValidationError("Ce trimestre n'appartient pas à l'année choisie.")
            assignments = session.scalars(
                select(ClassSubject).join(Subject).where(ClassSubject.class_id == class_id,
                                                         ClassSubject.school_year_id == year_id)
                .order_by(Subject.name)).all()
            subjects = [SubjectColumn(a.id, a.subject.name, a.coefficient, a.teacher.full_name if a.teacher else None)
                        for a in assignments]
            coefficients = {a.id: a.coefficient for a in assignments}
            # Année passée : l'enseignant de l'époque, pas celui qui a la classe aujourd'hui.
            head = klass.head_teacher.full_name if klass.head_teacher else None
            former = {a.teacher.full_name for a in assignments if a.teacher}
            if len(former) == 1 and not is_open_year(session, year):
                head = former.pop()

            grades = session.execute(
                select(Grade.enrollment_id, Grade.class_subject_id, Grade.score, Grade.max_score)
                .where(Grade.term_id == term_id, Grade.class_subject_id.in_(list(coefficients) or [-1]))
            ).all()
            notes: dict[tuple[int, int], list[float]] = defaultdict(list)
            for eid, csid, score, maximum in grades:
                notes[(eid, csid)].append(score * GRADE_MAX_SCORE / maximum)
            graded = {eid for eid, _ in notes}
            enrollments = self._class_enrollments(session, class_id, year_id, graded)
            appreciations = defaultdict(dict)
            for eid, csid, comment in session.execute(
                select(SubjectAppreciation.enrollment_id, SubjectAppreciation.class_subject_id,
                       SubjectAppreciation.comment).where(SubjectAppreciation.term_id == term_id)):
                appreciations[eid][csid] = comment
            cards = {c.enrollment_id: c for c in session.scalars(
                select(ReportCard).where(ReportCard.term_id == term_id,
                                         ReportCard.enrollment_id.in_([e.id for e in enrollments] or [-1])))}

            students: list[StudentResult] = []
            for e in enrollments:
                result = StudentResult(e.id, e.student_id, e.student.matricule, e.student.full_name, e.student.birth_date)
                for csid, coef in coefficients.items():
                    values = notes.get((e.id, csid))
                    average = round(sum(values) / len(values), 2) if values else None
                    result.subject_averages[csid] = average
                    if average is not None:
                        result.total_points += average * coef
                        result.total_coefficients += coef
                result.total_points = round(result.total_points, 2)
                if result.total_coefficients:
                    result.average = round(result.total_points / result.total_coefficients, 2)
                result.subject_appreciations = appreciations.get(e.id, {})
                card = cards.get(e.id)
                if card is not None:
                    result.appreciation, result.decision = card.appreciation, card.decision
                students.append(result)

            for eid, (rank, tied) in rank_values({s.enrollment_id: s.average for s in students}).items():
                target = next(s for s in students if s.enrollment_id == eid)
                target.rank, target.tied = rank, tied
            stats = {}
            for csid in coefficients:
                values = [s.subject_averages[csid] for s in students if s.subject_averages.get(csid) is not None]
                stats[csid] = ((round(sum(values) / len(values), 2), min(values), max(values))
                               if values else (None, None, None))
                for eid, rank in rank_values({s.enrollment_id: s.subject_averages.get(csid) for s in students}).items():
                    next(s for s in students if s.enrollment_id == eid).subject_ranks[csid] = rank
            students.sort(key=lambda s: (s.rank is None, s.rank or 0, s.student_name.lower()))
            return ClassResults(year.id, year.label, klass.id, klass.name, term.id, term.number, term.label,
                                term.is_closed, head, subjects, students, stats)

    def student_term_summary(self, actor: CurrentUser, enrollment_id: int) -> list[tuple[TermRow, float | None,
                                                                                         str, int]]:
        """Moyenne et rang de l'élève à chaque trimestre de son inscription."""
        with self._db.session_scope() as session:
            enrollment = self._get(session, Enrollment, enrollment_id, "Inscription introuvable.")
            class_id, year_id = enrollment.class_id, enrollment.school_year_id
        summary = []
        for term in self.list_terms(year_id):
            results = self.class_results(actor, class_id, year_id, term.id)
            student = next((s for s in results.students if s.enrollment_id == enrollment_id), None)
            summary.append((term, student.average if student else None,
                            student.rank_label if student else "—", results.ranked_count))
        return summary

    @staticmethod
    def annual_average(term_averages: list[float | None]) -> float | None:
        values = [v for v in term_averages if v is not None]
        return round(sum(values) / len(values), 2) if values else None

    # ------------------------------------------------------------ outils internes
    @staticmethod
    def _get(session: Session, model, object_id: int, message: str):
        obj = session.get(model, object_id)
        if obj is None:
            raise NotFoundError(message)
        return obj

    def _editable(self, session: Session, actor: CurrentUser, class_subject_id: int,
                  term_id: int) -> tuple[ClassSubject, Term]:
        assignment = self._get(session, ClassSubject, class_subject_id, "Matière introuvable.")
        term = self._get(session, Term, term_id, "Trimestre introuvable.")
        if term.school_year_id != assignment.school_year_id:
            raise ValidationError("Ce trimestre n'appartient pas à l'année de la classe.")
        if term.is_closed:
            raise BusinessRuleError(f"Le {term.label.lower()} est clôturé : les notes ne peuvent plus être modifiées.")
        if is_restricted_teacher(actor) and (actor.teacher_id is None or assignment.teacher_id != actor.teacher_id):
            raise PermissionDeniedError("Vous ne pouvez saisir des notes que pour vos propres classes et matières.")
        return assignment, term

    @staticmethod
    def _class_enrollments(session: Session, class_id: int, year_id: int,
                           also_ids: set[int] | dict | None = None) -> list[Enrollment]:
        """Inscriptions actives de la classe, plus celles qui ont déjà des notes (élève parti en cours d'année)."""
        condition = Enrollment.status == ENROLLMENT_ACTIVE
        if also_ids:
            condition = or_(condition, Enrollment.id.in_(list(also_ids)))
        return list(session.scalars(
            select(Enrollment).join(Student, Student.id == Enrollment.student_id)
            .where(Enrollment.class_id == class_id, Enrollment.school_year_id == year_id, condition)
            .order_by(Student.last_name, Student.first_name)))

    @staticmethod
    def _key_filter(class_subject_id: int, term_id: int, key: EvaluationKey) -> list:
        return [
            Grade.class_subject_id == class_subject_id, Grade.term_id == term_id,
            Grade.evaluation_type == key.evaluation_type, func.coalesce(Grade.label, "") == key.label,
            Grade.grade_date == key.grade_date, Grade.max_score == key.max_score,
        ]

    def _exists(self, session: Session, class_subject_id: int, term_id: int, key: EvaluationKey) -> bool:
        return session.scalar(select(Grade.id).where(*self._key_filter(class_subject_id, term_id, key)).limit(1)) \
            is not None


__all__ = [
    "AssignmentChoice", "ClassResults", "EvaluationKey", "EvaluationRow", "GradeLine", "GradeService",
    "StudentResult", "SubjectColumn", "TermRow", "auto_appreciation", "format_average", "format_rank",
    "parse_score", "rank_values",
]
