"""Phase 6 : notes, moyennes pondérées, rangs, appréciations, trimestres et bulletins."""

from __future__ import annotations

from datetime import date

import pytest
from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from app.config.constants import ROLE_TEACHER
from app.exceptions import BusinessRuleError, PermissionDeniedError, ValidationError
from app.services.grade_service import (
    EvaluationKey,
    auto_appreciation,
    format_average,
    format_rank,
    parse_score,
    rank_values,
)
from app.services.student_service import StudentData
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
def klass(services, admin):
    """6ème A 2026-2027 : Maths (coef 4, prof Agbeko), Français (coef 2) ; 3 élèves."""
    year = services.school.create_year(admin, "2026-2027", date(2026, 9, 1), date(2027, 7, 31), make_active=True)
    teacher = services.teachers.create(admin, TeacherData("ENS-1", "Agbeko", "Komla"))
    c = services.school.create_class(admin, "6ème A", "6ème", head_teacher_id=teacher.id)
    math = services.subjects.create_subject(admin, "MATH", "Mathématiques")
    fr = services.subjects.create_subject(admin, "FR", "Français")
    a_math = services.subjects.set_assignment(admin, year.id, c.id, math.id, teacher.id, 4)
    a_fr = services.subjects.set_assignment(admin, year.id, c.id, fr.id, None, 2)
    enrollments = {}
    for mat, last, first in (("E1", "Abalo", "Ama"), ("E2", "Bawa", "Kofi"), ("E3", "Dossou", "Esi")):
        s = services.students.create_student(admin, StudentData(mat, last, first))
        enrollments[mat] = services.enrollments.enroll(admin, s.id, c.id, year.id).id
    terms = services.grades.list_terms(year.id)
    return dict(year=year, klass=c, teacher=teacher, math=a_math, fr=a_fr, e=enrollments, terms=terms)


def save(services, user, assignment, term, label, scores, max_score=20, kind="devoir", when=date(2026, 10, 10)):
    return services.grades.save_evaluation(user, assignment.id, term.id, kind, label, when, max_score, scores)


# ----------------------------------------------------------------- fonctions de calcul
@pytest.mark.parametrize("raw, expected", [("12,5", 12.5), (15, 15.0), ("0", 0.0), ("", None), (None, None)])
def test_parse_score(raw, expected):
    assert parse_score(raw, 20) == expected


@pytest.mark.parametrize("raw", ["21", "-1", "abc"])
def test_invalid_scores(raw):
    with pytest.raises(ValidationError):
        parse_score(raw, 20)


def test_rank_values_handles_ties_and_missing():
    ranks = rank_values({1: 14.67, 2: 13.33, 3: 14.67, 4: None, 5: 10.0})
    assert ranks == {1: (1, True), 3: (1, True), 2: (3, False), 5: (4, False)}
    assert format_rank(1) == "1er" and format_rank(3, True) == "3e ex" and format_rank(None) == "—"


def test_auto_appreciation_and_format():
    assert auto_appreciation(8.25) == "Excellent travail"
    assert auto_appreciation(4.99) == "Travail insuffisant"
    assert auto_appreciation(None) == ""
    assert format_average(12.5) == "12,50" and format_average(None) == "—"


# ----------------------------------------------------------------- moyennes et rangs
def test_weighted_average_and_rank(services, admin, klass):
    t1, e = klass["terms"][0], klass["e"]
    save(services, admin, klass["math"], t1, "Devoir 1", {e["E1"]: 15, e["E2"]: "12,5", e["E3"]: 15})
    save(services, admin, klass["fr"], t1, "Composition", {e["E1"]: 28, e["E2"]: 30, e["E3"]: 28},
         max_score=40, kind="composition")
    r = services.grades.class_results(admin, klass["klass"].id, klass["year"].id, t1.id)
    by = {s.matricule: s for s in r.students}
    # Sur 10 — Abalo : (7,5 × 4 + 7 × 2) / 6 = 7,33 ; Bawa : (6,25 × 4 + 7,5 × 2) / 6 = 6,67
    assert by["E1"].average == 7.33 and by["E1"].total_points == 44 and by["E1"].total_coefficients == 6
    assert by["E2"].average == 6.67
    assert (by["E1"].rank_label, by["E3"].rank_label, by["E2"].rank_label) == ("1er ex", "1er ex", "3e")
    assert r.class_average == round((7.33 * 2 + 6.67) / 3, 2)
    assert r.best_average == 7.33 and r.worst_average == 6.67
    assert r.subject_stats[klass["math"].id] == (7.08, 6.25, 7.5)
    assert r.head_teacher == "AGBEKO Komla"


def test_subject_average_is_mean_of_marks_and_unmarked_subject_is_ignored(services, admin, klass):
    t1, e = klass["terms"][0], klass["e"]
    save(services, admin, klass["math"], t1, "Interro", {e["E1"]: 8}, max_score=10, kind="interrogation")
    save(services, admin, klass["math"], t1, "Devoir", {e["E1"]: 12})
    r = services.grades.class_results(admin, klass["klass"].id, klass["year"].id, t1.id)
    abalo = r.student(e["E1"])
    assert abalo.subject_averages[klass["math"].id] == 7.0  # (8/10 + 12/20) / 2
    assert abalo.subject_averages[klass["fr"].id] is None
    assert abalo.average == 7.0 and abalo.total_coefficients == 4  # le français non noté ne compte pas
    assert r.student(e["E2"]).average is None and r.student(e["E2"]).rank is None
    assert r.ranked_count == 1


# ----------------------------------------------------------------- évaluations
def test_edit_and_delete_evaluation(services, admin, klass):
    t1, e = klass["terms"][0], klass["e"]
    save(services, admin, klass["math"], t1, "Devoir 1", {e["E1"]: 10, e["E2"]: 11})
    [evaluation] = services.grades.list_evaluations(klass["math"].id, t1.id)
    assert evaluation.count == 2 and evaluation.average == 5.25
    sheet = services.grades.grade_sheet(klass["math"].id, t1.id, evaluation.key)
    assert [(g.matricule, g.score) for g in sheet] == [("E1", 10.0), ("E2", 11.0), ("E3", None)]
    # Modification : renommage, une note retirée, une ajoutée.
    services.grades.save_evaluation(admin, klass["math"].id, t1.id, "devoir", "Devoir n°1", date(2026, 10, 10), 20,
                                    {e["E1"]: 12, e["E2"]: "", e["E3"]: 9}, evaluation.key)
    [evaluation] = services.grades.list_evaluations(klass["math"].id, t1.id)
    assert evaluation.key.label == "Devoir n°1" and evaluation.count == 2
    assert services.grades.delete_evaluation(admin, klass["math"].id, t1.id, evaluation.key) == 2
    assert services.grades.list_evaluations(klass["math"].id, t1.id) == []


def test_duplicate_evaluation_and_foreign_student_are_refused(services, admin, klass):
    t1, e = klass["terms"][0], klass["e"]
    save(services, admin, klass["math"], t1, "Devoir 1", {e["E1"]: 10})
    with pytest.raises(ValidationError, match="existe déjà"):
        save(services, admin, klass["math"], t1, "Devoir 1", {e["E2"]: 10})
    other_class = services.school.create_class(admin, "5ème B", "5ème")
    other = services.students.create_student(admin, StudentData("X1", "Autre", "Classe"))
    foreign = services.enrollments.enroll(admin, other.id, other_class.id, klass["year"].id).id
    with pytest.raises(BusinessRuleError, match="classe"):
        save(services, admin, klass["math"], t1, "Devoir 2", {foreign: 10})
    with pytest.raises(ValidationError):
        save(services, admin, klass["math"], t1, "", {e["E1"]: 10})


def test_closed_term_is_frozen(services, admin, klass):
    t1, e = klass["terms"][0], klass["e"]
    save(services, admin, klass["math"], t1, "Devoir 1", {e["E1"]: 10})
    services.grades.set_term_closed(admin, t1.id, True)
    assert services.grades.list_terms(klass["year"].id)[0].is_closed
    with pytest.raises(BusinessRuleError, match="clôturé"):
        save(services, admin, klass["math"], t1, "Devoir 2", {e["E1"]: 10})
    with pytest.raises(BusinessRuleError):
        services.grades.save_subject_appreciations(admin, klass["math"].id, t1.id, {e["E1"]: "Bien"})
    services.grades.set_term_closed(admin, t1.id, False)
    save(services, admin, klass["math"], t1, "Devoir 2", {e["E1"]: 10})


# ----------------------------------------------------------------- enseignants
def test_teacher_can_only_grade_own_class(services, admin, klass):
    services.users.create_user(admin, "prof", "Prof", ROLE_TEACHER, "motdepasse1", teacher_id=klass["teacher"].id)
    prof = services.auth.authenticate("prof", "motdepasse1")
    assert prof.teacher_id == klass["teacher"].id
    t1, e = klass["terms"][0], klass["e"]
    save(services, prof, klass["math"], t1, "Devoir 1", {e["E1"]: 15})
    other = services.school.create_class(admin, "6ème B", "6ème")
    foreign = services.subjects.set_assignment(admin, klass["year"].id, other.id, klass["fr"].subject_id, None, 2)
    save(services, prof, klass["fr"], t1, "Lecture", {e["E1"]: 12})  # toutes les matières de sa classe
    with pytest.raises(PermissionDeniedError, match="vos propres"):
        save(services, prof, foreign, t1, "Dictée", {e["E1"]: 15})
    choices = services.grades.assignment_choices(prof, klass["year"].id, klass["klass"].id, editable_only=True)
    assert [c.subject_name for c in choices] == ["Français", "Mathématiques"]
    assert services.grades.visible_class_ids(prof, klass["year"].id) == {klass["klass"].id}
    assert services.grades.visible_class_ids(admin, klass["year"].id) is None
    with pytest.raises(PermissionDeniedError):
        services.grades.save_general_comment(prof, e["E1"], t1.id, "Bien", None)


def test_unlinked_teacher_account_cannot_grade(services, admin, klass):
    services.users.create_user(admin, "prof2", "Prof 2", ROLE_TEACHER, "motdepasse1")
    prof = services.auth.authenticate("prof2", "motdepasse1")
    with pytest.raises(PermissionDeniedError):
        save(services, prof, klass["math"], klass["terms"][0], "Devoir", {klass["e"]["E1"]: 10})


def test_teacher_link_rules(services, admin, klass, cashier_user):
    with pytest.raises(ValidationError, match="Enseignant"):
        services.users.create_user(admin, "compta", "Compta", "cashier", "motdepasse1",
                                   teacher_id=klass["teacher"].id)
    row = services.users.create_user(admin, "prof", "Prof", ROLE_TEACHER, "motdepasse1")
    services.users.set_teacher_link(admin, row.id, klass["teacher"].id)
    services.users.set_teacher_link(admin, row.id, klass["teacher"].id)  # même lien : accepté
    other = services.users.create_user(admin, "prof3", "Prof 3", ROLE_TEACHER, "motdepasse1")
    with pytest.raises(ValidationError, match="déjà reliée"):
        services.users.set_teacher_link(admin, other.id, klass["teacher"].id)
    assert {u.username: u.teacher_name for u in services.users.list_users(admin)}["prof"] == "AGBEKO Komla"
    services.users.update_user(admin, row.id, "Prof", "director", True)
    assert {u.username: u.teacher_id for u in services.users.list_users(admin)}["prof"] is None


# ----------------------------------------------------------------- appréciations et conseil de classe
def test_appreciations_and_general_comment(services, admin, klass, director_user):
    t1, e = klass["terms"][0], klass["e"]
    save(services, admin, klass["math"], t1, "Devoir", {e["E1"]: 17})
    services.grades.save_subject_appreciations(admin, klass["math"].id, t1.id, {e["E1"]: "Très bien", e["E2"]: ""})
    assert services.grades.subject_appreciations(klass["math"].id, t1.id) == {e["E1"]: "Très bien"}
    services.grades.save_subject_appreciations(admin, klass["math"].id, t1.id, {e["E1"]: ""})
    assert services.grades.subject_appreciations(klass["math"].id, t1.id) == {}
    services.grades.save_general_comment(director_user, e["E1"], t1.id, "Félicitations du conseil", "Félicitations")
    r = services.grades.class_results(admin, klass["klass"].id, klass["year"].id, t1.id)
    assert (r.student(e["E1"]).appreciation, r.student(e["E1"]).decision) == ("Félicitations du conseil",
                                                                               "Félicitations")


# ----------------------------------------------------------------- bulletins
def test_generate_and_archive_report_cards(services, admin, klass):
    t1, t2, t3 = klass["terms"]
    e = klass["e"]
    for term, base in ((t1, 10), (t2, 12), (t3, 14)):
        save(services, admin, klass["math"], term, "Devoir", {e["E1"]: base, e["E2"]: base + 2, e["E3"]: base - 2},
             when=term.start_date)
    result = services.report_cards.generate(admin, klass["klass"].id, klass["year"].id, t3.id)
    assert result.count == 3 and result.class_pdf.exists()
    assert result.class_pdf.parent.parts[-3:] == ("2026-2027", "Trimestre_3", "6eme_A")
    assert all(p.read_bytes().startswith(b"%PDF") for p in result.student_pdfs.values())
    _, cards = services.report_cards.build_cards(admin, klass["klass"].id, klass["year"].id, t3.id, [e["E1"]])
    data = cards[0][1]
    assert [avg for _, avg in data.previous_terms] == [5.0, 6.0]
    assert data.annual_average == 6.0 and data.rank == "2e" and data.class_size == 3
    archive = services.report_cards.list_archive(e["E2"])
    assert [(c.term_label, c.average, c.average_on, c.rank) for c in archive] == [("Trimestre 3", 8.0, 10, 1)]
    assert archive[0].pdf_path.exists()
    assert services.audit.list_logs(admin, action="REPORT_CARD")


def test_report_cards_need_assignments_and_permission(services, admin, cashier_user, setup):
    with pytest.raises(BusinessRuleError, match="matière"):
        terms = services.grades.list_terms(setup["year"].id)
        services.report_cards.generate(admin, setup["c4"].id, setup["year"].id, terms[0].id)
    with pytest.raises(PermissionDeniedError):
        services.report_cards.generate(cashier_user, setup["c4"].id, setup["year"].id, 1)


def test_export_recap(services, admin, klass):
    t1, e = klass["terms"][0], klass["e"]
    save(services, admin, klass["math"], t1, "Devoir", {e["E1"]: 15, e["E2"]: 9})
    path = services.report_cards.export_recap(admin, services.exports, klass["klass"].id, klass["year"].id, t1.id)
    ws = load_workbook(path).active
    header_row = next(r for r in ws.iter_rows(values_only=True) if r and r[0] == "Rang")
    assert "Mathématiques (4)" in header_row and "Moyenne /10" in header_row
    assert any(r and r[1] == "E1" and r[0] == "1er" for r in ws.iter_rows(values_only=True))


# ----------------------------------------------------------------- interface
def test_grade_entry_dialog_and_results_tab(qapp, services, admin, klass, messages, monkeypatch):
    from app.views import grades_window

    t1, e = klass["terms"][0], klass["e"]
    dialog = grades_window.GradeEntryDialog(services, admin, klass["math"].id, t1.id, "6ème A — Maths")
    dialog.label.setText("Devoir 1")
    for row, value in enumerate(("7,5", "6", "")):
        dialog.table.item(row, 2).setText(value)
    dialog.save()
    assert dialog.result() == QDialog.DialogCode.Accepted, messages
    [evaluation] = services.grades.list_evaluations(klass["math"].id, t1.id)
    assert evaluation.count == 2

    page = grades_window.GradesPage(services, admin)
    page.tabs.setCurrentWidget(page.results_tab)
    tab = page.results_tab
    tab.refresh()
    grades_window.select_combo_value(tab.selectors.term, t1.id)
    tab.reload()
    assert tab.table.row_count() == 3 and "moyenne de la classe" in tab.summary.text()
    previews = []
    monkeypatch.setattr(grades_window.PdfPreviewDialog, "exec", lambda self: previews.append(self.pdf_path) or 1)
    tab.class_cards()
    assert previews and previews[0].exists()
    entry = page.entry_tab
    entry.refresh()
    assert entry.subject.count() == 2
    assert not [m for m in messages if m[0] == "critical"], messages


def test_bad_score_in_dialog_shows_warning(qapp, services, admin, klass, messages):
    from app.views.grades_window import GradeEntryDialog

    dialog = GradeEntryDialog(services, admin, klass["math"].id, klass["terms"][0].id, "x")
    dialog.label.setText("Devoir")
    dialog.table.item(0, 2).setText("25")
    dialog.save()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert any("comprise entre 0 et 10" in m[1] for m in messages)


def test_student_details_results_tab(qapp, services, admin, klass, messages):
    from app.views.student_details_window import StudentDetailsDialog

    t1, e = klass["terms"][0], klass["e"]
    save(services, admin, klass["math"], t1, "Devoir", {e["E1"]: 15})
    services.report_cards.generate(admin, klass["klass"].id, klass["year"].id, t1.id)
    student_id = services.students.search("E1")[0].id
    dialog = StudentDetailsDialog(services, admin, student_id)
    assert dialog.results_table.row_count() == 3
    first = dialog.results_table._model.row_values(0)
    assert first[1] == "7,50" and first[4].startswith("bulletin_E1")
    assert not [m for m in messages if m[0] == "critical"], messages


def test_evaluation_key_is_hashable():
    key = EvaluationKey("devoir", "D1", date(2026, 10, 1), 20)
    assert {key: 1}[EvaluationKey("devoir", "D1", date(2026, 10, 1), 20.0)] == 1
