"""Phase 7 : emplois du temps, conflits (classe, enseignant, salle), affichage et exports."""

from __future__ import annotations

import re

from datetime import date, time

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from app.config.constants import ROLE_SECRETARY, ROLE_TEACHER
from app.exceptions import BusinessRuleError, PermissionDeniedError, ValidationError
from app.services.teacher_service import TeacherData
from app.services.timetable_service import parse_time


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
def school(services, admin):
    year = services.school.create_year(admin, "2026-2027", date(2026, 9, 1), date(2027, 7, 31), make_active=True)
    a = services.school.create_class(admin, "6ème A", "6ème")
    b = services.school.create_class(admin, "6ème B", "6ème")
    math = services.subjects.create_subject(admin, "MATH", "Mathématiques")
    fr = services.subjects.create_subject(admin, "FR", "Français")
    x = services.teachers.create(admin, TeacherData("ENS-1", "Agbeko", "Komla"))
    y = services.teachers.create(admin, TeacherData("ENS-2", "Mensah", "Afi"))
    services.subjects.set_assignment(admin, year.id, a.id, math.id, x.id, 4)
    return dict(year=year, a=a, b=b, math=math, fr=fr, x=x, y=y)


def add(services, user, s, klass, subject, teacher, day, start, end, room=None, slot_id=None):
    return services.timetable.save_slot(user, s["year"].id, s[klass].id, s[subject].id,
                                        s[teacher].id if teacher else None, day, start, end, room, slot_id)


@pytest.mark.parametrize("raw, expected", [("8h", time(8)), ("08:00", time(8)), ("8h30", time(8, 30)),
                                           (time(9, 15), time(9, 15))])
def test_parse_time(raw, expected):
    assert parse_time(raw) == expected


@pytest.mark.parametrize("raw", ["25:00", "abc", "8:75"])
def test_invalid_time(raw):
    with pytest.raises(ValidationError):
        parse_time(raw)


def test_create_and_list_slots(services, admin, school):
    slot = add(services, admin, school, "a", "math", "x", 1, "08:00", "10:00", "Salle 2")
    assert (slot.weekday_label, slot.hours, slot.teacher_name, slot.room) == ("Lundi", "08:00 - 10:00", "AGBEKO Komla",
                                                                             "Salle 2")
    add(services, admin, school, "a", "fr", None, 1, "10:00", "12:00")  # créneau contigu : accepté
    assert [s.subject_name for s in services.timetable.list_slots(school["year"].id, class_id=school["a"].id)] == [
        "Mathématiques", "Français"]
    assert [s.class_name for s in services.timetable.list_slots(school["year"].id, teacher_id=school["x"].id)] == [
        "6ème A", "6ème A"]
    assert services.timetable.weekly_hours(school["year"].id, school["a"].id) == {"Mathématiques": 2, "Français": 2}
    assert services.timetable.rooms(school["year"].id) == ["Salle 2"]
    assert services.timetable.default_teacher(school["year"].id, school["a"].id, school["math"].id) == school["x"].id


def test_class_conflict(services, admin, school):
    add(services, admin, school, "a", "math", "x", 1, "08:00", "10:00")
    with pytest.raises(BusinessRuleError, match="classe 6ème A a déjà Mathématiques le lundi de 08:00 à 10:00"):
        add(services, admin, school, "a", "fr", None, 1, "09:00", "11:00")


def test_teacher_conflict(services, admin, school):
    add(services, admin, school, "a", "math", "x", 2, "08:00", "10:00")
    with pytest.raises(BusinessRuleError, match="AGBEKO Komla enseigne déjà en 6ème A"):
        add(services, admin, school, "b", "math", "x", 2, "09:30", "10:30")


def test_room_conflict_ignores_case_and_spaces(services, admin, school):
    add(services, admin, school, "a", "math", "x", 3, "08:00", "10:00", "Salle 2")
    with pytest.raises(BusinessRuleError, match="salle Salle 2 est déjà occupée"):
        add(services, admin, school, "b", "fr", "y", 3, "08:00", "09:00", "  salle   2 ")
    add(services, admin, school, "b", "fr", "y", 3, "08:00", "09:00", "Salle 3")
    assert services.timetable.find_conflicts(school["year"].id, 3, time(8), time(9), school["b"].id, None, None) != []


def test_editing_a_slot_does_not_conflict_with_itself(services, admin, school):
    slot = add(services, admin, school, "a", "math", "x", 4, "08:00", "10:00", "Salle 1")
    moved = add(services, admin, school, "a", "math", "x", 4, "09:00", "11:00", "Salle 1", slot_id=slot.id)
    assert moved.id == slot.id and moved.hours == "09:00 - 11:00"
    services.timetable.delete_slot(admin, slot.id)
    assert services.timetable.list_slots(school["year"].id) == []


@pytest.mark.parametrize("day, start, end, message", [
    (1, "10:00", "09:00", "postérieure"), (1, "05:00", "07:00", "entre"), (9, "08:00", "09:00", "Jour"),
])
def test_slot_validation(services, admin, school, day, start, end, message):
    with pytest.raises(ValidationError, match=message):
        add(services, admin, school, "a", "math", "x", day, start, end)


def test_timetable_permissions(services, admin, school):
    services.users.create_user(admin, "prof", "Prof", ROLE_TEACHER, "motdepasse1")
    with pytest.raises(PermissionDeniedError):
        add(services, services.auth.authenticate("prof", "motdepasse1"), school, "a", "math", "x", 1, "8:00", "9:00")
    services.users.create_user(admin, "secretaire", "Secrétaire", ROLE_SECRETARY, "motdepasse1")
    add(services, services.auth.authenticate("secretaire", "motdepasse1"), school, "a", "math", "x", 1, "8:00", "9:00")


def test_exports(services, admin, school):
    add(services, admin, school, "a", "math", "x", 1, "08:00", "10:00", "Salle 2")
    add(services, admin, school, "a", "fr", None, 1, "10:00", "11:00")
    add(services, admin, school, "a", "fr", None, 6, "08:00", "09:00")  # samedi
    slots = services.timetable.list_slots(school["year"].id, class_id=school["a"].id)
    pdf = services.exports.export_timetable(admin, slots, "Emploi du temps — classe 6ème A", "2026-2027", "6ème A")
    assert re.fullmatch(r"edt_6eme_A_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.pdf", pdf.name)
    assert pdf.read_bytes().startswith(b"%PDF")
    xlsx = services.exports.export_timetable(admin, slots, "EDT", "2026-2027", "6ème A", "xlsx")
    assert xlsx.parent.name == "emplois_du_temps" and xlsx.exists()
    with pytest.raises(ValidationError):
        services.exports.export_timetable(admin, [], "EDT", "", "x")


def test_page_grid_and_dialog(qapp, services, admin, school, messages):
    from app.views.timetable_window import SlotDialog, TimetablePage

    add(services, admin, school, "a", "math", "x", 1, "08:00", "10:00", "Salle 2")
    add(services, admin, school, "a", "fr", None, 2, "09:00", "10:00")
    page = TimetablePage(services, admin)
    page.refresh()
    assert page.grid.columnCount() == 5 and page.grid.rowCount() == 2  # 08-09, 09-10
    assert page.grid.rowSpan(0, 0) == 2 and "Mathématiques" in page.grid.item(0, 0).text()
    assert "3 h par semaine" in page.hours.text()

    dialog = SlotDialog(services, admin, school["year"].id, class_id=school["a"].id)
    assert dialog.teacher.text() == "AGBEKO Komla"  # enseignant de la classe
    dialog.save()  # lundi 08:00-10:00 : conflit avec les maths
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert any("Conflit" in m[1] for m in messages)
    dialog.day.setCurrentIndex(2)  # mercredi
    dialog.save()
    assert dialog.result() == QDialog.DialogCode.Accepted
    page.mode.setCurrentIndex(1)  # par enseignant
    page.reload()
    assert page.target.count() == 2


def test_teacher_details_show_timetable(qapp, services, admin, school):
    from app.views.teachers_window import TeacherDetailsDialog

    add(services, admin, school, "a", "math", "x", 1, "08:00", "10:00")
    dialog = TeacherDetailsDialog(services, admin, school["x"].id)
    assert dialog.timetable.rowCount() == 1 and "6ème A" in dialog.timetable.item(0, 0).text()
