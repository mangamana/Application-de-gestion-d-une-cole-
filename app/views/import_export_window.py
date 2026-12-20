"""Import des élèves (Excel/CSV) avec prévisualisation, et exports."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.config import theme
from app.services.container import Services
from app.services.import_service import ImportPreview
from app.services.permissions import PERM_EXPORT, PERM_IMPORT, CurrentUser
from app.views.ui_helpers import (
    banner,
    combo_value,
    confirm,
    deliver_export,
    fill_year_combo,
    info,
    make_button,
    muted,
    open_path,
    page_header,
    page_layout,
    ui_guard,
)
from app.widgets.data_table import INT, Col, DataTable


class ImportTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self.preview: ImportPreview | None = None

        steps = muted("1. Choisir un fichier  →  2. Vérifier la prévisualisation  →  3. Importer.  "
                      "Les élèves déjà existants (même matricule) ne sont jamais modifiés ; "
                      "les doublons probables (même nom et date de naissance) ne sont importés que si vous "
                      "le demandez.")
        steps.setWordWrap(True)
        self.file_label = QLabel("Aucun fichier sélectionné")
        self.file_label.setObjectName("SectionTitle")
        file_row = QHBoxLayout()
        file_row.addWidget(make_button("Choisir un fichier (.xlsx, .csv)", "primary", "upload", self.choose_file))
        file_row.addWidget(make_button("Télécharger le modèle Excel", icon_name="download", slot=self.save_template))
        file_row.addWidget(self.file_label, 1)

        self.summary = banner("Colonnes attendues : matricule, nom, prenom, sexe, date_naissance, lieu_naissance, "
                              "telephone, adresse, parent, telephone_parent, adresse_parent, classe.")

        self.new_table = DataTable((Col("N°", INT), Col("Matricule"), Col("Élève", stretch=True),
                                    Col("Sexe"), Col("Date de naissance"), Col("Classe"), Col("Parent")))
        self.duplicate_table = DataTable((Col("N°", INT), Col("Matricule"), Col("Élève"),
                                          Col("Semblable à", stretch=True)))
        self.existing_table = DataTable((Col("N°", INT), Col("Matricule"), Col("Élève", stretch=True)))
        self.error_table = DataTable((Col("N°", INT), Col("Matricule"), Col("Élève"),
                                      Col("Erreur(s)", stretch=True)))
        self.tabs = QTabWidget()
        self.tabs.addTab(self.new_table, "Nouvelles")
        self.tabs.addTab(self.duplicate_table, "Doublons probables")
        self.tabs.addTab(self.existing_table, "Déjà existantes")
        self.tabs.addTab(self.error_table, "Erreurs")

        self.year_combo = QComboBox()
        self.include_duplicates = QCheckBox("Importer aussi les doublons probables")
        self.include_duplicates.setToolTip("Cochez seulement après avoir vérifié qu'il s'agit d'autres élèves.")
        self.include_duplicates.toggled.connect(lambda _c: self._update_import_button())
        self.import_button = make_button("Importer", "success", "check", self.run_import)
        self.import_button.setEnabled(False)
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel("Inscrire les élèves importés (colonne « classe ») pour l'année :"))
        bottom.addWidget(self.year_combo)
        bottom.addStretch(1)
        bottom.addWidget(self.include_duplicates)
        bottom.addWidget(self.import_button)

        layout = QVBoxLayout(self)
        layout.addWidget(steps)
        layout.addLayout(file_row)
        layout.addWidget(self.summary)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(bottom)

    def refresh(self) -> None:
        fill_year_combo(self.year_combo, self._services.school.list_years(), include_all=True,
                        all_label="— Ne pas inscrire —")

    def choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choisir le fichier des élèves", str(Path.home()),
                                              "Fichiers élèves (*.xlsx *.csv)")
        if path:
            self.load(Path(path))

    def load(self, path: Path) -> None:
        self.preview = None
        self.import_button.setEnabled(False)
        self.file_label.setText(path.name)
        with ui_guard(self, "la lecture du fichier") as guard:
            self.preview = self._services.imports.preview(path)
        if not guard.ok or self.preview is None:
            self.summary.setText("Le fichier n'a pas pu être analysé. Corrigez-le puis réessayez.")
            for table in (self.new_table, self.duplicate_table, self.existing_table, self.error_table):
                table.set_rows([])
            return
        p = self.preview
        self.summary.setText(
            f"<b>{p.total} lignes trouvées</b> &nbsp;·&nbsp; <span style='color:{theme.SUCCESS}'><b>{len(p.new_rows)} "
            f"nouvelles</b></span> &nbsp;·&nbsp; <span style='color:{theme.WARNING}'><b>"
            f"{len(p.duplicate_rows)} doublons probables</b></span> "
            f"&nbsp;·&nbsp; <b>{len(p.existing_rows)} déjà existantes</b> (ignorées) "
            f"&nbsp;·&nbsp; <span style='color:{theme.DANGER}'><b>{len(p.error_rows)} erreurs</b></span> (non importées)"
            + (f"<br>Colonnes ignorées : {', '.join(p.ignored_columns)}" if p.ignored_columns else "")
        )
        self.new_table.set_rows([[r.line, r.data.matricule, f"{r.data.last_name.upper()} {r.data.first_name}",
                                  r.data.gender or "", r.data.birth_date.strftime("%d/%m/%Y") if r.data.birth_date else "",
                                  r.class_name or "", r.data.guardian_name or ""] for r in p.new_rows])
        self.duplicate_table.set_rows([[r.line, r.data.matricule, r.display_name, " ; ".join(r.similar_to)]
                                       for r in p.duplicate_rows])
        self.existing_table.set_rows([[r.line, r.data.matricule, r.display_name] for r in p.existing_rows])
        self.error_table.set_rows([[r.line, r.raw.get("matricule") or "", r.display_name, " ; ".join(r.errors)]
                                   for r in p.error_rows])
        self.tabs.setTabText(0, f"Nouvelles ({len(p.new_rows)})")
        self.tabs.setTabText(1, f"Doublons probables ({len(p.duplicate_rows)})")
        self.tabs.setTabText(2, f"Déjà existantes ({len(p.existing_rows)})")
        self.tabs.setTabText(3, f"Erreurs ({len(p.error_rows)})")
        self.tabs.setCurrentIndex(3 if p.error_rows else 1 if p.duplicate_rows else 0)
        self.include_duplicates.setChecked(False)
        self.include_duplicates.setEnabled(bool(p.duplicate_rows))
        self._update_import_button()

    def _count_to_import(self) -> int:
        if self.preview is None:
            return 0
        extra = len(self.preview.duplicate_rows) if self.include_duplicates.isChecked() else 0
        return len(self.preview.new_rows) + extra

    def _update_import_button(self) -> None:
        count = self._count_to_import()
        self.import_button.setText(f"Importer {count} élève(s)")
        self.import_button.setEnabled(count > 0)

    def run_import(self) -> None:
        if self.preview is None:
            return
        p = self.preview
        include = self.include_duplicates.isChecked()
        text = f"Importer {self._count_to_import()} nouvel(s) élève(s) ?"
        if p.duplicate_rows and not include:
            text += f"\n\n{len(p.duplicate_rows)} doublon(s) probable(s) ne seront pas importés."
        elif include:
            text += f"\n\nDont {len(p.duplicate_rows)} doublon(s) probable(s) que vous avez vérifiés."
        if p.error_rows:
            text += f"\n\n{len(p.error_rows)} ligne(s) en erreur ne seront pas importées."
        if not confirm(self, "Confirmer l'import", text):
            return
        with ui_guard(self, "l'import") as guard:
            result = self._services.imports.execute(self._user, p, year_id=combo_value(self.year_combo),
                                                    include_duplicates=include)
        if not guard.ok:
            return
        message = (f"{result.created} élève(s) créé(s), {result.enrolled} inscrit(s).\n"
                   f"{result.skipped_existing} déjà existant(s) ignoré(s), "
                   f"{result.skipped_duplicates} doublon(s) probable(s) ignoré(s), "
                   f"{result.skipped_errors} ligne(s) en erreur.")
        if result.warnings:
            message += "\n\nAvertissements :\n• " + "\n• ".join(result.warnings[:15])
        info(self, "Import terminé", message)
        self.load(p.file_path)

    def save_template(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Enregistrer le modèle",
                                              str(Path.home() / "modele_import_eleves.xlsx"), "Excel (*.xlsx)")
        if not path:
            return
        with ui_guard(self, "la création du modèle") as guard:
            self._services.imports.write_template(Path(path))
        if guard.ok and confirm(self, "Modèle créé", f"Modèle enregistré :\n{path}\n\nL'ouvrir maintenant ?"):
            with ui_guard(self, "l'ouverture du fichier"):
                open_path(Path(path))


class ExportTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self.year_combo = QComboBox()
        self.format_combo = QComboBox()
        for label, fmt in (("Excel (.xlsx)", "xlsx"), ("CSV (.csv)", "csv"), ("PDF (.pdf)", "pdf")):
            self.format_combo.addItem(label, fmt)

        options = QGroupBox("Options")
        form = QFormLayout(options)
        form.addRow("Année scolaire :", self.year_combo)
        form.addRow("Format :", self.format_combo)

        exports = QGroupBox("Exporter")
        grid = QVBoxLayout(exports)
        for title, description, method in (
            ("Élèves", "Liste des élèves inscrits avec leur situation financière.", services.exports.export_students),
            ("Inscriptions", "Toutes les inscriptions de l'année, avec leur statut.", services.exports.export_enrollments),
            ("Paiements", "Tous les paiements valides de l'année.", services.exports.export_payments),
            ("Impayés", "Élèves ayant un reste à payer.", services.exports.export_unpaid),
            ("Historique", "Tous les paiements, y compris les annulations.", services.exports.export_history),
        ):
            row = QHBoxLayout()
            button = make_button(f"Exporter : {title}", "primary", "download",
                                 lambda m=method, t=title: self.export(m, t))
            button.setMinimumWidth(220)
            row.addWidget(button)
            row.addWidget(muted(description), 1)
            grid.addLayout(row)

        layout = QVBoxLayout(self)
        layout.addWidget(options)
        layout.addWidget(exports)
        other = muted("Autres exports (Excel, CSV, PDF) directement dans chaque module : notes et bulletins, "
                      "absences et retards, emplois du temps, enseignants, bibliothèque, matériel, "
                      "rapports financiers, liste des élèves filtrée, liste d'une classe.")
        other.setWordWrap(True)
        layout.addWidget(other)
        folder = QHBoxLayout()
        folder.addWidget(muted(f"Dossier des exports : {services.settings.exports_dir}"), 1)
        folder.addWidget(make_button("Ouvrir le dossier", icon_name="folder",
                                     slot=lambda: open_path(services.settings.exports_dir)))
        layout.addLayout(folder)
        layout.addStretch(1)

    def refresh(self) -> None:
        fill_year_combo(self.year_combo, self._services.school.list_years())

    def export(self, method, title: str) -> None:
        year_id = combo_value(self.year_combo)
        if not year_id:
            info(self, "Export", "Aucune année scolaire n'est disponible.")
            return
        with ui_guard(self, f"l'export « {title} »") as guard:
            path = method(self._user, year_id, combo_value(self.format_combo))
        if guard.ok:
            deliver_export(self, path)


class ImportExportPage(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tabs = QTabWidget()
        self.import_tab = ImportTab(services, user) if user.can(PERM_IMPORT) else None
        self.export_tab = ExportTab(services, user) if user.can(PERM_EXPORT) else None
        if self.import_tab:
            self.tabs.addTab(self.import_tab, "Importer des élèves")
        if self.export_tab:
            self.tabs.addTab(self.export_tab, "Exporter")
        layout = page_layout(self)
        layout.addLayout(page_header("Import / Export", "Échange de données avec Excel, CSV et PDF."))
        layout.addWidget(self.tabs, 1)

    def refresh(self) -> None:
        for tab in (self.import_tab, self.export_tab):
            if tab is not None:
                tab.refresh()
