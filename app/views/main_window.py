"""Fenêtre principale : barre latérale (selon les permissions), barre supérieure, pages."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.config import theme
from app.config.constants import APP_FULL_NAME, APP_NAME, APP_VERSION, THEME_DARK, THEME_LIGHT
from app.services.container import Services
from app.services.permissions import (
    PERM_AUDIT_VIEW,
    PERM_BACKUP,
    PERM_DASHBOARD,
    PERM_EXPORT,
    PERM_IMPORT,
    PERM_PAYMENTS_CREATE,
    PERM_PAYMENTS_VIEW,
    PERM_RECEIPTS_VIEW,
    PERM_REPORTS_VIEW,
    PERM_ATTENDANCE_VIEW,
    PERM_EQUIPMENT_VIEW,
    PERM_FEES_MANAGE,
    PERM_GRADES_EDIT,
    PERM_GRADES_VIEW,
    PERM_LIBRARY_VIEW,
    PERM_SCHOOL_SETUP,
    PERM_TEACHERS_VIEW,
    PERM_TIMETABLE_VIEW,
    PERM_SETTINGS,
    PERM_STUDENTS_VIEW,
    PERM_UNPAID_VIEW,
    PERM_USERS_MANAGE,
    CurrentUser,
)
from app.views.ui_helpers import ui_guard
from app.widgets.icons import icon

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class NavEntry:
    key: str
    label: str
    icon: str
    permissions: tuple[str, ...]
    factory: Callable[[Services, CurrentUser], QWidget]
    section: str = ""


# Chaque écran est importé par une instruction « import » écrite en clair (et non via importlib) :
# PyInstaller détecte ainsi automatiquement tous les écrans à inclure dans l'exécutable.
# L'import reste différé (dans la fonction) pour un démarrage rapide.
def _dashboard(services: Services, user: CurrentUser) -> QWidget:
    from app.views.dashboard_window import DashboardPage
    return DashboardPage(services, user)


def _students(services: Services, user: CurrentUser) -> QWidget:
    from app.views.students_window import StudentsPage
    return StudentsPage(services, user)


def _enrollments(services: Services, user: CurrentUser) -> QWidget:
    from app.views.enrollment_window import EnrollmentsPage
    return EnrollmentsPage(services, user)


def _payments(services: Services, user: CurrentUser) -> QWidget:
    from app.views.payment_window import PaymentsPage
    return PaymentsPage(services, user)


def _receipts(services: Services, user: CurrentUser) -> QWidget:
    from app.views.receipt_window import ReceiptsPage
    return ReceiptsPage(services, user)


def _unpaid(services: Services, user: CurrentUser) -> QWidget:
    from app.views.unpaid_window import UnpaidPage
    return UnpaidPage(services, user)


def _reports(services: Services, user: CurrentUser) -> QWidget:
    from app.views.reports_window import ReportsPage
    return ReportsPage(services, user)


def _import_export(services: Services, user: CurrentUser) -> QWidget:
    from app.views.import_export_window import ImportExportPage
    return ImportExportPage(services, user)


def _school(services: Services, user: CurrentUser) -> QWidget:
    from app.views.classes_window import SchoolSetupPage
    return SchoolSetupPage(services, user)


def _fees(services: Services, user: CurrentUser) -> QWidget:
    from app.views.tuition_window import TuitionPage
    return TuitionPage(services, user)


def _users(services: Services, user: CurrentUser) -> QWidget:
    from app.views.users_window import UsersPage
    return UsersPage(services, user)


def _system(services: Services, user: CurrentUser) -> QWidget:
    from app.views.backup_window import SystemPage
    return SystemPage(services, user)


def _settings(services: Services, user: CurrentUser) -> QWidget:
    from app.views.settings_window import SettingsPage
    return SettingsPage(services, user)


def _teachers(services: Services, user: CurrentUser) -> QWidget:
    from app.views.teachers_window import TeachersPage
    return TeachersPage(services, user)


def _grades(services: Services, user: CurrentUser) -> QWidget:
    from app.views.grades_window import GradesPage
    return GradesPage(services, user)


def _timetable(services: Services, user: CurrentUser) -> QWidget:
    from app.views.timetable_window import TimetablePage
    return TimetablePage(services, user)


def _attendance(services: Services, user: CurrentUser) -> QWidget:
    from app.views.attendance_window import AttendancePage
    return AttendancePage(services, user)


def _library(services: Services, user: CurrentUser) -> QWidget:
    from app.views.library_window import LibraryPage
    return LibraryPage(services, user)


def _equipment(services: Services, user: CurrentUser) -> QWidget:
    from app.views.equipment_window import EquipmentPage
    return EquipmentPage(services, user)


def _subjects(services: Services, user: CurrentUser) -> QWidget:
    from app.views.subjects_window import SubjectsPage
    return SubjectsPage(services, user)


SCOLARITE, PEDAGOGIE, VIE_SCOLAIRE, FINANCES, RESSOURCES, ADMIN = (
    "SCOLARITÉ", "PÉDAGOGIE", "VIE SCOLAIRE", "FINANCES", "RESSOURCES", "ADMINISTRATION")

NAVIGATION: tuple[NavEntry, ...] = (
    NavEntry("dashboard", "Tableau de bord", "dashboard", (PERM_DASHBOARD,), _dashboard),
    NavEntry("students", "Élèves", "students", (PERM_STUDENTS_VIEW,), _students, SCOLARITE),
    NavEntry("enrollments", "Inscriptions", "enroll", (PERM_STUDENTS_VIEW,), _enrollments, SCOLARITE),
    NavEntry("school", "Classes & années", "school", (PERM_SCHOOL_SETUP,), _school, SCOLARITE),
    NavEntry("teachers", "Enseignants", "teacher", (PERM_TEACHERS_VIEW,), _teachers, PEDAGOGIE),
    NavEntry("subjects", "Matières & coefficients", "subjects", (PERM_SCHOOL_SETUP,), _subjects, PEDAGOGIE),
    NavEntry("grades", "Notes & bulletins", "grades", (PERM_GRADES_VIEW, PERM_GRADES_EDIT), _grades, PEDAGOGIE),
    NavEntry("timetable", "Emplois du temps", "calendar", (PERM_TIMETABLE_VIEW,), _timetable, PEDAGOGIE),
    NavEntry("attendance", "Absences & retards", "clock", (PERM_ATTENDANCE_VIEW,), _attendance, VIE_SCOLAIRE),
    NavEntry("payments", "Paiements", "payment", (PERM_PAYMENTS_VIEW,), _payments, FINANCES),
    NavEntry("receipts", "Reçus", "receipt", (PERM_RECEIPTS_VIEW,), _receipts, FINANCES),
    NavEntry("unpaid", "Impayés", "unpaid", (PERM_UNPAID_VIEW,), _unpaid, FINANCES),
    NavEntry("reports", "Rapports financiers", "reports", (PERM_REPORTS_VIEW,), _reports, FINANCES),
    NavEntry("fees", "Frais de scolarité", "payment", (PERM_FEES_MANAGE,), _fees, FINANCES),
    NavEntry("library", "Bibliothèque", "library", (PERM_LIBRARY_VIEW,), _library, RESSOURCES),
    NavEntry("equipment", "Matériel scolaire", "box", (PERM_EQUIPMENT_VIEW,), _equipment, RESSOURCES),
    NavEntry("import_export", "Import / Export", "import", (PERM_IMPORT, PERM_EXPORT), _import_export, ADMIN),
    NavEntry("users", "Utilisateurs", "users", (PERM_USERS_MANAGE,), _users, ADMIN),
    NavEntry("system", "Sauvegardes & journal", "backup", (PERM_BACKUP, PERM_AUDIT_VIEW), _system, ADMIN),
    NavEntry("settings", "Paramètres", "settings", (PERM_SETTINGS,), _settings, ADMIN),
)

# Modules indispensables, vérifiés par « SYSGEST-SCOL.exe --self-test ».
REQUIRED_MODULES: tuple[str, ...] = (
    "app.views.dashboard_window", "app.views.students_window", "app.views.student_details_window",
    "app.views.enrollment_window", "app.views.payment_window", "app.views.receipt_window",
    "app.views.unpaid_window", "app.views.reports_window", "app.views.import_export_window",
    "app.views.classes_window", "app.views.school_years_window", "app.views.tuition_window",
    "app.views.users_window", "app.views.backup_window", "app.views.settings_window",
    "app.views.teachers_window", "app.views.subjects_window", "app.views.grades_window",
    "app.services.pdf.report_card_pdf", "app.views.timetable_window", "app.services.pdf.timetable_pdf",
    "app.views.attendance_window", "app.views.library_window", "app.views.equipment_window",
    "app.views.categories_dialog", "app.views.global_search", "app.views.help_dialog",
    "app.views.login_window", "app.views.printing", "app.views.student_picker", "app.views.pdf_preview",
    "app.widgets.charts", "app.widgets.signature_pad", "app.widgets.student_form",
    "app.services.pdf.receipt_pdf", "app.services.pdf.table_pdf", "app.services.pdf.student_pdf",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtCharts", "PySide6.QtSvg", "PySide6.QtPrintSupport",
    "pandas", "openpyxl", "reportlab", "bcrypt", "PIL.Image",
)


class MainWindow(QMainWindow):
    closed = Signal()

    def __init__(self, services: Services, user: CurrentUser, demo: bool = False,
                 start_key: str | None = None) -> None:
        super().__init__()
        self._services = services
        self.user = user
        self.logout_requested = False
        # Changement de thème : la fenêtre est reconstruite sans nouvelle connexion.
        self.reload_requested = False
        self._closing_handled = False
        self.entries = [e for e in NAVIGATION if any(user.can(p) for p in e.permissions)]
        self.pages: dict[str, QWidget] = {}
        self.nav_buttons: dict[str, QPushButton] = {}
        self.current_key: str | None = None

        self.setWindowTitle(f"{APP_NAME} — {APP_FULL_NAME}" + ("  [DÉMONSTRATION]" if demo else ""))
        self.resize(1360, 840)
        self.setMinimumSize(1100, 680)

        self.stack = QStackedWidget()
        self.stack.setObjectName("ContentArea")
        content = QVBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)
        content.addWidget(self._build_top_bar(demo))
        content.addWidget(self.stack, 1)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_sidebar())
        layout.addLayout(content, 1)
        self.setCentralWidget(central)
        self.statusBar().showMessage(f"Base de données : {services.settings.db_path}")

        QShortcut(QKeySequence("F5"), self, activated=self.refresh_from_user)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_global_search)
        QShortcut(QKeySequence("F1"), self, activated=self.show_help)
        if user.can(PERM_PAYMENTS_CREATE):
            QShortcut(QKeySequence("Ctrl+P"), self, activated=self.quick_payment)
        if self.entries:
            keys = [e.key for e in self.entries]
            self.navigate(start_key if start_key in keys else keys[0])

    # ------------------------------------------------------------ construction
    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(236)
        title = QLabel(APP_NAME)
        title.setObjectName("SidebarTitle")
        subtitle = QLabel(APP_FULL_NAME)
        subtitle.setObjectName("SidebarSubtitle")
        subtitle.setWordWrap(True)
        group = QButtonGroup(self)
        group.setExclusive(True)
        nav_widget = QWidget()
        nav_widget.setObjectName("SidebarNav")
        nav = QVBoxLayout(nav_widget)
        nav.setContentsMargins(0, 0, 0, 0)
        nav.setSpacing(2)
        section = None
        for entry in self.entries:
            if entry.section and entry.section != section:
                section = entry.section
                header = QLabel(section)
                header.setObjectName("SidebarSection")
                nav.addWidget(header)
            button = QPushButton("  " + entry.label.replace("&", "&&"))  # « & » = raccourci pour Qt
            button.setObjectName("SidebarButton")
            button.setCheckable(True)
            button.setIcon(icon(entry.icon, theme.SIDEBAR_TEXT, "#FFFFFF"))
            button.setIconSize(QSize(18, 18))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, k=entry.key: self.navigate(k))
            group.addButton(button)
            nav.addWidget(button)
            self.nav_buttons[entry.key] = button
        footer = QLabel(f"Version {APP_VERSION}")
        footer.setObjectName("SidebarFooter")
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 0, 0, 8)
        layout.setSpacing(0)
        nav.addStretch(1)
        scroll = QScrollArea()
        scroll.setObjectName("SidebarScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(nav_widget)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addWidget(scroll, 1)
        layout.addWidget(footer)
        return sidebar

    def _build_top_bar(self, demo: bool) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(52)
        school = self._services.app_settings.school_info().name
        school_label = QLabel()
        school_label.setObjectName("SectionTitle")
        school_label.setToolTip(school)
        # Nom long : raccourci avec « … » (le nom complet reste en info-bulle).
        school_label.setText(school_label.fontMetrics().elidedText(school, Qt.TextElideMode.ElideRight, 300))
        self.year_badge = QLabel()
        self.year_badge.setObjectName("YearBadge")
        self.global_search = QLineEdit()
        self.global_search.setPlaceholderText("Recherche globale (Ctrl+K)…")
        self.global_search.setClearButtonEnabled(True)
        self.global_search.addAction(icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.global_search.setMinimumWidth(200)
        self.global_search.setMaximumWidth(300)
        self.global_search.returnPressed.connect(self.open_global_search)
        # Menu de l'utilisateur : mot de passe et apparence (barre supérieure allégée).
        same = self.user.full_name.strip().lower() == self.user.role_label.lower()
        self.user_button = QPushButton(self.user.full_name if same else f"{self.user.full_name} · {self.user.role_label}")
        self.user_button.setObjectName("TopBarButton")
        self.user_button.setIcon(icon("user"))
        self.user_button.setToolTip(f"Connecté : {self.user.username} ({self.user.role_label})")
        user_menu = QMenu(self.user_button)
        dark = theme.is_dark()
        self.theme_button = user_menu.addAction(icon("sun" if dark else "moon"), "Mode clair" if dark else "Mode sombre")
        self.theme_button.triggered.connect(lambda _c=False: self.toggle_theme())
        user_menu.addAction(icon("key"), "Changer mon mot de passe", self.change_password)
        self.user_button.setMenu(user_menu)
        refresh_button = QPushButton("Actualiser")
        refresh_button.setObjectName("TopBarButton")
        refresh_button.setIcon(icon("refresh"))
        refresh_button.setToolTip("Recharge l'écran affiché avec les dernières données (F5)")
        refresh_button.clicked.connect(self.refresh_from_user)
        help_button = QPushButton("Aide")
        help_button.setObjectName("TopBarButton")
        help_button.setIcon(icon("list"))
        help_button.setToolTip("Guide d'utilisation (F1)")
        help_button.clicked.connect(self.show_help)
        logout = QPushButton("Déconnexion")
        logout.setObjectName("TopBarButton")
        logout.setIcon(icon("logout"))
        logout.clicked.connect(self.logout)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 14, 0)
        layout.addWidget(school_label)
        layout.addSpacing(10)
        layout.addWidget(self.year_badge)
        if demo:
            badge = QLabel("DÉMONSTRATION")
            badge.setObjectName("DemoBadge")
            layout.addWidget(badge)
        layout.addStretch(1)
        layout.addWidget(self.global_search)
        layout.addSpacing(10)
        for badge_label in bar.findChildren(QLabel):
            if badge_label.objectName() in ("YearBadge", "DemoBadge"):
                badge_label.setFixedHeight(26)
        layout.addWidget(refresh_button)
        layout.addWidget(self.user_button)
        layout.addWidget(help_button)
        layout.addWidget(logout)
        self._update_year_badge()
        return bar

    def _update_year_badge(self) -> None:
        year = self._services.school.get_active_year()
        self.year_badge.setText(f"Année {year.label}" if year else "Aucune année active")

    # ------------------------------------------------------------ navigation
    def page(self, key: str) -> QWidget:
        if key not in self.pages:
            entry = next(e for e in self.entries if e.key == key)
            page = entry.factory(self._services, self.user)
            restored = getattr(page, "restored", None)
            if restored is not None:
                restored.connect(self._after_restore)
            requested = getattr(page, "navigate_requested", None)
            if requested is not None:
                requested.connect(self.navigate)
            self.stack.addWidget(page)
            self.pages[key] = page
        return self.pages[key]

    def navigate(self, key: str) -> None:
        with ui_guard(self, "l'ouverture de la page"):
            page = self.page(key)
            self.stack.setCurrentWidget(page)
            self.nav_buttons[key].setChecked(True)
            self.current_key = key
            self.refresh_current()

    def refresh_current(self) -> None:
        page = self.stack.currentWidget()
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            with ui_guard(self, "l'actualisation"):
                refresh()
        if page is not None:
            from PySide6.QtWidgets import QComboBox

            from app.views.ui_helpers import fit_combo

            for combo in page.findChildren(QComboBox):  # listes jamais tronquées
                if combo.count() and not combo.isEditable():
                    fit_combo(combo, minimum=90)
        self._update_year_badge()

    def show_help(self) -> None:
        from app.views.help_dialog import HelpDialog

        HelpDialog(self).exec()

    def refresh_from_user(self) -> None:
        """Bouton « Actualiser » / F5 : recharge l'écran et le confirme dans la barre d'état."""
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.refresh_current()
        finally:
            QGuiApplication.restoreOverrideCursor()
        entry = next((e for e in self.entries if e.key == self.current_key), None)
        self.statusBar().showMessage(
            f"✓ {entry.label if entry else 'Écran'} actualisé à {datetime.now():%H:%M:%S}", 5000)

    def open_global_search(self) -> None:
        from app.views.global_search import GlobalSearchDialog

        GlobalSearchDialog(self._services, self.user, self.global_search.text(), self).exec()
        self.global_search.clear()
        self.refresh_current()

    def quick_payment(self) -> None:
        from app.views.payment_window import PaymentDialog

        PaymentDialog(self._services, self.user, parent=self).exec()
        self.refresh_current()

    # ------------------------------------------------------------ session
    def change_password(self) -> None:
        from app.views.login_window import ChangePasswordDialog

        dialog = ChangePasswordDialog(self._services, self.user, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.updated_user:
            self.user = dialog.updated_user
            self.statusBar().showMessage("Mot de passe modifié.", 5000)

    def toggle_theme(self) -> None:
        target = THEME_LIGHT if theme.is_dark() else THEME_DARK
        with ui_guard(self, "le changement de thème") as guard:
            self.user = self._services.auth.set_theme(self.user, target)
        if guard.ok:
            self.reload_requested = True
            self._closing_handled = True  # ce n'est pas une déconnexion
            self.close()

    def logout(self) -> None:
        self.logout_requested = True
        self.close()

    def _after_restore(self) -> None:
        # Les comptes de la sauvegarde peuvent différer : reconnexion obligatoire.
        self._closing_handled = True
        self.logout_requested = True
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._closing_handled:
            try:
                self._services.auth.logout(self.user)
            except Exception:
                logger.exception("Journalisation de la déconnexion impossible")
        self._closing_handled = True
        super().closeEvent(event)
        self.closed.emit()
