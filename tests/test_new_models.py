"""Contraintes et relations des tables ajoutées en version 2 du schéma."""

from __future__ import annotations

from datetime import date, time

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.config.constants import DEFAULT_SUBJECTS, ROLE_SECRETARY, ROLE_TEACHER
from app.database.init_db import initialize_database
from app.models import (
    Attendance,
    ClassSubject,
    Enrollment,
    EquipmentMovement,
    Grade,
    LibraryBook,
    LibraryLoan,
    ReportCard,
    SchoolEquipment,
    Subject,
    Teacher,
    Term,
    TimetableSlot,
    User,
)
from app.models.term import default_terms


@pytest.fixture
def teacher(session):
    t = Teacher(matricule="ENS-001", last_name="Agbeko", first_name="Komla", gender="M")
    session.add(t)
    session.commit()
    return t


@pytest.fixture
def subject(session):
    s = Subject(code="MATH", name="Mathématiques")
    session.add(s)
    session.commit()
    return s


@pytest.fixture
def term(session, school_year):
    t = Term(school_year_id=school_year.id, number=1, label="Trimestre 1")
    session.add(t)
    session.commit()
    return t


@pytest.fixture
def assignment(session, school_year, school_class, subject, teacher):
    a = ClassSubject(school_year_id=school_year.id, class_id=school_class.id, subject_id=subject.id,
                     teacher_id=teacher.id, coefficient=4)
    session.add(a)
    session.commit()
    return a


@pytest.fixture
def enrollment(session, student, school_class, school_year):
    e = Enrollment(student_id=student.id, class_id=school_class.id, school_year_id=school_year.id)
    session.add(e)
    session.commit()
    return e


def rejected(session, obj) -> None:
    session.add(obj)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


# ----------------------------------------------------------------- enseignants, matières
def test_teacher_subjects_and_unique_matricule(session, teacher, subject):
    teacher.subjects.append(subject)
    session.commit()
    assert session.get(Teacher, teacher.id).subjects == [subject]
    assert teacher.full_name == "AGBEKO Komla"
    rejected(session, Teacher(matricule="ENS-001", last_name="X", first_name="Y"))


def test_head_teacher_is_cleared_when_teacher_is_deleted(session, school_class, teacher):
    school_class.head_teacher_id = teacher.id
    session.commit()
    session.delete(teacher)
    session.commit()
    session.expire_all()
    assert school_class.head_teacher_id is None


def test_assignment_is_unique_per_class_subject_year_and_coefficient_positive(
        session, assignment, school_year, school_class, subject):
    rejected(session, ClassSubject(school_year_id=school_year.id, class_id=school_class.id,
                                   subject_id=subject.id, coefficient=2))
    other = Subject(code="FR", name="Français")
    session.add(other)
    session.commit()
    rejected(session, ClassSubject(school_year_id=school_year.id, class_id=school_class.id,
                                   subject_id=other.id, coefficient=0))


# ----------------------------------------------------------------- trimestres, notes, bulletins
def test_default_terms_cover_the_school_year(school_year):
    terms = default_terms(school_year)
    assert [t.label for t in terms] == ["Trimestre 1", "Trimestre 2", "Trimestre 3"]
    assert terms[0].start_date == school_year.start_date and terms[2].end_date == school_year.end_date
    assert terms[0].end_date == date(2026, 12, 31) and terms[1].start_date == date(2027, 1, 1)
    assert terms[1].end_date == date(2027, 3, 31) and terms[2].start_date == date(2027, 4, 1)


def test_term_number_is_unique_per_year(session, term, school_year):
    rejected(session, Term(school_year_id=school_year.id, number=1, label="Doublon"))


def test_grade_score_must_be_within_range(session, enrollment, assignment, term):
    base = dict(enrollment_id=enrollment.id, class_subject_id=assignment.id, term_id=term.id)
    good = Grade(**base, evaluation_type="devoir", score=7.5)
    session.add(good)
    session.commit()
    assert good.max_score == 10 and good.normalized_score == 7.5
    on_20 = Grade(**base, evaluation_type="interrogation", score=15, max_score=20)
    session.add(on_20)
    session.commit()
    assert on_20.normalized_score == 7.5
    rejected(session, Grade(**base, evaluation_type="devoir", score=21))
    rejected(session, Grade(**base, evaluation_type="devoir", score=-1))
    rejected(session, Grade(**base, evaluation_type="examen", score=10))


def test_one_report_card_per_enrollment_and_term(session, enrollment, term):
    session.add(ReportCard(enrollment_id=enrollment.id, term_id=term.id, average=14.25, rank=3, class_size=40))
    session.commit()
    rejected(session, ReportCard(enrollment_id=enrollment.id, term_id=term.id))


def test_enrollment_with_grades_cannot_be_deleted(session, enrollment, assignment, term):
    session.add(Grade(enrollment_id=enrollment.id, class_subject_id=assignment.id, term_id=term.id,
                      evaluation_type="composition", score=6))
    session.commit()
    session.delete(enrollment)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


# ----------------------------------------------------------------- emploi du temps, absences
def test_timetable_slot_times_and_weekday(session, school_year, school_class, subject, teacher):
    base = dict(school_year_id=school_year.id, class_id=school_class.id, subject_id=subject.id,
                teacher_id=teacher.id, room="Salle 2")
    slot = TimetableSlot(**base, weekday=1, start_time=time(8), end_time=time(10))
    session.add(slot)
    session.commit()
    assert session.get(TimetableSlot, slot.id).start_time == time(8)
    rejected(session, TimetableSlot(**base, weekday=1, start_time=time(10), end_time=time(8)))
    rejected(session, TimetableSlot(**base, weekday=8, start_time=time(8), end_time=time(9)))


def test_attendance_kind_and_lateness(session, enrollment):
    late = Attendance(enrollment_id=enrollment.id, kind="late", event_date=date(2026, 10, 5),
                      event_time=time(7, 40), minutes_late=10, reason="Transport")
    session.add(late)
    session.commit()
    assert late.kind_label == "Retard" and late.is_justified is False
    rejected(session, Attendance(enrollment_id=enrollment.id, kind="sortie", event_date=date(2026, 10, 5)))
    rejected(session, Attendance(enrollment_id=enrollment.id, kind="late", event_date=date(2026, 10, 5),
                                 minutes_late=0))


# ----------------------------------------------------------------- bibliothèque, matériel
def test_library_loan_dates_and_book_copies(session, student):
    book = LibraryBook(code="LIV-001", title="Une si longue lettre", author="Mariama Bâ", copies=2)
    session.add(book)
    session.commit()
    session.add(LibraryLoan(book_id=book.id, student_id=student.id, loan_date=date(2026, 10, 1),
                            due_date=date(2026, 10, 15)))
    session.commit()
    assert len(session.get(LibraryBook, book.id).loans) == 1
    rejected(session, LibraryLoan(book_id=book.id, student_id=student.id, loan_date=date(2026, 10, 1),
                                  due_date=date(2026, 9, 30)))
    rejected(session, LibraryBook(code="LIV-002", title="Négatif", copies=-1))


def test_equipment_condition_quantity_and_movements(session):
    item = SchoolEquipment(code="MAT-001", name="Tables-bancs", quantity=30, condition="good")
    session.add(item)
    session.commit()
    assert item.condition_label == "Bon état"
    session.add(EquipmentMovement(equipment_id=item.id, movement_type="in", quantity=5))
    session.commit()
    assert [m.quantity for m in session.get(SchoolEquipment, item.id).movements] == [5]
    rejected(session, SchoolEquipment(code="MAT-002", name="Craies", quantity=-3))
    rejected(session, SchoolEquipment(code="MAT-003", name="Bancs", condition="cassé"))
    rejected(session, EquipmentMovement(equipment_id=item.id, movement_type="out", quantity=0))
    rejected(session, EquipmentMovement(equipment_id=item.id, movement_type="vol", quantity=1))


# ----------------------------------------------------------------- utilisateurs
@pytest.mark.parametrize("role", [ROLE_TEACHER, ROLE_SECRETARY])
def test_new_roles_are_accepted(session, role):
    user = User(username=f"u_{role}", password_hash="h", full_name="X", role=role)
    session.add(user)
    session.commit()
    assert user.ui_theme == "light"
    assert user.role_label in ("Enseignant", "Secrétaire")


def test_user_theme_is_checked(session):
    rejected(session, User(username="t", password_hash="h", full_name="X", role="admin", ui_theme="violet"))


# ----------------------------------------------------------------- données de référence
def test_reference_data_creates_subjects_and_terms(database):
    initialize_database(database)  # seed_reference=True (comme au démarrage)
    with database.session_scope() as session:
        assert len(session.scalars(select(Subject)).all()) == len(DEFAULT_SUBJECTS)
        years = {t.school_year_id for t in session.scalars(select(Term))}
        assert years and all(
            len(session.scalars(select(Term).where(Term.school_year_id == y)).all()) == 3 for y in years)
    initialize_database(database)  # idempotent
    with database.session_scope() as session:
        assert len(session.scalars(select(Subject)).all()) == len(DEFAULT_SUBJECTS)


def test_creating_a_school_year_creates_its_terms(services, admin):
    year = services.school.create_year(admin, "2030-2031", date(2030, 9, 1), date(2031, 7, 31))
    with services.database.session_scope() as session:
        labels = session.scalars(select(Term.label).where(Term.school_year_id == year.id).order_by(Term.number))
        assert list(labels) == ["Trimestre 1", "Trimestre 2", "Trimestre 3"]
