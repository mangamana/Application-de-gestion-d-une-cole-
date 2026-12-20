"""Point d'entrée de SYSGEST-SCOL : ``python -m app.main`` (``--demo`` pour la démonstration)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import traceback
from types import TracebackType

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from app.config import theme
from app.config.constants import APP_NAME, APP_VERSION, THEME_LIGHT
from app.config.settings import demo_settings, get_settings
from app.database.database import Database, set_database
from app.database.init_db import initialize_database
from app.utils.logger import setup_logging

logger = logging.getLogger("app")


def _install_exception_hook() -> None:
    """Toute erreur non gérée est journalisée et signalée sans fermer l'application."""

    def handle(exc_type: type[BaseException], exc: BaseException, tb: TracebackType | None):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        logger.critical("Erreur non gérée :\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))
        if QApplication.instance() is not None:
            QMessageBox.critical(
                None,
                "Erreur inattendue",
                "Une erreur inattendue s'est produite. L'opération a été interrompue.\n\n"
                f"Détail : {exc}\n\nConsultez le journal dans le dossier logs/.",
            )

    sys.excepthook = handle


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=APP_NAME)
    parser.add_argument("--demo", action="store_true",
                        help="Utiliser la base de démonstration (dossier demo/, séparé des données réelles).")
    parser.add_argument("--self-test", nargs="?", const="", default=None, metavar="RAPPORT",
                        help="Vérifie que l'application est complète (modules, ressources, base, PDF) "
                             "sans ouvrir de fenêtre, écrit un rapport et quitte (code 0 = OK).")
    return parser.parse_args(argv)


def self_test(report_path: str = "") -> int:
    """Contrôle d'intégrité (utilisé après chaque génération de l'exécutable).

    Ne crée rien à côté de l'exécutable : tout se passe dans un dossier temporaire.
    """
    import importlib
    import tempfile
    from pathlib import Path

    from app.config.settings import load_settings

    lines: list[str] = []
    errors = 0

    def check(label: str, action) -> None:
        nonlocal errors
        try:
            action()
            lines.append(f"OK      {label}")
        except Exception as exc:  # le rapport doit tout lister, sans s'arrêter
            errors += 1
            lines.append(f"ÉCHEC   {label} : {type(exc).__name__}: {exc}")

    from app.views.main_window import NAVIGATION, REQUIRED_MODULES

    for name in REQUIRED_MODULES:
        check(f"module {name}", lambda n=name: importlib.import_module(n))
    lines.append(f"INFO    {len(NAVIGATION)} écrans déclarés dans le menu")

    def themes() -> None:
        from app.config.constants import THEMES

        try:
            for mode in THEMES:
                theme.apply(mode)
                (get_settings().resources_dir / "icons" / theme.ARROW_ICON).stat()
                if "QMainWindow" not in theme.STYLESHEET:
                    raise RuntimeError(f"feuille de style vide ({mode})")
        finally:
            theme.apply(THEME_LIGHT)

    check("thèmes clair et sombre", themes)

    resources = get_settings().resources_dir
    for resource in ("icons/app.png", "icons/chevron-down.svg", "icons/chevron-down-light.svg",
                     "icons/chevron-up.svg", "icons/chevron-up-light.svg"):
        check(f"ressource {resource}", lambda r=resource: (resources / r).stat())

    with tempfile.TemporaryDirectory(prefix="sysgest_selftest_") as tmp:
        def database_and_pdf() -> None:
            from app.config.constants import DEFAULT_CLASSES
            from app.services.container import build_services
            from app.services.pdf.table_pdf import PdfTable, render_tables_pdf

            settings = load_settings(Path(tmp))
            settings.ensure_directories()
            database = Database(settings.database_url)
            try:
                initialize_database(database)
                services = build_services(database, settings)
                services.auth.authenticate("admin", "admin123")
                if len(services.school.list_classes()) != len(DEFAULT_CLASSES) or not services.school.get_active_year():
                    raise RuntimeError("années ou classes par défaut absentes")
                render_tables_pdf(settings.exports_dir / "test.pdf", "Test", "Auto-contrôle",
                                  [PdfTable(None, ["A", "B"], [["1", "2"]])])
            finally:
                database.dispose()

        check("base de données, connexion, classes par défaut et PDF", database_and_pdf)

    lines.append("RÉSULTAT : " + ("OK" if errors == 0 else f"{errors} ÉCHEC(S)"))
    target = Path(report_path) if report_path else Path(tempfile.gettempdir()) / "sysgest_self_test.txt"
    report = "\n".join(lines) + "\n"
    target.write_text(report, encoding="utf-8")
    if sys.stdout is not None:  # None dans l'exécutable sans console
        print(report, end="")
    return 0 if errors == 0 else 1


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.self_test is not None:
        return self_test(args.self_test)
    settings = demo_settings() if args.demo else get_settings()
    settings.ensure_directories()
    log_path = setup_logging(settings.logs_dir)
    _install_exception_hook()
    logger.info("Démarrage de %s %s%s (journal : %s)", APP_NAME, APP_VERSION,
                " [DÉMO]" if args.demo else "", log_path)

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setStyle("Fusion")
    theme.apply_to_application(app, THEME_LIGHT)
    app.setQuitOnLastWindowClosed(False)
    app_icon = settings.resources_dir / "icons" / "app.png"
    if app_icon.exists():
        app.setWindowIcon(QIcon(str(app_icon)))

    try:
        database = Database(settings.database_url)
        report = initialize_database(database, backup_dir=settings.backups_dir)
        set_database(database)
    except Exception as exc:
        logger.exception("Échec de l'initialisation de la base de données")
        QMessageBox.critical(
            None, f"{APP_NAME} — Erreur",
            "Impossible d'ouvrir ou de créer la base de données.\n\n"
            f"Fichier : {settings.db_path}\nDétail : {exc}",
        )
        return 1

    from app.services.container import build_services
    from app.views.login_window import ChangePasswordDialog, LoginDialog
    from app.views.main_window import MainWindow

    services = build_services(database, settings)
    services.app_settings.sync_logo()
    first_run = report.admin_created
    exit_code = 0
    # Boucle de session : connexion → fenêtre principale → déconnexion → connexion…
    while True:
        school_name = services.app_settings.school_info().name
        login = LoginDialog(services, school_name, first_run=first_run, demo=args.demo)
        if login.exec() != QDialog.DialogCode.Accepted or login.current_user is None:
            break
        user = login.current_user
        if user.must_change_password:
            change = ChangePasswordDialog(services, user, forced=True)
            if change.exec() != QDialog.DialogCode.Accepted or change.updated_user is None:
                services.auth.logout(user)
                continue
            user = change.updated_user
        first_run = False

        start_key: str | None = None
        while True:  # un changement de thème reconstruit la fenêtre, sans reconnexion
            theme.apply_to_application(app, user.ui_theme)
            window = MainWindow(services, user, demo=args.demo, start_key=start_key)
            window.closed.connect(app.quit)
            window.showMaximized()
            exit_code = app.exec()
            if not window.reload_requested:
                break
            user, start_key = window.user, window.current_key
            window.deleteLater()
        if not window.logout_requested:
            break
        window.deleteLater()

    database.dispose()
    logger.info("Fermeture de %s (code %s)", APP_NAME, exit_code)
    return exit_code


if __name__ == "__main__":
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    sys.exit(main())
