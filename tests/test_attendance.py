"""Phase 8 : absences et retards (saisie, appel, justification, statistiques, rapport)."""

from __future__ import annotations

from datetime import date, time, timedelta

import pytest
from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication, QMessageBox

from app.config.constants import ROLE_TEACHER
from app.exceptions import PermissionDeniedError, ValidationError
from app.services.student_service import StudentData
from app.services.teacher_service import TeacherData

TODAY = date.today()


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
def klass(services, admin):
    year = services.school.create_year(admin, "2026-2027", date(2026, 9, 1), date(2027, 7, 31), make_active=True)
    a = services.school.create_class(admin, "6ème A", "6ème")
    b = services.school.create_class(admin, "6ème B", "6ème")
    e = {}
    for mat, last, first, c in (("E1", "Abalo", "Ama", a), ("E2", "Bawa", "Kofi", a), ("E3", "Dossou", "Esi", b)):
        s = services.students.create_student(admin, StudentData(mat, last, first))
        e[mat] = services.enrollments.enroll(admin, s.id, c.id, year.id).id
    return dict(year=year, a=a, b=b, e=e)


def test_record_absence_and_late(services, admin, klass):
    e = klass["e"]
    services.attendance.record(admin, e["E1"], "absence", TODAY, reason="Malade")
    services.attendance.record(admin, e["E2"], "late", TODAY, "07:45", 15, "Transport")
    rows = services.attendance.list_records(admin, klass["year"].id)
    by = {r.matricule: r for r in rows}
    assert by["E1"].kind_label == "Absence" and by["E1"].status_label == "Non justifiée"
    assert by["E1"].minutes_late is None
    assert by["E2"].event_time == time(7, 45) and by["E2"].minutes_late == 15 and by["E2"].class_name == "6ème A"
    stats = services.attendance.stats(admin, klass["year"].id)
    assert (stats.absences, stats.lates, stats.unjustified_absences, stats.late_minutes) == (1, 1, 1, 15)


def test_justify_update_and_delete(services, admin, klass):
    item = services.attendance.record(admin, klass["e"]["E1"], "absence", TODAY)
    with pytest.raises(ValidationError):
        services.attendance.justify(admin, item, "  ")
    services.attendance.justify(admin, item, "Certificat médical")
    [row] = services.attendance.list_records(admin, klass["year"].id, justified=True)
    assert row.is_justified and row.justification == "Certificat médical"
    services.attendance.update(admin, item, "late", TODAY - timedelta(days=1), None, 5, "Pluie", None, False)
    [row] = services.attendance.list_records(admin, klass["year"].id)
    assert (row.kind, row.minutes_late, row.is_justified) == ("late", 5, False)
    services.attendance.delete(admin, item)
    assert services.attendance.list_records(admin, klass["year"].id) == []
    assert {"ATTENDANCE_CREATE", "ATTENDANCE_UPDATE", "ATTENDANCE_DELETE"} <= {
        r.action for r in services.audit.list_logs(admin)}


@pytest.mark.parametrize("kwargs, message", [
    (dict(kind="sortie"), "Type"), (dict(event_date=TODAY + timedelta(days=1)), "futur"),
    (dict(kind="late", minutes_late=900), "minutes"), (dict(event_time="27:00"), "Heure"),
])
def test_validation(services, admin, klass, kwargs, message):
    values = dict(kind="absence", event_date=TODAY)
    values.update(kwargs)
    with pytest.raises(ValidationError, match=message):
        services.attendance.record(admin, klass["e"]["E1"], **values)


def test_filters(services, admin, klass):
    e = klass["e"]
    services.attendance.record(admin, e["E1"], "absence", TODAY - timedelta(days=10))
    services.attendance.record(admin, e["E3"], "late", TODAY, minutes_late=5, reason="Bus")
    year = klass["year"].id
    assert [r.matricule for r in services.attendance.list_records(admin, year, class_id=klass["b"].id)] == ["E3"]
    assert [r.matricule for r in services.attendance.list_records(admin, year, kind="absence")] == ["E1"]
    assert [r.matricule for r in services.attendance.list_records(admin, year, date_from=TODAY)] == ["E3"]
    assert [r.matricule for r in services.attendance.list_records(admin, year, query="bus")] == ["E3"]
    student_id = services.students.search("E1")[0].id
    assert len(services.attendance.list_records(admin, student_id=student_id)) == 1


def test_roll_call_synchronises_the_day(services, admin, klass):
    e, year = klass["e"], klass["year"].id
    sheet = services.attendance.roll_call_sheet(admin, klass["a"].id, year, TODAY)
    assert [line.matricule for line in sheet] == ["E1", "E2"]
    assert services.attendance.save_roll_call(admin, klass["a"].id, year, TODAY,
                                              {e["E1"]: (True, None), e["E2"]: (False, 10)}) == (1, 1)
    sheet = {line.matricule: line for line in services.attendance.roll_call_sheet(admin, klass["a"].id, year, TODAY)}
    assert sheet["E1"].absent and sheet["E2"].minutes_late == 10
    # Second appel : E1 finalement présent, retard de E2 corrigé.
    services.attendance.save_roll_call(admin, klass["a"].id, year, TODAY, {e["E1"]: (False, None), e["E2"]: (False, 20)})
    rows = services.attendance.list_records(admin, year)
    assert [(r.matricule, r.kind, r.minutes_late) for r in rows] == [("E2", "late", 20)]
    with pytest.raises(ValidationError, match="à la fois"):
        services.attendance.save_roll_call(admin, klass["a"].id, year, TODAY, {e["E1"]: (True, 5)})
    with pytest.raises(ValidationError, match="classe"):
        services.attendance.save_roll_call(admin, klass["a"].id, year, TODAY, {e["E3"]: (True, None)})


def test_justified_absence_survives_a_new_roll_call(services, admin, klass):
    e, year = klass["e"], klass["year"].id
    services.attendance.save_roll_call(admin, klass["a"].id, year, TODAY, {e["E1"]: (True, None)})
    [row] = services.attendance.list_records(admin, year)
    services.attendance.justify(admin, row.id, "Mot des parents")
    services.attendance.save_roll_call(admin, klass["a"].id, year, TODAY, {e["E1"]: (False, None)})
    assert len(services.attendance.list_records(admin, year)) == 1


def test_teacher_only_manages_own_classes(services, admin, klass):
    teacher = services.teachers.create(admin, TeacherData("ENS-1", "Agbeko", "Komla"))
    math = services.subjects.create_subject(admin, "MATH", "Maths")
    services.subjects.set_assignment(admin, klass["year"].id, klass["a"].id, math.id, teacher.id, 2)
    services.users.create_user(admin, "prof", "Prof", ROLE_TEACHER, "motdepasse1", teacher_id=teacher.id)
    prof = services.auth.authenticate("prof", "motdepasse1")
    services.attendance.record(prof, klass["e"]["E1"], "late", TODAY, minutes_late=5)
    with pytest.raises(PermissionDeniedError):
        services.attendance.record(prof, klass["e"]["E3"], "absence", TODAY)
    services.attendance.record(admin, klass["e"]["E3"], "absence", TODAY)
    assert [r.matricule for r in services.attendance.list_records(prof, klass["year"].id)] == ["E1"]


def test_cashier_cannot_see_attendance(services, cashier_user, klass):
    with pytest.raises(PermissionDeniedError):
        services.attendance.list_records(cashier_user, klass["year"].id)


def test_monthly_counts(services, admin, klass):
    services.attendance.record(admin, klass["e"]["E1"], "absence", date(2026, 9, 15))
    services.attendance.record(admin, klass["e"]["E2"], "late", date(2026, 9, 16))
    services.attendance.record(admin, klass["e"]["E2"], "absence", date(2026, 10, 2))
    assert services.attendance.monthly_counts(klass["year"].id) == [("sept. 2026", 1, 1), ("oct. 2026", 1, 0)]


def test_report_export_and_pages(qapp, services, admin, klass, messages, monkeypatch):
    from app.views import attendance_window

    services.attendance.record(admin, klass["e"]["E1"], "absence", TODAY, reason="Malade")
    page = attendance_window.AttendancePage(services, admin)
    page.tabs.setCurrentWidget(page.history)
    page.refresh()
    assert page.history.table.row_count() == 1 and page.history.cards["absences"].value() == "1"
    path = page.history.export("xlsx")
    ws = load_workbook(path).active
    values = [c for row in ws.iter_rows(values_only=True) for c in row if c is not None]
    assert "Malade" in values and "Absences" in values

    roll = page.roll_call
    roll.refresh()
    assert roll.table.rowCount() == 2
    roll.table.cellWidget(1, 3).setValue(12)  # Bawa : 12 min de retard
    roll.save()
    assert any("1 absence(s) et 1 retard(s)" in m[1] for m in messages), messages
    assert not [m for m in messages if m[0] == "critical"], messages


def test_student_details_attendance_tab(qapp, services, admin, klass):
    from app.views.student_details_window import StudentDetailsDialog

    services.attendance.record(admin, klass["e"]["E1"], "absence", TODAY)
    dialog = StudentDetailsDialog(services, admin, services.students.search("E1")[0].id)
    assert dialog.attendance_table.row_count() == 1
    assert dialog.attendance_stats.text().startswith("1 absence(s)")
