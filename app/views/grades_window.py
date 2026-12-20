"""Notes et bulletins : saisie des évaluations, appréciations, résultats, rangs et bulletins PDF."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.config.constants import (
    EVALUATION_TYPE_LABELS,
    GRADE_MAX_SCORE,
    GRADE_SCALE,
    TERM_DECISIONS,
    YEAR_DECISIONS,
)
from app.services.container import Services
from app.services.grade_service import (
    ClassResults,
    EvaluationKey,
    EvaluationRow,
    auto_appreciation,
    format_average,
)
from app.services.permissions import PERM_EXPORT, PERM_GRADES_EDIT, PERM_GRADES_VIEW, PERM_REPORT_CARDS, CurrentUser
from app.views.pdf_preview import PdfPreviewDialog
from app.views.ui_helpers import (
    banner,
    combo_value,
    confirm,
    date_edit,
    export_button,
    fill_class_combo,
    fill_year_combo,
    fit_combo,
    from_qdate,
    info,
    make_button,
    muted,
    page_header,
    page_layout,
    select_combo_value,
    to_qdate,
    ui_guard,
)
from app.widgets.data_table import DATE, INT, Col, DataTable


def fill_term_combo(combo: QComboBox, terms) -> None:
    current = combo_value(combo)
    combo.blockSignals(True)
    combo.clear()
    for t in terms:
        combo.addItem(t.label + ("  (clôturé)" if t.is_closed else ""), t.id)
    index = combo.findData(current) if current is not None else -1
    if index < 0:  # par défaut : le trimestre en cours, sinon le premier ouvert
        today = date.today()
        index = next((i for i, t in enumerate(terms) if t.start_date and t.end_date and t.start_date <= today <= t.end_date),
                     next((i for i, t in enumerate(terms) if not t.is_closed), 0))
    combo.setCurrentIndex(max(index, 0))
    combo.blockSignals(False)
    fit_combo(combo)


def _editable_table(headers: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _read_only(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


class GradeEntryDialog(QDialog):
    """Saisie (ou modification) d'une évaluation pour toute la classe."""

    def __init__(self, services: Services, user: CurrentUser, assignment_id: int, term_id: int,
                 title: str, original: EvaluationKey | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self._assignment_id, self._term_id, self._original = assignment_id, term_id, original
        self.setWindowTitle(("Modifier l'évaluation — " if original else "Nouvelle évaluation — ") + title)
        self.resize(640, 720)
        self.kind = QComboBox()
        for value, label in EVALUATION_TYPE_LABELS.items():
            self.kind.addItem(label, value)
        self.label = QLineEdit()
        self.label.setPlaceholderText("ex. Devoir n° 1")
        self.when = date_edit(max_today=True)
        self.max_score = QDoubleSpinBox()
        self.max_score.setRange(1, 100)
        self.max_score.setDecimals(0)
        self.max_score.setValue(GRADE_MAX_SCORE)
        if original:
            select_combo_value(self.kind, original.evaluation_type)
            self.label.setText(original.label)
            self.when.setDate(to_qdate(original.grade_date))
            self.max_score.setValue(original.max_score)
        form = QFormLayout()
        form.addRow("Type :", self.kind)
        form.addRow("Intitulé * :", self.label)
        form.addRow("Date :", self.when)
        form.addRow("Barème (sur) :", self.max_score)

        self.table = _editable_table(["Matricule", "Élève", "Note"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setStretchLastSection(False)
        self._lines = services.grades.grade_sheet(assignment_id, term_id, original)
        self.table.setRowCount(len(self._lines))
        for row, line in enumerate(self._lines):
            self.table.setItem(row, 0, _read_only(line.matricule))
            self.table.setItem(row, 1, _read_only(line.student_name))
            score = "" if line.score is None else format_average(line.score).replace(",00", "")
            self.table.setItem(row, 2, QTableWidgetItem(score))
        self.table.setColumnWidth(2, 90)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer les notes")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(muted("Saisissez les notes (ex. 7,5). Laissez vide pour un élève absent ou non noté."))
        layout.addWidget(self.table, 1)
        layout.addWidget(buttons)

    def scores(self) -> dict[int, str]:
        return {line.enrollment_id: (self.table.item(row, 2).text() if self.table.item(row, 2) else "")
                for row, line in enumerate(self._lines)}

    def save(self) -> None:
        with ui_guard(self, "l'enregistrement des notes") as guard:
            self._services.grades.save_evaluation(
                self._user, self._assignment_id, self._term_id, combo_value(self.kind), self.label.text(),
                from_qdate(self.when.date()), self.max_score.value(), self.scores(), self._original)
        if guard.ok:
            self.accept()


class AppreciationsDialog(QDialog):
    """Appréciations d'une matière pour chaque élève (proposées d'après la moyenne)."""

    def __init__(self, services: Services, user: CurrentUser, assignment_id: int, term_id: int,
                 results: ClassResults, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self._assignment_id, self._term_id = assignment_id, term_id
        self.setWindowTitle(f"Appréciations — {title}")
        self.resize(760, 640)
        existing = services.grades.subject_appreciations(assignment_id, term_id)
        self._students = results.students
        self.table = _editable_table(["Élève", "Moyenne", "Appréciation"])
        self.table.setRowCount(len(self._students))
        for row, s in enumerate(self._students):
            average = s.subject_averages.get(assignment_id)
            self.table.setItem(row, 0, _read_only(s.student_name))
            self.table.setItem(row, 1, _read_only(format_average(average)))
            self.table.setItem(row, 2, QTableWidgetItem(existing.get(s.enrollment_id, "")))
        self.table.setColumnWidth(0, 230)
        buttons = QHBoxLayout()
        buttons.addWidget(make_button("Proposer d'après les moyennes", icon_name="refresh", slot=self.suggest))
        buttons.addStretch(1)
        buttons.addWidget(make_button("Enregistrer", "primary", "check", self.save))
        buttons.addWidget(make_button("Annuler", slot=self.reject))
        layout = QVBoxLayout(self)
        layout.addWidget(muted("Une appréciation vide est remplacée sur le bulletin par une appréciation automatique."))
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)

    def suggest(self) -> None:
        for row, s in enumerate(self._students):
            if not self.table.item(row, 2).text().strip():
                self.table.item(row, 2).setText(auto_appreciation(s.subject_averages.get(self._assignment_id)))

    def save(self) -> None:
        comments = {s.enrollment_id: self.table.item(row, 2).text() for row, s in enumerate(self._students)}
        with ui_guard(self, "l'enregistrement des appréciations") as guard:
            self._services.grades.save_subject_appreciations(self._user, self._assignment_id, self._term_id, comments)
        if guard.ok:
            self.accept()


class GeneralCommentDialog(QDialog):
    """Appréciation générale et décision du conseil de classe pour un élève."""

    def __init__(self, services: Services, user: CurrentUser, results: ClassResults, enrollment_id: int,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self._student = results.student(enrollment_id)
        self._term_id = results.term_id
        self.setWindowTitle(f"Conseil de classe — {self._student.student_name}")
        self.setMinimumWidth(520)
        self.appreciation = QPlainTextEdit(self._student.appreciation or "")
        self.appreciation.setPlaceholderText(auto_appreciation(self._student.average))
        self.appreciation.setFixedHeight(90)
        self.decision = QComboBox()
        self.decision.setEditable(True)
        self.decision.addItem("")
        self.decision.addItems(TERM_DECISIONS + YEAR_DECISIONS)
        self.decision.setCurrentText(self._student.decision or "")
        form = QFormLayout()
        form.addRow("Moyenne :", QLabel(f"{format_average(self._student.average)} / {GRADE_SCALE} — "
                                        f"rang {self._student.rank_label} sur {len(results.students)}"))
        form.addRow("Appréciation :", self.appreciation)
        form.addRow("Décision :", self.decision)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def save(self) -> None:
        with ui_guard(self, "l'enregistrement") as guard:
            self._services.grades.save_general_comment(self._user, self._student.enrollment_id, self._term_id,
                                                       self.appreciation.toPlainText(), self.decision.currentText())
        if guard.ok:
            self.accept()


class StudentResultDialog(QDialog):
    """Détail des moyennes d'un élève, matière par matière."""

    def __init__(self, results: ClassResults, enrollment_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        student = results.student(enrollment_id)
        self.setWindowTitle(f"{student.student_name} — {results.term_label}")
        self.resize(760, 520)
        table = DataTable((Col("Matière", stretch=True), Col("Coef."), Col("Moyenne"), Col("Moy. × coef."),
                           Col("Moy. classe"), Col("Rang"), Col("Appréciation")))
        rows = []
        for subject in results.subjects:
            average = student.subject_averages.get(subject.class_subject_id)
            rank = student.subject_ranks.get(subject.class_subject_id)
            rows.append([subject.subject_name, f"{subject.coefficient:g}", format_average(average),
                         format_average(average * subject.coefficient if average is not None else None),
                         format_average(results.subject_stats[subject.class_subject_id][0]),
                         f"{rank[0]}" if rank else "—",
                         student.subject_appreciations.get(subject.class_subject_id) or auto_appreciation(average)])
        table.set_rows(rows)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Moyenne générale : <b>{format_average(student.average)} / {GRADE_SCALE}</b> — "
                                f"rang <b>{student.rank_label}</b> sur {len(results.students)}"))
        layout.addWidget(table, 1)
        layout.addWidget(make_button("Fermer", slot=self.accept), 0, Qt.AlignmentFlag.AlignRight)


class _Selectors(QWidget):
    """Année, classe et trimestre (communs aux deux onglets)."""

    def __init__(self, services: Services, user: CurrentUser, on_change, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self.year = QComboBox()
        self.klass = QComboBox()
        self.term = QComboBox()
        self.year.currentIndexChanged.connect(lambda _i: (self.fill(), on_change()))
        self.klass.currentIndexChanged.connect(lambda _i: on_change())
        self.term.currentIndexChanged.connect(lambda _i: on_change())
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for label, combo in (("Année :", self.year), ("Classe :", self.klass), ("Trimestre :", self.term)):
            layout.addWidget(QLabel(label))
            layout.addWidget(combo)
        layout.addStretch(1)

    def fill(self) -> None:
        fill_year_combo(self.year, self._services.school.list_years())
        year_id = combo_value(self.year)
        classes = self._services.school.list_classes(include_inactive=False)
        visible = self._services.grades.visible_class_ids(self._user, year_id) if year_id else None
        if visible is not None:
            classes = [c for c in classes if c.id in visible]
        fill_class_combo(self.klass, classes, include_all=False)
        fill_term_combo(self.term, self._services.grades.list_terms(year_id) if year_id else [])

    def values(self) -> tuple[int | None, int | None, int | None]:
        return combo_value(self.year), combo_value(self.klass), combo_value(self.term)

    def term_closed(self) -> bool:
        return "(clôturé)" in self.term.currentText()


class EntryTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self._evaluations: list[EvaluationRow] = []
        self.selectors = _Selectors(services, user, self.reload)
        self.subject = QComboBox()
        self.subject.setMinimumWidth(260)
        self.subject.currentIndexChanged.connect(lambda _i: self.reload_evaluations())
        self.closed_banner = banner("Ce trimestre est clôturé : les notes ne peuvent plus être modifiées.", "warning")
        self.empty_banner = banner("", "warning")
        self.empty_banner.hide()
        self.table = DataTable((Col("Date", DATE), Col("Type"), Col("Intitulé", stretch=True), Col("Barème"),
                                Col("Notes", INT), Col(f"Moyenne /{GRADE_SCALE}")))
        self.table.row_activated.connect(lambda _i: self.edit())
        subject_row = QHBoxLayout()
        subject_row.addWidget(QLabel("Matière :"))
        subject_row.addWidget(self.subject)
        subject_row.addStretch(1)
        self.buttons = [make_button("Nouvelle évaluation", "primary", "plus", self.create),
                        make_button("Modifier les notes", icon_name="edit", slot=self.edit),
                        make_button("Supprimer", "danger", "trash", self.delete),
                        make_button("Appréciations", icon_name="list", slot=self.appreciations)]
        for button in self.buttons:
            subject_row.addWidget(button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.selectors)
        layout.addLayout(subject_row)
        layout.addWidget(self.closed_banner)
        layout.addWidget(self.empty_banner)
        layout.addWidget(self.table, 1)
        layout.addWidget(muted("Un enseignant ne voit que les matières qui lui sont attribuées."))

    def refresh(self) -> None:
        with ui_guard(self, "le chargement"):
            self.selectors.fill()
            self.reload()

    def reload(self) -> None:
        year_id, class_id, _term = self.selectors.values()
        choices = (self._services.grades.assignment_choices(self._user, year_id, class_id, editable_only=True)
                   if year_id and class_id else [])
        current = combo_value(self.subject)
        self.subject.blockSignals(True)
        self.subject.clear()
        for c in choices:
            self.subject.addItem(c.label, c.id)
        select_combo_value(self.subject, current)
        self.subject.blockSignals(False)
        fit_combo(self.subject, 260)
        if year_id and class_id and not choices:
            from app.services.permissions import is_restricted_teacher

            self.empty_banner.setText(
                "Aucune matière ne vous est attribuée dans cette classe. Demandez à l'administration de vous "
                "l'attribuer (menu « Matières & coefficients »)." if is_restricted_teacher(self._user) else
                "Aucune matière n'est encore attribuée à cette classe : ouvrez « Matières & coefficients » pour "
                "indiquer les matières, leurs coefficients et leurs enseignants.")
            self.empty_banner.show()
        else:
            self.empty_banner.hide()
        self.reload_evaluations()

    def reload_evaluations(self) -> None:
        _year, _class, term_id = self.selectors.values()
        assignment_id = combo_value(self.subject)
        closed = self.selectors.term_closed()
        self.closed_banner.setVisible(closed)
        for button in self.buttons:
            button.setEnabled(bool(assignment_id and term_id) and not closed)
        with ui_guard(self, "le chargement des évaluations"):
            self._evaluations = (self._services.grades.list_evaluations(assignment_id, term_id)
                                 if assignment_id and term_id else [])
            self.table.set_rows([[e.key.grade_date, e.type_label, e.key.label, f"/{e.key.max_score:g}", e.count,
                                  format_average(e.average)] for e in self._evaluations],
                                list(range(len(self._evaluations))))

    def _context(self) -> tuple[int, int, str] | None:
        _year, _class, term_id = self.selectors.values()
        assignment_id = combo_value(self.subject)
        if not assignment_id or not term_id:
            info(self, "Notes", "Choisissez une classe, un trimestre et une matière.")
            return None
        return assignment_id, term_id, f"{self.selectors.klass.currentText()} — {self.subject.currentText()}"

    def create(self) -> None:
        context = self._context()
        if context and GradeEntryDialog(self._services, self._user, *context, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.reload_evaluations()

    def _selected(self) -> EvaluationRow | None:
        index = self.table.selected_id()
        if index is None:
            info(self, "Notes", "Sélectionnez une évaluation dans la liste.")
            return None
        return self._evaluations[index]

    def edit(self) -> None:
        context, evaluation = self._context(), self._selected()
        if context and evaluation and GradeEntryDialog(self._services, self._user, *context, evaluation.key,
                                                       self).exec() == QDialog.DialogCode.Accepted:
            self.reload_evaluations()

    def delete(self) -> None:
        context, evaluation = self._context(), self._selected()
        if context and evaluation and confirm(self, "Supprimer l'évaluation",
                                              f"Supprimer « {evaluation.key.label} » et ses {evaluation.count} note(s) ?",
                                              danger=True):
            with ui_guard(self, "la suppression"):
                self._services.grades.delete_evaluation(self._user, context[0], context[1], evaluation.key)
            self.reload_evaluations()

    def appreciations(self) -> None:
        year_id, class_id, term_id = self.selectors.values()
        context = self._context()
        if not context:
            return
        with ui_guard(self, "le calcul des moyennes") as guard:
            results = self._services.grades.class_results(self._user, class_id, year_id, term_id)
        if guard.ok:
            AppreciationsDialog(self._services, self._user, context[0], term_id, results, context[2], self).exec()


class ResultsTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self.results: ClassResults | None = None
        self.selectors = _Selectors(services, user, self.reload)
        self.table = DataTable((Col("Rang"), Col("Matricule"), Col("Élève", stretch=True), Col(f"Moyenne /{GRADE_SCALE}"),
                                Col("Total points"), Col("Appréciation"), Col("Décision")))
        self.table.row_activated.connect(lambda _id: self.detail())
        self.summary = muted()
        actions = QHBoxLayout()
        actions.addWidget(make_button("Détail de l'élève", icon_name="eye", slot=self.detail))
        if user.can(PERM_REPORT_CARDS):
            actions.addWidget(make_button("Appréciation & décision", icon_name="edit", slot=self.comment))
            actions.addWidget(make_button("Bulletin de l'élève", icon_name="print", slot=self.student_card))
            actions.addWidget(make_button("Bulletins de la classe", "primary", "print", self.class_cards))
            self.close_button = make_button("Clôturer le trimestre", icon_name="key", slot=self.toggle_closed)
            actions.addWidget(self.close_button)
        actions.addStretch(1)
        if user.can(PERM_EXPORT):
            actions.addWidget(export_button(self, self.export, "Exporter le récapitulatif", "l'export des résultats"))
        layout = QVBoxLayout(self)
        layout.addWidget(self.selectors)
        layout.addLayout(actions)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.summary)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement"):
            self.selectors.fill()
            self.reload()

    def reload(self) -> None:
        year_id, class_id, term_id = self.selectors.values()
        self.results = None
        if hasattr(self, "close_button"):
            self.close_button.setText("Rouvrir le trimestre" if self.selectors.term_closed() else "Clôturer le trimestre")
        if not (year_id and class_id and term_id):
            self.table.set_rows([])
            self.summary.setText("Choisissez une classe et un trimestre.")
            return
        with ui_guard(self, "le calcul des résultats"):
            self.results = r = self._services.grades.class_results(self._user, class_id, year_id, term_id)
            self.table.set_rows([[s.rank_label, s.matricule, s.student_name, format_average(s.average),
                                  format_average(s.total_points) if s.total_coefficients else "—",
                                  s.appreciation or auto_appreciation(s.average), s.decision or ""]
                                 for s in r.students], [s.enrollment_id for s in r.students])
            self.summary.setText(
                f"{len(r.students)} élève(s), {r.ranked_count} classé(s) — moyenne de la classe : "
                f"{format_average(r.class_average)} — plus forte : {format_average(r.best_average)} — "
                f"plus faible : {format_average(r.worst_average)} — {len(r.subjects)} matière(s)")

    def _selected(self) -> int | None:
        enrollment_id = self.table.selected_id()
        if enrollment_id is None or self.results is None:
            info(self, "Résultats", "Sélectionnez un élève dans la liste.")
            return None
        return enrollment_id

    def detail(self) -> None:
        enrollment_id = self._selected()
        if enrollment_id:
            StudentResultDialog(self.results, enrollment_id, self).exec()

    def comment(self) -> None:
        enrollment_id = self._selected()
        if enrollment_id and GeneralCommentDialog(self._services, self._user, self.results, enrollment_id,
                                                  self).exec() == QDialog.DialogCode.Accepted:
            self.reload()

    def _generate(self, enrollment_ids: list[int] | None):
        year_id, class_id, term_id = self.selectors.values()
        with ui_guard(self, "la génération des bulletins") as guard:
            result = self._services.report_cards.generate(self._user, class_id, year_id, term_id, enrollment_ids)
        return result if guard.ok else None

    def student_card(self) -> None:
        enrollment_id = self._selected()
        result = self._generate([enrollment_id]) if enrollment_id else None
        if result:
            PdfPreviewDialog(result.student_pdfs[enrollment_id], "Bulletin de notes", self).exec()

    def class_cards(self) -> None:
        if self.results is None:
            info(self, "Bulletins", "Choisissez une classe et un trimestre.")
            return
        result = self._generate(None)
        if result:
            PdfPreviewDialog(result.class_pdf, f"Bulletins — {result.count} élève(s)", self).exec()

    def toggle_closed(self) -> None:
        _year, _class, term_id = self.selectors.values()
        closing = not self.selectors.term_closed()
        text = ("Clôturer ce trimestre ? Les notes et appréciations ne pourront plus être modifiées."
                if closing else "Rouvrir ce trimestre pour permettre de nouveau la saisie ?")
        if term_id and confirm(self, "Trimestre", text, danger=closing):
            with ui_guard(self, "la clôture du trimestre"):
                self._services.grades.set_term_closed(self._user, term_id, closing)
            self.refresh()

    def export(self, fmt: str):
        year_id, class_id, term_id = self.selectors.values()
        return self._services.report_cards.export_recap(self._user, self._services.exports, class_id, year_id,
                                                        term_id, fmt)


class GradesPage(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tabs = QTabWidget()
        self.entry_tab = EntryTab(services, user) if user.can(PERM_GRADES_EDIT) else None
        self.results_tab = ResultsTab(services, user) if user.can(PERM_GRADES_VIEW) else None
        if self.entry_tab:
            self.tabs.addTab(self.entry_tab, "Saisie des notes")
        if self.results_tab:
            self.tabs.addTab(self.results_tab, "Résultats && bulletins")
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        layout = page_layout(self)
        layout.addLayout(page_header("Notes & bulletins",
                                     "Moyenne = Σ (moyenne × coefficient) / Σ coefficients ; ex æquo au même rang."))
        layout.addWidget(self.tabs, 1)

    def refresh(self) -> None:
        widget = self.tabs.currentWidget()
        if hasattr(widget, "refresh"):
            widget.refresh()
