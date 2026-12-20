"""Cours primaire : une classe = un seul enseignant, et une année scolaire complète vue par le directeur."""

from __future__ import annotations

from datetime import date

import pytest

from app.config.constants import PRIMARY_LEVELS, ROLE_DIRECTOR, ROLE_TEACHER
from app.database.init_db import initialize_database
from app.exceptions import BusinessRuleError, PermissionDeniedError
from app.services.payment_service import PaymentInput
from app.services.student_service import StudentData
from app.services.teacher_service import TeacherData

TODAY = date(2026, 12, 20)


@pytest.fixture
def ecole(services, database):
    """Base neuve telle que livrée (CP1 à CM2, matières, années), avec 6 enseignants."""
    initialize_database(database, today=TODAY)
    admin = services.auth.authenticate("admin", "admin123")
    year = services.school.get_active_year()
    classes = {c.name: c for c in services.school.list_classes()}
    assert list(classes) == list(PRIMARY_LEVELS) and year.label == "2026-2027"
    teachers = {}
    for name in PRIMARY_LEVELS:
        teachers[name] = services.teachers.create(
            admin, TeacherData(services.teachers.suggest_matricule(), f"Maître{name}", "Kossi"))
        services.school.move_teacher(admin, teachers[name].id, None, classes[name].id)
        assert services.subjects.assign_all_subjects(admin, year.id, classes[name].id) == 12
    return dict(admin=admin, year=year, classes=classes, teachers=teachers)


def _teachers_of(services, year_id, class_id):
    return {a.teacher_id for a in services.subjects.list_assignments(year_id, class_id)}


def test_class_teacher_has_every_subject(services, ecole):
    for name, klass in ecole["classes"].items():
        assert _teachers_of(services, ecole["year"].id, klass.id) == {ecole["teachers"][name].id}
        assert services.teachers.get(ecole["teachers"][name].id).classes == name
    assert services.subjects.assign_all_subjects(ecole["admin"], ecole["year"].id, ecole["classes"]["CP1"].id) == 0


def test_second_teacher_is_refused(services, ecole):
    cp1, other, year = ecole["classes"]["CP1"], ecole["teachers"]["CP2"], ecole["year"]
    subject = services.subjects.list_assignments(year.id, cp1.id)[0].subject_id
    with pytest.raises(BusinessRuleError, match="a déjà son enseignant"):
        services.subjects.set_assignment(ecole["admin"], year.id, cp1.id, subject, other.id, 1)
    with pytest.raises(BusinessRuleError, match="a déjà son enseignant"):
        services.timetable.save_slot(ecole["admin"], year.id, cp1.id, subject, other.id, 1, "8:00", "9:00")


def test_changing_teacher_updates_this_year_but_not_the_past(services, ecole):
    admin, cp1 = ecole["admin"], ecole["classes"]["CP1"]
    years = {y.label: y for y in services.school.list_years()}
    old, new = ecole["teachers"]["CP1"], services.teachers.create(admin, TeacherData("ENS-99", "Nouveau", "Afi"))
    subject = services.subjects.list_assignments(ecole["year"].id, cp1.id)[0].subject_id
    services.subjects.set_assignment(admin, years["2025-2026"].id, cp1.id, subject, old.id, 1)
    services.timetable.save_slot(admin, ecole["year"].id, cp1.id, subject, None, 1, "7:00", "8:00")
    services.school.move_teacher(admin, new.id, None, cp1.id)
    assert _teachers_of(services, ecole["year"].id, cp1.id) == {new.id}
    assert [s.teacher_id for s in services.timetable.list_slots(ecole["year"].id, class_id=cp1.id)] == [new.id]
    assert _teachers_of(services, years["2025-2026"].id, cp1.id) == {old.id}
    terms = services.grades.list_terms(years["2025-2026"].id)
    past = services.grades.class_results(admin, cp1.id, years["2025-2026"].id, terms[0].id)
    assert past.head_teacher == old.full_name  # ancien bulletin : enseignant de l'époque


def test_teacher_busy_elsewhere_is_refused(services, ecole):
    admin, year, classes = ecole["admin"], ecole["year"], ecole["classes"]
    subject = services.subjects.list_assignments(year.id, classes["CP1"].id)[0].subject_id
    for name in ("CP1", "CP2"):
        services.timetable.save_slot(admin, year.id, classes[name].id, subject, None, 1, "7:00", "8:00")
    with pytest.raises(BusinessRuleError, match="fait déjà cours en CP1 le lundi"):
        services.school.move_teacher(admin, ecole["teachers"]["CP1"].id, None, classes["CP2"].id)
    assert _teachers_of(services, year.id, classes["CP2"].id) == {ecole["teachers"]["CP2"].id}


def test_inactive_teacher_is_refused(services, ecole):
    gone = services.teachers.create(ecole["admin"], TeacherData("ENS-98", "Parti", "Yao"))
    services.teachers.set_active(ecole["admin"], gone.id, False)
    with pytest.raises(BusinessRuleError, match="désactivé"):
        services.school.move_teacher(ecole["admin"], gone.id, None, ecole["classes"]["CP1"].id)


def test_full_school_year(services, ecole):
    """Le directeur : frais, inscriptions, paiements, notes sur 10, bulletins, puis rentrée suivante."""
    admin, year, classes = ecole["admin"], ecole["year"], ecole["classes"]
    services.tuition.set_fees(admin, year.id, {c.id: "60000" for c in classes.values()}, "Scolarité annuelle")
    pupils = {}
    for name, klass in classes.items():
        for i in range(3):
            s = services.students.create_student(admin, StudentData(
                services.students.suggest_matricule(), f"Élève{name}{i}", "Ama", gender="F"))
            pupils[(name, i)] = (s.id, services.enrollments.enroll(admin, s.id, klass.id, year.id, date(2026, 9, 14)).id)

    # Finances : un élève solde, un paie une partie, un ne paie rien.
    for i, amount in ((0, 60_000), (1, 25_000)):
        services.payments.record_payment(admin, PaymentInput(
            pupils[("CP1", i)][1], amount, "Espèces", "Parent", None, date(2026, 10, 5), None, b"x", b"x"))
    assert services.enrollments.balance(pupils[("CP1", 0)][1]).remaining == 0
    assert services.enrollments.balance(pupils[("CP1", 1)][1]).remaining == 35_000
    with pytest.raises(BusinessRuleError):
        services.payments.record_payment(admin, PaymentInput(
            pupils[("CP1", 1)][1], 40_000, "Espèces", "Parent", None, date(2026, 10, 6), None, b"x", b"x"))

    # Notes : la maîtresse du CP1 saisit toutes les matières de sa classe, et seulement de sa classe.
    services.users.create_user(admin, "maitre.cp1", "Maître CP1", ROLE_TEACHER, "motdepasse1",
                               teacher_id=ecole["teachers"]["CP1"].id)
    maitre = services.auth.authenticate("maitre.cp1", "motdepasse1")
    scores = {pupils[("CP1", 0)][1]: "9", pupils[("CP1", 1)][1]: "6,5", pupils[("CP1", 2)][1]: "4"}
    terms = services.grades.list_terms(year.id)
    for term in terms:
        for a in services.subjects.list_assignments(year.id, classes["CP1"].id):
            services.grades.save_evaluation(maitre, a.id, term.id, "composition", "Composition",
                                            term.start_date, 10, scores)
    foreign = services.subjects.list_assignments(year.id, classes["CP2"].id)[0]
    with pytest.raises(PermissionDeniedError):
        services.grades.save_evaluation(maitre, foreign.id, terms[0].id, "devoir", "D", terms[0].start_date, 10, {})

    services.users.create_user(admin, "directeur", "Directeur", ROLE_DIRECTOR, "motdepasse1")
    directeur = services.auth.authenticate("directeur", "motdepasse1")
    result = services.report_cards.generate(directeur, classes["CP1"].id, year.id, terms[2].id)
    assert result.count == 3 and result.class_pdf.read_bytes().startswith(b"%PDF")
    _, cards = services.report_cards.build_cards(directeur, classes["CP1"].id, year.id, terms[2].id)
    assert [(c.average, c.annual_average, c.rank) for _, c in cards] == [(9, 9, "1er"), (6.5, 6.5, "2e"), (4, 4, "3e")]
    assert cards[0][1].head_teacher == ecole["teachers"]["CP1"].full_name
    assert {line.teacher for line in cards[0][1].lines} == {None}  # nom écrit une seule fois, en tête

    # Rentrée suivante : matières recopiées, avec l'enseignant de chaque classe.
    following = next(y for y in services.school.list_years() if y.label == "2027-2028")
    assert services.subjects.copy_assignments(admin, year.id, following.id) == 6 * 12
    for name, klass in classes.items():
        assert _teachers_of(services, following.id, klass.id) == {ecole["teachers"][name].id}
