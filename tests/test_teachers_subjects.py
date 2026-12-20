"""Phase 5 : enseignants, matières, attributions (coefficients), professeur principal, classes."""

from __future__ import annotations

from datetime import date

import pytest
from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication, QMessageBox

from app.config.constants import ROLE_SECRETARY, ROLE_TEACHER
from app.exceptions import BusinessRuleError, NotFoundError, PermissionDeniedError, ValidationError
from app.models import ClassSubject, Grade, Term
from app.services.subject_service import format_coefficient, parse_coefficient
from app.services.teacher_service import TeacherData


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def messages(monkeypatch):
    seen = []
    for kind in ("warning", "critical", "information"):
        monkeypatch.setattr(QMessageBox, kind,
                            lambda _p, title, text, *a, k=kind, **kw: seen.append((k, f"{title}: {text}"))
                            or QMessageBox.StandardButton.Ok)
    return seen


@pytest.fixture
def subjects(services, admin):
    math = services.subjects.create_subject(admin, "math", "Mathématiques")
    french = services.subjects.create_subject(admin, "FR", "Français")
    return {"math": math, "fr": french}


@pytest.fixture
def teacher(services, admin, subjects):
    return services.teachers.create(admin, TeacherData(
        "ENS-0001", "Agbeko", "Komla", "M", "90 11 22 33", "komla@ecole.tg", "Lomé",
        (subjects["math"].id,)))


def _user(services, admin, username, role):
    services.users.create_user(admin, username, username.title(), role, "motdepasse1")
    return services.auth.authenticate(username, "motdepasse1")


# ----------------------------------------------------------------- enseignants
def test_create_teacher_with_subjects(services, admin, teacher, subjects):
    assert teacher.matricule == "ENS-0001" and teacher.phone == "90112233"
    assert teacher.subjects == "Mathématiques" and teacher.subject_ids == (subjects["math"].id,)
    assert services.teachers.suggest_matricule() == "ENS-0002"
    assert services.teachers.count() == 1


@pytest.mark.parametrize("field, value, message", [
    ("matricule", "", "Matricule"), ("last_name", " ", "Nom"), ("email", "pas-un-mail", "invalide"),
    ("phone", "12", "invalide"),
])
def test_teacher_validation(services, admin, field, value, message):
    data = dict(matricule="ENS-9", last_name="A", first_name="B")
    data[field] = value
    with pytest.raises(ValidationError, match=message):
        services.teachers.create(admin, TeacherData(**data))


def test_teacher_matricule_is_unique(services, admin, teacher):
    with pytest.raises(ValidationError, match="déjà utilisé"):
        services.teachers.create(admin, TeacherData("ens-0001", "Autre", "Prof"))


def test_update_and_search_teachers(services, admin, teacher, subjects):
    services.teachers.update(admin, teacher.id, TeacherData(
        "ENS-0001", "Agbeko", "Komla", email="k@ecole.tg", subject_ids=(subjects["math"].id, subjects["fr"].id)))
    assert services.teachers.get(teacher.id).subjects == "Français, Mathématiques"
    assert [t.id for t in services.teachers.list_teachers("français")] == [teacher.id]
    assert services.teachers.list_teachers("inconnu") == []


def test_deactivated_teacher_is_hidden_by_default(services, admin, teacher):
    services.teachers.set_active(admin, teacher.id, False)
    assert services.teachers.list_teachers() == []
    assert len(services.teachers.list_teachers(include_inactive=True)) == 1


def test_teacher_management_permission(services, admin, cashier_user, teacher):
    with pytest.raises(PermissionDeniedError):
        services.teachers.create(cashier_user, TeacherData("ENS-5", "X", "Y"))
    secretary = _user(services, admin, "secretaire", ROLE_SECRETARY)
    services.teachers.create(secretary, TeacherData("ENS-5", "Xavier", "Yao"))


def test_teacher_deletion_is_blocked_by_history(services, admin, teacher, setup, subjects):
    services.subjects.set_assignment(admin, setup["year"].id, setup["c4"].id, subjects["math"].id, teacher.id, 4)
    with pytest.raises(BusinessRuleError, match="attribution"):
        services.teachers.delete(admin, teacher.id)
    free = services.teachers.create(admin, TeacherData("ENS-7", "Libre", "Prof"))
    services.teachers.delete(admin, free.id)
    with pytest.raises(NotFoundError):
        services.teachers.get(free.id)


# ----------------------------------------------------------------- matières
def test_subject_crud_and_uniqueness(services, admin, subjects):
    assert subjects["math"].code == "MATH"
    with pytest.raises(ValidationError, match="code"):
        services.subjects.create_subject(admin, "Math", "Algèbre")
    with pytest.raises(ValidationError, match="nom"):
        services.subjects.create_subject(admin, "ALG", "mathématiques")
    services.subjects.update_subject(admin, subjects["fr"].id, "FRA", "Français", False)
    assert [s.code for s in services.subjects.list_subjects(include_inactive=False)] == ["MATH"]
    services.subjects.delete_subject(admin, subjects["fr"].id)
    assert len(services.subjects.list_subjects()) == 1


def test_used_subject_cannot_be_deleted(services, admin, setup, subjects):
    services.subjects.set_assignment(admin, setup["year"].id, setup["c4"].id, subjects["math"].id, None, 2)
    with pytest.raises(BusinessRuleError, match="utilisée"):
        services.subjects.delete_subject(admin, subjects["math"].id)


# ----------------------------------------------------------------- attributions et coefficients
@pytest.mark.parametrize("raw, expected", [(2, 2.0), ("2,5", 2.5), ("1.5", 1.5), (0.5, 0.5)])
def test_parse_coefficient(raw, expected):
    assert parse_coefficient(raw) == expected


@pytest.mark.parametrize("raw", [0, -1, 21, "abc", True])
def test_invalid_coefficients(raw):
    with pytest.raises(ValidationError):
        parse_coefficient(raw)


def test_format_coefficient():
    assert format_coefficient(2.0) == "2" and format_coefficient(2.5) == "2,5"


def test_set_assignment_creates_then_updates(services, admin, setup, subjects, teacher):
    year, c4 = setup["year"].id, setup["c4"].id
    first = services.subjects.set_assignment(admin, year, c4, subjects["math"].id, teacher.id, 4, 5)
    second = services.subjects.set_assignment(admin, year, c4, subjects["math"].id, None, "3,5")
    assert first.id == second.id and second.coefficient == 3.5
    assert second.teacher_id == teacher.id  # l'enseignant de la classe a toutes les matières
    services.subjects.set_assignment(admin, year, c4, subjects["fr"].id, teacher.id, 3)
    rows = services.subjects.list_assignments(year, c4)
    assert [(r.subject_name, r.coefficient) for r in rows] == [("Français", 3.0), ("Mathématiques", 3.5)]
    assert [r.class_name for r in services.teachers.assignments(teacher.id)] == ["4e A", "4e A"]
    assert services.teachers.get(teacher.id).classes == "4e A"


def test_assignment_rejects_inactive_teacher_and_bad_hours(services, admin, setup, subjects, teacher):
    year, c4 = setup["year"].id, setup["c4"].id
    with pytest.raises(ValidationError, match="horaire"):
        services.subjects.set_assignment(admin, year, c4, subjects["math"].id, teacher.id, 2, 50)
    services.teachers.set_active(admin, teacher.id, False)
    with pytest.raises(BusinessRuleError, match="désactivé"):
        services.subjects.set_assignment(admin, year, c4, subjects["math"].id, teacher.id, 2)


def test_assignment_with_grades_cannot_be_removed(services, admin, enrolled, subjects, database):
    a = services.subjects.set_assignment(admin, enrolled["year"].id, enrolled["c4"].id, subjects["math"].id, None, 2)
    with database.session_scope() as session:
        term = Term(school_year_id=enrolled["year"].id, number=9, label="T9")
        session.add(term)
        session.flush()
        session.add(Grade(enrollment_id=enrolled["enrollment"].id, class_subject_id=a.id, term_id=term.id,
                          evaluation_type="devoir", score=6))
    with pytest.raises(BusinessRuleError, match="notes"):
        services.subjects.remove_assignment(admin, a.id)


def test_remove_and_copy_assignments(services, admin, setup, subjects, teacher):
    year, c4 = setup["year"].id, setup["c4"].id
    math = services.subjects.set_assignment(admin, year, c4, subjects["math"].id, teacher.id, 4)
    services.subjects.set_assignment(admin, year, c4, subjects["fr"].id, None, 3)
    next_year = services.school.create_year(admin, "2027-2028", date(2027, 9, 1), date(2028, 7, 31))
    assert services.subjects.copy_assignments(admin, year, next_year.id) == 2
    assert services.subjects.copy_assignments(admin, year, next_year.id) == 0  # rien d'écrasé
    copied = services.subjects.list_assignments(next_year.id, c4)
    assert {(r.subject_name, r.coefficient, r.teacher_id) for r in copied} == {
        ("Mathématiques", 4.0, teacher.id), ("Français", 3.0, teacher.id)}
    services.subjects.remove_assignment(admin, math.id)
    assert [r.subject_name for r in services.subjects.list_assignments(year, c4)] == ["Français"]
    with pytest.raises(ValidationError):
        services.subjects.copy_assignments(admin, year, year)


def test_assignment_requires_school_setup(services, admin, cashier_user, setup, subjects):
    with pytest.raises(PermissionDeniedError):
        services.subjects.set_assignment(cashier_user, setup["year"].id, setup["c4"].id, subjects["math"].id, None, 1)


# ----------------------------------------------------------------- classes
def test_head_teacher_is_kept_unless_changed(services, admin, teacher):
    klass = services.school.create_class(admin, "6ème A", "6ème", head_teacher_id=teacher.id)
    assert services.school.head_teachers() == {klass.id: "AGBEKO Komla"}
    services.school.update_class(admin, klass.id, "6ème A", "6ème", None, 45, True)  # sans le préciser
    assert services.school.get_class(klass.id).head_teacher_id == teacher.id
    services.school.update_class(admin, klass.id, "6ème A", "6ème", None, 45, True, None)
    assert services.school.head_teachers() == {}


def test_class_deletion_rules(services, admin, enrolled):
    with pytest.raises(BusinessRuleError, match="inscription"):
        services.school.delete_class(admin, enrolled["c4"].id)
    empty = services.school.create_class(admin, "5ème Z", "5ème")
    assert services.school.class_deletion_blockers(empty.id) == []
    services.school.delete_class(admin, empty.id)
    assert all(c.id != empty.id for c in services.school.list_classes())


def test_fees_are_reserved_to_fee_managers(services, admin, setup):
    secretary = _user(services, admin, "secretaire", ROLE_SECRETARY)
    with pytest.raises(PermissionDeniedError):
        services.tuition.set_fee(secretary, setup["c4"].id, setup["year"].id, 100_000)


def test_export_teachers_and_class_list(services, admin, teacher, enrolled, qapp):
    from app.views.classes_window import ClassStudentsDialog
    from app.views.teachers_window import TEACHER_COLUMNS

    path = services.exports.export_table(admin, "enseignants", "Liste des enseignants", TEACHER_COLUMNS,
                                         [["ENS-0001", "AGBEKO", "Komla", "", "", "", "", "Maths", "", "Actif"]])
    assert load_workbook(path).active["A4"].value == "ENS-0001"
    klass = services.school.get_class(enrolled["c4"].id)
    dialog = ClassStudentsDialog(services, admin, klass)
    assert dialog.table.row_count() == 1
    assert dialog.export("csv").read_text(encoding="utf-8-sig").count("ELV-001") == 1


# ----------------------------------------------------------------- écrans
def test_pages_build_and_teacher_flow(qapp, services, admin, setup, subjects, teacher, messages, monkeypatch):
    from app.views import main_window, subjects_window, teachers_window

    window = main_window.MainWindow(services, admin)
    for key in ("teachers", "subjects", "school"):
        window.navigate(key)
    teachers_page = window.pages["teachers"]
    assert teachers_page.table.row_count() == 1
    dialog = teachers_window.TeacherDetailsDialog(services, admin, teacher.id)
    assert dialog.fields["classes"].text() == "—"

    form = teachers_window.TeacherDialog(services, admin)
    form.last_name.setText("Nouveau")
    form.first_name.setText("Prof")
    subjects_window.select_combo_value(form.klass, setup["c4"].id)
    form.save()
    assert form.saved_id and services.teachers.get(form.saved_id).classes == "4e A"

    tab = window.pages["subjects"].assignments_tab
    tab.refresh()
    assignment = subjects_window.AssignmentDialog(services, admin, setup["year"].id, setup["c4"].id)
    assignment.coefficient.setValue(2.5)
    assignment.save()
    tab.refresh()
    assert tab.table.row_count() == 1 and "2,5" in tab.total.text()
    assert not [m for m in messages if m[0] == "critical"], messages
    window.close()


def test_navigation_for_new_roles(qapp, services, admin):
    from app.views.main_window import MainWindow

    secretary = _user(services, admin, "secretaire", ROLE_SECRETARY)
    keys = {e.key for e in MainWindow(services, secretary).entries}
    assert {"teachers", "subjects", "school", "students"} <= keys
    assert not {"payments", "fees", "reports", "receipts"} & keys
    teacher = _user(services, admin, "prof", ROLE_TEACHER)
    assert "teachers" not in {e.key for e in MainWindow(services, teacher).entries}


def test_class_subject_unique_in_database(services, admin, setup, subjects, database):
    services.subjects.set_assignment(admin, setup["year"].id, setup["c4"].id, subjects["math"].id, None, 2)
    with database.session_scope() as session:
        assert session.query(ClassSubject).count() == 1
