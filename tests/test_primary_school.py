"""École primaire : classes par défaut, ajout libre, passage d'une base de lycée au primaire."""

from __future__ import annotations

from datetime import date

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox
from sqlalchemy import func, select

from app.config.constants import LEGACY_DEFAULT_CLASSES, PRIMARY_LEVELS
from app.exceptions import PermissionDeniedError
from app.models import Enrollment, Student, Subject, TuitionFee
from app.services.student_service import StudentData
from app.services.tuition_service import FeeRow
from app.views import classes_window, tuition_window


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
def lycee(services, admin, database):
    """Base d'une version 1.0.x : 9 classes de lycée avec un prix, un élève inscrit en Seconde C."""
    year = services.school.create_year(admin, "2026-2027", date(2026, 9, 1), date(2027, 7, 31), make_active=True)
    ids = {}
    for name in LEGACY_DEFAULT_CLASSES:
        level, series = name.split()
        ids[name] = services.school.create_class(admin, name, level, series).id
        services.tuition.set_fee(admin, ids[name], year.id, 150_000)
    student = services.students.create_student(admin, StudentData(
        matricule="ELV-1", last_name="DOE", first_name="Jean", gender="M"))
    enrollment = services.enrollments.enroll(admin, student.id, ids["Seconde C"], year.id, date(2026, 9, 2))
    with database.session_scope() as session:
        session.add_all([Subject(code="PHILO", name="Philosophie"), Subject(code="MATH", name="Mathématiques")])
    return year, ids, enrollment


def _active(services):
    return [c.name for c in services.school.list_classes(include_inactive=False)]


def test_switch_keeps_data_and_occupied_classes(services, admin, database, lycee):
    plan = services.school.apply_primary(admin)
    assert plan.create == PRIMARY_LEVELS and plan.occupied == ("Seconde C",) and len(plan.retire) == 8
    assert _active(services) == [*PRIMARY_LEVELS, "Seconde C"]
    assert len(services.school.list_classes()) == 15  # rien n'est supprimé
    with database.session_scope() as session:
        counts = [session.scalar(select(func.count(m.id))) for m in (Student, Enrollment, TuitionFee)]
        active = {s.code: s.is_active for s in session.scalars(select(Subject))}
    assert counts == [1, 1, 9]
    assert active["PHILO"] is False and active["MATH"] is True and active["LEC"] is True


def test_switch_finishes_once_students_are_moved(services, admin, lycee):
    _year, _ids, enrollment = lycee
    services.school.apply_primary(admin)
    assert services.school.primary_plan().needed
    cp1 = next(c for c in services.school.list_classes() if c.name == "CP1")
    services.tuition.set_fee(admin, cp1.id, _year.id, 60_000)
    services.enrollments.update_enrollment(admin, enrollment.id, cp1.id, "active")
    services.school.apply_primary(admin)
    assert _active(services) == list(PRIMARY_LEVELS)
    assert not services.school.primary_plan().needed


def test_switch_never_touches_classes_added_by_the_school(services, admin):
    services.school.create_class(admin, "Grande section", "Grande section")
    services.school.create_class(admin, "6ème", "6ème")
    services.school.create_class(admin, "CP1 A", "CP1", "A")
    plan = services.school.apply_primary(admin)
    assert plan.create == PRIMARY_LEVELS[1:] and not plan.retire
    assert _active(services) == ["Grande section", "CP1 A", "CP2", "CE1", "CE2", "CM1", "CM2", "6ème"]


def test_switch_requires_permission(services, cashier_user):
    with pytest.raises(PermissionDeniedError):
        services.school.apply_primary(cashier_user)


def test_level_spelling_and_proposed_levels(services, admin):
    assert services.school.create_class(admin, "cp1 b", " cp1 ", "B").level == "CP1"
    services.school.create_class(admin, "Classe passerelle", "Passerelle")
    assert services.school.list_levels() == [*PRIMARY_LEVELS, "Passerelle"]


def test_dialog_adds_another_class(qapp, services, admin, messages):
    dialog = classes_window.ClassDialog(services, admin)
    assert [dialog.level.itemText(i) for i in range(dialog.level.count())] == list(PRIMARY_LEVELS)
    dialog.series.setCurrentText("B")
    assert dialog.name.text() == "CP1 B"
    dialog.level.setCurrentText("Grande section")
    dialog.series.setCurrentText("")
    assert dialog.name.text() == "Grande section"
    dialog.save()
    assert _active(services) == ["Grande section"]


def test_switch_button(qapp, services, admin, messages, monkeypatch, lycee):
    asked = []
    monkeypatch.setattr(classes_window, "confirm", lambda _p, _t, text, **_k: asked.append(text) or True)
    tab = classes_window.ClassesTab(services, admin)
    tab.refresh()
    assert not tab.primary_button.isHidden()
    tab.switch_to_primary()
    assert "CP1, CP2, CE1, CE2, CM1, CM2" in asked[0] and "Seconde C" in asked[0]
    assert tab.table.row_count() == 15
    tab.switch_to_primary()  # il reste un élève en Seconde C : explication, pas de nouvelle question
    assert len(asked) == 1 and "Seconde C" in messages[-1][1]


def test_fee_groups():
    def row(i, level, active=True):
        return FeeRow(i, f"C{i}", level, None, None, None, None, active)

    rows = [row(1, "CP1"), row(2, "CP2"), row(3, "CE1"), row(4, "CE1"), row(5, "CM1"), row(6, "Seconde", False)]
    assert [(t, [r.class_id for r in g]) for t, g in tuition_window.group_fees(rows)] == [
        ("CP1 à CP2", [1, 2]), ("CE1", [3, 4]), ("CM1", [5]), (tuition_window.INACTIVE_TITLE, [6])]


def test_common_price_keeps_saved_prices(qapp, services, admin, messages, lycee):
    year, ids, _enrollment = lycee
    services.school.apply_primary(admin)
    page = tuition_window.TuitionPage(services, admin)
    page.refresh()
    page.all_input.setText("60 000")
    page.apply_to_unpriced()
    page.save()
    fees = {f.class_name: f.amount for f in services.tuition.list_fees(year.id)}
    assert {fees[level] for level in PRIMARY_LEVELS} == {60_000}
    # Ni la classe encore occupée, ni les classes désactivées ne changent de prix.
    assert {fees[name] for name in LEGACY_DEFAULT_CLASSES} == {150_000}
