"""Recherche globale : élèves, classes, enseignants, paiements, reçus et livres.

Seules les rubriques autorisées pour l'utilisateur sont interrogées.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import or_, select

from app.database.database import Database
from app.models import LibraryBook, Payment, Receipt, SchoolClass, Teacher
from app.services.payment_service import PaymentService
from app.services.permissions import (
    PERM_LIBRARY_VIEW,
    PERM_PAYMENTS_VIEW,
    PERM_RECEIPTS_VIEW,
    PERM_SCHOOL_SETUP,
    PERM_STUDENTS_VIEW,
    PERM_TEACHERS_VIEW,
    CurrentUser,
)
from app.services.student_service import StudentService
from app.utils.formatters import format_date, format_money

KIND_STUDENT, KIND_CLASS, KIND_TEACHER, KIND_PAYMENT, KIND_RECEIPT, KIND_BOOK = (
    "Élève", "Classe", "Enseignant", "Paiement", "Reçu", "Livre")
MIN_QUERY = 2


@dataclass(frozen=True)
class SearchHit:
    kind: str
    entity_id: int
    label: str
    detail: str


class SearchService:
    def __init__(self, database: Database, students: StudentService, payments: PaymentService) -> None:
        self._db = database
        self._students = students
        self._payments = payments

    def search(self, actor: CurrentUser, query: str, limit: int = 25) -> list[SearchHit]:
        text = " ".join((query or "").split())
        if len(text) < MIN_QUERY:
            return []
        like = f"%{text}%"
        hits: list[SearchHit] = []
        if actor.can(PERM_STUDENTS_VIEW):
            for s in self._students.search(text, include_inactive=True, limit=limit):
                status = "" if s.is_active else " — désactivé"
                hits.append(SearchHit(KIND_STUDENT, s.id, f"{s.full_name} ({s.matricule})",
                                      f"{s.class_name or 'Non inscrit'}{status}"))
        with self._db.session_scope() as session:
            if actor.can(PERM_STUDENTS_VIEW) or actor.can(PERM_SCHOOL_SETUP):
                for c in session.scalars(select(SchoolClass).where(SchoolClass.name.ilike(like)).limit(limit)):
                    hits.append(SearchHit(KIND_CLASS, c.id, c.name, f"Niveau {c.level}"
                                          + ("" if c.is_active else " — désactivée")))
            if actor.can(PERM_TEACHERS_VIEW):
                terms = [f"%{t}%" for t in text.split()]
                stmt = select(Teacher)
                for term in terms:
                    stmt = stmt.where(or_(Teacher.last_name.ilike(term), Teacher.first_name.ilike(term),
                                          Teacher.matricule.ilike(term), Teacher.phone.ilike(term)))
                for t in session.scalars(stmt.limit(limit)):
                    hits.append(SearchHit(KIND_TEACHER, t.id, f"{t.full_name} ({t.matricule})", t.phone or ""))
            if actor.can(PERM_RECEIPTS_VIEW) or actor.can(PERM_PAYMENTS_VIEW):
                receipts = session.execute(
                    select(Receipt.id, Receipt.receipt_number, Payment.amount, Payment.payment_date, Payment.payer_name)
                    .join(Payment, Payment.id == Receipt.payment_id)
                    .where(or_(Receipt.receipt_number.ilike(like), Payment.reference.ilike(like),
                               Payment.payer_name.ilike(like)))
                    .order_by(Payment.payment_date.desc()).limit(limit))
                for receipt_id, number, amount, when, payer in receipts:
                    hits.append(SearchHit(KIND_RECEIPT, receipt_id, number,
                                          f"{format_money(amount)} le {format_date(when)}, payé par {payer}"))
            if actor.can(PERM_LIBRARY_VIEW):
                for b in session.scalars(select(LibraryBook).where(or_(
                        LibraryBook.title.ilike(like), LibraryBook.author.ilike(like), LibraryBook.code.ilike(like),
                        LibraryBook.isbn.ilike(like))).limit(limit)):
                    hits.append(SearchHit(KIND_BOOK, b.id, f"{b.title} ({b.code})", b.author or ""))
        if actor.can(PERM_PAYMENTS_VIEW) and text.replace(" ", "").isdigit():
            # Montant exact (« 50000 », « 50 000 ») : paiements correspondants.
            amount = int(text.replace(" ", ""))
            for p in self._payments.list_payments(include_cancelled=False, limit=500):
                if p.amount == amount:
                    hits.append(SearchHit(KIND_PAYMENT, p.receipt_id or 0, f"{format_money(p.amount)} — {p.student_name}",
                                          f"{format_date(p.payment_date)}, {p.payment_method}, reçu {p.receipt_number}"))
        return hits
