"""Tableau de bord : indicateurs et graphiques calculés depuis la base (jamais en dur)."""

from __future__ import annotations

import logging

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.config import theme
from app.config.constants import PAYMENT_STATUS_PAID, PAYMENT_STATUS_PARTIAL, PAYMENT_STATUS_UNPAID
from app.services.container import Services
from app.services.permissions import PERM_BACKUP, PERM_SETTINGS, CurrentUser
from app.services.report_service import DashboardStats
from app.utils.formatters import format_money, format_number
from app.views.ui_helpers import (
    banner,
    combo_value,
    fill_year_combo,
    make_button,
    page_header,
    page_layout,
    show_refreshed,
    ui_guard,
)
from app.widgets.charts import ChartView, bar_chart, pie_chart
from app.widgets.icons import icon
from app.widgets.stat_card import StatCard

logger = logging.getLogger(__name__)


class SetupChecklist(QGroupBox):
    """« Mise en route » : étapes de configuration, avec un bouton vers l'écran concerné."""

    def __init__(self, on_open, parent: QWidget | None = None) -> None:
        super().__init__("Mise en route", parent)
        self._on_open = on_open
        self._grid = QGridLayout(self)
        self._grid.setColumnStretch(2, 1)
        self._grid.setVerticalSpacing(6)

    def show_steps(self, steps, allowed: set[str]) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        done = sum(s.done for s in steps)
        self.setTitle(f"Mise en route — {done} étape(s) sur {len(steps)} terminée(s)")
        for row, step in enumerate(steps):
            mark = QLabel()
            mark.setPixmap(icon("check" if step.done else "clock",
                                theme.SUCCESS if step.done else theme.WARNING).pixmap(18, 18))
            title = QLabel(f"<b>{step.title}</b>")
            hint = QLabel(step.hint)
            hint.setObjectName("MutedLabel")
            hint.setWordWrap(True)
            self._grid.addWidget(mark, row, 0)
            self._grid.addWidget(title, row, 1)
            self._grid.addWidget(hint, row, 2)
            if step.target in allowed:
                button = make_button("Fait" if step.done else "Ouvrir", "default" if step.done else "primary",
                                     slot=lambda t=step.target: self._on_open(t))
                self._grid.addWidget(button, row, 3)
        self.setVisible(done < len(steps))


class DashboardPage(QWidget):
    navigate_requested = Signal(str)

    CARDS = (
        ("enrolled", "Élèves inscrits", "PRIMARY_LIGHT"),
        ("paid", "Élèves ayant payé", "SUCCESS"),
        ("partial", "Paiements partiels", "WARNING"),
        ("unpaid", "Élèves non payés", "DANGER"),
        ("collected", "Montant total encaissé", "SUCCESS"),
        ("remaining", "Montant total restant", "DANGER"),
    )
    SCHOOL_CARDS = (
        ("students", "Élèves actifs", "PRIMARY_LIGHT"),
        ("classes", "Classes", "INFO"),
        ("teachers", "Enseignants", "INFO"),
        ("absences", "Absences", "DANGER"),
        ("lates", "Retards", "WARNING"),
    )

    def __init__(self, services: Services, user: CurrentUser, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self.cards: dict[str, StatCard] = {}
        self.stats: DashboardStats | None = None

        self.year_combo = QComboBox()
        self.year_combo.setMinimumWidth(190)
        self.year_combo.currentIndexChanged.connect(lambda _i: self.refresh())
        refresh = make_button("Actualiser", "primary", "refresh", self.refresh_page)

        # Contenu dans une zone défilante : sur un petit écran, la page défile au lieu
        # de comprimer (et superposer) les cartes et les graphiques.
        content = QWidget()
        content.setObjectName("ContentArea")
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        layout = page_layout(content)
        layout.setSpacing(20)
        layout.addLayout(page_header("Tableau de bord", "Situation de la scolarité, calculée en temps réel.",
                                     [QLabel("Année :"), self.year_combo, refresh]))
        self.notice = banner("", "warning")
        self.notice.hide()
        layout.addWidget(self.notice)
        self.checklist = SetupChecklist(self.navigate_requested.emit)
        self.checklist.hide()
        layout.addWidget(self.checklist)

        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(18)
        for index, (key, label, color) in enumerate(self.CARDS):
            card = StatCard(label, accent=getattr(theme, color))
            card.setMinimumHeight(110)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.cards[key] = card
            grid.addWidget(card, index // 3, index % 3)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        layout.addLayout(grid)

        school_title = QLabel("Établissement")
        school_title.setObjectName("SectionTitle")
        layout.addWidget(school_title)
        school_row = QHBoxLayout()
        school_row.setSpacing(18)
        for key, label, color in self.SCHOOL_CARDS:
            card = StatCard(label, accent=getattr(theme, color))
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.cards[key] = card
            school_row.addWidget(card)
        layout.addLayout(school_row)

        self.status_chart = ChartView()
        self.monthly_chart = ChartView()
        self.class_chart = ChartView()
        for chart in (self.status_chart, self.monthly_chart):
            chart.setMinimumHeight(320)
        self.class_chart.setMinimumHeight(340)
        charts_top = QHBoxLayout()
        charts_top.setSpacing(18)
        charts_top.addWidget(self.status_chart, 1)
        charts_top.addWidget(self.monthly_chart, 1)
        layout.addLayout(charts_top)
        layout.addWidget(self.class_chart)
        self.students_chart = ChartView()
        self.attendance_chart = ChartView()
        charts_bottom = QHBoxLayout()
        charts_bottom.setSpacing(18)
        charts_bottom.addWidget(self.students_chart, 1)
        charts_bottom.addWidget(self.attendance_chart, 1)
        for chart in (self.students_chart, self.attendance_chart):
            chart.setMinimumHeight(320)
        layout.addLayout(charts_bottom)
        layout.addStretch(1)

    def refresh(self) -> None:
        with ui_guard(self, "le calcul du tableau de bord"):
            fill_year_combo(self.year_combo, self._services.school.list_years())
            self.stats = self._services.reports.dashboard(combo_value(self.year_combo))
            self._apply(self.stats)
            self._apply_school(self.stats.year_id)
            if self._user.can(PERM_SETTINGS):
                from app.views.main_window import NAVIGATION

                allowed = {e.key for e in NAVIGATION if any(self._user.can(p) for p in e.permissions)}
                self.checklist.show_steps(self._services.setup.checklist(), allowed)
                if not self.checklist.isHidden() and self.notice.text().startswith("Rappel"):
                    self.notice.hide()  # la sauvegarde figure déjà dans la mise en route

    def refresh_page(self) -> None:
        self.refresh()
        show_refreshed(self, "Tableau de bord actualisé")

    def _apply_school(self, year_id: int | None) -> None:
        s = self._services
        attendance = s.attendance.stats(None, year_id) if year_id else None
        values = {
            "students": s.students.count_students(),
            "classes": len(s.school.list_classes(include_inactive=False)),
            "teachers": s.teachers.count(),
            "absences": attendance.absences if attendance else 0,
            "lates": attendance.lates if attendance else 0,
        }
        for key, value in values.items():
            self.cards[key].set_value(format_number(value))
        per_class = s.reports.students_per_class(year_id) if year_id else []
        self.students_chart.show_chart(bar_chart(
            "Élèves inscrits par classe", [name for name, _ in per_class],
            [("Élèves", [n for _, n in per_class], theme.PRIMARY_LIGHT)]))
        monthly = s.attendance.monthly_counts(year_id) if year_id else []
        self.attendance_chart.show_chart(bar_chart(
            "Absences et retards par mois", [label for label, _, _ in monthly],
            [("Absences", [a for _, a, _ in monthly], theme.DANGER),
             ("Retards", [r for _, _, r in monthly], theme.WARNING)]))

    def _apply(self, s: DashboardStats) -> None:
        if s.year_id is None:
            self.notice.setText("Aucune année scolaire active. Un administrateur doit créer l'année scolaire, "
                                "les classes dans « Classes & années », puis les prix dans « Frais de scolarité ».")
            self.notice.show()
        elif self._user.can(PERM_BACKUP) and self._services.backups.backup_overdue():
            self.notice.setText("Rappel : aucune sauvegarde depuis plus de 7 jours. Menu « Sauvegardes & journal » "
                                "→ « Sauvegarder vers un dossier… » pour copier la base sur une clé USB.")
            self.notice.show()
        else:
            self.notice.hide()
        values = {
            "enrolled": format_number(s.enrolled_count),
            "paid": format_number(s.paid_count),
            "partial": format_number(s.partial_count),
            "unpaid": format_number(s.unpaid_count),
            "collected": format_money(s.total_collected),
            "remaining": format_money(s.total_remaining),
        }
        for key, value in values.items():
            self.cards[key].set_value(value)

        self.status_chart.show_chart(pie_chart("Répartition des élèves", [
            (PAYMENT_STATUS_PAID, s.paid_count, theme.SUCCESS),
            (PAYMENT_STATUS_PARTIAL, s.partial_count, theme.WARNING),
            (PAYMENT_STATUS_UNPAID, s.unpaid_count, theme.DANGER),
        ]))
        self.monthly_chart.show_chart(bar_chart(
            "Encaissements par mois (milliers de FCFA)",
            [label for label, _ in s.monthly],
            [("Encaissé", [amount / 1000 for _, amount in s.monthly], theme.PRIMARY_LIGHT)],
        ))
        self.class_chart.show_chart(bar_chart(
            "Paiements par classe (milliers de FCFA)",
            [name for name, _, _ in s.by_class],
            [("Payé", [paid / 1000 for _, paid, _ in s.by_class], theme.SUCCESS),
             ("Reste", [rest / 1000 for _, _, rest in s.by_class], theme.DANGER)],
            stacked=True,
        ))
