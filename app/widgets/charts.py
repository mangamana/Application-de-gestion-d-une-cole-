"""Graphiques simples (Qt Charts) : secteurs et barres."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCharts import (
    QBarCategoryAxis,
    QBarSeries,
    QBarSet,
    QChart,
    QChartView,
    QPieSeries,
    QStackedBarSeries,
    QValueAxis,
)
from PySide6.QtCore import QMargins, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from app.config import theme


def _base_chart(title: str) -> QChart:
    chart = QChart()
    chart.setTitle(title)
    font = QFont("Segoe UI", 10)
    font.setBold(True)
    chart.setTitleFont(font)
    chart.setTitleBrush(QColor(theme.TEXT))
    chart.setBackgroundBrush(QColor(theme.SURFACE))
    chart.legend().setLabelColor(QColor(theme.TEXT))
    chart.setBackgroundRoundness(8)
    chart.setMargins(QMargins(6, 6, 6, 6))
    chart.setAnimationOptions(QChart.AnimationOption.NoAnimation)
    chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
    return chart


def _style_axis(axis) -> None:
    axis.setLabelsColor(QColor(theme.TEXT_MUTED))
    axis.setTitleBrush(QColor(theme.TEXT_MUTED))
    axis.setGridLineColor(QColor(theme.GRID))
    axis.setLinePenColor(QColor(theme.BORDER))


def pie_chart(title: str, items: Sequence[tuple[str, int, str]]) -> QChart:
    chart = _base_chart(title)
    series = QPieSeries()
    series.setHoleSize(0.45)
    series.setPieSize(0.75)
    total = sum(value for _, value, _ in items)
    for label, value, color in items:
        if value <= 0:
            continue
        share = f"{value * 100 / total:.0f} %" if total else ""
        slice_ = series.append(f"{label.capitalize()} : {value} ({share})", value)
        slice_.setColor(QColor(color))
        slice_.setBorderColor(QColor(theme.SURFACE))
    chart.addSeries(series)
    # Légende à droite, une ligne par statut : jamais tronquée même dans une colonne étroite.
    chart.legend().setAlignment(Qt.AlignmentFlag.AlignRight)
    if total == 0:
        chart.setTitle(f"{title}\n(aucune donnée)")
    return chart


def bar_chart(title: str, categories: Sequence[str], sets: Sequence[tuple[str, Sequence[float], str]],
              stacked: bool = False, axis_title: str = "") -> QChart:
    chart = _base_chart(title)
    series = QStackedBarSeries() if stacked else QBarSeries()
    maximum = 0.0
    for name, values, color in sets:
        bar_set = QBarSet(name)
        bar_set.setColor(QColor(color))
        bar_set.setBorderColor(QColor(color))
        for value in values:
            bar_set.append(float(value))
        series.append(bar_set)
    if stacked:
        maximum = max((sum(v[i] for _, v, _ in sets) for i in range(len(categories))), default=0)
    else:
        maximum = max((max(v, default=0) for _, v, _ in sets), default=0)
    chart.addSeries(series)

    axis_x = QBarCategoryAxis()
    axis_x.append(list(categories))
    _style_axis(axis_x)
    chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
    series.attachAxis(axis_x)
    axis_y = QValueAxis()
    axis_y.setLabelFormat("%.0f")
    _style_axis(axis_y)
    if maximum > 0:
        axis_y.setRange(0, maximum * 1.1)
        axis_y.applyNiceNumbers()  # graduations rondes (0, 500, 1000…)
    else:
        axis_y.setRange(0, 4)  # sans donnée : 0, 1, 2, 3, 4 au lieu de « 0, 1, 1, 1 »
        axis_y.setTickCount(5)
    if axis_title:
        axis_y.setTitleText(axis_title)
    chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
    series.attachAxis(axis_y)
    chart.legend().setVisible(len(sets) > 1)
    if not categories:
        chart.setTitle(f"{title}\n(aucune donnée)")
    return chart


class ChartView(QChartView):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumHeight(260)
        self.setStyleSheet(f"background: {theme.SURFACE}; border: 1px solid {theme.BORDER}; border-radius: 10px;")

    def show_chart(self, chart: QChart) -> None:
        old = self.chart()
        self.setChart(chart)
        if old is not None and old is not chart:
            old.deleteLater()
