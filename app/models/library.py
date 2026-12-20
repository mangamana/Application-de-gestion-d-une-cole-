"""Bibliothèque : catégories, livres (avec nombre d'exemplaires) et emprunts.

Disponibilité = exemplaires − emprunts non rendus ; le statut d'un emprunt
(emprunté, en retard, rendu) est calculé à partir des dates, jamais stocké.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.student import Student


class LibraryCategory(Base):
    __tablename__ = "library_categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)


class LibraryBook(TimestampMixin, Base):
    __tablename__ = "library_books"
    __table_args__ = (
        CheckConstraint("copies >= 0", name="copies_positive"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_empty"),
        Index("ix_library_books_title", "title"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    author: Mapped[str | None] = mapped_column(String(150))
    publisher: Mapped[str | None] = mapped_column(String(150))
    publication_year: Mapped[int | None] = mapped_column(Integer)
    isbn: Mapped[str | None] = mapped_column(String(20))
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("library_categories.id", ondelete="SET NULL"), index=True
    )
    copies: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    location: Mapped[str | None] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    category: Mapped["LibraryCategory | None"] = relationship()
    loans: Mapped[list["LibraryLoan"]] = relationship(back_populates="book")


class LibraryLoan(TimestampMixin, Base):
    __tablename__ = "library_loans"
    __table_args__ = (
        CheckConstraint("due_date >= loan_date", name="due_after_loan"),
        CheckConstraint("return_date IS NULL OR return_date >= loan_date", name="return_after_loan"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("library_books.id", ondelete="RESTRICT"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True)
    loan_date: Mapped[date] = mapped_column(Date, default=date.today, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    return_date: Mapped[date | None] = mapped_column(Date, index=True)
    notes: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    returned_to: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    book: Mapped["LibraryBook"] = relationship(back_populates="loans")
    student: Mapped["Student"] = relationship()
