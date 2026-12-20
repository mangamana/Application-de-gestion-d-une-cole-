"""Sauvegardes / restauration de la base et journal d'audit."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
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

from app.config.constants import AUDIT_ACTION_LABELS
from app.services.container import Services
from app.services.permissions import PERM_AUDIT_VIEW, PERM_BACKUP, CurrentUser
from app.services.system_service import get_database_overview
from app.utils.formatters import format_file_size
from app.views.ui_helpers import (
    banner,
    combo_value,
    confirm,
    date_edit,
    from_qdate,
    info,
    make_button,
    muted,
    open_path,
    page_header,
    page_layout,
    ui_guard,
)
from app.widgets.data_table import DATE, Col, DataTable
from app.widgets.search_bar import SearchBar


class BackupTab(QWidget):
    restored = Signal()

    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user

        info_box = QGroupBox("Base de données")
        self.db_path = QLabel()
        self.db_path.setWordWrap(True)
        self.db_size = QLabel()
        self.db_version = QLabel()
        form = QFormLayout(info_box)
        form.addRow("Fichier :", self.db_path)
        form.addRow("Taille :", self.db_size)
        form.addRow("Version du schéma :", self.db_version)
        self.last_backup = QLabel()
        self.last_backup.setWordWrap(True)
        form.addRow("Dernière sauvegarde :", self.last_backup)

        actions = QHBoxLayout()
        actions.addWidget(make_button("SAUVEGARDER LA BASE", "success", "backup", self.backup))
        actions.addWidget(make_button("Sauvegarder vers un dossier…", icon_name="folder", slot=self.backup_to_folder,
                                      tooltip="Clé USB, disque externe, dossier partagé…"))
        actions.addWidget(make_button("RESTAURER LA SAUVEGARDE SÉLECTIONNÉE", "danger", "refresh", self.restore_selected))
        actions.addWidget(make_button("Restaurer depuis un fichier…", icon_name="upload", slot=self.restore_file))
        actions.addStretch(1)
        actions.addWidget(make_button("Ouvrir le dossier", icon_name="folder",
                                      slot=lambda: open_path(services.backups.backups_dir)))

        self.table = DataTable((Col("Fichier", stretch=True), Col("Date", DATE), Col("Taille")))
        layout = QVBoxLayout(self)
        layout.addWidget(info_box)
        layout.addLayout(actions)
        layout.addWidget(banner("Conseil : sauvegardez chaque jour et copiez régulièrement le dossier "
                                f"« {services.backups.backups_dir} » sur une clé USB ou un autre ordinateur."))
        layout.addWidget(self.table, 1)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement des sauvegardes"):
            overview = get_database_overview(self._services.database)
            self.db_path.setText(str(overview.db_path))
            self.db_size.setText(format_file_size(overview.size_bytes))
            self.db_version.setText(f"v{overview.schema_version}")
            last = self._services.backups.last_backup()
            if last is None:
                self.last_backup.setText("aucune — pensez à sauvegarder régulièrement.")
            else:
                when, path = last
                late = "  ⚠ plus de 7 jours" if self._services.backups.backup_overdue() else ""
                self.last_backup.setText(f"{when:%d/%m/%Y à %H:%M}{late}\n{path}")
            backups = self._services.backups.list_backups()
            self.table.set_rows([[b.path.name, b.created_at, format_file_size(b.size_bytes)] for b in backups],
                                [str(b.path) for b in backups])

    def backup(self) -> None:
        with ui_guard(self, "la sauvegarde") as guard:
            path = self._services.backups.create_backup(self._user)
        if guard.ok:
            info(self, "Sauvegarde terminée", f"La base a été sauvegardée :\n{path}")
            self.refresh()

    def backup_to_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Dossier de destination de la sauvegarde", str(Path.home()))
        if not folder:
            return
        with ui_guard(self, "la sauvegarde") as guard:
            path = self._services.backups.create_backup(self._user, folder=Path(folder))
        if guard.ok:
            info(self, "Sauvegarde terminée", f"La base a été sauvegardée :\n{path}")
            self.refresh()

    def restore_selected(self) -> None:
        selected = self.table.selected_id()
        if selected is None:
            info(self, "Restauration", "Sélectionnez une sauvegarde dans la liste.")
            return
        self._restore(Path(selected))

    def restore_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choisir une sauvegarde", str(self._services.backups.backups_dir),
                                              "Base SYSGEST-SCOL (*.db)")
        if path:
            self._restore(Path(path))

    def _restore(self, path: Path) -> None:
        if not confirm(
            self, "Restaurer une sauvegarde",
            f"Restaurer « {path.name} » ?\n\nToutes les données actuelles seront remplacées par celles de la "
            "sauvegarde. Une copie de sécurité de la base actuelle sera créée automatiquement.\n\n"
            "Vous serez ensuite déconnecté.", danger=True,
        ):
            return
        with ui_guard(self, "la restauration") as guard:
            safety = self._services.backups.restore_backup(self._user, path)
        if guard.ok:
            info(self, "Restauration terminée",
                 f"La base a été restaurée depuis {path.name}.\nCopie de sécurité : {safety.name}\n\n"
                 "Veuillez vous reconnecter.")
            self.restored.emit()


class AuditTab(QWidget):
    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self.search = SearchBar("Utilisateur ou description…")
        self.search.search_changed.connect(lambda _q: self.refresh())
        self.action = QComboBox()
        self.action.addItem("Toutes les actions", None)
        for code, label in sorted(AUDIT_ACTION_LABELS.items(), key=lambda x: x[1]):
            self.action.addItem(label, code)
        self.action.currentIndexChanged.connect(lambda _i: self.refresh())
        self.use_dates = QCheckBox("Du")
        self.date_from = date_edit()
        self.date_to = date_edit()
        self.use_dates.toggled.connect(lambda _c: self.refresh())
        for edit in (self.date_from, self.date_to):
            edit.dateChanged.connect(lambda _d: self.use_dates.isChecked() and self.refresh())
        filters = QHBoxLayout()
        filters.addWidget(self.search, 2)
        filters.addWidget(self.action)
        filters.addWidget(self.use_dates)
        filters.addWidget(self.date_from)
        filters.addWidget(QLabel("au"))
        filters.addWidget(self.date_to)
        self.table = DataTable((Col("Date", DATE), Col("Utilisateur"), Col("Action"), Col("Description", stretch=True)))
        self.count = muted()
        layout = QVBoxLayout(self)
        layout.addLayout(filters)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.count)

    def refresh(self) -> None:
        with ui_guard(self, "le chargement du journal"):
            dates = self.use_dates.isChecked()
            rows = self._services.audit.list_logs(
                self._user, action=combo_value(self.action), query=self.search.query(),
                date_from=from_qdate(self.date_from.date()) if dates else None,
                date_to=from_qdate(self.date_to.date()) if dates else None,
            )
            self.table.set_rows([[r.created_at, r.username, r.action_label, r.description] for r in rows],
                                [r.id for r in rows])
            self.count.setText(f"{len(rows)} opération(s) (2 000 au maximum affichées)")


class SystemPage(QWidget):
    restored = Signal()

    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tabs = QTabWidget()
        self.backup_tab = BackupTab(services, user) if user.can(PERM_BACKUP) else None
        self.audit_tab = AuditTab(services, user) if user.can(PERM_AUDIT_VIEW) else None
        if self.backup_tab:
            self.backup_tab.restored.connect(self.restored.emit)
            self.tabs.addTab(self.backup_tab, "Sauvegardes")
        if self.audit_tab:
            self.tabs.addTab(self.audit_tab, "Journal d'audit")
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        layout = page_layout(self)
        layout.addLayout(page_header("Sauvegardes & journal", "Protection des données et traçabilité des opérations."))
        layout.addWidget(self.tabs, 1)

    def refresh(self) -> None:
        widget = self.tabs.currentWidget()
        if widget is not None and hasattr(widget, "refresh"):
            widget.refresh()
