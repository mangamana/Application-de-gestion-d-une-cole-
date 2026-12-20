"""Soldes par élève, impayés, rapports filtrés et statistiques du tableau de bord.

Toutes les valeurs sont calculées à partir de la base, à chaque appel.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import and_, func, or_, select

from app.config.constants import (
    ENROLLMENT_ACTIVE,
    PAYMENT_STATUS_PAID,
    PAYMENT_STATUS_PARTIAL,
    PAYMENT_STATUS_UNPAID,
    PAYMENT_STATUSES,
)
from app.database.database import Database
from app.models import Enrollment, Payment, SchoolClass, SchoolYear, Student, TuitionFee
from app.services.finance import compute_status
from app.services.payment_service import PaymentRow, PaymentService
from app.services.school_service import class_sort_key

MONTH_LABELS = ("janv.", "févr.", "mars", "avr.", "mai", "juin",
                "juil.", "août", "sept.", "oct.", "nov.", "déc.")


@dataclass(frozen=True)
class BalanceRow:
    enrollment_id: int
    student_id: int
    matricule: str
    last_name: str
    first_name: str
    gender: str | None
    birth_date: date | None
    birth_place: str | None
    phone: str | None
    address: str | None
    guardian_name: str | None
    guardian_phone: str | None
    guardian_address: str | None
    class_id: int
    class_name: str
    due: int
    paid: int
    remaining: int
    status: str
    fee_defined: bool

    @property
    def student_name(self) -> str:
        return f"{self.last_name.upper()} {self.first_name}"


@dataclass(frozen=True)
class ReportFilters:
    year_id: int
    class_id: int | None = None
    date_from: date | None = None
    date_to: date | None = None
    status: str | None = None
    payment_method: str | None = None
    student_id: int | None = None


@dataclass
class ReportResult:
    filters: ReportFilters
    year_label: str
    class_name: str | None
    total_collected: int
    payments_count: int
    payers_count: int
    total_due: int
    total_paid: int
    total_remaining: int
    status_counts: dict[str, int]
    by_method: list[tuple[str, int, int]]
    by_class: list[tuple[str, int, int]]
    by_month: list[tuple[str, int, int]]
    balances: list[BalanceRow]
    unpaid: list[BalanceRow]
    payments: list[PaymentRow] = field(default_factory=list)
    student_name: str | None = None

    @property
    def by_student(self) -> list[BalanceRow]:
        """Situation de chaque élève (rapport par élève), du plus gros reste au plus petit."""
        return sorted(self.balances, key=lambda b: (-b.remaining, b.class_name, b.student_name.lower()))


@dataclass(frozen=True)
class DashboardStats:
    year_id: int | None
    year_label: str | None
    enrolled_count: int
    paid_count: int
    partial_count: int
    unpaid_count: int
    total_due: int
    total_collected: int
    total_remaining: int
    monthly: list[tuple[str, int]]
    by_class: list[tuple[str, int, int]]


def month_label(key: str) -> str:
    year, month = key.split("-")
    return f"{MONTH_LABELS[int(month) - 1]} {year}"


class ReportService:
    def __init__(self, database: Database, payments: PaymentService) -> None:
        self._db = database
        self._payments = payments

    # ------------------------------------------------------------ soldes
    def balances(
        self, year_id: int, *, class_id: int | None = None, status: str | None = None, query: str = ""
    ) -> list[BalanceRow]:
        paid_sq = (
            select(Payment.enrollment_id.label("eid"), func.sum(Payment.amount).label("paid"))
            .where(Payment.is_cancelled.is_(False))
            .group_by(Payment.enrollment_id)
            .subquery()
        )
        stmt = (
            select(Enrollment.id, Student, SchoolClass, TuitionFee.amount, paid_sq.c.paid)
            .join(Student, Student.id == Enrollment.student_id)
            .join(SchoolClass, SchoolClass.id == Enrollment.class_id)
            .outerjoin(
                TuitionFee,
                and_(
                    TuitionFee.class_id == Enrollment.class_id,
                    TuitionFee.school_year_id == Enrollment.school_year_id,
                ),
            )
            .outerjoin(paid_sq, paid_sq.c.eid == Enrollment.id)
            .where(Enrollment.school_year_id == year_id, Enrollment.status == ENROLLMENT_ACTIVE)
        )
        if class_id:
            stmt = stmt.where(Enrollment.class_id == class_id)
        for term in query.split():
            like = f"%{term}%"
            stmt = stmt.where(
                or_(
                    Student.last_name.ilike(like),
                    Student.first_name.ilike(like),
                    Student.matricule.ilike(like),
                    Student.guardian_name.ilike(like),
                    Student.guardian_phone.ilike(like),
                )
            )
        rows: list[BalanceRow] = []
        with self._db.session_scope() as session:
            for enrollment_id, s, klass, fee, paid in session.execute(stmt):
                due, paid_value = int(fee or 0), int(paid or 0)
                row_status = compute_status(due, paid_value)
                if status and row_status != status:
                    continue
                rows.append(
                    BalanceRow(
                        enrollment_id=enrollment_id,
                        student_id=s.id,
                        matricule=s.matricule,
                        last_name=s.last_name,
                        first_name=s.first_name,
                        gender=s.gender,
                        birth_date=s.birth_date,
                        birth_place=s.birth_place,
                        phone=s.phone,
                        address=s.address,
                        guardian_name=s.guardian_name,
                        guardian_phone=s.guardian_phone,
                        guardian_address=s.guardian_address,
                        class_id=klass.id,
                        class_name=klass.name,
                        due=due,
                        paid=paid_value,
                        remaining=max(due - paid_value, 0),
                        status=row_status,
                        fee_defined=fee is not None,
                    )
                )
        rows.sort(key=lambda r: (r.class_name, r.last_name.lower(), r.first_name.lower()))
        return rows

    def unpaid(self, year_id: int, *, class_id: int | None = None, query: str = "") -> list[BalanceRow]:
        rows = [r for r in self.balances(year_id, class_id=class_id, query=query) if r.remaining > 0]
        rows.sort(key=lambda r: (-r.remaining, r.student_name.lower()))
        return rows

    # ------------------------------------------------------------ rapport
    def build_report(self, filters: ReportFilters) -> ReportResult:
        if filters.status and filters.status not in PAYMENT_STATUSES:
            raise ValueError("Statut inconnu")
        with self._db.session_scope() as session:
            year = session.get(SchoolYear, filters.year_id)
            klass = session.get(SchoolClass, filters.class_id) if filters.class_id else None
            student = session.get(Student, filters.student_id) if filters.student_id else None
            year_label = year.label if year else ""
            class_name = klass.name if klass else None
            student_name = student.full_name if student else None

        payments = self._payments.list_payments(
            year_id=filters.year_id,
            class_id=filters.class_id,
            date_from=filters.date_from,
            date_to=filters.date_to,
            payment_method=filters.payment_method,
            student_id=filters.student_id,
            include_cancelled=False,
        )
        balances = self.balances(filters.year_id, class_id=filters.class_id, status=filters.status)
        if filters.student_id:
            balances = [b for b in balances if b.student_id == filters.student_id]
        if filters.status:
            allowed = {b.enrollment_id for b in balances}
            payments = [p for p in payments if p.enrollment_id in allowed]

        by_method: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        by_class: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        by_month: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for p in payments:
            for bucket, key in ((by_method, p.payment_method), (by_class, p.class_name),
                                (by_month, p.payment_date.strftime("%Y-%m"))):
                bucket[key][0] += 1
                bucket[key][1] += p.amount

        status_counts = {s: 0 for s in PAYMENT_STATUSES}
        for b in balances:
            status_counts[b.status] += 1

        unpaid = sorted((b for b in balances if b.remaining > 0),
                        key=lambda b: (-b.remaining, b.student_name.lower()))
        return ReportResult(
            filters=filters,
            year_label=year_label,
            class_name=class_name,
            total_collected=sum(p.amount for p in payments),
            payments_count=len(payments),
            payers_count=len({p.enrollment_id for p in payments}),
            total_due=sum(b.due for b in balances),
            total_paid=sum(b.paid for b in balances),
            total_remaining=sum(b.remaining for b in balances),
            status_counts=status_counts,
            by_method=sorted(((k, v[0], v[1]) for k, v in by_method.items()), key=lambda x: -x[2]),
            by_class=sorted(((k, v[0], v[1]) for k, v in by_class.items()), key=lambda x: x[0]),
            by_month=[(month_label(k), v[0], v[1]) for k, v in sorted(by_month.items())],
            balances=balances,
            unpaid=unpaid,
            payments=payments,
            student_name=student_name,
        )

    # ------------------------------------------------------------ tableau de bord
    def students_per_class(self, year_id: int) -> list[tuple[str, int]]:
        """Effectif (inscriptions actives) de chaque classe, dans l'ordre du cursus."""
        with self._db.session_scope() as session:
            rows = session.execute(
                select(SchoolClass, func.count(Enrollment.id))
                .join(Enrollment, Enrollment.class_id == SchoolClass.id)
                .where(Enrollment.school_year_id == year_id, Enrollment.status == ENROLLMENT_ACTIVE)
                .group_by(SchoolClass.id)).all()
            return [(klass.name, int(n)) for klass, n in sorted(rows, key=lambda r: class_sort_key(r[0]))]

    def dashboard(self, year_id: int | None = None) -> DashboardStats:
        with self._db.session_scope() as session:
            if year_id is None:
                year = session.scalar(select(SchoolYear).where(SchoolYear.is_active.is_(True)))
            else:
                year = session.get(SchoolYear, year_id)
            if year is None:
                return DashboardStats(None, None, 0, 0, 0, 0, 0, 0, 0, [], [])
            year_id, year_label = year.id, year.label

            monthly_rows = session.execute(
                select(func.strftime("%Y-%m", Payment.payment_date), func.sum(Payment.amount))
                .join(Enrollment, Enrollment.id == Payment.enrollment_id)
                .where(Enrollment.school_year_id == year_id, Payment.is_cancelled.is_(False))
                .group_by(func.strftime("%Y-%m", Payment.payment_date))
                .order_by(func.strftime("%Y-%m", Payment.payment_date))
            ).all()
            total_collected = int(
                session.scalar(
                    select(func.coalesce(func.sum(Payment.amount), 0))
                    .join(Enrollment, Enrollment.id == Payment.enrollment_id)
                    .where(Enrollment.school_year_id == year_id, Payment.is_cancelled.is_(False))
                )
                or 0
            )
            classes = {c.name: c for c in session.scalars(select(SchoolClass))}

        balances = self.balances(year_id)
        per_class: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for b in balances:
            per_class[b.class_name][0] += b.paid
            per_class[b.class_name][1] += b.remaining
        ordered = sorted(per_class, key=lambda name: class_sort_key(classes[name]) if name in classes else (99, name))

        return DashboardStats(
            year_id=year_id,
            year_label=year_label,
            enrolled_count=len(balances),
            paid_count=sum(1 for b in balances if b.status == PAYMENT_STATUS_PAID),
            partial_count=sum(1 for b in balances if b.status == PAYMENT_STATUS_PARTIAL),
            unpaid_count=sum(1 for b in balances if b.status == PAYMENT_STATUS_UNPAID),
            total_due=sum(b.due for b in balances),
            total_collected=total_collected,
            total_remaining=sum(b.remaining for b in balances),
            monthly=[(month_label(k), int(v or 0)) for k, v in monthly_rows if k],
            by_class=[(name, per_class[name][0], per_class[name][1]) for name in ordered],
        )
