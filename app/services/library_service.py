"""Bibliothèque : catégories, livres (exemplaires), emprunts, retours, retards et historique.

Disponibles = exemplaires − emprunts non rendus. Le statut d'un emprunt est calculé :
rendu (date de retour renseignée), en retard (date prévue dépassée) ou emprunté.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config.constants import (
    AUDIT_BOOK_DELETE,
    AUDIT_BOOK_UPDATE,
    AUDIT_LOAN_CREATE,
    AUDIT_LOAN_RETURN,
    BOOK_STATUS_AVAILABLE,
    BOOK_STATUS_UNAVAILABLE,
    LOAN_DEFAULT_DAYS,
    LOAN_STATUS_BORROWED,
    LOAN_STATUS_OVERDUE,
    LOAN_STATUS_RETURNED,
)
from app.database.database import Database
from app.exceptions import BusinessRuleError, NotFoundError, ValidationError
from app.models import (
    Enrollment,
    LibraryBook,
    LibraryCategory,
    LibraryLoan,
    SchoolClass,
    SchoolYear,
    Student,
)
from app.services.audit_service import log_action
from app.services.permissions import PERM_LIBRARY_MANAGE, PERM_LIBRARY_VIEW, CurrentUser, require_permission
from app.utils.validators import optional_text, parse_date, require_text

BOOK_CODE_PREFIX = "LIV"


@dataclass(frozen=True)
class BookData:
    code: str
    title: str
    author: str | None = None
    publisher: str | None = None
    publication_year: int | None = None
    isbn: str | None = None
    category_id: int | None = None
    copies: int = 1
    location: str | None = None


@dataclass(frozen=True)
class BookRow:
    id: int
    code: str
    title: str
    author: str | None
    publisher: str | None
    publication_year: int | None
    isbn: str | None
    category_id: int | None
    category: str | None
    copies: int
    on_loan: int
    location: str | None
    is_active: bool

    @property
    def available(self) -> int:
        return max(self.copies - self.on_loan, 0)

    @property
    def status(self) -> str:
        return BOOK_STATUS_AVAILABLE if self.available > 0 and self.is_active else BOOK_STATUS_UNAVAILABLE


@dataclass(frozen=True)
class LoanRow:
    id: int
    book_id: int
    book_code: str
    book_title: str
    student_id: int
    matricule: str
    student_name: str
    class_name: str | None
    loan_date: date
    due_date: date
    return_date: date | None
    notes: str | None

    def status(self, today: date | None = None) -> str:
        if self.return_date:
            return LOAN_STATUS_RETURNED
        return LOAN_STATUS_OVERDUE if self.due_date < (today or date.today()) else LOAN_STATUS_BORROWED

    def days_late(self, today: date | None = None) -> int:
        end = self.return_date or (today or date.today())
        return max((end - self.due_date).days, 0)


@dataclass(frozen=True)
class LibraryStats:
    titles: int
    copies: int
    on_loan: int
    overdue: int

    @property
    def available(self) -> int:
        return max(self.copies - self.on_loan, 0)


def validate_book(data: BookData) -> BookData:
    year = data.publication_year
    if year is not None and not 1000 <= int(year) <= date.today().year + 1:
        raise ValidationError("Année de publication invalide.")
    if int(data.copies) < 0 or int(data.copies) > 10_000:
        raise ValidationError("Le nombre d'exemplaires doit être compris entre 0 et 10 000.")
    return replace(
        data, code=require_text(data.code, "Code", 30).upper(), title=require_text(data.title, "Titre", 255),
        author=optional_text(data.author, "Auteur", 150), publisher=optional_text(data.publisher, "Éditeur", 150),
        isbn=optional_text(data.isbn, "ISBN", 20), location=optional_text(data.location, "Emplacement", 100),
        publication_year=int(year) if year else None, copies=int(data.copies),
    )


class LibraryService:
    def __init__(self, database: Database) -> None:
        self._db = database

    # ------------------------------------------------------------ catégories
    def list_categories(self) -> list[tuple[int, str]]:
        with self._db.session_scope() as session:
            return [(c.id, c.name) for c in session.scalars(select(LibraryCategory).order_by(LibraryCategory.name))]

    def save_category(self, actor: CurrentUser, name: str, category_id: int | None = None) -> int:
        require_permission(actor, PERM_LIBRARY_MANAGE)
        clean = require_text(name, "Catégorie", 100)
        with self._db.session_scope() as session:
            duplicate = session.scalar(select(LibraryCategory.id).where(
                func.lower(LibraryCategory.name) == clean.lower(), LibraryCategory.id != (category_id or 0)))
            if duplicate:
                raise ValidationError(f"La catégorie « {clean} » existe déjà.")
            category = session.get(LibraryCategory, category_id) if category_id else LibraryCategory()
            if category is None:
                raise NotFoundError("Catégorie introuvable.")
            category.name = clean
            session.add(category)
            session.flush()
            log_action(session, actor, AUDIT_BOOK_UPDATE, f"Catégorie de livres « {clean} ».")
            return category.id

    def delete_category(self, actor: CurrentUser, category_id: int) -> None:
        """Les livres de la catégorie restent, sans catégorie."""
        require_permission(actor, PERM_LIBRARY_MANAGE)
        with self._db.session_scope() as session:
            category = session.get(LibraryCategory, category_id)
            if category is None:
                raise NotFoundError("Catégorie introuvable.")
            name = category.name
            session.delete(category)
            log_action(session, actor, AUDIT_BOOK_DELETE, f"Catégorie de livres « {name} » supprimée.")

    # ------------------------------------------------------------ livres
    def list_books(self, query: str = "", category_id: int | None = None, available_only: bool = False,
                   include_inactive: bool = False) -> list[BookRow]:
        on_loan = (select(LibraryLoan.book_id, func.count(LibraryLoan.id).label("n"))
                   .where(LibraryLoan.return_date.is_(None)).group_by(LibraryLoan.book_id).subquery())
        stmt = (select(LibraryBook, LibraryCategory.name, func.coalesce(on_loan.c.n, 0))
                .outerjoin(LibraryCategory, LibraryCategory.id == LibraryBook.category_id)
                .outerjoin(on_loan, on_loan.c.book_id == LibraryBook.id)
                .order_by(LibraryBook.title))
        if not include_inactive:
            stmt = stmt.where(LibraryBook.is_active.is_(True))
        if category_id:
            stmt = stmt.where(LibraryBook.category_id == category_id)
        for term in query.split():
            like = f"%{term}%"
            stmt = stmt.where(or_(LibraryBook.title.ilike(like), LibraryBook.author.ilike(like),
                                  LibraryBook.code.ilike(like), LibraryBook.isbn.ilike(like)))
        with self._db.session_scope() as session:
            rows = [self._book_row(b, category, int(n)) for b, category, n in session.execute(stmt)]
        return [r for r in rows if r.available > 0] if available_only else rows

    def get_book(self, book_id: int) -> BookRow:
        return next((b for b in self.list_books(include_inactive=True) if b.id == book_id), None) or self._missing()

    def suggest_code(self) -> str:
        prefix = f"{BOOK_CODE_PREFIX}-"
        with self._db.session_scope() as session:
            codes = session.scalars(select(LibraryBook.code).where(LibraryBook.code.like(f"{prefix}%"))).all()
        numbers = [int(c[len(prefix):]) for c in codes if c[len(prefix):].isdigit()]
        return f"{prefix}{(max(numbers) + 1 if numbers else 1):04d}"

    def save_book(self, actor: CurrentUser, data: BookData, book_id: int | None = None) -> int:
        require_permission(actor, PERM_LIBRARY_MANAGE)
        clean = validate_book(data)
        with self._db.session_scope() as session:
            duplicate = session.scalar(select(LibraryBook.id).where(
                func.upper(LibraryBook.code) == clean.code, LibraryBook.id != (book_id or 0)))
            if duplicate:
                raise ValidationError(f"Le code « {clean.code} » est déjà utilisé.")
            if clean.category_id and session.get(LibraryCategory, clean.category_id) is None:
                raise NotFoundError("Catégorie introuvable.")
            book = session.get(LibraryBook, book_id) if book_id else LibraryBook(is_active=True)
            if book is None:
                self._missing()
            if book_id:
                loaned = self._on_loan(session, book_id)
                if clean.copies < loaned:
                    raise BusinessRuleError(f"{loaned} exemplaire(s) sont actuellement prêtés : "
                                            f"le nombre d'exemplaires ne peut pas être inférieur.")
            for key in ("code", "title", "author", "publisher", "publication_year", "isbn", "category_id",
                        "copies", "location"):
                setattr(book, key, getattr(clean, key))
            session.add(book)
            session.flush()
            log_action(session, actor, AUDIT_BOOK_UPDATE, f"Livre {clean.code} « {clean.title} » "
                       f"({clean.copies} exemplaire(s)).", "library_book", book.id)
            return book.id

    def set_book_active(self, actor: CurrentUser, book_id: int, active: bool) -> None:
        require_permission(actor, PERM_LIBRARY_MANAGE)
        with self._db.session_scope() as session:
            book = session.get(LibraryBook, book_id) or self._missing()
            book.is_active = active
            log_action(session, actor, AUDIT_BOOK_UPDATE,
                       f"Livre {book.code} {'réactivé' if active else 'retiré du catalogue'}.", "library_book", book.id)

    def delete_book(self, actor: CurrentUser, book_id: int) -> None:
        require_permission(actor, PERM_LIBRARY_MANAGE)
        with self._db.session_scope() as session:
            book = session.get(LibraryBook, book_id) or self._missing()
            loans = session.scalar(select(func.count(LibraryLoan.id)).where(LibraryLoan.book_id == book_id))
            if loans:
                raise BusinessRuleError(f"Le livre « {book.title} » a un historique de {loans} emprunt(s) : "
                                        "retirez-le du catalogue plutôt que de le supprimer.")
            description = f"Livre {book.code} « {book.title} » supprimé."
            session.delete(book)
            log_action(session, actor, AUDIT_BOOK_DELETE, description, "library_book", book_id)

    # ------------------------------------------------------------ emprunts
    def list_loans(self, actor: CurrentUser | None = None, *, status: str | None = None, query: str = "",
                   student_id: int | None = None, book_id: int | None = None) -> list[LoanRow]:
        if actor is not None:
            require_permission(actor, PERM_LIBRARY_VIEW)
        active_year = select(SchoolYear.id).where(SchoolYear.is_active.is_(True)).scalar_subquery()
        stmt = (
            select(LibraryLoan, LibraryBook.code, LibraryBook.title, Student, SchoolClass.name)
            .join(LibraryBook, LibraryBook.id == LibraryLoan.book_id)
            .join(Student, Student.id == LibraryLoan.student_id)
            .outerjoin(Enrollment, (Enrollment.student_id == Student.id) & (Enrollment.school_year_id == active_year))
            .outerjoin(SchoolClass, SchoolClass.id == Enrollment.class_id)
            .order_by(LibraryLoan.return_date.is_not(None), LibraryLoan.due_date, LibraryLoan.id.desc())
        )
        if student_id:
            stmt = stmt.where(LibraryLoan.student_id == student_id)
        if book_id:
            stmt = stmt.where(LibraryLoan.book_id == book_id)
        if status == LOAN_STATUS_RETURNED:
            stmt = stmt.where(LibraryLoan.return_date.is_not(None))
        elif status in (LOAN_STATUS_BORROWED, LOAN_STATUS_OVERDUE):
            stmt = stmt.where(LibraryLoan.return_date.is_(None))
        if status == LOAN_STATUS_OVERDUE:
            stmt = stmt.where(LibraryLoan.due_date < date.today())
        for term in query.split():
            like = f"%{term}%"
            stmt = stmt.where(or_(LibraryBook.title.ilike(like), LibraryBook.code.ilike(like),
                                  Student.last_name.ilike(like), Student.first_name.ilike(like),
                                  Student.matricule.ilike(like)))
        with self._db.session_scope() as session:
            return [LoanRow(loan.id, loan.book_id, code, title, s.id, s.matricule, s.full_name, class_name,
                            loan.loan_date, loan.due_date, loan.return_date, loan.notes)
                    for loan, code, title, s, class_name in session.execute(stmt)]

    def borrow(self, actor: CurrentUser, book_id: int, student_id: int, loan_date: object = None,
               due_date: object = None, notes: str | None = None) -> int:
        require_permission(actor, PERM_LIBRARY_MANAGE)
        start = parse_date(loan_date or date.today(), "Date d'emprunt", required=True)
        if start > date.today():
            raise ValidationError("La date d'emprunt ne peut pas être dans le futur.")
        due = parse_date(due_date, "Date de retour prévue") or start + timedelta(days=LOAN_DEFAULT_DAYS)
        if due < start:
            raise ValidationError("La date de retour prévue doit suivre la date d'emprunt.")
        with self._db.session_scope() as session:
            book = session.get(LibraryBook, book_id) or self._missing()
            student = session.get(Student, student_id)
            if student is None:
                raise NotFoundError("Élève introuvable.")
            if not book.is_active:
                raise BusinessRuleError(f"Le livre « {book.title} » est retiré du catalogue.")
            if not student.is_active:
                raise BusinessRuleError(f"{student.full_name} est désactivé.")
            if book.copies - self._on_loan(session, book_id) <= 0:
                raise BusinessRuleError(f"Aucun exemplaire de « {book.title} » n'est disponible.")
            already = session.scalar(select(LibraryLoan.id).where(
                LibraryLoan.book_id == book_id, LibraryLoan.student_id == student_id, LibraryLoan.return_date.is_(None)))
            if already:
                raise BusinessRuleError(f"{student.full_name} a déjà emprunté « {book.title} » et ne l'a pas rendu.")
            loan = LibraryLoan(book_id=book_id, student_id=student_id, loan_date=start, due_date=due,
                               notes=optional_text(notes, "Remarque", 500), recorded_by=actor.id)
            session.add(loan)
            session.flush()
            log_action(session, actor, AUDIT_LOAN_CREATE,
                       f"« {book.title} » prêté à {student.full_name} jusqu'au {due:%d/%m/%Y}.", "library_loan", loan.id)
            return loan.id

    def return_book(self, actor: CurrentUser, loan_id: int, return_date: object = None) -> None:
        require_permission(actor, PERM_LIBRARY_MANAGE)
        when = parse_date(return_date or date.today(), "Date de retour", required=True)
        with self._db.session_scope() as session:
            loan = session.get(LibraryLoan, loan_id)
            if loan is None:
                raise NotFoundError("Emprunt introuvable.")
            if loan.return_date is not None:
                raise BusinessRuleError("Ce livre a déjà été rendu.")
            if when < loan.loan_date or when > date.today():
                raise ValidationError("La date de retour doit être comprise entre l'emprunt et aujourd'hui.")
            loan.return_date = when
            loan.returned_to = actor.id
            late = (when - loan.due_date).days
            log_action(session, actor, AUDIT_LOAN_RETURN,
                       f"« {loan.book.title} » rendu par {loan.student.full_name}"
                       + (f" avec {late} jour(s) de retard." if late > 0 else "."), "library_loan", loan.id)

    def stats(self) -> LibraryStats:
        with self._db.session_scope() as session:
            titles = session.scalar(select(func.count(LibraryBook.id)).where(LibraryBook.is_active.is_(True))) or 0
            copies = session.scalar(select(func.coalesce(func.sum(LibraryBook.copies), 0))
                                    .where(LibraryBook.is_active.is_(True))) or 0
            on_loan = session.scalar(select(func.count(LibraryLoan.id)).where(LibraryLoan.return_date.is_(None))) or 0
            overdue = session.scalar(select(func.count(LibraryLoan.id)).where(
                LibraryLoan.return_date.is_(None), LibraryLoan.due_date < date.today())) or 0
            return LibraryStats(int(titles), int(copies), int(on_loan), int(overdue))

    # ------------------------------------------------------------ outils
    @staticmethod
    def _on_loan(session: Session, book_id: int) -> int:
        return int(session.scalar(select(func.count(LibraryLoan.id)).where(
            LibraryLoan.book_id == book_id, LibraryLoan.return_date.is_(None))) or 0)

    @staticmethod
    def _book_row(b: LibraryBook, category: str | None, on_loan: int) -> BookRow:
        return BookRow(b.id, b.code, b.title, b.author, b.publisher, b.publication_year, b.isbn, b.category_id,
                       category, b.copies, on_loan, b.location, b.is_active)

    @staticmethod
    def _missing():
        raise NotFoundError("Livre introuvable.")
