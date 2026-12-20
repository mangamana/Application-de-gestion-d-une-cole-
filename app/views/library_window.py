"""Bibliothèque : catalogue des livres, emprunts, retours, retards et historique."""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.config.constants import LOAN_DEFAULT_DAYS, LOAN_STATUS_BORROWED, LOAN_STATUS_OVERDUE, LOAN_STATUS_RETURNED
from app.exceptions import ValidationError
from app.services.container import Services
from app.services.library_service import BookData, BookRow, LoanRow
from app.services.permissions import PERM_EXPORT, PERM_LIBRARY_MANAGE, CurrentUser
from app.views.categories_dialog import CategoriesDialog
from app.views.student_picker import StudentPickerDialog
from app.views.ui_helpers import (
    combo_value,
    confirm,
    date_edit,
    export_button,
    from_qdate,
    info,
    make_button,
    muted,
    page_header,
    page_layout,
    select_combo_value,
    ui_guard,
)
from app.widgets.data_table import DATE, INT, STATUS, Col, DataTable
from app.widgets.search_bar import SearchBar
from app.widgets.stat_card import StatCard


def _save_buttons(dialog: QDialog, text: str = "Enregistrer") -> QDialogButtonBox:
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    box.button(QDialogButtonBox.StandardButton.Save).setText(text)
    box.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
    box.accepted.connect(dialog.save)
    box.rejected.connect(dialog.reject)
    return box


class BookDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, book: BookRow | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user, self._book = services, user, book
        self.setWindowTitle("Modifier le livre" if book else "Nouveau livre")
        self.setMinimumWidth(480)
        self.code = QLineEdit(book.code if book else services.library.suggest_code())
        self.title = QLineEdit(book.title if book else "")
        self.author = QLineEdit(book.author or "" if book else "")
        self.publisher = QLineEdit(book.publisher or "" if book else "")
        self.year = QSpinBox()
        self.year.setRange(0, date.today().year + 1)
        self.year.setSpecialValueText("—")
        self.year.setValue(book.publication_year or 0 if book else 0)
        self.isbn = QLineEdit(book.isbn or "" if book else "")
        self.category = QComboBox()
        self.category.addItem("— Sans catégorie —", None)
        for category_id, name in services.library.list_categories():
            self.category.addItem(name, category_id)
        if book:
            select_combo_value(self.category, book.category_id)
        self.copies = QSpinBox()
        self.copies.setRange(0, 10_000)
        self.copies.setValue(book.copies if book else 1)
        self.location = QLineEdit(book.location or "" if book else "")
        self.location.setPlaceholderText("ex. Étagère B3")
        form = QFormLayout()
        for label, widget in (("Code * :", self.code), ("Titre * :", self.title), ("Auteur :", self.author),
                              ("Éditeur :", self.publisher), ("Année :", self.year), ("ISBN :", self.isbn),
                              ("Catégorie :", self.category), ("Exemplaires :", self.copies),
                              ("Emplacement :", self.location)):
            form.addRow(label, widget)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(_save_buttons(self))

    def save(self) -> None:
        data = BookData(self.code.text(), self.title.text(), self.author.text(), self.publisher.text(),
                        self.year.value() or None, self.isbn.text(), combo_value(self.category),
                        self.copies.value(), self.location.text())
        with ui_guard(self, "l'enregistrement du livre") as guard:
            self._services.library.save_book(self._user, data, self._book.id if self._book else None)
        if guard.ok:
            self.accept()


class LoanDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, book: BookRow | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user = services, user
        self.setWindowTitle("Nouvel emprunt")
        self.setMinimumWidth(480)
        self.book = QComboBox()
        for b in services.library.list_books(available_only=True):
            self.book.addItem(f"{b.title} ({b.code}) — {b.available} disponible(s)", b.id)
        if book:
            select_combo_value(self.book, book.id)
        self._student_id: int | None = None
        self.student = QLabel("Aucun élève choisi")
        self.student.setObjectName("SectionTitle")
        student_row = QHBoxLayout()
        student_row.addWidget(self.student, 1)
        student_row.addWidget(make_button("Choisir…", icon_name="search", slot=self.pick))
        self.loan_date = date_edit(max_today=True)
        self.due_date = date_edit(date.today() + timedelta(days=LOAN_DEFAULT_DAYS))
        self.notes = QLineEdit()
        form = QFormLayout()
        form.addRow("Livre * :", self.book)
        form.addRow("Élève * :", student_row)
        form.addRow("Emprunté le :", self.loan_date)
        form.addRow("Retour prévu :", self.due_date)
        form.addRow("Remarque :", self.notes)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(_save_buttons(self, "Enregistrer l'emprunt"))

    def pick(self) -> None:
        picker = StudentPickerDialog(self._services, self)
        if picker.exec() == QDialog.DialogCode.Accepted and picker.selected_student_id:
            self._student_id = picker.selected_student_id
            self.student.setText(self._services.students.get_student(self._student_id).full_name)

    def save(self) -> None:
        if combo_value(self.book) is None or self._student_id is None:
            info(self, "Emprunt", "Choisissez un livre disponible et un élève.")
            return
        with ui_guard(self, "l'enregistrement de l'emprunt") as guard:
            self._services.library.borrow(self._user, combo_value(self.book), self._student_id,
                                          from_qdate(self.loan_date.date()), from_qdate(self.due_date.date()),
                                          self.notes.text())
        if guard.ok:
            self.accept()


class BooksTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, on_change, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user, self._on_change = services, user, on_change
        self._rows: dict[int, BookRow] = {}
        self.search = SearchBar("Titre, auteur, code ou ISBN…")
        self.search.search_changed.connect(lambda _q: self.refresh())
        self.category = QComboBox()
        self.category.currentIndexChanged.connect(lambda _i: self.refresh())
        self.available_only = QCheckBox("Disponibles seulement")
        self.available_only.toggled.connect(lambda _c: self.refresh())
        self.show_inactive = QCheckBox("Livres retirés")
        self.show_inactive.toggled.connect(lambda _c: self.refresh())
        self.table = DataTable((Col("Code"), Col("Titre", stretch=True), Col("Auteur"), Col("Catégorie"),
                                Col("Exemplaires", INT), Col("Disponibles", INT), Col("Statut", STATUS),
                                Col("Emplacement")))
        self.table.row_activated.connect(lambda _id: self.history())
        filters = QHBoxLayout()
        filters.addWidget(self.search, 1)
        filters.addWidget(self.category)
        filters.addWidget(self.available_only)
        filters.addWidget(self.show_inactive)
        actions = QHBoxLayout()
        if user.can(PERM_LIBRARY_MANAGE):
            for button in (make_button("Nouveau livre", "primary", "plus", self.create),
                           make_button("Modifier", icon_name="edit", slot=self.edit),
                           make_button("Prêter", "success", "check", self.lend),
                           make_button("Retirer / Réactiver", icon_name="cancel", slot=self.toggle),
                           make_button("Supprimer", "danger", "trash", self.delete),
                           make_button("Catégories…", icon_name="list", slot=self.categories)):
                actions.addWidget(button)
        actions.addWidget(make_button("Historique du livre", icon_name="eye", slot=self.history))
        actions.addStretch(1)
        if user.can(PERM_EXPORT):
            actions.addWidget(export_button(self, self.export, context="l'export du catalogue"))
        layout = QVBoxLayout(self)
        layout.addLayout(filters)
        layout.addLayout(actions)
        layout.addWidget(self.table, 1)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement du catalogue"):
            current = combo_value(self.category)
            self.category.blockSignals(True)
            self.category.clear()
            self.category.addItem("Toutes les catégories", None)
            for category_id, name in self._services.library.list_categories():
                self.category.addItem(name, category_id)
            select_combo_value(self.category, current)
            self.category.blockSignals(False)
            rows = self._services.library.list_books(self.search.query(), combo_value(self.category),
                                                     self.available_only.isChecked(), self.show_inactive.isChecked())
            self._rows = {r.id: r for r in rows}
            self.table.set_rows([[r.code, r.title, r.author, r.category, r.copies, r.available,
                                  r.status if r.is_active else "Retiré", r.location] for r in rows],
                                [r.id for r in rows])

    def _selected(self) -> BookRow | None:
        row = self._rows.get(self.table.selected_id())
        if row is None:
            info(self, "Bibliothèque", "Sélectionnez un livre.")
        return row

    def _changed(self) -> None:
        self.refresh()
        self._on_change()

    def create(self) -> None:
        if BookDialog(self._services, self._user, parent=self).exec() == QDialog.DialogCode.Accepted:
            self._changed()

    def edit(self) -> None:
        book = self._selected()
        if book and BookDialog(self._services, self._user, book, self).exec() == QDialog.DialogCode.Accepted:
            self._changed()

    def lend(self) -> None:
        book = self._selected()
        if book and LoanDialog(self._services, self._user, book, self).exec() == QDialog.DialogCode.Accepted:
            self._changed()

    def toggle(self) -> None:
        book = self._selected()
        if book is None:
            return
        if book.is_active:
            question = (f"Retirer « {book.title} » du catalogue ?\n\nIl ne pourra plus être prêté et n'apparaîtra "
                        "plus dans la liste (cochez « Livres retirés » pour le revoir). Son historique est conservé.")
        else:
            question = f"Remettre « {book.title} » dans le catalogue ?"
        if not confirm(self, "Catalogue", question, danger=book.is_active):
            return
        with ui_guard(self, "la modification"):
            self._services.library.set_book_active(self._user, book.id, not book.is_active)
        self._changed()

    def delete(self) -> None:
        book = self._selected()
        if book and confirm(self, "Supprimer", f"Supprimer « {book.title} » du catalogue ?", danger=True):
            with ui_guard(self, "la suppression"):
                self._services.library.delete_book(self._user, book.id)
            self._changed()

    def categories(self) -> None:
        lib = self._services.library
        CategoriesDialog("Catégories de livres", lib.list_categories,
                         lambda name, cid: lib.save_category(self._user, name, cid),
                         lambda cid: lib.delete_category(self._user, cid), self).exec()
        self._changed()

    def history(self) -> None:
        book = self._selected()
        if book:
            LoanHistoryDialog(self._services, self._user, book, self).exec()

    def export(self, fmt: str):
        rows = [self._rows[i] for i in self.table.row_ids()]
        return self._services.exports.export_table(
            self._user, "bibliotheque", "Catalogue de la bibliothèque",
            (("Code", "text"), ("Titre", "text"), ("Auteur", "text"), ("Éditeur", "text"), ("Année", "text"),
             ("ISBN", "text"), ("Catégorie", "text"), ("Exemplaires", "text"), ("Disponibles", "text"),
             ("Emplacement", "text")),
            [[r.code, r.title, r.author, r.publisher, r.publication_year, r.isbn, r.category, r.copies, r.available,
              r.location] for r in rows], fmt, landscape=True)


class LoanHistoryDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, book: BookRow, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Historique — {book.title}")
        self.resize(820, 460)
        loans = services.library.list_loans(user, book_id=book.id)
        table = DataTable((Col("Élève", stretch=True), Col("Classe"), Col("Emprunté le", DATE),
                           Col("Retour prévu", DATE), Col("Rendu le", DATE), Col("Statut", STATUS)))
        table.set_rows([[l.student_name, l.class_name, l.loan_date, l.due_date, l.return_date, l.status()]
                        for l in loans])
        layout = QVBoxLayout(self)
        layout.addWidget(muted(f"{book.copies} exemplaire(s), {book.available} disponible(s) — "
                               f"{len(loans)} emprunt(s) au total"))
        layout.addWidget(table, 1)
        layout.addWidget(make_button("Fermer", slot=self.accept))


class LoansTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, on_change, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services, self._user, self._on_change = services, user, on_change
        self._rows: dict[int, LoanRow] = {}
        self.status = QComboBox()
        for label, value in (("Emprunts en cours", LOAN_STATUS_BORROWED), ("En retard", LOAN_STATUS_OVERDUE),
                             ("Rendus", LOAN_STATUS_RETURNED), ("Tout l'historique", None)):
            self.status.addItem(label, value)
        self.status.currentIndexChanged.connect(lambda _i: self.refresh())
        self.search = SearchBar("Livre, élève ou matricule…")
        self.search.search_changed.connect(lambda _q: self.refresh())
        self.table = DataTable((Col("Livre", stretch=True), Col("Élève"), Col("Classe"), Col("Emprunté le", DATE),
                                Col("Retour prévu", DATE), Col("Rendu le", DATE), Col("Statut", STATUS),
                                Col("Retard (jours)", INT)))
        top = QHBoxLayout()
        top.addWidget(self.status)
        top.addWidget(self.search, 1)
        if user.can(PERM_LIBRARY_MANAGE):
            top.addWidget(make_button("Nouvel emprunt", "primary", "plus", self.create))
            top.addWidget(make_button("Enregistrer le retour", "success", "check", self.give_back))
        if user.can(PERM_EXPORT):
            top.addWidget(export_button(self, self.export, context="l'export des emprunts"))
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.table, 1)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des emprunts"):
            rows = self._services.library.list_loans(self._user, status=combo_value(self.status),
                                                     query=self.search.query())
            self._rows = {r.id: r for r in rows}
            self.table.set_rows([[r.book_title, r.student_name, r.class_name, r.loan_date, r.due_date, r.return_date,
                                  r.status(), r.days_late()] for r in rows], [r.id for r in rows])

    def create(self) -> None:
        if LoanDialog(self._services, self._user, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self._on_change()

    def give_back(self) -> None:
        loan = self._rows.get(self.table.selected_id())
        if loan is None or loan.return_date:
            info(self, "Retour", "Sélectionnez un emprunt en cours.")
            return
        if confirm(self, "Retour", f"Enregistrer le retour de « {loan.book_title} » par {loan.student_name} "
                   "aujourd'hui ?"):
            with ui_guard(self, "l'enregistrement du retour"):
                self._services.library.return_book(self._user, loan.id)
            self.refresh()
            self._on_change()

    def export(self, fmt: str):
        rows = [self._rows[i] for i in self.table.row_ids()]
        if not rows:
            raise ValidationError("Aucun emprunt à exporter.")
        return self._services.exports.export_table(
            self._user, "emprunts", f"Emprunts — {self.status.currentText()}",
            (("Livre", "text"), ("Code", "text"), ("Élève", "text"), ("Matricule", "text"), ("Classe", "text"),
             ("Emprunté le", "date"), ("Retour prévu", "date"), ("Rendu le", "date"), ("Statut", "text"),
             ("Retard (jours)", "text")),
            [[r.book_title, r.book_code, r.student_name, r.matricule, r.class_name, r.loan_date, r.due_date,
              r.return_date, r.status(), r.days_late()] for r in rows], fmt, landscape=True)


class LibraryPage(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self.cards = {key: StatCard(title) for key, title in (("titles", "Titres"), ("copies", "Exemplaires"),
                                                              ("on_loan", "Empruntés"), ("overdue", "En retard"))}
        cards = QHBoxLayout()
        for card in self.cards.values():
            cards.addWidget(card)
        self.books = BooksTab(services, user, self.update_stats)
        self.loans = LoansTab(services, user, self.update_stats)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.books, "Livres")
        self.tabs.addTab(self.loans, "Emprunts")
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        layout = page_layout(self)
        layout.addLayout(page_header("Bibliothèque", "Catalogue, emprunts, retours et retards."))
        layout.addLayout(cards)
        layout.addWidget(self.tabs, 1)

    def update_stats(self) -> None:
        stats = self._services.library.stats()
        for key in self.cards:
            self.cards[key].set_value(str(getattr(stats, key)))

    def refresh(self) -> None:
        self.update_stats()
        self.tabs.currentWidget().refresh()
